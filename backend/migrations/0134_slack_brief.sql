-- The team brief posted to Slack each working morning (notify/slack_brief.py) in the notification log.
ALTER TABLE notifications_sent DROP CONSTRAINT IF EXISTS notifications_sent_kind_check;
ALTER TABLE notifications_sent ADD CONSTRAINT notifications_sent_kind_check
  CHECK (kind IN ('daily_digest','urgent_tender','source_failure','competitor_digest','daily_brief','slack_brief'));
