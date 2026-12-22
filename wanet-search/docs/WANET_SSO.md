# SSO Wanet

## État

Le fournisseur `auth.wanet.com` implémente OIDC Discovery, JWKS RS256,
Authorization Code + PKCE S256, consentement, userinfo, révocation, refresh token
rotatif et détection de rejeu. L’application Android est un client natif qui
génère `state`/`nonce`/verifier, intercepte un redirect URI exact, vérifie le
JWT (issuer, audience, nonce, expiration, signature) et chiffre access/refresh
tokens dans Android Keystore.

Les apps iOS/macOS et Windows sont enregistrées côté serveur, mais leur intégration
broker native manque. Sur Windows, Microsoft recommande WAM/MSAL/system browser
plutôt que de récupérer des tokens d’un WebView intégré. Sur Apple, le retour par
URL et le stockage Keychain doivent être raccordés au projet avant de considérer
le SSO disponible sur ces plateformes. Une app tierce ne reçoit jamais de mot de
passe ou de cookie du navigateur.

## Contrat

- Client Android public : `wanet-search.android`
- Redirect Android : `wanetsearch://oauth/callback`
- Scopes actuels : `openid profile email offline_access`
- `token_endpoint_auth_methods_supported`: `none` (client public)
- Code autorisé une fois, PKCE S256 obligatoire, 120 secondes de validité
- Access token signé RS256, 10 minutes, audience par client
- Refresh token opaque, haché en base et rotatif; réutiliser un ancien token
  révoque les refresh tokens actifs de cette famille/client
- Sessions Compte et révocation continuent de commander l’accès

Discovery : `https://auth.wanet.com/.well-known/openid-configuration`.
La migration est `migrations/012_oidc.sql`. Créer la clé privée sur le serveur
avec `scripts/create_oidc_signing_key.py`; elle ne doit jamais être copiée dans
le dépôt ou l’application. Le endpoint JWKS publie uniquement sa partie publique.

## Sécurité et limites

Le serveur vérifie redirect URI exacte, PKCE, CSRF et session Compte. Le navigateur
Android garde le flux dans son WebView pour valider la racine WanetLink embarquée;
les jetons sont chiffrés avec AES-GCM et une clé non exportable du Keystore.
Il n’y a pas encore d’API device account chooser commune aux applications tierces,
ni rotation sans interruption de la clé de signature, ni écran d’administration
des consentements. L’endpoint de révocation invalide les refresh tokens; la
révocation globale des sessions Compte reste la commande finale.
