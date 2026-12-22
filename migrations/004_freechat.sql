CREATE TABLE IF NOT EXISTS freechat_tokens (
 token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
 session_id TEXT NOT NULL REFERENCES sessions(id), created_at INTEGER NOT NULL,
 expires_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS freechat_tokens_user ON freechat_tokens(user_id);
CREATE TABLE IF NOT EXISTS freechat_threads (
 id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('direct','group')),
 title TEXT NOT NULL DEFAULT '', created_by TEXT NOT NULL REFERENCES users(id),
 created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS freechat_members (
 thread_id TEXT NOT NULL REFERENCES freechat_threads(id) ON DELETE CASCADE,
 user_id TEXT NOT NULL REFERENCES users(id), joined_at INTEGER NOT NULL,
 last_read_at INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(thread_id,user_id)
);
CREATE INDEX IF NOT EXISTS freechat_members_user ON freechat_members(user_id);
CREATE TABLE IF NOT EXISTS freechat_messages (
 id TEXT PRIMARY KEY, thread_id TEXT NOT NULL REFERENCES freechat_threads(id) ON DELETE CASCADE,
 sender_id TEXT NOT NULL REFERENCES users(id), kind TEXT NOT NULL CHECK(kind IN ('text','image','video','audio','file','system')),
 body TEXT NOT NULL DEFAULT '', mime TEXT NOT NULL DEFAULT '', filename TEXT NOT NULL DEFAULT '',
 media_path TEXT NOT NULL DEFAULT '', media_size INTEGER NOT NULL DEFAULT 0,
 created_at INTEGER NOT NULL, edited_at INTEGER, deleted_at INTEGER,
 reply_to TEXT REFERENCES freechat_messages(id)
);
CREATE INDEX IF NOT EXISTS freechat_messages_thread ON freechat_messages(thread_id,created_at);
CREATE TABLE IF NOT EXISTS freechat_receipts (
 message_id TEXT NOT NULL REFERENCES freechat_messages(id) ON DELETE CASCADE,
 user_id TEXT NOT NULL REFERENCES users(id), delivered_at INTEGER,
 read_at INTEGER, downloaded_at INTEGER,
 PRIMARY KEY(message_id,user_id)
);
CREATE TABLE IF NOT EXISTS freechat_presence (
 user_id TEXT PRIMARY KEY REFERENCES users(id), seen_at INTEGER NOT NULL,
 typing_thread TEXT NOT NULL DEFAULT '', typing_at INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS freechat_statuses (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
 body TEXT NOT NULL DEFAULT '', color TEXT NOT NULL DEFAULT '#171717',
 media_path TEXT NOT NULL DEFAULT '', mime TEXT NOT NULL DEFAULT '',
 created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS freechat_statuses_expires ON freechat_statuses(expires_at);
CREATE TABLE IF NOT EXISTS freechat_calls (
 id TEXT PRIMARY KEY, thread_id TEXT NOT NULL REFERENCES freechat_threads(id),
 caller_id TEXT NOT NULL REFERENCES users(id), callee_id TEXT NOT NULL REFERENCES users(id),
 state TEXT NOT NULL CHECK(state IN ('ringing','accepted','ended','declined')),
 created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS freechat_signals (
 id INTEGER PRIMARY KEY AUTOINCREMENT, call_id TEXT NOT NULL REFERENCES freechat_calls(id) ON DELETE CASCADE,
 sender_id TEXT NOT NULL REFERENCES users(id), payload TEXT NOT NULL, created_at INTEGER NOT NULL
);
INSERT OR IGNORE INTO platform_migrations VALUES (4, CAST(strftime('%s','now') AS INTEGER));
