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
Sur une machine déjà installée, que les applications ne reconnaissent pas :
  pki_bundle.py adopt [ADRESSE] [CODE]  trouve le serveur d'origine sur le réseau, demande le
                                        code de ./congo code et remplace les certificats
  pki_bundle.py adopt DOSSIER           sans code : reprend un dossier CongoNetPKI copié du
                                        serveur d'origine (clé USB)
Sur le serveur d'origine :
  pki_bundle.py approve                 répond aux machines qui demandent ses certificats
                                        (./congo accepter) : un numéro à comparer, « oui » à taper
Sur n'importe quel serveur :
  pki_bundle.py apps                    prévient si les applications Android de dist/ ne
                                        reconnaissent pas les certificats de ce serveur

Rien de tout cela ne va dans le dépôt : voir congo_pki.py.
"""
import os
from pathlib import Path
import re
import sys
import time

try:
    import readline  # noqa: F401 -- pendant une saisie, les flèches et l'effacement corrigent au lieu d'ajouter des caractères
except ImportError:
    pass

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
    if not os.environ.get('CONGO_PKI_CODE', '').strip():
        fail('code absent : le fournir dans CONGO_PKI_CODE.')
    code, blame = congo_pki.reading(os.environ['CONGO_PKI_CODE'])
    if blame:
        fail(blame, WRONG_CODE)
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
        message = str(error)
        print(message[:1].upper() + message[1:], file=sys.stderr)
        print(f'Code compris : {congo_pki.pretty(code)}', file=sys.stderr)
        code_help(f'le serveur d’origine {origin}' if origin and not bundle else 'la machine qui a créé ce fichier')
        raise SystemExit(WRONG_CODE)
    except congo_pki.Unavailable as error:
        fail(error)
    print(f'Certificats repris ({source}) : {congo_pki.PKI}')
    if kept:
        print(f'Les certificats que cette machine avait créés sont rangés dans {kept}')
        print('Des services déjà lancés doivent être redémarrés pour les présenter : ./congo restart')


NOTHING_TO_DO = 4


def ask(question):
    try:
        return input(question).strip()
    except (EOFError, KeyboardInterrupt):
        print('')
        return ''


def code_help(source):
    """Quand un code de la bonne forme est refusé : où regarder, plutôt qu'un simple « refusé »."""
    print(f'  1. Le code est celui qu’affiche « ./congo code » sur {source}, et non sur cette machine.', file=sys.stderr)
    print('  2. Comparez la ligne « Code compris » avec cet écran-là, caractère par caractère :', file=sys.stderr)
    print('     2 et Z, 5 et S, 8 et B se ressemblent. « ./congo code » donne aussi le code à dicter.', file=sys.stderr)


def finish(files, source):
    """Remplace les certificats de cette machine par ceux reçus ; les anciens sont rangés, jamais détruits."""
    if congo_pki.has_certificates() and congo_pki.same_authority(files):
        print(f'Cette machine a déjà les certificats du serveur d’origine ({congo_pki.PKI}) : rien à changer.')
        raise SystemExit(NOTHING_TO_DO)
    kept = congo_pki.set_aside() if congo_pki.has_certificates() else None
    congo_pki.install(files)
    print(f'Certificats du serveur d’origine installés ({source}) : {congo_pki.PKI}')
    if kept:
        print(f'Les anciens certificats de cette machine sont rangés dans {kept}')
    if congo_pki.unknown_to_apps():
        print('ATTENTION : ces certificats ne sont pas ceux que les applications de dist/ reconnaissent.')
        print('Ils viennent d’une machine qui n’est pas le serveur d’origine, ou dist/ est ancien (./congo update).')
    else:
        print('CongoChat, CongoSearch et Congo GPT reconnaîtront ce serveur dès son redémarrage.')
    print('Pour que les téléphones rejoignent cette machine, éteindre l’autre serveur : y taper  ./congo stop')


POLL = 2  # secondes entre deux visites au serveur d'origine


def spaced(number):
    return number[:3] + ' ' + number[3:]


def by_request(address):
    """Demande les certificats au serveur d'origine et attend que son administrateur accepte."""
    import congo_lan
    try:
        ticket, number, authority = congo_pki.request_certificates(address, congo_lan.name())
    except congo_pki.Unavailable as error:
        fail(error)
    print('')
    print(f'Demande envoyée au serveur d’origine {address}.')
    print('Sur ce serveur-là, taper :   ./congo accepter')
    print(f'et vérifier ce numéro :      {spaced(number)}')
    print('')
    print('En attente de sa réponse (10 minutes au plus ; Ctrl+C pour arrêter)…', flush=True)
    deadline, failures = time.monotonic() + congo_pki.REQUEST_LIFE, 0
    try:
        while time.monotonic() < deadline:
            time.sleep(POLL)
            try:
                files = congo_pki.collect_certificates(address, ticket, authority)
            except congo_pki.Refused:
                fail('demande refusée sur le serveur d’origine : rien n’a été changé.')
            except (congo_pki.Unavailable, congo_pki.WrongCode) as error:
                fail(error)
            except OSError as error:
                # Le serveur d'origine peut redémarrer pendant l'attente : la demande y est gardée.
                failures += 1
                if failures >= 15:
                    fail(f'le serveur d’origine {address} ne répond plus ({error}) : rien n’a été changé.')
                continue
            failures = 0
            if files:
                print('Demande acceptée.')
                return files
    except KeyboardInterrupt:
        print('')
        fail('arrêté : rien n’a été changé.')
    fail('pas de réponse en 10 minutes : rien n’a été changé. Recommencer, puis taper ./congo accepter sur le serveur d’origine.')


