ALTER TABLE freechat_messages ADD COLUMN client_id TEXT;
ALTER TABLE freechat_messages ADD COLUMN revision INTEGER NOT NULL DEFAULT 0;
ALTER TABLE freechat_messages ADD COLUMN sha256 TEXT NOT NULL DEFAULT '';
CREATE UNIQUE INDEX freechat_dedup ON freechat_messages(sender_id,client_id);
CREATE TABLE freechat_events(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id TEXT NOT NULL REFERENCES users(id),kind TEXT NOT NULL,object_id TEXT NOT NULL,created_at INTEGER NOT NULL);
CREATE INDEX freechat_events_user ON freechat_events(user_id,id);
CREATE TABLE freechat_blocks(user_id TEXT NOT NULL REFERENCES users(id),blocked_id TEXT NOT NULL REFERENCES users(id),PRIMARY KEY(user_id,blocked_id));
CREATE TABLE freechat_status_views(status_id TEXT NOT NULL REFERENCES freechat_statuses(id) ON DELETE CASCADE,user_id TEXT NOT NULL REFERENCES users(id),seen_at INTEGER NOT NULL,PRIMARY KEY(status_id,user_id));
INSERT OR IGNORE INTO platform_migrations VALUES (5, CAST(strftime('%s','now') AS INTEGER));
