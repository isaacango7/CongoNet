"""CongoChat : connexion par numéro de téléphone, appareils connectés et contacts.

Un compte CongoChat = un numéro de téléphone + un code secret à 6 chiffres.

- Création : uniquement depuis l'application Android, qui vérifie sur le téléphone que le numéro est
  bien celui d'une carte SIM présente (numéro lu sur la SIM, ou SMS envoyé à soi-même). Le serveur
  n'utilise aucun service extérieur : il refuse simplement toute création venant d'un navigateur.
- Connexion : numéro + code secret. Le code empêche de prendre le compte de quelqu'un d'autre, même
  avec une application modifiée qui mentirait sur le numéro.
"""
import os
import re
import secrets
import congo_lan
from services.platform import store as s

SESSION = 365 * 86400
MAX_DEVICES = 10
DEFAULT_COUNTRY = os.environ.get('CONGOCHAT_COUNTRY', '243')
# Indicatifs par pays (ISO 3166). Aucun indicatif n'est le début d'un autre.
CALLING = {
    'dz': '213', 'ao': '244', 'bj': '229', 'bw': '267', 'bf': '226', 'bi': '257', 'cm': '237', 'cv': '238', 'cf': '236', 'td': '235',
    'km': '269', 'cg': '242', 'cd': '243', 'ci': '225', 'dj': '253', 'eg': '20', 'gq': '240', 'er': '291', 'sz': '268', 'et': '251',
    'ga': '241', 'gm': '220', 'gh': '233', 'gn': '224', 'gw': '245', 'ke': '254', 'ls': '266', 'lr': '231', 'ly': '218', 'mg': '261',
    'mw': '265', 'ml': '223', 'mr': '222', 'mu': '230', 'ma': '212', 'mz': '258', 'na': '264', 'ne': '227', 'ng': '234', 'rw': '250',
    'st': '239', 'sn': '221', 'sc': '248', 'sl': '232', 'so': '252', 'za': '27', 'ss': '211', 'sd': '249', 'tz': '255', 'tg': '228',
    'tn': '216', 'ug': '256', 'zm': '260', 'zw': '263', 're': '262', 'yt': '262', 'sh': '290',
    'fr': '33', 'be': '32', 'ch': '41', 'de': '49', 'gb': '44', 'it': '39', 'es': '34', 'pt': '351', 'nl': '31', 'lu': '352',
    'ie': '353', 'at': '43', 'se': '46', 'no': '47', 'dk': '45', 'fi': '358', 'pl': '48', 'cz': '420', 'sk': '421', 'hu': '36',
    'ro': '40', 'bg': '359', 'gr': '30', 'tr': '90', 'ru': '7', 'ua': '380', 'by': '375', 'rs': '381', 'hr': '385', 'si': '386',
    'ba': '387', 'me': '382', 'mk': '389', 'al': '355', 'xk': '383', 'md': '373', 'lt': '370', 'lv': '371', 'ee': '372', 'is': '354',
    'mt': '356', 'cy': '357', 'mc': '377', 'ad': '376', 'sm': '378', 'li': '423', 'gi': '350',
    'us': '1', 'ca': '1', 'mx': '52', 'br': '55', 'ar': '54', 'cl': '56', 'co': '57', 'pe': '51', 've': '58', 'ec': '593',
    'bo': '591', 'py': '595', 'uy': '598', 'gy': '592', 'sr': '597', 'gf': '594', 'cu': '53', 'ht': '509', 'pa': '507', 'cr': '506',
    'ni': '505', 'hn': '504', 'sv': '503', 'gt': '502', 'bz': '501', 'gp': '590', 'mq': '596',
    'cn': '86', 'in': '91', 'jp': '81', 'kr': '82', 'id': '62', 'my': '60', 'sg': '65', 'th': '66', 'vn': '84', 'ph': '63',
    'pk': '92', 'bd': '880', 'lk': '94', 'np': '977', 'af': '93', 'ir': '98', 'iq': '964', 'sa': '966', 'ae': '971', 'qa': '974',
    'kw': '965', 'bh': '973', 'om': '968', 'ye': '967', 'jo': '962', 'lb': '961', 'sy': '963', 'il': '972', 'ps': '970', 'kz': '7',
    'uz': '998', 'tm': '993', 'tj': '992', 'kg': '996', 'az': '994', 'am': '374', 'ge': '995', 'mn': '976', 'mm': '95', 'kh': '855',
    'la': '856', 'hk': '852', 'mo': '853', 'tw': '886', 'mv': '960',
    'au': '61', 'nz': '64', 'fj': '679', 'pg': '675', 'nc': '687', 'pf': '689',
}
CODES = frozenset(CALLING.values())
# Pays où le zéro initial fait partie du numéro, même à l'international.
KEEP_ZERO = frozenset(('242', '39', '225', '229'))
WEAK_PINS = frozenset(('123456', '654321', '012345', '123123', '112233'))


