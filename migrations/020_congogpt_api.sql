-- API de Congo GPT pour les développeurs : clés d'accès. Seule l'empreinte de chaque clé est gardée ;
-- la clé elle-même n'est montrée qu'une fois, à sa création. user_id vide : clé créée par
-- l'administrateur du serveur (./congo ia cle).
CREATE TABLE IF NOT EXISTS congogpt_keys (
 id TEXT PRIMARY KEY,
 user_id TEXT REFERENCES users(id) ON DELETE CASCADE,
 name TEXT NOT NULL,
 prefix TEXT NOT NULL,
 key_hash TEXT NOT NULL UNIQUE,
 created_at INTEGER NOT NULL,
 last_used_at INTEGER,
 revoked_at INTEGER,
 requests INTEGER NOT NULL DEFAULT 0,
 tokens INTEGER NOT NULL DEFAULT 0
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS congogpt_keys_user ON congogpt_keys(user_id, created_at);
INSERT OR IGNORE INTO platform_migrations VALUES (20, CAST(strftime('%s','now') AS INTEGER));
