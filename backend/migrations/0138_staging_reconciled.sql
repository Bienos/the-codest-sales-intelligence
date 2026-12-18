-- Lead database import, 18 Dec 2026: a 37k-row upload was staged, then the worker ran out of memory while reconciling it in one
-- transaction, and nothing reached accounts or people. Reconcile now commits in batches and records each staged row it has handled here
-- (staging_sheet_rows itself is append-only), so a retry resumes, and a row staged by a run that died before reconciling it is not
-- mistaken for "unchanged" on the next import.
-- Rows of runs that finished (completed, paused for drift, or failed after reconciling) count as reconciled; rows of a run still marked
-- running stay unrecorded and are picked up again.
-- Rollback: DROP TABLE IF EXISTS staging_reconciled;
SET LOCAL lock_timeout = '30s';
CREATE TABLE IF NOT EXISTS staging_reconciled (
  staging_row_id bigint PRIMARY KEY REFERENCES staging_sheet_rows(id) ON DELETE CASCADE,
  reconciled_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE staging_reconciled ENABLE ROW LEVEL SECURITY;
INSERT INTO staging_reconciled(staging_row_id, reconciled_at)
SELECT s.id, coalesce(r.finished_at, s.observed_at) FROM staging_sheet_rows s JOIN import_runs r ON r.id = s.import_run_id
WHERE r.status <> 'running' ON CONFLICT DO NOTHING;
