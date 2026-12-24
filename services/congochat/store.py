"""CongoChat : discussions, groupes, statuts et appels.

Le serveur garde les messages pendant RETENTION pour que chaque appareil d'un
compte (téléphone, Mac, web) retrouve les mêmes discussions. TLS obligatoire.
"""
import hashlib
import json
import os
import re
import shutil
import threading
from pathlib import Path
from services.platform import store as s
from . import phone

MAX_MEDIA = 64 * 1024 * 1024
USER_MEDIA_QUOTA = 1024 * 1024 * 1024
RETENTION = int(os.environ.get('CONGOCHAT_RETENTION_DAYS', '90')) * 86400
ONLINE = 15
_cleanup_lock = threading.Lock()
_last_cleanup = 0
_pulse = {}
_pulse_lock = threading.Lock()


# ---------------------------------------------------------------- réveil des appareils en attente

def bump(users):
    """Réveille les synchronisations en attente (saisie, appel) sans écrire d'événement."""
    with _pulse_lock:
        for user in users:
            _pulse[user] = _pulse.get(user, 0) + 1


def pulse(user):
    with _pulse_lock:
        return _pulse.get(user, 0)


def has_events(user, cursor):
    with s.db() as c:
        return bool(c.execute('SELECT 1 FROM congochat_events WHERE user_id=? AND id>? LIMIT 1', (user, cursor)).fetchone())


# ---------------------------------------------------------------- fichiers

def media_root():
    p = Path(s.registry.DATABASE).parent / 'congochat'
    old = p.parent / 'freechat'
    if old.is_dir() and not p.exists():
        old.rename(p)  # ancien nom du service
    p.mkdir(mode=0o700, parents=True, exist_ok=True)
    return p


def media_file(stored):
    """Fichier d'un média enregistré. Seul le nom compte : le dossier du projet peut être déplacé ou renommé."""
    return media_root() / Path(stored).name


def jpeg(payload):
    if not 10 < len(payload) <= 256 * 1024 or not payload.startswith(b'\xff\xd8\xff') or not payload.endswith(b'\xff\xd9'):
        raise s.Problem('Photo JPEG requise, 256 Ko maximum.')
    return payload


# ---------------------------------------------------------------- profils et confidentialité

def preferences(c, user):
    row = c.execute('SELECT user_id,display_name,about,avatar_version,presence_visibility,avatar_visibility,status_visibility,read_receipts FROM congochat_profiles WHERE user_id=?', (user,)).fetchone()
    return dict(row) if row else dict(display_name='', about='Disponible sur CongoChat', avatar_version='', presence_visibility='contacts', avatar_visibility='contacts', status_visibility='contacts', read_receipts=1)


def contacts(c, a, b):
    """`a` fait-il partie des contacts de `b` : une discussion commune, ou `b` a enregistré `a` dans son téléphone."""
    return a == b or bool(c.execute('SELECT 1 FROM congochat_members a JOIN congochat_members b ON a.thread_id=b.thread_id WHERE a.user_id=? AND b.user_id=?', (a, b)).fetchone()) \
        or bool(c.execute('SELECT 1 FROM congochat_contacts WHERE owner_id=? AND contact_id=?', (b, a)).fetchone())


def blocked(c, a, b):
    return bool(c.execute('SELECT 1 FROM congochat_blocks WHERE (user_id=? AND blocked_id=?) OR (user_id=? AND blocked_id=?)', (a, b, b, a)).fetchone())


def profile(c, user, viewer=None):
    return View(c, viewer).profile(user)


def display(person):
    return person.get('contact_name') or person.get('display_name') or ' '.join(x for x in (person.get('first_name'), person.get('last_name')) if x) \
        or person.get('phone_text') or person.get('username') or 'Compte CongoChat'


def ensure_profile(c, user):
    c.execute("INSERT OR IGNORE INTO congochat_profiles(user_id,about) VALUES (?,'Disponible sur CongoChat')", (user,))


