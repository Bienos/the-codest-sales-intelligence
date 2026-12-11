-- Intelligence cards (Phase 6.3, ri/competitor_cards.py): one card per confirmed competitor move that may change something for us. A card
-- says what changed (the move), the evidence (its source, grade and date as precise as the source), why it matters (the reviewer's "So
-- what", never generated), what is unknown, one recommended next action from a fixed list, who owns the decision, its review state and
-- when it expires. Cards never send outreach and never write to the CRM: an owner accepts, dismisses or closes them by hand.
-- Feedback (useful / incorrect / duplicate / irrelevant / action taken) goes into the existing feedback table with
-- target_type 'competitor_card', one vote per person per card.
-- Additive. Rollback: DROP TABLE competitor_cards; DELETE FROM feedback WHERE target_type = 'competitor_card';
CREATE TABLE IF NOT EXISTS competitor_cards (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  move_id uuid NOT NULL UNIQUE REFERENCES competitor_moves(id) ON DELETE CASCADE,
  competitor_key text NOT NULL REFERENCES competitors(key) ON DELETE CASCADE,
  action_type text NOT NULL CHECK (action_type IN ('investigate','monitor','create_proof_asset','update_battlecard','test_positioning',
                                                   'evaluate_offer','account_research','explore_partner')),
  unknowns text[] NOT NULL DEFAULT '{}',                 -- codes, e.g. source_reported, date_imprecise, no_buyer_signal (labels in the page)
  organization_id uuid REFERENCES organizations(id) ON DELETE SET NULL,   -- the account the move names, when it matches one exactly
  state text NOT NULL DEFAULT 'proposed' CHECK (state IN ('proposed','accepted','done','dismissed')),
  owner text,                                            -- the person who accepted it
  outcome text CHECK (outcome IS NULL OR char_length(outcome) <= 500),   -- what was done, written when it is closed
  decided_by text,
  decided_at timestamptz,
  rule_version text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz NOT NULL,
  CHECK (state = 'proposed' OR decided_by IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS competitor_cards_state_idx ON competitor_cards (state, created_at DESC);
CREATE INDEX IF NOT EXISTS competitor_cards_key_idx ON competitor_cards (competitor_key, created_at DESC);

DO $$
BEGIN
  EXECUTE 'ALTER TABLE public.competitor_cards ENABLE ROW LEVEL SECURITY';
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN EXECUTE 'REVOKE ALL ON public.competitor_cards FROM anon'; END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN EXECUTE 'REVOKE ALL ON public.competitor_cards FROM authenticated'; END IF;
END $$;