def approve():
    """./congo accepter : sur le serveur d'origine, répond aux machines qui demandent ses certificats."""
    if not congo_pki.local_files():
        fail(f'certificats incomplets dans {congo_pki.PKI} : ce serveur n’a rien à remettre.')
    if congo_pki.unknown_to_apps():
        fail('cette machine n’est pas le serveur d’origine : les applications ne reconnaissent pas ses certificats. '
             'C’est elle qui doit demander :  ./congo certificats', APPS_UNKNOWN)
    waited = 0
    try:
        while not congo_pki.waiting_requests():
            if not waited:
                print('Aucune demande pour l’instant. Sur l’autre machine, taper :   ./congo certificats')
                print('En attente d’une demande (5 minutes au plus ; Ctrl+C pour arrêter)…', flush=True)
            if waited >= 300:
                fail('aucune demande reçue en 5 minutes.')
            time.sleep(POLL)
            waited += POLL
    except KeyboardInterrupt:
        print('')
        fail('arrêté.')
    for item in congo_pki.waiting_requests():
        print('')
        print(f'La machine {item["from"]}' + (f' (« {item["name"]} »)' if item['name'] else '') + ' demande les certificats de ce serveur.')
        print(f'Numéro de sa demande :   {spaced(item["number"])}')
        accept = ask('Ce même numéro est-il affiché sur l’écran de cette machine ? (oui/non) : ').lower() in ('oui', 'o', 'yes', 'y')
        if not congo_pki.decide(item['proof'], accept):
            print('Cette demande a expiré ou a été remplacée : la machine doit recommencer.')
        elif accept:
            print('Accepté : la machine reçoit les certificats et redémarre ses services.')
            print('Pour que les téléphones la rejoignent, arrêter ensuite ce serveur-ci :   ./congo stop')
        else:
            print('Refusé : rien n’a été remis.')


def adopt(address='', code=''):
    """./congo certificats : donne à cette machine les certificats du serveur d'origine, pour que les
    applications des téléphones la reconnaissent. Deux réponses à donner au plus : l'adresse si le
    serveur d'origine n'est pas trouvé tout seul, et le code qu'il affiche avec ./congo code.
    Sans code : ./congo certificats DOSSIER, avec le dossier CongoNetPKI copié du serveur d'origine."""
    import congo_lan
    if address and Path(address).expanduser().is_dir():
        try:
            files = congo_pki.folder_files(address)
        except congo_pki.Unavailable as error:
            fail(error)
        return finish(files, f'dossier {address}')
    if congo_pki.has_certificates() and not congo_pki.unknown_to_apps() and not address:
        print('Les applications des téléphones reconnaissent déjà ce serveur : rien à changer.')
        raise SystemExit(NOTHING_TO_DO)
    bundle = congo_pki.find_bundle()
    if bundle and not address:
        print(f'Fichier de certificats trouvé : {bundle}')
    elif not address:
        print('Recherche du serveur d’origine sur le réseau…')
        # L'annonce par diffusion ne passe pas partout (partage de connexion d'un téléphone) : on balaie alors le réseau.
        found = congo_lan.others() or congo_lan.sweep()
        known = [(host, port) for host, port in found if congo_lan.recognized(host, port)]
        if len(known) == 1:
            address = known[0][0] if known[0][1] == 443 else f'{known[0][0]}:{known[0][1]}'
            print(f'Serveur d’origine trouvé : {address}')
        else:
            if known:
                print('Plusieurs serveurs reconnus par les applications : ' + ', '.join(host for host, _ in known))
            elif found:
                print('Serveurs CongoNet trouvés, mais aucun n’est reconnu par les applications : ' + ', '.join(host for host, _ in found))
            else:
                print('Aucun autre serveur CongoNet ne répond sur ce réseau.')
                print('Sur le serveur d’origine (la machine avec laquelle les applications fonctionnent) :')
                print('  1. le relier au même Wi-Fi que cette machine ;')
                print('  2. y taper  ./congo start  puis  ./congo code  (il affiche son adresse et le code).')
            address = ask('Adresse du serveur d’origine (laisser vide pour arrêter) : ')
            if not address:
                fail('rien n’a été changé.')
    source = f'le serveur d’origine {address}' if address else 'la machine qui a créé ce fichier'
    if address and not code:
        # Le plus sûr pour la personne : rien à recopier d'un écran à l'autre. L'administrateur du serveur
        # d'origine accepte la demande chez lui. Le code ne sert plus que si ce chemin n'est pas possible.
        try:
            return finish(by_request(address), source)
        except congo_pki.NotOffered as reason:
            print(f'Demande sans code impossible : {reason}.')
            print('Il reste le code.')
    files, refused, unreadable = None, 0, 0
    while files is None:
        typed = code or ask(f'Code affiché par « ./congo code » sur {source} : ')
        code = ''
        if not typed:
            fail('rien n’a été changé.')
        entered, blame = congo_pki.reading(typed)
        if blame:
            # Un code mal tapé n'est pas envoyé : il serait refusé sans que l'on sache pourquoi.
            unreadable += 1
            print(blame, file=sys.stderr)
            if unreadable >= 6:
                fail('code illisible six fois : rien n’a été changé.', WRONG_CODE)
            continue
        print(f'Code compris : {congo_pki.pretty(entered)}')
        try:
            blob = bundle.read_bytes() if bundle and not address else congo_pki.fetch(address, entered)
            files = congo_pki.unseal(blob, entered)
        except congo_pki.WrongCode as error:
            refused += 1
            message = str(error)
            print(message[:1].upper() + message[1:], file=sys.stderr)
            code_help(source)
            if refused >= 3:
                fail('trois codes refusés : rien n’a été changé. Sans code : copier le dossier CongoNetPKI du serveur '
                     'd’origine sur une clé USB, puis taper  ./congo certificats CHEMIN-DU-DOSSIER', WRONG_CODE)
            print('Recommencez.', file=sys.stderr)
        except congo_pki.Unavailable as error:
            fail(error)
    finish(files, source)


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
    print('Pour reprendre ici les certificats du serveur d’origine (les deux machines sur le même Wi-Fi,')
    print('le serveur d’origine démarré) :')
    print('  1. sur cette machine :         ./congo certificats   (il affiche un numéro)')
    print('  2. sur le serveur d’origine :  ./congo accepter      (répondre « oui » si le numéro est le même)')
    print('')
    raise SystemExit(APPS_UNKNOWN)


