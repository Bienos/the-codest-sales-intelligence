-- Champion moved: past champions, checked monthly (build 5 of docs/playbooks-into-the-platform-2026-12-05.md).
--
-- 1. crm_deals.person_crm_id: the deal's contact person in Pipedrive, kept from the next sync on, so "the contact on a won deal" is known.
-- 2. A seller can mark someone a past champion (or not one, which wins over what Pipedrive says), with the client they championed us at.
-- 3. champion_checks: one row per monthly look-up of a past champion's current employer (provider, outcome, the company and title it
--    returned, credits). The look-up ships switched off (RI_CHAMPION_RECHECK_ENABLED) and is capped (RI_CHAMPION_RECHECK_MONTHLY_CAP).
-- Erasing a person removes their look-ups and the marks.
--
-- Additive. Re-runnable.
SET LOCAL lock_timeout = '15s';

ALTER TABLE crm_deals ADD COLUMN IF NOT EXISTS person_crm_id bigint;
CREATE INDEX IF NOT EXISTS crm_deals_person_idx ON crm_deals (person_crm_id) WHERE person_crm_id IS NOT NULL;

ALTER TABLE people ADD COLUMN IF NOT EXISTS champion_mark boolean;                 -- NULL: from Pipedrive; true: marked; false: not a champion
ALTER TABLE people ADD COLUMN IF NOT EXISTS champion_org_id uuid REFERENCES organizations(id) ON DELETE SET NULL;
ALTER TABLE people ADD COLUMN IF NOT EXISTS champion_set_by text;
ALTER TABLE people ADD COLUMN IF NOT EXISTS champion_set_at timestamptz;
ALTER TABLE people ADD COLUMN IF NOT EXISTS champion_checked_at timestamptz;

-- the monthly look-up's credits are capped like the other provider budgets
ALTER TABLE provider_budgets DROP CONSTRAINT IF EXISTS provider_budgets_kind_check;
ALTER TABLE provider_budgets ADD CONSTRAINT provider_budgets_kind_check
  CHECK (kind IN ('daily','monthly','hypothesis','contact_enrichment','assistant','champion_recheck'));

CREATE TABLE IF NOT EXISTS champion_checks (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  person_id       uuid NOT NULL REFERENCES people(id) ON DELETE CASCADE,
  checked_at      timestamptz NOT NULL DEFAULT now(),
  provider        text NOT NULL,
  outcome         text NOT NULL CHECK (outcome IN ('same', 'moved', 'moved_elsewhere', 'not_found', 'failed')),
  company_name    text,
  company_domain  text,
  title           text,
  organization_id uuid REFERENCES organizations(id) ON DELETE SET NULL,     -- the company, when it is one of ours
  credits         numeric NOT NULL DEFAULT 0,
  detail          jsonb NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX IF NOT EXISTS champion_checks_person_idx ON champion_checks (person_id, checked_at DESC);

CREATE OR REPLACE FUNCTION champion_erase_person() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  DELETE FROM champion_checks WHERE person_id = NEW.id;
  NEW.champion_mark := NULL;
  NEW.champion_org_id := NULL;
  NEW.champion_set_by := NULL;
  NEW.champion_set_at := NULL;
  NEW.champion_checked_at := NULL;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS champion_erase_on_erasure ON people;
CREATE TRIGGER champion_erase_on_erasure BEFORE UPDATE OF erased_at ON people
  FOR EACH ROW WHEN (OLD.erased_at IS NULL AND NEW.erased_at IS NOT NULL) EXECUTE FUNCTION champion_erase_person();
