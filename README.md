# CongoNet

Réseau local autonome : DNS, HTTPS, recherche, comptes, console développeur,
MyTube, le navigateur **CongoSearch**, la messagerie **CongoChat** et l'assistant
**Congo GPT**. Les services fonctionnent sans accès à Internet. Python 3.11+ ; quatre dépendances,
versions fixées dans `requirements.txt`.

## Installer sur une machine (une commande)

```sh
curl -fsSL https://raw.githubusercontent.com/isaacango7/CongoNet/main/install.sh | bash
```

La commande télécharge le projet dans `~/CongoNet`, installe Python s'il manque,
crée l'environnement `.venv`, installe les dépendances et prépare les certificats
dans `~/CongoNetPKI`. macOS et Linux. Autre dossier : préfixer `bash` par
`CONGO_DIR=/chemin`.

**Certificats.** Les applications déjà compilées (CongoChat, CongoSearch) font
confiance à l'autorité de certification du serveur d'origine. Pour qu'elles
fonctionnent avec un nouveau serveur sans aucun réglage, celui-ci reprend les
certificats du serveur d'origine pendant l'installation. Sur le serveur
d'origine, démarré :

```sh
./congo code
```

affiche la commande complète à taper sur la nouvelle machine, de la forme
`curl … | CONGO_PKI_FROM=adresse CONGO_PKI_CODE=XXXXX-XXXXX-XXXXX-XXXXX bash`.
Les deux machines doivent être sur le même réseau : la nouvelle demande les
certificats à l'ancienne, qui les lui remet scellés par le code (AES-256-GCM,
scrypt). Rien ne passe par GitHub ; le code reste dans
`~/CongoNetPKI/code-installation.txt` et ouvre les clés privées du réseau, donc
ne le donner à personne d'autre.

Machines sur des réseaux différents : `.venv/bin/python scripts/pki_bundle.py export`
écrit `~/CongoNet-PKI.enc` ; le copier (clé USB, AirDrop) dans le dossier
personnel de la nouvelle machine, puis y lancer la même commande.

Sans adresse ni code, l'installation crée une nouvelle autorité : les sites
s'ouvrent dans un navigateur ordinaire, mais **CongoChat et CongoSearch
déclarent le réseau « introuvable »**, parce qu'elles ne reconnaissent pas ce
serveur. Le serveur le signale lui-même (`./congo start`, `./congo status`,
`./congo info`, et sur la page d'installation des téléphones).

**Machine déjà installée sans le code.** Les deux machines sur le même Wi-Fi, le
serveur d'origine démarré, et rien à recopier d'un écran à l'autre :

```sh
./congo update        # sur la machine à réparer
./congo certificats   # sur la machine à réparer : elle trouve le serveur d'origine et affiche un numéro
./congo accepter      # sur le serveur d'origine : répondre « oui » si le numéro est le même
```

`./congo certificats` remplace les certificats de la machine par ceux du serveur
d'origine, range les anciens dans `~/CongoNetPKI/ancien-DATE` et redémarre les
services. Si le serveur d'origine n'est pas trouvé tout seul, il demande son
adresse (affichée par `./congo info`). Les applications déjà installées sur les
téléphones fonctionnent ensuite sans être réinstallées.

Rien n'est remis sans le « oui » de l'administrateur du serveur d'origine. La
machine ne s'adresse qu'au serveur que les applications reconnaissent (elle vérifie
son certificat avec l'autorité embarquée dans les applications de `dist/`), la
demande s'efface au bout de dix minutes et sa réponse ne sert qu'une fois. Le
serveur d'origine note chaque demande dans `data/logs/web.log`.

**Avec le code.** Si la demande n'est pas possible (serveur d'origine pas encore
mis à jour), `./congo certificats` demande le code affiché par `./congo code` sur
le serveur d'origine. Le code se tape en majuscules ou en minuscules, avec ou sans tirets ; il ne contient
jamais 0, 1, I, L, O ni U. La commande affiche le code qu'elle a compris et dit ce
qui cloche s'il est mal tapé (caractère manquant, chiffre tapé sans la touche
Majuscule). `./congo code` ne s'utilise que sur le serveur d'origine : sur une
machine que les applications ne reconnaissent pas, il refuse d'afficher un code.

**Sans réseau commun.** Copier le dossier `~/CongoNetPKI` du serveur d'origine sur
une clé USB, puis sur la machine à réparer :

```sh
./congo certificats /chemin/vers/CongoNetPKI
```

