"""API CongoChat : jeton porteur pour les actions, cookie en lecture seule pour afficher les médias."""
import json
import os
import re
import time
from urllib.parse import parse_qs, urlsplit, unquote
from services.platform import http as web
from services.platform import store as s
from . import store as f
from . import social, rtc, phone

HOSTS = ('congochat.congo.cd', 'chat.congo.cd')
SITE = s.ROOT / 'sites/chat'
STATIC = {'.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8', '.svg': 'image/svg+xml', '.png': 'image/png',
          '.webmanifest': 'application/manifest+json', '.html': 'text/html; charset=utf-8'}
INLINE = {'image/jpeg', 'image/png', 'image/webp', 'image/gif', 'video/mp4', 'video/webm', 'audio/mpeg', 'audio/ogg', 'audio/wav',
          'audio/webm', 'audio/mp4', 'audio/aac', 'audio/x-m4a', 'application/pdf'}
COOKIE = 'congochat_media'
LONG_POLL = 25


def body(h, maximum=16384):
    if h.headers.get('Transfer-Encoding'):
        raise s.Problem('Encodage refusé.', 400)
    try:
        size = int(h.headers.get('Content-Length', '0'))
    except ValueError:
        raise s.Problem('Taille invalide.')
    if not 0 < size <= maximum:
        raise s.Problem('Requête vide ou trop volumineuse.', 413)
    raw = h.rfile.read(size)
    if len(raw) != size:
        raise s.Problem('Transfert interrompu.')
    return raw


def json_body(h, maximum=65536):
    if h.headers.get('Content-Type', '').split(';')[0] != 'application/json':
        raise s.Problem('JSON requis.', 415)
    try:
        result = json.loads(body(h, maximum))
        if not isinstance(result, dict):
            raise ValueError()
        return result
    except (ValueError, UnicodeError):
        raise s.Problem('JSON invalide.')


def media_cookie(token, clear=False):
    return f'{COOKIE}={"" if clear else token}; Path=/api/; HttpOnly; Secure; SameSite=Strict; Max-Age={0 if clear else 7 * 86400}'


def cookie_token(h):
    for part in h.headers.get('Cookie', '').split(';'):
        name, _, value = part.strip().partition('=')
        if name == COOKIE:
            return value
    return ''


def send_file(h, payload, mime, download=''):
    """Fichier privé, avec lecture partielle (indispensable pour lire audio et vidéo dans Safari)."""
    total = len(payload)
    start, end, status = 0, total - 1, 200
    match = re.fullmatch(r'bytes=(\d*)-(\d*)', h.headers.get('Range', '').strip())
    if match and total and (match.group(1) or match.group(2)):
        if match.group(1):
            start = int(match.group(1))
            end = min(int(match.group(2)), total - 1) if match.group(2) else total - 1
        else:
            start = max(0, total - int(match.group(2)))
        if start > end or start >= total:
            h.send_response(416)
            h.send_header('Content-Range', f'bytes */{total}')
            h.send_header('Content-Length', '0')
            h.end_headers()
            return
        status = 206
    chunk = payload[start:end + 1]
    h.send_response(status)
    h.send_header('Content-Type', mime)
    h.send_header('Content-Length', str(len(chunk)))
    h.send_header('Accept-Ranges', 'bytes')
    if status == 206:
        h.send_header('Content-Range', f'bytes {start}-{end}/{total}')
    h.send_header('Cache-Control', 'private, max-age=604800, immutable')
    h.send_header('X-Content-Type-Options', 'nosniff')
    h.send_header('Content-Security-Policy', "default-src 'none'; sandbox")
    if download or mime not in INLINE:
        safe = re.sub(r'[^A-Za-z0-9._ -]', '_', download or 'fichier')[:120]
        h.send_header('Content-Disposition', f'attachment; filename="{safe}"')
    h.end_headers()
    if h.command != 'HEAD':
        h.wfile.write(chunk)


