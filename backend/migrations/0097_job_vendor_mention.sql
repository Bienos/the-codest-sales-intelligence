-- A job ad that says the team works with an external engineering partner or vendor (4 Dec 2026, rule SRC-10).
-- The job readers already download each ad's text but kept only the title; they now keep the one sentence that names the outside
-- partner (phrase, sentence, language), never the whole ad. ri/signals/vendor_mention.py finds it and makes a job_mentions_external_vendor
-- event from it; the same event type can come from a job page found by the weekly web search (ri/discovery/vendor_job_search.py).
ALTER TABLE job_postings ADD COLUMN IF NOT EXISTS vendor_mention jsonb;

ALTER TABLE events DROP CONSTRAINT IF EXISTS events_event_type_check;
ALTER TABLE events ADD CONSTRAINT events_event_type_check CHECK (event_type = ANY (ARRAY[
 'procurement_published','procurement_amended','procurement_awarded','vendor_selected','implementation_launched','programme_announced','programme_completed',
 'integration_release','product_launch','engineering_job_opened','contractor_job_opened','job_closed','technology_leader_appointed','acquisition_announced',
 'funding_announced','supplier_panel_opened','supplier_panel_closed','regulatory_change','deadline_approaching','crm_buyer_response','relationship_changed',
 'negative_cancellation','programme_delayed','supplier_exit','market_launch','licence_granted','cost_programme','job_hard_to_fill','competitor_client_case',
 'competitor_in_trouble','job_mentions_external_vendor']));
