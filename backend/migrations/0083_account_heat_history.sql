-- Heat history for "Who is lighting up": once a day, each target company's heat (0 to 100) and where the points came from, worked out
-- exactly as /api/buying-signals works it out (ri.heat_history.snapshot, scheduler lane heat_snapshot). The page compares today's heat
-- with the snapshot of 14 days ago ("+14 in 14 days", Rising fastest, Going cold). Only companies with a live high-intent signal get a
-- row; a company with no row on a snapshot day was cold that day. Rows older than 180 days are pruned by the same lane.
--
-- Additive: a new table only; reversible by dropping it.
CREATE TABLE IF NOT EXISTS account_heat_history (
  organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  day             date NOT NULL,
  score           smallint NOT NULL CHECK (score BETWEEN 0 AND 100),
  parts           jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(parts) = 'object'),   -- {kinds, core, strength, fresh, signals}
  families        smallint NOT NULL DEFAULT 0,
  news            smallint NOT NULL DEFAULT 0,
  taken_at        timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organization_id, day)
);
-- "the latest snapshot day between 14 and 28 days ago" and the prune both read by day
CREATE INDEX IF NOT EXISTS account_heat_history_day ON account_heat_history (day);

-- Same baseline as every other table: no access through the public REST roles.
DO $$
BEGIN
  ALTER TABLE public.account_heat_history ENABLE ROW LEVEL SECURITY;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN REVOKE ALL ON public.account_heat_history FROM anon; END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN REVOKE ALL ON public.account_heat_history FROM authenticated; END IF;
END $$;
