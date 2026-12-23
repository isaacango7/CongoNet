-- Accusés de réception restés sans message après le nettoyage de la migration 015.
DELETE FROM congochat_receipts WHERE message_id NOT IN (SELECT id FROM congochat_messages);
INSERT OR IGNORE INTO platform_migrations VALUES (16, CAST(strftime('%s','now') AS INTEGER));
