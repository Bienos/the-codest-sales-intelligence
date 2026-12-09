-- CI v3 Phase 5.2: discovery by web search (query families), next to the Phase 5.1 sources.
-- Each query is one row keyed by a fingerprint of what is sent; its runs, result counts and cost are kept so the yield of every query and
-- family can be compared and a query that stops finding new firms is asked less often. A firm a search finds is a candidate like any other,
-- with source 'search' and the query's fingerprint as the sighting's reference.
-- Rollback: DROP TABLE competitor_discovery_queries; DELETE FROM competitor_candidate_sightings WHERE source = 'search';
--           then restore the source check without 'search' (as in 0129); DELETE FROM provider_budgets WHERE kind = 'competitor_discovery'
--           and restore the kind check of 0103.

ALTER TABLE competitor_candidate_sightings DROP CONSTRAINT IF EXISTS competitor_candidate_sightings_source_check;
ALTER TABLE competitor_candidate_sightings ADD CONSTRAINT competitor_candidate_sightings_source_check
    CHECK (source IN ('supplier_edges', 'vendor_intel', 'awards', 'manual', 'search'));

-- the discovery search lane has a monthly cap of its own inside the shared Exa cap (as champion_recheck in 0103)
ALTER TABLE provider_budgets DROP CONSTRAINT IF EXISTS provider_budgets_kind_check;
ALTER TABLE provider_budgets ADD CONSTRAINT provider_budgets_kind_check
  CHECK (kind IN ('daily','monthly','hypothesis','contact_enrichment','assistant','champion_recheck','competitor_discovery'));

CREATE TABLE IF NOT EXISTS competitor_discovery_queries (
    fingerprint text PRIMARY KEY CHECK (fingerprint ~ '^[0-9a-f]{16}$'),
    family text NOT NULL CHECK (length(family) BETWEEN 2 AND 40),
    cell jsonb NOT NULL DEFAULT '{}'::jsonb,
    query text NOT NULL CHECK (length(query) BETWEEN 3 AND 300),
    provider text NOT NULL DEFAULT 'exa',
    params jsonb NOT NULL DEFAULT '{}'::jsonb,
    runs integer NOT NULL DEFAULT 0 CHECK (runs >= 0),
    ttl_days integer NOT NULL DEFAULT 30 CHECK (ttl_days BETWEEN 1 AND 365),
    last_run_at timestamptz,
    next_due_at timestamptz,
    last_results integer CHECK (last_results IS NULL OR last_results >= 0),
    last_new integer CHECK (last_new IS NULL OR last_new >= 0),
    last_cost_usd numeric(10, 4) CHECK (last_cost_usd IS NULL OR last_cost_usd >= 0),
    last_error text CHECK (last_error IS NULL OR length(last_error) <= 120),
    retired_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS competitor_discovery_queries_due ON competitor_discovery_queries (next_due_at NULLS FIRST) WHERE retired_at IS NULL;

ALTER TABLE competitor_discovery_queries ENABLE ROW LEVEL SECURITY;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN REVOKE ALL ON public.competitor_discovery_queries FROM anon; END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN REVOKE ALL ON public.competitor_discovery_queries FROM authenticated; END IF;
END $$;
