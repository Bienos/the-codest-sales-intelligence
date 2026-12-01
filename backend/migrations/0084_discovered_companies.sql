-- New companies found in the news become candidate accounts by themselves and are qualified by themselves (ri.identity.discovery), so the
-- platform keeps finding companies with buying signals beyond the 871 on the target list.
--
--  * origin:       'discovery' (found in a finding by the platform) or 'person' (added by a person on the Accounts page);
--  * sector_group: banks, insurers, payments, lending or markets (ri.tender_sector), from the name and what the finding says;
--  * decided_at / decided_by / reason: who qualified or rejected it, when, and the reason code (kept on a rejection);
--  * checks:       what the automatic qualification looked at (sector, country, size, signal) and the finding that found the company.
--
-- Nullable columns, or NOT NULL with a constant default: no table rewrite. Reversible by dropping the columns and the index.

ALTER TABLE new_company_candidates
  ADD COLUMN IF NOT EXISTS origin text NOT NULL DEFAULT 'discovery',
  ADD COLUMN IF NOT EXISTS sector_group text,
  ADD COLUMN IF NOT EXISTS decided_at timestamptz,
  ADD COLUMN IF NOT EXISTS decided_by text,
  ADD COLUMN IF NOT EXISTS reason text,
  ADD COLUMN IF NOT EXISTS checks jsonb NOT NULL DEFAULT '{}'::jsonb;

ALTER TABLE new_company_candidates DROP CONSTRAINT IF EXISTS new_company_candidates_origin_check;
ALTER TABLE new_company_candidates ADD CONSTRAINT new_company_candidates_origin_check CHECK (origin IN ('discovery', 'person'));

UPDATE new_company_candidates SET origin = 'person' WHERE icp_note LIKE 'Added by%';

-- the qualification lane takes the pending ones; the Buying signals page asks which companies were found in the last 30 days
CREATE INDEX IF NOT EXISTS new_company_candidates_status_idx ON new_company_candidates (status, created_at);

-- Findings about companies we do not know were tagged before the market could be read from the finding itself (its attributes, the company's
-- web address, a place named in the summary, the page's language: ri.geo). Tag the recent ones again; the scheduler's market_tagged lane does
-- it in batches of 1,500 (about 1,000 rows on 1 Dec 2026).
UPDATE events SET market_tagged_at = NULL
WHERE subject_org_id IS NULL AND lane = 'private' AND coalesce(market_tier, 'unknown') = 'unknown'
  AND first_observed_at > now() - interval '130 days';
