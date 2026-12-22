# Validation CongoChat 0.3

## Contrôles automatisés

- `tests/test_congochat_social.py` : six tests d’intégration HTTPS couvrent le fil
  réservé aux contacts, blocages/confidentialité, pagination, J’aime et commentaires
  idempotents, compression réelle JPEG/H.264 par FFmpeg, quotas, suppression des
  médias, signalisation vidéo réservée aux participants et limite d’édition à
  900/901 secondes. Après durcissement du lecteur de médias, les deux tests
  de compression/quota ont été rejoués avec succès, y compris une playlist
  déguisée en MP4. Les formats d’entrée sont forcés et les références externes
  MOV désactivées.
- `tests/test_congochat_rtc.mjs` : test du moteur WebRTC avec Chromium et des médias
  synthétiques. Vérifie les flux audio/vidéo dans les deux sens, la signalisation
  reçue avant préparation de la caméra, l’arrêt/reprise caméra, la reprise ICE,
  le micro coupé et le cycle arrière-plan/premier plan. Contrôle réussi dans Chrome avec caméra/micro simulés : trames vidéo décodées
  et paquets audio reçus des deux côtés.
- Suite Wanet générale : 70 exécutions réussies, dont 16 répétitions de la
  fixture CongoChat durant cette exécution, soit 54 tests distincts. L’import du
  module de fixtures a ensuite été ajusté pour éviter ces répétitions.
- Compilation Android et Android Lint réussis. Des avertissements de libellés
  intégrés, d’API historiques et d’accessibilité restent présents.

## Essai indispensable sur les téléphones

Aucun test Chromium ne prouve le fonctionnement de la caméra du Tecno Camon 40,
le comportement d’Android System WebView ni les restrictions d’économie d’énergie
HiOS. Installer la mise à jour sur deux appareils, puis vérifier :

1. Ouvrir le clavier dans une discussion et dans la rédaction d’une publication.
2. Passer un appel vidéo dans les deux sens ; accepter/refuser, caméra avant/arrière,
   micro coupé, caméra coupée, écouteur/haut-parleur, raccrochage des deux côtés.
3. Mettre l’application en arrière-plan puis revenir, et interrompre brièvement
   le Wi-Fi pendant un appel. La caméra doit s’arrêter en arrière-plan.
4. Publier un texte, une image et une vidéo. Vérifier le délai de compression,
   la légende, les J’aime, les commentaires, le balayage et la lecture/pause.
5. Télécharger puis exporter un média ; partager vers CongoChat et vers une autre
   application. Contrôler les barres de progression.
6. Depuis Galerie ou Fichiers, partager un ou plusieurs éléments vers CongoChat,
   choisir un destinataire, confirmer et vérifier le contenu reçu.
7. Couper CongoNet, envoyer messages/fichiers et préparer une publication,
   fermer l’écran puis rétablir le réseau. Les éléments doivent partir une fois,
   sans doublon. En cas d’arrêt forcé Android, rouvrir CongoChat.
8. Modifier un texte avant quinze minutes puis vérifier le refus après la limite.
9. Depuis un troisième compte sans discussion commune, vérifier que les médias
   du fil sont inaccessibles. Vérifier aussi les contacts bloqués.

## Limites explicites

- Appels individuels ; pas d’appels vidéo de groupe ni de transition transparente
  d’une session audio PCM existante en vidéo. Dans un appel vidéo, la caméra peut
  être désactivée pour continuer uniquement en audio.
- WebRTC utilise Android System WebView. Les réseaux isolant leurs clients Wi-Fi
  nécessitent un relais TURN Wanet configuré séparément (voir le guide).
- Les publications sont conservées sur le serveur, dans des quotas ; elles ne
  suivent pas la suppression après réception des pièces jointes de discussion.
- Le fil n’est pas un réseau public : visibilité par contacts et confidentialité.
- J’aime et commentaires nécessitent CongoNet ; messages, fichiers et nouvelles
  publications possèdent une file locale persistante.
- APK signé avec la clé de test existante, pour mise à jour locale sans désinstallation.
