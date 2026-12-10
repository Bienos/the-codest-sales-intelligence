-- Competitor checks: an attempt is not a success (docs/implementation/competitive-intelligence-v3-plan.md, M1.1). Before this, every check
-- stamped last_run_at whether it worked or failed, so a broken source looked fresh until its next cadence. These columns split the clocks:
--   last_attempt_at           when the check last ran, whatever happened (last_run_at keeps this meaning for older readers)
--   last_success_at           when it last returned usable data (complete or partial)
--   last_complete_success_at  when it last read its whole source (no page, part or sub-source failed)
--   completeness              outcome of the last attempt: complete | partial | failed
--   consecutive_failures      failed attempts in a row; drives the retry back-off
--   next_retry_at             after a failure: not retried before this (back-off with jitter); NULL after a success
-- Additive and re-runnable. The backfill credits a success only to rows whose last run had no error.
SET LOCAL lock_timeout = '15s';

ALTER TABLE competitor_watch ADD COLUMN IF NOT EXISTS last_attempt_at timestamptz;
ALTER TABLE competitor_watch ADD COLUMN IF NOT EXISTS last_success_at timestamptz;
ALTER TABLE competitor_watch ADD COLUMN IF NOT EXISTS last_complete_success_at timestamptz;
ALTER TABLE competitor_watch ADD COLUMN IF NOT EXISTS completeness text;
ALTER TABLE competitor_watch ADD COLUMN IF NOT EXISTS consecutive_failures integer NOT NULL DEFAULT 0;
ALTER TABLE competitor_watch ADD COLUMN IF NOT EXISTS next_retry_at timestamptz;

ALTER TABLE competitor_watch DROP CONSTRAINT IF EXISTS competitor_watch_completeness_check;
ALTER TABLE competitor_watch ADD CONSTRAINT competitor_watch_completeness_check
  CHECK (completeness IS NULL OR completeness IN ('complete', 'partial', 'failed'));

UPDATE competitor_watch SET
  last_attempt_at = coalesce(last_attempt_at, last_run_at),
  last_success_at = coalesce(last_success_at, CASE WHEN last_error IS NULL THEN last_run_at END),
  last_complete_success_at = coalesce(last_complete_success_at, CASE WHEN last_error IS NULL THEN last_run_at END),
  completeness = coalesce(completeness, CASE WHEN last_run_at IS NULL THEN NULL WHEN last_error IS NULL THEN 'complete' ELSE 'failed' END),
  consecutive_failures = CASE WHEN last_error IS NOT NULL AND consecutive_failures = 0 THEN 1 ELSE consecutive_failures END
WHERE last_attempt_at IS NULL AND last_run_at IS NOT NULL;

-- the rotation reads one check's rows ordered by how overdue they are
CREATE INDEX IF NOT EXISTS competitor_watch_check_success_idx ON competitor_watch (check_name, last_success_at NULLS FIRST);
