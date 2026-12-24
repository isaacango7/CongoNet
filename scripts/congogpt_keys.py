#!/usr/bin/env python3
"""Clés de l'API Congo GPT, à gérer sur le serveur sans passer par la console.

    ./congo ia cle creer "Nom de l'application"   crée une clé et l'affiche (une seule fois)
    ./congo ia cle liste                          toutes les clés, avec leur usage
    ./congo ia cle retirer IDENTIFIANT            la clé cesse de fonctionner tout de suite

Les développeurs créent aussi leurs propres clés sur https://console.congo.cd, onglet « API Congo GPT ».
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from services.platform import store as s  # noqa: E402
from services.congogpt import api  # noqa: E402


def day(moment):
    return time.strftime('%d/%m/%Y', time.localtime(moment)) if moment else 'jamais'


def main(arguments):
    s.initialize()  # crée la table des clés si le serveur n'a pas redémarré depuis la mise à jour
    if len(arguments) == 2 and arguments[0] == 'creer':
        card, key = api.create_key(None, arguments[1])
        print(f'Clé « {card["name"]} » créée (identifiant {card["id"]}).')
        print('')
        print(f'  {key}')
        print('')
        print('Notez-la maintenant : elle ne sera plus jamais affichée.')
        print('Adresse de l’API : https://gpt.congo.cd/v1   —   guide : https://gpt.congo.cd/developpeurs')
    elif arguments == ['liste']:
        keys = api.all_keys()
        if not keys:
            print('Aucune clé. Pour en créer une :  ./congo ia cle creer "Nom de l\'application"')
        for key in keys:
            state = 'retirée le ' + day(key['revoked_at']) if key['revoked_at'] else 'active'
            owner = key['username'] or 'administrateur'
            print(f'{key["id"]}  {key["prefix"]}…  {state:<22} {key["requests"]:>6} appels {key["tokens"]:>9} jetons  '
                  f'dernier appel : {day(key["last_used_at"])}  [{owner}]  {key["name"]}')
    elif len(arguments) == 2 and arguments[0] == 'retirer':
        print(f'Clé « {api.revoke_key(None, arguments[1], anyone=True)} » retirée : elle ne fonctionne plus.')
    else:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv[1:]))
    except s.Problem as problem:
        print(f'Erreur : {problem}', file=sys.stderr)
        sys.exit(1)
