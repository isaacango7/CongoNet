# PKI Wanet

Le certificat public `WanetLink Root CA` est auto-signé et valable du 25/09/2026
au 22/09/2036. Le fichier privé correspondant vit hors du dépôt. Seul le
certificat public peut être copié dans un client.

Le routeur HTTPS `wanet_web.py` charge `wanet-platform.crt`, émis par cette racine
et valable jusqu’au 28/12/2028. Son SAN contient `wanet.com`, `*.wanet.com`,
`wanetlink.com` et `*.wanetlink.com`. Le certificat plus ancien
`wanetlink-server.crt` contient encore l’IP fixe `192.168.1.64`; les clients
doivent utiliser les noms DNS, jamais cette IP. Le client doit refuser SAN
manquant/incorrect, certificat expiré, chaîne inconnue et certificat auto-signé.

Rotation : un magasin de racines versionné accepte une période de chevauchement,
avec date d’expiration publiée et mise à jour signée de l’application/config.
Ne pas épingler un certificat feuille ni une seule empreinte immuable. Une CA
intermédiaire doit être limitée à l’émission; clés privées isolées et sauvegardées
hors appareils utilisateurs.