Ce dossier contient les clés privées du réseau : l'effacer de la clé USB ensuite.

**Un seul serveur allumé à la fois.** Une application garde le dernier serveur
qu'elle a reconnu tant qu'il répond : pour que les téléphones rejoignent une
autre machine, taper `./congo stop` sur l'ancienne. `./congo status` signale les
autres serveurs CongoNet du réseau et dit si les applications les reconnaissent. Les navigateurs qui avaient accepté l'ancien
certificat doivent installer le nouveau (`http://ADRESSE-DU-SERVEUR/CongoNet-CA.crt`).

## Démarrer

```sh
cd ~/CongoNet
./congo start      # registre, sites HTTPS et DNS
./congo status     # ce qui tourne
./congo info       # adresse du serveur et réglages des appareils
./congo logs       # journaux en direct
./congo stop       # tout arrêter
./congo trust      # macOS : naviguer sur congo.cd depuis le serveur lui-même
./congo chat       # comptes CongoChat : liste, invitation gratuite, code oublié, numéro à libérer
./congo ia         # Congo GPT : installer (moteur et modèle), etat, supprimer, cle (clés de l'API)
./congo code       # code et commandes pour qu'une autre machine reprenne les certificats de ce serveur
./congo certificats  # machine que les applications ne reconnaissent pas : demander ces certificats
./congo accepter   # serveur d'origine : accepter cette demande (« oui » si le numéro est le même)
./congo update     # récupérer la dernière version
```

Sur macOS les ports 443 et 53 s'ouvrent sans mot de passe ; sous Linux `./congo`
demande `sudo`. Le serveur HTTPS abandonne alors les privilèges root pour retrouver
l'utilisateur appelant. Les certificats sont recherchés dans le dossier
`CongoNetPKI` de cet utilisateur. Journaux : `data/logs`.

Lancement manuel, un terminal par service, si besoin de déboguer :

```sh
.venv/bin/python congo_registry.py
sudo .venv/bin/python congo_web.py
sudo .venv/bin/python congo_dns.py
```

Ouvrir :

- https://compte.congo.cd — créer un compte ;
- https://console.congo.cd — se connecter avec ce compte et créer un projet ;
- https://congo.cd — recherche ;
- https://registry.congo.cd — services publiés ;
- https://time.congo.cd — heure locale du réseau.
- https://mytube.congo.cd — vidéos et chaînes MyTube.
- https://congochat.congo.cd — messagerie CongoChat dans le navigateur.

**Téléphones Android, sans aucun réglage.** Sur le téléphone connecté au même Wi-Fi,
ouvrir `http://ADRESSE-DU-SERVEUR` (affichée par `./congo info`) : la page propose
**CongoChat** et **CongoSearch**. Une fois installées, les deux applications trouvent
le serveur seules et embarquent l’autorité CongoNet. Cette page est la seule chose
servie sans chiffrement (port 80, `CONGO_HTTP_PORT=0` pour la fermer) ; l’APK
téléchargée ainsi n’est donc pas protégée contre un appareil malveillant du même
Wi-Fi — sur un réseau qui n’est pas le vôtre, transmettez plutôt le fichier
directement (câble, Bluetooth).

Les autres appareils (ordinateurs, autres
navigateurs) doivent utiliser l’IP LAN du Mac comme serveur DNS et faire confiance
à l’autorité de certification CongoNet. Les certificats existants sont conservés.
Le DNS suit automatiquement les changements d’adresse DHCP de l’interface `en0`
(vérification toutes les 5 secondes; TTL des réponses locales de 5 secondes). Pour
un autre adaptateur, démarrer DNS avec `CONGO_INTERFACE=nom_interface`. Une adresse
fixe peut être imposée avec `CONGO_IP=adresse`.

## Ce qui est utilisable

**Comptes** : inscription, connexion, profil, changement de mot de passe, jusqu’à
10 comptes par appareil et par interface, bascule de compte, déconnexion, liste des
sessions et révocation individuelle/globale, journal de sécurité. Mot de passe
Argon2id, limitation persistante des tentatives, cookies Secure/HttpOnly limités
à chaque hôte, contrôle d’origine et jetons CSRF. Sessions de 7 jours avec expiration
après 24 heures d’inactivité. Changer le mot de passe ferme toutes les sessions.

**Console** : projets personnels ou d’organisation, rôles owner/admin/developer/viewer,
gestion des membres existants, réservation exclusive des domaines, configuration
d’endpoint, vérification de propriété, vérification du manifeste, publication,
dépublication et journaux. Les droits sont contrôlés côté serveur à chaque opération.
Les modifications concurrentes utilisent un numéro de version pour éviter d’écraser
la configuration d’un autre membre.

