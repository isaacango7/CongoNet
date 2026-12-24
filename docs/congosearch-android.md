# CongoSearch pour Android

CongoSearch est le navigateur web du réseau CongoNet. Le moteur de rendu est le
composant « Android System WebView » du téléphone (Chromium) ; toute l'interface
est native, écrite en Java, sans AndroidX (sauf `androidx.webkit`), ni Kotlin, ni
Gradle.

- Identifiant : `cd.congo.search` — Android 9 (API 28) et plus, cible API 35.
- Sources : `mobile/congosearch/app/src/main/` ; code partagé avec CongoChat :
  `mobile/common/src/cd/congo/net/` ; bibliothèques : `mobile/libs/*.jar`.
- Confiance TLS : autorités du téléphone pour tout Internet ; l'autorité CongoNet
  embarquée (`res/raw/congonet_ca.crt`) n'est reconnue **que** pour `congo.cd`,
  `congonet.cd` et leurs sous-domaines (`res/xml/network_security_config.xml`) : elle
  ne peut pas servir à imiter un autre site. Les pages http s'ouvrent et sont
  signalées « Non sécurisé ».
- Sites CongoNet (`congo.cd`, `*.congo.cd`, `congonet.cd`, `*.congonet.cd`) : ouverts
  sans aucun réglage DNS sur le téléphone, par le relais de `cd.congo.net.CongoNet`.

## Construire

```sh
sh scripts/build_congosearch.sh
```

Le script copie `~/CongoNetPKI/congonet-ca.crt` dans l'application, compile les
sources du navigateur avec `mobile/common/src` et les jars de `mobile/libs`
(aapt2 → javac → D8), aligne, signe, vérifie, puis écrit `dist/CongoSearch.apk`,
`dist/CongoSearch.apk.sha256` et `dist/CongoSearch.version`. Les fichiers
intermédiaires vont dans `dist/.congosearch-build/`. Les chemins et la signature
se surchargent par variables d'environnement (`ANDROID_BUILD_TOOLS`, `ANDROID_JAR`,
`JAVA_HOME`, `CONGO_PKI`, `CONGOSEARCH_KEYSTORE`…, voir l'en-tête du script).
`CONGOSEARCH_DEBUG=1` produit un APK débogable (`chrome://inspect`, `run-as`) :
à ne jamais diffuser.

L'APK est signé avec la clé de développement (`~/.android/debug.keystore`). Une
mise à jour doit être signée avec la même clé, sinon Android la refuse.

Les icônes de l'interface (`res/drawable/ic_*.xml`) sont produites par
`python3 mobile/congosearch/outils/icones.py` ; à relancer seulement si on ajoute
une icône.

## Fonctions

- Page d'accueil : recherche, raccourcis vers les services CongoNet, sites les plus
  visités, état du réseau CongoNet.
- Barre d'adresse en bas de l'écran : un mot lance une recherche
  (`https://congo.cd/search?q=…` par défaut ; DuckDuckGo, Google ou Bing au choix
  dans les paramètres), une adresse s'ouvre (https d'abord, http si le site n'a pas
  de https). Suggestions tirées de l'historique et des favoris.
- Onglets avec aperçus, navigation privée, favoris, historique (recherche,
  effacement par période), téléchargements, recherche dans la page, version
  ordinateur, partage, impression, raccourci sur l'écran d'accueil du téléphone.
- Cadenas, mention « Non sécurisé », fiche du site (certificat, autorisations,
  bloqueur), écran d'avertissement pour un certificat non reconnu.
- Bloqueur de publicités et de traqueurs (liste de domaines embarquée,
  `res/raw/bloqueurs.txt`), désactivable globalement ou site par site, avec le
  nombre d'éléments bloqués sur la page.
- Autorisations caméra, micro et position demandées site par site ; fenêtres
  JavaScript ; envoi de fichiers ; vidéo en plein écran ; liens `tel:`, `mailto:`,
  `intent:` ; ouverture des liens des autres applications (navigateur par défaut).
- Thème clair ou sombre (celui du téléphone, ou choisi), taille du texte, cookies
  tiers bloqués, « Effacer les données de navigation », reprise des onglets après
  l'arrêt de l'application.

## Architecture

Une seule activité, `MainActivity`, construit toute l'interface en code (pas de
fichiers de mise en page) à partir de la palette de `Ui`. Les menus sont des
feuilles qui montent du bas (`Sheet`) et les listes des panneaux plein écran
(`Panel`), tous affichés dans l'activité.

