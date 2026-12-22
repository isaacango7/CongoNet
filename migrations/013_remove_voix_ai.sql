-- Wanet Voix et Wanet AI ne font plus partie du projet.
DROP TABLE IF EXISTS voix_jobs;
DROP TABLE IF EXISTS wanet_ai_tokens;
DELETE FROM services WHERE domain='voix.wanet.com' AND system=1;
INSERT INTO platform_migrations VALUES (13, CAST(strftime('%s','now') AS INTEGER));
