# CongoChat Android — version 0.3

APK de test : `dist/CongoChat.apk` (Android 9 ou plus récent). Sources :
`mobile/congochat`. Service Python : `services/congochat`. Aucune dépendance
Internet à l'exécution ; aucun Firebase/FCM, CDN, serveur STUN ou compte Google.
Cette version n'est pas une reproduction complète de WhatsApp.

## Nouveautés 0.3

- Appels vidéo individuels WebRTC, avec écran dédié, caméra avant/arrière,
  micro et caméra désactivables, reprise ICE, et caméra arrêtée en arrière-plan.
  Le moteur WebRTC est fourni par Android System WebView : il n'est pas embarqué
  une seconde fois dans l'APK. Autoriser caméra et microphone sur les deux appareils.
- Onglet Publications : textes, photos, vidéos, J’aime, commentaires et partage.
  Les publications sont accessibles aux contacts ayant une discussion commune,
  selon le réglage de confidentialité des publications (anciennement statuts).
- Lecteur vertical : balayage haut/bas, pause/lecture, téléchargement vérifié
  avec progression, export via le sélecteur Android et partage vers les autres apps.
- CongoChat accepte le partage Android de texte et de jusqu’à 10 fichiers, puis
  affiche les destinataires. Les URI sont copiées localement avant mise en file.
- Messages, pièces jointes et publications attendent CongoNet dans SQLite,
  puis sont repris automatiquement par le service CongoChat. Une erreur définitive
  reste affichée ; toucher la publication en erreur permet de réessayer.
- Édition des messages texte : 15 minutes après l’envoi, contrôlées côté serveur.

Les photos sont réduites à 1 600 pixels, JPEG. Les vidéos sont normalisées côté
serveur en H.264/AAC, jusqu’à 720 pixels sur le côté le plus long, 24 images/s,
avec débit vidéo plafonné à 1,2 Mbit/s et audio à 64 kbit/s. La préparation peut
prendre un moment après la fin de la progression d’envoi. Source : 64 Mio maximum ;
vidéo : 3 minutes maximum ; résultat compressé : 32 Mio maximum. Les limites sont
vérifiées côté serveur. Quotas : 256 Mio et 1 000 publications par compte, 4 Gio
pour les médias du fil au total. Le serveur utilise `imageio-ffmpeg`, déjà dans
`requirements.txt`. Aucun original de publication n'est conservé après traitement.

Contrairement aux pièces jointes des discussions, les publications restent sur
le serveur jusqu’à suppression par leur auteur. Un téléchargement ne les efface
pas. Les copies déjà téléchargées sur les téléphones restent sur ces appareils.

**Mise à jour 0.3 :** redémarrer le serveur Web pour appliquer la migration 007,
installer l’APK sur les deux appareils sans désinstaller la version précédente.

### Réseau des appels vidéo

La signalisation WebRTC utilise le serveur HTTPS Wanet authentifié ; les médias
circulent directement entre les téléphones sur le LAN, sans serveur public STUN.
Le Wi-Fi doit permettre la communication entre appareils (pas d’isolation client).
Pour plusieurs sous-réseaux ou un réseau qui exige un relais, déployer un serveur
coturn sur CongoNet et configurer `WANET_TURN_URL` (`turn:hote:3478`) et
`WANET_TURN_SECRET` identique au secret d’authentification coturn. Le serveur émet
alors des identifiants temporaires d’une heure. Ce relais optionnel n'est pas
installé ni lancé automatiquement par cette mise à jour.

La coupure de connexion conserve les envois. Si Android force l’arrêt de CongoChat,
ils restent stockés, mais leur reprise nécessite de rouvrir l’application.
Les J’aime et commentaires nécessitent une connexion ; le texte d'un commentaire
reste dans le champ si l’envoi échoue. Les appels vidéo de groupe et le passage
d'un appel audio PCM existant vers une session vidéo ne sont pas inclus.

## Nouveautés 0.2

- Clavier Android 15/16 : le compositeur réserve la hauteur du clavier et reste
  visible. Correctif destiné notamment au Tecno Camon 40 signalé par l’utilisateur.
- Navigation avec icônes vectorielles homogènes et onglet Réglages.
- Écran d’appel distinct, durée, micro et haut-parleur ; reconnexion automatique
  sur coupure temporaire. Relais TLS géré par une seule boucle par connexion.
- Échantillons audio PCM16 explicites, lectures partielles gérées, tampon de
  lecture limité, annulation d’écho et réduction du bruit si disponibles.
- Images avec zoom, vidéos avec commandes intégrées, PDF paginés et textes lisibles
  dans CongoChat. Les formats de documents non pris en charge restent exportables.
- Vocaux : lecture/pause, déplacement, vitesse 1×/1,5×/2×, confirmation d’écoute.
- Enregistrement maintenu, glisser pour annuler/verrouiller, pause/reprise,
  préécoute avant envoi et brouillon conservé lors d’un changement d’écran.
- Sélection de plusieurs pièces jointes (10 maximum), prévisualisation, légende,
  progression réelle d’envoi/téléchargement, annulation et nouvelle tentative.
