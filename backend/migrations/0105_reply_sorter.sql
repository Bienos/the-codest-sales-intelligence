-- Reply sorter (build 8 of docs/playbooks-into-the-platform-2026-12-05.md; AI 7).
--
-- reply_labels (0101) gains a third source: 'rule', a label the sorter's fixed rules set (an automatic away message, an explicit request
-- to stop, or the rules' guess when no AI key is set), next to 'model' (Claude Haiku) and 'person'. A person's label always wins: the
-- sorter only fills replies nobody labelled. The index serves the sorter's hourly look for replies without a label.
--
-- Additive. Re-runnable.
SET LOCAL lock_timeout = '15s';

ALTER TABLE reply_labels DROP CONSTRAINT IF EXISTS reply_labels_source_check;
ALTER TABLE reply_labels ADD CONSTRAINT reply_labels_source_check CHECK (source IN ('person', 'model', 'rule'));

CREATE INDEX IF NOT EXISTS lemlist_activities_reply_time_idx ON lemlist_activities (happened_at DESC)
  WHERE type IN ('emailsReplied', 'linkedinReplied');
