-- Proof library seed (docs/experience-library.md -> rules/proof_seed.yaml).
--
-- The case studies we hold are loaded by `ri.cli seed` from a reviewed file. Each seeded row carries the stable key of its entry, so a seed
-- run updates its own rows and never adds a second copy. A row a person edited or withdrew (updated_by is no longer 'seed') is left alone.
--
-- Additive: one nullable column and a partial unique index. Re-runnable.
SET LOCAL lock_timeout = '15s';

ALTER TABLE proof_assets ADD COLUMN IF NOT EXISTS seed_key text;
CREATE UNIQUE INDEX IF NOT EXISTS proof_assets_seed_key ON proof_assets (seed_key) WHERE seed_key IS NOT NULL;