- Envoi en arrière-plan séparé de la synchronisation des messages/appels.
- Profil CongoChat : photo, nom affiché et texte À propos. Confidentialité appliquée
  côté serveur pour la présence, la photo, les statuts et les reçus de lecture/écoute.

**Mise à jour :** redémarrer `wanet_web.py` pour appliquer la migration 006, puis
installer le nouvel APK par-dessus l’ancien sur les deux téléphones. Ne pas
désinstaller l’application : cela effacerait les messages locaux. La signature
de débogage est conservée. Les paramètres de confidentialité nécessitent le
serveur mis à jour.


## Démarrer et essayer

Depuis le dossier CongoNet, relancer les serveurs dans des terminaux séparés :

```sh
.venv/bin/python wanet_registry.py
```
```sh
sudo .venv/bin/python wanet_web.py
```
```sh
sudo .venv/bin/python wanet_dns.py
```

Le serveur Web applique les migrations automatiquement après sauvegarde. Il sert
l'APK à `https://congochat.wanet.com/CongoChat.apk`, ainsi qu'à l'ancienne adresse
`https://chat.wanet.com/CongoChat.apk`.

1. Connecter deux téléphones au Wi-Fi CongoNet. Leur DNS doit être l'adresse LAN
   du Mac (`ipconfig getifaddr en0`). Le DNS privé Android doit être désactivé
   pour ce réseau s'il court-circuite le DNS local. Autoriser les ports 53 UDP et
   443 TCP sur le serveur.
2. Copier `dist/CongoChat.apk` sur les téléphones puis l'ouvrir, ou télécharger
   l'APK depuis la page locale (le navigateur doit faire confiance à la CA Wanet).
   Autoriser l'installation depuis la source utilisée.
3. L'application embarque **uniquement le certificat public** de la CA actuelle
   `~/CongoNetPKI/congonet-ca.crt`. Le certificat serveur doit couvrir
   `congochat.wanet.com` et `compte.wanet.com`. Aucun contournement des erreurs TLS.
4. « Continuer avec Wanet Compte » ouvre le sélecteur de comptes Wanet. Créer
   deux comptes distincts ou choisir des comptes existants.
5. Autoriser les notifications. Dans Discussions, `+` puis le nom du destinataire
   (`alice` ou `alice@wanet.com`). Pour un groupe, séparer les identifiants par
   des virgules. Le créateur peut renommer, ajouter et retirer des membres.
6. Tester texte, photo, vidéo, fichier et vocal ; tap prolongé pour répondre,
   transférer, marquer important, modifier ou supprimer. Les fichiers reçus se
   téléchargent en les touchant. Taille maximale : 64 Mio par fichier.
7. Sur l'autre téléphone, mettre CongoChat en arrière-plan, puis essayer le
   bouton « Répondre » de la notification et « Marquer comme lu ».
8. Couper le Wi-Fi, envoyer un texte, le réactiver : le message en attente doit
   partir une seule fois. Relancer l'application et vérifier l'historique local.
9. Toucher le téléphone dans une discussion individuelle, autoriser le micro,
   puis décrocher sur l'autre téléphone. Tester micro coupé et haut-parleur.
10. Publier un texte, une photo ou une vidéo depuis Publications. Les contacts ayant une discussion
    commune les voient selon la confidentialité choisie. Tester les J’aime,
    commentaires, partage et téléchargement.

## Livraison et conservation

- SQLite privé sur chaque téléphone, séparé par compte ; fichiers dans le
  répertoire privé de l'application. File d'envoi persistante et identifiants
  idempotents : un nouvel essai n'envoie pas deux fois le même message.
- Le destinataire enregistre le message avant d'accuser réception. Le serveur
  efface le texte après réception par tous les destinataires. Une révision
  protège les modifications contre les anciens accusés de réception.
- Un GET de média ne supprime rien. Le téléphone écrit le fichier, synchronise
  sur disque, vérifie SHA-256 puis accuse téléchargement. Le serveur supprime
  alors le fichier lorsque **tous les destinataires** l'ont téléchargé. Dans
  un groupe, le premier téléchargement ne prive pas les autres du fichier.
- Sans téléchargement, les pièces jointes et textes expirent après 30 jours.
  Nettoyage périodique côté serveur, même sans téléphone connecté. Quota de
  fichiers en attente : 512 Mio par émetteur. Les anciens statuts texte de la
  version 0.2 expirent après 24 h ; les publications 0.3 suivent les quotas décrits plus haut.
- Les métadonnées de discussion et reçus restent dans SQLite serveur. Les
  sauvegardes automatiques Wanet excluent les corps de messages CongoChat, les
  statuts, les chemins de médias et les jetons mobiles. Restaurer une sauvegarde
  serveur ne restaure donc pas les contenus en attente de livraison.
- Le jeton de connexion est chiffré avec Android Keystore ; les sauvegardes cloud
  automatiques et le transfert Android de ces données sont désactivés. La
  désinstallation ou l'effacement des données fait perdre l'historique local.
