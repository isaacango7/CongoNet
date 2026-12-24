# Validation 0.1.0

## Exécuté

- `./gradlew --offline assembleDebug testDebugUnitTest`
- Build Android debug réussi avec SDK API 36/JDK 17 locaux.
- Tests URL : domaine, URL explicite, recherche CongoNet, route nouvel onglet.
- APK : `apps/android/app/build/outputs/apk/debug/app-debug.apk`.

## À valider sur appareils et serveur

- Navigation réelle sur téléphone Android connecté au DNS CongoNet.
- Certificat serveur actuellement présenté : vérifier Subject Alternative Name,
  chaîne, date et nom DNS sur `congo.cd`, `chat.congo.cd` et `congochat.congo.cd`;
  le certificat plateforme inspecté par fichier n’a pas
  permis de confirmer le SAN.
- Rejet runtime d’un certificat autosigné, expiré et émis pour un autre domaine.
- Autorisations Web de caméra/micro et WebRTC; gestion des téléchargements,
  popups, plusieurs onglets et restauration.
- Parité visuelle dans Android clair/sombre et tailles d’écran.

Le build local confirme la compilation et les tests de résolution d’adresse; il
ne constitue pas une validation réseau/TLS sur le routeur CongoNet.
