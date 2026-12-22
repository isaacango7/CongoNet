# Moteurs navigateur et décisions V1

| Plateforme | Moteur livré | Isolation des sites | Limites de cette étape |
|---|---|---|---|
| Android | Android System WebView (Chromium, moteur maintenu par Android) | API WebKit Android `MULTI_PROFILE` si le WebView déployé l’expose; sinon changement de profil désactivé | Version du moteur suit WebView système; extensions et moteur inclus non fournis |
| iOS/iPadOS | WKWebView | `WKWebsiteDataStore(forIdentifier:)` par profil à partir d’iOS 17.2; store non persistant pour privé | WebKit imposé par la cible standard; compilation Xcode non validée dans cet environnement |
| macOS 11.3+ | WKWebView | magasin persistant système pour Personnel; magasin nommé séparé par profil à partir de macOS 14.2; magasin non persistant privé | Profils persistants séparés désactivés sous 14.2 pour ne pas mélanger les cookies |
| Windows | Microsoft Edge WebView2 Runtime | User Data Folder dédié par profil; WebView2 Runtime Evergreen | Dépend du runtime WebView2 installé; build WPF non validé ici |

Nous utilisons les moteurs intégrés aux OS au lieu d’ajouter deux distributions
CEF volumineuses et un cycle de correctifs Chromium parallèle. Les API d’isolation
de données sont explicites : profils WebView Android, stores WebKit Apple et
User Data Folder WebView2. Sur Android où `MULTI_PROFILE` n’est pas supporté, la
création de profils supplémentaires est désactivée plutôt que de présenter une
fausse isolation. WebKit documente les stores identifiés pour les profils; iOS
autorise les moteurs alternatifs uniquement dans des programmes avec entitlements
spécifiques, ce qui ne constitue pas notre cible générale actuelle.

TLS reste strict sur tous les moteurs. Android et Apple connaissent le certificat
public racine WanetLink dans le périmètre de l’app; Windows WebView2 suit la
confiance Windows et requiert que l’administrateur installe la racine publique
WanetLink dans le magasin de certificats du poste. Aucun callback ne contourne
les erreurs de certificat.

| Fonction | Android | Apple | Windows |
|---|---|---|---|
| WebRTC/caméra/micro | moteur WebView; permissions à compléter | capacités WebKit; permissions à compléter | capacité WebView2; permissions à compléter |
| Téléchargement | Android DownloadManager | WKDownload vers espace de l’app / dossier Téléchargements | événement WebView2 vers Downloads |
| Compte OIDC natif | Authorization Code + PKCE opérationnel | client inscrit; intégration broker à faire | client inscrit; intégration WAM/broker à faire |
| Profil invité durable | local | local | local |
| Extensions navigateur | non | non | non |

Références de conception : [AndroidX WebKit multi-profiles](https://developer.android.com/jetpack/androidx/releases/webkit), [WKWebsiteDataStore](https://developer.apple.com/documentation/webkit/wkwebsitedatastore), [WebView2 profils et SSO](https://learn.microsoft.com/en-us/windows/apps/develop/ui/controls/webview2), [API WebView2](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/user-data-folder).
