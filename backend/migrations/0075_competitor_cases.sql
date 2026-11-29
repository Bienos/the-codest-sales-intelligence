-- Competitor case studies read by the model (ri/competitor_cases.py): one row per case-study page of a tracked firm, with who the client
-- is, what was built and with which technologies, so the Competitors page can say what each firm builds, for whom and in which stack,
-- and so a named client that is one of our accounts shows that it already buys outsourced engineering. Additive and safe to re-run.
CREATE TABLE IF NOT EXISTS competitor_cases (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  competitor_key text NOT NULL REFERENCES competitors(key),
  url text NOT NULL CHECK (url LIKE 'https://%'),
  url_hash text NOT NULL,
  status text NOT NULL CHECK (status IN ('read', 'not_a_case', 'failed')),
  title text,
  client_name text,                         -- as the page names it; NULL when the page keeps the client anonymous
  client_described text,                    -- "a leading UK challenger bank" when the name is not given
  client_industry text,
  client_country char(2),
  finance boolean NOT NULL DEFAULT false,   -- banking, payments, insurance, lending, wealth, capital markets
  built text,                               -- one or two plain sentences: what they built or did
  services text[] NOT NULL DEFAULT '{}',
  technologies text[] NOT NULL DEFAULT '{}',   -- frameworks, databases, platforms, cloud
  languages text[] NOT NULL DEFAULT '{}',      -- programming languages only
  engagement text,                          -- team_extension | dedicated_team | fixed_scope | consulting | unknown
  team_size integer,
  duration_months integer,
  outcomes text[] NOT NULL DEFAULT '{}',
  year integer,                             -- the year the page gives for the work, when it gives one
  published_on date,                        -- the page's own publication date (JSON-LD datePublished or article:published_time)
  ongoing boolean NOT NULL DEFAULT false,   -- the page says the work continues ("2016–present"): a second-supplier play, not displacement
  quote text,                               -- an exact excerpt that names the client or the work, checked against the page
  score smallint,                           -- 0-10 from checkable factors (named client, date, specifics, age); see ri/competitor_cases.score
  confidence text CHECK (confidence IN ('high', 'medium', 'low')),
  organization_id uuid REFERENCES organizations(id),   -- the client, when it matches one of our accounts exactly
  content_hash text,
  model text,
  error text,
  first_seen_at timestamptz NOT NULL DEFAULT now(),
  read_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (competitor_key, url_hash)
);
CREATE INDEX IF NOT EXISTS competitor_cases_org_idx ON competitor_cases (organization_id) WHERE organization_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS competitor_cases_key_idx ON competitor_cases (competitor_key, read_at DESC);
ALTER TABLE competitor_cases ENABLE ROW LEVEL SECURITY;

-- The case-study reader remembers its last run per firm with the other checks.
ALTER TABLE competitor_watch DROP CONSTRAINT IF EXISTS competitor_watch_check_name_check;
ALTER TABLE competitor_watch ADD CONSTRAINT competitor_watch_check_name_check CHECK (check_name IN
  ('homepage','news','jobs','awards','sitemap','feed','gdelt','clutch','careers','krs','ch','tenders','aws','partners','cases'));
