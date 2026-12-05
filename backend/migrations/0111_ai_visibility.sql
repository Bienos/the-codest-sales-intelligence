-- Build 15: AI-search visibility, checked quarterly (docs/playbooks-into-the-platform-2026-12-05.md; AI 4-5, section 9.4).
-- A check puts the fixed buyer questions (rules/ai_visibility.yaml) to Claude with web search several times each. One row per check and
-- one per answer: whether we were named, which tracked rivals were, and which pages were cited. Additive and re-runnable.
SET LOCAL lock_timeout = '15s';

CREATE TABLE IF NOT EXISTS ai_visibility_runs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    question_set_version text NOT NULL,
    model text NOT NULL,
    runs_per_question int NOT NULL CHECK (runs_per_question BETWEEN 1 AND 20),
    questions int NOT NULL CHECK (questions >= 0),
    status text NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'done', 'stopped')),
    stop_reason text,
    started_by text NOT NULL,
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz
);
CREATE INDEX IF NOT EXISTS ai_visibility_runs_started ON ai_visibility_runs (started_at DESC);
CREATE UNIQUE INDEX IF NOT EXISTS ai_visibility_one_running ON ai_visibility_runs ((true)) WHERE status = 'running';

CREATE TABLE IF NOT EXISTS ai_visibility_answers (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id uuid NOT NULL REFERENCES ai_visibility_runs(id) ON DELETE CASCADE,
    question_id text NOT NULL,
    attempt int NOT NULL CHECK (attempt >= 1),
    model text,
    named_us boolean NOT NULL DEFAULT false,
    our_position int CHECK (our_position IS NULL OR our_position >= 1),
    rivals text[] NOT NULL DEFAULT '{}',
    cited_urls text[] NOT NULL DEFAULT '{}',
    cited_us boolean NOT NULL DEFAULT false,
    searches int NOT NULL DEFAULT 0,
    cost_usd numeric(10,4),
    answer text,
    error text,
    asked_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (run_id, question_id, attempt)
);
