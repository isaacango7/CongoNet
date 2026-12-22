# Wanet Search 0.1.0

Application navigateur de l’écosystème WanetLink. Le domaine de recherche reste
`wanet.com`; le site officiel du projet demeure `wanetlink.com`. Le navigateur
utilise les DNS du réseau auquel l’appareil est connecté et n’ajoute aucun
contournement DNS.

## État des applications

- **Android** : application Kotlin/Compose compilable, WebView Chromium système,
  onglets persistants, navigation privée, profils WebView distincts lorsque le
  WebView installé expose `MULTI_PROFILE`, historique et favoris locaux par
  profil, téléchargements natifs Android, CA WanetLink embarquée pour les domaines
  Wanet, connexion OIDC Authorization Code + PKCE et coffre Android Keystore.
- **iOS/iPadOS et macOS 11.3+** : applications SwiftUI/WKWebView dans le projet Xcode.
  Onglets, navigation privée, historique/favoris locaux, téléchargements WebKit,
  et validation TLS avec la CA publique WanetLink. La cible minimale est iOS
  17.2 / macOS 11.3. Sur macOS 11.3 à 14.1, le profil principal conserve ses cookies
  dans le magasin WebKit persistant système; les profils persistants séparés ne
  sont proposés qu’à partir de macOS 14.2. Le build attend Xcode complet.
- **Windows** : application WPF/WebView2 avec dossiers de données séparés par
  profil, onglets, historique, favoris et téléchargement vers le dossier Windows
  Downloads. La compilation et le lancement exigent Windows et le runtime
  Evergreen WebView2.
- **Identité serveur** : `auth.wanet.com` publie OIDC Discovery, JWKS,
  Authorization Code + PKCE, consentement, userinfo, révocation et rotation des
  refresh tokens. L’application Android l’utilise directement. Les apps Apple et
  Windows disposent de leur shell navigateur mais leur broker OIDC natif et SSO
  inter-apps restent à intégrer; ne pas les considérer comme terminés.

Les apps iOS/macOS et Windows ne sont pas compilées dans cet environnement : les
outils Xcode complets et .NET/WPF ne sont pas disponibles. Aucun binaire de ces
plateformes n’est donc annoncé comme validé.

## Services existants et changements serveur

Le travail est isolé dans `wanet-search/`, `services/platform/oidc.py`, le
dispatch Compte existant, `migrations/012_oidc.sql` et son test. Les scripts DNS,
PKI, Wanet Search web, WanetBot, FreeChat et le domaine `wanetlink.com` ne sont
pas remplacés. L’endpoint `auth.wanet.com` est servi par le service HTTPS Wanet
existant.

Au démarrage, `wanet_web.py` appelle `services.platform.store.initialize()` qui
applique les migrations versionnées. Pour créer une clé RSA OIDC de production
une seule fois, sur l’hôte serveur :

```sh
cd /chemin/vers/WanetLink
./.venv/bin/python scripts/create_oidc_signing_key.py
```

La clé est écrite dans le dossier PKI configuré par Wanet (`0600`) et n’est pas
dans le dépôt. Le service HTTPS doit pouvoir lire cette clé. Pour une autre
destination, définir `WANET_OIDC_KEY=/chemin/protégé/oidc-signing.pem` avant de
lancer le service. Ne pas régénérer ni remplacer la clé sans prévoir la rotation
des clés/JWKS et les jetons déjà émis.

Après sauvegarde standard de la base, lancer les services comme auparavant :

```sh
sudo .venv/bin/python wanet_dns.py
.venv/bin/python wanet_registry.py
sudo .venv/bin/python wanet_web.py
```

La migration `012_oidc.sql` crée le registre clients (`wanet-search.android`,
`wanet-search.ios`, `wanet-search.desktop`, `freechat.web`) et tables OIDC. Le
point de découverte est `https://auth.wanet.com/.well-known/openid-configuration`.
Le serveur doit résoudre `auth.wanet.com` et présenter une chaîne TLS valide de
la CA WanetLink. La clé privée n’est jamais embarquée dans les apps.

