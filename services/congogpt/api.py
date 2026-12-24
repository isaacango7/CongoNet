"""API de Congo GPT pour les développeurs, au format des API de discussion les plus répandues
(« OpenAI-compatible ») : les bibliothèques existantes fonctionnent en changeant seulement l'adresse.

  GET  https://gpt.congo.cd/v1/models
  POST https://gpt.congo.cd/v1/chat/completions      réponse entière, ou en flux avec "stream": true

Chaque appel présente une clé : « Authorization: Bearer cgpt_… ». Une clé se crée dans la console
(https://console.congo.cd, onglet « API Congo GPT ») ou sur le serveur avec ./congo ia cle creer NOM.
Le texte des demandes et des réponses n'est ni gardé ni journalisé : seuls des compteurs le sont.
"""
import json
import secrets
import threading
import time
from services.platform import store as s
from . import engine

MODEL = 'congo-gpt'
PREFIX = 'cgpt_'
MAX_KEYS = 10                  # clés actives par compte
RATE, RATE_SECONDS = 60, 300   # appels par clé et par période
MAX_BODY = 400_000
MAX_TOKENS = min(2048, engine.CONTEXT // 2)
DEFAULT_TOKENS = 512
_recent, _recent_lock = {}, threading.Lock()


class ApiError(Exception):
    def __init__(self, message, status=400, kind='invalid_request_error', code=None):
        super().__init__(message)
        self.message, self.status, self.kind, self.code = message, status, kind, code


# ------------------------------------------------------------------ clés
def create_key(user_id, name):
    """Crée une clé. Rend (fiche, clé) : la clé n'est connue qu'à cet instant."""
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 60:
        raise s.Problem('Nom de la clé : entre 1 et 60 caractères.')
    name = ' '.join(name.split())
    key = PREFIX + secrets.token_urlsafe(30)
    with s.db(True) as c:
        active = c.execute('SELECT COUNT(*) FROM congogpt_keys WHERE user_id IS ? AND revoked_at IS NULL', (user_id,)).fetchone()[0]
        if user_id and active >= MAX_KEYS:
            raise s.Problem(f'{MAX_KEYS} clés actives au plus par compte : retirez-en une avant d’en créer une autre.', 409)
        row = (s.uid()[:16], user_id, name, key[:len(PREFIX) + 4], s.digest(key), s.now())
        c.execute('INSERT INTO congogpt_keys (id,user_id,name,prefix,key_hash,created_at) VALUES (?,?,?,?,?,?)', row)
        if user_id:
            s.audit(c, user_id, 'congogpt.key.created', detail=name)
    return {'id': row[0], 'name': name, 'prefix': row[3], 'created_at': row[5]}, key


FIELDS = 'k.id,k.name,k.prefix,k.created_at,k.last_used_at,k.revoked_at,k.requests,k.tokens'


def list_keys(user_id):
    with s.db() as c:
        return [dict(row) for row in c.execute(f'SELECT {FIELDS} FROM congogpt_keys k WHERE k.user_id IS ? ORDER BY k.created_at DESC LIMIT 100', (user_id,))]


def all_keys():
    """Pour l'administrateur du serveur : toutes les clés, avec leur propriétaire."""
    with s.db() as c:
        return [dict(row) for row in c.execute(f'''SELECT {FIELDS},u.username FROM congogpt_keys k LEFT JOIN users u ON u.id=k.user_id
            ORDER BY k.created_at DESC LIMIT 500''')]


def revoke_key(user_id, key_id, anyone=False):
    """Retire une clé : elle cesse de fonctionner tout de suite. `anyone` : l'administrateur du serveur."""
    with s.db(True) as c:
        row = c.execute('SELECT user_id,name,revoked_at FROM congogpt_keys WHERE id=?', (key_id,)).fetchone() if isinstance(key_id, str) else None
        if not row or (not anyone and row['user_id'] != user_id):
            raise s.Problem('Clé introuvable.', 404)
        if not row['revoked_at']:
            c.execute('UPDATE congogpt_keys SET revoked_at=? WHERE id=?', (s.now(), key_id))
            if row['user_id']:
                s.audit(c, row['user_id'], 'congogpt.key.revoked', detail=row['name'])
    return row['name']


def authenticate(header):
    if not isinstance(header, str) or not header.startswith('Bearer ') or not header[7:].strip():
        raise ApiError('Clé absente. Ajoutez l’en-tête « Authorization: Bearer VOTRE_CLÉ ». Une clé se crée sur https://console.congo.cd, onglet « API Congo GPT ».',
                       401, 'authentication_error', 'missing_api_key')
    key = header[7:].strip()
    with s.db() as c:
        row = c.execute('SELECT id,revoked_at FROM congogpt_keys WHERE key_hash=?', (s.digest(key),)).fetchone() if key.startswith(PREFIX) and len(key) < 200 else None
    if not row or row['revoked_at']:
        raise ApiError('Clé inconnue ou retirée.', 401, 'authentication_error', 'invalid_api_key')
    return row['id']


def throttle(key_id):
    now = time.monotonic()
    with _recent_lock:
        if len(_recent) > 5000:
            for name in [name for name, times in _recent.items() if not times or now - times[-1] > RATE_SECONDS]:
                del _recent[name]
        times = [moment for moment in _recent.get(key_id, ()) if now - moment < RATE_SECONDS]
        _recent[key_id] = times
        if len(times) >= RATE:
            raise ApiError(f'Limite atteinte : {RATE} appels par {RATE_SECONDS // 60} minutes et par clé. Réessayez dans un instant.',
                           429, 'rate_limit_error', 'rate_limit_exceeded')
        times.append(now)


def count(key_id, tokens):
    try:
        with s.db(True) as c:
            c.execute('UPDATE congogpt_keys SET requests=requests+1, tokens=tokens+?, last_used_at=? WHERE id=?', (int(tokens), s.now(), key_id))
    except s.sqlite3.Error:
        pass  # un compteur manqué ne doit pas faire échouer une réponse déjà donnée


# ------------------------------------------------------------------ demande
def number(data, name, low, high):
    value = data.get(name)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise ApiError(f'« {name} » doit être un nombre entre {low} et {high}.', code='invalid_' + name)
    return value


def text_of(content):
    """Le texte d'un message : une chaîne, ou une liste de parties {"type": "text", "text": …}."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for part in content:
            if not isinstance(part, dict) or part.get('type') != 'text' or not isinstance(part.get('text'), str):
                raise ApiError('Ce modèle ne lit que du texte : chaque partie de « content » doit être {"type": "text", "text": "…"}.', code='unsupported_content')
            parts.append(part['text'])
        return '\n'.join(parts)
    raise ApiError('« content » doit être un texte.', code='invalid_content')


def payload_of(data):
    """Valide la demande et la traduit pour le moteur. Rend (demande, réflexion, flux, usage dans le flux)."""
    if data.get('model') not in (None, MODEL):
        raise ApiError(f'Modèle inconnu. Le seul modèle disponible est « {MODEL} ».', 404, code='model_not_found')
    if data.get('n') not in (None, 1):
        raise ApiError('Une seule réponse par appel : « n » doit valoir 1.', code='unsupported_n')
    if data.get('tools') or data.get('functions'):
        raise ApiError('Ce modèle n’appelle pas d’outils : retirez « tools ».', code='unsupported_tools')
    raw = data.get('messages')
    if not isinstance(raw, list) or not raw:
        raise ApiError('« messages » doit être une liste non vide.', code='invalid_messages')
    if len(raw) > 200:
        raise ApiError('200 messages au plus par appel.', code='too_many_messages')
    messages = []
    for item in raw:
        role = item.get('role') if isinstance(item, dict) else None
        if role == 'developer':
            role = 'system'
        if role not in ('system', 'user', 'assistant'):
            raise ApiError('Chaque message a un rôle « system », « user » ou « assistant ».', code='invalid_role')
        text = text_of(item.get('content')).replace('\x00', '')
        if text.strip():
            messages.append({'role': role, 'content': text})
    if not messages or messages[-1]['role'] != 'user':
        raise ApiError('Le dernier message doit avoir le rôle « user ».', code='invalid_messages')
    think = data.get('think') is True
    limit = number(data, 'max_completion_tokens', 1, 100000) or number(data, 'max_tokens', 1, 100000) or DEFAULT_TOKENS
    limit = min(int(limit), MAX_TOKENS)
    size = sum(len(message['content']) + 12 for message in messages)
    if size / engine.CHARS_PER_TOKEN > engine.CONTEXT * 1.6:
        raise context_error()  # manifestement trop long : inutile de déranger le moteur
    payload = {
        'model': MODEL, 'stream': True, 'cache_prompt': True, 'messages': messages,
        'max_tokens': limit + (512 if think else 0), 'top_k': 20, 'min_p': 0.0, 'repeat_penalty': 1.05,
        'temperature': number(data, 'temperature', 0, 2), 'top_p': number(data, 'top_p', 0, 1),
        'presence_penalty': number(data, 'presence_penalty', -2, 2), 'frequency_penalty': number(data, 'frequency_penalty', -2, 2),
        'seed': number(data, 'seed', -2 ** 63, 2 ** 63 - 1),
        'chat_template_kwargs': {'enable_thinking': think}, 'stream_options': {'include_usage': True},
    }
    # Sans réglage du développeur : ceux que le modèle préfère.
    defaults = {'temperature': 0.6 if think else 0.7, 'top_p': 0.95 if think else 0.8, 'presence_penalty': 0.6}
    payload = {name: defaults.get(name) if value is None else value for name, value in payload.items()}
    payload = {name: value for name, value in payload.items() if value is not None}
    stop = data.get('stop')
    if stop is not None:
        stop = [stop] if isinstance(stop, str) else stop
        if not isinstance(stop, list) or not 1 <= len(stop) <= 4 or not all(isinstance(item, str) and 0 < len(item) <= 80 for item in stop):
            raise ApiError('« stop » : un texte, ou une liste de 1 à 4 textes de 80 caractères au plus.', code='invalid_stop')
        payload['stop'] = stop
    options = data.get('stream_options')
    usage = isinstance(options, dict) and options.get('include_usage') is True
    return payload, think, data.get('stream') is True, usage


def context_error():
    return ApiError(f'Demande trop longue : ce modèle travaille sur {engine.CONTEXT} jetons, demande et réponse comprises. '
                    'Raccourcissez les messages ou baissez « max_tokens ».', 400, code='context_length_exceeded')


# ------------------------------------------------------------------ réponses HTTP
def cors(h):
    # Aucune session ni cookie ici : la clé fait foi. Une page de n'importe quel site du réseau peut donc appeler l'API.
    h.send_header('Access-Control-Allow-Origin', '*')
    h.send_header('Access-Control-Expose-Headers', 'Retry-After')


def send_json(h, body, status=200, retry=None):
    raw = json.dumps(body, ensure_ascii=False).encode()
    h.send_response(status)
    h.send_header('Content-Type', 'application/json; charset=utf-8')
    h.send_header('Content-Length', str(len(raw)))
    h.send_header('Cache-Control', 'no-store')
    h.send_header('X-Content-Type-Options', 'nosniff')
    cors(h)
    if retry:
        h.send_header('Retry-After', str(retry))
    h.end_headers()
    if h.command != 'HEAD':
        h.wfile.write(raw)


def send_error(h, error):
    send_json(h, {'error': {'message': error.message, 'type': error.kind, 'code': error.code}}, error.status,
              retry=60 if error.status in (429, 503) else None)


def read_body(h):
    if h.headers.get('Content-Type', '').split(';')[0].strip().lower() != 'application/json' or h.headers.get('Transfer-Encoding'):
        raise ApiError('Envoyez du JSON, avec l’en-tête « Content-Type: application/json ».', 415, code='invalid_content_type')
    try:
        size = int(h.headers.get('Content-Length', '0'))
    except ValueError:
        size = 0
    if not 0 < size <= MAX_BODY:
        raise ApiError('Corps de la demande vide ou trop volumineux.', 413, code='invalid_body')
    raw = h.rfile.read(size)
    try:
        data = json.loads(raw) if len(raw) == size else None
    except (ValueError, UnicodeError):
        data = None
    if not isinstance(data, dict):
        raise ApiError('JSON invalide.', code='invalid_json')
    return data


def chat(h, key_id):
    payload, think, streamed, usage_wanted = payload_of(read_body(h))
    throttle(key_id)
    if not engine.ready():
        raise ApiError('Congo GPT démarre ou n’est pas installé sur ce serveur. Réessayez dans un instant.', 503, 'server_error', 'engine_unavailable')
    identifier, created = 'chatcmpl-' + secrets.token_hex(12), int(time.time())
    started = [False]

    def chunk(delta, finish=None, extra=None):
        body = {'id': identifier, 'object': 'chat.completion.chunk', 'created': created, 'model': MODEL,
                'choices': [{'index': 0, 'delta': delta, 'finish_reason': finish}]}
        body.update(extra or {})
        return body

    def emit(body):
        if not started[0]:
            h.send_response(200)
            h.send_header('Content-Type', 'text/event-stream; charset=utf-8')
            h.send_header('Cache-Control', 'no-store')
            h.send_header('X-Accel-Buffering', 'no')
            h.send_header('X-Content-Type-Options', 'nosniff')
            h.send_header('Connection', 'close')
            cors(h)
            h.end_headers()
            h.close_connection = True
            started[0] = True
        h.wfile.write(b'data: ' + (body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False, separators=(',', ':')).encode()) + b'\n\n')
        h.wfile.flush()

    text, reasoning, summary = [], [], {}
    try:
        try:
            with engine.Turn():
                if streamed:
                    emit(chunk({'role': 'assistant', 'content': ''}))
                for event in engine.read_stream(*engine.open_stream(payload)):
                    if event.get('done'):
                        summary = event
                    elif streamed:
                        emit(chunk({'content': event['t']} if 't' in event else {'reasoning_content': event['r']}))
                    else:
                        (text if 't' in event else reasoning).append(event.get('t') or event.get('r'))
        except engine.TooLong:
            raise context_error() from None
        except engine.Problem as problem:
            raise ApiError(problem.message, problem.status if problem.status in (429, 503) else 502, 'server_error', 'engine_error') from None
    except ApiError as error:
        if not started[0]:
            raise
        emit({'error': {'message': error.message, 'type': error.kind, 'code': error.code}})  # le flux était commencé
        return
    except OSError:
        return  # le client est parti : la génération s'arrête avec lui
    usage = {'prompt_tokens': summary.get('prompt_tokens', 0), 'completion_tokens': summary.get('tokens', 0),
             'total_tokens': summary.get('prompt_tokens', 0) + summary.get('tokens', 0)}
    count(key_id, usage['total_tokens'])
    print(json.dumps({'service': 'congogpt', 'event': 'api', 'tokens': usage['completion_tokens'], 'speed': summary.get('speed'),
                      'first_ms': summary.get('first_ms'), 'think': think, 'stream': streamed}), flush=True)
    finish = summary.get('reason', 'stop')
    try:
        if streamed:
            emit(chunk({}, finish))
            if usage_wanted:
                emit({'id': identifier, 'object': 'chat.completion.chunk', 'created': created, 'model': MODEL, 'choices': [], 'usage': usage})
            emit(b'[DONE]')
        else:
            message = {'role': 'assistant', 'content': ''.join(text)}
            if reasoning:
                message['reasoning_content'] = ''.join(reasoning)
            send_json(h, {'id': identifier, 'object': 'chat.completion', 'created': created, 'model': MODEL,
                          'choices': [{'index': 0, 'message': message, 'finish_reason': finish}], 'usage': usage})
    except OSError:
        pass


def handle(h, path):
    """Routes /v1/… de https://gpt.congo.cd. Rend toujours une réponse."""
    try:
        if h.command == 'OPTIONS':
            h.send_response(204)
            cors(h)
            h.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
            h.send_header('Access-Control-Allow-Headers', 'Authorization, Content-Type')
            h.send_header('Access-Control-Max-Age', '86400')
            h.send_header('Content-Length', '0')
            h.end_headers()
            return
        key_id = authenticate(h.headers.get('Authorization'))
        if h.command in ('GET', 'HEAD') and path in ('/v1/models', '/v1/models/' + MODEL):
            card = {'id': MODEL, 'object': 'model', 'created': 0, 'owned_by': 'congonet', 'context_window': engine.CONTEXT, 'max_output_tokens': MAX_TOKENS}
            send_json(h, card if path.endswith(MODEL) else {'object': 'list', 'data': [card]})
        elif h.command == 'POST' and path == '/v1/chat/completions':
            chat(h, key_id)
        else:
            raise ApiError('Adresse inconnue. L’API propose GET /v1/models et POST /v1/chat/completions.', 404, code='not_found')
    except ApiError as error:
        send_error(h, error)
    except s.sqlite3.Error:
        send_error(h, ApiError('Service momentanément indisponible.', 503, 'server_error', 'unavailable'))
    except OSError:
        pass
