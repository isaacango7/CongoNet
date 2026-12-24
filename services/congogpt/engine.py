"""Dialogue avec le moteur local de Congo GPT (llama-server, sur 127.0.0.1 uniquement).

Réglé pour répondre vite sur une petite machine :
- la réponse est transmise mot à mot, dès le premier ;
- le début de la conversation reste en cache dans le moteur (cache_prompt) : seul le nouveau message
  est calculé à chaque tour ;
- l'historique envoyé est borné pour tenir dans la mémoire de travail du modèle ;
- le nombre de réponses calculées en même temps est borné ; les suivantes attendent leur tour.
"""
from datetime import date
import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time


def physical_cores():
    """Les cœurs physiques : au-delà, le calcul ralentit au lieu d'accélérer (mesuré : 2 fils font mieux que 4
    sur un processeur à 2 cœurs et 4 fils)."""
    try:
        if sys.platform == 'darwin':
            return max(1, int(subprocess.run(['sysctl', '-n', 'hw.physicalcpu'], capture_output=True, text=True).stdout))
        cores, core, package = set(), '', ''
        for line in Path('/proc/cpuinfo').read_text().splitlines() + ['']:
            key, _, value = line.partition(':')
            key = key.strip()
            if key == 'physical id':
                package = value.strip()
            elif key == 'core id':
                core = value.strip()
            elif not key and core:
                cores.add((package, core))
                core = ''
        if cores:
            return len(cores)
    except (OSError, ValueError):
        pass
    return max(1, (os.cpu_count() or 2) // 2)


PORT = int(os.environ.get('CONGO_IA_PORT', '8640'))
THREADS = max(1, int(os.environ.get('CONGO_IA_THREADS') or min(8, physical_cores())))
# Réponses calculées en même temps. Chaque place coûte environ 0,5 Go de mémoire et partage les cœurs :
# une seule sur une petite machine, deux à partir de 4 cœurs. Les demandes suivantes attendent leur tour.
SLOTS = max(1, min(8, int(os.environ.get('CONGO_IA_SLOTS') or (2 if physical_cores() >= 4 else 1))))
CONTEXT = max(1024, min(32768, int(os.environ.get('CONGO_IA_CTX', '4096'))))
MAX_OUTPUT = 1024          # jetons par réponse ; le bouton « Continuer » prend la suite
MAX_MESSAGE = 6000         # caractères par message envoyé
MAX_MESSAGES = 80
MAX_WAITING = 6            # demandes en attente d'une place, au-delà le serveur répond « occupé »
MAX_WAIT_SECONDS = 180
CHARS_PER_TOKEN = 2.8      # estimation prudente pour le français

MONTHS = ('janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre')


class Problem(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message, self.status = message, status


class Unavailable(Problem):
    def __init__(self, message='Congo GPT démarre ou n’est pas installé sur ce serveur. Réessayez dans un instant.'):
        super().__init__(message, 503)


def system_prompt():
    """Consigne courte : chaque jeton est relu par le moteur quand le cache est froid. La date est à la fin,
    pour que tout ce qui précède reste en cache d'un jour à l'autre."""
    today = date.today()
    return ('Tu es Congo GPT, l’assistant du réseau CongoNet (RD Congo). Réponds dans la langue de l’utilisateur, '
            'de façon claire et exacte, en Markdown : listes, tableaux, blocs de code avec le nom du langage. '
            'Si tu ne sais pas, dis-le. Tu n’as pas accès à Internet. '
            f'Date : {today.day} {MONTHS[today.month - 1]} {today.year}.')


def clean(messages):
    """Valide les messages reçus du navigateur : seuls les tours « user » et « assistant » comptent."""
    if not isinstance(messages, list) or not messages:
        raise Problem('Conversation vide.')
    if len(messages) > MAX_MESSAGES:
        messages = messages[-MAX_MESSAGES:]
    result = []
    for item in messages:
        if not isinstance(item, dict) or item.get('role') not in ('user', 'assistant') or not isinstance(item.get('content'), str):
            raise Problem('Conversation invalide.')
        text = item['content'].replace('\x00', '').strip()
        if not text:
            continue
        if item['role'] == 'user' and len(text) > MAX_MESSAGE:
            raise Problem(f'Message trop long : {MAX_MESSAGE} caractères au plus. Raccourcissez-le ou envoyez-le en plusieurs fois.', 413)
        result.append({'role': item['role'], 'content': text[:4 * MAX_MESSAGE]})
    if not result or result[-1]['role'] != 'user':
        raise Problem('Le dernier message doit être le vôtre.')
    return result


def fit(messages, budget_tokens):
    """Garde les messages les plus récents qui tiennent dans la mémoire de travail du modèle."""
    budget = int(budget_tokens * CHARS_PER_TOKEN)
    kept, used = [], 0
    for message in reversed(messages):
        size = len(message['content']) + 12
        if kept and used + size > budget:
            break
        kept.append(message)
        used += size
    kept.reverse()
    while kept and kept[0]['role'] != 'user':  # une conversation commence par l'utilisateur
        kept.pop(0)
    return kept


def request(method, path, body=None, timeout=10):
    connection = http.client.HTTPConnection('127.0.0.1', PORT, timeout=timeout)
    headers = {'Content-Type': 'application/json'} if body is not None else {}
    connection.request(method, path, body=json.dumps(body).encode() if body is not None else None, headers=headers)
    return connection, connection.getresponse()


_warm = threading.Event()


def warm_up():
    """Fait lire la consigne au moteur une fois pour toutes : la première question n'attend pas cette lecture."""
    try:
        connection, answer = request('POST', '/v1/chat/completions', {
            'model': 'congo-gpt', 'cache_prompt': True, 'max_tokens': 1, 'chat_template_kwargs': {'enable_thinking': False},
            'messages': [{'role': 'system', 'content': system_prompt()}, {'role': 'user', 'content': 'Bonjour'}]}, timeout=120)
        answer.read()
        connection.close()
    except (OSError, http.client.HTTPException):
        _warm.clear()


def ready():
    try:
        connection, answer = request('GET', '/health', timeout=2)
        answer.read()
        connection.close()
        ok = answer.status == 200
    except (OSError, http.client.HTTPException):
        ok = False
    if not ok:
        _warm.clear()  # moteur arrêté ou relancé : la consigne sera à relire
    elif not _warm.is_set():
        _warm.set()
        threading.Thread(target=warm_up, daemon=True, name='congogpt-prechauffage').start()
    return ok


def wait_until_ready(seconds=120):
    """Au démarrage du serveur web : attend le moteur, ce qui déclenche aussi la lecture de la consigne."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline and not ready():
        time.sleep(2)


_gate = threading.BoundedSemaphore(SLOTS)
_lock = threading.Lock()
_waiting = 0


class Turn:
    """Une place dans le moteur. `on_wait(position)` est appelé chaque seconde d'attente."""

    def __init__(self, on_wait=None):
        self.on_wait, self.held = on_wait, False

    def __enter__(self):
        global _waiting
        with _lock:
            if _waiting >= MAX_WAITING:
                raise Problem('Congo GPT répond déjà à beaucoup de monde. Réessayez dans une minute.', 503)
            _waiting += 1
            position = _waiting
        try:
            started = time.monotonic()
            while not _gate.acquire(timeout=1.0):
                if time.monotonic() - started > MAX_WAIT_SECONDS:
                    raise Problem('Congo GPT est très demandé. Réessayez dans une minute.', 503)
                if self.on_wait:
                    self.on_wait(position)
            self.held = True
        finally:
            with _lock:
                _waiting -= 1
        return self

    def __exit__(self, *_):
        if self.held:
            _gate.release()


class TooLong(Problem):
    """Le texte envoyé ne tient pas dans la mémoire de travail du modèle."""

    def __init__(self):
        super().__init__('Ce message est trop long pour Congo GPT. Raccourcissez-le ou envoyez-le en plusieurs fois.', 413)


def open_stream(payload):
    """Envoie une demande au moteur. Rend (connexion, réponse) dès que la génération est acceptée."""
    try:
        connection, answer = request('POST', '/v1/chat/completions', payload, timeout=120)
    except (OSError, http.client.HTTPException):
        raise Unavailable() from None
    if answer.status == 200:
        return connection, answer
    detail = answer.read(4096).decode('utf-8', 'replace')
    connection.close()
    if answer.status == 503:
        raise Unavailable()
    if 'context' in detail.lower():
        raise TooLong()
    raise Problem('Congo GPT n’a pas pu traiter cette demande.', 502)


def read_stream(connection, answer):
    """Lit la réponse du moteur. Produit {'t': texte}, {'r': réflexion}, puis
    {'done': True, 'reason': 'stop'|'length', 'tokens': n, 'prompt_tokens': n, 'speed': jetons/s, 'first_ms': n}."""
    tokens, prompt, speed, reason, started, first = 0, 0, 0.0, 'stop', time.monotonic(), None
    try:
        while True:
            line = answer.readline()
            if not line:
                break
            line = line.strip()
            if not line.startswith(b'data:'):
                continue
            data = line[5:].strip()
            if data == b'[DONE]':
                break
            try:
                chunk = json.loads(data)
            except ValueError:
                continue
            if isinstance(chunk.get('usage'), dict):
                tokens = chunk['usage'].get('completion_tokens') or tokens
                prompt = chunk['usage'].get('prompt_tokens') or prompt
            if isinstance(chunk.get('timings'), dict):
                speed = chunk['timings'].get('predicted_per_second') or speed
                tokens = chunk['timings'].get('predicted_n') or tokens
            for choice in chunk.get('choices') or ():
                delta = choice.get('delta') or {}
                if delta.get('reasoning_content'):
                    first = first or time.monotonic()
                    yield {'r': delta['reasoning_content']}
                if delta.get('content'):
                    first = first or time.monotonic()
                    yield {'t': delta['content']}
                if choice.get('finish_reason'):
                    reason = 'length' if choice['finish_reason'] == 'length' else 'stop'
    except (OSError, http.client.HTTPException):
        raise Unavailable('La réponse a été interrompue : le moteur de Congo GPT s’est arrêté.') from None
    finally:
        connection.close()  # ferme aussi la génération côté moteur si le lecteur est parti
    if not speed and tokens and first:
        speed = tokens / max(0.001, time.monotonic() - first)
    yield {'done': True, 'reason': reason, 'tokens': int(tokens), 'prompt_tokens': int(prompt), 'speed': round(float(speed), 1),
           'first_ms': int(((first or time.monotonic()) - started) * 1000)}


def stream(messages, think=False, max_tokens=MAX_OUTPUT):
    """Génère la réponse de l'assistant du site, avec sa consigne. Mêmes événements que read_stream."""
    messages = clean(messages)
    reserve = max_tokens + (512 if think else 0) + 260  # réponse, réflexion éventuelle, consigne et balises
    budget = CONTEXT - reserve
    for attempt in range(3):
        payload = {
            'model': 'congo-gpt', 'stream': True, 'cache_prompt': True,
            'messages': [{'role': 'system', 'content': system_prompt()}] + fit(messages, budget),
            'max_tokens': max_tokens + (512 if think else 0),
            # Réglages conseillés pour Qwen3 : plus de variété quand il réfléchit, plus de netteté sinon.
            'temperature': 0.6 if think else 0.7, 'top_p': 0.95 if think else 0.8, 'top_k': 20, 'min_p': 0.0,
            'presence_penalty': 0.6, 'repeat_penalty': 1.05,
            'chat_template_kwargs': {'enable_thinking': bool(think)},
            'stream_options': {'include_usage': True},
        }
        try:
            connection, answer = open_stream(payload)
            break
        except TooLong:
            if attempt == 2:
                raise
            budget = int(budget * 0.6)  # estimation trop optimiste : on garde moins d'historique
    yield from read_stream(connection, answer)
