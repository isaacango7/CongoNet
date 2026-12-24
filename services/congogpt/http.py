"""Congo GPT sur https://gpt.congo.cd : pages, et réponse du modèle transmise mot à mot.

Aucun compte n'est demandé et aucune conversation n'est gardée sur le serveur : l'historique vit
dans le navigateur de chacun. Le journal ne contient jamais le texte des questions ni des réponses.
"""
import json
import os
import re
import threading
import time
from urllib.parse import urlsplit, unquote
from services.platform import http as web
from services.platform import store as s
import congo_lan
from . import api
from . import engine

HOST = 'gpt.congo.cd'
ALIASES = ('congogpt.congo.cd', 'ia.congo.cd')
SITE = s.ROOT / 'sites/gpt'
STATIC = {'.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8', '.svg': 'image/svg+xml', '.png': 'image/png',
          '.webmanifest': 'application/manifest+json', '.html': 'text/html; charset=utf-8'}
RATE, RATE_SECONDS = 30, 300   # demandes par adresse et par période
_recent, _recent_lock = {}, threading.Lock()


def origin():
    port = os.environ.get('CONGO_WEB_PORT')
    return 'https://' + HOST + (':' + port if port and port != '443' else '')


def throttle(address):
    """Trente demandes par cinq minutes et par appareil : le modèle est partagé par tout le réseau."""
    now = time.monotonic()
    with _recent_lock:
        if len(_recent) > 5000:
            for key in [key for key, times in _recent.items() if not times or now - times[-1] > RATE_SECONDS]:
                del _recent[key]
        times = [moment for moment in _recent.get(address, ()) if now - moment < RATE_SECONDS]
        if len(times) >= RATE:
            _recent[address] = times
            raise engine.Problem('Beaucoup de demandes à la suite. Patientez une minute avant de continuer.', 429)
        times.append(now)
        _recent[address] = times


def read_json(h, maximum=400_000):
    if h.headers.get('Content-Type', '').split(';')[0] != 'application/json' or h.headers.get('Transfer-Encoding'):
        raise engine.Problem('JSON requis.', 415)
    try:
        size = int(h.headers.get('Content-Length', '0'))
    except ValueError:
        raise engine.Problem('Taille invalide.') from None
    if not 0 < size <= maximum:
        raise engine.Problem('Conversation trop longue pour être envoyée. Commencez une nouvelle discussion.', 413)
    raw = h.rfile.read(size)
    try:
        data = json.loads(raw) if len(raw) == size else None
    except (ValueError, UnicodeError):
        data = None
    if not isinstance(data, dict):
        raise engine.Problem('JSON invalide.')
    return data


def chat(h):
    """Réponse en flux (text/event-stream) : une ligne « data: {...} » par fragment."""
    data = read_json(h)
    messages = engine.clean(data.get('messages'))
    think = data.get('think') is True
    throttle(h.client_address[0])
    if not engine.ready():
        raise engine.Unavailable()

    started = [False]

    def send(event):
        if not started[0]:
            # En-têtes envoyés dès que possible : le navigateur sait tout de suite que la réponse arrive.
            h.send_response(200)
            h.send_header('Content-Type', 'text/event-stream; charset=utf-8')
            h.send_header('Cache-Control', 'no-store')
            h.send_header('X-Accel-Buffering', 'no')
            h.send_header('X-Content-Type-Options', 'nosniff')
            h.send_header('Connection', 'close')
            h.end_headers()
            h.close_connection = True
            started[0] = True
        h.wfile.write(b'data: ' + json.dumps(event, ensure_ascii=False, separators=(',', ':')).encode() + b'\n\n')
        h.wfile.flush()

    summary = {}
    try:
        send({'start': True})
        with engine.Turn(on_wait=lambda position: send({'wait': position})):
            for event in engine.stream(messages, think):
                send(event)
                if event.get('done'):
                    summary = event
    except engine.Problem as problem:
        if not started[0]:
            raise
        send({'error': problem.message})
    except OSError:
        pass  # le lecteur est parti (bouton Arrêter, page fermée) : la génération s'arrête avec lui
    if summary:
        print(json.dumps({'service': 'congogpt', 'event': 'chat', 'tokens': summary.get('tokens'), 'speed': summary.get('speed'),
                          'first_ms': summary.get('first_ms'), 'think': think}), flush=True)


def handle(h):
    host = h.headers.get('Host', '').split(':')[0].lower()
    if host in ALIASES:
        web.respond(h, b'', 308, location=origin() + h.path)
        return True
    if host != HOST:
        return False
    path = urlsplit(h.path).path
    get = h.command in ('GET', 'HEAD')
    if path == '/v1' or path.startswith('/v1/'):
        api.handle(h, path.rstrip('/'))  # API des développeurs : une clé à chaque appel, aucune session
        return True
    try:
        if '..' in unquote(path).split('/'):
            raise engine.Problem('Chemin refusé.', 403)
        if get and path == '/':
            web.respond(h, (SITE / 'index.html').read_bytes(), content_type=STATIC['.html'])
        elif get and path in ('/developpeurs', '/developers'):
            web.respond(h, (SITE / 'developpeurs.html').read_bytes(), content_type=STATIC['.html'])
        elif get and path == '/robots.txt':
            web.respond(h, b'User-agent: *\nAllow: /\nDisallow: /api/\n', content_type='text/plain; charset=utf-8')
        elif get and re.fullmatch(r'/[A-Za-z0-9_-]+\.(js|css|svg|png|webmanifest)', path):
            asset = SITE / path[1:]
            if not asset.is_file():
                raise engine.Problem('Ressource introuvable.', 404)
            web.respond(h, asset.read_bytes(), content_type=STATIC[asset.suffix])
        elif get and path in ('/CongoGPT.apk', '/downloads/CongoGPT.apk'):
            asset = s.ROOT / 'dist/CongoGPT.apk'
            if not asset.is_file():
                raise engine.Problem('Cette version n’est pas encore disponible.', 404)
            payload = asset.read_bytes()
            h.send_response(200)
            h.send_header('Content-Type', 'application/vnd.android.package-archive')
            h.send_header('Content-Length', str(len(payload)))
            h.send_header('Content-Disposition', 'attachment; filename="CongoGPT.apk"')
            h.send_header('Cache-Control', 'no-store')
            h.send_header('X-Content-Type-Options', 'nosniff')
            h.end_headers()
            if h.command != 'HEAD':
                h.wfile.write(payload)
        elif get and path == '/api/health':
            version = s.ROOT / 'dist/CongoGPT.version'
            web.respond(h, {'service': 'Congo GPT', 'network': 'CongoNet', 'ready': engine.ready(), 'model': 'Qwen3 0.6B',
                            'max_message': engine.MAX_MESSAGE, 'android': version.read_text().strip() if version.is_file() else '',
                            'address': congo_lan.address()})
        elif h.command == 'POST' and path == '/api/chat':
            if h.headers.get('Origin', '') != origin():
                raise engine.Problem('Origine de requête refusée.', 403)
            chat(h)
        else:
            raise engine.Problem('Ressource introuvable.', 404)
    except engine.Problem as problem:
        web.respond(h, {'error': problem.message}, problem.status)
    except OSError as error:
        print(json.dumps({'service': 'congogpt', 'error': type(error).__name__}), flush=True)
    return True
