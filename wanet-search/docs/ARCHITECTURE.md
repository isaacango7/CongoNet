# Architecture Wanet Search

## Modules actuels

```text
wanet-search/
  apps/android/                 Kotlin / Compose / Android WebView
  apps/apple/                    SwiftUI / WKWebView, cibles iOS + macOS
  apps/windows/WanetSearch/      WPF / Microsoft Edge WebView2
  core/contracts/                résolution de navigation partagée Android
  assets/                        logo local
  docs/                          choix moteurs, design, sécurité et limites
services/platform/oidc.py        fournisseur OIDC hébergé avec Compte Wanet
migrations/012_oidc.sql          clients et données de consentement/tokens
```

Les shells natifs partagent le contrat de navigation et les règles de sécurité,
pas les widgets graphiques ni les cookies. Toute donnée reçue d’une page Web
reste non fiable et ne reçoit aucun privilège applicatif.

## Flux de navigation

Android utilise `BrowserNavigationService`; les clients Apple/Windows classent
les domaines et les requêtes dans leur shell. Les recherches par défaut pointent
vers `https://wanet.com/search?q=...`. La résolution de domaine est fournie par
le système et DHCP/DNS WanetLink. Aucun remplacement arbitraire de DNS n’est fait.

## Persistance et isolation

- Android : SQLite par profil pour onglets, historique, favoris et catalogue de
  téléchargements; profils Chromium AndroidX pour cookies et stockage Web.
- Apple : `WKWebsiteDataStore` par UUID de profil; privé non persistant.
- Windows : WebView2 User Data Folder dédié par profil; métadonnées JSON locales.
- Android OIDC : tokens chiffrés AES-GCM avec clé non exportable Android Keystore.
- aucun token ou mot de passe en SQLite/JSON clair; aucun cookie partagé entre apps.

## OIDC

`auth.wanet.com` implémente OIDC Authorization Code + PKCE, consentement, JWT
RS256 et refresh rotation. Android termine le parcours. Les apps Apple/Windows
ont un client serveur inscrit mais leur broker système reste à développer. Le
SSO de navigateur d’une app tierce demande une intégration avec le mécanisme de
compte de chaque OS; des cookies copiés entre apps sont interdits.

## État du jalon

1. Architecture, design tokens et choix des moteurs : créés.
2. Navigation Android : compilée et tests unitaires verts.
3. Onglets Android, profils, favoris, historique, téléchargements : implémentés.
4. OIDC serveur et client Android : test HTTPS local réussi.
5. Shells iOS/macOS/Windows : code natif et projets ajoutés; non compilés ici car
   Xcode complet et SDK Windows manquent.
6. Distribution signée, WebRTC/permissions complètes, SSO broker Apple/Windows,
   tests sur appareils, gestionnaire téléchargements complet : reste à valider.
