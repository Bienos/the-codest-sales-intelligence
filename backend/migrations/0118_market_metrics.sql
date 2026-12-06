-- Market pulse history (ri/market_pulse.py). The collectors overwrite a rival's open roles, Clutch reviews and headcount on its profile, so
-- without a history there is no trend. One row per number per period: an ISO week ('2026-W49') for the weekly readings, a quarter-end date
-- ('2026-09-30') for revenue read from SEC filings. Small: about 250 rows a week.
--
-- Additive and re-runnable.
SET LOCAL lock_timeout = '15s';

CREATE TABLE IF NOT EXISTS market_metrics (
    metric text NOT NULL CHECK (metric ~ '^[a-z]+\.[a-z_]+$'),          -- rival.jobs, rival.reviews, rival.headcount, sec.revenue
    subject text NOT NULL CHECK (length(subject) BETWEEN 1 AND 80),     -- a competitor key or a stock ticker
    period text NOT NULL CHECK (period ~ '^[0-9]{4}-(W[0-9]{2}|[0-9]{2}-[0-9]{2})$'),
    value numeric NOT NULL,
    source_url text CHECK (source_url IS NULL OR source_url ~ '^https://'),
    taken_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (metric, subject, period)
);

DO $$
BEGIN
  EXECUTE 'ALTER TABLE public.market_metrics ENABLE ROW LEVEL SECURITY';
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN EXECUTE 'REVOKE ALL ON public.market_metrics FROM anon'; END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN EXECUTE 'REVOKE ALL ON public.market_metrics FROM authenticated'; END IF;
END $$;
