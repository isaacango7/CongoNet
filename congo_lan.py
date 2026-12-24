"""Ce serveur vu du réseau local : son nom, son adresse, et les autres serveurs CongoNet présents.

Deux serveurs CongoNet allumés sur le même Wi-Fi sont deux réseaux séparés : chacun a ses comptes,
ses messages et ses invitations. Les téléphones n'en rejoignent qu'un, sans dire lequel ; un code
créé sur l'un est alors inconnu de l'autre. Ce module sert à le dire clairement.

  python congo_lan.py        prévient si un autre serveur CongoNet répond sur ce réseau
"""
import functools
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import time

DISCOVERY_PORT = int(os.environ.get('CONGO_DISCOVERY_PORT', '24300'))
QUESTION = b'CONGONET?'


@functools.lru_cache(maxsize=1)
def name():
    """Le nom de cette machine, tel que son propriétaire le connaît (« MacBook Pro de … », « serveur-salon »)."""
    found = os.environ.get('CONGO_SERVER_NAME', '').strip()
    if not found and sys.platform == 'darwin':
        try:
            found = subprocess.run(['scutil', '--get', 'ComputerName'], capture_output=True, text=True, timeout=3).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            found = ''
    if not found:
        found = socket.gethostname().split('.')[0]
    return ' '.join(found.split())[:60] or 'ce serveur'


def address():
    """Adresse de cette machine sur le réseau local ('' hors réseau)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(('192.0.2.1', 9))  # aucun paquet n'est envoyé : seule la route est consultée
            return probe.getsockname()[0]
    except OSError:
        return ''


def label():
    """« MacBook Pro de … » (10.0.0.5) : de quoi reconnaître la machine sans connaître les adresses."""
    here = address()
    return f'« {name()} »' + (f' ({here})' if here else '')


def local(ip):
    """Vrai si cette adresse est celle de cette machine : on ne peut s'y attacher que dans ce cas."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.bind((ip, 0))
            return True
    except OSError:
        return False


def others(wait=0.6, rounds=2, targets=None, port=None):
    """Les autres serveurs CongoNet qui répondent sur le réseau local : liste triée de (adresse, port HTTPS)."""
    port = port or DISCOVERY_PORT
    if targets is None:
        targets = ['255.255.255.255']
        here = address()
        if here:
            targets.append(here.rsplit('.', 1)[0] + '.255')  # diffusion du réseau le plus courant (/24)
    found = {}
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as asker:
            asker.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            for _ in range(rounds):
                for target in targets:
                    try:
                        asker.sendto(QUESTION, (target, port))
                    except OSError:
                        continue  # pas de réseau, ou diffusion refusée sur cette interface
                deadline = time.monotonic() + wait
                while True:
                    left = deadline - time.monotonic()
                    if left <= 0:
                        break
                    asker.settimeout(left)
                    try:
                        answer, sender = asker.recvfrom(256)
                    except socket.timeout:
                        break
                    except OSError:
                        break
                    try:
                        card = json.loads(answer.decode('utf-8'))
                    except ValueError:
                        continue
                    if isinstance(card, dict) and card.get('network') == 'CongoNet' and not local(sender[0]):
                        https = card.get('https')
                        found[sender[0]] = https if isinstance(https, int) and 0 < https < 65536 else 443
    except OSError:
        return []
    return sorted(found.items(), key=lambda item: tuple(int(part) if part.isdigit() else 0 for part in item[0].split('.')))


def sweep(port=443, timeout=0.6, own=None):
    """Les machines du même réseau local qui écoutent sur le port des sites. Sert quand l'annonce par
    diffusion ne passe pas d'un appareil à l'autre (partage de connexion d'un téléphone, par exemple)."""
    import ipaddress
    from concurrent.futures import ThreadPoolExecutor
    own = own or address()
    parts = own.split('.')
    if len(parts) != 4 or not ipaddress.ip_address(own).is_private:
        return []

    def probe(last):
        candidate = '.'.join(parts[:3] + [str(last)])
        if candidate == own:
            return None
        try:
            with socket.create_connection((candidate, port), timeout=timeout):
                return candidate, port
        except OSError:
            return None

    with ThreadPoolExecutor(64) as pool:
        return sorted(found for found in pool.map(probe, range(1, 255)) if found)


def apps_authority():
    """L'autorité à laquelle les applications Android font confiance : celle qu'elles embarquent (dist/),
    à défaut celle de cette machine. Certificat au format DER, ou None."""
    import congo_pki
    folder = congo_pki.apps_folder()
    for name in congo_pki.APPS:
        found = congo_pki.app_authority(folder / name)
        if found:
            return found
    return congo_pki.authority()


def recognized(address_, port=443, authority=None):
    """Vrai si les applications reconnaissent ce serveur (son certificat vient de leur autorité), faux sinon,
    None si on ne peut pas le savoir (serveur injoignable, aucune autorité ici)."""
    authority = authority or apps_authority()
    if not authority:
        return None
    try:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.load_verify_locations(cadata=authority)
    except (ssl.SSLError, ValueError, TypeError):
        return None  # autorité illisible : on ne peut rien affirmer
    try:
        with socket.create_connection((address_, port), timeout=3) as raw, context.wrap_socket(raw, server_hostname='congo.cd'):
            return True
    except ssl.SSLError:
        return False
    except (OSError, ValueError):
        return None


def warning(found, check=recognized):
    """Le texte affiché à l'administrateur quand un autre serveur répond ('' s'il n'y en a pas)."""
    if not found:
        return ''
    lines, strangers = [''], []
    lines.append(f'ATTENTION : {"d’autres serveurs CongoNet répondent" if len(found) > 1 else "un autre serveur CongoNet répond"} sur ce réseau.')
    for address_, port in found:
        state = check(address_, port)
        if state is False:
            strangers.append(address_)
        lines.append(f'  - {address_} : ' + {True: 'reconnu par les applications des téléphones', False: 'PAS reconnu par les applications (il a d’autres certificats)',
                                         None: 'certificat non vérifié'}[state])
    lines.append(f'Ce serveur-ci est {label()}.')
    lines.append('Chaque serveur a ses propres comptes, messages et codes d’invitation. Un téléphone n’en')
    lines.append('rejoint qu’un seul, sans prévenir : un code créé sur l’un est inconnu de l’autre.')
    lines.append('Gardez un seul serveur allumé : sur la machine à éteindre, tapez  ./congo stop')
    if strangers:
        lines.append(f'Pour que {strangers[0]} soit reconnu par les applications : y taper  ./congo certificats')
        lines.append('et lui donner le code affiché ici par  ./congo code')
    lines.append('')
    return '\n'.join(lines)


if __name__ == '__main__':
    text = warning(others())
    if text:
        print(text)
