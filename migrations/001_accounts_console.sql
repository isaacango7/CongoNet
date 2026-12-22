CREATE TABLE IF NOT EXISTS platform_migrations (version INTEGER PRIMARY KEY, applied_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS users (
 id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE,
 first_name TEXT NOT NULL, last_name TEXT NOT NULL, password_hash TEXT NOT NULL,
 language TEXT NOT NULL DEFAULT 'fr', created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS devices (
 id TEXT PRIMARY KEY, token_hash TEXT NOT NULL UNIQUE, host TEXT NOT NULL,
 csrf TEXT NOT NULL, active_session TEXT, created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
 device_id TEXT NOT NULL REFERENCES devices(id), parent_id TEXT REFERENCES sessions(id),
 created_at INTEGER NOT NULL, last_seen INTEGER NOT NULL, expires_at INTEGER NOT NULL,
 revoked_at INTEGER, label TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_user ON sessions(user_id);
CREATE INDEX IF NOT EXISTS sessions_device ON sessions(device_id);
CREATE TABLE IF NOT EXISTS login_limits (
 bucket TEXT PRIMARY KEY, attempts INTEGER NOT NULL, resets_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS auth_codes (
 code_hash TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
 audience TEXT NOT NULL, challenge TEXT NOT NULL, expires_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS organizations (
 id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS memberships (
 organization_id TEXT NOT NULL REFERENCES organizations(id),
 user_id TEXT NOT NULL REFERENCES users(id), role TEXT NOT NULL CHECK(role IN ('owner','admin','developer','viewer')),
 PRIMARY KEY (organization_id, user_id)
);
CREATE TABLE IF NOT EXISTS projects (
 id TEXT PRIMARY KEY, owner_id TEXT NOT NULL REFERENCES users(id),
 organization_id TEXT REFERENCES organizations(id), name TEXT NOT NULL, description TEXT NOT NULL,
 type TEXT NOT NULL, domain TEXT UNIQUE, endpoint TEXT NOT NULL DEFAULT '',
 verification_token TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'draft',
 indexable INTEGER NOT NULL DEFAULT 1, version INTEGER NOT NULL DEFAULT 1,
 check_result TEXT, checked_at INTEGER, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_events (
 id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT REFERENCES users(id),
 project_id TEXT REFERENCES projects(id), event TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS audit_user ON audit_events(user_id, created_at);
CREATE INDEX IF NOT EXISTS audit_project ON audit_events(project_id, created_at);
CREATE TABLE IF NOT EXISTS crawl_queue (
 project_id TEXT PRIMARY KEY REFERENCES projects(id), queued_at INTEGER NOT NULL
);
INSERT OR IGNORE INTO platform_migrations VALUES (1, CAST(strftime('%s','now') AS INTEGER));
