-- Competitor tracker: one snapshot of each firm's tier, overlap, map position and scorecard per quarter, so the map can show who moved and
-- the briefing can name movers (docs/competitor-tab-research-2026-12-05.md, section 5.3). Append-only: the first snapshot of a quarter is
-- kept and never rewritten. Additive and re-runnable.
SET LOCAL lock_timeout = '15s';

CREATE TABLE IF NOT EXISTS competitor_snapshots (
    competitor_key text NOT NULL REFERENCES competitors(key) ON DELETE CASCADE,
    quarter text NOT NULL CHECK (quarter ~ '^[0-9]{4}-Q[1-4]$'),
    tier smallint NOT NULL CHECK (tier BETWEEN 0 AND 3),
    overlap smallint CHECK (overlap BETWEEN 0 AND 100),
    pos_x real CHECK (pos_x BETWEEN 0 AND 10),
    pos_y real CHECK (pos_y BETWEEN 0 AND 10),
    score jsonb NOT NULL DEFAULT '{}'::jsonb,
    taken_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (competitor_key, quarter)
);
CREATE INDEX IF NOT EXISTS competitor_snapshots_quarter_idx ON competitor_snapshots (quarter);
