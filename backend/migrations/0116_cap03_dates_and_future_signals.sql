-- Signal dates (docs/data-review-2026-12-05.md, findings 1 and 2).
--
-- 1. Hard-to-fill roles (CAP-03). The daily lane dated each event the day it noticed the ad, so every old ad in a newly read job board looked
--    like fresh news: CAP-03 made 60% of all signals, 1,087 of them on 2 Dec 2026 alone, mostly from ads open for months. An event is now
--    dated when the role BECAME hard to fill (signals.hiring.became_hard_to_fill): the day the repost was first seen, or the day the ad passed
--    30 days open, never after the day it was last seen. Its signal starts then and lapses 30 days later, as the rule says.
-- 2. A signal never starts in the future. An acquisition "completing on 31 December" or a launch "in March" gave a signal dated ahead, which
--    sorted above everything as the newest and aged backwards; it now starts the day it was made (signals.engine.evaluate does the same).
--
-- Nothing is deleted: lapsed signals become 'expired', as the daily expiry would make them.
SET LOCAL lock_timeout = '15s';

UPDATE events e
SET event_at = least(
        CASE WHEN coalesce((e.attrs->>'reposted')::boolean, false) THEN (e.attrs->>'first_seen_at')::timestamptz
             ELSE least(coalesce((e.attrs->>'posted_at')::timestamptz, (e.attrs->>'first_seen_at')::timestamptz),
                        (e.attrs->>'first_seen_at')::timestamptz) + interval '720 hours'
        END,
        coalesce(e.pub_at, e.event_at)),
    event_at_known = true
WHERE e.event_type = 'job_hard_to_fill' AND e.attrs ? 'first_seen_at' AND e.attrs->>'first_seen_at' IS NOT NULL;

UPDATE signals s
SET effective_from = e.event_at, expires_at = e.event_at + interval '720 hours'
FROM events e
WHERE e.id = s.event_id AND s.rule_id = 'CAP-03' AND e.event_type = 'job_hard_to_fill' AND e.event_at IS NOT NULL;

INSERT INTO audit_events(actor, operation, record_type, record_id, detail)
SELECT 'migration', 'signal_expired', 'signal', s.id::text,
       jsonb_build_object('reason', 'redated: the role became hard to fill more than 30 days ago', 'migration', '0116', 'effective_from', s.effective_from)
FROM signals s
WHERE s.rule_id = 'CAP-03' AND s.status = 'active' AND s.expires_at <= now();

UPDATE signals SET status = 'expired'
WHERE rule_id = 'CAP-03' AND status = 'active' AND expires_at <= now();

UPDATE signals SET effective_from = least(created_at, now())
WHERE effective_from > now();