| Fichier | Rôle |
| --- | --- |
| `App` | Démarrage : réseau CongoNet, dossier de données séparé du processus privé |
| `MainActivity` | Barre du bas, onglets, barre d'adresse, recherche dans la page, liens entrants, plein écran, bouton Retour |
| `PrivateActivity` | La même activité dans le processus `:prive` (navigation privée) |
| `Tab`, `BrowserWebView` | Un onglet : WebView, état de chargement, sécurité, erreurs, repli https → http, fenêtres JavaScript, téléchargements `blob:` |
| `Session` | Sauvegarde et reprise des onglets (`files/session/`) |
| `HomeView`, `ErrorView`, `Suggestions`, `TabSwitcher` | Page d'accueil, écrans d'erreur, suggestions, grille des onglets |
| `Menus`, `Sheet`, `Panel`, `Overlay` | Menu principal, menus contextuels, fiche du site, certificat, dialogues |
| `ListPanels`, `SettingsPanel` | Favoris, historique, téléchargements ; paramètres et effacement des données |
| `SitePermissions` | Caméra, micro, position : demande par site, puis permission Android |
| `Store` | Base SQLite `congosearch.db` : historique, favoris, téléchargements, réglages, autorisations |
| `Downloads`, `DownloadService`, `LocalFiles` | Téléchargements faits par l'application elle-même (service au premier plan), rangés dans « Téléchargements » |
| `AdBlocker`, `Favicons`, `Urls`, `PullRefreshLayout` | Bloqueur, icônes des sites, lecture des adresses, « tirer pour actualiser » |
| `Reseau` | Passerelle vers `cd.congo.net.CongoNet` (`mobile/common`) |

Points à connaître :

- **Réseau CongoNet.** `CongoNet` trouve le serveur sur le réseau local et ouvre un
  relais sur `127.0.0.1` ; toutes les WebView y passent (`routeWebViews`). Les sites
  CongoNet partent vers le serveur, le reste vers Internet. Le chiffrement reste de
  bout en bout : c'est la WebView qui vérifie le certificat. Les téléchargements
  passent par le même relais (`CongoNet.proxy()`). Paramètres → « Serveur CongoNet »
  montre l'état et permet de saisir une adresse à la main.
- **Navigation privée.** Elle tourne dans un processus séparé (`:prive`) dont la
  WebView a son propre dossier de données, effacé au démarrage de ce processus et à
  la fermeture du dernier onglet privé. Rien n'y est écrit dans l'historique ni
  dans la session.
- **Onglets.** Cinq pages au plus restent en mémoire ; les autres sont endormies
  (leur historique est conservé) et rechargées quand on y revient.
- **Erreurs.** Les échecs de chargement et les certificats non reconnus ont un
  écran natif ; « Continuer » sur un certificat refusé ne vaut que pour le site et
  jusqu'à l'arrêt de l'application.

## Limites connues

- Le moteur est celui du téléphone : pages et fonctions dépendent de la version
  d'« Android System WebView ». Il faut la version 72 ou plus pour le relais
  CongoNet.
- Pas d'extensions, pas de synchronisation entre appareils, pas de gestionnaire de
  mots de passe, pas de traduction ni de mode lecture, pas de notifications web.
- Le bloqueur ne fait que refuser des domaines connus ; il ne masque pas les
  emplacements vides et ne voit pas les publicités servies par le site lui-même.
- Un téléchargement interrompu repart du début (« Réessayer »), sans reprise.
- La fiche du certificat montre ce que la WebView en donne (titulaire, émetteur,
  dates), pas la chaîne complète.
- L'APK est signé avec la clé de développement.

## État des essais (version 1.0.0)

Vus fonctionner sur un émulateur Android 11 (WebView 83) :

- page d'accueil, pastille « Réseau CongoNet connecté », raccourcis des services ;
- recherche tapée dans la barre d'adresse ouvrant `https://congo.cd/search?q=…` par
  le relais, avec cadenas, sans réglage DNS ; suggestions ;
- site Internet en https avec cadenas ; écran « Site introuvable » ;
- **certificats** : `congo.cd` s'ouvre avec le cadenas ; un faux site signé par
  l'autorité CongoNet pour un nom hors CongoNet est refusé (« Votre connexion n'est
  pas privée ») ;
- page en http signalée « Non sécurisé » ; téléchargement d'un APK depuis cette page,
  rangé dans « Téléchargements » et listé dans le panneau du même nom ;
- lien reçu d'une autre application (nouvel onglet), grille des onglets et
  fermeture d'un onglet, menu principal, ajout et liste des favoris, historique,
  reprise des onglets au redémarrage ;
- ouverture de la navigation privée et de l'écran des paramètres.

Écrits mais pas encore essayés sur un appareil : effacement réel des données à la
fermeture de la navigation privée, réglages un par un (thème sombre, taille du
texte, moteur, effacement des données, serveur CongoNet), fiche du site et
certificat, « Continuer malgré tout », recherche dans la page, version ordinateur,
partage, impression, menu de l'appui long, envoi de fichiers, plein écran,
autorisations caméra/micro/position, fenêtres JavaScript, liens
`tel:`/`mailto:`/`intent:`, navigateur par défaut, compteur du bloqueur, « tirer
pour actualiser », installation d'un APK depuis la liste des téléchargements.
Aucun essai sur un vrai téléphone.
