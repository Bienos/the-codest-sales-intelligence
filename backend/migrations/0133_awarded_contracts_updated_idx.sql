-- CI v3 Phase 7.4: the tracker, its digest and every rival page ask whether the public award winners changed (competitors.winner_keys).
-- The old fingerprint hashed every relevant award (23,748 rows, 1.7 s on production) on each read. max(updated_at) on this index is
-- one probe. Every write sets updated_at (the award upsert, the competitor award collector's insert by default, and the relevance
-- rescoring since this change), so a change to the winners always moves it.
-- 62k rows: a plain CREATE INDEX (each) holds writes to the table for about a second; only the award collectors write it.
-- The same pages then fetch the awards their tracked firms won (winners && the matched names): without an index that filters every
-- relevant award (0.8 s on production). A GIN index on the relevant awards' winners answers it directly.
-- Rollback: DROP INDEX IF EXISTS awarded_contracts_updated_idx; DROP INDEX IF EXISTS awarded_contracts_winners_idx;

CREATE INDEX IF NOT EXISTS awarded_contracts_updated_idx ON awarded_contracts (updated_at);
CREATE INDEX IF NOT EXISTS awarded_contracts_winners_idx ON awarded_contracts USING gin (winners) WHERE relevant;
