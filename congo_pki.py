"""Remise des certificats CongoNet d'un serveur à un autre, sans rien publier.

Le serveur d'origine garde un code (dossier PKI, 0600). Une nouvelle machine
qui présente ce code reçoit les certificats, scellés par lui :
- par le réseau local, directement du serveur d'origine (https, chemin
  TRANSFER_PATH) ;
- ou par un fichier CongoNet-PKI.enc copié à la main (clé USB, AirDrop).

Chiffrement AES-256-GCM, clé dérivée du code par scrypt. Ni le code ni le
fichier scellé ne vont dans le dépôt.
"""
import base64
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import hmac
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import socket
import ssl
import time
import zipfile
import zlib

from cryptography import x509
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from congo_config import PKI

TRANSFER_PATH = '/.well-known/congonet-pki'
BUNDLE_NAME = 'CongoNet-PKI.enc'
MAGIC = b'CONGONET-PKI-1\n'
SALT_SIZE, NONCE_SIZE = 16, 12
# Sans I, L, O, U, 0 ni 1 : aucun caractère ne se confond à la lecture.
ALPHABET = 'ABCDEFGHJKMNPQRSTVWXYZ23456789'
CODE_LENGTH = 20  # 30^20, soit environ 98 bits
PRIVATE = {'congonet-ca.key', 'congo-platform.key', 'congo-oidc-signing.pem'}
# Applications Android distribuées par le serveur : chacune embarque l'autorité à laquelle elle fait confiance.
APPS = ('CongoChat.apk', 'CongoSearch.apk', 'CongoGPT.apk')


class WrongCode(Exception):
    """Le code n'ouvre pas les certificats (ou le serveur d'origine le refuse)."""


class Unavailable(Exception):
    """Les certificats ne peuvent pas être obtenus ; le message dit pourquoi."""


class NotOffered(Exception):
    """La demande à accepter n'est pas possible avec ce serveur ; il reste le code."""


class Refused(Exception):
    """L'administrateur du serveur d'origine a refusé la demande."""


def paths():
    """Nom transporté -> emplacement sur cette machine (mêmes règles que setup_pki)."""
    oidc = Path(os.environ.get('CONGO_OIDC_KEY', str(PKI / 'congo-oidc-signing.pem')))
    return {
        'congonet-ca.crt': PKI / 'congonet-ca.crt',
        'congonet-ca.key': PKI / 'congonet-ca.key',
        'congo-platform.crt': PKI / 'congo-platform.crt',
        'congo-platform.key': PKI / 'congo-platform.key',
        'congo-oidc-signing.pem': oidc,
    }


def code_file():
    return PKI / 'code-installation.txt'


def normalize(code):
    return re.sub(r'[^A-Z0-9]', '', code.upper())


def pretty(code):
    code = normalize(code)
    return '-'.join(code[index:index + 5] for index in range(0, len(code), 5))


DIGITS = {'2': 'deux', '3': 'trois', '4': 'quatre', '5': 'cinq', '6': 'six', '7': 'sept', '8': 'huit', '9': 'neuf'}
# Touches des chiffres d'un clavier français, frappées sans la touche Majuscule.
UNSHIFTED = set('&É"\'(§È!ÇÀ_')


def spell(code):
    """Le code tel qu'on le dicterait : les chiffres en toutes lettres, pour ne pas confondre 2 et Z, 5 et S, 8 et B."""
    return '  –  '.join(' '.join(DIGITS.get(char, char) for char in group) for group in pretty(code).split('-'))


