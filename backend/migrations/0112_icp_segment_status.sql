-- Build 16: ICP status per segment (Decision 7; docs/playbooks-into-the-platform-2026-12-05.md, GP 10). One row per segment once a manager
-- sets it: focus now, build next, research only or strategic track. No row means not decided yet. Additive and re-runnable.
SET LOCAL lock_timeout = '15s';

CREATE TABLE IF NOT EXISTS icp_segment_status (
    segment text PRIMARY KEY CHECK (segment IN ('fs', 'software', 'commerce', 'specialist', 'banks')),
    status text NOT NULL CHECK (status IN ('focus_now', 'build_next', 'research_only', 'strategic')),
    note text CHECK (note IS NULL OR length(note) <= 300),
    updated_by text NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now()
);
