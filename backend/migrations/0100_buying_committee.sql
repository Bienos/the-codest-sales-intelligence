-- Buying committee (build 2 of docs/playbooks-into-the-platform-2026-12-05.md).
--
-- 1. A seller can correct a person's part in the buying committee by hand: C champion, E economic buyer, G gatekeeper, V validator,
--    I influencer. The correction wins over what the job title says; who set it and when are kept here and in the audit log.
-- 2. A seller can put an account on hold as "do not pursue", with a reason: a subsidiary that cannot buy on its own (optionally naming the
--    parent that can), or a conflict with a client. The account then shows as tier 4, "Monitor", with that reason.
-- 3. Pipedrive activities are read per person to tell who we have met; an index on the person makes that one lookup per account.
--
-- Additive: new nullable columns and an index. Re-runnable.
SET LOCAL lock_timeout = '15s';

ALTER TABLE people ADD COLUMN IF NOT EXISTS committee_role_override text;
ALTER TABLE people ADD COLUMN IF NOT EXISTS committee_role_set_by text;
ALTER TABLE people ADD COLUMN IF NOT EXISTS committee_role_set_at timestamptz;
DO $$ BEGIN
  ALTER TABLE people ADD CONSTRAINT people_committee_role_override_check CHECK (committee_role_override IN ('C', 'E', 'G', 'V', 'I'));
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

ALTER TABLE organizations ADD COLUMN IF NOT EXISTS pursue_hold text;
ALTER TABLE organizations ADD COLUMN IF NOT EXISTS pursue_hold_reason text;
ALTER TABLE organizations ADD COLUMN IF NOT EXISTS pursue_hold_parent_id uuid REFERENCES organizations(id) ON DELETE SET NULL;
ALTER TABLE organizations ADD COLUMN IF NOT EXISTS pursue_hold_set_by text;
ALTER TABLE organizations ADD COLUMN IF NOT EXISTS pursue_hold_set_at timestamptz;
DO $$ BEGIN
  ALTER TABLE organizations ADD CONSTRAINT organizations_pursue_hold_check CHECK (pursue_hold IN ('subsidiary_cannot_buy', 'client_conflict'));
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN      -- a hold always says why
  ALTER TABLE organizations ADD CONSTRAINT organizations_pursue_hold_reason_check
    CHECK (pursue_hold IS NULL OR length(btrim(coalesce(pursue_hold_reason, ''))) > 0);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
CREATE INDEX IF NOT EXISTS organizations_pursue_hold_parent_idx ON organizations (pursue_hold_parent_id) WHERE pursue_hold_parent_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS crm_activities_person_idx ON crm_activities (crm_person_id) WHERE crm_person_id IS NOT NULL;
