-- Two more workbooks can be uploaded: C, the Global lead database (ACCOUNTS / LEADS / BUYING SIGNALS joined by Account ID), and D, the
-- Tier 1 research workbook (priority accounts, deep buying signals, buying committee, research archive). See ri.sheets.contracts.
--
-- An upload can also be a dry run: the worker reads and matches the whole workbook inside a transaction it then rolls back, and keeps
-- only the summary (rows read per tab, accounts matched, companies that would be created, reviews, contacts, signals, duplicates).
--
-- A constant default and a nullable column: no table rewrite. The CHECK is swapped on a small table. Reversible by dropping the two
-- columns and restoring the old CHECK (only after deleting C and D uploads).

ALTER TABLE import_uploads DROP CONSTRAINT IF EXISTS import_uploads_workbook_key_check;
ALTER TABLE import_uploads ADD CONSTRAINT import_uploads_workbook_key_check CHECK (workbook_key IN ('A', 'B', 'C', 'D'));

ALTER TABLE import_uploads
  ADD COLUMN IF NOT EXISTS dry_run boolean NOT NULL DEFAULT false,
  ADD COLUMN IF NOT EXISTS dry_run_stats jsonb;
