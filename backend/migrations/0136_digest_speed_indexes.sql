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

-- Further hot statements from the same pg_stat_statements read (18 Dec 2026):
--  * the findings feed: ... WHERE proven AND NOT is_historical_replay ... ORDER BY coalesce(event_at, pub_at, first_observed_at) DESC LIMIT n
--    averaged 3.0 s (45 M blocks over 2,428 calls); this partial expression index lets it read the newest proven events first.
--  * findings about unknown companies (subject_org_id IS NULL ... ORDER BY first_observed_at DESC NULLS LAST) averaged 1.2 s.
--  * the daily scan counter: count(*) FROM jobs WHERE kind=$1 AND split_part(idempotency_key, ':', 3)=$2 averaged 0.75 s.
--  * the freshness checks: max(updated_at) FROM jobs WHERE kind=$1 AND status='completed' averaged 0.18 s on every tick.
--  * the Lemlist person lookup (815 k calls) filters lemlist_campaign_leads on lemlist_lead_id, which had no index.
-- Rollback (in addition to the two above): DROP INDEX IF EXISTS events_feed_recent_idx; DROP INDEX IF EXISTS events_unmatched_recent_idx;
--   DROP INDEX IF EXISTS jobs_kind_day_idx; DROP INDEX IF EXISTS jobs_kind_status_updated_idx; DROP INDEX IF EXISTS lemlist_campaign_leads_lead_idx;
CREATE INDEX IF NOT EXISTS events_feed_recent_idx ON events ((coalesce(event_at, pub_at, first_observed_at)) DESC) WHERE proven AND NOT is_historical_replay;
CREATE INDEX IF NOT EXISTS events_unmatched_recent_idx ON events (first_observed_at DESC NULLS LAST) WHERE subject_org_id IS NULL AND subject_name_raw IS NOT NULL;
CREATE INDEX IF NOT EXISTS jobs_kind_day_idx ON jobs (kind, (split_part(idempotency_key, ':', 3)));
CREATE INDEX IF NOT EXISTS jobs_kind_status_updated_idx ON jobs (kind, status, updated_at);
CREATE INDEX IF NOT EXISTS lemlist_campaign_leads_lead_idx ON lemlist_campaign_leads (lemlist_lead_id) WHERE lemlist_lead_id IS NOT NULL;