def install_command(address, port):
    if not congo_pki.local_files():
        fail(f'certificats incomplets dans {congo_pki.PKI} : lancer d’abord scripts/setup_pki.py.')
    if congo_pki.unknown_to_apps():
        # Le code de cette machine ouvrirait des certificats que les applications refusent :
        # le taper ailleurs ne servirait à rien, et c'est une confusion facile entre deux machines.
        print('Cette machine n’est pas le serveur d’origine : les applications des téléphones ne reconnaissent', file=sys.stderr)
        print('pas ses certificats, son code ne sert donc à rien.', file=sys.stderr)
        print('  1. sur le serveur d’origine (celui avec lequel les applications fonctionnent) :  ./congo code', file=sys.stderr)
        print('  2. sur cette machine-ci :  ./congo certificats   puis le code affiché à l’étape 1', file=sys.stderr)
        raise SystemExit(APPS_UNKNOWN)
    try:
        code = congo_pki.pretty(congo_pki.ensure_code())
    except congo_pki.Unavailable as error:
        fail(error)
    script = (ROOT / 'install.sh').read_text()
    repo = re.search(r'^REPO="([^"]+)"', script, re.M).group(1)
    branch = re.search(r'^BRANCH="([^"]+)"', script, re.M).group(1)
    origin = address if port in ('', '443') else f'{address}:{port}'
    print('')
    print('CongoNet est déjà installé sur l’autre machine ? Le plus simple, sans code à recopier :')
    print('')
    print('  1. sur l’autre machine :   ./congo update   puis   ./congo certificats')
    print('  2. sur ce serveur-ci :     ./congo accepter   (répondre « oui » si le numéro est le même sur les deux écrans)')
    print('')
    print(f'Si l’autre machine demande un code, c’est celui-ci :  {code}')
    print(f'  à dicter :  {congo_pki.spell(code)}')
    print('  (lettres et chiffres seulement ; jamais 0, 1, I, L, O ni U ; majuscules ou minuscules, tirets facultatifs)')
    print(f'S’il demande l’adresse de ce serveur :  {origin}')
    print('')
    print('Sans code à taper : copier le dossier CongoNetPKI de ce serveur sur une clé USB, puis, sur')
    print('l’autre machine :  ./congo certificats CHEMIN-DU-DOSSIER   (effacer ensuite le dossier de la clé).')
    print('')
    print('Machine neuve, sans CongoNet ? Y taper cette seule commande :')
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
    elif arguments[:1] == ['adopt'] and len(arguments) <= 3:
        adopt(*arguments[1:])
    elif arguments == ['approve']:
        approve()
    elif arguments == ['apps']:
        apps()
    elif arguments[:1] == ['command'] and 2 <= len(arguments) <= 3:
        install_command(arguments[1], arguments[2] if len(arguments) == 3 else '443')
    else:
        raise SystemExit(__doc__.strip())


if __name__ == '__main__':
    main()
