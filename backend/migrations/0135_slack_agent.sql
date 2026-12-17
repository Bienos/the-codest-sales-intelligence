-- The Slack agent (ri/slack_agent.py): events Slack has already delivered (it retries), and which assistant conversation a Slack chat belongs to.
CREATE TABLE IF NOT EXISTS slack_events_seen (
  event_id text PRIMARY KEY,
  seen_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS slack_conversations (
  channel text NOT NULL,
  thread_key text NOT NULL,                       -- the Slack thread's first message, or 'main' for a direct chat without threads
  conversation_id uuid NOT NULL REFERENCES assistant_conversations(id) ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (channel, thread_key)
);
ALTER TABLE slack_events_seen ENABLE ROW LEVEL SECURITY;
ALTER TABLE slack_conversations ENABLE ROW LEVEL SECURITY;
