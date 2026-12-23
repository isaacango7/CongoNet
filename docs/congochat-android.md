# CongoChat pour Android

L'application Android est une **coquille** : un WebView plein écran sur
`https://congochat.wanet.com/` et quelques services natifs pour ce qu'une page
web ne peut pas faire seule. Toute l'interface vit dans `sites/chat/`.

- Identifiant : `com.wanet.congochat` — Android 9 (API 28) et plus, cible API 35.
- Sources : `mobile/congochat/app/src/main/` (Java, sans AndroidX ni Gradle).
- Confiance TLS : uniquement l'autorité CongoNet (`res/raw/wanet_ca.crt`), pour
  le WebView comme pour les requêtes natives.

## Construire

```sh
sh scripts/build_congochat.sh
```

Le script copie `~/CongoNetPKI/congonet-ca.crt` dans l'application, compile
(aapt2 → javac → D8), aligne, signe, vérifie, puis écrit `dist/CongoChat.apk`,
`dist/CongoChat.apk.sha256` et `dist/CongoChat.version`. Les chemins des outils
se surchargent par variables d'environnement (`ANDROID_BUILD_TOOLS`,
`ANDROID_JAR`, `JAVA_HOME`, `WANET_PKI`, `CONGOCHAT_KEYSTORE`…, voir l'en-tête
du script). `CONGOCHAT_DEBUG=1` produit un APK débogable (inspection du WebView
par `chrome://inspect`) : à ne jamais diffuser.

L'APK est signé avec la clé de développement (`~/.android/debug.keystore`).
Une mise à jour doit être signée avec la même clé, sinon Android la refuse.

## Ce que fait le natif

| Fichier | Rôle |
| --- | --- |
| `MainActivity` | WebView, navigation, écran « Connexion au réseau CongoNet impossible », barres système, clavier, vidéo plein écran, choix de fichiers et appareil photo, permissions micro/caméra, partage entrant, bouton Retour |
| `Bridge` | Pont JavaScript `window.CongoChatNative` |
| `SyncService` | Écoute en arrière-plan (`/api/sync` en attente longue) → notifications de messages et d'appels |
| `Notices`, `Avatars` | Notifications (MessagingStyle par discussion, appel entrant) et photos de profil |
| `ReplyReceiver` | Actions « Répondre », « Marquer comme lu », « Refuser » |
| `CallService` | « Appel en cours » : micro/caméra en arrière-plan, écouteur ou haut-parleur |
| `Downloads`, `LocalFiles` | Téléchargements vers « Téléchargements », fichiers de capture |
| `Shares` | Fichiers reçus d'une autre application, servis à la page par `/__native/share/…` |
| `Api` | Jeton de session chiffré (AndroidKeyStore) et requêtes HTTPS |
| `BootReceiver` | Relance l'écoute au démarrage du téléphone |

Seuls `congochat.wanet.com` et `compte.wanet.com` (connexion) s'ouvrent dans
l'application ; tout autre lien part dans le navigateur du téléphone.

## Pont `window.CongoChatNative` (web → natif)

Chaque méthode ne fait rien si la page principale affichée n'est pas
`https://congochat.wanet.com` (le pont est aussi visible de `compte.wanet.com`).

| Méthode | Effet |
| --- | --- |
| `setSession(token)` | Enregistre le jeton (chiffré) et démarre l'écoute en arrière-plan |
| `clearSession()` | Efface la session, arrête l'écoute, retire les notifications |
| `setActiveThread(threadId)` | Discussion affichée (`""` si aucune) : pas de notification pour elle tant que l'application est à l'écran |
| `setTheme(dark, barColorHex)` | Couleur des barres système ; `dark` → icônes claires |
| `download(path, filename, mime)` | Télécharge un chemin relatif (`/api/media/<id>?download=1`) avec le jeton, puis notification « Téléchargé » |
| `takeShare()` | Partage en attente, remis une fois : `{"text":"…","files":[{"name","mime","size","url"}]}` ou `""` (`size` = -1 si inconnue) |
| `callState(active, video)` | Début/fin d'appel : service « Appel en cours », écran allumé en vidéo |
| `setSpeaker(on)` | Haut-parleur ou écouteur pendant un appel |
| `appInfo()` | `{"version":"1.0.0","sdk":35}` (`sdk` = niveau d'API du téléphone) |

Les `url` de `takeShare()` se lisent par `fetch` depuis la page ; elles restent
valables jusqu'au partage suivant ou à la déconnexion et ne quittent jamais le
téléphone.

## Natif → web

Uniquement par le fragment de l'adresse :

- `#t=<threadId>` : ouvrir une discussion (touche sur une notification) ;
- `#call=<callId>` ou `#call=<callId>&accept=1` : appel entrant ;
- `#share` : un partage attend (`takeShare()`).

À froid, la page est chargée avec ce fragment ; sinon il est posé par
`location.hash`. Le bouton Retour appelle `window.CongoChat.back()` : si le
résultat n'est pas `true`, l'application passe en arrière-plan.

## Limites connues

- Pas de service de notification poussée (réseau local) : l'écoute repose sur
  un service de premier plan. En veille profonde (Doze), Android peut retarder
  les notifications tant que l'application n'est pas exemptée d'optimisation de
  batterie.
- La page CongoChat ne doit pas intégrer de cadre (`iframe`) d'un autre site :
  le pont y serait visible. La politique CSP du serveur l'interdit déjà.