def calling_code(number):
    """Indicatif du pays au début d'un numéro international, ou ''."""
    for size in (1, 2, 3):
        if number[:size] in CODES:
            return number[:size]
    return ''


def country_code(country):
    value = str(country or '').strip().lower().lstrip('+')
    if value in CALLING:
        return CALLING[value]
    return value if value in CODES else DEFAULT_COUNTRY


def normalize(raw, country=''):
    """Numéro au format international, chiffres seuls : « 0812 345 678 » en RDC devient 243812345678."""
    if not isinstance(raw, str) or len(raw) > 40:
        raise s.Problem('Numéro de téléphone invalide.')
    value = raw.strip()
    digits = re.sub(r'\D', '', value)
    code = country_code(country)
    if value.startswith('+'):
        number = digits
    elif digits.startswith('00'):
        number = digits[2:]
    elif digits.startswith('0') and code not in KEEP_ZERO:
        number = code + digits[1:]
    elif digits.startswith(code) and len(digits) >= len(code) + 8:
        number = digits
    else:
        number = code + digits
    own = calling_code(number)
    # « +243 0812 345 678 » : le zéro des appels nationaux, recopié après l'indicatif, ne fait pas partie du numéro.
    if own and own not in KEEP_ZERO and number[len(own):].startswith('0'):
        number = own + number[len(own) + 1:]
    if not own or not 7 <= len(number) - len(own) <= 12 or len(number) > 15:
        raise s.Problem('Numéro de téléphone invalide. Exemple : +243 812 345 678.')
    return number


def pretty(number):
    """243812345678 → « +243 812 345 678 »."""
    if not number:
        return ''
    code = calling_code(number)
    rest = number[len(code):]
    groups = [rest[i:i + 3] for i in range(0, len(rest), 3)]
    if len(groups) > 1 and len(groups[-1]) == 1:
        groups[-2:] = [groups[-2] + groups[-1]]
    return '+' + code + ' ' + ' '.join(groups)


def pin(data, key='pin'):
    value = data.get(key)
    if not isinstance(value, str) or not re.fullmatch(r'[0-9]{6}', value):
        raise s.Problem('Le code secret doit contenir 6 chiffres.')
    if len(set(value)) == 1 or value in WEAK_PINS:
        raise s.Problem('Ce code est trop facile à deviner. Choisissez-en un autre.')
    return value


def device_name(data, agent=''):
    value = data.get('device')
    if isinstance(value, str) and value.strip():
        return re.sub(r'[\x00-\x1f]', ' ', value.strip())[:60]
    browser = next((name for mark, name in (('CongoChat-Mac', 'Application Mac'), ('CongoChatAndroid', 'Application Android'), ('Edg/', 'Edge'), ('Firefox/', 'Firefox'), ('Chrome/', 'Chrome'), ('Safari/', 'Safari')) if mark in agent), 'Navigateur')
    system = next((name for mark, name in (('Android', 'Android'), ('iPhone', 'iPhone'), ('iPad', 'iPad'), ('Mac OS', 'Mac'), ('Windows', 'Windows'), ('Linux', 'Linux')) if mark in agent), '')
    return browser if browser.startswith('Application ') or not system else f'{browser} sur {system}'


def open_device(c, user, name, kind):
    """Nouvel appareil connecté : rend le jeton, que seul l'appareil connaît."""
    device, token = s.uid(), s.uid() + s.uid()
    c.execute('INSERT INTO congochat_devices VALUES (?,?,?,?,?,?)', (device, user, name, kind, s.now(), s.now()))
    c.execute('INSERT INTO congochat_tokens VALUES (?,?,?,?,?)', (s.digest(token), user, device, s.now(), s.now() + SESSION))
    old = c.execute('SELECT id FROM congochat_devices WHERE user_id=? ORDER BY last_seen DESC LIMIT -1 OFFSET ?', (user, MAX_DEVICES)).fetchall()
    for row in old:
        c.execute('DELETE FROM congochat_tokens WHERE device_id=?', (row['id'],))
        c.execute('DELETE FROM congochat_devices WHERE id=?', (row['id'],))
    return token


