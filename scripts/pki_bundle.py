#!/usr/bin/env python3
"""Reprend sur une nouvelle machine les certificats d'un serveur CongoNet.

Sur le serveur d'origine :
  pki_bundle.py command ADRESSE [PORT]  affiche la commande d'installation avec son code
  pki_bundle.py export [FICHIER]        écrit les certificats scellés dans un fichier à
                                        copier à la main (défaut : ~/CongoNet-PKI.enc)
Sur la nouvelle machine (appelé par install.sh) :
  pki_bundle.py import --check          0 si une reprise est demandée et possible
  pki_bundle.py import                  code dans WANET_PKI_CODE ; source : serveur
                                        d'origine (WANET_PKI_FROM=adresse) ou fichier copié

Rien de tout cela ne va dans le dépôt : voir wanet_pki.py.
"""
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import wanet_pki

WRONG_CODE = 2


def fail(error, status=1):
    message = str(error)
    print(message[:1].upper() + message[1:], file=sys.stderr)
    raise SystemExit(status)


def export(target):
    files = wanet_pki.local_files()
    if not files:
        fail(f'certificats incomplets dans {wanet_pki.PKI} : lancer d’abord scripts/setup_pki.py.')
    code = wanet_pki.ensure_code()
    blob = wanet_pki.seal(files, code)
    if wanet_pki.unseal(blob, code) != files:
        fail('vérification du chiffrement échouée : rien n’a été écrit.')
    target = Path(target) if target else Path.home() / wanet_pki.BUNDLE_NAME
    if target.resolve().is_relative_to(ROOT):
        fail(f'{target} est dans le dossier du projet : choisir un emplacement hors du dépôt.')
    fd = os.open(target, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(blob)
    print(f'Certificats scellés : {target} ({len(blob)} octets)')
    print('Copier ce fichier dans le dossier personnel de la nouvelle machine, puis y lancer')
    print('la commande affichée par ./wanet code : elle le trouve toute seule.')
    print('Ne pas le publier : seul le code le protège.')


def wanted():
    """La reprise est tentée si cette machine n'a aucun certificat et qu'une source est indiquée."""
    if wanet_pki.has_certificates():
        return False
    return bool(os.environ.get('WANET_PKI_FROM') or os.environ.get('WANET_PKI_CODE') or wanet_pki.find_bundle())


def restore():
    code = wanet_pki.normalize(os.environ.get('WANET_PKI_CODE', ''))
    if not code:
        fail('code absent : le fournir dans WANET_PKI_CODE.')
    origin = os.environ.get('WANET_PKI_FROM', '').strip()
    bundle = wanet_pki.find_bundle()
    try:
        if bundle:
            blob, source = bundle.read_bytes(), str(bundle)
        elif origin:
            blob, source = wanet_pki.fetch(origin, code), f'serveur d’origine {origin}'
        else:
            raise wanet_pki.Unavailable('aucune source pour les certificats : ajouter WANET_PKI_FROM=adresse du '
                                        f'serveur d’origine, ou copier {wanet_pki.BUNDLE_NAME} dans le dossier personnel.')
        wanet_pki.install(wanet_pki.unseal(blob, code))
    except wanet_pki.WrongCode as error:
        fail(error, WRONG_CODE)
    except wanet_pki.Unavailable as error:
        fail(error)
    print(f'Certificats repris ({source}) : {wanet_pki.PKI}')


def install_command(address, port):
    if not wanet_pki.local_files():
        fail(f'certificats incomplets dans {wanet_pki.PKI} : lancer d’abord scripts/setup_pki.py.')
    try:
        code = wanet_pki.pretty(wanet_pki.ensure_code())
    except wanet_pki.Unavailable as error:
        fail(error)
    script = (ROOT / 'install.sh').read_text()
    repo = re.search(r'^REPO="([^"]+)"', script, re.M).group(1)
    branch = re.search(r'^BRANCH="([^"]+)"', script, re.M).group(1)
    origin = address if port in ('', '443') else f'{address}:{port}'
    print('')
    print('Sur la nouvelle machine, taper cette seule commande :')
    print('')
    print(f'  curl -fsSL https://raw.githubusercontent.com/{repo}/{branch}/install.sh | WANET_PKI_FROM={origin} WANET_PKI_CODE={code} bash')
    print('')
    print('Elle installe CongoNet et reprend les certificats de ce serveur : CongoChat et')
    print('Wanet Search déjà installés fonctionnent ensuite sans aucun réglage de plus.')
    print('')
    print('À ce moment-là, ce serveur doit être démarré (./wanet start) et les deux')
    print(f'machines reliées au même réseau. Le code {code} ouvre les clés')
    print('de ce serveur : ne le donner à personne d’autre.')
    print('')


def main():
    arguments = sys.argv[1:]
    if arguments[:1] == ['export'] and len(arguments) <= 2:
        export(arguments[1] if len(arguments) == 2 else '')
    elif arguments == ['import']:
        restore()
    elif arguments == ['import', '--check']:
        raise SystemExit(0 if wanted() else 1)
    elif arguments[:1] == ['command'] and 2 <= len(arguments) <= 3:
        install_command(arguments[1], arguments[2] if len(arguments) == 3 else '443')
    else:
        raise SystemExit(__doc__.strip())


if __name__ == '__main__':
    main()
