-- FreeChat devient CongoChat ; WanetLink devient CongoNet.
ALTER TABLE freechat_tokens RENAME TO congochat_tokens;
ALTER TABLE freechat_threads RENAME TO congochat_threads;
ALTER TABLE freechat_members RENAME TO congochat_members;
ALTER TABLE freechat_messages RENAME TO congochat_messages;
ALTER TABLE freechat_receipts RENAME TO congochat_receipts;
ALTER TABLE freechat_presence RENAME TO congochat_presence;
ALTER TABLE freechat_statuses RENAME TO congochat_statuses;
ALTER TABLE freechat_calls RENAME TO congochat_calls;
ALTER TABLE freechat_signals RENAME TO congochat_signals;
ALTER TABLE freechat_events RENAME TO congochat_events;
ALTER TABLE freechat_blocks RENAME TO congochat_blocks;
ALTER TABLE freechat_status_views RENAME TO congochat_status_views;
ALTER TABLE freechat_profiles RENAME TO congochat_profiles;
ALTER TABLE freechat_posts RENAME TO congochat_posts;
ALTER TABLE freechat_post_likes RENAME TO congochat_post_likes;
ALTER TABLE freechat_post_comments RENAME TO congochat_post_comments;
UPDATE congochat_profiles SET about='Disponible sur CongoChat' WHERE about='Disponible sur FreeChat';
-- Les fichiers gardent leur nom ; seul le dossier change (voir media_file dans services/congochat/store.py).
DELETE FROM services WHERE system=1 AND domain IN ('wanetlink.com','www.wanetlink.com','freechat.wanet.com');
UPDATE oidc_clients SET client_id='congochat.web',display_name='CongoChat',redirect_uris='["https://congochat.wanet.com/oauth/callback"]' WHERE client_id='freechat.web';
UPDATE oidc_requests SET client_id='congochat.web' WHERE client_id='freechat.web';
UPDATE oidc_codes SET client_id='congochat.web' WHERE client_id='freechat.web';
UPDATE oidc_refresh_tokens SET client_id='congochat.web' WHERE client_id='freechat.web';
UPDATE oidc_consents SET client_id='congochat.web' WHERE client_id='freechat.web';
INSERT OR IGNORE INTO platform_migrations VALUES (14, CAST(strftime('%s','now') AS INTEGER));
