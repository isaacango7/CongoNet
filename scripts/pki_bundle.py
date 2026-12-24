#!/usr/bin/env python3
"""Reprend sur une nouvelle machine les certificats d'un serveur CongoNet.

Sur le serveur d'origine :
  pki_bundle.py command ADRESSE [PORT]  affiche la commande d'installation avec son code
  pki_bundle.py export [FICHIER]        écrit les certificats scellés dans un fichier à
                                        copier à la main (défaut : ~/CongoNet-PKI.enc)
Sur la nouvelle machine (appelé par install.sh) :
  pki_bundle.py import --check          0 si une reprise est demandée et possible
  pki_bundle.py import                  code dans CONGO_PKI_CODE ; source : serveur
                                        d'origine (CONGO_PKI_FROM=adresse) ou fichier copié
Sur n'importe quel serveur :
  pki_bundle.py apps                    prévient si les applications Android de dist/ ne
                                        reconnaissent pas les certificats de ce serveur

Rien de tout cela ne va dans le dépôt : voir congo_pki.py.
"""
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import congo_pki

WRONG_CODE = 2


def fail(error, status=1):
    message = str(error)
    print(message[:1].upper() + message[1:], file=sys.stderr)
    raise SystemExit(status)


def export(target):
    files = congo_pki.local_files()
    if not files:
        fail(f'certificats incomplets dans {congo_pki.PKI} : lancer d’abord scripts/setup_pki.py.')
    code = congo_pki.ensure_code()
    blob = congo_pki.seal(files, code)
    if congo_pki.unseal(blob, code) != files:
        fail('vérification du chiffrement échouée : rien n’a été écrit.')
    target = Path(target) if target else Path.home() / congo_pki.BUNDLE_NAME
    if target.resolve().is_relative_to(ROOT):
        fail(f'{target} est dans le dossier du projet : choisir un emplacement hors du dépôt.')
    fd = os.open(target, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(blob)
    print(f'Certificats scellés : {target} ({len(blob)} octets)')
    print('Copier ce fichier dans le dossier personnel de la nouvelle machine, puis y lancer')
    print('la commande affichée par ./congo code : elle le trouve toute seule.')
    print('Ne pas le publier : seul le code le protège.')


def named_source():
    """La source est nommée : adresse du serveur d'origine ou fichier. C'est une demande explicite."""
    return bool(os.environ.get('CONGO_PKI_FROM') or os.environ.get('CONGO_PKI_BUNDLE'))


def wanted():
    """La reprise est tentée si une source est indiquée. Une machine qui a déjà ses certificats ne
    les échange que si la source est nommée, comme dans la commande affichée par ./congo code."""
    if congo_pki.has_certificates():
        return named_source()
    return bool(named_source() or os.environ.get('CONGO_PKI_CODE') or congo_pki.find_bundle())


def restore():
    code = congo_pki.normalize(os.environ.get('CONGO_PKI_CODE', ''))
    if not code:
        fail('code absent : le fournir dans CONGO_PKI_CODE.')
    origin = os.environ.get('CONGO_PKI_FROM', '').strip()
    bundle = congo_pki.find_bundle()
    try:
        if bundle:
            blob, source = bundle.read_bytes(), str(bundle)
        elif origin:
            blob, source = congo_pki.fetch(origin, code), f'serveur d’origine {origin}'
        else:
            raise congo_pki.Unavailable('aucune source pour les certificats : ajouter CONGO_PKI_FROM=adresse du '
                                        f'serveur d’origine, ou copier {congo_pki.BUNDLE_NAME} dans le dossier personnel.')
        files = congo_pki.unseal(blob, code)
        kept = None
        if congo_pki.has_certificates() and named_source():
            # Machine déjà installée avec ses propres certificats : les applications Android ne la
            # reconnaissent pas. Ils sont rangés à part (jamais détruits), puis remplacés.
            if congo_pki.same_authority(files):
                print(f'Cette machine a déjà les certificats du serveur d’origine ({congo_pki.PKI}) : rien à changer.')
                return
            kept = congo_pki.set_aside()
        congo_pki.install(files)
    except congo_pki.WrongCode as error:
        fail(error, WRONG_CODE)
    except congo_pki.Unavailable as error:
        fail(error)
    print(f'Certificats repris ({source}) : {congo_pki.PKI}')
    if kept:
        print(f'Les certificats que cette machine avait créés sont rangés dans {kept}')
        print('Des services déjà lancés doivent être redémarrés pour les présenter : ./congo restart')


APPS_UNKNOWN = 3


def apps():
    """Prévient quand ce serveur distribue des applications qui ne le reconnaîtront pas."""
    strangers = congo_pki.unknown_to_apps()
    if not strangers:
        return
    names = [name[:-4] for name in strangers]
    names = names[0] if len(names) == 1 else ', '.join(names[:-1]) + ' et ' + names[-1]
    print('')
    print(f'ATTENTION : {names} ne reconnaîtront pas ce serveur.')
    print('Sur les téléphones, elles afficheront « réseau CongoNet introuvable », même si les')
    print('sites s’ouvrent dans Chrome : ces applications ne font confiance qu’aux certificats')
    print('du serveur d’origine, et cette machine a créé les siens.')
    print('Pour reprendre ici les certificats du serveur d’origine :')
    print('  1. sur le serveur d’origine :  ./congo code')
    print('  2. sur cette machine :         la commande qu’il affiche, puis ./congo restart')
    print('')
    raise SystemExit(APPS_UNKNOWN)


def install_command(address, port):
    if not congo_pki.local_files():
        fail(f'certificats incomplets dans {congo_pki.PKI} : lancer d’abord scripts/setup_pki.py.')
    try:
        code = congo_pki.pretty(congo_pki.ensure_code())
    except congo_pki.Unavailable as error:
        fail(error)
    script = (ROOT / 'install.sh').read_text()
    repo = re.search(r'^REPO="([^"]+)"', script, re.M).group(1)
    branch = re.search(r'^BRANCH="([^"]+)"', script, re.M).group(1)
    origin = address if port in ('', '443') else f'{address}:{port}'
    print('')
    print('Sur la nouvelle machine, taper cette seule commande :')
    print('')
    print(f'  curl -fsSL https://raw.githubusercontent.com/{repo}/{branch}/install.sh | CONGO_PKI_FROM={origin} CONGO_PKI_CODE={code} bash')
    print('')
    print('Elle installe CongoNet et reprend les certificats de ce serveur : CongoChat et')
    print('CongoSearch déjà installés fonctionnent ensuite sans aucun réglage de plus.')
    print('Si CongoNet est déjà installé sur cette machine, la même commande y remplace ses')
    print('certificats par ceux de ce serveur (les anciens sont rangés à part).')
    print('')
    print('À ce moment-là, ce serveur doit être démarré (./congo start) et les deux')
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
    elif arguments == ['apps']:
        apps()
    elif arguments[:1] == ['command'] and 2 <= len(arguments) <= 3:
        install_command(arguments[1], arguments[2] if len(arguments) == 3 else '443')
    else:
        raise SystemExit(__doc__.strip())


if __name__ == '__main__':
    main()
