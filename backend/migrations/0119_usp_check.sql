-- USP check (ri/usp_check.py): the words a candidate offer is searched by in research answers, competitor profiles, moves and case
-- studies, and our proof library. Empty means "use the linked offer's terms in rules/offers.yaml, else the candidate's name".
--
-- Additive. Re-runnable.
SET LOCAL lock_timeout = '15s';

ALTER TABLE offer_candidates ADD COLUMN IF NOT EXISTS usp_terms text[] NOT NULL DEFAULT '{}';
DO $$ BEGIN
  ALTER TABLE offer_candidates ADD CONSTRAINT offer_candidates_usp_terms_max CHECK (cardinality(usp_terms) <= 12);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
