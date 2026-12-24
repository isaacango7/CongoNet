#!/usr/bin/env python3
"""Administration des comptes CongoChat (numéros de téléphone), à lancer sur le serveur.

    ./congo chat liste                      comptes inscrits
    ./congo chat inviter +243812345678      code d'invitation : création de compte gratuite, sans SMS
    ./congo chat invitations                invitations en attente
    ./congo chat annuler +243812345678      annule l'invitation de ce numéro
    ./congo chat code +243812345678         donne un nouveau code secret à ce numéro (code oublié)
    ./congo chat liberer +243812345678      retire le numéro d'un compte créé par quelqu'un d'autre

« inviter » affiche un code à 8 chiffres, valable 7 jours et une seule fois, pour ce numéro uniquement.
« code » et « liberer » déconnectent tous les appareils du compte.
Dans tous les cas, vérifiez d'abord, en personne, que le demandeur possède bien le téléphone qui
porte ce numéro : c'est vous qui en répondez.
"""
import secrets
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import congo_lan  # noqa: E402
from services.platform import store as s  # noqa: E402
from services.congochat import phone  # noqa: E402


def new_code():
    while True:
        code = '%06d' % secrets.randbelow(1000000)
        if len(set(code)) > 2 and code not in phone.WEAK_PINS:
            return code


def day(moment):
    return time.strftime('%d/%m/%Y', time.localtime(moment))


def main(argv):
    command = argv[1] if len(argv) > 1 else ''
    try:
        if command == 'liste':
            accounts = phone.admin_accounts()
            proofs = {'sim': 'carte SIM', 'sms': 'SMS', 'admin': 'invitation'}
            for account in accounts:
                print(f"{phone.pretty(account['phone']):<20} {(account['display_name'] or account['first_name']):<28} "
                      f"{account['devices']} appareil(s)  preuve : {proofs.get(account['proof'], account['proof'])}  créé le {day(account['created_at'])}")
            print(f'{len(accounts)} compte(s) CongoChat.')
        elif command == 'inviter' and len(argv) == 3:
            number, code = phone.admin_invite(argv[2])
            print(f'Code d\'invitation pour {phone.pretty(number)} : {code[:4]} {code[4:]}')
            print(f'Valable jusqu\'au {day(time.time() + phone.INVITE_SECONDS)}, une seule fois, pour ce numéro uniquement.')
            print('La personne le saisit à la création de son compte (« J\'ai un code d\'invitation »), dans l\'application ou sur https://congochat.congo.cd.')
            print('Remettez-le en main propre : ce code atteste que ce numéro est bien le sien.')
            print(f'Il vaut seulement sur ce serveur, {congo_lan.label()}.')
            print('Sur le téléphone, l\'écran du code d\'invitation indique le serveur auquel il est relié : ce doit être le même nom.')
            print(congo_lan.warning(congo_lan.others()), end='')
        elif command == 'invitations' and len(argv) == 2:
            invites = phone.admin_invites()
            for invite in invites:
                print(f"{phone.pretty(invite['phone']):<20} créée le {day(invite['created_at'])}  valable jusqu'au {day(invite['expires_at'])}"
                      + (f"  {invite['attempts']} essai(s) raté(s)" if invite['attempts'] else ''))
            print(f'{len(invites)} invitation(s) en attente sur ce serveur, {congo_lan.label()}.')
            print(congo_lan.warning(congo_lan.others()), end='')
        elif command == 'annuler' and len(argv) == 3:
            print(f'Invitation annulée pour {phone.pretty(phone.admin_cancel_invite(argv[2]))}.')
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
    except sqlite3.OperationalError as error:
        # Base pas encore à jour : les migrations s'appliquent au démarrage du serveur.
        print('Erreur : la base n\'est pas à jour (%s). Lancez d\'abord ./congo restart.' % error, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