def forgive(bucket):
    with s.db(True) as c:
        c.execute('DELETE FROM login_limits WHERE bucket=?', (s.digest(bucket),))


def check(data):
    number = normalize(data.get('phone', ''), data.get('country', ''))
    with s.db() as c:
        known = c.execute('SELECT 1 FROM congochat_phones WHERE phone=?', (number,)).fetchone()
    # « server » : la machine à laquelle cet appareil est relié. Avec deux serveurs sur le même réseau,
    # c'est le seul moyen de savoir sur lequel un code d'invitation doit avoir été créé.
    return {'phone': '+' + number, 'phone_text': pretty(number), 'registered': bool(known),
            'server': {'name': congo_lan.name(), 'address': congo_lan.address()}}


INVITE_SECONDS = 7 * 86400   # durée de validité d'un code d'invitation
INVITE_TRIES = 5             # erreurs tolérées avant que le code soit annulé


def invite_code(value):
    digits = re.sub(r'\D', '', value) if isinstance(value, str) else ''
    if len(digits) != 8:
        raise s.Problem('Le code d’invitation contient 8 chiffres.')
    return digits


def server_address():
    """Adresse de ce serveur sur le réseau local : elle dit à l'administrateur sur quelle machine agir."""
    return congo_lan.address()


def check_invite(number, value):
    """Le code d'invitation remis par l'administrateur pour ce numéro. Cinq erreurs l'annulent."""
    code = invite_code(value)
    with s.db() as c:
        row = c.execute('SELECT code_hash,expires_at,attempts FROM congochat_invites WHERE phone=?', (number,)).fetchone()
    usable = bool(row) and row['expires_at'] > s.now() and row['attempts'] < INVITE_TRIES
    if s.verify_password(row['code_hash'] if usable else s.DUMMY_HASH, code) and usable:
        return
    command = './congo chat inviter ' + pretty(number).replace(' ', '')
    if not row:
        # Cas le plus fréquent : deux serveurs CongoNet sur le même réseau, l'invitation créée sur l'un, le téléphone
        # relié à l'autre. Le nom de la machine le fait voir tout de suite.
        raise s.Problem(f'Aucune invitation pour {pretty(number)} sur le serveur {congo_lan.label()}, auquel cet appareil est relié. '
                        f'Un code créé sur une autre machine ne vaut pas ici : l’administrateur doit taper « {command} » '
                        f'sur « {congo_lan.name()} », ou éteindre ce serveur-ci (./congo stop) pour que l’appareil rejoigne l’autre.', 403)
    if not usable:
        raise s.Problem(f'L’invitation de {pretty(number)} n’est plus valable (expirée, ou cinq erreurs). '
                        f'L’administrateur en crée une nouvelle avec « {command} ».', 403)
    with s.db(True) as c:
        c.execute('UPDATE congochat_invites SET attempts=attempts+1 WHERE phone=?', (number,))
    left = INVITE_TRIES - row['attempts'] - 1
    raise s.Problem('Code d’invitation incorrect pour ' + pretty(number) + '. '
                    + (f'Encore {left} essai{"s" if left > 1 else ""}.' if left else 'L’invitation est annulée : demandez-en une nouvelle à l’administrateur.'), 403)


