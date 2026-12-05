-- Two tender checks that read everything to find nothing (production, Dec 2026).
--
-- 1. ri.tender_sector.classify_open runs before every Tenders, Today and calendar page and in the tender jobs. It found the notices to
--    classify by recomputing a checksum of each open notice's inputs (with its account's segment) and testing every one for software work:
--    1.5 s on average, 11.8 s at worst, 3,432 calls; and 1,240 open notices that are not software work were "due" forever, since only
--    software notices were ever classified. Now a notice carries the rules version it was classified under (sector_rules); triggers clear it
--    whenever an input changes (the notice's buyer name, linked account, CPV codes or the model's buyer_sector; the account's segment,
--    list segment, list eligibility or entity type), and classify_open reads only the notices without the current version, by index.
--    sector_basis is still written (the worker running the previous release keeps working until it is redeployed).
--
-- 2. ri.events.structured.backfill_procurement_events looks for notices without an event. events_notice_id_idx on attrs->>'notice_id'
--    found the rows but could not answer alone: each event's attrs was read to compare (4.8 s, 1,222 calls). The notice id is now a stored
--    column, so the anti-join is answered from its index.

-- Rewriting events and altering procurement_notices need a short exclusive lock, and the trigger on organizations a lock that waits for any
-- open transaction writing accounts (a workbook sync can keep one open for minutes). If a lock is not free in 15 s, give up (this deploy
-- fails and the previous release stays live) instead of queueing every reader behind this migration. The organizations trigger goes first,
-- so a failed attempt has not yet locked events or procurement_notices while it waited.
SET LOCAL lock_timeout = '15s';

-- ------------------------------------------------------------------ the account side of 1 (first: see above)
CREATE OR REPLACE FUNCTION ri_org_notice_sector_stale() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  UPDATE procurement_notices SET sector_rules = NULL
  WHERE buyer_org_id = NEW.id AND sector_rules IS NOT NULL AND status IN ('open', 'amended');
  RETURN NULL;
END $$;
DROP TRIGGER IF EXISTS organizations_notice_sector_stale ON organizations;
CREATE TRIGGER organizations_notice_sector_stale AFTER UPDATE OF segment, list_icp_segment, list_eligibility, entity_type ON organizations
  FOR EACH ROW WHEN (OLD.segment IS DISTINCT FROM NEW.segment OR OLD.list_icp_segment IS DISTINCT FROM NEW.list_icp_segment
                     OR OLD.list_eligibility IS DISTINCT FROM NEW.list_eligibility OR OLD.entity_type IS DISTINCT FROM NEW.entity_type)
  EXECUTE FUNCTION ri_org_notice_sector_stale();

-- ------------------------------------------------------------------ 2. events.notice_id
ALTER TABLE events ADD COLUMN IF NOT EXISTS notice_id text GENERATED ALWAYS AS (attrs->>'notice_id') STORED;
CREATE INDEX IF NOT EXISTS events_notice_id_col_idx ON events (notice_id) WHERE notice_id IS NOT NULL;

-- ------------------------------------------------------------------ 1. procurement_notices.sector_rules
ALTER TABLE procurement_notices ADD COLUMN IF NOT EXISTS sector_rules smallint;

-- Notices classified under the rules current at this migration (RULES_VERSION 3) with unchanged inputs keep their classification; every
-- other open notice is classified again on the next read.
UPDATE procurement_notices n SET sector_rules = 3
FROM procurement_notices x LEFT JOIN organizations o ON o.id = x.buyer_org_id
WHERE x.id = n.id AND n.status IN ('open', 'amended') AND n.sector_basis IS NOT NULL
  AND n.sector_basis = md5(concat_ws('|', '3'::text, x.buyer_name, x.buyer_org_id::text, o.segment, o.list_icp_segment, o.list_eligibility,
                                     o.entity_type, array_to_string(x.service_codes, ','), x.summary->>'buyer_sector'));

CREATE INDEX IF NOT EXISTS procurement_notices_sector_rules_idx ON procurement_notices (sector_rules) WHERE status IN ('open', 'amended');

-- A change to what the sector is made from clears the version, unless the writer is the classifier itself (it sets the version or basis).
CREATE OR REPLACE FUNCTION ri_notice_sector_stale() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.sector_rules IS DISTINCT FROM OLD.sector_rules OR NEW.sector_basis IS DISTINCT FROM OLD.sector_basis THEN
    RETURN NEW;
  END IF;
  IF NEW.buyer_name IS DISTINCT FROM OLD.buyer_name OR NEW.buyer_org_id IS DISTINCT FROM OLD.buyer_org_id
     OR NEW.service_codes IS DISTINCT FROM OLD.service_codes OR (NEW.summary->>'buyer_sector') IS DISTINCT FROM (OLD.summary->>'buyer_sector') THEN
    NEW.sector_rules := NULL;
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS procurement_notices_sector_stale ON procurement_notices;
CREATE TRIGGER procurement_notices_sector_stale BEFORE UPDATE ON procurement_notices
  FOR EACH ROW EXECUTE FUNCTION ri_notice_sector_stale();
