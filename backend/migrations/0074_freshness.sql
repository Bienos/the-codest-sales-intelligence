-- Freshness promises (ri/freshness.py): the last state of each feed check, so an alert goes out once when a feed falls behind and once
-- when it recovers, never on every tick. Additive and safe to re-run.
CREATE TABLE IF NOT EXISTS freshness_state (
  key text PRIMARY KEY,
  state text NOT NULL CHECK (state IN ('ok', 'late', 'failing', 'unknown')),
  since timestamptz NOT NULL DEFAULT now(),        -- when it entered this state
  checked_at timestamptz NOT NULL DEFAULT now(),
  last_good_at timestamptz,
  detail jsonb NOT NULL DEFAULT '{}'::jsonb
);
ALTER TABLE freshness_state ENABLE ROW LEVEL SECURITY;