def register(data, kind='android', agent=''):
    """Création du compte, une fois le numéro prouvé : par l'application Android sur le téléphone
    (carte SIM ou SMS), ou par un code d'invitation de l'administrateur, que le serveur vérifie ici."""
    from . import store as f
    number = normalize(data.get('phone', ''), data.get('country', ''))
    proof = data.get('proof')
    if proof not in ('sim', 'sms', 'invite'):
        raise s.Problem('Le numéro doit être vérifié sur le téléphone.', 403)
    name = s.text(data, 'name', 1, 60)
    code = pin(data)
    link = data.get('link_username')
    s.limit('congochat-register:' + number, 6, 3600)
    if proof == 'invite':
        check_invite(number, data.get('invite'))
    encoded = s.hash_password(code)
    linked = None
    if isinstance(link, str) and link.strip():
        # Ancien compte congolais (identifiant + mot de passe) : il garde ses discussions et reçoit ce numéro.
        username = s.account_name(link.strip())
        s.limit('congochat-link:' + username, 8, 900)
        with s.db() as c:
            linked = c.execute('SELECT id,password_hash FROM users WHERE username=?', (username,)).fetchone()
        if not s.verify_password(linked['password_hash'] if linked else s.DUMMY_HASH, data.get('link_password')) or not linked:
            raise s.Problem('Identifiant ou mot de passe de l’ancien compte incorrect.', 403)
    try:
        with s.db(True) as c:
            if c.execute('SELECT 1 FROM congochat_phones WHERE phone=?', (number,)).fetchone():
                raise s.Problem('Ce numéro a déjà un compte CongoChat. Connectez-vous avec son code secret.', 409)
            if linked:
                user = linked['id']
                if c.execute('SELECT 1 FROM congochat_phones WHERE user_id=?', (user,)).fetchone():
                    raise s.Problem('Cet ancien compte est déjà relié à un autre numéro.', 409)
            else:
                user = s.uid()
                c.execute('INSERT INTO users VALUES (?,?,?,?,?,?,?)', (user, 't' + number, name, '', '!', 'fr', s.now()))
            if proof == 'invite' and c.execute('DELETE FROM congochat_invites WHERE phone=?', (number,)).rowcount != 1:
                raise s.Problem('Ce code d’invitation vient d’être utilisé.', 409)  # un code ne sert qu'une fois
            # « admin » : numéro attesté par l'administrateur du réseau (code d'invitation).
            c.execute('INSERT INTO congochat_phones VALUES (?,?,?,?,?)', (user, number, encoded, 'admin' if proof == 'invite' else proof, s.now()))
            f.ensure_profile(c, user)
            if not linked:
                c.execute('UPDATE congochat_profiles SET display_name=? WHERE user_id=?', (name, user))
            s.audit(c, user, 'congochat.phone.registered', detail=proof)
            token = open_device(c, user, device_name(data, agent), kind)
            return {'token': token, 'user': f.profile(c, user, user), 'created': True}
    except s.sqlite3.IntegrityError:
        raise s.Problem('Ce numéro a déjà un compte CongoChat.', 409)


def login(data, kind='web', agent=''):
    from . import store as f
    number = normalize(data.get('phone', ''), data.get('country', ''))
    code = data.get('pin')
    bucket = 'congochat-pin:' + number
    s.limit(bucket, 8, 900)
    with s.db() as c:
        row = c.execute('SELECT user_id,pin_hash FROM congochat_phones WHERE phone=?', (number,)).fetchone()
    valid = s.verify_password(row['pin_hash'] if row else s.DUMMY_HASH, code if isinstance(code, str) else '')
    if not row or not valid:
        raise s.Problem('Numéro ou code secret incorrect.', 403)
    forgive(bucket)
    with s.db(True) as c:
        f.ensure_profile(c, row['user_id'])
        token = open_device(c, row['user_id'], device_name(data, agent), kind)
        return {'token': token, 'user': f.profile(c, row['user_id'], row['user_id'])}


def authenticate(token):
    """Compte auquel appartient ce jeton. Garde l'appareil connecté tant qu'il sert."""
    if not token or len(token) > 200:
        raise s.Problem('Connexion à CongoChat requise.', 401)
    key = s.digest(token)
    with s.db() as c:
        row = c.execute('''SELECT t.user_id,t.device_id,d.last_seen FROM congochat_tokens t JOIN congochat_devices d ON d.id=t.device_id
            WHERE t.token_hash=? AND t.expires_at>?''', (key, s.now())).fetchone()
    if not row:
        raise s.Problem('Session expirée. Reconnectez-vous.', 401)
    if row['last_seen'] < s.now() - 600:
        with s.db(True) as c:
            c.execute('UPDATE congochat_devices SET last_seen=? WHERE id=?', (s.now(), row['device_id']))
            c.execute('UPDATE congochat_tokens SET expires_at=? WHERE token_hash=?', (s.now() + SESSION, key))
    return row['user_id']


def logout(token):
    with s.db(True) as c:
        row = c.execute('SELECT device_id FROM congochat_tokens WHERE token_hash=?', (s.digest(token),)).fetchone()
        if row:
            c.execute('DELETE FROM congochat_tokens WHERE device_id=?', (row['device_id'],))
            c.execute('DELETE FROM congochat_devices WHERE id=?', (row['device_id'],))
    return {'ok': True}


