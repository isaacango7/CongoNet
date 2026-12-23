-- CongoChat : réactions, favoris, transferts, réglages de discussion, groupes administrés, statuts multimédias.
ALTER TABLE congochat_messages ADD COLUMN meta TEXT NOT NULL DEFAULT '';
ALTER TABLE congochat_messages ADD COLUMN forwarded INTEGER NOT NULL DEFAULT 0;
ALTER TABLE congochat_members ADD COLUMN role TEXT NOT NULL DEFAULT 'member';
ALTER TABLE congochat_members ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0;
ALTER TABLE congochat_members ADD COLUMN archived INTEGER NOT NULL DEFAULT 0;
ALTER TABLE congochat_members ADD COLUMN muted INTEGER NOT NULL DEFAULT 0;
ALTER TABLE congochat_members ADD COLUMN hidden INTEGER NOT NULL DEFAULT 0;
ALTER TABLE congochat_members ADD COLUMN unread_mark INTEGER NOT NULL DEFAULT 0;
ALTER TABLE congochat_members ADD COLUMN cleared_seq INTEGER NOT NULL DEFAULT 0;
ALTER TABLE congochat_members ADD COLUMN last_read_seq INTEGER NOT NULL DEFAULT 0;
UPDATE congochat_members SET last_read_seq=(SELECT COALESCE(MAX(rowid),0) FROM congochat_messages);
UPDATE congochat_members SET role='admin' WHERE EXISTS(
 SELECT 1 FROM congochat_threads t WHERE t.id=congochat_members.thread_id AND t.kind='group' AND t.created_by=congochat_members.user_id);
ALTER TABLE congochat_threads ADD COLUMN description TEXT NOT NULL DEFAULT '';
ALTER TABLE congochat_threads ADD COLUMN avatar BLOB;
ALTER TABLE congochat_threads ADD COLUMN avatar_version TEXT NOT NULL DEFAULT '';
ALTER TABLE congochat_threads ADD COLUMN announce INTEGER NOT NULL DEFAULT 0;
ALTER TABLE congochat_statuses ADD COLUMN kind TEXT NOT NULL DEFAULT 'text';
ALTER TABLE congochat_statuses ADD COLUMN client_id TEXT;
ALTER TABLE congochat_presence ADD COLUMN reachable_at INTEGER NOT NULL DEFAULT 0;
CREATE TABLE congochat_reactions (
 message_id TEXT NOT NULL REFERENCES congochat_messages(id) ON DELETE CASCADE,
 user_id TEXT NOT NULL REFERENCES users(id), emoji TEXT NOT NULL, created_at INTEGER NOT NULL,
 PRIMARY KEY(message_id,user_id)
);
CREATE TABLE congochat_stars (
 user_id TEXT NOT NULL REFERENCES users(id),
 message_id TEXT NOT NULL REFERENCES congochat_messages(id) ON DELETE CASCADE,
 created_at INTEGER NOT NULL, PRIMARY KEY(user_id,message_id)
);
CREATE TABLE congochat_hidden (
 user_id TEXT NOT NULL REFERENCES users(id),
 message_id TEXT NOT NULL REFERENCES congochat_messages(id) ON DELETE CASCADE,
 PRIMARY KEY(user_id,message_id)
);
-- L'ancien service effaçait le texte dès la livraison : ces coquilles vides ne peuvent plus être affichées.
UPDATE congochat_messages SET reply_to=NULL WHERE reply_to IN (
 SELECT id FROM congochat_messages WHERE kind<>'system' AND deleted_at IS NULL AND body='' AND media_path='');
DELETE FROM congochat_messages WHERE kind<>'system' AND deleted_at IS NULL AND body='' AND media_path='';
INSERT OR IGNORE INTO platform_migrations VALUES (15, CAST(strftime('%s','now') AS INTEGER));
