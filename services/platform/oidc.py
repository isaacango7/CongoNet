"""CongoNet OpenID Connect provider: Authorization Code + PKCE for registered clients."""
import base64
import hashlib
import html
import json
import os
import re
import secrets
import time
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from congo_config import PKI
from . import store as s
from .http import COOKIE, cookie, cookies, origin, read_json, respond

ISSUER = 'https://auth.congo.cd'
ACCESS_SECONDS = 600
REFRESH_SECONDS = 30 * 86400
ALLOWED_SCOPES = {'openid', 'profile', 'email', 'offline_access'}


def b64(value):
    return base64.urlsafe_b64encode(value).rstrip(b'=').decode()


def key_path():
    return os.environ.get('CONGO_OIDC_KEY', str(PKI / 'congo-oidc-signing.pem'))


def private_key():
    path = key_path()
    try:
        mode = os.stat(path).st_mode & 0o777
        if mode & 0o077:
            raise s.Problem('Les permissions de la clé OIDC doivent être limitées à son propriétaire.', 503)
        with open(path, 'rb') as stream:
            key = serialization.load_pem_private_key(stream.read(), password=None)
    except FileNotFoundError:
        raise s.Problem('La clé de signature OIDC doit être configurée par l’opérateur.', 503)
    except (ValueError, TypeError, OSError):
        raise s.Problem('La clé de signature OIDC est indisponible.', 503)
    if not isinstance(key, rsa.RSAPrivateKey) or key.key_size < 2048:
        raise s.Problem('La clé OIDC doit être RSA d’au moins 2048 bits.', 503)
    return key


def key_id(key):
    public = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return b64(hashlib.sha256(public).digest()[:12])