def devices(user, token):
    with s.db() as c:
        mine = c.execute('SELECT device_id FROM congochat_tokens WHERE token_hash=?', (s.digest(token),)).fetchone()
        rows = c.execute('SELECT id,name,kind,created_at,last_seen FROM congochat_devices WHERE user_id=? ORDER BY last_seen DESC', (user,)).fetchall()
        return {'devices': [dict(row, current=bool(mine and mine['device_id'] == row['id'])) for row in rows]}


def remove_device(user, data):
    target = s.text(data, 'id', 8, 80)
    with s.db(True) as c:
        if not c.execute('SELECT 1 FROM congochat_devices WHERE id=? AND user_id=?', (target, user)).fetchone():
            raise s.Problem('Appareil introuvable.', 404)
        c.execute('DELETE FROM congochat_tokens WHERE device_id=?', (target,))
        c.execute('DELETE FROM congochat_devices WHERE id=?', (target,))
    return {'ok': True}


def change_pin(user, token, data):
    """Nouveau code secret. Les autres appareils sont déconnectés : eux seuls connaissaient l'ancien."""
    new = pin(data)
    current = data.get('current')
    s.limit('congochat-pin-change:' + user, 8, 900)
    with s.db() as c:
        row = c.execute('SELECT pin_hash FROM congochat_phones WHERE user_id=?', (user,)).fetchone()
    if not row or not s.verify_password(row['pin_hash'], current if isinstance(current, str) else ''):
        raise s.Problem('Code secret actuel incorrect.', 403)
    encoded = s.hash_password(new)
    with s.db(True) as c:
        c.execute('UPDATE congochat_phones SET pin_hash=? WHERE user_id=?', (encoded, user))
        mine = c.execute('SELECT device_id FROM congochat_tokens WHERE token_hash=?', (s.digest(token),)).fetchone()
        others = c.execute('SELECT id FROM congochat_devices WHERE user_id=? AND id<>?', (user, mine['device_id'] if mine else '')).fetchall()
        for other in others:
            c.execute('DELETE FROM congochat_tokens WHERE device_id=?', (other['id'],))
            c.execute('DELETE FROM congochat_devices WHERE id=?', (other['id'],))
        s.audit(c, user, 'congochat.pin.changed')
    return {'ok': True, 'signed_out': len(others)}


# ---------------------------------------------------------------- contacts du téléphone

def own_country(c, user):
    row = c.execute('SELECT phone FROM congochat_phones WHERE user_id=?', (user,)).fetchone()
    return calling_code(row['phone']) if row else DEFAULT_COUNTRY


def sync_contacts(user, data):
    """Le téléphone envoie son répertoire ; seuls les contacts qui ont CongoChat sont gardés, avec leur nom."""
    entries = data.get('contacts')
    if not isinstance(entries, list) or len(entries) > 10000:
        raise s.Problem('Répertoire invalide ou trop long.')
    with s.db() as c:
        country = own_country(c, user)
    wanted = {}
    for entry in entries:
        if not isinstance(entry, list) or len(entry) != 2 or not all(isinstance(part, str) for part in entry):
            continue
        try:
            number = normalize(entry[0], country)
        except s.Problem:
            continue
        wanted.setdefault(number, re.sub(r'[\x00-\x1f]', ' ', entry[1]).strip()[:80])
    numbers = list(wanted)
    with s.db(True) as c:
        found = {}
        for start in range(0, len(numbers), 400):
            chunk = numbers[start:start + 400]
            for row in c.execute('SELECT user_id,phone FROM congochat_phones WHERE phone IN (' + ','.join('?' * len(chunk)) + ')', chunk):
                if row['user_id'] != user:
                    found[row['user_id']] = wanted[row['phone']]
        c.execute('DELETE FROM congochat_contacts WHERE owner_id=?', (user,))
        c.executemany('INSERT INTO congochat_contacts VALUES (?,?,?)', [(user, contact, name) for contact, name in found.items()])
    return {'ok': True, 'matched': len(found), 'received': len(numbers)}


# ---------------------------------------------------------------- administration (scripts/congochat_admin.py)

