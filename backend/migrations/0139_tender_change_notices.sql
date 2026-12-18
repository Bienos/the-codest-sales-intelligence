-- TED change notices (eForms "change-notice-version-identifier") arrive as notices of their own, with a new publication number. Before this,
-- each became a second tender, and the original kept its old deadline: an extended tender could be closed as expired. Now a change is applied
-- to the original (ingest/pipeline.link_change) and the change notice itself is kept, 'superseded', pointing at it.
--   procedure_ref: the procedure both notices belong to (TED procedure-identifier); merged_into: the notice a superseded one was applied to.
-- Lists of open tenders read status 'open'/'amended' and so leave superseded rows out by themselves.
-- Re-runnable. The CHECK is replaced NOT VALID and validated after (a short lock; existing rows already satisfy it).
-- Rollback: UPDATE procurement_notices SET status='open' WHERE status='superseded'; then restore the old CHECK without 'superseded';
--           ALTER TABLE procurement_notices DROP COLUMN IF EXISTS merged_into, DROP COLUMN IF EXISTS procedure_ref;
ALTER TABLE procurement_notices ADD COLUMN IF NOT EXISTS procedure_ref text;
ALTER TABLE procurement_notices ADD COLUMN IF NOT EXISTS merged_into uuid REFERENCES procurement_notices(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS procurement_notices_procedure_idx ON procurement_notices (source_id, procedure_ref) WHERE procedure_ref IS NOT NULL;

ALTER TABLE procurement_notices DROP CONSTRAINT IF EXISTS procurement_notices_status_check;
ALTER TABLE procurement_notices ADD CONSTRAINT procurement_notices_status_check
  CHECK (status IN ('planning','open','amended','awarded','expired','cancelled','unknown','superseded')) NOT VALID;
ALTER TABLE procurement_notices VALIDATE CONSTRAINT procurement_notices_status_check;
