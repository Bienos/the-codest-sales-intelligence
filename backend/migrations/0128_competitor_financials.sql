-- Competitor financials (docs/implementation/competitive-intelligence-v3-plan.md, Phase 4). Figures come only from official filings:
--
-- * competitor_legal_entities: the registered companies behind a tracked firm (Polish KRS numbers, UK Companies House numbers). Rows come
--   from the firm's profile (track.krs, track.ukCompany) or from a person. One company belongs to one firm. A company dropped from the
--   profile is retired, never deleted: its filings stay.
-- * competitor_filings: one row per filed annual statement read (a Polish e-sprawozdanie a person uploaded, or UK accounts in inline XBRL
--   from the Companies House document service): period, standalone or consolidated, layout, currency, the unit the document uses, the
--   document's SHA-256, the arithmetic checks it passed or failed, and a review state. Statements are not stored, only their hash.
-- * competitor_financials: the figures read from one filing, each with the column it came from (this year, the previous year as printed,
--   the previous year as restated), the value in the document's own unit, the amount in currency units, and the line it was read from.
-- * internal_benchmarks: our own provisional figures, entered by a person with the restricted permission and never seeded. Kept apart from
--   the competitor tables on purpose: they are not filings and never enter a peer distribution.
--
-- New tables only: a code rollback leaves them unused.
SET LOCAL lock_timeout = '15s';

CREATE TABLE IF NOT EXISTS competitor_legal_entities (
  id bigserial PRIMARY KEY,
  competitor_key text NOT NULL REFERENCES competitors(key) ON DELETE CASCADE,
  jurisdiction text NOT NULL CHECK (jurisdiction IN ('PL', 'GB')),
  registry_id text NOT NULL,
  role text NOT NULL CHECK (role IN ('main', 'group')),       -- main: the firm's own company; group: another company of the same group
  name text,
  source text NOT NULL CHECK (source IN ('profile', 'manual')),
  added_by text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  retired_at timestamptz,
  CONSTRAINT competitor_legal_entities_id_format CHECK (
    (jurisdiction = 'PL' AND registry_id ~ '^[0-9]{10}$') OR (jurisdiction = 'GB' AND registry_id ~ '^[0-9A-Z]{8}$')),
  UNIQUE (jurisdiction, registry_id)
);
CREATE INDEX IF NOT EXISTS competitor_legal_entities_firm_idx ON competitor_legal_entities (competitor_key);

CREATE TABLE IF NOT EXISTS competitor_filings (
  id bigserial PRIMARY KEY,
  entity_id bigint NOT NULL REFERENCES competitor_legal_entities(id) ON DELETE CASCADE,
  period_start date,                                          -- NULL when the document does not state it
  period_end date NOT NULL,
  full_year boolean NOT NULL,                                 -- twelve months to the day; only full years are compared
  scope text NOT NULL CHECK (scope IN ('standalone', 'consolidated')),
  layout text NOT NULL,                                       -- e.g. PL:inna/RZiSPor, GB:accounts-with-accounts-type-small
  standard text NOT NULL,                                     -- accounting framework as the document gives it
  currency char(3) NOT NULL,
  unit_scale integer NOT NULL CHECK (unit_scale IN (1, 1000)),
  prepared_on date,
  filed_on date,                                              -- from the register, when it says
  audit text NOT NULL DEFAULT 'unknown' CHECK (audit IN ('audit_report_filed', 'unknown')),   -- an audit report on file, or nothing known (never 'not audited')
  source_kind text NOT NULL CHECK (source_kind IN ('upload', 'companies_house')),
  source_ref text,                                            -- the uploaded file name, or the Companies House transaction id
  source_url text,
  doc_sha256 text NOT NULL CHECK (doc_sha256 ~ '^[0-9a-f]{64}$'),
  doc_bytes integer CHECK (doc_bytes >= 0),
  status text NOT NULL CHECK (status IN ('valid', 'review', 'superseded', 'rejected')),
  checks jsonb NOT NULL DEFAULT '[]'::jsonb,
  warnings jsonb NOT NULL DEFAULT '[]'::jsonb,
  supersedes bigint REFERENCES competitor_filings(id) ON DELETE SET NULL,
  added_by text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  reviewed_by text,
  reviewed_at timestamptz,
  review_note text,
  CHECK (period_start IS NULL OR period_end >= period_start),
  UNIQUE (entity_id, doc_sha256)
);
CREATE INDEX IF NOT EXISTS competitor_filings_entity_period_idx ON competitor_filings (entity_id, period_end DESC);
CREATE UNIQUE INDEX IF NOT EXISTS competitor_filings_ch_ref_idx ON competitor_filings (entity_id, source_ref) WHERE source_kind = 'companies_house';

CREATE TABLE IF NOT EXISTS competitor_financials (
  id bigserial PRIMARY KEY,
  filing_id bigint NOT NULL REFERENCES competitor_filings(id) ON DELETE CASCADE,
  metric text NOT NULL CHECK (metric IN ('revenue', 'revenue_total', 'operating_profit', 'net_profit', 'total_assets', 'equity',
                                         'liabilities', 'cash', 'employees_avg')),
  col text NOT NULL CHECK (col IN ('current', 'prior', 'prior_restated')),
  period_start date,
  period_end date NOT NULL,
  value numeric(20, 2) NOT NULL,                              -- as printed, in the document's unit
  amount numeric(24, 2) NOT NULL,                             -- in currency units (people for employees_avg)
  unit text NOT NULL,                                         -- the currency code, or 'people'
  derived boolean NOT NULL DEFAULT false,                     -- computed from printed lines; ref holds the formula
  ref text NOT NULL,                                          -- where the figure is in the document
  excerpt text,                                               -- the printed text
  UNIQUE (filing_id, metric, col)
);
CREATE INDEX IF NOT EXISTS competitor_financials_metric_idx ON competitor_financials (metric, period_end) WHERE col = 'current';

CREATE TABLE IF NOT EXISTS internal_benchmarks (
  id bigserial PRIMARY KEY,
  metric text NOT NULL CHECK (metric IN ('revenue', 'headcount')),
  value numeric(20, 2) NOT NULL CHECK (value >= 0),
  currency char(3),                                           -- revenue only
  period_label text NOT NULL,                                 -- as the owner gave it; the period may be unconfirmed
  period_end date,
  scope text NOT NULL CHECK (scope IN ('unconfirmed', 'standalone', 'group')),
  basis text,                                                 -- revenue basis, headcount definition
  confirmation text NOT NULL DEFAULT 'provisional' CHECK (confirmation IN ('provisional', 'confirmed')),
  source text NOT NULL,
  entered_by text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  retired_at timestamptz,
  CHECK ((metric = 'revenue') = (currency IS NOT NULL))
);