def wait_for_news(user, cursor, background):
    """Attente longue : répond dès qu'un événement, une saisie ou un appel arrive."""
    mark, deadline, touched = f.pulse(user), time.monotonic() + LONG_POLL, time.monotonic()
    while time.monotonic() < deadline:
        if f.pulse(user) != mark or f.has_events(user, cursor):
            return
        if not background and time.monotonic() - touched > 8:
            f.touch(user)
            touched = time.monotonic()
        time.sleep(0.35)


def handle(h):
    host = h.headers.get('Host', '').split(':')[0].lower()
    if host not in HOSTS:
        return False
    parsed = urlsplit(h.path)
    path, query = parsed.path, parse_qs(parsed.query)

    def arg(name, default=''):
        return query.get(name, [default])[0]

    def number(name, default=0):
        try:
            return int(arg(name, str(default)))
        except ValueError:
            raise s.Problem('Paramètre invalide.')

    try:
        if '..' in unquote(path).split('/'):
            raise s.Problem('Chemin refusé.', 403)
        get = h.command in ('GET', 'HEAD')

        # ----- pages et fichiers publics
        if get and path in ('/', '/callback'):
            web.respond(h, (SITE / 'index.html').read_bytes(), content_type=STATIC['.html'])
            return True
        if get and path in ('/download', '/download/'):
            web.respond(h, (SITE / 'download.html').read_bytes(), content_type=STATIC['.html'])
            return True
        if get and path == '/robots.txt':
            web.respond(h, b'User-agent: *\nAllow: /\nDisallow: /api/\nDisallow: /callback\nSitemap: https://congochat.congo.cd/sitemap.xml\n', content_type='text/plain; charset=utf-8')
            return True
        if get and path == '/sitemap.xml':
            web.respond(h, b'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://congochat.congo.cd/</loc></url><url><loc>https://congochat.congo.cd/download</loc></url></urlset>', content_type='application/xml; charset=utf-8')
            return True
        if get and re.fullmatch(r'/[A-Za-z0-9_-]+\.(js|css|svg|png|webmanifest)', path):
            asset = SITE / path[1:]
            if not asset.is_file():
                raise s.Problem('Ressource introuvable.', 404)
            web.respond(h, asset.read_bytes(), content_type=STATIC[asset.suffix])
            return True
        if get and path in ('/downloads/CongoChat.apk', '/downloads/CongoChat-mac.zip', '/CongoChat.apk'):
            filename = path.rsplit('/', 1)[1]
            asset = s.ROOT / 'dist' / filename
            if not asset.is_file():
                raise s.Problem('Cette version n’est pas encore disponible.', 404)
            send_file(h, asset.read_bytes(), 'application/vnd.android.package-archive' if filename.endswith('.apk') else 'application/zip', filename)
            return True
        if get and path == '/api/health':
            version = (s.ROOT / 'dist/CongoChat.version')
            web.respond(h, {'service': 'CongoChat', 'version': 2, 'network': 'CongoNet', 'android': version.read_text().strip() if version.is_file() else ''})
            return True

        # ----- contrôle d'origine puis session
        origin = h.headers.get('Origin', '')
        expected = 'https://congochat.congo.cd'
        if os.environ.get('CONGO_WEB_PORT') and os.environ['CONGO_WEB_PORT'] != '443':
            expected += ':' + os.environ['CONGO_WEB_PORT']
        if origin and origin != expected:
            raise s.Problem('Origine de requête refusée.', 403)
        # ----- connexion par numéro de téléphone
        app = h.headers.get('X-CongoChat-App', '')
        if h.command == 'POST' and path == '/api/auth/check':
            s.limit('congochat-check:' + h.client_address[0], 60, 600)
            web.respond(h, phone.check(json_body(h)))
            return True
        if h.command == 'POST' and path == '/api/auth/register':
            # Deux façons de créer un compte :
            # - l'application Android, qui prouve le numéro sur la carte SIM (un navigateur envoie toujours
            #   « Origin » : sa demande est refusée) ;
            # - un code d'invitation remis par l'administrateur du réseau, que le serveur vérifie lui-même,
            #   donc accepté de n'importe quel appareil.
            data = json_body(h)
            native = app.startswith('android/') and not origin
            if not native and data.get('proof') != 'invite':
                raise s.Problem('Créez votre compte depuis l’application CongoChat pour Android, qui vérifie votre numéro sur la carte SIM, ou avec un code d’invitation de l’administrateur de votre réseau.', 403)
            s.limit('congochat-register-ip:' + h.client_address[0], 20, 3600)
            agent = h.headers.get('User-Agent', '')
            result = phone.register(data, 'android' if native or 'CongoChatAndroid/' in agent else 'web', agent)
            web.respond(h, result, 201, set_cookies=[media_cookie(result['token'])])
            return True
        if h.command == 'POST' and path == '/api/auth/login':
            s.limit('congochat-login-ip:' + h.client_address[0], 40, 900)
            result = phone.login(json_body(h), 'android' if app.startswith('android/') and not origin else 'web', h.headers.get('User-Agent', ''))
            web.respond(h, result, set_cookies=[media_cookie(result['token'])])
            return True
        auth = h.headers.get('Authorization', '')
        token = auth[7:] if auth.startswith('Bearer ') else ''
        # Le cookie ne sert qu'à afficher les médias (<img>, <video>) : lecture seule, jamais une action.
        if not token and get and re.match(r'/api/(media|avatar|thread-avatar|status-media|post-media)/', path):
            token = cookie_token(h)
        user = f.authenticate(token)

        # ----- lecture
        if get and path == '/api/sync':
            cursor = number('cursor')
            background = arg('background') == '1'
            if cursor >= 0 and 0 < number('wait') <= 60:
                wait_for_news(user, cursor, background)
            web.respond(h, f.sync(user, cursor, background))
        elif get and path.startswith('/api/thread/') and path.endswith('/messages'):
            thread_id = path[len('/api/thread/'):-len('/messages')].strip('/')
            web.respond(h, f.thread_messages(user, thread_id, number('before'), number('limit', 60), arg('kinds')))
        elif get and path == '/api/search':
            web.respond(h, f.search(user, arg('q')))
        elif get and path == '/api/starred':
            web.respond(h, f.starred(user))
        elif get and path == '/api/users':
            s.limit('congochat-directory:' + user, 240, 60)
            web.respond(h, f.users(user, arg('q')))
        elif get and path == '/api/devices':
            web.respond(h, phone.devices(user, token))
        elif get and path == '/api/feed':
            web.respond(h, social.feed(user, arg('before'), arg('videos', '0') == '1'))

        # ----- médias
        elif get and path.startswith('/api/post-media/'):
            pid = path.rsplit('/', 1)[1]
            with s.db() as c:
                post = social.post_for(c, user, pid)
                thumb = arg('thumb', '0') == '1'
                filename = post['thumb_path'] if thumb else post['media_path']
                if not filename:
                    raise s.Problem('Média introuvable.', 404)
                payload = f.media_file(filename).read_bytes()
                mime = 'image/jpeg' if thumb or post['kind'] == 'image' else 'video/mp4'
            send_file(h, payload, mime)
        elif get and path.startswith('/api/status-media/'):
            with s.db() as c:
                row = f.status_for(c, user, path.rsplit('/', 1)[1])
                if not row['media_path']:
                    raise s.Problem('Média introuvable.', 404)
                payload = f.media_file(row['media_path']).read_bytes()
            send_file(h, payload, row['mime'])
        elif get and path.startswith('/api/avatar/'):
            target = path.rsplit('/', 1)[1]
            with s.db() as c:
                if not f.profile(c, target, user).get('avatar_version'):
                    raise s.Problem('Photo indisponible.', 404)
                photo = c.execute('SELECT avatar FROM congochat_profiles WHERE user_id=?', (target,)).fetchone()
                if not photo or not photo[0]:
                    raise s.Problem('Photo indisponible.', 404)
            send_file(h, photo[0], 'image/jpeg')
        elif get and path.startswith('/api/thread-avatar/'):
            with s.db() as c:
                f.member(c, user, path.rsplit('/', 1)[1])
                photo = c.execute('SELECT avatar FROM congochat_threads WHERE id=?', (path.rsplit('/', 1)[1],)).fetchone()
                if not photo or not photo[0]:
                    raise s.Problem('Photo indisponible.', 404)
            send_file(h, photo[0], 'image/jpeg')
        elif get and path.startswith('/api/media/'):
            mid = path.rsplit('/', 1)[1]
            with s.db() as c:
                row = c.execute('SELECT * FROM congochat_messages WHERE id=?', (mid,)).fetchone()
                if not row:
                    raise s.Problem('Fichier introuvable.', 404)
                f.member(c, user, row['thread_id'])
                if not row['media_path'] or row['deleted_at']:
                    raise s.Problem('Fichier supprimé ou expiré.', 410)
                payload = f.media_file(row['media_path']).read_bytes()
            mime = row['mime'] if row['mime'] in INLINE else 'application/octet-stream'
            send_file(h, payload, mime, row['filename'] if arg('download') == '1' or mime not in INLINE else '')

        # ----- envois de fichiers
        elif h.command == 'POST' and path == '/api/upload':
            s.limit('congochat-upload:' + user, 300, 3600)
            h.connection.settimeout(180)
            web.respond(h, f.upload(user, arg('thread'), arg('client'), arg('name', 'fichier'), h.headers.get('Content-Type', 'application/octet-stream').split(';')[0],
                                    body(h, f.MAX_MEDIA), arg('caption'), arg('reply'), arg('meta')), 201)
        elif h.command == 'POST' and path == '/api/status-upload':
            s.limit('congochat-status-upload:' + user, 60, 3600)
            h.connection.settimeout(180)
            web.respond(h, f.status_upload(user, arg('client'), arg('body'), body(h, social.MAX_POST), h.headers.get('Content-Type', '').split(';')[0]), 201)
        elif h.command == 'POST' and path == '/api/post-upload':
            s.limit('congochat-post-upload:' + user, 60, 3600)
            h.connection.settimeout(180)
            web.respond(h, social.publish(user, arg('client'), arg('body'), body(h, f.MAX_MEDIA), h.headers.get('Content-Type', '').split(';')[0]), 201)
        elif h.command == 'POST' and path == '/api/avatar':
            web.respond(h, f.set_avatar(user, body(h, 256 * 1024)))
        elif h.command == 'POST' and path == '/api/avatar-remove':
            web.respond(h, f.remove_avatar(user))
        elif h.command == 'POST' and path == '/api/thread-avatar':
            web.respond(h, f.set_thread_avatar(user, arg('thread'), body(h, 256 * 1024)))

        # ----- appels, publications, session
        elif h.command == 'POST' and path == '/api/rtc':
            s.limit('congochat-rtc:' + user, 900, 60)
            web.respond(h, rtc.exchange(user, json_body(h, 256 * 1024)))
        elif h.command == 'POST' and path.startswith('/api/post-'):
            s.limit('congochat-social:' + user, 300, 60)
            web.respond(h, social.action(user, path.removeprefix('/api/'), json_body(h)))
        elif h.command == 'POST' and path == '/api/media-session':
            web.respond(h, {'ok': True}, set_cookies=[media_cookie(token)])
        elif h.command == 'POST' and path == '/api/logout':
            web.respond(h, phone.logout(token), set_cookies=[media_cookie('', clear=True)])
        elif h.command == 'POST' and path == '/api/device-remove':
            web.respond(h, phone.remove_device(user, json_body(h)))
        elif h.command == 'POST' and path == '/api/pin':
            web.respond(h, phone.change_pin(user, token, json_body(h)))
        elif h.command == 'POST' and path == '/api/contacts':
            s.limit('congochat-contacts:' + user, 60, 3600)
            web.respond(h, phone.sync_contacts(user, json_body(h, 2 * 1024 * 1024)))
        elif h.command == 'POST' and path.startswith('/api/'):
            s.limit('congochat-write:' + user, 1800, 60)
            web.respond(h, f.action(user, path.removeprefix('/api/'), json_body(h)))
        else:
            raise s.Problem('Ressource introuvable.', 404)
    except s.Problem as e:
        web.respond(h, {'error': e.message}, e.status)
    except (OSError, s.sqlite3.Error) as e:
        print(json.dumps({'service': 'congochat', 'error': type(e).__name__}))
        try:
            web.respond(h, {'error': 'Service indisponible.'}, 503)
        except OSError:
            pass
    return True
