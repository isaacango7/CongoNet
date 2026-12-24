# CongoChat

Messagerie du réseau CongoNet : discussions, groupes, appels audio et vidéo,
statuts et fil d'actualité. Une seule interface sert le navigateur,
l'application Mac et l'application Android ; l'historique est le même partout.

| Appareil | Comment l'obtenir |
| --- | --- |
| Navigateur | https://congochat.congo.cd |
| Android 9+ | https://congochat.congo.cd/download, ou `dist/CongoChat.apk` |
| Mac (macOS 12+) | https://congochat.congo.cd/download, ou `dist/CongoChat-mac.zip` |

Un compte CongoChat, c'est un numéro de téléphone et un code secret à 6 chiffres.

## Compte : numéro de téléphone et code secret

Aucun service extérieur n'intervient : pas d'opérateur partenaire, pas de passerelle
SMS, pas d'Internet.

Deux façons de créer son compte : sur le téléphone, qui prouve lui-même son numéro
(un SMS), ou avec un **code d'invitation** remis par l'administrateur du réseau (gratuit).

**Créer son compte dans l'application Android**

1. L'application liste les cartes SIM du téléphone et leurs numéros (permission
   « Téléphone »). On en choisit une, ou on saisit le numéro si la carte ne l'indique pas.
2. L'application prouve que ce numéro est bien celui du téléphone :
   - si l'opérateur lui-même indique le numéro de la carte (Android 13+), c'est suffisant ;
   - sinon le téléphone **s'envoie un SMS à lui-même**. L'application prépare le SMS,
     l'utilisateur appuie sur Envoyer dans sa messagerie. Le SMS porte un jeton à usage
     unique fourni par Android (`SmsManager.createAppSpecificSmsToken`) : s'il revient
     sur ce téléphone, et qu'il vient bien du numéro déclaré, le numéro est prouvé.
     L'application ne demande aucune permission SMS et ne lit aucun autre message.
     Coût : un SMS, une seule fois.
3. On choisit son nom et un **code secret à 6 chiffres**. Le serveur crée le compte.

**Créer son compte avec un code d'invitation (gratuit, sans SMS)**

Pour qui n'a pas de crédit, pas de carte SIM dans l'appareil, ou pas d'Android (iPhone,
ordinateur).

1. L'administrateur vérifie en personne que le numéro est bien celui du demandeur, puis
   tape sur le serveur `./congo chat inviter +243812345678`. La commande affiche un code
   à 8 chiffres.
2. La personne saisit ce code à la création de son compte :
   - dans l'application Android, à l'écran « Ce numéro est-il le vôtre ? », bouton
     « J'ai un code d'invitation » ;
   - dans un navigateur, sur https://congochat.congo.cd, bouton « Créer un compte avec un
     code d'invitation ».
3. Le serveur vérifie le code et crée le compte.

Règles du code : il ne vaut que pour le numéro indiqué, une seule fois, pendant 7 jours ;
cinq erreurs l'annulent ; une nouvelle invitation remplace l'ancienne. Le serveur n'en
garde qu'une empreinte : le code n'est affiché qu'une fois, au moment de l'invitation.
Ici c'est l'administrateur qui répond du numéro, pas le téléphone : le code se remet en
main propre.

**Se connecter ensuite**

- Autre téléphone, ordinateur, Mac : numéro + code secret.
- Chaque appareil reste connecté (un an sans activité au maximum). Réglages >
  « Appareils connectés » les liste et permet d'en déconnecter un ; Réglages >
  « Code secret » change le code et déconnecte les autres appareils.

**Ce qui empêche de prendre le numéro de quelqu'un d'autre**

- Sans code d'invitation, le serveur refuse toute création de compte venant d'un
  navigateur : seule l'application, après la preuve du numéro, peut créer un compte.
- Avec un code d'invitation, c'est le serveur qui vérifie : le code est lié au numéro,
  et seul l'administrateur peut en émettre.
- Un numéro = un compte. Un numéro déjà inscrit ne peut pas être réinscrit, et sans son
  code secret personne n'entre dans le compte (8 essais par quart d'heure et par numéro).
- Limite assumée : la preuve est faite par l'application, pas par le serveur. Quelqu'un
  qui fabriquerait sa propre application pourrait inscrire un numéro **encore libre**
  qui n'est pas le sien. Il ne peut pas prendre un compte existant. Dans ce cas,
  l'administrateur libère le numéro (ci-dessous) et son vrai titulaire s'inscrit.
  Fermer cette porte demanderait que le serveur envoie lui-même un SMS, donc un modem
  GSM branché au serveur ou un service extérieur.

**Administration** (sur le serveur)

```sh
./congo chat liste                    # comptes inscrits, avec la preuve du numéro (carte SIM, SMS, invitation)
./congo chat inviter +243812345678    # code d'invitation : compte gratuit, sans SMS
./congo chat invitations              # invitations en attente
./congo chat annuler +243812345678    # annuler l'invitation de ce numéro
./congo chat code +243812345678       # code oublié : nouveau code, appareils déconnectés
./congo chat liberer +243812345678    # numéro pris par quelqu'un d'autre : le rendre libre
```

**Contacts**

« Nouvelle discussion » montre les contacts du téléphone qui ont CongoChat, sous le nom
du répertoire. L'application envoie les numéros du répertoire au serveur, qui ne garde
que ceux qui correspondent à un compte ; les autres ne sont pas conservés. Un numéro
complet saisi dans la recherche trouve aussi son titulaire. Il n'y a pas d'annuaire
public : on ne trouve personne par son nom sans l'avoir en contact. Sur ordinateur, la
liste est celle lue par le téléphone.

Les numéros sont enregistrés au format international. Un numéro local (« 0812 345 678 »)
prend l'indicatif du pays du compte ; `CONGOCHAT_COUNTRY` (243 par défaut) fixe
l'indicatif utilisé quand rien d'autre ne l'indique.

**Anciens comptes (identifiant + mot de passe)** : à la création, « J'avais un compte
avec identifiant » relie le numéro à l'ancien compte, qui garde ses discussions.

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
- L'interface est faite pour un moteur web récent (Chrome ou WebView Android 111+,
  Safari 16.2+). Sur un moteur plus ancien (WebView 80 à 110), une couche de
  compatibilité (`compat.js`, `compat.css`) la garde utilisable, avec un rendu plus
  simple ; en dessous de la version 80, un message demande de mettre à jour
  « Android System WebView ».
- La vérification par SMS suppose que le téléphone peut s'envoyer un SMS (crédit,
  réseau mobile). Sans crédit ou sans carte SIM, le compte se crée avec un code
  d'invitation.
- Pas d'application iPhone ; Safari sur iPhone peut utiliser la version navigateur.
