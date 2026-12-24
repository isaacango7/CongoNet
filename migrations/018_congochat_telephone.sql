-- CongoChat : connexion par numéro de téléphone, appareils connectés et contacts du téléphone.
CREATE TABLE congochat_phones (
 user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
 phone TEXT NOT NULL UNIQUE, pin_hash TEXT NOT NULL,
 proof TEXT NOT NULL DEFAULT 'sim' CHECK(proof IN ('sim','sms','admin')),
 created_at INTEGER NOT NULL
);
CREATE TABLE congochat_devices (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 name TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('android','web')),
 created_at INTEGER NOT NULL, last_seen INTEGER NOT NULL
);
CREATE INDEX congochat_devices_user ON congochat_devices(user_id);
-- Les jetons ne dépendent plus d'une session Compte Congolais : chaque appareil reste connecté.
DROP TABLE congochat_tokens;
CREATE TABLE congochat_tokens (
 token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 device_id TEXT NOT NULL REFERENCES congochat_devices(id) ON DELETE CASCADE,
 created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL
);
CREATE INDEX congochat_tokens_device ON congochat_tokens(device_id);
-- Seuls les contacts qui utilisent CongoChat sont gardés, avec le nom donné dans le répertoire.
CREATE TABLE congochat_contacts (
 owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 contact_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 name TEXT NOT NULL DEFAULT '', PRIMARY KEY(owner_id, contact_id)
) WITHOUT ROWID;
CREATE INDEX congochat_contacts_contact ON congochat_contacts(contact_id);
INSERT OR IGNORE INTO platform_migrations VALUES (18, CAST(strftime('%s','now') AS INTEGER));