def jwks():
    key = private_key().public_key().public_numbers()
    return {'keys': [{'kty': 'RSA', 'use': 'sig', 'alg': 'RS256', 'kid': key_id(private_key()), 'n': b64(key.n.to_bytes((key.n.bit_length()+7)//8, 'big')), 'e': b64(key.e.to_bytes((key.e.bit_length()+7)//8, 'big'))}]}


def sign(claims):
    key = private_key()
    header = {'typ': 'JWT', 'alg': 'RS256', 'kid': key_id(key)}
    signing_input = b64(json.dumps(header, separators=(',', ':')).encode()) + '.' + b64(json.dumps(claims, separators=(',', ':')).encode())
    signature = key.sign(signing_input.encode(), padding.PKCS1v15(), hashes.SHA256())
    return signing_input + '.' + b64(signature)


def verify_access(token):
    try:
        head, body, signature = token.split('.')
        header = json.loads(base64.urlsafe_b64decode(head + '=' * (-len(head) % 4)))
        claims = json.loads(base64.urlsafe_b64decode(body + '=' * (-len(body) % 4)))
        key = private_key()
        if header.get('alg') != 'RS256' or header.get('kid') != key_id(key):
            raise ValueError()
        key.public_key().verify(base64.urlsafe_b64decode(signature + '=' * (-len(signature) % 4)), (head + '.' + body).encode(), padding.PKCS1v15(), hashes.SHA256())
        if claims.get('iss') != ISSUER or claims.get('aud') not in {row['client_id'] for row in client_rows()} or claims.get('exp', 0) <= s.now():
            raise ValueError()
        with s.db() as connection:
            if not s.valid_session(connection, claims.get('sid')):
                raise ValueError()
        return claims
    except Exception:
        raise s.Problem('Jeton invalide ou expiré.', 401)


def client_rows():
    with s.db() as connection:
        return [dict(row) for row in connection.execute('SELECT * FROM oidc_clients')]


def get_client(client_id, redirect_uri):
    with s.db() as connection:
        row = connection.execute('SELECT * FROM oidc_clients WHERE client_id=?', (client_id,)).fetchone()
    if not row or redirect_uri not in json.loads(row['redirect_uris']):
        raise s.Problem('Client ou URL de retour non enregistré.', 400)
    return dict(row)


def html_page(title, content):
    body = f'''<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(title)} · CongoNet</title><link rel="stylesheet" href="/oauth.css"></head><body><main><div class="brand">CongoNet<span>Account</span></div>{content}<p id="message" role="status"></p></main><script src="/oauth.js"></script></body></html>'''
    return body


def render_login(next_url):
    safe_next = html.escape(next_url, quote=True)
    return html_page('Connexion', f'''<section><p class="eyebrow">IDENTITÉ CONGO</p><h1>Se connecter</h1><p>Connectez-vous pour autoriser cette application.</p><form id="login" data-next="{safe_next}"><label>Identifiant congolais<input name="username" autocomplete="username" required></label><label>Mot de passe<input type="password" name="password" autocomplete="current-password" required></label><button>Continuer</button></form></section>''')


def render_consent(client, scopes, request_id, accounts, dev):
    account = s.public_user(s.current(dev))
    visible = {'profile': 'Nom et identité congolaise', 'email': 'Adresse congo.cd', 'openid': 'Identifiant congolais', 'offline_access': 'Session persistante'}
    items = ''.join(f'<li>{html.escape(visible[scope])}</li>' for scope in sorted(scopes) if scope in visible)
    switcher = ''
    if len(accounts) > 1:
        switcher = '<label>Compte <select id="account">' + ''.join(f'<option value="{html.escape(a["session_id"], quote=True)}"{" selected" if a["session_id"] == s.current(dev)["id"] else ""}>{html.escape(a["first_name"]+" "+a["last_name"]+" · "+a["email"])}</option>' for a in accounts) + '</select></label>'
    return html_page('Autorisation', f'''<section><p class="eyebrow">AUTORISATION</p><h1>{html.escape(client['display_name'])}</h1><p>Cette application demande l’accès à votre compte congolais :</p><ul>{items}</ul><p class="identity">{html.escape(account['first_name']+' '+account['last_name'])} · {html.escape(account['email'])}</p>{switcher}<div class="actions"><button id="approve" data-request="{html.escape(request_id, quote=True)}">Continuer</button><button class="secondary" id="deny" data-request="{html.escape(request_id, quote=True)}">Annuler</button></div></section>''')


def redirect_with(uri, params):
    split = urlsplit(uri)
    query = parse_qs(split.query)
    query.update({key: [value] for key, value in params.items()})
    return urlunsplit((split.scheme, split.netloc, split.path, urlencode(query, doseq=True), split.fragment))


def request_body(handler):
    if handler.headers.get('Transfer-Encoding'):
        raise s.Problem('Transfert non accepté.', 400)
    length = int(handler.headers.get('Content-Length', '0'))
    if not 1 <= length <= 16384:
        raise s.Problem('Requête vide ou trop volumineuse.', 413)
    raw = handler.rfile.read(length)
    content_type = handler.headers.get('Content-Type', '').split(';')[0]
    if content_type == 'application/x-www-form-urlencoded':
        return {k: v[0] for k, v in parse_qs(raw.decode(), keep_blank_values=True).items()}
    if content_type == 'application/json':
        try:
            value = json.loads(raw)
        except (ValueError, UnicodeError):
            raise s.Problem('JSON invalide.', 400)
        if isinstance(value, dict): return value
    raise s.Problem('Format de requête invalide.', 415)


def issue_tokens(client_id, user_id, session_id, scopes, nonce=''):
    with s.db() as connection:
        row = connection.execute('SELECT username,first_name,last_name FROM users WHERE id=?', (user_id,)).fetchone()
        session = s.valid_session(connection, session_id)
    if not row or not session:
        raise s.Problem('La session congolaise a été révoquée.', 401)
    now = s.now()
    claims = {'iss': ISSUER, 'sub': user_id, 'aud': client_id, 'iat': now, 'exp': now + ACCESS_SECONDS, 'sid': session_id, 'scope': ' '.join(scopes)}
    access = sign(claims)
    result = {'access_token': access, 'token_type': 'Bearer', 'expires_in': ACCESS_SECONDS, 'scope': ' '.join(scopes)}
    if 'openid' in scopes:
        identity = dict(claims, auth_time=session['created_at'])
        if nonce: identity['nonce'] = nonce
        if 'profile' in scopes: identity.update(name=row['first_name'] + ' ' + row['last_name'], given_name=row['first_name'], family_name=row['last_name'], preferred_username=row['username'])
        if 'email' in scopes: identity.update(email=row['username'] + '@congo.cd', email_verified=True)
        result['id_token'] = sign(identity)
    if 'offline_access' in scopes:
        refresh = secrets.token_urlsafe(48)
        with s.db(True) as connection:
            connection.execute('INSERT INTO oidc_refresh_tokens VALUES(?,?,?,?,?,?,?,NULL,NULL)', (s.digest(refresh), client_id, user_id, session_id, ' '.join(scopes), now, now + REFRESH_SECONDS))
        result['refresh_token'] = refresh
    return result


def handle(handler):
    host = handler.headers.get('Host', '').split(':')[0].lower()
    if host != 'auth.congo.cd': return False
    parsed = urlsplit(handler.path)
    path, query = parsed.path, parse_qs(parsed.query)
    try:
        if handler.command == 'GET' and path == '/.well-known/openid-configuration':
            respond(handler, {'issuer': ISSUER, 'authorization_endpoint': ISSUER+'/oauth/authorize', 'token_endpoint': ISSUER+'/oauth/token', 'userinfo_endpoint': ISSUER+'/oauth/userinfo', 'jwks_uri': ISSUER+'/oauth/jwks', 'revocation_endpoint': ISSUER+'/oauth/revoke', 'response_types_supported':['code'], 'grant_types_supported':['authorization_code','refresh_token'], 'subject_types_supported':['public'], 'id_token_signing_alg_values_supported':['RS256'], 'scopes_supported':sorted(ALLOWED_SCOPES), 'token_endpoint_auth_methods_supported':['none'], 'code_challenge_methods_supported':['S256']})
            return True
        if handler.command == 'GET' and path == '/oauth/jwks': respond(handler, jwks()); return True
        browser_cookies = cookies(handler)
        create = handler.command == 'GET' and path in ('/oauth/authorize','/oauth/bootstrap')
        dev, new_token = s.device(browser_cookies.get(COOKIE, ''), host, create)
        set_cookie = [cookie(new_token)] if new_token else []
        if handler.command == 'GET' and path == '/oauth/bootstrap':
            respond(handler, s.bootstrap(dev), set_cookies=set_cookie); return True
        if handler.command == 'GET' and path in ('/oauth.css','/oauth.js'):
            asset = s.ROOT / 'services/platform' / ('oidc.css' if path.endswith('.css') else 'oidc.js')
            content = asset.read_bytes()
            respond(handler, content, content_type='text/css; charset=utf-8' if path.endswith('.css') else 'text/javascript; charset=utf-8')
            return True
        if handler.command == 'GET' and path == '/oauth/authorize':
            if query.get('response_type') != ['code']:
                raise s.Problem('Seul Authorization Code est accepté.', 400)
            client_id = query.get('client_id', [''])[0]
            redirect_uri = query.get('redirect_uri', [''])[0]
            client = get_client(client_id, redirect_uri)
            challenge = query.get('code_challenge', [''])[0]
            if query.get('code_challenge_method') != ['S256'] or not re.fullmatch(r'[A-Za-z0-9_-]{43,128}', challenge): raise s.Problem('PKCE S256 requis.', 400)
            state, nonce = query.get('state', [''])[0], query.get('nonce', [''])[0]
            if not 16 <= len(state) <= 512 or not 16 <= len(nonce) <= 512: raise s.Problem('State et nonce sont obligatoires.', 400)
            scopes = set(query.get('scope', ['openid'])[0].split())
            if 'openid' not in scopes or not scopes.issubset(ALLOWED_SCOPES) or not scopes.issubset(set(json.loads(client['allowed_scopes']))): raise s.Problem('Scopes non autorisés.', 400)
            session = s.current(dev, False)
            if not session:
                next_url = ISSUER + handler.path
                respond(handler, render_login(next_url), content_type='text/html; charset=utf-8', set_cookies=set_cookie); return True
            with s.db(True) as connection:
                connection.execute('DELETE FROM oidc_requests WHERE expires_at<=?', (s.now(),))
                request_id = s.uid()
                connection.execute('INSERT INTO oidc_requests VALUES(?,?,?,?,?,?,?,?,?,?)', (request_id, client_id, session['user_id'], session['id'], redirect_uri, state, nonce, challenge, ' '.join(sorted(scopes)), s.now()+300))
                consent = connection.execute('SELECT scopes FROM oidc_consents WHERE user_id=? AND client_id=?', (session['user_id'], client_id)).fetchone()
            # Consent remains visible for each authorization; stored consent is an audit record only.
            respond(handler, render_consent(client, scopes, request_id, s.bootstrap(dev)['accounts'], dev), content_type='text/html; charset=utf-8', set_cookies=set_cookie); return True
        if handler.command == 'POST' and path in ('/oauth/login','/oauth/consent','/oauth/switch'):
            data = request_body(handler)
            if handler.headers.get('Origin') != origin(host) or not s.hmac.compare_digest(handler.headers.get('X-CSRF-Token','').encode(), (dev or {}).get('csrf','').encode()): raise s.Problem('Vérification de sécurité échouée.', 403)
            if path == '/oauth/login':
                s.limit('oidc-login:' + handler.client_address[0], 20)
                token = s.login(dev, data, handler.headers.get('User-Agent','CongoNet Browser'))
                respond(handler, {'ok':True}, set_cookies=[cookie(token)]); return True
            session = s.current(dev)
            if path == '/oauth/switch':
                token = s.account_action(dev, None, 'switch', data)
                respond(handler, {'ok':True}, set_cookies=[cookie(token)]); return True
            request_id = data.get('request_id')
            decision = data.get('decision')
            with s.db(True) as connection:
                request = connection.execute('SELECT * FROM oidc_requests WHERE id=? AND user_id=? AND expires_at>?', (request_id, session['user_id'], s.now())).fetchone()
                if not request: raise s.Problem('Demande expirée. Recommencez.', 400)
                connection.execute('DELETE FROM oidc_requests WHERE id=?', (request_id,))
                if decision == 'allow':
                    code = secrets.token_urlsafe(40)
                    connection.execute('INSERT INTO oidc_codes VALUES(?,?,?,?,?,?,?,?,?,NULL)', (s.digest(code), request['client_id'], request['user_id'], request['session_id'], request['redirect_uri'], request['nonce'], request['code_challenge'], request['scopes'], s.now()+120))
                    connection.execute('INSERT OR REPLACE INTO oidc_consents VALUES(?,?,?,?)', (request['user_id'], request['client_id'], request['scopes'], s.now()))
                elif decision != 'deny': raise s.Problem('Décision invalide.', 400)
            params = {'state':request['state']} if decision == 'allow' else {'error':'access_denied','state':request['state']}
            if decision == 'allow': params['code'] = code
            respond(handler, {'redirect':redirect_with(request['redirect_uri'], params)}); return True
        if handler.command == 'POST' and path == '/oauth/token':
            form = request_body(handler)
            client_id = form.get('client_id','')
            if handler.headers.get('Authorization','').lower().startswith('basic ') or form.get('client_secret'):
                raise s.Problem('Client public : aucune authentification par secret.', 401)
            grant = form.get('grant_type')
            if grant == 'authorization_code':
                client = get_client(client_id, form.get('redirect_uri',''))
                verifier = form.get('code_verifier','')
                if not re.fullmatch(r'[A-Za-z0-9._~-]{43,128}', verifier): raise s.Problem('Code verifier PKCE invalide.', 400)
                challenge = b64(hashlib.sha256(verifier.encode()).digest())
                with s.db(True) as connection:
                    row = connection.execute('SELECT * FROM oidc_codes WHERE code_hash=? AND client_id=? AND redirect_uri=? AND used_at IS NULL AND expires_at>?', (s.digest(form.get('code','')),client_id,form.get('redirect_uri',''),s.now())).fetchone()
                    if not row or not s.hmac.compare_digest(row['code_challenge'], challenge): raise s.Problem('Code invalide ou PKCE refusé.', 400)
                    if not s.valid_session(connection,row['session_id']): raise s.Problem('Session congolaise révoquée.', 401)
                    connection.execute('UPDATE oidc_codes SET used_at=? WHERE code_hash=? AND used_at IS NULL', (s.now(),row['code_hash']))
                result = issue_tokens(client_id, row['user_id'], row['session_id'], row['scopes'].split(), row['nonce'])
                respond(handler, result); return True
            if grant == 'refresh_token':
                refresh = form.get('refresh_token','')
                reused = False
                with s.db(True) as connection:
                    row = connection.execute('SELECT * FROM oidc_refresh_tokens WHERE token_hash=? AND client_id=?', (s.digest(refresh),client_id)).fetchone()
                    if row and row['revoked_at'] is not None:
                        # A reused rotated token signals theft: revoke the active family.
                        connection.execute('UPDATE oidc_refresh_tokens SET revoked_at=? WHERE user_id=? AND client_id=? AND revoked_at IS NULL', (s.now(),row['user_id'],client_id))
                        reused = True
                    elif not row or row['expires_at'] <= s.now() or not s.valid_session(connection,row['session_id']): raise s.Problem('Refresh token invalide ou révoqué.', 401)
                    else:
                        connection.execute('UPDATE oidc_refresh_tokens SET revoked_at=? WHERE token_hash=?', (s.now(),row['token_hash']))
                if reused: raise s.Problem('Refresh token réutilisé; reconnexion requise.', 401)
                result = issue_tokens(client_id, row['user_id'], row['session_id'], row['scopes'].split())
                if result.get('refresh_token'):
                    with s.db(True) as connection:
                        connection.execute('UPDATE oidc_refresh_tokens SET replaced_by=? WHERE token_hash=?', (s.digest(result['refresh_token']),row['token_hash']))
                respond(handler, result); return True
            raise s.Problem('Grant non pris en charge.', 400)
        if handler.command == 'GET' and path == '/oauth/userinfo':
            auth = handler.headers.get('Authorization','')
            if not auth.startswith('Bearer '): raise s.Problem('Bearer token requis.', 401)
            claims = verify_access(auth[7:])
            with s.db() as connection: user = connection.execute('SELECT username,first_name,last_name FROM users WHERE id=?', (claims['sub'],)).fetchone()
            data = {'sub':claims['sub']}
            scopes = set(claims.get('scope','').split())
            if 'profile' in scopes: data.update(name=user['first_name']+' '+user['last_name'],given_name=user['first_name'],family_name=user['last_name'],preferred_username=user['username'])
            if 'email' in scopes: data.update(email=user['username']+'@congo.cd',email_verified=True)
            respond(handler, data); return True
        if handler.command == 'POST' and path == '/oauth/revoke':
            form = request_body(handler)
            with s.db(True) as connection:
                connection.execute('UPDATE oidc_refresh_tokens SET revoked_at=? WHERE token_hash=? AND client_id=? AND revoked_at IS NULL', (s.now(),s.digest(form.get('token','')),form.get('client_id','')))
            respond(handler, {}); return True
        raise s.Problem('Ressource OIDC introuvable.', 404)
    except s.Problem as error:
        if path == '/oauth/token':
            respond(handler, {'error':'invalid_grant' if error.status in (400,401) else 'server_error','error_description':error.message}, error.status)
        else:
            respond(handler, {'error':error.message}, error.status)
    except (s.sqlite3.Error, OSError, ValueError) as error:
        print(json.dumps({'service':'oidc','level':'error','event':'request.failed','type':type(error).__name__}))
        respond(handler, {'error':'Service d’identité temporairement indisponible.'}, 503)
    return True