class View:
    """Ce qu'un compte a le droit de voir. Mémorise profils et réglages le temps d'une réponse."""

    def __init__(self, c, viewer=None):
        self.c, self.viewer = c, viewer
        self._prefs, self._profiles, self._contacts, self._blocked, self._names = {}, {}, {}, {}, None

    def names(self):
        """Noms que ce compte a donnés à ses contacts dans le répertoire de son téléphone."""
        if self._names is None:
            self._names = {} if self.viewer is None else {r['contact_id']: r['name'] for r in self.c.execute('SELECT contact_id,name FROM congochat_contacts WHERE owner_id=?', (self.viewer,))}
        return self._names

    def prefs(self, user):
        if user not in self._prefs:
            self._prefs[user] = preferences(self.c, user)
        return self._prefs[user]

    def contact(self, user):
        if user not in self._contacts:
            self._contacts[user] = contacts(self.c, self.viewer, user)
        return self._contacts[user]

    def blocked(self, user):
        if user not in self._blocked:
            self._blocked[user] = user != self.viewer and blocked(self.c, self.viewer, user)
        return self._blocked[user]

    def profile(self, user):
        if user in self._profiles:
            return dict(self._profiles[user])
        row = self.c.execute('SELECT u.id,u.username,u.first_name,u.last_name,p.phone FROM users u LEFT JOIN congochat_phones p ON p.user_id=u.id WHERE u.id=?', (user,)).fetchone()
        if not row:
            return {}
        result = dict(row)
        number = result.pop('phone') or ''
        pref = self.prefs(user)
        result.update(display_name=pref['display_name'], about=pref['about'], avatar_version=pref['avatar_version'])
        # Le numéro n'est montré qu'à ceux qui le connaissent déjà : contacts du répertoire ou discussion commune.
        saved = user in self.names()
        if number and (self.viewer is None or self.viewer == user or saved or self.contact(user)):
            result.update(phone='+' + number, phone_text=phone.pretty(number))
        if saved and self.names()[user]:
            result['contact_name'] = self.names()[user]
        if self.viewer is not None and self.viewer != user and (pref['avatar_visibility'] == 'nobody' or self.blocked(user) or not self.contact(user)):
            result.update(about='', avatar_version='')
        if self.viewer == user:
            result['privacy'] = {key: pref[key] for key in ('presence_visibility', 'avatar_visibility', 'status_visibility')}
            result['privacy']['read_receipts'] = bool(pref['read_receipts'])
        self._profiles[user] = result
        return dict(result)

    def presence_hidden(self, user):
        return user != self.viewer and (self.prefs(user)['presence_visibility'] == 'nobody' or self.prefs(self.viewer)['presence_visibility'] == 'nobody' or self.blocked(user))

    def message(self, mid):
        row = self.c.execute('SELECT rowid AS seq,* FROM congochat_messages WHERE id=?', (mid,)).fetchone()
        if not row:
            return None
        value = dict(row)
        value['media_available'] = bool(value.pop('media_path'))
        try:
            value['meta'] = json.loads(value['meta']) if value['meta'] else {}
        except ValueError:
            value['meta'] = {}
        value['forwarded'] = bool(value['forwarded'])
        value['sender'] = self.profile(value['sender_id'])
        sender_receipts = self.prefs(value['sender_id'])['read_receipts']
        value['receipts'] = []
        for receipt in self.c.execute('SELECT user_id,delivered_at,read_at,played_at FROM congochat_receipts WHERE message_id=?', (mid,)):
            item = dict(receipt)
            if not sender_receipts or not self.prefs(item['user_id'])['read_receipts']:
                item.update(read_at=None, played_at=None)
            value['receipts'].append(item)
        value['reactions'] = [dict(r) for r in self.c.execute('SELECT user_id,emoji FROM congochat_reactions WHERE message_id=? ORDER BY created_at', (mid,))]
        value['starred'] = bool(self.viewer and self.c.execute('SELECT 1 FROM congochat_stars WHERE user_id=? AND message_id=?', (self.viewer, mid)).fetchone())
        value['reply'] = None
        if value['reply_to']:
            quoted = self.c.execute('SELECT id,sender_id,kind,body,filename,deleted_at,meta FROM congochat_messages WHERE id=?', (value['reply_to'],)).fetchone()
            if quoted:
                value['reply'] = dict(id=quoted['id'], sender_id=quoted['sender_id'], sender_name=display(self.profile(quoted['sender_id'])), kind=quoted['kind'],
                                      body='' if quoted['deleted_at'] else quoted['body'][:160], filename=quoted['filename'], deleted=bool(quoted['deleted_at']),
                                      voice='"voice":true' in (quoted['meta'] or ''))
        return value

    def visible_message(self, mid, cleared_seq=0):
        """Message pour ce compte, ou None s'il l'a supprimé de son côté."""
        if self.c.execute('SELECT 1 FROM congochat_hidden WHERE user_id=? AND message_id=?', (self.viewer, mid)).fetchone():
            return None
        value = self.message(mid)
        return value if value and value['seq'] > cleared_seq else None

    def thread(self, row):
        """`row` joint la discussion et les réglages du membre (colonnes préfixées m_)."""
        value = {key: row[key] for key in ('id', 'kind', 'title', 'description', 'created_by', 'created_at', 'updated_at', 'avatar_version')}
        value['announce'] = bool(row['announce'])
        value['me'] = dict(role=row['m_role'], pinned=bool(row['m_pinned']), archived=bool(row['m_archived']), muted=bool(row['m_muted']), unread_mark=bool(row['m_unread_mark']))
        value['members'] = []
        for person in self.c.execute('''SELECT u.id,m.role,p.seen_at,p.typing_thread,p.typing_at FROM congochat_members m JOIN users u ON u.id=m.user_id
                LEFT JOIN congochat_presence p ON p.user_id=u.id WHERE m.thread_id=? ORDER BY m.joined_at,u.username''', (row['id'],)):
            item = self.profile(person['id'])
            item.update(role=person['role'], seen_at=person['seen_at'], typing_at=person['typing_at'] if person['typing_thread'] == row['id'] else 0)
            if self.presence_hidden(person['id']):
                item.update(seen_at=None, typing_at=0)
            value['members'].append(item)
        last = self.c.execute('''SELECT id FROM congochat_messages WHERE thread_id=? AND rowid>? AND NOT EXISTS(
                SELECT 1 FROM congochat_hidden h WHERE h.user_id=? AND h.message_id=congochat_messages.id) ORDER BY rowid DESC LIMIT 1''', (row['id'], row['m_cleared_seq'], self.viewer)).fetchone()
        value['last'] = self.message(last['id']) if last else None
        value['unread'] = self.c.execute('''SELECT count(*) FROM congochat_messages WHERE thread_id=? AND rowid>? AND sender_id<>? AND deleted_at IS NULL AND kind<>'system' ''',
                                         (row['id'], max(row['m_last_read_seq'], row['m_cleared_seq']), self.viewer)).fetchone()[0]
        return value


THREAD_COLUMNS = '''t.id,t.kind,t.title,t.description,t.created_by,t.created_at,t.updated_at,t.avatar_version,t.announce,
 m.role AS m_role,m.pinned AS m_pinned,m.archived AS m_archived,m.muted AS m_muted,m.unread_mark AS m_unread_mark,
 m.cleared_seq AS m_cleared_seq,m.last_read_seq AS m_last_read_seq,m.hidden AS m_hidden'''


def member(c, user, thread):
    row = c.execute('SELECT ' + THREAD_COLUMNS + ' FROM congochat_threads t JOIN congochat_members m ON m.thread_id=t.id WHERE t.id=? AND m.user_id=?', (thread, user)).fetchone()
    if not row:
        raise s.Problem('Discussion inaccessible.', 404)
    return row


def participants(c, thread):
    return [r[0] for r in c.execute('SELECT user_id FROM congochat_members WHERE thread_id=?', (thread,))]


def event(c, users, kind, object_id):
    c.executemany('INSERT INTO congochat_events(user_id,kind,object_id,created_at) VALUES (?,?,?,?)', [(u, kind, object_id, s.now()) for u in set(users)])


def threads(c, user):
    view = View(c, user)
    rows = c.execute('SELECT ' + THREAD_COLUMNS + ' FROM congochat_threads t JOIN congochat_members m ON m.thread_id=t.id WHERE m.user_id=? AND m.hidden=0 ORDER BY t.updated_at DESC', (user,)).fetchall()
    return [view.thread(row) for row in rows]


# ---------------------------------------------------------------- session

def authenticate(token):
    return phone.authenticate(token)


# ---------------------------------------------------------------- lecture

def thread_messages(user, thread_id, before=0, limit=60, kinds=''):
    """Fenêtre de messages, du plus ancien au plus récent ; `before` remonte l'historique."""
    limit = min(max(int(limit), 1), 200)
    with s.db() as c:
        thread = member(c, user, thread_id)
        view = View(c, user)
        where = 'thread_id=? AND rowid>? AND NOT EXISTS(SELECT 1 FROM congochat_hidden h WHERE h.user_id=? AND h.message_id=congochat_messages.id)'
        args = [thread_id, thread['m_cleared_seq'], user]
        if before:
            where += ' AND rowid<?'
            args.append(int(before))
        wanted = [k for k in kinds.split(',') if k in ('image', 'video', 'audio', 'file', 'text')]
        if wanted:
            where += ' AND deleted_at IS NULL AND kind IN (' + ','.join('?' * len(wanted)) + ')'
            args.extend(wanted)
        rows = c.execute('SELECT id FROM congochat_messages WHERE ' + where + ' ORDER BY rowid DESC LIMIT ?', args + [limit + 1]).fetchall()
        return {'messages': [view.message(r['id']) for r in reversed(rows[:limit])], 'has_more': len(rows) > limit}


