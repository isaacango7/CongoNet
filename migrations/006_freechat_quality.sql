CREATE TABLE freechat_profiles (
 user_id TEXT PRIMARY KEY REFERENCES users(id),
 display_name TEXT NOT NULL DEFAULT '', about TEXT NOT NULL DEFAULT 'Disponible sur FreeChat',
 avatar BLOB, avatar_version TEXT NOT NULL DEFAULT '',
 presence_visibility TEXT NOT NULL DEFAULT 'contacts' CHECK(presence_visibility IN ('contacts','nobody')),
 avatar_visibility TEXT NOT NULL DEFAULT 'contacts' CHECK(avatar_visibility IN ('contacts','nobody')),
 status_visibility TEXT NOT NULL DEFAULT 'contacts' CHECK(status_visibility IN ('contacts','nobody')),
 read_receipts INTEGER NOT NULL DEFAULT 1 CHECK(read_receipts IN (0,1))
);
ALTER TABLE freechat_receipts ADD COLUMN played_at INTEGER;
ALTER TABLE freechat_calls ADD COLUMN caller_seen INTEGER;
ALTER TABLE freechat_calls ADD COLUMN callee_seen INTEGER;
INSERT INTO platform_migrations VALUES (6, CAST(strftime('%s','now') AS INTEGER));