def reading(text):
    """Ce qui est compris d'un code tapé à la main. Rend (code, reproche) : le reproche est vide si le code
    a la bonne forme ; sinon il dit ce qui cloche, au lieu de laisser le serveur répondre « refusé »."""
    typed = (text or '').strip().upper()
    code = normalize(typed)
    foreign = sorted({char for char in code if char not in ALPHABET})
    if len(code) == CODE_LENGTH and not foreign:
        return code, ''
    ignored = sorted({char for char in typed if not re.fullmatch(r'[A-Z0-9\s-]', char)})
    blame = [f'Ce code compte {CODE_LENGTH} caractères, en {CODE_LENGTH // 5} groupes de 5 ; '
             + (f'{len(code)} ont été compris : {pretty(code)}.' if code else 'aucun n’a été compris.')]
    if ignored:
        blame.append('Caractères ignorés : ' + ' '.join(ignored) + '.'
                     + (' Sur un clavier français, les chiffres se tapent en maintenant la touche Majuscule.' if UNSHIFTED & set(ignored) else ''))
    if foreign:
        blame.append('Il ne contient jamais 0, 1, I, L, O ni U ; vous avez tapé : ' + ' '.join(foreign) + '.')
    return code, ' '.join(blame)


def read_code():
    try:
        return normalize(code_file().read_text())
    except OSError:
        return ''


def ensure_code():
    """Rend le code de ce serveur ; le crée une seule fois."""
    code = read_code()
    if code:
        if len(code) < CODE_LENGTH:
            raise Unavailable(f'code trop court dans {code_file()} : retirer ce fichier pour qu’un nouveau soit créé.')
        return code
    code = ''.join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))
    fd = os.open(code_file(), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, 'w') as stream:
        stream.write(pretty(code) + '\n')
    return code


def transfer_token(code):
    """Preuve du code présentée au serveur d'origine, sans le révéler."""
    return hmac.new(b'congonet-pki-transfer-1', normalize(code).encode(), hashlib.sha256).hexdigest()


def _key(code, salt):
    return Scrypt(salt=salt, length=32, n=2 ** 15, r=8, p=1).derive(normalize(code).encode())


def seal(files, code):
    payload = zlib.compress(json.dumps({
        'version': 1,
        'created': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'files': {name: base64.b64encode(data).decode() for name, data in files.items()},
    }).encode(), 9)
    salt, nonce = secrets.token_bytes(SALT_SIZE), secrets.token_bytes(NONCE_SIZE)
    return MAGIC + salt + nonce + AESGCM(_key(code, salt)).encrypt(nonce, payload, MAGIC)


def unseal(blob, code):
    """Rend {nom: contenu}. WrongCode si le code est faux ou le contenu altéré."""
    if not blob.startswith(MAGIC) or len(blob) < len(MAGIC) + SALT_SIZE + NONCE_SIZE + 16:
        raise Unavailable('certificats reçus illisibles.')
    body = blob[len(MAGIC):]
    salt, nonce, sealed = body[:SALT_SIZE], body[SALT_SIZE:SALT_SIZE + NONCE_SIZE], body[SALT_SIZE + NONCE_SIZE:]
    try:
        payload = AESGCM(_key(code, salt)).decrypt(nonce, sealed, MAGIC)
    except InvalidTag:
        raise WrongCode('code des certificats incorrect.') from None
    try:
        files = {name: base64.b64decode(data) for name, data in json.loads(zlib.decompress(payload))['files'].items()}
    except (ValueError, KeyError, zlib.error):
        raise Unavailable('certificats reçus illisibles.') from None
    if set(files) != set(paths()):
        raise Unavailable('contenu inattendu dans les certificats reçus.')
    return files


def local_files():
    """Les certificats de ce serveur, ou None s'il en manque un."""
    try:
        return {name: path.read_bytes() for name, path in paths().items()}
    except OSError:
        return None


def sealed_for(authorization):
    """Côté serveur d'origine : les certificats scellés si la preuve du code est bonne, sinon None."""
    code = read_code()
    if len(code) < CODE_LENGTH:
        return None
    expected = 'Bearer ' + transfer_token(code)
    if not hmac.compare_digest((authorization or '').strip().encode(), expected.encode()):
        return None
    files = local_files()
    return seal(files, code) if files else None


