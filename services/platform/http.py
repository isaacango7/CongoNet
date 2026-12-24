"""HTTPS-only first-party APIs with host-scoped cookies and CSRF checks."""
from http.cookies import SimpleCookie, CookieError
import json
import re
from urllib.parse import parse_qs, urlsplit, urlencode

from . import store as s
from . import gateway

CLIENTS = {'console.congo.cd': 'CongoNet Console', 'mytube.congo.cd': 'MyTube', 'congochat.congo.cd': 'CongoChat'}
HOSTS = {'compte.congo.cd'} | set(CLIENTS)
COOKIE = '__Host-congo-device'
SSO_COOKIE = '__Host-congo-sso'
ASSETS = s.ROOT / 'services/platform'


def origin(host):
    port = int(s.os.environ.get('CONGO_WEB_PORT', '443'))
    return 'https://' + host + (f':{port}' if port != 443 else '')


def cookie(value, name=COOKIE, max_age=s.SESSION_SECONDS):
    return f'{name}={value}; Path=/; Secure; HttpOnly; SameSite=Lax; Max-Age={max_age}'


def cookies(handler):
    result = SimpleCookie()
    try:
        result.load(handler.headers.get('Cookie', ''))
    except CookieError:
        pass
    return {key: value.value for key,value in result.items()}


def respond(handler, body, status=200, content_type='application/json; charset=utf-8', set_cookies=(), location=None):
    if status in (301,302,303,307,308):
        content_type = 'text/plain; charset=utf-8'
    if isinstance(body, (dict,list)):
        body = json.dumps(body, ensure_ascii=False).encode()
    elif isinstance(body, str):
        body = body.encode()
    handler.send_response(status)
    handler.send_header('Content-Type', content_type)
    handler.send_header('Content-Length', str(len(body)))
    handler.send_header('Cache-Control', 'no-store')
    handler.send_header('X-Content-Type-Options', 'nosniff')
    handler.send_header('Referrer-Policy', 'no-referrer')
    handler.send_header('X-Frame-Options', 'DENY')
    handler.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'")
    for value in set_cookies:
        handler.send_header('Set-Cookie', value)
    if location:
        handler.send_header('Location', location)
    if status == 429:
        handler.send_header('Retry-After', '900')
    handler.end_headers()
    handler.wfile.write(body)


def read_json(handler, dev, host):
    if handler.headers.get('Origin') != origin(host):
        raise s.Problem('Origine de requête refusée.', 403)
    if not dev or not s.hmac.compare_digest(handler.headers.get('X-CSRF-Token', '').encode(), dev['csrf'].encode()):
        raise s.Problem('Jeton de sécurité invalide. Rechargez la page.', 403)
    if handler.headers.get('Content-Type','').split(';')[0] != 'application/json' or handler.headers.get('Transfer-Encoding'):
        raise s.Problem('Corps JSON requis.', 415)
    try:
        length = int(handler.headers.get('Content-Length', '0'))
        if not 0 < length <= 16384:
            raise s.Problem('Requête trop volumineuse ou vide.', 413)
        value = json.loads(handler.rfile.read(length))
        if not isinstance(value, dict):
            raise ValueError()
    except (ValueError, UnicodeError):
        raise s.Problem('JSON invalide.')
    return value


def callback(handler, query, browser_cookies, dev):
    audience = dev['host']
    verifier = browser_cookies.get(SSO_COOKIE, '')
    state, code = query.get('state', [''])[0], query.get('code', [''])[0]
    if not verifier or not s.hmac.compare_digest(state.encode(), s.digest(verifier + ':state').encode()):
        raise s.Problem('Connexion expirée ou non sollicitée. Recommencez depuis la console.', 403)
    with s.db(True) as connection:
        row = connection.execute('SELECT * FROM auth_codes WHERE code_hash=?', (s.digest(code),)).fetchone()
        if not row or row['expires_at'] <= s.now() or row['audience'] != audience or not s.hmac.compare_digest(row['challenge'], s.digest(verifier)):
            raise s.Problem('Code de connexion invalide ou expiré.', 403)
        source = s.valid_session(connection, row['session_id'])
        if not source:
            raise s.Problem('Le compte a été déconnecté.', 401)
        connection.execute('DELETE FROM auth_codes WHERE code_hash=?', (s.digest(code),))
        token = s.add_session(connection, dev, source['user_id'], handler.headers.get('User-Agent', 'Navigateur'), source['id'])
    respond(handler, '', 303, set_cookies=[cookie(token), cookie('', SSO_COOKIE, 0)], location=origin(audience) + '/')


