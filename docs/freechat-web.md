# FreeChat Web

L’interface navigateur est servie par le service FreeChat déjà routé sur
`freechat.wanet.com`. Elle n’utilise pas de CDN ni de service Internet public.
Le navigateur doit joindre le DNS WanetLink, le serveur HTTPS local et
`compte.wanet.com`.

## Connexion et sécurité

Le bouton **Se connecter avec Wanet Compte** lance le flux d’autorisation Wanet
avec PKCE et audience `freechat.wanet.com`. Le code court est échangé une seule
fois contre un jeton FreeChat. Le jeton reste dans `sessionStorage` de l’onglet;
la fermeture de session le révoque côté serveur. Les corps de messages déjà
livrés sont gardés localement dans IndexedDB pour permettre de reprendre les
discussions après rechargement. La déconnexion supprime ce cache local.

Toutes les requêtes métier sont de même origine, portent le jeton FreeChat et
sont limitées côté serveur aux discussions dont le compte est membre. Les médias
sont téléchargés avec authentification, ils ne sont pas exposés par URL publique.

## Fonctions présentes

- Connexion avec Wanet Compte, renouvellement de session par reconnexion.
- Liste et recherche des discussions directes et groupes.
- Création d’une discussion directe ou d’un groupe.
- Synchronisation des messages, envoi de texte, images, vidéos et fichiers
  (limite serveur de 64 Mio).
- Cache local borné à 1 000 messages par discussion, effacé à la déconnexion.
- Synchronisation périodique toutes les 8 secondes, relancée immédiatement au
  retour sur l’onglet; les nouveaux messages sont ajoutés sans reconstruire
  l’écran, afin de préserver la saisie et les photos de profil.
- Affichage adaptatif téléphone/ordinateur et thème clair ou sombre du système.
- Appels audio et vidéo WebRTC sur le Web : lancement et réception,
  acceptation, refus, signalisation WanetLink, commandes micro/caméra et fin
  d’appel. L’audio utilise le microphone sans demander la caméra.
- Application macOS universelle (Intel et Apple Silicon), ciblant macOS 10.15
  Catalina et plus : elle ouvre le client FreeChat dans une fenêtre AppKit native.
  L’autorisation de capture média de WKWebView est disponible à partir de
  macOS 12; les appels audio et vidéo depuis l’application Mac demandent donc
  macOS 12 ou ultérieur.
- L’application Android ouvre également l’écran d’appel WebRTC pour les appels
  audio et vidéo.
- Une page `/download` propose les paquets Android et Mac. La tuile Windows est
  visible mais reste désactivée tant qu’un paquet Windows n’a pas été construit.

L’historique disponible dépend des données encore conservées dans le service:
FreeChat efface les corps de messages du serveur après livraison. Le cache Web
conserve les messages consultés sur cet appareil, mais ne peut pas restaurer un
message jamais reçu par ce navigateur. Publications et stories ne sont pas
encore incluses dans cette première interface.

## Lancer et tester sur WanetLink

Depuis la racine du dépôt, démarrer les services comme pour l’application
Android :

```sh
.venv/bin/python wanet_registry.py
sudo .venv/bin/python wanet_web.py
sudo .venv/bin/python wanet_dns.py
```

Sur un ordinateur du réseau, ouvrir `https://freechat.wanet.com`, se connecter
avec Wanet Compte et écrire à l’adresse Wanet d’un autre compte. Pour les médias,
choisir le trombone près du champ de saisie. L’autre personne peut utiliser la
version Web ou l’application Android. Les navigateurs doivent faire confiance à
la CA WanetLink et le DNS doit résoudre `freechat.wanet.com` et
`compte.wanet.com` vers le serveur WanetLink.

## Paquets de bureau et téléphone

Les fichiers distribués sont `dist/FreeChat.apk` et
`dist/FreeChat-mac.zip`. Pour reconstruire l’APK, lancer
`cd mobile/freechat && ./gradlew assembleDebug`; pour l’application Mac, lancer
`desktop/freechat-mac/build.sh` depuis la racine. Le paquet Mac est signé
localement avec une signature ad hoc, pas notarié par Apple. macOS peut demander
de confirmer son ouverture (clic droit, **Ouvrir**). Les postes doivent faire
confiance au certificat CA WanetLink pour joindre le service privé.

Le domaine configuré pour cette installation est `freechat.wanet.com` sur le
DNS privé WanetLink. Les URL `freechat.com` publiques ne sont pas configurées
par ce projet.
