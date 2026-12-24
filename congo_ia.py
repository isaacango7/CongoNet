#!/usr/bin/env python3
"""Lance le moteur de Congo GPT (llama-server) sur ce serveur.

Le moteur n'écoute que sur 127.0.0.1 : seul le serveur web de CongoNet lui parle, et c'est lui qui
répond aux navigateurs sur https://gpt.congo.cd. Réglages possibles par l'environnement :

  CONGO_IA_PORT     port local du moteur (défaut 8640)
  CONGO_IA_THREADS  fils de calcul (défaut : un par cœur physique, 8 au plus)
  CONGO_IA_SLOTS    réponses calculées en même temps (défaut : 1, ou 2 à partir de 4 cœurs)
  CONGO_IA_CTX      mémoire de travail par conversation, en jetons (défaut 4096)
  CONGO_IA_CACHE_MB mémoire réservée aux débuts de discussion gardés en cache (défaut 512)

Réglé pour une petite machine : le modèle reste chargé (environ 1,1 Go de mémoire avec une place,
1,5 Go avec deux), et le calcul déjà fait pour une discussion est gardé pour que la suite commence
tout de suite.
"""
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))
import ia_setup
from services.congogpt.engine import CONTEXT, PORT, SLOTS, THREADS


def command():
    ready = ia_setup.installed()
    if not ready:
        return None
    server, model = ready
    return [str(server), '--model', str(model), '--alias', 'congo-gpt',
            '--host', '127.0.0.1', '--port', str(PORT),
            '--ctx-size', str(CONTEXT * SLOTS), '--parallel', str(SLOTS),
            '--threads', str(THREADS), '--threads-batch', str(THREADS),
            # Le calcul déjà fait pour la réponse précédente est repris au tour suivant au lieu d'être refait.
            '--cache-reuse', '16',
            # Discussions mises de côté quand une autre personne prend la place : 512 Mo au plus
            # (le réglage d'origine du moteur, 8 Go, ne convient pas à une petite machine).
            '--cache-ram', os.environ.get('CONGO_IA_CACHE_MB', '512'),
            # Ni interface propre, ni page d'état : seul le serveur web de CongoNet parle au moteur.
            '--no-webui', '--no-slots', '--jinja']


def main():
    arguments = command()
    if not arguments:
        print('Congo GPT n’est pas installé : ./congo ia installer', file=sys.stderr)
        return 1
    print('Congo GPT : ' + ' '.join(arguments[1:]), flush=True)
    os.execv(arguments[0], arguments)  # le moteur remplace ce programme : un seul processus à suivre


if __name__ == '__main__':
    sys.exit(main())
