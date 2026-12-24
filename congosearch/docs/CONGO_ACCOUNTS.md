# Comptes Congolais dans CongoSearch

Android permet d’ajouter et garder jusqu’à dix comptes retournés par OIDC. La
liste d’identités et les access/refresh tokens sont chiffrés via une clé AES-GCM
non exportable d’Android Keystore. Un compte peut être choisi dans le menu de
profil et ouvre un profil WebView stable isolé. Les mots de passe ne sont ni
stockés ni écrits dans les logs.

Les comptes congolais côté serveur restent soumis à leurs sessions Compte et à leur
révocation. La V1 Android n’a pas encore d’écran de révocation/gestion des comptes
locaux. Les apps Apple et Windows n’ont pas encore de stockage Keychain/DPAPI pour
OIDC, même si leurs profils navigateur locaux existent.

Les cookies navigateur restent dans le profil du moteur. Ils ne sont pas copiés
vers CongoChat ni une autre application. La connexion à une app tierce doit passer
par le serveur OIDC et son écran de consentement.
