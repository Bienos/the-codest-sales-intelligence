-- Saved signals: a shared list of buying signals the team marked as important finds (a star on Buying signals).
-- One row per item (the item key Today and Buying signals already use, e.g. signal:<company id>:<signal id>), whoever saved it first.
-- ``snapshot`` is what the page showed when it was saved, filled in by the server from the live item (never from the browser), so the find
-- stays readable after the signal's window ends or a tender closes. Who may see a row follows the reader's account scope, like the signal.
-- Additive and safe to re-run: one new table and two indexes.
-- Rollback: DROP TABLE IF EXISTS saved_signals;
CREATE TABLE IF NOT EXISTS saved_signals (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  item_key        text NOT NULL UNIQUE CHECK (char_length(item_key) <= 200),
  organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  kind            text NOT NULL CHECK (kind IN ('signal', 'tender', 'research')),
  signal_id       uuid REFERENCES signals(id) ON DELETE SET NULL,
  event_id        uuid REFERENCES events(id) ON DELETE SET NULL,
  rule_id         text,
  snapshot        jsonb NOT NULL,
  note            text CHECK (note IS NULL OR char_length(note) <= 500),
  saved_by        uuid REFERENCES users(id) ON DELETE SET NULL,
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS saved_signals_created_idx ON saved_signals (created_at DESC);
CREATE INDEX IF NOT EXISTS saved_signals_org_idx ON saved_signals (organization_id);

-- Same baseline as every other table: no access through the public REST roles.
DO $$
BEGIN
  EXECUTE 'ALTER TABLE public.saved_signals ENABLE ROW LEVEL SECURITY';
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN EXECUTE 'REVOKE ALL ON public.saved_signals FROM anon'; END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN EXECUTE 'REVOKE ALL ON public.saved_signals FROM authenticated'; END IF;
END $$;
