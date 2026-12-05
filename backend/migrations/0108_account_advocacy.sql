-- Journey stage per account (build 11 of docs/playbooks-into-the-platform-2026-12-05.md; 5 Dec 2026).
-- The stage itself is worked out from data we already hold (ri/journey.py) and is not stored. The one thing no data source tells us is
-- whether a client speaks for us: a seller marks it here, as a reference, an introduction or a case study, with a note. Who set it and when
-- are kept here and in the audit log. Additive: new nullable columns. Re-runnable.
SET LOCAL lock_timeout = '15s';

ALTER TABLE organizations ADD COLUMN IF NOT EXISTS advocacy text;
ALTER TABLE organizations ADD COLUMN IF NOT EXISTS advocacy_note text;
ALTER TABLE organizations ADD COLUMN IF NOT EXISTS advocacy_set_by text;
ALTER TABLE organizations ADD COLUMN IF NOT EXISTS advocacy_set_at timestamptz;
DO $$ BEGIN
  ALTER TABLE organizations ADD CONSTRAINT organizations_advocacy_check CHECK (advocacy IN ('reference', 'intro', 'case_study'));
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
