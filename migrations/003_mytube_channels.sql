ALTER TABLE tube_videos ADD COLUMN kind TEXT NOT NULL DEFAULT 'video' CHECK(kind IN ('video','short'));
CREATE TABLE IF NOT EXISTS tube_playlists (
 id TEXT PRIMARY KEY, channel_id TEXT NOT NULL REFERENCES tube_channels(id),
 user_id TEXT NOT NULL REFERENCES users(id), title TEXT NOT NULL,
 description TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS tube_playlist_items (
 playlist_id TEXT NOT NULL REFERENCES tube_playlists(id), video_id TEXT NOT NULL REFERENCES tube_videos(id),
 added_at INTEGER NOT NULL, PRIMARY KEY(playlist_id,video_id)
);
CREATE INDEX IF NOT EXISTS tube_playlists_channel ON tube_playlists(channel_id,created_at DESC);
INSERT OR IGNORE INTO platform_migrations VALUES (3, CAST(strftime('%s','now') AS INTEGER));
