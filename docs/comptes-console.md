# Comptes et console : exploitation

## Modèle de confiance

La base unique SQLite WAL convient à cette instance centrale. Les fichiers SQL sont
versionnés ; aucun compte de démonstration, mot de passe par défaut ou accès administrateur
Web n’est créé. L’utilisateur du système qui possède la base reste l’opérateur de confiance.

Les mots de passe utilisent Argon2id (64 Mio, 3 passes, parallélisme 2) ; au maximum
deux opérations de hachage s’exécutent simultanément. Les identifiants de navigateur
et codes de connexion sont aléatoires ; seules leurs empreintes SHA-256 sont stockées.
Les jetons CSRF restent côté serveur et dans la mémoire de la page, sans localStorage.

La console obtient une session propre via un code valable 60 secondes et consommable
une seule fois. La destination est fixe. Le navigateur doit présenter le vérificateur
stocké dans un cookie de console, correspondant au challenge et au state. Révoquer
la session du compte révoque également les sessions de console qui en dépendent.
Les cookies `__Host-` n’ont aucun attribut Domain ; les projets tiers ne les reçoivent pas.
Les écritures imposent JSON, le jeton CSRF et l’origine exacte de l’interface.

Références de conception : [API Argon2](https://argon2-cffi.readthedocs.io/en/25.1.0/api.html),
[gestion des sessions OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html),
[protection CSRF OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html).
Ces mécanismes ne constituent pas un audit de sécurité externe.

## Rôles d’organisation

| Action | Owner | Admin | Developer | Viewer |
| --- | --- | --- | --- | --- |
| Consulter projets et journaux | oui | oui | oui | oui |
| Créer/configurer/publier/dépublier | oui | oui | oui | non |
| Ajouter/retirer développeurs et lecteurs | oui | oui | non | non |
| Ajouter/retirer administrateurs | oui | non | non | non |
| Retirer ou modifier le propriétaire | non | non | non | non |

Un projet d’organisation reste accessible selon l’appartenance actuelle à l’équipe,
y compris si le créateur a été retiré. Les lecteurs voient la configuration mais ne
peuvent modifier ni le domaine, ni l’endpoint, ni la publication.

## Récupération d’un compte par l’opérateur

Après avoir vérifié directement la demande de la personne, sur le serveur :

```sh
.venv/bin/python scripts/reset_password.py identifiant
```

Le mot de passe est saisi sans affichage, jamais dans un argument de commande. Le script
sauvegarde la base, change le hachage, révoque toutes les sessions et enregistre
`password.operator_reset` dans le journal du compte. Il n’existe aucune API de reset publique.

## Sauvegarde et restauration

Le worker crée un instantané SQLite cohérent au démarrage puis quotidiennement.
Les sauvegardes ne sont pas supprimées automatiquement. Prévoir une copie sur un
disque distinct et une rotation selon l’espace disponible. Les logs de sécurité
applicatifs sont conservés 90 jours ; les mots de passe et codes SSO ne sont pas journalisés.

Pour restaurer : arrêter Web et Registry, conserver la base actuelle et ses fichiers
WAL/SHM dans un dossier de secours, copier l’instantané choisi à `data/registry.db`,
restaurer son index `.index.json` vers `data/sites.json` si souhaité, retirer de l’emplacement
actif les anciens fichiers `registry.db-wal` et `registry.db-shm`, puis relancer.
Ne jamais mélanger une base restaurée avec les WAL/SHM d’une autre version.
Après restauration, révoquer les anciennes sessions (une sauvegarde peut réintroduire
des sessions révoquées après sa création). Les snapshots eux-mêmes ne doivent pas être
exposés via un serveur HTTP.

## Publication et reprise

Une réservation insère le domaine dans `services` et l’associe au projet dans la même
transaction. Les noms système sont interdits et l’unicité SQLite tranche les courses.
Le changement d’endpoint ou de configuration remet le service en brouillon. Une publication
refait le contrôle de propriété et vérifie que la version n’a pas changé entre-temps.

La gateway ne contacte que les IP littérales de `CONGO_UPSTREAM_NETWORKS`. Les ports
réservés au Web/Registry sont exclus. Le secret de preuve est un challenge de publication,
pas une clé d’authentification : il doit être servi publiquement par le projet. La preuve
empêche d’enregistrer un service non contrôlé, mais ne garantit pas l’innocuité de son code.
Les réponses de l’application ne peuvent poser de cookies Domain sur les autres services.

La publication écrit l’activation et la demande de crawl dans une transaction. Le worker
relance le robot toutes les 30 secondes tant que le domaine indexable n’apparaît pas dans
l’index. Les services non indexables terminent sans résultat de recherche. La file survit
au redémarrage du Web. Les contrôles et journaux sont accessibles depuis la fiche du projet.

Un service publié peut devenir indisponible après son contrôle : la gateway renvoie alors
502. Un monitoring périodique et les notifications restent des évolutions à développer.

## Fichiers

- `services/platform/store.py` : comptes, sessions, droits, projets, migrations et sauvegardes.
- `services/platform/http.py` : API, cookies, CSRF et connexion interne.
- `services/platform/gateway.py` : vérification et proxy d’applications.
- `services/platform/worker.py` : indexation et sauvegardes périodiques.
- `services/platform/index.html`, `app.js`, `app.css` : interfaces locales sans CDN.
- `migrations/001_accounts_console.sql` : schéma versionné et additif.
- `tests/test_accounts_console.py` : scénarios d’intégration et de sécurité.
- `tests/browser_flow.mjs` : parcours réel dans Chrome avec données temporaires.
