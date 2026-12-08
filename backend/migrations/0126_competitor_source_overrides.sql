-- Competitor source plan (docs/implementation/competitive-intelligence-v3-plan.md, Phase 2.3). Which source each check reads for each firm is
-- worked out from the profile (ri/competitor_sourceplan.py: active, missing, not_applicable, blocked, unsupported). A person can switch a
-- source off for one firm with a reason (the site refuses automated reading, the firm has no such presence, the terms forbid it): the
-- collectors then skip it and coverage counts it as switched off rather than missing. Deleting the row switches it back. Changes are audited.
-- Additive and re-runnable.
SET LOCAL lock_timeout = '15s';

CREATE TABLE IF NOT EXISTS competitor_source_overrides (
    competitor_key text NOT NULL REFERENCES competitors(key) ON DELETE CASCADE,
    check_name text NOT NULL CHECK (check_name IN ('homepage', 'news', 'sitemap', 'feed', 'careers', 'clutch', 'krs', 'ch', 'aws', 'cases', 'gdelt')),
    status text NOT NULL CHECK (status IN ('not_applicable', 'blocked', 'unsupported')),
    reason text NOT NULL CHECK (length(reason) BETWEEN 3 AND 300),
    set_by text NOT NULL,
    set_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (competitor_key, check_name)
);
CREATE INDEX IF NOT EXISTS competitor_source_overrides_check_idx ON competitor_source_overrides (check_name);

DO $$
BEGIN
  ALTER TABLE public.competitor_source_overrides ENABLE ROW LEVEL SECURITY;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN REVOKE ALL ON public.competitor_source_overrides FROM anon; END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN REVOKE ALL ON public.competitor_source_overrides FROM authenticated; END IF;
END $$;