def fetch(address, code, timeout=20):
    """Côté nouvelle machine : demande les certificats scellés au serveur d'origine."""
    host, _, port = address.strip().partition(':')
    # Le certificat du serveur n'est pas vérifié ici : cette machine ne connaît
    # pas encore son autorité. Le contenu est scellé par le code (AES-GCM), un
    # intermédiaire ne peut ni le lire ni le remplacer.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    try:
        connection = http.client.HTTPSConnection(host, int(port or 443), context=context, timeout=timeout)
        connection.request('GET', TRANSFER_PATH, headers={'Authorization': 'Bearer ' + transfer_token(code)})
        response = connection.getresponse()
        body = response.read(1 << 20)
        connection.close()
    except (OSError, ValueError, http.client.HTTPException) as error:
        raise Unavailable(f'serveur d’origine injoignable à {address} ({error}). Le démarrer (./congo start) '
                          'et relier les deux machines au même réseau.') from None
    if response.status == 404:
        raise WrongCode(f'le serveur d’origine {address} refuse ce code.')
    if response.status != 200:
        raise Unavailable(f'réponse inattendue du serveur d’origine : {response.status}.')
    return body


def folder_files(folder):
    """Les certificats d'un dossier CongoNetPKI copié tel quel (clé USB), sans code."""
    folder = Path(folder).expanduser()
    if not (folder / 'congonet-ca.crt').is_file() and (folder / 'CongoNetPKI').is_dir():
        folder = folder / 'CongoNetPKI'
    missing = [name for name in paths() if not (folder / name).is_file()]
    if missing:
        raise Unavailable(f'le dossier {folder} n’est pas un dossier CongoNetPKI complet : il y manque ' + ', '.join(missing) + '.')
    return {name: (folder / name).read_bytes() for name in paths()}


# ------------------------------------------------------------------ demande à accepter, sans code
# La machine à réparer dépose une demande ; l'administrateur du serveur d'origine l'accepte avec
# ./congo accepter, après avoir comparé un numéro à six chiffres sur les deux écrans. Rien à taper
# d'une machine à l'autre. La machine vérifie le certificat du serveur d'origine avec l'autorité
# embarquée dans les applications de dist/ : personne ne peut se glisser entre les deux.
REQUEST_PATH = TRANSFER_PATH + '/demande'
REQUEST_LIFE = 600   # secondes laissées à l'administrateur pour répondre
MAX_REQUESTS = 5
TICKET_LENGTH = 40


def requests_file():
    return PKI / 'demandes.json'


@contextmanager
def _requests():
    """Les demandes en cours, sous verrou : le serveur web et ./congo accepter y écrivent tous les deux."""
    fd = os.open(requests_file(), os.O_RDWR | os.O_CREAT, 0o600)
    with os.fdopen(fd, 'r+') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        try:
            items = json.loads(stream.read() or '[]')
        except ValueError:
            items = []
        if not isinstance(items, list):
            items = []
        now = time.time()
        # Un fichier abîmé ne doit bloquer ni le serveur ni l'administrateur : ce qui n'est pas une demande entière est écarté.
        items = [item for item in items if isinstance(item, dict)
                 and all(isinstance(item.get(key), str) for key in ('proof', 'number', 'name', 'from', 'state'))
                 and isinstance(item.get('at'), (int, float)) and 0 <= now - item['at'] < REQUEST_LIFE]
        yield items
        stream.seek(0)
        stream.truncate()
        json.dump(items, stream)


def ticket_proof(ticket):
    """Ce que le serveur d'origine garde d'un ticket : de quoi le reconnaître, pas de quoi le refaire."""
    return hashlib.sha256(b'congonet-pki-demande-1:' + normalize(ticket).encode()).hexdigest()


def register_request(body, sender):
    """Serveur d'origine : note la demande d'une machine. Faux si elle est mal formée ou s'il n'y a rien à remettre."""
    if not isinstance(body, dict) or not local_files():
        return False
    proof, number = body.get('proof'), body.get('number')
    if not (isinstance(proof, str) and re.fullmatch(r'[0-9a-f]{64}', proof) and isinstance(number, str) and re.fullmatch(r'[0-9]{6}', number)):
        return False
    # Le nom sera affiché dans le terminal de l'administrateur : lettres, chiffres et ponctuation simple seulement.
    name = re.sub(r'[^\w \-.\'’()]', '', ' '.join(str(body.get('name') or '').split()))[:60]
    with _requests() as items:
        items[:] = [item for item in items if item['from'] != sender]  # une demande par machine : la dernière
        items.append({'proof': proof, 'number': number, 'name': name, 'from': sender, 'at': time.time(), 'state': 'attente'})
        del items[:-MAX_REQUESTS]
    return True