def search(user, text):
    text = text.strip()
    if len(text) < 2:
        return {'messages': []}
    pattern = '%' + text.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
    with s.db() as c:
        view = View(c, user)
        rows = c.execute('''SELECT x.id FROM congochat_messages x JOIN congochat_members m ON m.thread_id=x.thread_id AND m.user_id=?
            WHERE x.rowid>m.cleared_seq AND m.hidden=0 AND x.deleted_at IS NULL AND x.kind<>'system' AND (x.body LIKE ? ESCAPE '\\' OR x.filename LIKE ? ESCAPE '\\')
            AND NOT EXISTS(SELECT 1 FROM congochat_hidden h WHERE h.user_id=? AND h.message_id=x.id) ORDER BY x.rowid DESC LIMIT 40''', (user, pattern, pattern, user)).fetchall()
        return {'messages': [view.message(r['id']) for r in rows]}


def starred(user):
    with s.db() as c:
        view = View(c, user)
        rows = c.execute('''SELECT st.message_id FROM congochat_stars st JOIN congochat_messages x ON x.id=st.message_id
            JOIN congochat_members m ON m.thread_id=x.thread_id AND m.user_id=st.user_id WHERE st.user_id=? AND x.deleted_at IS NULL ORDER BY st.created_at DESC LIMIT 200''', (user,)).fetchall()
        return {'messages': [m for m in (view.visible_message(r[0]) for r in rows) if m]}


def users(user, text=''):
    """Contacts : personnes du répertoire qui ont CongoChat et personnes déjà en discussion. Un numéro complet trouve aussi son titulaire."""
    text = text.strip()
    with s.db() as c:
        view = View(c, user)
        ids = {r['id'] for r in c.execute('SELECT DISTINCT m.user_id AS id FROM congochat_members m JOIN congochat_members me ON me.thread_id=m.thread_id WHERE me.user_id=? AND m.user_id<>?', (user, user))}
        saved = set(view.names())
        people = []
        for pid in ids | saved:
            if view.blocked(pid):
                continue
            person = view.profile(pid)
            if person:
                person.update(contact=True, saved=pid in saved)
                people.append(person)
        digits = re.sub(r'\D', '', text)
        if text:
            needle = text.casefold()
            people = [p for p in people if needle in ' '.join((p.get('contact_name', ''), p['display_name'], p['first_name'], p['last_name'])).casefold()
                      or (len(digits) >= 3 and digits.lstrip('0') in p.get('phone', ''))]
        if len(digits) >= 7:
            try:
                number = phone.normalize(text, phone.own_country(c, user))
                row = c.execute('SELECT user_id FROM congochat_phones WHERE phone=?', (number,)).fetchone()
            except s.Problem:
                row = None
            if row and row['user_id'] != user and not view.blocked(row['user_id']) and all(p['id'] != row['user_id'] for p in people):
                person = view.profile(row['user_id'])
                person.update(phone='+' + number, phone_text=phone.pretty(number), contact=False, saved=False)
                people.append(person)
        people.sort(key=lambda p: (not p['saved'], display(p).casefold()))
        return {'users': people[:500]}


def sync(user, cursor, background=False):
    cleanup()
    with s.db(True) as c:
        # « En ligne » = application ouverte ; « joignable » = un appareil écoute, même en arrière-plan.
        c.execute('''INSERT INTO congochat_presence(user_id,seen_at,typing_thread,typing_at,reachable_at) VALUES (?,?,?,0,?)
            ON CONFLICT(user_id) DO UPDATE SET reachable_at=excluded.reachable_at,seen_at=CASE WHEN ? THEN seen_at ELSE excluded.seen_at END''',
                  (user, 0 if background else s.now(), '', s.now(), int(background)))
    with s.db() as c:
        view = View(c, user)
        if cursor < 0:  # premier lancement : partir de maintenant, l'historique se lit par discussion
            cursor = c.execute('SELECT COALESCE(MAX(id),0) FROM congochat_events WHERE user_id=?', (user,)).fetchone()[0]
        events = []
        cleared = {r['thread_id']: r['cleared_seq'] for r in c.execute('SELECT thread_id,cleared_seq FROM congochat_members WHERE user_id=?', (user,))}
        for r in c.execute('SELECT * FROM congochat_events WHERE user_id=? AND id>? ORDER BY id LIMIT 200', (user, cursor)):
            value = dict(r)
            if r['kind'] == 'message':
                message = view.visible_message(r['object_id'])
                if message and (message['thread_id'] not in cleared or message['seq'] <= cleared[message['thread_id']]):
                    message = None
                value['message'] = message
            events.append(value)
        known = [r[0] for r in c.execute('SELECT DISTINCT m.user_id FROM congochat_members m JOIN congochat_members me ON me.thread_id=m.thread_id WHERE me.user_id=?', (user,))] + [user]
        statuses = []
        for row in c.execute('SELECT * FROM congochat_statuses WHERE expires_at>? ORDER BY created_at', (s.now(),)):
            if row['user_id'] not in known or view.blocked(row['user_id']) or (row['user_id'] != user and view.prefs(row['user_id'])['status_visibility'] == 'nobody'):
                continue
            v = dict(row)
            v['media_available'] = bool(v.pop('media_path'))
            v.pop('client_id')
            v['user'] = view.profile(v['user_id'])
            v['seen'] = bool(c.execute('SELECT 1 FROM congochat_status_views WHERE status_id=? AND user_id=?', (v['id'], user)).fetchone())
            if row['user_id'] == user:
                v['views'] = c.execute('SELECT count(*) FROM congochat_status_views WHERE status_id=?', (v['id'],)).fetchone()[0]
            statuses.append(v)
        calls = []
        for row in c.execute('SELECT * FROM congochat_calls WHERE (caller_id=? OR callee_id=?) ORDER BY created_at DESC LIMIT 60', (user, user)):
            value = dict(row)
            other = row['callee_id'] if row['caller_id'] == user else row['caller_id']
            value['peer'] = view.profile(other)
            reach = c.execute('SELECT reachable_at FROM congochat_presence WHERE user_id=?', (row['callee_id'],)).fetchone()
            value['callee_online'] = bool(reach and reach['reachable_at'] >= s.now() - 40 and view.prefs(row['callee_id'])['presence_visibility'] != 'nobody')
            calls.append(value)
        return {'user': view.profile(user), 'threads': threads(c, user), 'events': events, 'cursor': events[-1]['id'] if events else cursor,
                'statuses': statuses, 'calls': calls, 'server_time': s.now(),
                'blocks': [view.profile(r[0]) for r in c.execute('SELECT blocked_id FROM congochat_blocks WHERE user_id=?', (user,))]}


def touch(user):
    """Garde le compte « en ligne » pendant qu'une synchronisation attend."""
    with s.db(True) as c:
        c.execute('UPDATE congochat_presence SET seen_at=?,reachable_at=? WHERE user_id=?', (s.now(), s.now(), user))


# ---------------------------------------------------------------- écriture des messages

def clean_meta(value):
    if value in (None, '', {}):
        return ''
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            raise s.Problem('Informations du message invalides.')
    if not isinstance(value, dict):
        raise s.Problem('Informations du message invalides.')
    raw = json.dumps(value, ensure_ascii=False, separators=(',', ':'))
    if len(raw) > 4000:
        raise s.Problem('Informations du message trop longues.')
    return raw


