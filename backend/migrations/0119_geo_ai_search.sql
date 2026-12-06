-- AI Search & Brand Intelligence (GEO), pilot schema. Spec: docs/AI_SEARCH_BRAND_INTELLIGENCE_SPEC.md (sections 4, 5, 11); decision record
-- docs/architecture/adr/0007-geo-module.md. Additive: new tables only, nothing existing is changed. The module is switched off by default
-- (RI_GEO_ENABLED) and no paid call can run without RI_GEO_PAID_RUNS_ENABLED, provider keys, prices and a monthly cap.
--
-- Principles enforced here rather than in code where possible:
--   * prompt versions and raw provider responses are immutable (triggers); an approved panel's membership cannot change;
--   * one run per batch x prompt version x provider config x repetition; one mention / recommendation row per answer x brand x extractor;
--   * a valid answer has text; ranks start at 1; money is numeric and never negative; NULL means unknown, never zero.
-- Reversal (only before any measurement worth keeping): DROP TABLE geo_* CASCADE; DELETE FROM schema_migrations WHERE version='0119_geo_ai_search'.
SET LOCAL lock_timeout = '15s';

CREATE OR REPLACE FUNCTION geo_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION '% rows are immutable: create a new version instead', TG_TABLE_NAME;
END $$;

-- Brands: the target (us) and every firm an answer may name. Derived from the competitor tracker (competitors) by ri.geo.registry.
CREATE TABLE IF NOT EXISTS geo_brands (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  key text NOT NULL UNIQUE CHECK (key ~ '^[a-z0-9][a-z0-9-]{0,59}$'),
  name text NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
  is_target boolean NOT NULL DEFAULT false,
  official_domains text[] NOT NULL DEFAULT '{}',
  competitor_key text REFERENCES competitors(key) ON DELETE SET NULL,
  origin text NOT NULL DEFAULT 'tracker' CHECK (origin IN ('tracker', 'discovered', 'manual')),
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'retired')),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS geo_brands_one_target ON geo_brands ((true)) WHERE is_target;

CREATE TABLE IF NOT EXISTS geo_brand_aliases (
  brand_id uuid NOT NULL REFERENCES geo_brands(id) ON DELETE CASCADE,
  alias text NOT NULL CHECK (length(alias) BETWEEN 2 AND 200),
  case_sensitive boolean NOT NULL DEFAULT false,
  PRIMARY KEY (brand_id, alias)
);

-- Frozen peer cohorts for share-of-voice trends: a new membership is a new version, never an edit.
CREATE TABLE IF NOT EXISTS geo_peer_cohorts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  key text NOT NULL,
  version int NOT NULL CHECK (version >= 1),
  brand_keys text[] NOT NULL CHECK (cardinality(brand_keys) >= 2),
  note text,
  frozen_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (key, version)
);
CREATE OR REPLACE TRIGGER geo_peer_cohorts_frozen BEFORE UPDATE ON geo_peer_cohorts FOR EACH ROW EXECUTE FUNCTION geo_immutable();

-- Prompt registry: a stable logical prompt and its immutable versions (text and dimensions together).
CREATE TABLE IF NOT EXISTS geo_prompts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  code text NOT NULL UNIQUE CHECK (code ~ '^[A-Z][A-Z0-9-]{1,31}$'),
  kind text NOT NULL CHECK (kind IN ('commercial', 'branded', 'comparison', 'employer', 'discovery')),
  status text NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed', 'approved', 'rejected', 'retired')),
  provenance text NOT NULL CHECK (length(provenance) BETWEEN 1 AND 300),
  owner text,
  created_by text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  decided_by text,
  decided_at timestamptz
);