**Publication** : le domaine HTTPS est routé vers le serveur local du développeur.
La publication actualise le registre et place l’indexation en file persistante.
Le worker retente toutes les 30 secondes si le registre ou le robot échoue.
Dépublier retire immédiatement le domaine de la gateway et des résultats de recherche.
Les projets non publiés sont exclus du registre public.

**MyTube** : connexion avec le compte congolais, création de chaîne, envoi reprenable de
vidéos MP4/MOV/WebM/MKV, conversion locale, puis publication depuis le studio.
La chaîne affiche accueil, vidéos, Shorts, playlists et présentation ; le créateur
peut choisir sa bannière, sa photo de profil et les miniatures des vidéos.
Les vidéos traitées restent privées tant que leur créateur ne les publie pas.
Lecture, recherche, abonnements, commentaires et listes personnelles sont disponibles
sur le réseau local. Les fichiers sont conservés dans `data/mytube` par défaut.
Le serveur Web démarre automatiquement le worker de conversion.

**Identité CongoNet** : chaque compte possède une adresse de la forme
`identifiant@congo.cd`. Les comptes existants gardent leur identifiant et peuvent
se connecter avec leur adresse complète. La création se fait par étapes.

**CongoNet** : le site `congonet.cd` présente le réseau en huit sections et quatre
pages. CongoSearch contient des liens directs vers Compte, Console, MyTube Studio,
Shorts et les pages CongoNet. Le registre reste accessible aux services mais n'est
pas proposé dans les résultats publics.

## Reconstruire l'index avec CongoBot

Une publication depuis CongoNet Console déclenche automatiquement l'indexation.
Pour reconstruire l'index manuellement, laissez le registre et le serveur Web actifs,
puis lancez dans un quatrième terminal :

```sh
.venv/bin/python congobot.py
```

## Essayer une publication complète

1. Créer un compte sur `compte.congo.cd`.
2. Ouvrir la console, suivre « Se connecter avec un compte congolais », puis autoriser la connexion.
3. Créer un projet et réserver son domaine.
4. Dans le projet, ouvrir « Essayer avec un site local de démonstration » et lancer
   la commande affichée dans un autre terminal :

   ```sh
   .venv/bin/python scripts/demo_project.py --project IDENTIFIANT_DU_PROJET --port 9000
   ```

5. Enregistrer `http://127.0.0.1:9000` comme endpoint.
6. Cliquer sur Vérifier puis Publier. Ouvrir l’adresse HTTPS du projet.
7. Laisser le registre et le serveur de démonstration actifs pour l’indexation.

Pour une vraie application, servir les fichiers de preuve et de manifeste indiqués
par la console. Le serveur doit être contrôlé par le développeur : publier un endpoint
qui ne présente pas la preuve correcte est refusé.

## Configuration

| Variable | Valeur par défaut | Usage |
| --- | --- | --- |
| `CONGO_PKI` | `~/CongoNetPKI` de l’utilisateur appelant | Certificats existants |
| `CONGO_DIST` | `dist/` | Dossier des applications distribuées, pour vérifier qu'elles reconnaissent ce serveur |
| `CONGO_WEB_PORT` | `443` | HTTPS public et port utilisé par le robot |
| `CONGO_HTTP_PORT` | `80` | Page d’installation des applications en HTTP simple ; `0` pour la désactiver |
| `CONGO_DISCOVERY_PORT` | `24300` | Port UDP par lequel les applications Android trouvent le serveur |
| `CONGOCHAT_COUNTRY` | `243` | Indicatif appliqué aux numéros CongoChat saisis sans indicatif |
| `CONGO_IA_PORT` | `8640` | Port local du moteur de Congo GPT (jamais ouvert au réseau) |
| `CONGO_IA_THREADS` | un par cœur physique, 8 au plus | Fils de calcul du moteur |
| `CONGO_IA_SLOTS` | `1`, ou `2` à partir de 4 cœurs | Réponses calculées en même temps ; les suivantes attendent leur tour |
| `CONGO_IA_CTX` | `4096` | Mémoire de travail par discussion, en jetons |
| `CONGO_REGISTRY_PORT` | `8443` | Registre ; fournir aussi au Web et au robot si modifié |
| `CONGO_INDEX_PATH` | `data/sites.json` | Index partagé Web/robot/worker ; chemin alternatif pour tests |
| `CONGO_DNS_PORT` | `53` | DNS UDP |
| `CONGO_IP` | DNS : IP `en0` ; robot : `127.0.0.1` | Adresse LAN annoncée / serveur à crawler |
| `CONGO_INTERFACE` | `en0` | Interface macOS suivie pour l’adresse DHCP du DNS |
| `CONGO_UPSTREAM_NETWORKS` | `127.0.0.1/32` | CIDR IPv4 autorisés pour les endpoints, séparés par des virgules |
| `MYTUBE_MEDIA_DIR` | `data/mytube` | Stockage des vidéos et miniatures |
| `MYTUBE_USER_QUOTA` | `10 Gio` | Quota par créateur, en octets |
| `MYTUBE_MAX_UPLOAD` | `2 Gio` | Taille maximale d’un fichier, en octets |
| `MYTUBE_FFMPEG` | binaire fourni par `imageio-ffmpeg` | Encodeur local alternatif |