def handle(handler):
    host = handler.headers.get('Host', '').split(':')[0].lower()
    if host == 'auth.congo.cd':
        from . import oidc
        return oidc.handle(handler)
    if host not in HOSTS:
        return False
    parsed = urlsplit(handler.path)
    path, query = parsed.path, parse_qs(parsed.query)
    try:
        if handler.command == 'GET' and path in ('/app.js','/app.css'):
            filename = path[1:]
            respond(handler, (ASSETS / filename).read_bytes(), content_type='text/javascript; charset=utf-8' if filename.endswith('.js') else 'text/css; charset=utf-8')
            return True
        if handler.command == 'GET' and path == '/robots.txt':
            respond(handler, 'User-agent: *\nDisallow: /api/\nDisallow: /authorize\nDisallow: /callback\nDisallow: /login\n', content_type='text/plain')
            return True
        if handler.command == 'GET' and path in ('/','/authorize'):
            if path == '/authorize' and host != 'compte.congo.cd':
                raise s.Problem('Page introuvable.', 404)
            page=(ASSETS / 'index.html').read_text()
            if host=='console.congo.cd':
                page=page.replace('CongoNet · Compte et Console','CongoNet Console — Publier sur CongoNet')
                page=page.replace('Compte Congolais et CongoNet Console : votre identité et vos projets sur le réseau local.','CongoNet Console : créer, vérifier et publier un projet sur le réseau local.')
            else:
                page=page.replace('CongoNet · Compte et Console','Compte Congolais — Votre adresse @congo.cd')
                page=page.replace('Compte Congolais et CongoNet Console : votre identité et vos projets sur le réseau local.','Créer votre adresse @congo.cd et gérer vos comptes et vos sessions.')
            respond(handler,page, content_type='text/html; charset=utf-8')
            return True
        if handler.command == 'GET' and path == '/login' and host in CLIENTS:
            verifier = s.uid()
            location = origin('compte.congo.cd') + '/authorize?' + urlencode({'state':s.digest(verifier + ':state'), 'challenge':s.digest(verifier), 'audience':host})
            respond(handler, '', 303, set_cookies=[cookie(verifier, SSO_COOKIE, 300)], location=location)
            return True
        browser_cookies = cookies(handler)
        create = handler.command == 'GET' and path in ('/api/bootstrap', '/callback')
        if create:
            s.limit('bootstrap:' + handler.client_address[0], 300)
        dev, new_token = s.device(browser_cookies.get(COOKIE, ''), host, create)
        if handler.command == 'GET' and path == '/callback' and host in CLIENTS:
            callback(handler, query, browser_cookies, dev)
            return True
        if handler.command == 'GET' and path == '/api/bootstrap':
            respond(handler, s.bootstrap(dev), set_cookies=[cookie(new_token)] if new_token else [])
            return True
        if handler.command == 'GET' and path == '/api/health':
            respond(handler, {'status':'ok', 'service': 'CongoNet Account' if host.startswith('compte.') else 'CongoNet Console'})
            return True
        if handler.command == 'POST':
            data = read_json(handler, dev, host)
            s.limit('writes:' + dev['id'], 150)
            if host == 'compte.congo.cd' and path in ('/api/account/register','/api/account/login'):
                s.limit('authentication:' + handler.client_address[0], 40)
                action = s.register if path.endswith('register') else s.login
                token = action(dev, data, handler.headers.get('User-Agent', 'Navigateur'))
                respond(handler, {'ok':True}, set_cookies=[cookie(token)])
                return True
        if handler.command == 'POST' and path == '/api/account/switch':
            token = s.account_action(dev, None, 'switch', data)
            respond(handler, {'ok':True}, set_cookies=[cookie(token)])
            return True
        session = s.current(dev)
        user_id = session['user_id']
        if handler.command == 'GET':
            if path == '/api/account/sessions' and host == 'compte.congo.cd':
                with s.db() as connection:
                    rows = connection.execute('''SELECT s.id,s.label,s.created_at,s.last_seen,s.expires_at,s.revoked_at,d.host
                        FROM sessions s JOIN devices d ON d.id=s.device_id WHERE s.user_id=? ORDER BY s.created_at DESC LIMIT 100''', (user_id,)).fetchall()
                    result = [dict(row, current=row['id']==session['id'], active=bool(s.valid_session(connection,row['id']))) for row in rows]
                respond(handler, {'sessions':result})
            elif path == '/api/account/events' and host == 'compte.congo.cd':
                with s.db() as connection:
                    result = [dict(row) for row in connection.execute('SELECT event,created_at FROM audit_events WHERE user_id=? AND project_id IS NULL ORDER BY id DESC LIMIT 100', (user_id,))]
                respond(handler, {'events':result})
            elif host == 'console.congo.cd' and path == '/api/projects':
                respond(handler, {'projects':s.list_projects(user_id)})
            elif host == 'console.congo.cd' and path == '/api/organizations':
                respond(handler, {'organizations':s.organizations(user_id)})
            elif host == 'console.congo.cd' and path == '/api/domains/available':
                respond(handler, s.available(query.get('name',[''])[0]))
            elif host == 'console.congo.cd' and path == '/api/gpt/keys':
                from services.congogpt import api as gpt
                respond(handler, {'keys': gpt.list_keys(user_id), 'base': origin('gpt.congo.cd') + '/v1', 'model': gpt.MODEL, 'maximum': gpt.MAX_KEYS})
            elif host == 'console.congo.cd' and path == '/api/events':
                with s.db() as connection:
                    project_id = query.get('project_id', [''])[0]
                    s.project_for(connection, user_id, project_id)
                    result = [dict(row) for row in connection.execute('SELECT event,detail,created_at FROM audit_events WHERE project_id=? ORDER BY id DESC LIMIT 100', (project_id,))]
                respond(handler, {'events':result})
            else:
                raise s.Problem('Ressource introuvable.', 404)
        elif handler.command == 'POST':
            if path in ('/api/account/switch','/api/account/logout') or (host == 'compte.congo.cd' and path in ('/api/account/revoke','/api/account/logout-all','/api/account/profile')):
                token = s.account_action(dev, session, path.rsplit('/',1)[1], data)
                respond(handler, {'ok':True}, set_cookies=[cookie(token)] if token else [])
            elif host == 'compte.congo.cd' and path == '/api/account/password':
                s.limit('password:' + user_id, 10)
                s.change_password(session, data)
                respond(handler, {'ok':True})
            elif host == 'compte.congo.cd' and path == '/api/account/authorize':
                state, challenge = data.get('state',''), data.get('challenge','')
                if not isinstance(state, str) or not isinstance(challenge,str) or not re.fullmatch('[0-9a-f]{64}',state) or not re.fullmatch('[0-9a-f]{64}',challenge):
                    raise s.Problem('Demande de connexion invalide.')
                audience = data.get('audience', 'console.congo.cd')
                if not isinstance(audience, str) or audience not in CLIENTS:
                    raise s.Problem('Application non autorisée.', 403)
                code = s.uid()
                with s.db(True) as connection:
                    connection.execute('DELETE FROM auth_codes WHERE expires_at <= ?', (s.now(),))
                    connection.execute('INSERT INTO auth_codes VALUES (?,?,?,?,?)', (s.digest(code), session['id'], audience, challenge, s.now()+60))
                redirect = origin(audience) + '/callback'
                respond(handler, {'redirect':redirect + '?' + urlencode({'code':code,'state':state})})
            elif host == 'console.congo.cd' and path == '/api/projects':
                respond(handler, {'project_id':s.create_project(user_id,data)}, 201)
            elif host == 'console.congo.cd' and path == '/api/organizations':
                s.organization_action(user_id,data)
                respond(handler, {'ok':True})
            elif host == 'console.congo.cd' and path == '/api/gpt/keys':
                from services.congogpt import api as gpt
                s.limit('gpt-keys:' + user_id, 30)
                card, key = gpt.create_key(user_id, data.get('name'))
                respond(handler, dict(card, key=key), 201)  # la clé n'est donnée qu'ici, une seule fois
            elif host == 'console.congo.cd' and re.fullmatch(r'/api/gpt/keys/[A-Za-z0-9_-]{1,40}/revoke', path):
                from services.congogpt import api as gpt
                gpt.revoke_key(user_id, path.split('/')[4])
                respond(handler, {'ok':True})
            elif host == 'console.congo.cd' and re.fullmatch(r'/api/projects/[A-Za-z0-9_-]+/(update|reserve|check|publish|unpublish)',path):
                project_id, action = path.split('/')[3:5]
                result = {'ok':True}
                if action == 'update':
                    s.update_project(user_id,project_id,data)
                elif action == 'reserve':
                    s.reserve_domain(user_id,project_id,data)
                elif action == 'unpublish':
                    s.unpublish(user_id,project_id)
                else:
                    s.limit('check:' + user_id, 30)
                    result = gateway.check_project(user_id,project_id,action=='publish')
                respond(handler, result)
            else:
                raise s.Problem('Action introuvable.', 404)
        else:
            raise s.Problem('Méthode non acceptée.', 405)
    except s.Problem as error:
        respond(handler, {'error':error.message}, error.status)
    except (s.sqlite3.Error, OSError) as error:
        print(json.dumps({'service':'platform','level':'error','event':'request.failed','type':type(error).__name__}))
        respond(handler, {'error':'Service temporairement indisponible.'}, 503)
    return True