CREATE TABLE IF NOT EXISTS geo_prompt_versions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  prompt_id uuid NOT NULL REFERENCES geo_prompts(id) ON DELETE RESTRICT,
  version int NOT NULL CHECK (version >= 1),
  text text NOT NULL CHECK (length(text) BETWEEN 5 AND 2000),
  language text NOT NULL CHECK (language ~ '^[a-z]{2}$'),
  market text NOT NULL,
  cluster text NOT NULL,
  persona text,
  sector text,
  service text,
  stage text CHECK (stage IS NULL OR stage IN ('discovery', 'problem_investigation', 'solution_selection', 'vendor_shortlist', 'comparison',
                                                'due_diligence', 'procurement', 'employer', 'factual', 'industry_research', 'pricing', 'technical')),
  branded boolean NOT NULL,
  comparison_targets text[] NOT NULL DEFAULT '{}',
  ranking_intent boolean NOT NULL DEFAULT false,
  priority numeric(4,3) CHECK (priority IS NULL OR priority BETWEEN 0 AND 1),
  priority_inputs jsonb NOT NULL DEFAULT '{}',
  created_by text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (prompt_id, version)
);
CREATE OR REPLACE TRIGGER geo_prompt_versions_immutable BEFORE UPDATE ON geo_prompt_versions FOR EACH ROW EXECUTE FUNCTION geo_immutable();

-- Panels: a versioned set of prompt versions. Draft panels can change; an approved panel is frozen (only retired afterwards).
CREATE TABLE IF NOT EXISTS geo_panels (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  key text NOT NULL CHECK (key ~ '^[a-z0-9][a-z0-9-]{1,59}$'),
  version int NOT NULL CHECK (version >= 1),
  kind text NOT NULL CHECK (kind IN ('benchmark', 'branded', 'comparison', 'employer', 'discovery')),
  status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'approved', 'retired')),
  description text,
  cadence text NOT NULL DEFAULT 'manual' CHECK (cadence IN ('manual', 'daily', 'weekly')),
  created_by text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  approved_by text,
  approved_at timestamptz,
  UNIQUE (key, version),
  CHECK (status = 'draft' OR approved_by IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS geo_panel_members (
  panel_id uuid NOT NULL REFERENCES geo_panels(id) ON DELETE CASCADE,
  prompt_version_id uuid NOT NULL REFERENCES geo_prompt_versions(id) ON DELETE RESTRICT,
  weight numeric(8,4) NOT NULL DEFAULT 1 CHECK (weight > 0),
  stratum text NOT NULL,
  PRIMARY KEY (panel_id, prompt_version_id)
);
CREATE INDEX IF NOT EXISTS geo_panel_members_version ON geo_panel_members (prompt_version_id);

CREATE OR REPLACE FUNCTION geo_panel_frozen() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE st text;
BEGIN
  SELECT status INTO st FROM geo_panels WHERE id = coalesce(NEW.panel_id, OLD.panel_id);
  IF st IS NOT NULL AND st <> 'draft' THEN          -- NULL: the draft panel itself is being deleted (cascade)
    RAISE EXCEPTION 'panel % is %: its membership is frozen (create a new panel version)', coalesce(NEW.panel_id, OLD.panel_id), st;
  END IF;
  RETURN coalesce(NEW, OLD);
END $$;
CREATE OR REPLACE TRIGGER geo_panel_members_frozen BEFORE INSERT OR UPDATE OR DELETE ON geo_panel_members FOR EACH ROW EXECUTE FUNCTION geo_panel_frozen();

CREATE OR REPLACE FUNCTION geo_panel_status() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.status = 'approved' AND (NEW.status <> 'retired' OR NEW.key <> OLD.key OR NEW.version <> OLD.version OR NEW.kind <> OLD.kind) THEN
    RAISE EXCEPTION 'an approved panel can only be retired';
  END IF;
  IF OLD.status = 'retired' AND NEW.status <> 'retired' THEN
    RAISE EXCEPTION 'a retired panel stays retired';
  END IF;
  RETURN NEW;
END $$;
CREATE OR REPLACE TRIGGER geo_panels_status BEFORE UPDATE ON geo_panels FOR EACH ROW EXECUTE FUNCTION geo_panel_status();

-- Collection surface: provider x surface x model x mode x locale. Same settings => same row (config_hash), so series stay comparable.
CREATE TABLE IF NOT EXISTS geo_provider_configs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  provider text NOT NULL CHECK (provider IN ('anthropic', 'openai', 'gemini', 'perplexity', 'fixture')),
  surface text NOT NULL CHECK (surface IN ('api_model_only', 'api_grounded')),
  mode text NOT NULL CHECK (mode IN ('model_only', 'natural_search', 'forced_search')),
  model_id text NOT NULL,
  requested_locale text,
  settings jsonb NOT NULL DEFAULT '{}',
  config_hash text NOT NULL UNIQUE,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK ((mode = 'model_only') = (surface = 'api_model_only'))
);

