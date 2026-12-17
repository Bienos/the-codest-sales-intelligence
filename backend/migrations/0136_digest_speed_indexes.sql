-- Digest speed review, 17 Dec 2026. Measured on production (pg_stat_statements, aggregate only, 20 Nov to 17 Dec):
--  * a self-join of source_documents on canonical_url ran 55,938 times and read 288.9 M buffer blocks (no btree on canonical_url;
--    only the trigram search index, which cannot answer an equality join);
--  * SELECT max(first_observed_at) FROM events averaged 675 ms and peaked at 33 s (no index on first_observed_at).
-- Plain CREATE INDEX (migrations run inside one transaction, so CONCURRENTLY is not possible). source_documents is about 118 MB and
-- events about 89 MB: each build holds writes to its table for a few seconds. lock_timeout stops the migration cleanly instead of
-- queueing writers when a long worker transaction holds a table: deploy again at a quieter moment. No data changes.
-- Rollback: DROP INDEX IF EXISTS source_documents_canonical_url_idx; DROP INDEX IF EXISTS events_first_observed_at_idx;
SET LOCAL lock_timeout = '30s';

CREATE INDEX IF NOT EXISTS source_documents_canonical_url_idx ON source_documents (canonical_url);
CREATE INDEX IF NOT EXISTS events_first_observed_at_idx ON events (first_observed_at);
