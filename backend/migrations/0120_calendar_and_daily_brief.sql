-- Google Calendar as a personal connection (read-only, read live for the daily brief: no events are stored), and the daily brief email
-- in the notification log. A quiet day is recorded as 'skipped' so the brief is worked out at most once a day per person.
ALTER TABLE user_connections DROP CONSTRAINT IF EXISTS user_connections_provider_check;
ALTER TABLE user_connections ADD CONSTRAINT user_connections_provider_check CHECK (provider IN ('gmail', 'lemlist', 'bluedot', 'gcal'));

ALTER TABLE notifications_sent DROP CONSTRAINT IF EXISTS notifications_sent_kind_check;
ALTER TABLE notifications_sent ADD CONSTRAINT notifications_sent_kind_check
  CHECK (kind IN ('daily_digest','urgent_tender','source_failure','competitor_digest','daily_brief'));
ALTER TABLE notifications_sent DROP CONSTRAINT IF EXISTS notifications_sent_status_check;
ALTER TABLE notifications_sent ADD CONSTRAINT notifications_sent_status_check CHECK (status IN ('sent','failed','blocked','skipped'));