-- Batches and runs (spec 12.2 lifecycle). A batch is one report cohort; its runs are executed in a stored random order.
CREATE TABLE IF NOT EXISTS geo_batches (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  panel_id uuid NOT NULL REFERENCES geo_panels(id) ON DELETE RESTRICT,
  cohort_id uuid REFERENCES geo_peer_cohorts(id) ON DELETE RESTRICT,
  purpose text NOT NULL CHECK (purpose IN ('benchmark', 'manual_test', 'smoke')),
  report_cohort text NOT NULL,
  repetitions int NOT NULL CHECK (repetitions BETWEEN 1 AND 10),
  provider_config_ids uuid[] NOT NULL CHECK (cardinality(provider_config_ids) >= 1),
  status text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'complete', 'canceled', 'blocked_budget', 'failed')),
  stop_reason text,
  estimate_usd numeric(12,4) CHECK (estimate_usd IS NULL OR estimate_usd >= 0),
  synthetic boolean NOT NULL DEFAULT false,
  seed bigint NOT NULL,
  requested_by text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  started_at timestamptz,
  finished_at timestamptz
);
CREATE INDEX IF NOT EXISTS geo_batches_created ON geo_batches (created_at DESC);

CREATE TABLE IF NOT EXISTS geo_runs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  batch_id uuid NOT NULL REFERENCES geo_batches(id) ON DELETE RESTRICT,
  prompt_version_id uuid NOT NULL REFERENCES geo_prompt_versions(id) ON DELETE RESTRICT,
  provider_config_id uuid NOT NULL REFERENCES geo_provider_configs(id) ON DELETE RESTRICT,
  repetition int NOT NULL CHECK (repetition >= 1),
  ord int NOT NULL,
  idempotency_key text NOT NULL UNIQUE,
  status text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'collected', 'extracted', 'rate_limited', 'retryable_failure',
                                                          'permanent_failure', 'uncertain', 'blocked_budget', 'canceled')),
  attempts int NOT NULL DEFAULT 0 CHECK (attempts >= 0),
  next_attempt_at timestamptz,
  est_cost_usd numeric(12,6) CHECK (est_cost_usd IS NULL OR est_cost_usd >= 0),
  cost_usd numeric(12,6) CHECK (cost_usd IS NULL OR cost_usd >= 0),
  cost_basis text,
  tokens_in int CHECK (tokens_in IS NULL OR tokens_in >= 0),
  tokens_out int CHECK (tokens_out IS NULL OR tokens_out >= 0),
  searches int CHECK (searches IS NULL OR searches >= 0),
  error_class text,
  error text,
  started_at timestamptz,
  finished_at timestamptz,
  UNIQUE (batch_id, prompt_version_id, provider_config_id, repetition)
);
CREATE INDEX IF NOT EXISTS geo_runs_batch_status ON geo_runs (batch_id, status, ord);
CREATE INDEX IF NOT EXISTS geo_runs_prompt_provider ON geo_runs (prompt_version_id, provider_config_id);

-- The provider's native response, as received. Never updated; deletion only by a retention policy.
CREATE TABLE IF NOT EXISTS geo_raw_responses (
  run_id uuid PRIMARY KEY REFERENCES geo_runs(id) ON DELETE RESTRICT,
  payload jsonb NOT NULL,
  payload_sha256 text NOT NULL CHECK (payload_sha256 ~ '^[0-9a-f]{64}$'),
  provider_response_id text,
  http_status int,
  adapter_version text NOT NULL,
  stored_at timestamptz NOT NULL DEFAULT now()
);
CREATE OR REPLACE TRIGGER geo_raw_responses_immutable BEFORE UPDATE ON geo_raw_responses FOR EACH ROW EXECUTE FUNCTION geo_immutable();

