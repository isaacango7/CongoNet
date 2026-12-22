CREATE TABLE IF NOT EXISTS oidc_clients (
 client_id TEXT PRIMARY KEY,
 display_name TEXT NOT NULL,
 redirect_uris TEXT NOT NULL,
 allowed_scopes TEXT NOT NULL,
 created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS oidc_requests (
 id TEXT PRIMARY KEY, client_id TEXT NOT NULL REFERENCES oidc_clients(client_id),
 user_id TEXT NOT NULL REFERENCES users(id), session_id TEXT NOT NULL REFERENCES sessions(id),
 redirect_uri TEXT NOT NULL, state TEXT NOT NULL, nonce TEXT NOT NULL,
 code_challenge TEXT NOT NULL, scopes TEXT NOT NULL, expires_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS oidc_codes (
 code_hash TEXT PRIMARY KEY, client_id TEXT NOT NULL REFERENCES oidc_clients(client_id),
 user_id TEXT NOT NULL REFERENCES users(id), session_id TEXT NOT NULL REFERENCES sessions(id),
 redirect_uri TEXT NOT NULL, nonce TEXT NOT NULL, code_challenge TEXT NOT NULL,
 scopes TEXT NOT NULL, expires_at INTEGER NOT NULL, used_at INTEGER
);
CREATE TABLE IF NOT EXISTS oidc_refresh_tokens (
 token_hash TEXT PRIMARY KEY, client_id TEXT NOT NULL REFERENCES oidc_clients(client_id),
 user_id TEXT NOT NULL REFERENCES users(id), session_id TEXT NOT NULL REFERENCES sessions(id),
 scopes TEXT NOT NULL, created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL,
 revoked_at INTEGER, replaced_by TEXT
);
CREATE INDEX IF NOT EXISTS oidc_refresh_user ON oidc_refresh_tokens(user_id,client_id);
CREATE TABLE IF NOT EXISTS oidc_consents (
 user_id TEXT NOT NULL REFERENCES users(id), client_id TEXT NOT NULL REFERENCES oidc_clients(client_id),
 scopes TEXT NOT NULL, updated_at INTEGER NOT NULL, PRIMARY KEY(user_id,client_id)
);
INSERT OR IGNORE INTO oidc_clients VALUES
 ('wanet-search.android','Wanet Search Android','["wanetsearch://oauth/callback"]','["openid","profile","email","offline_access"]',strftime('%s','now')),
 ('wanet-search.ios','Wanet Search iOS','["wanetsearch://oauth/callback"]','["openid","profile","email","offline_access"]',strftime('%s','now')),
 ('wanet-search.desktop','Wanet Search Desktop','["wanetsearch://oauth/callback"]','["openid","profile","email","offline_access"]',strftime('%s','now')),
 ('freechat.web','FreeChat','["https://freechat.wanet.com/oauth/callback"]','["openid","profile","email"]',strftime('%s','now'));
INSERT OR IGNORE INTO platform_migrations VALUES (12, CAST(strftime('%s','now') AS INTEGER));
