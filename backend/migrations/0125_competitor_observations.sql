-- Competitor observations (docs/implementation/competitive-intelligence-v3-plan.md, Phase 2.2): every fact a collector, a person or the seed
-- puts on a profile is also appended here, typed, with its own date precision and source. The profile JSON stays as the current projection
-- the pages read; this table is the history and the evidence. Append-only: a correction is a new row, never an update.
--   predicate     what was observed: headcount, revenue, ownership, hero, jobs.open, clutch.rating, clutch.reviews, roles.total, aws.tier ...
--   value_num     the number when the source gave one (never parsed out of prose); value_text the words as given
--   as_of         the date the value describes, only as precise as the source: YYYY, YYYY-MM or YYYY-MM-DD; NULL when unknown (never guessed)
--   observed_at   when it was read; NULL for facts carried over from older profiles, whose read time is unknown
--   fingerprint   identity of the fact (firm, predicate, as_of, source, value): recording the same fact twice is a no-op
-- Additive and re-runnable.
SET LOCAL lock_timeout = '15s';

CREATE TABLE IF NOT EXISTS competitor_observations (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    competitor_key text NOT NULL REFERENCES competitors(key) ON DELETE CASCADE,
    predicate text NOT NULL CHECK (predicate ~ '^[a-z][a-z0-9_.]{1,59}$'),
    value_num numeric,
    value_text text CHECK (value_text IS NULL OR length(value_text) <= 2000),
    unit text CHECK (unit IS NULL OR length(unit) <= 40),
    as_of text CHECK (as_of IS NULL OR as_of ~ '^[0-9]{4}(-[0-9]{2}(-[0-9]{2})?)?$'),
    observed_at timestamptz,
    source_url text CHECK (source_url IS NULL OR length(source_url) <= 2000),
    grade text CHECK (grade IS NULL OR grade IN ('official', 'reported', 'estimate')),
    excerpt text CHECK (excerpt IS NULL OR length(excerpt) <= 1000),
    extractor text NOT NULL CHECK (length(extractor) <= 80),
    extractor_version smallint NOT NULL DEFAULT 1,
    completeness text NOT NULL DEFAULT 'complete' CHECK (completeness IN ('complete', 'partial')),
    fingerprint text NOT NULL UNIQUE,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    CHECK (value_num IS NOT NULL OR value_text IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS competitor_observations_firm_idx ON competitor_observations (competitor_key, id DESC);
CREATE INDEX IF NOT EXISTS competitor_observations_predicate_idx ON competitor_observations (competitor_key, predicate, id DESC);

CREATE OR REPLACE FUNCTION competitor_observations_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'competitor_observations is append-only: record a new observation instead of changing one';
END $$;
DROP TRIGGER IF EXISTS competitor_observations_no_update ON competitor_observations;
CREATE TRIGGER competitor_observations_no_update BEFORE UPDATE ON competitor_observations
    FOR EACH ROW EXECUTE FUNCTION competitor_observations_append_only();

DO $$
BEGIN
  ALTER TABLE public.competitor_observations ENABLE ROW LEVEL SECURITY;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN REVOKE ALL ON public.competitor_observations FROM anon; END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN REVOKE ALL ON public.competitor_observations FROM authenticated; END IF;
END $$;
