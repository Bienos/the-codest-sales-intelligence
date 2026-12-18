-- The intelligence digest (notify/intel.py): which item each recipient was shown on which day, with its rule score.
-- Lets the morning email bring only new items (a tender closing soon is the one exception) and, later, ties ratings and CRM outcomes
-- to what was actually shown. Internal ids and scores only: no names or text are copied here.
-- Rollback: DROP TABLE IF EXISTS digest_items;
CREATE TABLE IF NOT EXISTS digest_items (
  day date NOT NULL,
  recipient text NOT NULL,
  kind text NOT NULL CHECK (kind IN ('tender', 'signal', 'move')),
  item_id text NOT NULL,
  score numeric,
  shown_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (recipient, kind, item_id, day)
);
CREATE INDEX IF NOT EXISTS digest_items_day_idx ON digest_items (day);
ALTER TABLE digest_items ENABLE ROW LEVEL SECURITY;
