-- UK Companies House (ri/sources/companies_house.py): which registered company each UK target account is, and when its officers were last read.
-- The company number itself also goes into organization_identifiers (scheme COMPANIES_HOUSE), the table built for registry numbers; this
-- table keeps what the identifiers table cannot: a search that found no confident match (so it is not repeated for 30 days) and the date of
-- the last officers read (so each company is read again on its own cadence). Additive and safe to re-run.
CREATE TABLE IF NOT EXISTS companies_house_links (
  organization_id uuid PRIMARY KEY REFERENCES organizations(id) ON DELETE CASCADE,
  status text NOT NULL CHECK (status IN ('matched', 'no_match', 'ambiguous')),
  company_number text,
  company_name text,                          -- the registered name, as Companies House writes it
  basis text,                                 -- why it is a match (exact_name, exact_name_and_website, identifier) or why not
  checked_at timestamptz NOT NULL DEFAULT now(),
  officers_checked_at timestamptz,
  detail jsonb NOT NULL DEFAULT '{}'::jsonb,
  CONSTRAINT companies_house_links_number_check CHECK (status <> 'matched' OR company_number IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS companies_house_links_poll_idx ON companies_house_links (officers_checked_at NULLS FIRST) WHERE status = 'matched';
ALTER TABLE companies_house_links ENABLE ROW LEVEL SECURITY;

-- The source reads a slice every hour (the daily allowance spread over the day) and feeds MAN-01. Only an untouched seed row changes.
UPDATE sources SET poll_interval_s = 3600, signal_rule_ids = ARRAY['MAN-01']
 WHERE source_id = 'registry-companies-house' AND poll_interval_s = 86400;
