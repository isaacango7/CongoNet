-- Codes d'invitation CongoChat : l'administrateur du réseau atteste lui-même qu'un numéro
-- appartient à une personne et lui remet un code à usage unique. Création de compte gratuite,
-- sans SMS. Seule l'empreinte du code est gardée.
CREATE TABLE IF NOT EXISTS congochat_invites (
 phone TEXT PRIMARY KEY, code_hash TEXT NOT NULL, created_at INTEGER NOT NULL,
 expires_at INTEGER NOT NULL, attempts INTEGER NOT NULL DEFAULT 0
) WITHOUT ROWID;
INSERT OR IGNORE INTO platform_migrations VALUES (19, CAST(strftime('%s','now') AS INTEGER));