def waiting_requests():
    if not requests_file().exists():
        return []
    with _requests() as items:
        return [dict(item) for item in items if item['state'] == 'attente']


def decide(proof, accept):
    """Serveur d'origine : réponse de l'administrateur à une demande."""
    with _requests() as items:
        for item in items:
            if item['proof'] == proof and item['state'] == 'attente':
                item['state'] = 'acceptée' if accept else 'refusée'
                return True
    return False


def answer_request(authorization):
    """Serveur d'origine, quand la machine vient aux nouvelles. Rend (code HTTP, contenu) :
    202 en attente, 200 et les certificats scellés par le ticket, 403 refusée, 404 inconnue ou expirée."""
    ticket = normalize(authorization[7:]) if isinstance(authorization, str) and authorization.startswith('Bearer ') else ''
    if len(ticket) != TICKET_LENGTH or not requests_file().exists():
        return 404, b''
    proof = ticket_proof(ticket)
    with _requests() as items:
        found = next((item for item in items if hmac.compare_digest(item['proof'], proof)), None)
        if found is None:
            return 404, b''
        if found['state'] == 'attente':
            return 202, b''
        items.remove(found)  # une réponse ne sert qu'une fois
        if found['state'] != 'acceptée':
            return 403, b''
    files = local_files()
    return (200, seal(files, ticket)) if files else (404, b'')


def app_authorities(folder=None):
    """Les autorités embarquées dans les applications distribuées (DER) : celles du serveur d'origine."""
    return [found for found in dict.fromkeys(app_authority(apps_folder(folder) / name) for name in APPS) if found]


def _origin(address, authority, timeout=15):
    """Connexion au serveur d'origine, dont le certificat doit venir de l'autorité des applications."""
    host, _, port = address.strip().partition(':')
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(cadata=authority)
    raw = socket.create_connection((host, int(port or 443)), timeout=timeout)
    try:
        secured = context.wrap_socket(raw, server_hostname='congo.cd')
    except BaseException:
        raw.close()
        raise
    connection = http.client.HTTPConnection(host, int(port or 443), timeout=timeout)
    connection.sock = secured
    return connection


def request_certificates(address, name=''):
    """Machine à réparer : dépose une demande auprès du serveur d'origine. Rend (ticket, numéro, autorité).
    NotOffered quand ce chemin n'est pas possible : il reste le code."""
    authorities = app_authorities()
    if not authorities:
        raise NotOffered('aucune application dans dist/ pour reconnaître le serveur d’origine')
    ticket = ''.join(secrets.choice(ALPHABET) for _ in range(TICKET_LENGTH))
    number = '%06d' % secrets.randbelow(10 ** 6)
    body = json.dumps({'proof': ticket_proof(ticket), 'number': number, 'name': name}).encode()
    reason = NotOffered('aucune autorité utilisable')
    for authority in authorities:
        try:
            connection = _origin(address, authority)
        except ssl.SSLError:
            reason = NotOffered(f'{address} n’est pas le serveur d’origine : son certificat n’est pas celui que les applications reconnaissent')
            continue
        except (OSError, ValueError) as error:
            raise Unavailable(f'serveur d’origine injoignable à {address} ({error}). Le démarrer (./congo start) '
                              'et relier les deux machines au même réseau.') from None
        try:
            connection.request('POST', REQUEST_PATH, body=body, headers={'Content-Type': 'application/json', 'Host': 'congo.cd'})
            response = connection.getresponse()
            response.read()
        except (OSError, http.client.HTTPException) as error:
            raise Unavailable(f'le serveur d’origine {address} n’a pas répondu ({error}).') from None
        finally:
            connection.close()
        if response.status == 201:
            return ticket, number, authority
        raise NotOffered(f'le serveur d’origine {address} est plus ancien : y taper ./congo update puis ./congo restart')
    raise reason


