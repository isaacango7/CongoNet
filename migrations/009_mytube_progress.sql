ALTER TABLE tube_videos ADD COLUMN processing_progress INTEGER NOT NULL DEFAULT 0;
INSERT INTO platform_migrations VALUES (9, CAST(strftime('%s','now') AS INTEGER));