def admin_accounts():
    with s.db() as c:
        return [dict(row) for row in c.execute('''SELECT p.phone,p.proof,p.created_at,u.first_name,COALESCE(pr.display_name,'') AS display_name,
            (SELECT COUNT(*) FROM congochat_devices d WHERE d.user_id=p.user_id) AS devices
            FROM congochat_phones p JOIN users u ON u.id=p.user_id LEFT JOIN congochat_profiles pr ON pr.user_id=p.user_id ORDER BY p.created_at''')]


def admin_set_pin(raw, code):
    """Nouveau code secret posé par l'administrateur du réseau ; tous les appareils du compte sont déconnectés."""
    number = normalize(raw)
    code = pin({'pin': code})
    encoded = s.hash_password(code)
    with s.db(True) as c:
        row = c.execute('SELECT user_id FROM congochat_phones WHERE phone=?', (number,)).fetchone()
        if not row:
            raise s.Problem('Aucun compte CongoChat pour ce numéro.', 404)
        c.execute('UPDATE congochat_phones SET pin_hash=? WHERE user_id=?', (encoded, row['user_id']))
        c.execute('DELETE FROM congochat_tokens WHERE user_id=?', (row['user_id'],))
        c.execute('DELETE FROM congochat_devices WHERE user_id=?', (row['user_id'],))
        c.execute('DELETE FROM login_limits WHERE bucket=?', (s.digest('congochat-pin:' + number),))
        s.audit(c, row['user_id'], 'congochat.pin.reset')
    return number


def admin_release(raw):
    """Retire un numéro pris par quelqu'un qui n'en est pas le titulaire : le vrai titulaire peut alors s'inscrire."""
    number = normalize(raw)
    with s.db(True) as c:
        row = c.execute('SELECT user_id FROM congochat_phones WHERE phone=?', (number,)).fetchone()
        if not row:
            raise s.Problem('Aucun compte CongoChat pour ce numéro.', 404)
        c.execute('DELETE FROM congochat_tokens WHERE user_id=?', (row['user_id'],))
        c.execute('DELETE FROM congochat_devices WHERE user_id=?', (row['user_id'],))
        c.execute('DELETE FROM congochat_contacts WHERE contact_id=? OR owner_id=?', (row['user_id'], row['user_id']))
        c.execute('DELETE FROM congochat_phones WHERE user_id=?', (row['user_id'],))
        # L'identifiant interne dérivé du numéro est rendu, lui aussi, au vrai titulaire.
        c.execute("UPDATE users SET username=? WHERE id=? AND username=?", ('ancien-' + s.uid()[:12].lower(), row['user_id'], 't' + number))
        s.audit(c, row['user_id'], 'congochat.phone.released')
    return number


def admin_invite(raw):
    """Code d'invitation pour un numéro que l'administrateur sait appartenir à la personne : création de compte
    gratuite, sans SMS. Valable 7 jours, une seule fois ; un nouveau code remplace le précédent."""
    number = normalize(raw)
    code = '%08d' % secrets.randbelow(10 ** 8)
    encoded = s.hash_password(code)
    with s.db(True) as c:
        if c.execute('SELECT 1 FROM congochat_phones WHERE phone=?', (number,)).fetchone():
            raise s.Problem('Ce numéro a déjà un compte CongoChat. Pour un code secret oublié : ./congo chat code ' + pretty(number), 409)
        c.execute('DELETE FROM congochat_invites WHERE expires_at<=?', (s.now(),))
        c.execute('INSERT OR REPLACE INTO congochat_invites VALUES (?,?,?,?,0)', (number, encoded, s.now(), s.now() + INVITE_SECONDS))
        c.execute('DELETE FROM login_limits WHERE bucket=?', (s.digest('congochat-register:' + number),))
    return number, code


def admin_invites():
    """Invitations en attente (les codes eux-mêmes ne sont pas conservés)."""
    with s.db(True) as c:
        c.execute('DELETE FROM congochat_invites WHERE expires_at<=?', (s.now(),))
        return [dict(row) for row in c.execute('SELECT phone,created_at,expires_at,attempts FROM congochat_invites ORDER BY created_at')]


def admin_cancel_invite(raw):
    number = normalize(raw)
    with s.db(True) as c:
        if c.execute('DELETE FROM congochat_invites WHERE phone=?', (number,)).rowcount != 1:
            raise s.Problem('Aucune invitation en attente pour ce numéro.', 404)
    return number
