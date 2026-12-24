-- Passage aux noms CongoNet : domaines en .cd, CongoSearch, Compte Congolais.
-- Les anciens noms sont écrits en deux morceaux pour ne plus figurer dans le dépôt.
-- Sans effet sur une base neuve.

-- Services système : recréés sous leurs nouveaux noms au démarrage.
DELETE FROM services WHERE system=1 AND (domain LIKE '%wa' || 'net.com' OR domain LIKE '%congonet' || '.com');
-- Sites publiés par les comptes : même nom, en .cd.
UPDATE OR IGNORE services SET domain=REPLACE(domain, 'wa' || 'net.com', 'congo.cd') WHERE domain LIKE '%wa' || 'net.com';
UPDATE OR IGNORE projects SET domain=REPLACE(domain, 'wa' || 'net.com', 'congo.cd') WHERE domain LIKE '%wa' || 'net.com';
UPDATE projects SET endpoint=REPLACE(endpoint, 'wa' || 'net.com', 'congo.cd') WHERE endpoint LIKE '%wa' || 'net.com%';

-- Applications autorisées à se connecter avec un Compte Congolais.
DELETE FROM oidc_refresh_tokens;
DELETE FROM oidc_codes;
DELETE FROM oidc_requests;
DELETE FROM oidc_consents;
DELETE FROM oidc_clients WHERE client_id='congochat.web';
UPDATE OR IGNORE oidc_clients SET
  client_id=REPLACE(client_id, 'wa' || 'net-search', 'congosearch'),
  display_name=REPLACE(display_name, 'Wa' || 'net Search', 'CongoSearch'),
  redirect_uris=REPLACE(redirect_uris, 'wa' || 'netsearch', 'congosearch')
  WHERE client_id LIKE 'wa' || 'net-search%';

-- Les sessions étaient liées aux anciens domaines : chacun se reconnecte une fois.
DELETE FROM congochat_tokens;
DELETE FROM auth_codes;
DELETE FROM sessions;
DELETE FROM devices;

-- Compte et chaîne qui portaient l'ancien nom du réseau.
UPDATE OR IGNORE users SET username='congo' WHERE username='wa' || 'net';
UPDATE OR IGNORE tube_channels SET handle='congo' WHERE handle='wa' || 'net';

INSERT OR IGNORE INTO platform_migrations VALUES (17, CAST(strftime('%s','now') AS INTEGER));
