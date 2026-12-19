-- Saved searches with alerts, and the daily brief a person switches on themselves (ri/saved_searches.py, api/saved_searches_api.py).
-- saved_searches: one person's own view of Tenders, Buying signals, a followed competitor or a built-in alert. `filters` is the page's own
--   address (URL) state, so opening a saved search is navigating with it; `query` is the request the page sends with those filters, which
--   the alert lane runs through the page's own query code as that person. Alerts go to the person only, by email or Slack, when they chose so.
-- saved_search_alerts: every item a saved search has alerted (or found already there when it was saved: 'baseline'): at most once per
--   search. A row is claimed ('sending') before the message leaves, so a retried or crashed send never repeats an item. `item` holds the
--   few words of the message until it is sent, then it is cleared.
-- daily_brief_subscriptions: people who switched the daily brief on themselves, on top of the addresses in RI_DAILY_BRIEF_TO.
-- Rollback: DROP TABLE IF EXISTS saved_search_alerts; DROP TABLE IF EXISTS saved_searches; DROP TABLE IF EXISTS daily_brief_subscriptions;
CREATE TABLE IF NOT EXISTS saved_searches (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind text NOT NULL CHECK (kind IN ('tenders', 'signals', 'competitor', 'renewals')),
  name text NOT NULL CHECK (length(name) BETWEEN 1 AND 120),
  filters jsonb NOT NULL DEFAULT '{}'::jsonb,
  query jsonb NOT NULL DEFAULT '{}'::jsonb,
  channel text NOT NULL DEFAULT 'email' CHECK (channel IN ('email', 'slack', 'none')),
  cadence text NOT NULL DEFAULT 'daily' CHECK (cadence IN ('instant', 'daily', 'weekly')),
  builtin text CHECK (builtin IN ('wrote_to_us', 'icp_tender', 'competitor_trouble', 'contract_ending')),
  enabled boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  last_checked_at timestamptz,
  last_sent_at timestamptz,
  last_error text
);
CREATE UNIQUE INDEX IF NOT EXISTS saved_searches_builtin_uq ON saved_searches (user_id, builtin) WHERE builtin IS NOT NULL;
CREATE INDEX IF NOT EXISTS saved_searches_user_idx ON saved_searches (user_id);
CREATE INDEX IF NOT EXISTS saved_searches_due_idx ON saved_searches (last_checked_at) WHERE enabled AND channel <> 'none';

CREATE TABLE IF NOT EXISTS saved_search_alerts (
  saved_search_id uuid NOT NULL REFERENCES saved_searches(id) ON DELETE CASCADE,
  item_id text NOT NULL,
  status text NOT NULL CHECK (status IN ('baseline', 'pending', 'sending', 'sent', 'failed')),
  item jsonb,
  found_at timestamptz NOT NULL DEFAULT now(),
  sent_at timestamptz,
  attempts int NOT NULL DEFAULT 0,
  error text,
  PRIMARY KEY (saved_search_id, item_id)
);
CREATE INDEX IF NOT EXISTS saved_search_alerts_waiting_idx ON saved_search_alerts (saved_search_id) WHERE status IN ('pending', 'sending');

CREATE TABLE IF NOT EXISTS daily_brief_subscriptions (
  user_id uuid PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  subscribed_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE saved_searches ENABLE ROW LEVEL SECURITY;
ALTER TABLE saved_search_alerts ENABLE ROW LEVEL SECURITY;
ALTER TABLE daily_brief_subscriptions ENABLE ROW LEVEL SECURITY;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
    REVOKE ALL ON public.saved_searches, public.saved_search_alerts, public.daily_brief_subscriptions FROM anon;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
    REVOKE ALL ON public.saved_searches, public.saved_search_alerts, public.daily_brief_subscriptions FROM authenticated;
  END IF;
END $$;