def finish_message(c, mid, tid, user, people, receipts=True):
    if receipts:
        c.executemany('INSERT INTO congochat_receipts(message_id,user_id) VALUES (?,?)', [(mid, u) for u in people if u != user])
    c.execute('UPDATE congochat_threads SET updated_at=? WHERE id=?', (s.now(), tid))
    c.execute('UPDATE congochat_members SET hidden=0 WHERE thread_id=?', (tid,))  # une discussion supprimée revient avec un nouveau message
    c.execute('UPDATE congochat_members SET last_read_seq=(SELECT rowid FROM congochat_messages WHERE id=?),unread_mark=0 WHERE thread_id=? AND user_id=?', (mid, tid, user))
    event(c, people, 'message', mid)


def system(c, tid, actor, what, **details):
    """Ligne d'information dans la discussion (membre ajouté, groupe renommé…)."""
    mid = s.uid()
    c.execute("INSERT INTO congochat_messages(id,thread_id,sender_id,kind,created_at,client_id,meta) VALUES (?,?,?,'system',?,?,?)",
              (mid, tid, actor, s.now(), 'sys-' + mid, json.dumps(dict(e=what, **details), ensure_ascii=False)))
    c.execute('UPDATE congochat_threads SET updated_at=? WHERE id=?', (s.now(), tid))
    event(c, participants(c, tid), 'message', mid)


def writable(c, user, thread, people):
    if thread['kind'] == 'direct' and any(blocked(c, user, u) for u in people if u != user):
        raise s.Problem('Contact bloqué.', 403)
    if thread['announce'] and thread['m_role'] != 'admin':
        raise s.Problem('Seuls les administrateurs peuvent écrire dans ce groupe.', 403)


def check_reply(c, reply, tid):
    if reply and not c.execute('SELECT 1 FROM congochat_messages WHERE id=? AND thread_id=?', (reply, tid)).fetchone():
        raise s.Problem('Réponse invalide.')
    return reply or None


def resolve(c, user, data):
    """Comptes désignés par identifiant congolais (`usernames`) ou par identifiant interne (`user_ids`)."""
    names, ids = data.get('usernames', []), data.get('user_ids', [])
    if not isinstance(names, list) or not isinstance(ids, list) or any(not isinstance(n, str) for n in names + ids) or not 1 <= len(names) + len(ids) <= 100:
        raise s.Problem('Choisissez entre 1 et 100 contacts.')
    found = []
    for name in names:
        r = c.execute('SELECT id FROM users WHERE username=? COLLATE NOCASE', (name.lower().removesuffix('@congo.cd').strip(),)).fetchone()
        if not r:
            raise s.Problem('Compte Congolais introuvable : ' + name[:80], 404)
        found.append(r['id'])
    for value in ids:
        if not c.execute('SELECT 1 FROM users WHERE id=?', (value,)).fetchone():
            raise s.Problem('Compte Congolais introuvable.', 404)
        found.append(value)
    for other in found:
        if blocked(c, user, other):
            raise s.Problem('Contact bloqué.', 403)
    return [u for u in dict.fromkeys(found) if u != user]


def named(c, ids):
    view = View(c)
    return [dict(id=u, name=display(view.profile(u))) for u in ids]


VOICE_INPUT = {'audio/webm': 'matroska', 'audio/ogg': 'ogg', 'audio/mp4': 'mp4', 'audio/x-m4a': 'mp4', 'audio/wav': 'wav'}


def voice_to_m4a(payload, mime):
    """Message vocal en AAC mono. Le format d'entrée est imposé : jamais de détection automatique."""
    import subprocess
    import tempfile
    import imageio_ffmpeg
    with tempfile.TemporaryDirectory(prefix='voice-', dir=media_root()) as tmp:
        source, out = Path(tmp) / 'source', Path(tmp) / 'voice.m4a'
        source.write_bytes(payload)
        try:
            subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-nostdin', '-loglevel', 'error', '-y', '-f', VOICE_INPUT[mime], '-i', str(source), '-vn', '-ac', '1',
                            '-ar', '32000', '-c:a', 'aac', '-b:a', '40k', '-movflags', '+faststart', '-t', '900', str(out)], check=True, capture_output=True, timeout=60)
            data = out.read_bytes()
            return data if len(data) > 200 else None
        except (subprocess.SubprocessError, OSError):
            return None