Par défaut, seuls les projets hébergés sur le Mac peuvent être publiés. Pour autoriser
un serveur développeur du LAN, préciser son IP ou un réseau contrôlé :

```sh
sudo env CONGO_UPSTREAM_NETWORKS=127.0.0.1/32,192.168.1.42/32 .venv/bin/python congo_web.py
```

Remplacer l’adresse par celle du serveur voulu. Les endpoints doivent utiliser
`http://IP:port`, avec un port ≥ 1024 hors ports CongoNet. Aucune résolution DNS amont
ni redirection n’est suivie pendant la vérification. L’accès public est HTTPS ;
le lien gateway → serveur développeur est HTTP sur le réseau explicitement autorisé.

## Données, migrations et sauvegardes

Le prototype utilise SQLite en mode WAL dans `data/registry.db`. Comptes, sessions,
organisations, projets, domaines, file d’indexation et données MyTube partagent cette base afin de
permettre des opérations atomiques. Les migrations versionnées du dossier `migrations/` s’appliquent au lancement
et conservent le registre.
Une sauvegarde cohérente précède la migration, puis le worker sauvegarde au démarrage
et toutes les 24 heures. Les instantanés sont dans `data/backups`, avec l’index JSON.

```sh
.venv/bin/python scripts/backup.py
# Ou copier un instantané directement sur un autre disque local :
.venv/bin/python scripts/backup.py /chemin/du/disque/sauvegardes
```

Ces fichiers contiennent des données de comptes : conserver leur accès restreint.
Les vidéos et miniatures MyTube dans `MYTUBE_MEDIA_DIR` ne sont pas incluses dans
ces instantanés ; les sauvegarder séparément avec la base pour pouvoir les restaurer.
Les copies sur le même disque ne protègent pas contre sa panne. La PKI n’est jamais
incluse dans ces exports ; elle requiert une sauvegarde séparée et protégée.
Voir [exploitation et restauration](docs/comptes-console.md).

## Vérifier

```sh
.venv/bin/python -m unittest discover -s tests -v
node tests/browser_flow.mjs
node tests/mytube_browser_flow.mjs
```

Les tests utilisent des bases temporaires et des ports libres, avec les certificats
locaux. Le test navigateur utilise Chrome macOS avec un profil temporaire et Node 24,
sans package npm ni accès à vos sessions Chrome. Aucun serveur de test ne reste lancé.

## Installation hors ligne

`install.sh` télécharge les dépendances une seule fois. Ensuite, aucun package,
CDN, police, API ou service cloud n'est téléchargé à l'exécution. Pour une machine
sans Internet, télécharger les wheels adaptés à la machine cible puis installer avec
`pip install --no-index --find-links=CHEMIN -r requirements.txt`.

Congo GPT est le plus gros téléchargement (environ 420 Mo : moteur et modèle). Pour
installer sans lui : `CONGO_SANS_IA=1` devant la commande d'installation ; il s'ajoute
plus tard avec `./congo ia installer`. Sur une machine sans Internet, copier le dossier
`ia/` d'une machine de même système et de même processeur.

## Limites actuelles

La connexion compte → console est une intégration réservée aux deux services CongoNet,
avec code à usage unique, état de navigateur et preuve du vérificateur. Ce n’est pas
encore un fournisseur OAuth/OIDC destiné aux applications tierces. La bascule de
compte est propre à chaque interface ; utiliser « Changer de compte » dans la console
pour choisir un autre compte. Elle n’isole pas les cookies de tout le navigateur.

