"""Transactional state shared with the service registry; no network dependency."""
from contextlib import contextmanager, closing
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
import threading

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError
import congo_registry as registry
from congo_config import index_path

ROOT = Path(__file__).resolve().parents[2]
HASHER = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
HASH_SLOTS = threading.BoundedSemaphore(2)
DUMMY_HASH = HASHER.hash(secrets.token_urlsafe(32))
SESSION_SECONDS = 7 * 86400
IDLE_SECONDS = 86400
RESERVED = set('congo www auth compte console docs api time search registry admin status downloads packages apps hosting mail chat video files news mytube wikipedia wiki congochat voix ai'.split())


class Problem(Exception):
    def __init__(self, message, status=400):
        self.message, self.status = message, status
        super().__init__(message)


def now():
    return int(time.time())


def uid():
    return secrets.token_urlsafe(24)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


@contextmanager
def db(write=False):
    connection = sqlite3.connect(registry.DATABASE, timeout=15, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute('PRAGMA foreign_keys=ON')
    if write:
        connection.execute('PRAGMA secure_delete=ON')
    try:
        connection.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        yield connection
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.close()


def backup(destination=None):
    folder = Path(destination or Path(registry.DATABASE).parent / 'backups')
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = folder / f'congo-{time.time_ns()}.db'
    fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    with closing(sqlite3.connect(registry.DATABASE)) as source, closing(sqlite3.connect(target)) as out:
        source.backup(out)
        out.execute('PRAGMA journal_mode=DELETE')
        # Les discussions CongoChat sont conservées ; les sessions, les statuts
        # éphémères et la signalisation d'appel ne vont jamais dans une sauvegarde.
        if out.execute("SELECT 1 FROM sqlite_master WHERE name='congochat_messages'").fetchone():
            out.execute('PRAGMA secure_delete=ON')
            out.execute('DELETE FROM congochat_statuses')
            out.execute('DELETE FROM congochat_status_views') if out.execute("SELECT 1 FROM sqlite_master WHERE name='congochat_status_views'").fetchone() else None
            out.execute('DELETE FROM congochat_tokens')
            if out.execute("SELECT 1 FROM sqlite_master WHERE name='congochat_devices'").fetchone():
                out.execute('DELETE FROM congochat_devices')
            out.execute('DELETE FROM congochat_signals')
            out.execute("UPDATE congochat_calls SET state='ended'")
            out.commit()
            out.execute('VACUUM')
    # Index is public; copy beside the consistent database snapshot.
    index = index_path()
    if index.exists():
        target.with_suffix('.index.json').write_bytes(index.read_bytes())
    return target


def initialize():
    registry.init_database()
    registry.seed_system_services()
    with sqlite3.connect(registry.DATABASE) as connection:
        exists = connection.execute("SELECT 1 FROM sqlite_master WHERE name='platform_migrations'").fetchone()
        version = connection.execute('SELECT MAX(version) FROM platform_migrations').fetchone()[0] if exists else 0
    pending = [path for path in sorted((ROOT / 'migrations').glob('*.sql')) if int(path.name.split('_')[0]) > (version or 0)]
    if pending:
        backup()
        for path in pending:
            with sqlite3.connect(registry.DATABASE) as connection:
                connection.executescript('BEGIN IMMEDIATE;\n' + path.read_text() + '\nCOMMIT;')
    with sqlite3.connect(registry.DATABASE) as connection:
        connection.execute('PRAGMA journal_mode=WAL')
    os.chmod(registry.DATABASE, 0o600)
    with db(True) as connection:
        for domain, name in [('compte.congo.cd', 'Compte Congolais'), ('auth.congo.cd', 'CongoNet Identity'), ('console.congo.cd', 'CongoNet Console'), ('mytube.congo.cd', 'MyTube'), ('congochat.congo.cd', 'CongoChat'), ('gpt.congo.cd', 'Congo GPT')]:
            connection.execute('''INSERT OR IGNORE INTO services
                (domain,name,type,category,scheme,host,port,status,indexable,system,owner_type,created_at,updated_at)
                VALUES (?,?,'system','Infrastructure','https','127.0.0.1',443,'active',0,1,'system',?,?)''',
                (domain, name, registry.now_iso(), registry.now_iso()))
        connection.execute("UPDATE services SET indexable=1,category='Vidéo',description='MyTube : vidéos, chaînes et créateurs du réseau CongoNet.' WHERE domain='mytube.congo.cd' AND system=1")
        connection.execute("UPDATE services SET indexable=1,category='Compte',description='Compte Congolais : identité et sessions du réseau.' WHERE domain='compte.congo.cd' AND system=1")
        connection.execute("UPDATE services SET indexable=1,category='Développeurs',description='CongoNet Console : projets et publication du réseau.' WHERE domain='console.congo.cd' AND system=1")
        connection.execute("UPDATE services SET indexable=1,category='Communication',description='CongoChat : messagerie privée CongoNet pour les discussions individuelles et de groupe, le partage de médias et les appels audio et vidéo via votre compte congolais, même sans Internet extérieur.' WHERE domain='congochat.congo.cd' AND system=1")
        connection.execute("UPDATE services SET indexable=1,category='Assistant',description='Congo GPT : assistant du réseau CongoNet pour poser des questions, écrire des textes, des tableaux et du code, sans Internet.' WHERE domain='gpt.congo.cd' AND system=1")
        connection.execute("UPDATE services SET name='MyTube (ancienne adresse)',indexable=0 WHERE domain='video.congo.cd' AND system=1")
        connection.execute("UPDATE services SET indexable=0 WHERE domain='registry.congo.cd' AND system=1")


def audit(connection, user_id, event, project_id=None, detail=''):
    connection.execute('INSERT INTO audit_events(user_id,project_id,event,detail,created_at) VALUES (?,?,?,?,?)',
                       (user_id, project_id, event, detail[:300], now()))


def text(data, name, minimum=1, maximum=120):
    value = data.get(name, '')
    if not isinstance(value, str) or not minimum <= len(value.strip()) <= maximum:
        raise Problem(f'Champ {name} : entre {minimum} et {maximum} caractères.')
    return value.strip()


def password(data, key='password'):
    value = data.get(key)
    if not isinstance(value, str) or not 12 <= len(value) <= 256:
        raise Problem('Le mot de passe doit contenir entre 12 et 256 caractères.')
    return value


def hash_password(value):
    if not HASH_SLOTS.acquire(timeout=2):
        raise Problem('Serveur occupé, réessayez dans quelques secondes.', 503)
    try:
        return HASHER.hash(value)
    finally:
        HASH_SLOTS.release()


def verify_password(encoded, value):
    if not isinstance(value, str) or len(value) > 256:
        return False
    if not HASH_SLOTS.acquire(timeout=2):
        raise Problem('Serveur occupé, réessayez dans quelques secondes.', 503)
    try:
        return HASHER.verify(encoded, value)
    except (VerificationError, InvalidHashError):
        return False
    finally:
        HASH_SLOTS.release()


def limit(bucket, maximum=10, seconds=900):
    key = digest(bucket)
    with db(True) as connection:
        connection.execute('DELETE FROM login_limits WHERE resets_at <= ?', (now(),))
        row = connection.execute('SELECT * FROM login_limits WHERE bucket=?', (key,)).fetchone()
        if row and row['attempts'] >= maximum:
            raise Problem('Trop de tentatives. Réessayez dans 15 minutes.', 429)
        connection.execute('''INSERT INTO login_limits VALUES (?,1,?)
            ON CONFLICT(bucket) DO UPDATE SET attempts=attempts+1''', (key, now() + seconds))


def device(token, host, create=False):
    with db(True) as connection:
        row = connection.execute('SELECT * FROM devices WHERE token_hash=? AND host=?', (digest(token), host)).fetchone() if token else None
        if row:
            return dict(row), None
        if not create:
            return None, None
        token = uid()
        entry = dict(id=uid(), token_hash=digest(token), host=host, csrf=uid(), active_session=None, created_at=now())
        connection.execute('INSERT INTO devices VALUES (:id,:token_hash,:host,:csrf,:active_session,:created_at)', entry)
        return entry, token


def valid_session(connection, session_id):
    row = connection.execute('''SELECT s.*,u.username,u.first_name,u.last_name,u.language
        FROM sessions s JOIN users u ON u.id=s.user_id
        WHERE s.id=? AND s.revoked_at IS NULL AND s.expires_at>? AND s.last_seen>?''',
        (session_id, now(), now() - IDLE_SECONDS)).fetchone()
    if row and row['parent_id']:
        parent = connection.execute('SELECT * FROM sessions WHERE id=? AND revoked_at IS NULL AND expires_at>? AND last_seen>?',
            (row['parent_id'], now(), now() - IDLE_SECONDS)).fetchone()
        if not parent:
            return None
    return dict(row) if row else None


def current(dev, required=True):
    with db(True) as connection:
        session = valid_session(connection, dev['active_session']) if dev else None
        if session:
            connection.execute('UPDATE sessions SET last_seen=? WHERE id IN (?,?)', (now(), session['id'], session['parent_id']))
    if not session and required:
        raise Problem('Connectez-vous pour continuer.', 401)
    return session


def public_user(session):
    result = {key: session[key] for key in ('user_id', 'username', 'first_name', 'last_name', 'language')}
    result['email'] = session['username'] + '@congo.cd'
    return result


def account_name(value):
    """Accept the CongoNet address while preserving existing local-part rows."""
    value = value.strip().lower()
    return value.removesuffix('@congo.cd')


def add_session(connection, dev, user_id, label, parent_id=None):
    existing = connection.execute('SELECT id FROM sessions WHERE device_id=? AND user_id=? AND revoked_at IS NULL', (dev['id'], user_id)).fetchall()
    for row in existing:
        connection.execute('UPDATE sessions SET revoked_at=? WHERE id=? OR parent_id=?', (now(), row['id'], row['id']))
    count = sum(bool(valid_session(connection, row['id'])) for row in connection.execute(
        'SELECT id FROM sessions WHERE device_id=? AND revoked_at IS NULL', (dev['id'],)).fetchall())
    if count >= 10:
        raise Problem('Dix comptes sont déjà présents. Déconnectez un compte avant d’en ajouter un.', 409)
    session_id = uid()
    connection.execute('INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?,?)',
        (session_id, user_id, dev['id'], parent_id, now(), now(), now() + SESSION_SECONDS, None, label[:140]))
    token = uid()
    connection.execute('UPDATE devices SET active_session=?,token_hash=?,csrf=? WHERE id=?',
        (session_id, digest(token), uid(), dev['id']))
    audit(connection, user_id, 'session.created')
    return token


def register(dev, data, label):
    username = account_name(text(data, 'username', 3, 42))
    if not re.fullmatch(r'[a-z][a-z0-9_.-]{2,31}', username):
        raise Problem('Identifiant : 3 à 32 lettres minuscules, chiffres, points, tirets ou underscores.')
    first, last = text(data, 'first_name', 1, 80), text(data, 'last_name', 1, 80)
    encoded = hash_password(password(data))
    try:
        with db(True) as connection:
            user_id = uid()
            connection.execute('INSERT INTO users VALUES (?,?,?,?,?,?,?)', (user_id, username, first, last, encoded, 'fr', now()))
            token = add_session(connection, dev, user_id, label)
            audit(connection, user_id, 'account.created')
            return token
    except sqlite3.IntegrityError:
        raise Problem('Cet identifiant est déjà utilisé.', 409)


def login(dev, data, label):
    username = account_name(text(data, 'username', 1, 42))
    if not re.fullmatch(r'[a-z][a-z0-9_.-]{2,31}', username):
        raise Problem('Adresse congo.cd invalide.', 401)
    limit('login-user:' + username, 15)
    with db() as connection:
        user = connection.execute('SELECT * FROM users WHERE username=?', (username,)).fetchone()
    if not verify_password(user['password_hash'] if user else DUMMY_HASH, data.get('password')):
        with db(True) as connection:
            audit(connection, user['id'] if user else None, 'login.failed')
        raise Problem('Identifiant ou mot de passe incorrect.', 401)
    encoded = hash_password(data['password']) if HASHER.check_needs_rehash(user['password_hash']) else user['password_hash']
    with db(True) as connection:
        fresh = connection.execute('SELECT password_hash FROM users WHERE id=?', (user['id'],)).fetchone()
        if fresh['password_hash'] != user['password_hash']:
            raise Problem('Le mot de passe a changé. Recommencez la connexion.', 409)
        connection.execute('UPDATE users SET password_hash=? WHERE id=?', (encoded, user['id']))
        return add_session(connection, dev, user['id'], label)


def bootstrap(dev):
    session = current(dev, False)
    with db() as connection:
        accounts = []
        for row in connection.execute('SELECT id FROM sessions WHERE device_id=? AND revoked_at IS NULL', (dev['id'],)):
            candidate = valid_session(connection, row['id'])
            if candidate:
                accounts.append(dict(public_user(candidate), session_id=candidate['id']))
    return dict(csrf=dev['csrf'], user=public_user(session) if session else None, accounts=accounts)


def account_action(dev, session, action, data):
    with db(True) as connection:
        if action == 'switch':
            candidate = valid_session(connection, data.get('session_id'))
            if not candidate or candidate['device_id'] != dev['id']:
                raise Problem('Compte indisponible.', 404)
            token = uid()
            connection.execute('UPDATE devices SET active_session=?,token_hash=?,csrf=? WHERE id=?',
                (candidate['id'], digest(token), uid(), dev['id']))
            return token
        if action == 'logout':
            connection.execute('UPDATE sessions SET revoked_at=? WHERE id=? OR parent_id=?', (now(), session['id'], session['id']))
            connection.execute('UPDATE devices SET active_session=NULL,csrf=? WHERE id=?', (uid(), dev['id']))
            audit(connection, session['user_id'], 'session.logout')
        elif action == 'revoke':
            target = connection.execute('SELECT id FROM sessions WHERE id=? AND user_id=?', (data.get('session_id'), session['user_id'])).fetchone()
            if not target:
                raise Problem('Session introuvable.', 404)
            connection.execute('UPDATE sessions SET revoked_at=? WHERE id=? OR parent_id=?', (now(), target['id'], target['id']))
            audit(connection, session['user_id'], 'session.revoked')
        elif action == 'logout-all':
            connection.execute('UPDATE sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL', (now(), session['user_id']))
            audit(connection, session['user_id'], 'session.revoked_all')
        elif action == 'profile':
            connection.execute('UPDATE users SET first_name=?,last_name=? WHERE id=?',
                (text(data, 'first_name', 1, 80), text(data, 'last_name', 1, 80), session['user_id']))
            audit(connection, session['user_id'], 'account.updated')
        else:
            raise Problem('Action inconnue.', 404)


def change_password(session, data):
    with db() as connection:
        old = connection.execute('SELECT password_hash FROM users WHERE id=?', (session['user_id'],)).fetchone()[0]
    if not verify_password(old, data.get('current_password')):
        raise Problem('Mot de passe actuel incorrect.', 403)
    encoded = hash_password(password(data, 'new_password'))
    with db(True) as connection:
        result = connection.execute('UPDATE users SET password_hash=? WHERE id=? AND password_hash=?', (encoded, session['user_id'], old))
        if result.rowcount != 1:
            raise Problem('Le compte a été modifié. Reconnectez-vous.', 409)
        connection.execute('UPDATE sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL', (now(), session['user_id']))
        audit(connection, session['user_id'], 'password.changed')


def role(connection, user_id, project):
    if project['organization_id']:
        row = connection.execute('SELECT role FROM memberships WHERE organization_id=? AND user_id=?', (project['organization_id'], user_id)).fetchone()
        return row['role'] if row else None
    return 'owner' if project['owner_id'] == user_id else None


def project_for(connection, user_id, project_id, write=False, owner=False):
    row = connection.execute('SELECT * FROM projects WHERE id=?', (project_id,)).fetchone()
    permission = role(connection, user_id, row) if row else None
    if not permission:
        raise Problem('Projet introuvable.', 404)
    if (write and permission == 'viewer') or (owner and permission not in ('owner','admin')):
        raise Problem('Votre rôle ne permet pas cette action.', 403)
    return dict(row), permission


def domain_name(value):
    if not isinstance(value, str):
        raise Problem('Nom de domaine invalide.')
    label = value.lower().strip().removesuffix('.congo.cd')
    if not re.fullmatch(r'[a-z][a-z0-9-]{1,61}[a-z0-9]', label):
        raise Problem('Domaine : 3 à 63 lettres, chiffres ou tirets ; commencer par une lettre.')
    if label in RESERVED:
        raise Problem('Ce nom est réservé à l’infrastructure CongoNet.', 409)
    return label + '.congo.cd'


def available(value):
    domain = domain_name(value)
    with db() as connection:
        exists = connection.execute('SELECT 1 FROM services WHERE domain=?', (domain,)).fetchone()
    return dict(domain=domain, available=not bool(exists))


def create_project(user_id, data):
    name, description = text(data, 'name', 1, 100), text(data, 'description', 0, 1000)
    kind = data.get('type', 'webapp')
    if kind not in ('website','webapp','api','service','content','mobile'):
        raise Problem('Type de projet invalide.')
    org = data.get('organization_id') or None
    with db(True) as connection:
        if org:
            member = connection.execute('SELECT role FROM memberships WHERE organization_id=? AND user_id=?', (org, user_id)).fetchone()
            if not member or member['role'] == 'viewer':
                raise Problem('Organisation inaccessible.', 403)
        project_id = uid()
        connection.execute('''INSERT INTO projects(id,owner_id,organization_id,name,description,type,verification_token,created_at,updated_at)
            VALUES (?,?,?,?,?,?,?,?,?)''', (project_id, user_id, org, name, description, kind, uid(), now(), now()))
        audit(connection, user_id, 'project.created', project_id)
        return project_id


def list_projects(user_id):
    with db() as connection:
        rows = connection.execute('''SELECT p.* FROM projects p WHERE
            (p.organization_id IS NULL AND p.owner_id=?) OR p.organization_id IN
            (SELECT organization_id FROM memberships WHERE user_id=?) ORDER BY p.updated_at DESC''', (user_id, user_id)).fetchall()
        return [dict(row, role=role(connection, user_id, row), indexing_pending=bool(connection.execute('SELECT 1 FROM crawl_queue WHERE project_id=?', (row['id'],)).fetchone())) for row in rows]


def update_project(user_id, project_id, data):
    from .gateway import validate_endpoint
    with db(True) as connection:
        project, permission = project_for(connection, user_id, project_id, write=True)
        if data.get('version') != project['version']:
            raise Problem('Le projet a changé. Rechargez avant de réessayer.', 409)
        name, description = text(data, 'name', 1, 100), text(data, 'description', 0, 1000)
        endpoint = text(data, 'endpoint', 0, 200)
        if endpoint:
            endpoint = validate_endpoint(endpoint)
        if not isinstance(data.get('indexable', True), bool):
            raise Problem('Option d’indexation invalide.')
        connection.execute('''UPDATE projects SET name=?,description=?,endpoint=?,indexable=?,status='draft',
            version=version+1,check_result=NULL,checked_at=NULL,updated_at=? WHERE id=?''',
            (name, description, endpoint, int(data.get('indexable', True)), now(), project_id))
        if project['domain']:
            connection.execute("UPDATE services SET status='reserved',indexable=0,updated_at=? WHERE domain=? AND owner_id=?", (registry.now_iso(), project['domain'], project_id))
        connection.execute('DELETE FROM crawl_queue WHERE project_id=?', (project_id,))
        audit(connection, user_id, 'project.updated', project_id)


def reserve_domain(user_id, project_id, data):
    domain = domain_name(data.get('domain'))
    try:
        with db(True) as connection:
            project, _ = project_for(connection, user_id, project_id, write=True)
            if project['domain']:
                raise Problem('Ce projet possède déjà un domaine.', 409)
            stamp = registry.now_iso()
            connection.execute('''INSERT INTO services(domain,name,description,type,category,scheme,host,port,status,indexable,system,owner_type,owner_id,created_at,updated_at)
                VALUES (?,?,?,?,'Communauté','https','127.0.0.1',443,'reserved',0,0,'project',?,?,?)''',
                (domain, project['name'], project['description'], project['type'], project_id, stamp, stamp))
            connection.execute('UPDATE projects SET domain=?,version=version+1,updated_at=? WHERE id=?', (domain, now(), project_id))
            audit(connection, user_id, 'domain.reserved', project_id, domain)
    except sqlite3.IntegrityError:
        raise Problem('Ce domaine est déjà réservé.', 409)


def unpublish(user_id, project_id):
    with db(True) as connection:
        project, _ = project_for(connection, user_id, project_id, write=True)
        connection.execute("UPDATE projects SET status='draft',version=version+1,updated_at=? WHERE id=?", (now(), project_id))
        connection.execute("UPDATE services SET status='reserved',indexable=0,updated_at=? WHERE owner_id=? AND owner_type='project'", (registry.now_iso(), project_id))
        connection.execute('DELETE FROM crawl_queue WHERE project_id=?', (project_id,))
        audit(connection, user_id, 'project.unpublished', project_id)


def organizations(user_id):
    with db() as connection:
        result = [dict(row) for row in connection.execute('''SELECT o.*,m.role FROM organizations o
            JOIN memberships m ON m.organization_id=o.id WHERE m.user_id=?''', (user_id,))]
        for org in result:
            org['members'] = [dict(row) for row in connection.execute('''SELECT u.id,u.username,u.first_name,u.last_name,m.role FROM memberships m
                JOIN users u ON u.id=m.user_id WHERE m.organization_id=?''', (org['id'],))]
        return result


def organization_action(user_id, data):
    with db(True) as connection:
        if data.get('action') == 'create':
            org_id = uid()
            connection.execute('INSERT INTO organizations VALUES (?,?,?)', (org_id, text(data, 'name', 2, 100), now()))
            connection.execute("INSERT INTO memberships VALUES (?,?,'owner')", (org_id, user_id))
            audit(connection, user_id, 'organization.created', detail=org_id)
            return
        org_id = data.get('organization_id')
        actor = connection.execute('SELECT role FROM memberships WHERE organization_id=? AND user_id=?', (org_id, user_id)).fetchone()
        if not actor or actor['role'] not in ('owner','admin'):
            raise Problem('Droits d’administration requis.', 403)
        target = connection.execute('SELECT id FROM users WHERE username=?', (account_name(text(data, 'username', 3, 42)),)).fetchone()
        if not target:
            raise Problem('Ce compte congolais n’existe pas.', 404)
        old = connection.execute('SELECT role FROM memberships WHERE organization_id=? AND user_id=?', (org_id, target['id'])).fetchone()
        new_role = data.get('role')
        if new_role not in ('admin','developer','viewer','remove'):
            raise Problem('Rôle invalide.')
        if old and old['role'] == 'owner':
            raise Problem('Le propriétaire ne peut pas être modifié ici.', 403)
        if actor['role'] == 'admin' and (new_role == 'admin' or (old and old['role'] == 'admin')):
            raise Problem('Seul le propriétaire peut gérer les administrateurs.', 403)
        if new_role == 'remove':
            connection.execute('DELETE FROM memberships WHERE organization_id=? AND user_id=?', (org_id, target['id']))
        else:
            connection.execute('INSERT INTO memberships VALUES (?,?,?) ON CONFLICT(organization_id,user_id) DO UPDATE SET role=excluded.role', (org_id, target['id'], new_role))
        audit(connection, user_id, 'organization.member_updated', detail=org_id + ':' + target['id'] + ':' + new_role)
