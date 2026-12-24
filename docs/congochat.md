# CongoChat

Messagerie du réseau CongoNet : discussions, groupes, appels audio et vidéo,
statuts et fil d'actualité. Une seule interface sert le navigateur,
l'application Mac et l'application Android ; l'historique est le même partout.

| Appareil | Comment l'obtenir |
| --- | --- |
| Navigateur | https://congochat.congo.cd |
| Android 9+ | https://congochat.congo.cd/download, ou `dist/CongoChat.apk` |
| Mac (macOS 12+) | https://congochat.congo.cd/download, ou `dist/CongoChat-mac.zip` |

On se connecte avec son compte congolais (https://compte.congo.cd).

## Ce que fait l'application

**Discussions**
- Messages texte, photos, vidéos, documents (64 Mo par fichier) et messages vocaux
  avec forme d'onde et vitesse de lecture.
- Réponse à un message, transfert, modification, réactions, favoris, copie.
- Suppression pour soi ou pour tout le monde.
- Accusés : envoyé, distribué, lu ; « écoute » pour les vocaux. Indicateur de saisie,
  présence en ligne et dernière connexion.
- Recherche dans les discussions, les messages et l'annuaire.
- Épingler, archiver, mettre en sourdine, marquer comme non lu, vider, supprimer.
- Brouillons, glisser-déposer, collage d'images, légende avant envoi.
- Galerie « Médias et documents » par discussion.

**Groupes**
- Nom, description, photo, administrateurs.
- Ajout et retrait de membres, promotion, départ (le plus ancien membre devient
  administrateur si le dernier administrateur part).
- Mode annonces : seuls les administrateurs écrivent.

**Appels**
- Audio et vidéo entre deux personnes (WebRTC, chiffré de bout en bout par DTLS-SRTP).
- Micro, caméra, changement de caméra, haut-parleur (Android), journal des appels.

**Statuts et fil**
- Statuts texte, photo ou vidéo visibles 24 heures, avec réponses et liste des vues.
- Fil d'actualité : publications, mentions « J'aime », commentaires.

**Réglages**
- Profil (nom, photo, phrase d'état), thème clair/sombre, fond des discussions.
- Confidentialité : présence, photo, confirmations de lecture, contacts bloqués.

## Fonctionnement

- Serveur : `services/congochat` (`http.py` pour les routes, `store.py` pour les
  données, `social.py` pour le fil). Base SQLite `data/registry.db`, tables
  `congochat_*`. Fichiers dans `data/congochat/`.
- Interface : `sites/chat` (`core.js`, `chat.js`, `pages.js`, `social.js`,
  `calls.js`, `app.css`). JavaScript sans dépendance : rien n'est chargé depuis Internet.
- Synchronisation : `GET /api/sync?cursor=N&wait=25` reste ouvert jusqu'au prochain
  événement, donc les messages arrivent sans délai.
- Conservation : le serveur garde messages et fichiers 90 jours
  (`CONGOCHAT_RETENTION_DAYS` pour changer). Quota : 1 Go de fichiers par personne.
- Les messages vocaux sont convertis en AAC par le serveur pour être lisibles
  sur tous les appareils.
- Les appels passent directement d'un appareil à l'autre sur le réseau local ;
  le serveur ne transporte que la signalisation (`/api/rtc`).

## Applications

- Android : `mobile/congochat`, compilation avec `scripts/build_congochat.sh`.
  Détails dans [congochat-android.md](congochat-android.md).
- Mac : `desktop/congochat-mac`, compilation avec `sh desktop/congochat-mac/build.sh`
  (outils en ligne de commande Xcode). L'application n'est pas notarisée : au premier
  lancement, clic droit puis « Ouvrir ».
- Les deux applications exigent que l'appareil fasse confiance au certificat
  CongoNet (`./congo trust` sur Mac ; l'application Android l'embarque).

## Tests

```sh
.venv/bin/python -m unittest discover -s tests -p "test_congochat*.py"
```

## Limites connues

- Les appels sont à deux ; pas d'appel de groupe.
- Pas de serveur TURN : les appels supposent que les deux appareils se joignent
  directement sur le réseau CongoNet.
- Les messages sont chiffrés en transit (HTTPS) mais lisibles par le serveur ;
  ce n'est pas un chiffrement de bout en bout.
- L'interface demande un moteur web récent : Chrome ou WebView Android 111+,
  Safari 16.2+ (macOS 12 à jour). Un téléphone dont le composant « Android System
  WebView » n'a jamais été mis à jour peut mal afficher l'application.
- Pas d'application iPhone ; Safari sur iPhone peut utiliser la version navigateur.
