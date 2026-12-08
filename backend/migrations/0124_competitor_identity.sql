-- Competitor identity (docs/implementation/competitive-intelligence-v3-plan.md, Phase 2): each tracked firm links to its canonical company
-- in organizations, found by the shared resolver (ri/identity/resolver.py) from registry numbers and name + website (ri/competitor_identity.py).
--   organization_id   the linked company; set only while link_status = 'linked'; one firm per company
--   link_status       unlinked | linked | review (candidates wait for a person) | rejected (a person said the candidates are not this firm)
--   link_reason       why: registry_number, exact_name_and_website, manual, name_only, contradictory_ids, ...
--   link_candidates   companies proposed for review
--   link_rejected     companies a person said are not this firm: never proposed or linked again until a reset
--   link_checked_at   last automatic pass; linked_by: 'auto' or the person who decided
-- The text key stays the stable key for every other table and route. Additive and re-runnable; organizations is not changed.
SET LOCAL lock_timeout = '15s';

ALTER TABLE competitors ADD COLUMN IF NOT EXISTS organization_id uuid REFERENCES organizations(id);
ALTER TABLE competitors ADD COLUMN IF NOT EXISTS link_status text NOT NULL DEFAULT 'unlinked';
ALTER TABLE competitors ADD COLUMN IF NOT EXISTS link_reason text;
ALTER TABLE competitors ADD COLUMN IF NOT EXISTS link_candidates uuid[] NOT NULL DEFAULT '{}';
ALTER TABLE competitors ADD COLUMN IF NOT EXISTS link_rejected uuid[] NOT NULL DEFAULT '{}';
ALTER TABLE competitors ADD COLUMN IF NOT EXISTS link_checked_at timestamptz;
ALTER TABLE competitors ADD COLUMN IF NOT EXISTS linked_by text;

ALTER TABLE competitors DROP CONSTRAINT IF EXISTS competitors_link_status_check;
ALTER TABLE competitors ADD CONSTRAINT competitors_link_status_check
  CHECK (link_status IN ('unlinked', 'linked', 'review', 'rejected') AND (link_status = 'linked') = (organization_id IS NOT NULL));

CREATE UNIQUE INDEX IF NOT EXISTS competitors_organization_uidx ON competitors (organization_id) WHERE organization_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS competitors_link_status_idx ON competitors (link_status) WHERE link_status <> 'linked';
