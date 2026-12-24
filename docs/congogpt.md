# Congo GPT

Congo GPT est l'assistant du réseau : on écrit une question, la réponse s'écrit mot
à mot. Tout se passe sur le serveur CongoNet, sans Internet et sans compte.

- Navigateur : `https://gpt.congo.cd` (`ia.congo.cd` et `congogpt.congo.cd` y renvoient).
- Android 9 et plus : `dist/CongoGPT.apk`, aussi proposée sur la page
  d'installation `http://ADRESSE-DU-SERVEUR`.

## Installer et démarrer

`install.sh` installe Congo GPT avec le reste (`CONGO_SANS_IA=1` devant la commande
pour s'en passer). Sur une machine où CongoNet est déjà installé :

```sh
./congo update
./congo ia installer   # moteur et modèle : environ 420 Mo, une seule fois
./congo restart
```

```sh
./congo ia etat        # ce qui est installé
./congo ia supprimer   # retire le moteur et le modèle (le site reste, il dit qu'il est arrêté)
./congo logs ia        # journal du moteur
```

`./congo start` lance le moteur avec les autres services ; `./congo status` dit s'il
tourne. Sans moteur, le site s'affiche et explique comment l'installer.

Ce que fait `./congo ia installer` :

- **Modèle** : `Qwen3-0.6B-Q4_K_M.gguf` (397 Mo, licence Apache 2.0), téléchargé une
  fois, avec reprise si la connexion coupe, puis vérifié par son empreinte SHA-256.
- **Moteur** : llama.cpp (licence MIT), version figée. Binaire prêt à l'emploi pour
  macOS Apple Silicon et Linux (x64, arm64), vérifié par son empreinte. Sur un Mac
  Intel, il est compilé sur place (20 à 30 minutes sur deux cœurs ; il faut
  les outils de ligne de commande d'Apple : `xcode-select --install`).
- Tout va dans le dossier `ia/`, jamais envoyé sur GitHub.

Après l'installation, plus rien n'est téléchargé : Congo GPT fonctionne hors ligne.

## Ce que sait faire l'interface

- Réponse en direct, bouton **Arrêter**, **Refaire la réponse**, **Continuer** quand
  la réponse a été coupée, **Modifier** une question déjà envoyée.
- Mise en forme complète : titres, listes, cases à cocher, citations, tableaux,
  formules, liens, code coloré.
- Boutons dans la réponse : sur un bloc de code **Copier**, **Télécharger** et
  **Retour à la ligne** ; sous un tableau **Fichier CSV** et **Copier le tableau** ;
  sous la réponse **Copier** et **Partager**.
- **Réflexion** : le modèle raisonne avant de répondre. Plus lent, souvent plus juste
  pour un calcul ou une question de logique ; le raisonnement se déplie.
- Discussions rangées par date, recherche, renommer, exporter en Markdown, supprimer.
- Thème clair, sombre ou automatique. Téléphone et ordinateur.

Les discussions restent sur l'appareil (stockage du navigateur). Le serveur ne garde
aucun texte : son journal note seulement la longueur et la vitesse de chaque réponse.

## Vitesse et mémoire

Mesures sur un MacBook Pro de 2015 (Intel i5 à 2 cœurs, 8 Go), le serveur faisant
aussi tourner les autres services :

| Mesure | Valeur |
| --- | --- |
| Délai avant le premier mot | 0,3 à 1 seconde |
| Vitesse d'écriture | environ 15 jetons par seconde (10 à 12 mots) |
| Mémoire du moteur | environ 1,1 Go |
| Place sur le disque | environ 420 Mo |
| Démarrage du moteur | 4 secondes |

Ce qui la rend rapide :

- le modèle reste chargé en mémoire ;
- la consigne est lue une fois au démarrage, puis gardée en cache ;
- à chaque nouveau message d'une discussion, seul le texte nouveau est calculé ;
- un fil de calcul par cœur physique (davantage ralentit) ;
- la réponse part vers le navigateur morceau par morceau, sans attendre la fin.

## Réglages

Variables d'environnement lues par `./congo start` :

| Variable | Défaut | Rôle |
| --- | --- | --- |
| `CONGO_IA_THREADS` | un par cœur physique, 8 au plus | Fils de calcul |
| `CONGO_IA_SLOTS` | 1, ou 2 à partir de 4 cœurs | Réponses calculées en même temps |
| `CONGO_IA_CTX` | 4096 | Mémoire de travail d'une discussion, en jetons |
| `CONGO_IA_CACHE_MB` | 512 | Mémoire pour les discussions mises de côté |
| `CONGO_IA_PORT` | 8640 | Port local du moteur |

Quand toutes les places sont prises, les demandes suivantes attendent leur tour (six
au plus, la page l'affiche) ; au-delà, le site demande de réessayer. Chaque appareil
est limité à 30 questions par cinq minutes.

## API pour les développeurs

Congo GPT s'utilise depuis un programme, un site ou une application, au format des API
de discussion les plus répandues (« compatible OpenAI ») : une bibliothèque existante
fonctionne en changeant l'adresse et la clé.

| | |
| --- | --- |
| Adresse | `https://gpt.congo.cd/v1` |
| Modèle | `congo-gpt` |
| Clé | en-tête `Authorization: Bearer cgpt_…` |
| Guide, exemples, essai en direct | https://gpt.congo.cd/developpeurs |

**Obtenir une clé.** Le développeur : https://console.congo.cd, onglet « API Congo GPT »
(Compte Congolais requis, 10 clés actives au plus). L'administrateur du serveur, sans compte :

```sh
./congo ia cle creer "Nom de l'application"   # affiche la clé, une seule fois
./congo ia cle liste                          # toutes les clés et leur usage
./congo ia cle retirer IDENTIFIANT            # la clé cesse de fonctionner tout de suite
```

**Premier appel.**

```sh
curl https://gpt.congo.cd/v1/chat/completions \
  --cacert CongoNet-CA.crt \
  -H "Authorization: Bearer VOTRE_CLÉ" \
  -H "Content-Type: application/json" \
  -d '{"model": "congo-gpt", "messages": [{"role": "user", "content": "Bonjour"}]}'
```

`GET /v1/models` liste le modèle. `POST /v1/chat/completions` accepte `messages`
(rôles `system`, `user`, `assistant`), `stream`, `max_tokens` (512 par défaut, 2048 au
plus), `temperature`, `top_p`, `stop`, `seed`, `presence_penalty`, `frequency_penalty`,
`stream_options.include_usage`, et `think` (propre à Congo GPT : le raisonnement arrive
dans `reasoning_content`). L'API n'ajoute aucune consigne : le message `system` est celui
du développeur. Refusés : images, `tools`, `n` supérieur à 1.

Limites : 60 appels par 5 minutes et par clé ; les appels partagent la file d'attente du
site (une réponse à la fois sur 2 cœurs). Erreurs au format
`{"error": {"message", "type", "code"}}` : 401 clé, 400 demande, 429 débit, 503 moteur.

## Sécurité

- Le moteur n'écoute que sur `127.0.0.1` : seul le serveur web de CongoNet lui parle.
- `POST /api/chat` n'accepte que les pages de `https://gpt.congo.cd`.
- L'API `/v1` ne lit ni cookie ni session : seule la clé compte, d'où qu'on appelle.
  Le serveur ne garde que l'empreinte (SHA-256) de chaque clé, et des compteurs d'usage ;
  le texte des demandes et des réponses n'est ni gardé ni journalisé.
- Aucun texte de l'utilisateur ou du modèle n'est inséré comme HTML : la mise en
  forme construit la page élément par élément, et les liens s'ouvrent à part.
- Les fichiers téléchargés par l'installation sont vérifiés par empreinte avant usage.

## Application Android

Une coquille, comme CongoChat : un WebView plein écran sur `https://gpt.congo.cd/`.
Elle trouve le serveur seule sur le Wi-Fi et ne fait confiance qu'à l'autorité
CongoNet. Le natif ajoute : copier, partager, enregistrer un fichier dans
`Téléchargements/Congo GPT`, la couleur des barres du système et le bouton Retour.

- Identifiant : `cd.congo.gpt` ; permissions : réseau uniquement.
- Sources : `mobile/congogpt/app/src/main/` ; construire : `sh scripts/build_congogpt.sh`.
- Signée avec la même clé que CongoChat et CongoSearch.

## Limites

- **Petit modèle.** Qwen3 0.6B est choisi pour la vitesse sur une machine modeste. Il
  se trompe sur les faits, les dates et les chiffres, fait des fautes de français et
  glisse parfois un mot d'une autre langue. Il convient pour reformuler, résumer,
  expliquer simplement, écrire un petit programme ; pas comme source sûre.
- **Pas d'Internet ni d'actualité**, pas d'images, pas de fichiers joints.
- **Longueur** : 6 000 caractères par message ; une très longue discussion oublie ses
  premiers messages.
- **Plusieurs personnes à la fois** : sur une machine à 2 cœurs, une réponse à la
  fois, les autres attendent.
- **Lingala, swahili, kikongo, tshiluba** : compris et écrits très imparfaitement.

## Code

| Partie | Emplacement |
| --- | --- |
| Interface (page, styles, mise en forme) | `sites/gpt/` |
| Service web, flux de réponse | `services/congogpt/http.py` |
| API des développeurs, clés | `services/congogpt/api.py`, `scripts/congogpt_keys.py`, `migrations/020_congogpt_api.sql` |
| Page des développeurs | `sites/gpt/developpeurs.html`, `sites/gpt/dev.js`, `sites/gpt/dev.css` |
| Onglet « API Congo GPT » de la console | `services/platform/app.js`, `services/platform/http.py` |
| Dialogue avec le moteur, consigne, réglages | `services/congogpt/engine.py` |
| Lancement du moteur | `congo_ia.py` |
| Installation du moteur et du modèle | `scripts/ia_setup.py` |
| Application Android | `mobile/congogpt/`, `scripts/build_congogpt.sh` |
| Tests | `tests/test_congogpt.py` |