- La réception est par **compte destinataire**, pas une synchronisation complète
  entre appareils : un second téléphone ne récupère pas les messages déjà
  purgés après livraison au premier. Aucune restauration cloud n'est proposée.

## Notifications et appels

Le service Android `remoteMessaging` maintient la réception locale, avec une
notification permanente. Synchronisation environ toutes les 1,8 seconde, indépendante des envois de médias. Réponse
native `RemoteInput`, notification privée et canal séparé pour les appels.
Android peut retarder/suspendre la réception en veille profonde ou selon les
réglages d'économie de batterie du fabricant. Si nécessaire, autoriser l'activité
CongoChat en arrière-plan dans les paramètres du téléphone. Après un arrêt forcé,
rouvrir l'application. Les appels entrants utilisent une notification prioritaire ;
l'ouverture plein écran dépend des autorisations Android et le téléphone peut
exiger un déverrouillage. Un comportement strictement identique à WhatsApp sur tous
les appareils n'est pas garanti sans validation sur ces appareils.

Audio individuel PCM 16 kHz mono, relais TLS via CongoNet, sans enregistrement
sur le serveur, avec annulation d'écho et réduction du bruit lorsque le téléphone les prend en charge.
Le protocole audio v2 envoie des trames de maintien de connexion, tolère une
reconnexion temporaire et ne partage plus une socket TLS entre deux fils
d’exécution côté serveur. Les lectures micro utilisent des tableaux PCM16 et
accumulent les lectures partielles avant d’envoyer une trame.
Microphone dans un service au premier plan, haut-parleur et raccrochage. La qualité
et l'autonomie doivent être mesurées sur deux appareils réels ; il n'y a pas encore
le codec Opus, le routage Bluetooth complet, l'intégration Telecom ni les appels
de groupe. Les appels vidéo individuels utilisent séparément WebRTC.

**Sécurité actuelle : TLS, pas de chiffrement de bout en bout.** Le serveur peut
accéder aux messages en attente et à l'audio relayé. Le sélecteur Wanet utilise un
code à usage unique (60 secondes), lié au challenge SHA-256 d'un secret conservé
par l'application ; aucun mot de passe Wanet n'est transmis à l'API CongoChat. La
révocation de la session Wanet révoque l'accès CongoChat associé.

## Couverture et limites

Inclus : discussions et groupes, ajout/retrait de membres, présence, saisie,
accusés de réception/lecture, pièces jointes, vocaux, réponse, transfert, recherche,
messages importants, sourdine, archivage, blocage individuel, publications texte/photo/vidéo,
J’aime et commentaires, appels audio et vidéo individuels. Les réactions aux messages,
sondages, communautés, import du carnet téléphonique, sauvegarde/restauration
exportable et liaison multiappareil restent à développer. Les identifiants sont
ceux de Wanet Compte, sans numéro de téléphone.

Le blocage empêche les discussions et appels directs ainsi que les statuts ; il
ne masque pas les messages d'un participant dans un groupe commun.

Tests automatisés : authentification HTTPS réelle, révocation, isolation,
idempotence, reçus, révisions, groupes, expiration et aller-retour audio TLS.
Tests ajoutés pour une minute d’échanges audio continus, silence de 7 secondes,
fragmentation des trames, remplacement de connexion et expiration d’un participant
absent. Un test bloque aussi le contrôle de session pour vérifier que le flux
audio continue sans attendre la base de données. Profils, photos privées et confirmations d’écoute également couverts.
Compilation et Android Lint contrôlés. Aucun téléphone branché pendant la
construction : microphone, notifications en veille et rendu sur appareil restent
à valider lors de l'essai utilisateur.

## Reconstruire l'APK

JDK compatible Gradle 8.14.3 (JDK 17), SDK Android 35 + Build Tools 35.0.0. Ces
outils ne sont pas fournis avec le projet : les installer, puis créer
`mobile/congochat/local.properties` avec `sdk.dir=/chemin/du/sdk`. Le premier build
télécharge le wrapper et les dépendances Gradle ; ajouter ensuite `--offline`.

```sh
cd mobile/congochat
./gradlew :app:assembleDebug :app:lintDebug
```

Le paquet est `app/build/outputs/apk/debug/app-debug.apk`, signé avec la clé de
**débogage**, pour installation et essais locaux. Une clé de distribution dédiée
sera nécessaire pour les futures versions publiées. Conserver la même signature
pour mettre à jour sans effacer les données.

Références Android : [services au premier plan](https://developer.android.com/develop/background-work/services/fgs/service-types),
[réponse directe aux notifications](https://developer.android.com/reference/android/app/RemoteInput).

Références WebRTC : [candidats ICE](https://developer.mozilla.org/en-US/docs/Web/API/RTCPeerConnection/addIceCandidate),
[reprise ICE](https://developer.mozilla.org/en-US/docs/Web/API/RTCPeerConnection/restartIce),
[permissions caméra/micro WebView](https://developer.android.com/reference/android/webkit/PermissionRequest).
