CREATE TABLE IF NOT EXISTS tube_channels (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL UNIQUE REFERENCES users(id), handle TEXT NOT NULL UNIQUE COLLATE NOCASE,
 name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS tube_videos (
 id TEXT PRIMARY KEY, channel_id TEXT NOT NULL REFERENCES tube_channels(id), user_id TEXT NOT NULL REFERENCES users(id),
 title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', category TEXT NOT NULL DEFAULT 'Autres',
 visibility TEXT NOT NULL DEFAULT 'private' CHECK(visibility IN ('public','unlisted','private')),
 status TEXT NOT NULL DEFAULT 'uploading' CHECK(status IN ('uploading','queued','processing','ready','failed','deleted')),
 original_name TEXT NOT NULL, fingerprint TEXT NOT NULL, expected_bytes INTEGER NOT NULL, received_bytes INTEGER NOT NULL DEFAULT 0,
 media_bytes INTEGER NOT NULL DEFAULT 0, duration REAL NOT NULL DEFAULT 0, views INTEGER NOT NULL DEFAULT 0,
 error TEXT NOT NULL DEFAULT '', processing_token TEXT, version INTEGER NOT NULL DEFAULT 1,
 created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL, published_at INTEGER
);
CREATE INDEX IF NOT EXISTS tube_feed ON tube_videos(status,visibility,published_at DESC);
CREATE INDEX IF NOT EXISTS tube_owner ON tube_videos(user_id,status);
CREATE TABLE IF NOT EXISTS tube_likes (
 user_id TEXT NOT NULL REFERENCES users(id), video_id TEXT NOT NULL REFERENCES tube_videos(id), created_at INTEGER NOT NULL,
 PRIMARY KEY(user_id,video_id)
);
CREATE TABLE IF NOT EXISTS tube_saved (
 user_id TEXT NOT NULL REFERENCES users(id), video_id TEXT NOT NULL REFERENCES tube_videos(id), created_at INTEGER NOT NULL,
 PRIMARY KEY(user_id,video_id)
);
CREATE TABLE IF NOT EXISTS tube_subscriptions (
 user_id TEXT NOT NULL REFERENCES users(id), channel_id TEXT NOT NULL REFERENCES tube_channels(id), created_at INTEGER NOT NULL,
 PRIMARY KEY(user_id,channel_id)
);
CREATE TABLE IF NOT EXISTS tube_comments (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), video_id TEXT NOT NULL REFERENCES tube_videos(id),
 body TEXT NOT NULL, created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS tube_comments_video ON tube_comments(video_id,created_at DESC);
CREATE TABLE IF NOT EXISTS tube_views (
 video_id TEXT NOT NULL REFERENCES tube_videos(id), viewer_hash TEXT NOT NULL, day INTEGER NOT NULL,
 PRIMARY KEY(video_id,viewer_hash,day)
);
CREATE TABLE IF NOT EXISTS tube_preferences (
 user_id TEXT PRIMARY KEY REFERENCES users(id), history_enabled INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS tube_history (
 user_id TEXT NOT NULL REFERENCES users(id), video_id TEXT NOT NULL REFERENCES tube_videos(id),
 position REAL NOT NULL DEFAULT 0, updated_at INTEGER NOT NULL, PRIMARY KEY(user_id,video_id)
);
CREATE VIRTUAL TABLE IF NOT EXISTS tube_search USING fts5(video_id UNINDEXED,title,description,channel_name,tokenize='unicode61 remove_diacritics 2');
CREATE TRIGGER IF NOT EXISTS tube_search_insert AFTER INSERT ON tube_videos BEGIN
 INSERT INTO tube_search(video_id,title,description,channel_name) SELECT NEW.id,NEW.title,NEW.description,name FROM tube_channels WHERE id=NEW.channel_id;
END;
CREATE TRIGGER IF NOT EXISTS tube_search_update AFTER UPDATE OF title,description,channel_id ON tube_videos BEGIN
 DELETE FROM tube_search WHERE video_id=NEW.id;
 INSERT INTO tube_search(video_id,title,description,channel_name) SELECT NEW.id,NEW.title,NEW.description,name FROM tube_channels WHERE id=NEW.channel_id;
END;
CREATE TRIGGER IF NOT EXISTS tube_search_delete AFTER DELETE ON tube_videos BEGIN
 DELETE FROM tube_search WHERE video_id=OLD.id;
END;
CREATE TRIGGER IF NOT EXISTS tube_search_channel AFTER UPDATE OF name ON tube_channels BEGIN
 UPDATE tube_search SET channel_name=NEW.name WHERE video_id IN (SELECT id FROM tube_videos WHERE channel_id=NEW.id);
END;
INSERT OR IGNORE INTO platform_migrations VALUES (2, CAST(strftime('%s','now') AS INTEGER));