Pas encore de MFA, récupération autonome de mot de passe, transfert de propriétaire,
hébergement de code ni navigateur natif. Un opérateur local peut réinitialiser un
compte avec le script documenté. La gateway HTTP couvre GET/HEAD/POST/PUT/PATCH/DELETE/OPTIONS,
avec corps de requête limité à 2 Mio et réponse à 8 Mio ; pas de WebSocket ni streaming
pour ces sites hébergés (Congo GPT, service du réseau, répond lui en flux).
Le contrôle CongoNet Ready porte sur la preuve, le manifeste et les ressources HTML directes
de l’accueil, pas sur toutes les dépendances JavaScript/CSS transitives.
Les services Chat et Files sont encore des présentations. Le PDF reste la feuille
de route globale ; cette livraison rend opérationnels les comptes, MyTube et le parcours
principal de publication de la console.

## CongoChat

Messagerie du réseau : discussions, groupes, appels audio et vidéo, statuts et fil.
La même interface sert le navigateur, Android et Mac. Un compte = un numéro de
téléphone, vérifié sur la carte SIM par l’application Android (un SMS) ou attesté par
un code d’invitation gratuit (`./congo chat inviter NUMÉRO`), et un code secret à
6 chiffres ; `./congo chat` administre les comptes.

- Navigateur : https://congochat.congo.cd
- Android 9+ : [dist/CongoChat.apk](dist/CongoChat.apk)
- Mac (macOS 12+) : [dist/CongoChat-mac.zip](dist/CongoChat-mac.zip)
- Page d'installation pour les appareils du réseau : https://congochat.congo.cd/download

Fonctionnalités, fonctionnement et limites : [guide CongoChat](docs/congochat.md).
Le service est intégré à `congo_web.py` ; aucun serveur supplémentaire à lancer.
Sources : `sites/chat` (interface), `services/congochat` (serveur),
`mobile/congochat` (Android), `desktop/congochat-mac` (macOS).

## Congo GPT

Assistant du réseau, sur le modèle des assistants de discussion connus : on pose une
question, la réponse s'écrit mot à mot. Il tourne entièrement sur le serveur, sans
Internet, avec un petit modèle de langue (Qwen3 0.6B) choisi pour une machine de 8 Go.

- Navigateur : https://gpt.congo.cd
- Android 9+ : [dist/CongoGPT.apk](dist/CongoGPT.apk)
- Développeurs : API compatible OpenAI sur `https://gpt.congo.cd/v1`, guide et essai
  en direct sur https://gpt.congo.cd/developpeurs. Une clé se crée dans la console
  (onglet « API Congo GPT ») ou avec `./congo ia cle creer "Nom"`.

`install.sh` installe le moteur et le modèle (environ 420 Mo) ; sur une machine déjà
installée : `./congo update`, puis `./congo ia installer` et `./congo restart`.
Fonctions, réglages, mesures et limites : [guide Congo GPT](docs/congogpt.md).
Sources : `sites/gpt` (interface), `services/congogpt` (serveur), `congo_ia.py` et
`scripts/ia_setup.py` (moteur), `mobile/congogpt` (Android).

## Navigateur CongoSearch

Navigateur Android du réseau : [dist/CongoSearch.apk](dist/CongoSearch.apk)
(Android 9+). Il ouvre les sites CongoNet sans réglage DNS, reconnaît les
certificats CongoNet et navigue aussi sur Internet quand le téléphone y a accès.
Fonctions, fonctionnement et limites : [guide CongoSearch](docs/congosearch-android.md).
Sources : `mobile/congosearch` ; la recherche de serveur est partagée avec CongoChat
(`mobile/common`).

Le dossier `congosearch/` garde les sources des anciennes versions macOS et Windows ;
elles ne sont pas recompilées pour les nouveaux noms.

## Recompiler les applications

Les outils de compilation ne sont pas fournis.

- **CongoChat Android** : `sh scripts/build_congochat.sh` (sans Gradle). Il faut un
  JDK et les « build-tools » + `android.jar` du SDK Android ; les chemins se règlent
  par variables d'environnement, décrites en tête du script.
- **CongoChat Mac** : `sh desktop/congochat-mac/build.sh` (outils en ligne de
  commande Xcode).
- **CongoSearch Android** : `sh scripts/build_congosearch.sh`, mêmes outils que
  CongoChat Android.
- **Congo GPT Android** : `sh scripts/build_congogpt.sh`, mêmes outils.

Les APK sont signées avec la clé `~/.android/debug.keystore` : la conserver pour
que les mises à jour s'installent par-dessus les versions existantes.
