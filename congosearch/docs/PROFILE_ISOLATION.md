# Isolation des profils

| Plateforme | Mécanisme | Données locales | Mode privé |
|---|---|---|---|
| Android | WebView `Profile` nommée par profil, partagée entre ses onglets | SQLite par profil : tabs, history (500 max), bookmarks, downloads | store temporaire supprimé à fermeture ou prochain lancement |
| iOS/iPadOS | `WKWebsiteDataStore` nommé par UUID | `UserDefaults` séparé par nom pour onglets/historique/favoris | store WebKit non persistant; onglet privé non restauré |
| macOS | `WKWebsiteDataStore` nommé par UUID | même format local séparé | store WebKit non persistant |
| Windows | chemin WebView2 User Data Folder calculé par SHA-256 du profil | JSON local par profil pour historique/favoris, WebView2 pour cookies et stockage | dossier temporaire unique prévu par onglet |

Un compte congolais Android conduit à un profil navigateur stable calculé à partir
du subject OIDC; ses jetons sont chiffrés dans Keystore. Le compte et le profil
ne sont pas les mêmes objets : retirer un compte n’efface pas les cookies sans
confirmation utilisateur. Android respecte `MULTI_PROFILE`; si cette capacité
manque dans Android System WebView, les options de création de profils sont
désactivées pour éviter de mélanger les sessions.

La navigation privée ne persiste ni URL/onglet dans l’historique ni tab de reprise.
Les cookies sont dans un WebView profile non persistant / dossier temporaire. Les
téléchargements privés sont désactivés Android et Windows. Le nettoyage au crash
est best-effort (au prochain lancement Android; au prochain lancement Windows à
compléter).

Cette livraison ne synchronise aucun cookie entre apps. Elle ne synchronise pas
encore les données de profils entre appareils. Les données de favoris/historique
Apple restent dans les préférences locales; ne pas utiliser cette première
version pour des profils multi-utilisateurs partagés sur un même compte OS.