def collect_certificates(address, ticket, authority):
    """Machine à réparer : vient aux nouvelles. None tant que l'administrateur n'a pas répondu, les
    certificats s'il a accepté ; Refused s'il a refusé, Unavailable si la demande n'existe plus."""
    connection = _origin(address, authority)
    try:
        connection.request('GET', REQUEST_PATH, headers={'Authorization': 'Bearer ' + ticket, 'Host': 'congo.cd'})
        response = connection.getresponse()
        body = response.read(1 << 20)
    finally:
        connection.close()
    if response.status == 202:
        return None
    if response.status == 200:
        return unseal(body, ticket)
    if response.status == 403:
        raise Refused()
    raise Unavailable('la demande a expiré ou le serveur d’origine ne la connaît plus : recommencer.')


def find_bundle():
    """Fichier scellé copié à la main sur cette machine, s'il y en a un."""
    named = os.environ.get('CONGO_PKI_BUNDLE')
    if named:
        return Path(named) if Path(named).is_file() else None
    home = Path.home()
    for folder in (home, home / 'Downloads', home / 'Téléchargements', home / 'Desktop', home / 'Bureau'):
        if (folder / BUNDLE_NAME).is_file():
            return folder / BUNDLE_NAME
    return None


def has_certificates():
    return any(path.exists() for path in paths().values())


def certificate_der(data):
    """Un certificat au format DER, qu'il arrive en PEM ou en DER (tel quel s'il est illisible)."""
    try:
        loaded = x509.load_pem_x509_certificate(data) if b'-----BEGIN' in data else x509.load_der_x509_certificate(data)
        return loaded.public_bytes(serialization.Encoding.DER)
    except ValueError:
        return data.strip()


def authority():
    """L'autorité de certification de ce serveur (DER), ou None s'il n'en a pas."""
    try:
        return certificate_der(paths()['congonet-ca.crt'].read_bytes())
    except OSError:
        return None


def app_authority(apk):
    """L'autorité embarquée dans une application Android (res/raw/congonet_ca), ou None."""
    try:
        with zipfile.ZipFile(apk) as archive:
            for name in archive.namelist():
                if name.startswith('res/raw/congonet_ca'):
                    return certificate_der(archive.read(name))
    except (OSError, zipfile.BadZipFile):
        pass
    return None


def apps_folder(folder=None):
    """Dossier des applications distribuées : dist/, ou celui de CONGO_DIST."""
    return Path(folder or os.environ.get('CONGO_DIST') or Path(__file__).resolve().parent / 'dist')


def unknown_to_apps(folder=None):
    """Applications de dist/ qui ne reconnaîtront pas ce serveur : l'autorité qu'elles embarquent
    n'est pas la sienne. Elles le déclareraient « introuvable » alors que les sites s'ouvrent
    dans un navigateur."""
    mine = authority()
    if mine is None:
        return []
    return [name for name in APPS if app_authority(apps_folder(folder) / name) not in (None, mine)]


def same_authority(files):
    """Vrai si les certificats reçus viennent de la même autorité que ceux de cette machine."""
    mine = authority()
    return mine is not None and mine == certificate_der(files['congonet-ca.crt'])


def set_aside():
    """Range les certificats de cette machine dans un sous-dossier daté : rien n'est détruit."""
    folder = PKI / datetime.now().strftime('ancien-%Y-%m-%d-%H%M%S')
    folder.mkdir(parents=True, mode=0o700)
    for name, path in paths().items():
        if path.exists():
            os.replace(path, folder / name)
    return folder


def install(files):
    """Écrit les certificats reçus. Création exclusive : rien n'est jamais écrasé."""
    if has_certificates():
        raise Unavailable(f'des certificats existent déjà dans {PKI} : ils sont conservés.')
    PKI.mkdir(parents=True, exist_ok=True, mode=0o700)
    for name, path in paths().items():
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600 if name in PRIVATE else 0o644)
        with os.fdopen(fd, 'wb') as stream:
            stream.write(files[name])
