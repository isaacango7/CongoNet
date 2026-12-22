# Limites iOS/iPadOS

La cible V1 utilise WKWebView, le moteur WebKit fourni par Apple. Apple propose
des moteurs alternatifs seulement sous des entitlements/programmes définis et
des critères régionaux; l’app ne prétend donc pas être Chromium sur iPhone/iPad.

Le projet utilise des `WKWebsiteDataStore` identifiés pour séparer les données
des profils persistants (iOS 17.2+). Le privé utilise un store non persistant.
Si la création d’un store identifié échoue, l’app bascule sur un store non
persistant pour empêcher tout mélange de cookies; la persistance de ce profil
est alors temporairement perdue.

Les téléchargements WKWebView sont dirigés vers l’espace de l’application; sur
iOS, le partage/export du fichier utilise les mécanismes de fichiers iOS et
n’est pas identique au dossier Downloads desktop. Le SSO OIDC avec Keychain,
retour de deep link et authentification partagée entre applications n’est pas
encore raccordé à cette app Apple.

Sources Apple : [WKWebsiteDataStore et profils](https://developer.apple.com/documentation/webkit/wkwebsitedatastore), [moteurs alternatifs](https://developer.apple.com/support/alternative-browser-engines/), [BrowserEngineKit](https://developer.apple.com/documentation/browserenginekit).
