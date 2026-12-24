#!/usr/bin/env python3
"""Administration des comptes CongoChat (numéros de téléphone), à lancer sur le serveur.

    ./congo chat liste                      comptes inscrits
    ./congo chat code +243812345678         donne un nouveau code secret à ce numéro (code oublié)
    ./congo chat liberer +243812345678      retire le numéro d'un compte créé par quelqu'un d'autre

« code » et « liberer » déconnectent tous les appareils du compte. Vérifiez d'abord, en personne,
que le demandeur possède bien le téléphone qui porte ce numéro.
"""
import secrets
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from services.platform import store as s  # noqa: E402
from services.congochat import phone  # noqa: E402


def new_code():
    while True:
        code = '%06d' % secrets.randbelow(1000000)
        if len(set(code)) > 2 and code not in phone.WEAK_PINS:
            return code


def main(argv):
    command = argv[1] if len(argv) > 1 else ''
    try:
        if command == 'liste':
            accounts = phone.admin_accounts()
            for account in accounts:
                print(f"{phone.pretty(account['phone']):<20} {(account['display_name'] or account['first_name']):<28} "
                      f"{account['devices']} appareil(s)  preuve {account['proof']}  créé le {time.strftime('%d/%m/%Y', time.localtime(account['created_at']))}")
            print(f'{len(accounts)} compte(s) CongoChat.')
        elif command == 'code' and len(argv) == 3:
            code = new_code()
            number = phone.admin_set_pin(argv[2], code)
            print(f'Nouveau code secret pour {phone.pretty(number)} : {code}')
            print('Donnez-le à son titulaire, qui le changera dans Réglages > Code secret. Ses appareils sont déconnectés.')
        elif command == 'liberer' and len(argv) == 3:
            number = phone.admin_release(argv[2])
            print(f'{phone.pretty(number)} est libre : son titulaire peut créer son compte depuis l\'application Android.')
            print('L\'ancien compte garde ses discussions mais ne peut plus se connecter.')
        else:
            print(__doc__.strip())
            return 2
    except s.Problem as problem:
        print('Erreur : ' + problem.message, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