def upload(user, tid, client, filename, mime, payload, caption='', reply='', meta=''):
    if not isinstance(caption, str) or len(caption) > 2000:
        raise s.Problem('Légende trop longue.')
    if not 8 <= len(client) <= 100:
        raise s.Problem('Identifiant de transfert invalide.')
    if not payload or len(payload) > MAX_MEDIA:
        raise s.Problem('Fichier limité à 64 Mo.', 413)
    if not re.fullmatch(r'[a-zA-Z0-9.+_-]+/[a-zA-Z0-9.+_-]+', mime):
        mime = 'application/octet-stream'
    meta = clean_meta(meta)
    if '"voice":true' in meta and mime in VOICE_INPUT:
        with s.db() as c:  # droits et doublon vérifiés avant de lancer la conversion
            member(c, user, tid)
            known = c.execute('SELECT 1 FROM congochat_messages WHERE sender_id=? AND client_id=?', (user, client)).fetchone()
        converted = None if known else voice_to_m4a(payload, mime)
        if converted:
            payload, mime, filename = converted, 'audio/mp4', 'vocal.m4a'
    mid = s.uid()
    path = media_root() / mid
    with s.db(True) as c:
        thread = member(c, user, tid)
        people = participants(c, tid)
        writable(c, user, thread, people)
        old = c.execute('SELECT id FROM congochat_messages WHERE sender_id=? AND client_id=?', (user, client)).fetchone()
        if old:
            return {'message': View(c, user).message(old[0])}
        total = c.execute("SELECT COALESCE(SUM(media_size),0) FROM congochat_messages WHERE sender_id=? AND media_path<>''", (user,)).fetchone()[0]
        if total + len(payload) > USER_MEDIA_QUOTA:
            raise s.Problem('Espace de partage plein (1 Go). Supprimez d’anciens fichiers envoyés.', 413)
        kind = mime.split('/')[0] if mime.split('/')[0] in ('image', 'video', 'audio') else 'file'
        reply = check_reply(c, reply, tid)
        try:
            with path.open('xb') as out:
                out.write(payload)
            path.chmod(0o600)
            c.execute('INSERT INTO congochat_messages(id,thread_id,sender_id,kind,mime,filename,media_path,media_size,created_at,client_id,sha256,body,reply_to,meta) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                      (mid, tid, user, kind, mime, Path(filename).name[:200], str(path), len(payload), s.now(), client, hashlib.sha256(payload).hexdigest(), caption, reply, meta))
            finish_message(c, mid, tid, user, people)
            return {'message': View(c, user).message(mid)}
        except BaseException:
            path.unlink(missing_ok=True)
            raise


# ---------------------------------------------------------------- actions

def action(user, path, data):
    with s.db(True) as c:
        view = View(c, user)

        # ----- profil
        if path == 'profile':
            name = s.text(data, 'display_name', 1, 80)
            about = s.text(data, 'about', 0, 180)
            ensure_profile(c, user)
            c.execute('UPDATE congochat_profiles SET display_name=?,about=? WHERE user_id=?', (name, about, user))
            return {'user': profile(c, user, user)}
        if path == 'privacy':
            ensure_profile(c, user)
            for key in ('presence_visibility', 'avatar_visibility', 'status_visibility'):
                if key in data:
                    if data[key] not in ('contacts', 'nobody'):
                        raise s.Problem('Réglage de confidentialité invalide.')
                    c.execute(f'UPDATE congochat_profiles SET {key}=? WHERE user_id=?', (data[key], user))
            if 'read_receipts' in data:
                if not isinstance(data['read_receipts'], bool):
                    raise s.Problem('Réglage invalide.')
                c.execute('UPDATE congochat_profiles SET read_receipts=? WHERE user_id=?', (int(data['read_receipts']), user))
            return {'user': profile(c, user, user)}
        if path == 'presence':
            thread = data.get('thread_id', '') or ''
            if thread:
                member(c, user, thread)
            typing_at = s.now() if data.get('typing') and thread else 0
            c.execute('''INSERT INTO congochat_presence(user_id,seen_at,typing_thread,typing_at,reachable_at) VALUES (?,?,?,?,?)
                ON CONFLICT(user_id) DO UPDATE SET seen_at=excluded.seen_at,reachable_at=excluded.reachable_at,typing_thread=excluded.typing_thread,typing_at=excluded.typing_at''',
                      (user, s.now(), thread, typing_at, s.now()))
            if thread:
                bump(u for u in participants(c, thread) if u != user)
            return {'ok': True}
        if path == 'block':
            other = s.text(data, 'user_id')
            if other == user or not view.profile(other):
                raise s.Problem('Contact invalide.')
            if data.get('blocked', True):
                c.execute('INSERT OR IGNORE INTO congochat_blocks VALUES (?,?)', (user, other))
            else:
                c.execute('DELETE FROM congochat_blocks WHERE user_id=? AND blocked_id=?', (user, other))
            bump([user, other])
            return {'ok': True}

        # ----- discussions
        if path == 'threads':
            others = resolve(c, user, data)
            if not others:
                raise s.Problem('Choisissez un autre compte.')
            group = bool(data.get('group')) or len(others) > 1
            if not group:
                for r in c.execute("SELECT t.id FROM congochat_threads t JOIN congochat_members m ON m.thread_id=t.id WHERE t.kind='direct' AND m.user_id=?", (user,)):
                    if set(participants(c, r['id'])) == {user, others[0]}:
                        c.execute('UPDATE congochat_members SET hidden=0 WHERE thread_id=? AND user_id=?', (r['id'], user))
                        event(c, [user], 'thread', r['id'])
                        return {'id': r['id']}
            if group and len(others) > 255:
                raise s.Problem('Groupe limité à 256 membres.')
            tid = s.uid()
            c.execute('INSERT INTO congochat_threads(id,kind,title,created_by,created_at,updated_at,description) VALUES (?,?,?,?,?,?,?)',
                      (tid, 'group' if group else 'direct', s.text(data, 'title', 1, 80) if group else '', user, s.now(), s.now(), s.text(data, 'description', 0, 500) if group and data.get('description') else ''))
            c.executemany('INSERT INTO congochat_members(thread_id,user_id,joined_at,role) VALUES (?,?,?,?)',
                          [(tid, user, s.now(), 'admin' if group else 'member')] + [(tid, u, s.now(), 'member') for u in others])
            event(c, [user] + others, 'thread', tid)
            if group:
                system(c, tid, user, 'created', title=data.get('title', ''))
            return {'id': tid}
        if path == 'thread-settings':
            tid = s.text(data, 'thread_id')
            member(c, user, tid)
            for key in ('pinned', 'archived', 'muted', 'unread_mark'):
                if key in data:
                    if not isinstance(data[key], bool):
                        raise s.Problem('Réglage invalide.')
                    c.execute(f'UPDATE congochat_members SET {key}=? WHERE thread_id=? AND user_id=?', (int(data[key]), tid, user))
            if data.get('pinned') and c.execute('SELECT count(*) FROM congochat_members WHERE user_id=? AND pinned=1', (user,)).fetchone()[0] > 5:
                raise s.Problem('Cinq discussions épinglées au maximum.')
            event(c, [user], 'thread', tid)
            return {'ok': True}
        if path in ('thread-clear', 'thread-delete'):
            tid = s.text(data, 'thread_id')
            thread = member(c, user, tid)
            if path == 'thread-delete' and thread['kind'] == 'group':
                raise s.Problem('Quittez le groupe avant de le supprimer de votre liste.')
            top = c.execute('SELECT COALESCE(MAX(rowid),0) FROM congochat_messages WHERE thread_id=?', (tid,)).fetchone()[0]
            c.execute('UPDATE congochat_members SET cleared_seq=?,last_read_seq=?,unread_mark=0,hidden=? WHERE thread_id=? AND user_id=?', (top, top, int(path == 'thread-delete'), tid, user))
            c.execute('DELETE FROM congochat_stars WHERE user_id=? AND message_id IN (SELECT id FROM congochat_messages WHERE thread_id=?)', (user, tid))
            event(c, [user], 'cleared', tid)
            return {'ok': True}
        if path == 'read':
            tid = s.text(data, 'thread_id')
            member(c, user, tid)
            top = c.execute('SELECT COALESCE(MAX(rowid),0) FROM congochat_messages WHERE thread_id=?', (tid,)).fetchone()[0]
            c.execute('UPDATE congochat_members SET last_read_seq=?,unread_mark=0 WHERE thread_id=? AND user_id=?', (top, tid, user))
            pending = c.execute('''SELECT r.message_id,x.sender_id FROM congochat_receipts r JOIN congochat_messages x ON x.id=r.message_id
                WHERE x.thread_id=? AND r.user_id=? AND (r.read_at IS NULL OR r.delivered_at IS NULL)''', (tid, user)).fetchall()
            mine = view.prefs(user)['read_receipts']
            for row in pending:
                shown = mine and view.prefs(row['sender_id'])['read_receipts']
                c.execute('UPDATE congochat_receipts SET delivered_at=COALESCE(delivered_at,?),read_at=COALESCE(read_at,?) WHERE message_id=? AND user_id=?',
                          (s.now(), s.now() if shown else None, row['message_id'], user))
                event(c, [row['sender_id']], 'message', row['message_id'])
            event(c, [user], 'thread', tid)
            return {'ok': True}
        if path == 'delivered':
            ids = data.get('message_ids', [])
            if data.get('all') is True:  # un appareil vient de se connecter : tout ce qui l'attendait est distribué
                ids = [r[0] for r in c.execute('SELECT message_id FROM congochat_receipts WHERE user_id=? AND delivered_at IS NULL LIMIT 300', (user,))]
            if not isinstance(ids, list) or len(ids) > 300 or any(not isinstance(i, str) for i in ids):
                raise s.Problem('Accusé invalide.')
            for mid in ids:
                row = c.execute('SELECT x.sender_id FROM congochat_receipts r JOIN congochat_messages x ON x.id=r.message_id WHERE r.message_id=? AND r.user_id=? AND r.delivered_at IS NULL', (mid, user)).fetchone()
                if row:
                    c.execute('UPDATE congochat_receipts SET delivered_at=? WHERE message_id=? AND user_id=?', (s.now(), mid, user))
                    event(c, [row['sender_id']], 'message', mid)
            return {'ok': True}

        # ----- groupes
        if path == 'group':
            tid = s.text(data, 'thread_id')
            thread = member(c, user, tid)
            if thread['kind'] != 'group':
                raise s.Problem('Discussion de groupe requise.')
            operation = data.get('action')
            before = participants(c, tid)
            if operation != 'leave' and thread['m_role'] != 'admin':
                raise s.Problem('Réservé aux administrateurs du groupe.', 403)
            if operation == 'rename':
                title = s.text(data, 'title', 1, 80)
                c.execute('UPDATE congochat_threads SET title=? WHERE id=?', (title, tid))
                system(c, tid, user, 'renamed', title=title)
            elif operation == 'describe':
                c.execute('UPDATE congochat_threads SET description=? WHERE id=?', (s.text(data, 'description', 0, 500), tid))
                system(c, tid, user, 'description')
            elif operation == 'announce':
                if not isinstance(data.get('on'), bool):
                    raise s.Problem('Réglage invalide.')
                c.execute('UPDATE congochat_threads SET announce=? WHERE id=?', (int(data['on']), tid))
                system(c, tid, user, 'announce', on=data['on'])
            elif operation == 'add':
                added = [u for u in resolve(c, user, data) if u not in before]
                if len(before) + len(added) > 256:
                    raise s.Problem('Groupe limité à 256 membres.')
                c.executemany('INSERT OR IGNORE INTO congochat_members(thread_id,user_id,joined_at,role) VALUES (?,?,?,?)', [(tid, u, s.now(), 'member') for u in added])
                if added:
                    system(c, tid, user, 'added', users=named(c, added))
            elif operation in ('promote', 'demote'):
                other = s.text(data, 'user_id')
                if other not in before or other == thread['created_by']:
                    raise s.Problem('Membre non modifiable.')
                c.execute('UPDATE congochat_members SET role=? WHERE thread_id=? AND user_id=?', ('admin' if operation == 'promote' else 'member', tid, other))
                system(c, tid, user, 'admin' if operation == 'promote' else 'unadmin', users=named(c, [other]))
            elif operation in ('remove', 'leave'):
                other = user if operation == 'leave' else s.text(data, 'user_id')
                if other not in before:
                    raise s.Problem('Membre introuvable.', 404)
                if operation == 'remove' and other in (thread['created_by'], user):
                    raise s.Problem('Ce membre ne peut pas être retiré.')
                system(c, tid, user, 'left' if operation == 'leave' else 'removed', users=named(c, [other]))
                c.execute('DELETE FROM congochat_members WHERE thread_id=? AND user_id=?', (tid, other))
                remaining = c.execute('SELECT user_id,role FROM congochat_members WHERE thread_id=? ORDER BY joined_at,rowid', (tid,)).fetchall()  # à la même seconde : le plus ancien inscrit
                if remaining and not any(r['role'] == 'admin' for r in remaining):
                    c.execute("UPDATE congochat_members SET role='admin' WHERE thread_id=? AND user_id=?", (tid, remaining[0]['user_id']))
                    c.execute('UPDATE congochat_threads SET created_by=? WHERE id=?', (remaining[0]['user_id'], tid))
                # Le membre parti ne reçoit plus rien de ce groupe.
                c.execute('DELETE FROM congochat_receipts WHERE user_id=? AND message_id IN (SELECT id FROM congochat_messages WHERE thread_id=?)', (other, tid))
                c.execute("DELETE FROM congochat_events WHERE user_id=? AND kind='message' AND object_id IN (SELECT id FROM congochat_messages WHERE thread_id=?)", (other, tid))
                event(c, [other], 'thread', tid)
            else:
                raise s.Problem('Action de groupe inconnue.')
            event(c, participants(c, tid), 'thread', tid)
            return {'ok': True}

        # ----- messages
        if path == 'messages':
            tid = s.text(data, 'thread_id')
            thread = member(c, user, tid)
            people = participants(c, tid)
            writable(c, user, thread, people)
            client = s.text(data, 'client_id', 8, 100)
            old = c.execute('SELECT id FROM congochat_messages WHERE sender_id=? AND client_id=?', (user, client)).fetchone()
            if old:
                return {'message': view.message(old[0])}
            body = s.text(data, 'body', 1, 8000)
            mid = s.uid()
            c.execute("INSERT INTO congochat_messages(id,thread_id,sender_id,kind,body,created_at,reply_to,client_id,meta) VALUES (?,?,?,'text',?,?,?,?,?)",
                      (mid, tid, user, body, s.now(), check_reply(c, data.get('reply_to'), tid), client, clean_meta(data.get('meta'))))
            finish_message(c, mid, tid, user, people)
            return {'message': view.message(mid)}
        if path == 'forward':
            ids, targets = data.get('message_ids', []), data.get('thread_ids', [])
            if not isinstance(ids, list) or not isinstance(targets, list) or not 1 <= len(ids) <= 30 or not 1 <= len(targets) <= 10 or any(not isinstance(i, str) for i in ids + targets):
                raise s.Problem('Transfert invalide (30 messages, 10 discussions au plus).')
            created, copied = [], []
            try:
                for tid in targets:
                    thread = member(c, user, tid)
                    people = participants(c, tid)
                    writable(c, user, thread, people)
                    for mid in ids:
                        source = c.execute('SELECT * FROM congochat_messages WHERE id=?', (mid,)).fetchone()
                        if not source or source['deleted_at'] or source['kind'] == 'system' or not view.visible_message(mid):
                            raise s.Problem('Message introuvable.', 404)
                        member(c, user, source['thread_id'])
                        new = s.uid()
                        media_path = ''
                        if source['media_path']:
                            target_file = media_root() / new
                            shutil.copyfile(media_file(source['media_path']), target_file)
                            target_file.chmod(0o600)
                            copied.append(target_file)
                            media_path = str(target_file)
                        meta = json.loads(source['meta']) if source['meta'] else {}
                        meta.pop('status', None)
                        c.execute('''INSERT INTO congochat_messages(id,thread_id,sender_id,kind,body,mime,filename,media_path,media_size,created_at,client_id,sha256,meta,forwarded)
                            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', (new, tid, user, source['kind'], source['body'], source['mime'], source['filename'], media_path,
                                                                    source['media_size'] if media_path else 0, s.now(), 'fwd-' + new, source['sha256'], clean_meta(meta), int(source['sender_id'] != user or source['forwarded'])))
                        finish_message(c, new, tid, user, people)
                        created.append(new)
            except BaseException:
                for item in copied:
                    item.unlink(missing_ok=True)
                raise
            return {'messages': [view.message(m) for m in created]}
        if path in ('edit', 'delete', 'react', 'star', 'played'):
            mid = s.text(data, 'message_id')
            row = c.execute('SELECT * FROM congochat_messages WHERE id=?', (mid,)).fetchone()
            if not row:
                raise s.Problem('Message introuvable.', 404)
            member(c, user, row['thread_id'])
            people = participants(c, row['thread_id'])
            if path == 'star':
                if data.get('starred', True):
                    c.execute('INSERT OR IGNORE INTO congochat_stars VALUES (?,?,?)', (user, mid, s.now()))
                else:
                    c.execute('DELETE FROM congochat_stars WHERE user_id=? AND message_id=?', (user, mid))
                event(c, [user], 'message', mid)
                return {'ok': True}
            if path == 'react':
                emoji = data.get('emoji', '')
                if not isinstance(emoji, str) or len(emoji) > 16 or row['deleted_at'] or row['kind'] == 'system':
                    raise s.Problem('Réaction invalide.')
                if emoji:
                    c.execute('INSERT INTO congochat_reactions VALUES (?,?,?,?) ON CONFLICT(message_id,user_id) DO UPDATE SET emoji=excluded.emoji,created_at=excluded.created_at', (mid, user, emoji, s.now()))
                else:
                    c.execute('DELETE FROM congochat_reactions WHERE message_id=? AND user_id=?', (mid, user))
            elif path == 'played':
                if row['kind'] == 'audio' and view.prefs(user)['read_receipts'] and view.prefs(row['sender_id'])['read_receipts']:
                    c.execute('UPDATE congochat_receipts SET played_at=COALESCE(played_at,?) WHERE message_id=? AND user_id=?', (s.now(), mid, user))
                people = [row['sender_id']]
            else:
                if row['sender_id'] != user:
                    admin = path == 'delete' and c.execute("SELECT 1 FROM congochat_members m JOIN congochat_threads t ON t.id=m.thread_id WHERE m.thread_id=? AND m.user_id=? AND m.role='admin' AND t.kind='group'", (row['thread_id'], user)).fetchone()
                    if not admin:
                        raise s.Problem('Ce message ne vous appartient pas.', 403)
                if path == 'edit':
                    if s.now() - row['created_at'] > 900:
                        raise s.Problem('Modification possible pendant 15 minutes.')
                    if row['deleted_at'] or row['kind'] == 'system':
                        raise s.Problem('Message non modifiable.')
                    c.execute('UPDATE congochat_messages SET body=?,edited_at=?,revision=revision+1 WHERE id=?', (s.text(data, 'body', 0 if row['kind'] != 'text' else 1, 8000), s.now(), mid))
                else:
                    if row['media_path']:
                        media_file(row['media_path']).unlink(missing_ok=True)
                    c.execute("UPDATE congochat_messages SET body='',media_path='',meta='',deleted_at=? WHERE id=?", (s.now(), mid))
                    c.execute('DELETE FROM congochat_reactions WHERE message_id=?', (mid,))
                    c.execute('DELETE FROM congochat_stars WHERE message_id=?', (mid,))
            event(c, people, 'message', mid)
            return {'ok': True}
        if path == 'hide':
            ids = data.get('message_ids', [])
            if not isinstance(ids, list) or not 1 <= len(ids) <= 100 or any(not isinstance(i, str) for i in ids):
                raise s.Problem('Sélection invalide.')
            for mid in ids:
                row = c.execute('SELECT thread_id FROM congochat_messages WHERE id=?', (mid,)).fetchone()
                if not row:
                    continue
                member(c, user, row['thread_id'])
                c.execute('INSERT OR IGNORE INTO congochat_hidden VALUES (?,?)', (user, mid))
                c.execute('DELETE FROM congochat_stars WHERE user_id=? AND message_id=?', (user, mid))
                event(c, [user], 'hidden', mid)
            return {'ok': True}

        # ----- statuts
        if path == 'status':
            body = s.text(data, 'body', 1, 700)
            color = data.get('color', '#0B6BCB')
            if not isinstance(color, str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', color):
                raise s.Problem('Couleur invalide.')
            sid = s.uid()
            c.execute("INSERT INTO congochat_statuses(id,user_id,body,color,media_path,mime,created_at,expires_at,kind) VALUES (?,?,?,?,'','',?,?,'text')", (sid, user, body, color, s.now(), s.now() + 86400))
            bump(known_by(c, user))
            return {'id': sid}
        if path in ('status-view', 'status-delete', 'status-views'):
            sid = s.text(data, 'status_id')
            row = c.execute('SELECT * FROM congochat_statuses WHERE id=? AND expires_at>?', (sid, s.now())).fetchone()
            if not row:
                raise s.Problem('Statut expiré.', 404)
            if path != 'status-view':
                if row['user_id'] != user:
                    raise s.Problem('Statut inaccessible.', 403)
                if path == 'status-views':
                    return {'views': [dict(user=view.profile(r['user_id']), seen_at=r['seen_at']) for r in c.execute('SELECT user_id,seen_at FROM congochat_status_views WHERE status_id=? ORDER BY seen_at DESC', (sid,))]}
                if row['media_path']:
                    media_file(row['media_path']).unlink(missing_ok=True)
                c.execute('DELETE FROM congochat_statuses WHERE id=?', (sid,))
                bump(known_by(c, user))
            else:
                status_for(c, user, sid)
                if row['user_id'] != user:
                    c.execute('INSERT OR IGNORE INTO congochat_status_views VALUES (?,?,?)', (sid, user, s.now()))
                    bump([row['user_id']])
            return {'ok': True}

        # ----- appels
        if path == 'call':
            tid = s.text(data, 'thread_id')
            thread = member(c, user, tid)
            peers = [u for u in participants(c, tid) if u != user]
            if thread['kind'] != 'direct' or len(peers) != 1:
                raise s.Problem('Les appels sont individuels.')
            if blocked(c, user, peers[0]):
                raise s.Problem('Contact bloqué.', 403)
            if c.execute("SELECT 1 FROM congochat_calls WHERE state IN ('ringing','accepted') AND (caller_id IN (?,?) OR callee_id IN (?,?))", (user, peers[0], user, peers[0])).fetchone():
                raise s.Problem('Un participant est déjà en appel.', 409)
            mode = data.get('mode', 'audio')
            if mode not in ('audio', 'video'):
                raise s.Problem('Type d’appel invalide.')
            cid = s.uid()
            c.execute("INSERT INTO congochat_calls(id,thread_id,caller_id,callee_id,state,created_at,updated_at,mode) VALUES (?,?,?,?,'ringing',?,?,?)", (cid, tid, user, peers[0], s.now(), s.now(), mode))
            bump([user, peers[0]])
            return {'id': cid}
        if path == 'call-state':
            cid = s.text(data, 'call_id')
            call = call_for(c, user, cid)
            state = data.get('state')
            allowed = (call['state'] == 'ringing' and ((state in ('accepted', 'declined') and user == call['callee_id']) or state == 'ended')) or (call['state'] == 'accepted' and state == 'ended')
            if not allowed:
                raise s.Problem('Transition d’appel invalide.', 409)
            c.execute("UPDATE congochat_calls SET state=?,updated_at=?,caller_seen=?,callee_seen=?,accepted_at=CASE WHEN ?='accepted' THEN ? ELSE accepted_at END WHERE id=?", (state, s.now(), s.now(), s.now(), state, s.now(), cid))
            bump([call['caller_id'], call['callee_id']])
            return {'ok': True}
    raise s.Problem('Action inconnue.', 404)


# ---------------------------------------------------------------- statuts

def known_by(c, user):
    return [r[0] for r in c.execute('SELECT DISTINCT m.user_id FROM congochat_members m JOIN congochat_members me ON me.thread_id=m.thread_id WHERE me.user_id=?', (user,))] + [user]


def status_for(c, user, sid):
    row = c.execute('SELECT * FROM congochat_statuses WHERE id=? AND expires_at>?', (sid, s.now())).fetchone()
    if not row:
        raise s.Problem('Statut expiré.', 404)
    if row['user_id'] != user and (blocked(c, user, row['user_id']) or preferences(c, row['user_id'])['status_visibility'] == 'nobody' or not contacts(c, user, row['user_id'])):
        raise s.Problem('Statut inaccessible.', 403)
    return row


def status_upload(user, client, caption, payload, mime):
    """Statut photo ou vidéo, normalisé par le même encodeur que les publications."""
    from . import social
    if not isinstance(client, str) or not 8 <= len(client) <= 100:
        raise s.Problem('Identifiant invalide.')
    if not isinstance(caption, str) or len(caption) > 700:
        raise s.Problem('Légende trop longue.')
    if mime not in ('image/jpeg', 'image/png', 'image/webp', 'video/mp4', 'video/webm', 'video/quicktime', 'video/3gpp'):
        raise s.Problem('Photo ou vidéo requise.', 415)
    if not payload or len(payload) > social.MAX_POST:
        raise s.Problem('Fichier limité à 32 Mo.', 413)
    with s.db() as c:
        old = c.execute('SELECT id FROM congochat_statuses WHERE user_id=? AND client_id=?', (user, client)).fetchone()
        if old:
            return {'id': old['id']}
        if c.execute('SELECT count(*) FROM congochat_statuses WHERE user_id=? AND expires_at>?', (user, s.now())).fetchone()[0] >= 30:
            raise s.Problem('Trente statuts au plus par jour.', 429)
    if not social.ENCODERS.acquire(timeout=90):
        raise s.Problem('Compression occupée, réessayez dans un instant.', 503)
    final = None
    try:
        import tempfile
        with tempfile.TemporaryDirectory(prefix='status-', dir=media_root()) as tmp:
            out, _thumb, kind = social.transcode(payload, mime, Path(tmp))
            sid = s.uid()
            final = media_root() / ('status-' + sid + out.suffix)
            out.replace(final)
            final.chmod(0o600)
            with s.db(True) as c:
                c.execute('INSERT INTO congochat_statuses(id,user_id,body,color,media_path,mime,created_at,expires_at,kind,client_id) VALUES (?,?,?,?,?,?,?,?,?,?)',
                          (sid, user, caption.strip(), '#101418', str(final), 'image/jpeg' if kind == 'image' else 'video/mp4', s.now(), s.now() + 86400, kind, client))
                bump(known_by(c, user))
            final = None
            return {'id': sid}
    finally:
        if final:
            final.unlink(missing_ok=True)
        social.ENCODERS.release()


# ---------------------------------------------------------------- images de profil et de groupe

def set_avatar(user, payload):
    payload = jpeg(payload)
    with s.db(True) as c:
        ensure_profile(c, user)
        c.execute('UPDATE congochat_profiles SET avatar=?,avatar_version=? WHERE user_id=?', (payload, hashlib.sha256(payload).hexdigest()[:24], user))
        bump(known_by(c, user))
        return {'user': profile(c, user, user)}


def remove_avatar(user):
    with s.db(True) as c:
        c.execute("UPDATE congochat_profiles SET avatar=NULL,avatar_version='' WHERE user_id=?", (user,))
        return {'user': profile(c, user, user)}


def set_thread_avatar(user, tid, payload):
    payload = jpeg(payload)
    with s.db(True) as c:
        thread = member(c, user, tid)
        if thread['kind'] != 'group' or thread['m_role'] != 'admin':
            raise s.Problem('Réservé aux administrateurs du groupe.', 403)
        c.execute('UPDATE congochat_threads SET avatar=?,avatar_version=? WHERE id=?', (payload, hashlib.sha256(payload).hexdigest()[:24], tid))
        system(c, tid, user, 'avatar')
        event(c, participants(c, tid), 'thread', tid)
        return {'ok': True}


# ---------------------------------------------------------------- appels et entretien

def call_for(c, user, cid):
    row = c.execute('SELECT * FROM congochat_calls WHERE id=? AND (caller_id=? OR callee_id=?)', (cid, user, user)).fetchone()
    if not row:
        raise s.Problem('Appel inaccessible.', 404)
    return row


def cleanup():
    global _last_cleanup
    if s.now() - _last_cleanup < 30 or not _cleanup_lock.acquire(False):
        return
    try:
        with s.db(True) as c:
            c.execute("UPDATE congochat_calls SET state='ended',updated_at=? WHERE (state='ringing' AND created_at<?) OR (state='accepted' AND (COALESCE(caller_seen,updated_at)<? OR COALESCE(callee_seen,updated_at)<?))",
                      (s.now(), s.now() - 60, s.now() - 45, s.now() - 45))
            for row in c.execute("SELECT media_path FROM congochat_statuses WHERE expires_at<=? AND media_path<>''", (s.now(),)):
                media_file(row['media_path']).unlink(missing_ok=True)
            c.execute('DELETE FROM congochat_statuses WHERE expires_at<=?', (s.now(),))
            old = c.execute('SELECT id,media_path FROM congochat_messages WHERE created_at<? LIMIT 2000', (s.now() - RETENTION,)).fetchall()
            for row in old:
                if row['media_path']:
                    media_file(row['media_path']).unlink(missing_ok=True)
                c.execute('UPDATE congochat_messages SET reply_to=NULL WHERE reply_to=?', (row['id'],))
                c.execute('DELETE FROM congochat_messages WHERE id=?', (row['id'],))
            c.execute('DELETE FROM congochat_events WHERE created_at<?', (s.now() - 30 * 86400,))
            c.execute('DELETE FROM congochat_tokens WHERE expires_at<?', (s.now(),))
            c.execute('DELETE FROM congochat_devices WHERE NOT EXISTS(SELECT 1 FROM congochat_tokens t WHERE t.device_id=congochat_devices.id)')
            c.execute("DELETE FROM congochat_signals WHERE created_at<? OR call_id IN (SELECT id FROM congochat_calls WHERE state IN ('ended','declined'))", (s.now() - 86400,))
        _last_cleanup = s.now()
    finally:
        _cleanup_lock.release()
