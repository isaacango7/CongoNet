import hashlib
import base64
import http.client
import json
import re
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import socket
import ssl
import sys
import tempfile
import threading
import unittest
from urllib.parse import parse_qs, urlsplit, urlencode
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import congo_web as web
import congo_registry as registry
from services.platform import store as s, gateway, http as app_http


class Browser:
    def __init__(self, server):
        self.server = server
        self.cookies = {}
        self.csrf = {}

    def request(self, host, path, data=None, origin=None, csrf=None, extra=None, method=None, raw=None):
        context = ssl.create_default_context(cafile=str(web.PKI / 'congonet-ca.crt'))
        connection = http.client.HTTPSConnection(host, self.server.server_port, context=context, timeout=10)
        connection._create_connection = lambda address, timeout, source_address=None: socket.create_connection(('127.0.0.1', address[1]), timeout)
        headers = {'Host':host,'Cookie':'; '.join(f'{k}={v}' for k,v in self.cookies.get(host,{}).items()),'User-Agent':'CongoNet test browser'}
        if data is not None or raw is not None:
            headers.update({'Origin':origin or app_http.origin(host),'X-CSRF-Token':self.csrf.get(host,'') if csrf is None else csrf,'Content-Type':'application/json'})
        headers.update(extra or {})
        connection.request(method or ('GET' if data is None and raw is None else 'POST'),path,body=raw if raw is not None else json.dumps(data) if data is not None else None,headers=headers)
        response=connection.getresponse()
        raw=response.read()
        result_headers=response.getheaders()
        for key,value in result_headers:
            if key.lower()=='set-cookie':
                parsed=SimpleCookie();parsed.load(value)
                for k,v in parsed.items():
                    self.cookies.setdefault(host,{})[k]=v.value
        body=json.loads(raw) if 'application/json' in response.getheader('Content-Type','') else raw
        status=response.status
        connection.close()
        if path=='/api/bootstrap' and status==200:
            self.csrf[host]=body['csrf']
        return status,body,dict(result_headers)

    def bootstrap(self,host='compte.congo.cd'):
        return self.request(host,'/api/bootstrap')[1]

    def register(self,username):
        self.bootstrap()
        result=self.request('compte.congo.cd','/api/account/register',dict(username=username,first_name='Alice',last_name='CongoNet',password='Une phrase privée 2026!'))
        assert result[0]==200,result
        return self.bootstrap()

    def console(self):
        status,_,headers=self.request('console.congo.cd','/login')
        assert status==303
        params={k:v[0] for k,v in parse_qs(urlsplit(headers['Location']).query).items()}
        self.bootstrap()
        status,data,_=self.request('compte.congo.cd','/api/account/authorize',params)
        assert status==200,data
        redirect=urlsplit(data['redirect'])
        callback=redirect.path+'?'+redirect.query
        result=self.request('console.congo.cd',callback)
        assert result[0]==303,result
        self.bootstrap('console.congo.cd')
        return callback


class AccountsConsoleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original_db=registry.DATABASE
        cls.tmp=tempfile.TemporaryDirectory()
        registry.DATABASE=Path(cls.tmp.name)/'registry.db'
        s.initialize()
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),web.Handler)
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(web.PKI/'congo-platform.crt',web.PKI/'congo-platform.key')
        cls.server.socket=context.wrap_socket(cls.server.socket,server_side=True)
        threading.Thread(target=cls.server.serve_forever,daemon=True).start()
        cls.old_port=s.os.environ.get('CONGO_WEB_PORT')
        s.os.environ['CONGO_WEB_PORT']=str(cls.server.server_port)
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        cls.oidc_key=Path(cls.tmp.name)/'oidc-signing.pem'
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        cls.oidc_key.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
        cls.oidc_key.chmod(0o600)
        cls.old_oidc_key=s.os.environ.get('CONGO_OIDC_KEY')
        s.os.environ['CONGO_OIDC_KEY']=str(cls.oidc_key)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close()
        registry.DATABASE=cls.original_db
        if cls.old_port is None:s.os.environ.pop('CONGO_WEB_PORT',None)
        else:s.os.environ['CONGO_WEB_PORT']=cls.old_port
        if cls.old_oidc_key is None:s.os.environ.pop('CONGO_OIDC_KEY',None)
        else:s.os.environ['CONGO_OIDC_KEY']=cls.old_oidc_key
        cls.tmp.cleanup()

    def setUp(self):
        with s.db(True) as connection:
            connection.execute('DELETE FROM login_limits')
        self.browser=Browser(self.server)
        self.username='user'+s.uid().replace('-','').replace('_','').lower()[:12]
        self.info=self.browser.register(self.username)
        self.user=self.info['user']['user_id']

    def test_hash_cookies_csrf_and_origin(self):
        with s.db() as connection:
            encoded=connection.execute('SELECT password_hash FROM users WHERE id=?',(self.user,)).fetchone()[0]
        self.assertTrue(encoded.startswith('$argon2id$'))
        self.assertNotIn('Une phrase',encoded)
        dev_token=self.browser.cookies['compte.congo.cd'][app_http.COOKIE]
        with s.db() as connection:
            self.assertIsNotNone(connection.execute('SELECT 1 FROM devices WHERE token_hash=?',(s.digest(dev_token),)).fetchone())
        self.assertEqual(self.browser.request('compte.congo.cd','/api/account/profile',{'first_name':'X','last_name':'Y'},csrf='wrong')[0],403)
        self.assertEqual(self.browser.request('compte.congo.cd','/api/account/profile',{'first_name':'X','last_name':'Y'},origin=app_http.origin('evil.congo.cd'))[0],403)
        fresh=Browser(self.server)
        status,body,headers=fresh.request('compte.congo.cd','/api/bootstrap')
        self.assertIn('__Host-',headers['Set-Cookie']);self.assertIn('Secure',headers['Set-Cookie']);self.assertIn('HttpOnly',headers['Set-Cookie'])
        self.assertNotIn('Domain=',headers['Set-Cookie'])

    def test_congo_address_login_and_public_identity(self):
        self.assertEqual(self.info['user']['email'],self.username+'@congo.cd')
        other=Browser(self.server)
        other.bootstrap()
        status,body,_=other.request('compte.congo.cd','/api/account/login',{'username':self.username+'@congo.cd','password':'Une phrase privée 2026!'})
        self.assertEqual(status,200,body)
        self.assertEqual(other.bootstrap()['user']['email'],self.username+'@congo.cd')

    def test_sso_one_use_and_revocation(self):
        callback=self.browser.console()
        self.assertEqual(self.browser.request('console.congo.cd',callback)[0],403)
        self.assertEqual(self.browser.request('console.congo.cd','/api/projects')[0],200)
        self.browser.request('compte.congo.cd','/api/account/logout',{})
        self.assertEqual(self.browser.request('console.congo.cd','/api/projects')[0],401)

    def test_invalid_sso_state(self):
        self.browser.cookies['console.congo.cd'] = {app_http.SSO_COOKIE: 'known-test-verifier'}
        result = self.browser.request('console.congo.cd', '/callback?state=%C3%A9&code=invalid')
        self.assertEqual(result[0], 403)

    def test_oidc_authorization_code_pkce_userinfo_and_replay(self):
        from services.platform import oidc
        metadata=self.browser.request('auth.congo.cd','/.well-known/openid-configuration')[1]
        self.assertEqual(metadata['issuer'],'https://auth.congo.cd')
        self.assertEqual(metadata['code_challenge_methods_supported'],['S256'])
        auth=Browser(self.server)
        status,boot,_=auth.request('auth.congo.cd','/oauth/bootstrap')
        self.assertEqual(status,200)
        auth.csrf['auth.congo.cd']=boot['csrf']
        status,_,_=auth.request('auth.congo.cd','/oauth/login',{'username':self.username,'password':'Une phrase privée 2026!'},origin=app_http.origin('auth.congo.cd'))
        self.assertEqual(status,200)
        auth.csrf['auth.congo.cd']=auth.request('auth.congo.cd','/oauth/bootstrap')[1]['csrf']
        verifier=base64.urlsafe_b64encode(s.secrets.token_bytes(32)).rstrip(b'=').decode()
        challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
        params={'response_type':'code','client_id':'congosearch.android','redirect_uri':'congosearch://oauth/callback','scope':'openid profile email offline_access','state':'state-for-congo-123456','nonce':'nonce-for-congo-123456','code_challenge':challenge,'code_challenge_method':'S256'}
        status,page,_=auth.request('auth.congo.cd','/oauth/authorize?'+urlencode(params))
        self.assertEqual(status,200)
        request_id=re.search(r'id="approve" data-request="([^"]+)"',page.decode()).group(1)
        status,redirect,_=auth.request('auth.congo.cd','/oauth/consent',{'request_id':request_id,'decision':'allow'},origin=app_http.origin('auth.congo.cd'))
        self.assertEqual(status,200)
        code=parse_qs(urlsplit(redirect['redirect']).query)['code'][0]
        form=urlencode({'grant_type':'authorization_code','client_id':'congosearch.android','redirect_uri':'congosearch://oauth/callback','code':code,'code_verifier':verifier})
        status,tokens,_=auth.request('auth.congo.cd','/oauth/token',raw=form,extra={'Content-Type':'application/x-www-form-urlencoded'})
        self.assertEqual(status,200,tokens)
        self.assertIn('id_token',tokens);self.assertIn('refresh_token',tokens)
        self.assertEqual(oidc.verify_access(tokens['access_token'])['sub'],self.user)
        status,profile,_=auth.request('auth.congo.cd','/oauth/userinfo',extra={'Authorization':'Bearer '+tokens['access_token']})
        self.assertEqual(status,200)
        self.assertEqual(profile['email'],self.username+'@congo.cd')
        refresh_form=urlencode({'grant_type':'refresh_token','client_id':'congosearch.android','refresh_token':tokens['refresh_token']})
        status,rotated,_=auth.request('auth.congo.cd','/oauth/token',raw=refresh_form,extra={'Content-Type':'application/x-www-form-urlencoded'})
        self.assertEqual(status,200,rotated)
        self.assertIn('refresh_token',rotated)
        status,body,_=auth.request('auth.congo.cd','/oauth/token',raw=refresh_form,extra={'Content-Type':'application/x-www-form-urlencoded'})
        self.assertEqual(status,401)
        replay=urlencode({'grant_type':'refresh_token','client_id':'congosearch.android','refresh_token':rotated['refresh_token']})
        self.assertEqual(auth.request('auth.congo.cd','/oauth/token',raw=replay,extra={'Content-Type':'application/x-www-form-urlencoded'})[0],401)
        status,body,_=auth.request('auth.congo.cd','/oauth/token',raw=form,extra={'Content-Type':'application/x-www-form-urlencoded'})
        self.assertEqual(status,400)
        self.assertEqual(body['error'],'invalid_grant')

    def test_session_expiry(self):
        with s.db(True) as connection:
            connection.execute('UPDATE sessions SET expires_at=? WHERE user_id=?',(s.now()-1,self.user))
        self.assertIsNone(self.browser.bootstrap()['user'])
        self.assertEqual(self.browser.request('compte.congo.cd','/api/account/sessions')[0],401)

    def test_password_change_revokes_all(self):
        self.browser.console()
        result=self.browser.request('compte.congo.cd','/api/account/password',{'current_password':'Une phrase privée 2026!','new_password':'Une autre phrase privée 2027!'})
        self.assertEqual(result[0],200,result)
        self.assertEqual(self.browser.request('console.congo.cd','/api/projects')[0],401)
        self.browser.bootstrap()
        bad=self.browser.request('compte.congo.cd','/api/account/login',{'username':self.username,'password':'Une phrase privée 2026!'})
        self.assertEqual(bad[0],401)
        good=self.browser.request('compte.congo.cd','/api/account/login',{'username':self.username,'password':'Une autre phrase privée 2027!'})
        self.assertEqual(good[0],200)

    def test_multi_account_switch_after_logout(self):
        first_session=self.info['accounts'][0]['session_id']
        self.browser.register(self.username+'b')
        self.browser.request('compte.congo.cd','/api/account/logout',{})
        self.browser.bootstrap()
        result=self.browser.request('compte.congo.cd','/api/account/switch',{'session_id':first_session})
        self.assertEqual(result[0],200,result)
        self.assertEqual(self.browser.bootstrap()['user']['user_id'],self.user)

    def test_ten_account_limit(self):
        dev,_=s.device(self.browser.cookies['compte.congo.cd'][app_http.COOKIE],'compte.congo.cd')
        with s.db(True) as connection:
            for index in range(9):
                other=s.uid()
                connection.execute('INSERT INTO users VALUES (?,?,?,?,?,?,?)',(other,'multi'+other,self.username,'Test',s.DUMMY_HASH,'fr',s.now()))
                s.add_session(connection,dev,other,'test')
            extra=s.uid()
            connection.execute('INSERT INTO users VALUES (?,?,?,?,?,?,?)',(extra,'extra'+extra,'Test','Test',s.DUMMY_HASH,'fr',s.now()))
        with self.assertRaises(s.Problem) as caught:
            with s.db(True) as connection:s.add_session(connection,dev,extra,'test')
        self.assertEqual(caught.exception.status,409)

    def test_rate_limit(self):
        for _ in range(3):s.limit('test:'+self.username,3)
        with self.assertRaises(s.Problem) as caught:s.limit('test:'+self.username,3)
        self.assertEqual(caught.exception.status,429)

    def test_ownership_and_reserved_names(self):
        self.browser.console()
        status,result,_=self.browser.request('console.congo.cd','/api/projects',{'name':'Secret','description':'Private','type':'webapp'})
        self.assertEqual(status,201)
        project_id=result['project_id']
        outsider=Browser(self.server);outsider.register(self.username+'b');outsider.console()
        self.assertEqual(outsider.request('console.congo.cd',f'/api/projects/{project_id}/unpublish',{})[0],404)
        self.assertEqual(outsider.request('console.congo.cd','/api/events?project_id='+project_id)[0],404)
        self.assertEqual(outsider.request('console.congo.cd','/api/projects')[1]['projects'],[])
        for name in ('compte','auth','console','www','admin','downloads'):
            self.assertEqual(self.browser.request('console.congo.cd',f'/api/projects/{project_id}/reserve',{'domain':name})[0],409)

    def test_congogpt_api_keys_belong_to_their_account(self):
        from services.congogpt import api as gpt_api
        self.assertEqual(self.browser.request('console.congo.cd','/api/gpt/keys')[0],401)
        self.browser.console()
        status,data,_=self.browser.request('console.congo.cd','/api/gpt/keys')
        self.assertEqual((status,data['keys'],data['model']),(200,[],'congo-gpt'))
        self.assertTrue(data['base'].endswith('/v1'))
        self.assertEqual(self.browser.request('console.congo.cd','/api/gpt/keys',{'name':''})[0],400)
        self.assertEqual(self.browser.request('console.congo.cd','/api/gpt/keys',{'name':'Sans jeton'},csrf='faux')[0],403)
        status,made,_=self.browser.request('console.congo.cd','/api/gpt/keys',{'name':'  Mon   application '})
        self.assertEqual((status,made['name']),(201,'Mon application'))
        self.assertTrue(made['key'].startswith('cgpt_') and made['key'].startswith(made['prefix']))
        self.assertEqual(gpt_api.authenticate('Bearer '+made['key']),made['id'])
        listed=self.browser.request('console.congo.cd','/api/gpt/keys')[1]['keys']
        self.assertEqual([(k['id'],k['name'],k['revoked_at']) for k in listed],[(made['id'],'Mon application',None)])
        # La clé elle-même n'est rendue qu'à la création ; la base n'en garde que l'empreinte.
        self.assertNotIn(made['key'],json.dumps(listed))
        with s.db() as connection:
            self.assertNotIn(made['key'],json.dumps([tuple(row) for row in connection.execute('SELECT * FROM congogpt_keys')]))
        # Un autre compte ne voit ni ne retire cette clé.
        other=Browser(self.server);other.register(self.username+'k');other.console()
        self.assertEqual(other.request('console.congo.cd','/api/gpt/keys')[1]['keys'],[])
        self.assertEqual(other.request('console.congo.cd','/api/gpt/keys/'+made['id']+'/revoke',{})[0],404)
        self.assertEqual(gpt_api.authenticate('Bearer '+made['key']),made['id'])
        self.assertEqual(self.browser.request('console.congo.cd','/api/gpt/keys/'+made['id']+'/revoke',{})[0],200)
        with self.assertRaises(gpt_api.ApiError):
            gpt_api.authenticate('Bearer '+made['key'])
        self.assertIsNotNone(self.browser.request('console.congo.cd','/api/gpt/keys')[1]['keys'][0]['revoked_at'])
        # Dix clés actives au plus : la onzième est refusée, une clé retirée libère une place.
        for index in range(gpt_api.MAX_KEYS):
            self.assertEqual(self.browser.request('console.congo.cd','/api/gpt/keys',{'name':f'Clé {index}'})[0],201)
        self.assertEqual(self.browser.request('console.congo.cd','/api/gpt/keys',{'name':'De trop'})[0],409)

    def test_domain_reservation_race(self):
        a=s.create_project(self.user,dict(name='A',description='',type='webapp'))
        b=s.create_project(self.user,dict(name='B',description='',type='webapp'))
        name='race'+self.username
        def reserve(project):
            try:s.reserve_domain(self.user,project,{'domain':name});return 200
            except s.Problem as error:return error.status
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(reserve,[a,b])),[200,409])
        self.assertIsNone(registry.get_service_by_domain(name+'.congo.cd'))

    def test_organization_roles_and_removal(self):
        s.organization_action(self.user,dict(action='create',name='Équipe'))
        org=s.organizations(self.user)[0]['id']
        other=Browser(self.server);other_info=other.register(self.username+'b');other_id=other_info['user']['user_id']
        s.organization_action(self.user,dict(organization_id=org,username=self.username+'b',role='viewer'))
        project=s.create_project(self.user,dict(name='Équipe',description='',type='webapp',organization_id=org))
        self.assertEqual(len(s.list_projects(other_id)),1)
        with self.assertRaises(s.Problem) as caught:s.unpublish(other_id,project)
        self.assertEqual(caught.exception.status,403)
        with self.assertRaises(s.Problem):s.organization_action(other_id,dict(organization_id=org,username=self.username,role='remove'))
        s.organization_action(self.user,dict(organization_id=org,username=self.username+'b',role='developer'))
        s.unpublish(other_id,project)
        s.organization_action(self.user,dict(organization_id=org,username=self.username+'b',role='remove'))
        self.assertEqual(s.list_projects(other_id),[])

    def test_endpoint_restrictions(self):
        for value in ('http://169.254.169.254:9000','http://8.8.8.8:9000','http://127.0.0.1:8443','http://localhost:9000','http://127.0.0.1:9000/private','http://user:pass@127.0.0.1:9000','file:///etc/passwd'):
            with self.assertRaises(s.Problem):gateway.validate_endpoint(value)
        self.assertEqual(gateway.validate_endpoint('http://127.0.0.1:9000/'),'http://127.0.0.1:9000')

    def test_publish_gateway_and_unpublish(self):
        project_id=s.create_project(self.user,dict(name='Published',description='Demo',type='webapp'))
        s.reserve_domain(self.user,project_id,{'domain':'pub'+self.username})
        project=s.list_projects(self.user)[0]
        class Developer(BaseHTTPRequestHandler):
            def do_GET(inner):
                if inner.path=='/.well-known/congo-verification':body=project['verification_token'].encode();kind='text/plain'
                elif inner.path=='/congo.json':body=json.dumps(dict(name='Published',domain=project['domain'],type='webapp',version='1',search={'index':True})).encode();kind='application/json'
                else:body=b'<title>Real developer application</title>';kind='text/html'
                inner.send_response(200);inner.send_header('Content-Type',kind);inner.send_header('Set-Cookie','unsafe=1; Domain = .congo.cd');inner.send_header('Set-Cookie','app_session=demo; Path=/; Secure; HttpOnly');inner.send_header('Content-Length',str(len(body)));inner.end_headers();inner.wfile.write(body)
            def log_message(self,*args):pass
        backend=ThreadingHTTPServer(('127.0.0.1',0),Developer)
        threading.Thread(target=backend.serve_forever,daemon=True).start()
        try:
            s.update_project(self.user,project_id,dict(version=project['version'],name='Published',description='Demo',endpoint=f'http://127.0.0.1:{backend.server_port}',indexable=True))
            report=gateway.check_project(self.user,project_id,publish=True)
            self.assertTrue(report['ready'],report)
            status,body,_=self.browser.request(project['domain'],'/')
            self.assertEqual(status,200);self.assertIn(b'Real developer application',body)
            self.assertNotIn('unsafe',self.browser.cookies.get(project['domain'],{}))
            self.assertEqual(self.browser.cookies[project['domain']]['app_session'],'demo')
            self.assertTrue(registry.get_service_by_domain(project['domain'])['indexable'])
            with s.db() as connection:self.assertIsNotNone(connection.execute('SELECT 1 FROM crawl_queue WHERE project_id=?',(project_id,)).fetchone())
            # Exercise the actual worker, registry API, crawler and search index.
            registry_server = ThreadingHTTPServer(('127.0.0.1',0),registry.Handler)
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(web.PKI/'congo-platform.crt',web.PKI/'congo-platform.key')
            registry_server.socket = context.wrap_socket(registry_server.socket,server_side=True)
            threading.Thread(target=registry_server.serve_forever,daemon=True).start()
            try:
                with patch.dict(s.os.environ, {'CONGO_REGISTRY_PORT':str(registry_server.server_port), 'CONGO_INDEX_PATH':str(Path(self.tmp.name)/'crawl-index.json')}):
                    from services.platform import worker
                    self.assertGreaterEqual(worker.process_queue(),1)
                    entries = json.loads(Path(s.os.environ['CONGO_INDEX_PATH']).read_text())
                    self.assertIn(project['domain'],[entry['domain'] for entry in entries])
                    self.assertIn(project['domain'],web.search_page('developer application'))
                    s.unpublish(self.user,project_id)
                    self.assertNotIn(project['domain'],web.search_page('developer application'))
            finally:
                registry_server.shutdown();registry_server.server_close()
            self.assertIsNone(gateway.route(project['domain']))
            self.assertIsNone(registry.get_service_by_domain(project['domain']))
            self.assertEqual(self.browser.request(project['domain'],'/')[0],404)
        finally:
            backend.shutdown();backend.server_close()

    def test_failed_proof_and_version_conflict(self):
        project_id=s.create_project(self.user,dict(name='Unverified',description='',type='webapp'))
        s.reserve_domain(self.user,project_id,{'domain':'proof'+self.username})
        project=s.list_projects(self.user)[0]
        data=dict(name='Unverified',description='',endpoint='http://127.0.0.1:9000',indexable=True,version=project['version'])
        s.update_project(self.user,project_id,data)
        with self.assertRaises(s.Problem) as caught:s.update_project(self.user,project_id,data)
        self.assertEqual(caught.exception.status,409)
        with patch.object(gateway,'request',return_value=(200,[],b'wrong-proof')):
            report=gateway.check_project(self.user,project_id,publish=True)
        self.assertFalse(report['ready']);self.assertIsNone(gateway.route(project['domain']))

    def test_backup_and_idempotent_migration(self):
        s.initialize()
        snapshot=s.backup(Path(self.tmp.name)/'extra-backups')
        with s.sqlite3.connect(snapshot) as connection:
            self.assertIsNotNone(connection.execute('SELECT username FROM users WHERE id=?',(self.user,)).fetchone())
            self.assertEqual(connection.execute('SELECT count(*) FROM platform_migrations').fetchone()[0],len(list((s.ROOT/'migrations').glob('*.sql'))))


if __name__=='__main__':unittest.main()