## Android

Prérequis : JDK 17, Android SDK 36, appareil Android 8+ et Android System WebView
à jour. Depuis `wanet-search/apps/android` :

```sh
./gradlew --offline assembleDebug testDebugUnitTest
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

APK debug : `apps/android/app/build/outputs/apk/debug/app-debug.apk`. La connexion
Wanet se trouve dans le menu de profil → « Se connecter avec Wanet ». Le flux
utilise l’écran auth Wanet dans le WebView de l’app pour conserver la validation
de la CA privée, un `state`, un `nonce`, PKCE S256, puis valide le JWT RS256 via
JWKS avant de chiffrer les jetons dans Android Keystore. Les comptes et profils
de navigation sont distincts; choisir un compte Wanet ouvre/crée son profil.

Les onglets et l’historique sont restaurés au redémarrage; l’historique est limité
à 500 lignes par profil. Favoris et téléchargements restent locaux. Les onglets
privés ne sont pas restaurés et leurs données WebView sont supprimées à leur
fermeture ou au lancement suivant. La CA embarquée est publique et limitée aux
domaines Wanet; SSL errors sont toujours annulées.

## Apple

Ouvrir `apps/apple/WanetSearch.xcodeproj` avec Xcode 15+ et choisir la cible
`Wanet Search iOS` ou `Wanet Search macOS`. Exemple de build :

```sh
xcodebuild -project apps/apple/WanetSearch.xcodeproj -scheme 'Wanet Search macOS' -configuration Debug build
xcodebuild -project apps/apple/WanetSearch.xcodeproj -scheme 'Wanet Search iOS' -sdk iphonesimulator build
```

Sur macOS 14.2+, les profils persistants WebKit sont isolés par UUID; sur macOS
11.3–14.1, seul le profil Personnel est activé et utilise le magasin persistant
WebKit du système. Les onglets privés utilisent un magasin non persistant. iOS
reste soumis à WebKit dans cette version; voir [limites iOS](docs/IOS_LIMITATIONS.md).

## Windows

Sur Windows 10/11 avec .NET 8 SDK et WebView2 Runtime :

```powershell
cd wanet-search\apps\windows\WanetSearch
dotnet restore
dotnet run
dotnet publish -c Release -r win-x64 --self-contained false
```

Le dossier d’état de chaque profil est sous `%LOCALAPPDATA%\Wanet\Search` et le
WebView2 User Data Folder est distinct par profil. Edge WebView2 utilise la
confiance système Windows; l’installation administrée du certificat public CA
WanetLink sur les postes est nécessaire pour valider `*.wanet.com`. La validation
TLS n’est pas désactivée.

## Tests présents

- Android : tests unitaires de résolution URL et build debug.
- Serveur : test HTTPS local du flux OIDC (login, consentement, PKCE, JWKS/claims,
  userinfo, code à usage unique, rotation et détection de réutilisation refresh).
- Projet Xcode : syntaxe du projet vérifiée avec `plutil`; non compilé sans Xcode.
- Windows : non compilé ici faute de .NET SDK/Windows.

Pour le test HTTPS OIDC, qui ouvre un port loopback :

```sh
./.venv/bin/python -m unittest tests.test_accounts_console.AccountsConsoleTests.test_oidc_authorization_code_pkce_userinfo_and_replay
```

## Documentation complémentaire

- [Architecture](docs/ARCHITECTURE.md)
- [Moteurs et compromis](docs/BROWSER_ENGINE.md)
- [Isolation des profils](docs/PROFILE_ISOLATION.md)
- [Comptes Wanet](docs/WANET_ACCOUNTS.md)
- [SSO OIDC](docs/WANET_SSO.md)
- [PKI Wanet](docs/WANET_PKI.md)
- [Réseau WanetLink](docs/WANET_NETWORK.md)
- [Téléchargements](docs/DOWNLOADS.md)
- [Limites iOS](docs/IOS_LIMITATIONS.md)
- [Spécification visuelle](docs/DESIGN_SPEC.md)