-- Normalized answer (one per run that reached the provider and came back).
CREATE TABLE IF NOT EXISTS geo_answers (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  run_id uuid NOT NULL UNIQUE REFERENCES geo_runs(id) ON DELETE RESTRICT,
  status text NOT NULL CHECK (status IN ('success', 'no_ai_answer', 'refused', 'partial', 'error')),
  valid boolean NOT NULL,
  invalid_reason text,
  text text,
  actual_model text,
  provider_response_id text,
  search_used boolean,
  exposed_queries text[],
  effective_locale text,
  fingerprint text,
  observed_at timestamptz NOT NULL,
  normalizer_version text NOT NULL,
  CHECK (NOT valid OR (text IS NOT NULL AND length(text) > 0)),
  CHECK (valid OR invalid_reason IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS geo_answers_observed ON geo_answers (observed_at);
CREATE INDEX IF NOT EXISTS geo_answers_fingerprint ON geo_answers (fingerprint);

-- Sources (citations). Gemini returns redirect links with the site's domain as the title: those are stored at domain precision.
CREATE TABLE IF NOT EXISTS geo_sources (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  canonical_url text NOT NULL UNIQUE,
  host text NOT NULL,
  registrable_domain text NOT NULL,
  precision text NOT NULL DEFAULT 'url' CHECK (precision IN ('url', 'domain')),
  source_type text NOT NULL,
  owner_brand_id uuid REFERENCES geo_brands(id) ON DELETE SET NULL,
  first_seen timestamptz NOT NULL DEFAULT now(),
  last_seen timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS geo_sources_domain ON geo_sources (registrable_domain);

CREATE TABLE IF NOT EXISTS geo_answer_sources (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  answer_id uuid NOT NULL REFERENCES geo_answers(id) ON DELETE CASCADE,
  source_id uuid NOT NULL REFERENCES geo_sources(id) ON DELETE RESTRICT,
  relation text NOT NULL CHECK (relation IN ('cited', 'retrieved', 'search_result')),
  original_url text NOT NULL,
  title text,
  text_start int,
  text_end int,
  ord int NOT NULL CHECK (ord >= 0),
  CHECK (text_start IS NULL OR (text_start >= 0 AND text_end >= text_start)),
  UNIQUE (answer_id, relation, ord)
);
CREATE INDEX IF NOT EXISTS geo_answer_sources_source ON geo_answer_sources (source_id);

-- Extraction: which extractor version read which answer, and what it found (answer x brand grain).
CREATE TABLE IF NOT EXISTS geo_extractions (
  answer_id uuid NOT NULL REFERENCES geo_answers(id) ON DELETE CASCADE,
  extractor_version text NOT NULL,
  method text NOT NULL CHECK (method IN ('rules', 'model')),
  detail jsonb NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (answer_id, extractor_version)
);

CREATE TABLE IF NOT EXISTS geo_mentions (
  answer_id uuid NOT NULL REFERENCES geo_answers(id) ON DELETE CASCADE,
  brand_id uuid NOT NULL REFERENCES geo_brands(id) ON DELETE RESTRICT,
  extractor_version text NOT NULL,
  spans jsonb NOT NULL,
  first_offset int NOT NULL CHECK (first_offset >= 0),
  PRIMARY KEY (answer_id, brand_id, extractor_version)
);
CREATE INDEX IF NOT EXISTS geo_mentions_brand ON geo_mentions (brand_id, extractor_version);

CREATE TABLE IF NOT EXISTS geo_recommendations (
  answer_id uuid NOT NULL REFERENCES geo_answers(id) ON DELETE CASCADE,
  brand_id uuid NOT NULL REFERENCES geo_brands(id) ON DELETE RESTRICT,
  extractor_version text NOT NULL,
  relation text NOT NULL CHECK (relation IN ('explicit', 'conditional', 'comparison', 'negative', 'incidental')),
  rank int CHECK (rank IS NULL OR rank >= 1),
  in_ordered_list boolean NOT NULL DEFAULT false,
  rationale text,
  confidence text NOT NULL CHECK (confidence IN ('high', 'low')),
  PRIMARY KEY (answer_id, brand_id, extractor_version)
);

-- A person's reading of an answer for one brand. The newest review overrides the extractor in metrics; the extractor rows are kept.
CREATE TABLE IF NOT EXISTS geo_reviews (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  answer_id uuid NOT NULL REFERENCES geo_answers(id) ON DELETE CASCADE,
  brand_id uuid NOT NULL REFERENCES geo_brands(id) ON DELETE RESTRICT,
  mentioned boolean NOT NULL,
  relation text CHECK (relation IS NULL OR relation IN ('explicit', 'conditional', 'comparison', 'negative', 'incidental')),
  rank int CHECK (rank IS NULL OR rank >= 1),
  note text CHECK (note IS NULL OR length(note) <= 1000),
  reviewer text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (mentioned OR (relation IS NULL AND rank IS NULL))
);
CREATE INDEX IF NOT EXISTS geo_reviews_answer ON geo_reviews (answer_id, brand_id, created_at DESC);

-- Headline metrics frozen when a batch completes (metric and extractor versions recorded; later extractors add rows, never rewrite).
CREATE TABLE IF NOT EXISTS geo_metric_snapshots (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  batch_id uuid NOT NULL REFERENCES geo_batches(id) ON DELETE CASCADE,
  metric text NOT NULL,
  metric_version text NOT NULL,
  extractor_version text NOT NULL,
  stratum jsonb NOT NULL DEFAULT '{}',
  numerator numeric,
  denominator numeric,
  value numeric,
  ci_low numeric,
  ci_high numeric,
  ci_method text,
  n_answers int NOT NULL DEFAULT 0,
  n_clusters int NOT NULL DEFAULT 0,
  coverage numeric,
  suppressed text,
  computed_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (batch_id, metric, metric_version, extractor_version, stratum)
);

-- Action Center: evidence-backed opportunities and their human workflow (spec 8.2). Generated only from measured gaps.
CREATE TABLE IF NOT EXISTS geo_opportunities (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  rule text NOT NULL,
  rule_version text NOT NULL,
  dedupe_key text NOT NULL UNIQUE,
  category text NOT NULL CHECK (category IN ('quick_win', 'content', 'authority', 'operational', 'product_led', 'sales_enablement', 'research')),
  title text NOT NULL,
  problem text NOT NULL,
  segment jsonb NOT NULL DEFAULT '{}',
  evidence jsonb NOT NULL,
  hypotheses jsonb NOT NULL DEFAULT '[]',
  alternatives jsonb NOT NULL DEFAULT '[]',
  priority_inputs jsonb NOT NULL,
  priority numeric(6,2) NOT NULL CHECK (priority >= 0),
  priority_band text NOT NULL CHECK (priority_band IN ('high', 'medium', 'low')),
  effort_range text,
  dependencies text[] NOT NULL DEFAULT '{}',
  owner_role text,
  recommended_change text NOT NULL,
  success_metrics jsonb NOT NULL DEFAULT '[]',
  guardrail_metrics jsonb NOT NULL DEFAULT '[]',
  test_design text,
  review_date date,
  status text NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed', 'reviewed', 'approved', 'planned', 'in_progress', 'implemented', 'measuring',
                                                            'closed', 'rejected')),
  assignee text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CHECK (jsonb_typeof(evidence) = 'object')
);
CREATE INDEX IF NOT EXISTS geo_opportunities_status ON geo_opportunities (status, priority DESC);

CREATE TABLE IF NOT EXISTS geo_opportunity_events (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  opportunity_id uuid NOT NULL REFERENCES geo_opportunities(id) ON DELETE CASCADE,
  from_status text,
  to_status text NOT NULL,
  actor text NOT NULL,
  note text CHECK (note IS NULL OR length(note) <= 2000),
  at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS geo_opportunity_events_opp ON geo_opportunity_events (opportunity_id, at);
