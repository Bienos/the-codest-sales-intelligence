-- Competitor discovery (docs/implementation/competitive-intelligence-v3-plan.md, Phase 5.1). Firms we do not track yet, found in what we
-- already hold: suppliers named in verified findings, suppliers in account vendor research, and repeat winners of relevant public IT
-- contracts. One row per firm (its website's host when known, else its normalized name), every place it was seen, and the free check of its
-- own homepage that says whether it sells IT engineering services. A person promotes a candidate into the tracker, or rejects it with a
-- reason (a rejected firm is looked at again only when its revisit date passes). Nothing here is paid for.
-- Additive and re-runnable; rollback: DROP TABLE competitor_candidate_sightings, competitor_candidates (no other table refers to them).
SET LOCAL lock_timeout = '15s';

CREATE TABLE IF NOT EXISTS competitor_candidates (
    id bigserial PRIMARY KEY,
    name text NOT NULL CHECK (length(name) BETWEEN 2 AND 200),
    name_key text NOT NULL CHECK (length(name_key) >= 2),
    domain text CHECK (domain ~ '^[a-z0-9.-]+\.[a-z]{2,}$'),
    country text,
    status text NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'qualified', 'review', 'rejected', 'promoted', 'known')),
    reason text,
    attempts integer NOT NULL DEFAULT 0,
    revisit_at timestamptz,
    checked_at timestamptz,
    check_result jsonb,
    competitor_key text REFERENCES competitors(key) ON DELETE SET NULL,
    decided_by text,
    decided_at timestamptz,
    first_seen_at timestamptz NOT NULL DEFAULT now(),
    last_seen_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS competitor_candidates_domain_uq ON competitor_candidates (domain) WHERE domain IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS competitor_candidates_name_uq ON competitor_candidates (name_key) WHERE domain IS NULL;
CREATE INDEX IF NOT EXISTS competitor_candidates_status_idx ON competitor_candidates (status, revisit_at);

CREATE TABLE IF NOT EXISTS competitor_candidate_sightings (
    id bigserial PRIMARY KEY,
    candidate_id bigint NOT NULL REFERENCES competitor_candidates(id) ON DELETE CASCADE,
    source text NOT NULL CHECK (source IN ('supplier_edges', 'vendor_intel', 'awards', 'manual')),
    source_ref text NOT NULL,
    url text,
    excerpt text CHECK (excerpt IS NULL OR length(excerpt) <= 400),
    seen_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (candidate_id, source, source_ref)
);
CREATE INDEX IF NOT EXISTS competitor_candidate_sightings_source_idx ON competitor_candidate_sightings (source);

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['competitor_candidates', 'competitor_candidate_sightings'] LOOP
    EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t);
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN EXECUTE format('REVOKE ALL ON public.%I FROM anon', t); END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN EXECUTE format('REVOKE ALL ON public.%I FROM authenticated', t); END IF;
  END LOOP;
END $$;
