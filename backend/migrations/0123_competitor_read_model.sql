-- Competitor read model (docs/implementation/competitive-intelligence-v3-plan.md, M1.6): a small precomputed row per firm and one overview
-- document, so the Competitors overview and the paginated list never build every profile, move, case and score on a person's click
-- (GET /api/competitors builds about 450 KB for 84 firms and grows with every firm). Rebuilt in the background (job competitor_readmodel)
-- only when an input changed (input watermark). Firm-level public facts only: nothing scoped to accounts or deals is stored here, so one
-- copy serves every reader. Additive and re-runnable; dropping both tables loses nothing that cannot be rebuilt.
SET LOCAL lock_timeout = '15s';

CREATE TABLE IF NOT EXISTS competitor_read_model (
    competitor_key text PRIMARY KEY REFERENCES competitors(key) ON DELETE CASCADE,
    name text NOT NULL,
    origin text NOT NULL,
    tier smallint NOT NULL CHECK (tier BETWEEN 1 AND 3),
    reference boolean NOT NULL DEFAULT false,
    overlap smallint CHECK (overlap BETWEEN 0 AND 100),
    item jsonb NOT NULL,                  -- the list row as the API returns it
    item_hash text NOT NULL,              -- a row is rewritten only when its content changed
    formula_version integer NOT NULL,
    computed_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS competitor_read_model_order_idx ON competitor_read_model (tier, name, competitor_key);
CREATE INDEX IF NOT EXISTS competitor_read_model_origin_idx ON competitor_read_model (origin, tier, name, competitor_key);

CREATE TABLE IF NOT EXISTS competitor_read_model_state (
    id boolean PRIMARY KEY DEFAULT true CHECK (id),     -- one row
    watermark text NOT NULL,              -- hash of the inputs it was built from; a different current hash means "stale, rebuild queued"
    formula_version integer NOT NULL,
    overview jsonb NOT NULL,
    firms integer NOT NULL,
    build_ms integer,
    computed_at timestamptz NOT NULL DEFAULT now()
);

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['competitor_read_model','competitor_read_model_state'] LOOP
    EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t);
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN EXECUTE format('REVOKE ALL ON public.%I FROM anon', t); END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN EXECUTE format('REVOKE ALL ON public.%I FROM authenticated', t); END IF;
  END LOOP;
END $$;
