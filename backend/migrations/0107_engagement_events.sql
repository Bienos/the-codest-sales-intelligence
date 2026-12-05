-- Engagement signals from data we already hold (build 10 of docs/playbooks-into-the-platform-2026-12-05.md; 5 Dec 2026).
-- One more event type: first_party_engagement, made by ri/signals/engagement.py when someone who knows us engages: a Pipedrive deal entering
-- the "Webform MQL" stage (they wrote to us, rule REL-07), a reply labelled interested (REL-02), or a lead from a report download or a
-- webinar once its Pipedrive lead source is named (REL-01). The list is the one from 0097 (the newest before this) plus this type. Additive. Re-runnable.
SET LOCAL lock_timeout = '15s';
ALTER TABLE events DROP CONSTRAINT IF EXISTS events_event_type_check;
ALTER TABLE events ADD CONSTRAINT events_event_type_check CHECK (event_type = ANY (ARRAY[
 'procurement_published','procurement_amended','procurement_awarded','vendor_selected','implementation_launched','programme_announced','programme_completed',
 'integration_release','product_launch','engineering_job_opened','contractor_job_opened','job_closed','technology_leader_appointed','acquisition_announced',
 'funding_announced','supplier_panel_opened','supplier_panel_closed','regulatory_change','deadline_approaching','crm_buyer_response','relationship_changed',
 'negative_cancellation','programme_delayed','supplier_exit','market_launch','licence_granted','cost_programme','job_hard_to_fill','competitor_client_case',
 'competitor_in_trouble','job_mentions_external_vendor','first_party_engagement']));
CREATE INDEX IF NOT EXISTS events_engagement_person_idx ON events (subject_org_id, (attrs->>'person_id')) WHERE event_type = 'first_party_engagement';
