ALTER TABLE freechat_calls ADD COLUMN mode TEXT NOT NULL DEFAULT 'audio' CHECK(mode IN ('audio','video'));
ALTER TABLE freechat_signals ADD COLUMN client_id TEXT;
CREATE UNIQUE INDEX freechat_signal_dedup ON freechat_signals(call_id,sender_id,client_id);
CREATE TABLE freechat_posts (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), client_id TEXT NOT NULL,
 body TEXT NOT NULL DEFAULT '', kind TEXT NOT NULL CHECK(kind IN ('text','image','video')),
 media_path TEXT NOT NULL DEFAULT '', thumb_path TEXT NOT NULL DEFAULT '',
 media_size INTEGER NOT NULL DEFAULT 0, sha256 TEXT NOT NULL DEFAULT '',
 created_at INTEGER NOT NULL, UNIQUE(user_id,client_id)
);
CREATE INDEX freechat_posts_feed ON freechat_posts(created_at DESC,id DESC);
CREATE TABLE freechat_post_likes(post_id TEXT NOT NULL REFERENCES freechat_posts(id) ON DELETE CASCADE,user_id TEXT NOT NULL REFERENCES users(id),PRIMARY KEY(post_id,user_id));
CREATE TABLE freechat_post_comments(id TEXT PRIMARY KEY,post_id TEXT NOT NULL REFERENCES freechat_posts(id) ON DELETE CASCADE,user_id TEXT NOT NULL REFERENCES users(id),client_id TEXT NOT NULL,body TEXT NOT NULL,created_at INTEGER NOT NULL,UNIQUE(user_id,client_id));
INSERT INTO platform_migrations VALUES (7, CAST(strftime('%s','now') AS INTEGER));
