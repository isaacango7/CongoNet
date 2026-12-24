# CongoSearch 0.1.0

Application navigateur de l’écosystème CongoNet. Le domaine de recherche reste
`congo.cd`; le site officiel du projet demeure `congonet.cd`. Le navigateur
utilise les DNS du réseau auquel l’appareil est connecté et n’ajoute aucun
contournement DNS.

## État des applications

- **Android** : application Kotlin/Compose compilable, WebView Chromium système,
  onglets persistants, navigation privée, profils WebView distincts lorsque le
  WebView installé expose `MULTI_PROFILE`, historique et favoris locaux par
  profil, téléchargements natifs Android, CA CongoNet embarquée pour les domaines
  CongoNet, connexion OIDC Authorization Code + PKCE et coffre Android Keystore.
- **iOS/iPadOS et macOS 11.3+** : applications SwiftUI/WKWebView dans le projet Xcode.
  Onglets, navigation privée, historique/favoris locaux, téléchargements WebKit,
  et validation TLS avec la CA publique CongoNet. La cible minimale est iOS
  17.2 / macOS 11.3. Sur macOS 11.3 à 14.1, le profil principal conserve ses cookies
  dans le magasin WebKit persistant système; les profils persistants séparés ne
  sont proposés qu’à partir de macOS 14.2. Le build attend Xcode complet.
- **Windows** : application WPF/WebView2 avec dossiers de données séparés par
  profil, onglets, historique, favoris et téléchargement vers le dossier Windows
  Downloads. La compilation et le lancement exigent Windows et le runtime
  Evergreen WebView2.
- **Identité serveur** : `auth.congo.cd` publie OIDC Discovery, JWKS,
  Authorization Code + PKCE, consentement, userinfo, révocation et rotation des
  refresh tokens. L’application Android l’utilise directement. Les apps Apple et
  Windows disposent de leur shell navigateur mais leur broker OIDC natif et SSO
  inter-apps restent à intégrer; ne pas les considérer comme terminés.

Les apps iOS/macOS et Windows ne sont pas compilées dans cet environnement : les
outils Xcode complets et .NET/WPF ne sont pas disponibles. Aucun binaire de ces
plateformes n’est donc annoncé comme validé.

## Services existants et changements serveur

Le travail est isolé dans `congosearch/`, `services/platform/oidc.py`, le
dispatch Compte existant, `migrations/012_oidc.sql` et son test. Les scripts DNS,
PKI, CongoSearch web, CongoBot, CongoChat et le domaine `congonet.cd` ne sont
pas remplacés. L’endpoint `auth.congo.cd` est servi par le service HTTPS CongoNet
existant.

Au démarrage, `congo_web.py` appelle `services.platform.store.initialize()` qui
applique les migrations versionnées. Pour créer une clé RSA OIDC de production
une seule fois, sur l’hôte serveur :

```sh
cd /chemin/vers/CongoNet
./.venv/bin/python scripts/create_oidc_signing_key.py
```

La clé est écrite dans le dossier PKI configuré par CongoNet (`0600`) et n’est pas
dans le dépôt. Le service HTTPS doit pouvoir lire cette clé. Pour une autre
destination, définir `CONGO_OIDC_KEY=/chemin/protégé/oidc-signing.pem` avant de
lancer le service. Ne pas régénérer ni remplacer la clé sans prévoir la rotation
des clés/JWKS et les jetons déjà émis.

Après sauvegarde standard de la base, lancer les services comme auparavant :

```sh
sudo .venv/bin/python congo_dns.py
.venv/bin/python congo_registry.py
sudo .venv/bin/python congo_web.py
```

La migration `012_oidc.sql` crée le registre clients (`congosearch.android`,
`congosearch.ios`, `congosearch.desktop`, `congochat.web`) et tables OIDC. Le
point de découverte est `https://auth.congo.cd/.well-known/openid-configuration`.
Le serveur doit résoudre `auth.congo.cd` et présenter une chaîne TLS valide de
la CA CongoNet. La clé privée n’est jamais embarquée dans les apps.

## Android

Prérequis : JDK 17, Android SDK 36, appareil Android 8+ et Android System WebView
à jour. Depuis `congosearch/apps/android` :

```sh
./gradlew --offline assembleDebug testDebugUnitTest
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

APK debug : `apps/android/app/build/outputs/apk/debug/app-debug.apk`. La connexion
CongoNet se trouve dans le menu de profil → « Se connecter avec un compte congolais ». Le flux
utilise l’écran auth CongoNet dans le WebView de l’app pour conserver la validation
de la CA privée, un `state`, un `nonce`, PKCE S256, puis valide le JWT RS256 via
JWKS avant de chiffrer les jetons dans Android Keystore. Les comptes et profils
de navigation sont distincts; choisir un compte congolais ouvre/crée son profil.

Les onglets et l’historique sont restaurés au redémarrage; l’historique est limité
à 500 lignes par profil. Favoris et téléchargements restent locaux. Les onglets
privés ne sont pas restaurés et leurs données WebView sont supprimées à leur
fermeture ou au lancement suivant. La CA embarquée est publique et limitée aux
domaines CongoNet; SSL errors sont toujours annulées.

## Apple

Ouvrir `apps/apple/CongoSearch.xcodeproj` avec Xcode 15+ et choisir la cible
`CongoSearch iOS` ou `CongoSearch macOS`. Exemple de build :

```sh
xcodebuild -project apps/apple/CongoSearch.xcodeproj -scheme 'CongoSearch macOS' -configuration Debug build
xcodebuild -project apps/apple/CongoSearch.xcodeproj -scheme 'CongoSearch iOS' -sdk iphonesimulator build
```

Sur macOS 14.2+, les profils persistants WebKit sont isolés par UUID; sur macOS
11.3–14.1, seul le profil Personnel est activé et utilise le magasin persistant
WebKit du système. Les onglets privés utilisent un magasin non persistant. iOS
reste soumis à WebKit dans cette version; voir [limites iOS](docs/IOS_LIMITATIONS.md).

## Windows

Sur Windows 10/11 avec .NET 8 SDK et WebView2 Runtime :

```powershell
cd congosearch\apps\windows\CongoSearch
dotnet restore
dotnet run
dotnet publish -c Release -r win-x64 --self-contained false
```

Le dossier d’état de chaque profil est sous `%LOCALAPPDATA%\CongoNet\Search` et le
WebView2 User Data Folder est distinct par profil. Edge WebView2 utilise la
confiance système Windows; l’installation administrée du certificat public CA
CongoNet sur les postes est nécessaire pour valider `*.congo.cd`. La validation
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
- [Comptes Congolais](docs/CONGO_ACCOUNTS.md)
- [SSO OIDC](docs/CONGO_SSO.md)
- [PKI CongoNet](docs/CONGO_PKI.md)
- [Réseau CongoNet](docs/CONGO_NETWORK.md)
- [Téléchargements](docs/DOWNLOADS.md)
- [Limites iOS](docs/IOS_LIMITATIONS.md)
- [Spécification visuelle](docs/DESIGN_SPEC.md)
