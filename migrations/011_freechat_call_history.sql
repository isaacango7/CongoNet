ALTER TABLE freechat_calls ADD COLUMN accepted_at INTEGER;
INSERT OR IGNORE INTO platform_migrations VALUES (11, CAST(strftime('%s','now') AS INTEGER));
