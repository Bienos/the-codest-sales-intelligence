-- Offer matrix (build 7 of docs/playbooks-into-the-platform-2026-12-05.md; LG 13–14).
--
-- Candidate offers, each scored 1–5 by several people on strategic fit, dream outcome, likelihood of success, time to result, client
-- effort and how unique it is. One row per candidate, person and criterion; a score can cite research answers (build 3) as its evidence.
-- Strategic fit is the filter that comes first: the page sets aside a candidate that averages under 3 on it, whatever its other scores.
-- It feeds the entry-offer workshop (Decision 14). The four entry offers of rules/offers.yaml start as candidates.
--
-- Additive. Re-runnable.
SET LOCAL lock_timeout = '15s';

CREATE TABLE IF NOT EXISTS offer_candidates (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name         text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 120),
  description  text CHECK (description IS NULL OR length(description) <= 1000),
  offer_key    text CHECK (offer_key IS NULL OR offer_key ~ '^[a-z0-9_]{1,60}$'),   -- an offer or entry offer in rules/offers.yaml
  created_by   text NOT NULL,
  created_at   timestamptz NOT NULL DEFAULT now(),
  updated_at   timestamptz NOT NULL DEFAULT now(),
  archived_at  timestamptz
);
CREATE UNIQUE INDEX IF NOT EXISTS offer_candidates_name_uq ON offer_candidates (lower(btrim(name))) WHERE archived_at IS NULL;

CREATE TABLE IF NOT EXISTS offer_scores (
  candidate_id uuid NOT NULL REFERENCES offer_candidates(id) ON DELETE CASCADE,
  scorer       text NOT NULL,
  criterion    text NOT NULL CHECK (criterion IN ('strategic_fit', 'dream_outcome', 'likelihood', 'time_delay', 'client_effort', 'usp')),
  score        smallint NOT NULL CHECK (score BETWEEN 1 AND 5),
  note         text CHECK (note IS NULL OR length(note) <= 600),
  evidence     jsonb NOT NULL DEFAULT '[]'::jsonb                 -- [{"conversation_id": ..., "question_key": ...}], research answers
               CHECK (jsonb_typeof(evidence) = 'array' AND jsonb_array_length(evidence) <= 10),
  updated_at   timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (candidate_id, scorer, criterion)
);
CREATE INDEX IF NOT EXISTS offer_scores_scorer_idx ON offer_scores (scorer);

INSERT INTO offer_candidates (name, description, offer_key, created_by)
SELECT v.name, v.description, v.offer_key, 'system'
FROM (VALUES
  ('Rapid AI Prototyping', 'A paid prototype of one named workflow with its owner', 'rapid_ai_prototyping'),
  ('An evidence review', 'A short review of one workstream against the bank''s own acceptance criteria', 'evidence_review'),
  ('A short review for a new technology leader', 'A short look at how the team builds, reviews and tests, for a leader in their first months', 'leader_review'),
  ('A low-risk start', 'One engineer for a short, agreed period before a longer commitment', 'low_risk_start')
) AS v(name, description, offer_key)
WHERE NOT EXISTS (SELECT 1 FROM offer_candidates c WHERE lower(btrim(c.name)) = lower(btrim(v.name)) AND c.archived_at IS NULL);
