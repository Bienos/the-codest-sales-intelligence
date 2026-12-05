-- Proof library matched to the prospect (build 14 of docs/playbooks-into-the-platform-2026-12-05.md; LG 9, GP 20, v2 A3).
--
-- The proof_assets table (0006) held a title, service tags and who may see it. A case study is now also indexed by what makes it fit a
-- prospect: the ICP segments it speaks to, the company sizes, the named systems (for example Temenos or Mambu) and the signals it answers
-- (signal rule ids such as CAP-01). Its wording for prospects comes only from the claims register (rules/brand_claims.yaml), by claim id:
-- no free text of a proof reaches a prospect. A short internal note says what the work was, for the seller. The client is named only
-- where the proof is cleared for clients (approved_audience 'external_approved', already enforced by 0006).
-- It ships empty: marketing adds the case studies.
--
-- Additive: new columns with defaults. Re-runnable.
SET LOCAL lock_timeout = '15s';

ALTER TABLE proof_assets ADD COLUMN IF NOT EXISTS segments text[] NOT NULL DEFAULT '{}';
ALTER TABLE proof_assets ADD COLUMN IF NOT EXISTS size_bands text[] NOT NULL DEFAULT '{}';
ALTER TABLE proof_assets ADD COLUMN IF NOT EXISTS named_systems text[] NOT NULL DEFAULT '{}';
ALTER TABLE proof_assets ADD COLUMN IF NOT EXISTS trigger_rules text[] NOT NULL DEFAULT '{}';
ALTER TABLE proof_assets ADD COLUMN IF NOT EXISTS claim_ids text[] NOT NULL DEFAULT '{}';
ALTER TABLE proof_assets ADD COLUMN IF NOT EXISTS internal_note text;
ALTER TABLE proof_assets ADD COLUMN IF NOT EXISTS created_by text;
ALTER TABLE proof_assets ADD COLUMN IF NOT EXISTS updated_by text;
ALTER TABLE proof_assets ADD COLUMN IF NOT EXISTS updated_at timestamptz;
ALTER TABLE proof_assets ADD COLUMN IF NOT EXISTS withdrawn_at timestamptz;
DO $$ BEGIN
  ALTER TABLE proof_assets ADD CONSTRAINT proof_assets_size_bands_check CHECK (size_bands <@ ARRAY['under_1000', '1000_4999', '5000_plus']::text[]);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN
  ALTER TABLE proof_assets ADD CONSTRAINT proof_assets_segments_check CHECK (segments <@ ARRAY['fs', 'software', 'commerce', 'specialist', 'banks']::text[]);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN
  ALTER TABLE proof_assets ADD CONSTRAINT proof_assets_internal_note_check CHECK (internal_note IS NULL OR length(internal_note) <= 1000);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
