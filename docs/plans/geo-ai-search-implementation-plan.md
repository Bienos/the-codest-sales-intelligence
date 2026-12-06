# AI Search & Brand Intelligence (GEO): repository audit and implementation plan

Date: 2026-12-06. Spec: [`docs/AI_SEARCH_BRAND_INTELLIGENCE_SPEC.md`](../AI_SEARCH_BRAND_INTELLIGENCE_SPEC.md) (v1.0). Decision record:
[ADR-0007](../architecture/adr/0007-geo-module.md). Branch: `claude/dazzling-clarke-w9rfgt`. **Nothing here is deployed; paid runs stay off.**

---

## 1. Audit of the existing platform (GEO-001)

| Area | What exists | Consequence for GEO |
|---|---|---|
| Backend | FastAPI modular monolith, package `ri` (ADR-0001). Plain psycopg 3, no ORM; `q1`/`qa` helpers; one `register(app)` per API module (`ri/api/app.py`). | New package `ri/aisearch/` + `ri/api/geo_api.py`, same style. No SQLAlchemy/Alembic (the spec's suggestion does not match the repo). |
| Database | PostgreSQL 16 (Supabase in production). Numbered SQL migrations `backend/migrations/NNNN_*.sql`, checksummed, forward-only, run on every API start (`ri.cli migrate`). | One additive migration `0119_geo_ai_search.sql`. Reversal = a documented drop script (forward-only policy; tables are new and isolated). |
| Tenancy | Single company, single tenant. No `tenant_id` anywhere. | No workspace column (it would be decorative); isolation is by role. Recorded as a deviation. |
| Auth / RBAC | Google OIDC sessions; roles → permission sets in `ri/access.py`; `require(perm)` FastAPI dependency; dev tokens only in development/test. | New permissions `geo.read`, `geo.manage`, `geo.approve` mapped onto existing roles (spec's viewer/analyst/approver). |
| Workers | Postgres job queue with leases, idempotency keys, Retry-After, dead letters (`ri/jobs/queue.py`, ADR-0002). Handlers in `ri/jobs/handlers.py`; `own_transactions` for long jobs; 5-minute lease. | Job kind `geo_batch`: processes a slice of a batch, re-queues itself (the build-15 pattern). |
| Scheduler | Cron every 5 min, lanes with cadence/pause in `scheduler_lanes` (`ri/scheduler.py`). | Lane `geo_benchmark`, off unless `RI_GEO_SCHEDULE_ENABLED` (paid monitoring needs approval). |
| Spend control | `provider_budgets` + `budget_ledger` (reserve → settle → release, idempotent, hard cap; missing cap = 0) in `ri/budget.py`; per-call `provider_usage` in `ri/usage.py`; Anthropic monthly token cap. | Reused unchanged. GEO gets its own USD cap row (`provider='geo'`, `kind='monthly'`); Anthropic calls also respect the company token cap. |
| Secrets | Env / Render secret files via `read_secret`; Render env group `ri-secrets`. | `OPENAI_API_KEY`, `GEMINI_API_KEY`, `PERPLEXITY_API_KEY` read the same way; never stored or logged. |
| Audit | `audit()` table for admin actions. | Panel approvals, run submissions, action transitions, review decisions are audited. |
| Claims register | `rules/brand_claims.yaml` (usable / needs clearance / never), `proof_assets` (case studies with approved audience), `rules/codest_capabilities.yaml`. | This **is** the spec's verified-claims ledger foundation; GEO reads it instead of creating a parallel one. |
| Competitors | `competitors` table (tracked rivals, `is_us`, profile with URL + aliases) seeded from `rules/competitors_seed.json`. | GEO brands are seeded from it plus the spec's peer list; benchmark cohort frozen separately. |
| **Existing AI visibility (build 15)** | `ri/ai_visibility.py`, `/api/ai-visibility`, migration 0111, tab in Market trends. Quarterly, Claude-only, 30 questions, named/not-named, no raw payloads, no CIs, switched off. | Superseded by GEO (see ADR-0007). Kept read-only for now; the Market-trends tab now points to `/geo`. Remove after the pilot is approved. |
| Frontend | React 18 + TS + Vite, react-router 6, no chart library, CSS per page, `tr()` i18n with English fallback, `api()/post()` client. | Pages under `frontend/src/pages/geo/`, route `/geo/:view?`, inline SVG charts, CSS file `styles/geo.css`. |
| Tests / CI | pytest against a throw-away Postgres per session; ruff; frontend typecheck/build; Playwright UI check over every route with `visual/seed_sample.py`. | Unit + DB tests per component; provider fixtures recorded from documented response shapes; `/geo` routes added to the UI check. No live vendor calls in CI. |
| Deploy | Render; **every merge to `main` auto-deploys the API** and runs migrations. | Work stays on the feature branch; merge = production deploy, which needs owner approval. |

## 2. Scope of this increment

Functional narrow pilot = spec §14.3 MVP + the P1 items that make it actionable (citations, competitors, action center, drift).

| ID | Deliverable | What was built (all done unless marked) |
|---|---|---|
| GEO-001 | Audit | This document |
| GEO-002 | Feature flag, migration, core entities | `RI_GEO_ENABLED`, `0119_geo_ai_search.sql`, permissions |
| GEO-003 | Prompt registry, immutable versions, panels, approval, 120 seeds | Seeds load as **proposed**, panels as **draft**; approval is a person's action |
| GEO-004 | Adapter contract + fixture adapter | Typed `RunRequest`/`RunResult`; fixture adapter only in development/test |
| GEO-005 | OpenAI Responses adapter (web search) | Implemented against documented response shape; **disabled** until key, price and approval |
| GEO-006 | Second adapter | Anthropic (key already held by the company), plus Gemini and Perplexity adapters behind the same contract, each disabled until configured |
| GEO-007 | Durable queue + budget gate | `geo_batch` jobs, randomized order, retry/backoff, uncertain-spend handling, USD hard cap |
| GEO-008 | Immutable raw storage, normalization, replay | `geo_raw_responses` (DB trigger blocks update/delete), re-extraction by extractor version |
| GEO-009 | Brand/recommendation extraction, gold set, review queue | Deterministic extractor `rules-1`, annotated fixture gold set with P/R/F1 test, human review overrides |
| GEO-010 | Metric engine | Answer-level metrics, Wilson CI, prompt-cluster bootstrap, CAV, per-batch snapshots |
| GEO-011 | Overview + answer drilldown | `/geo`, `/geo/answers/:id` |
| GEO-012 | Citations, canonical URLs, source explorer | URL canonicalization + PSL domains + source taxonomy; **page fetching/snapshots deferred** (needs SSRF-hardened fetcher review) |
| GEO-013 | Competitor cohort + discovered brands | Frozen cohort v1; share of voice, shortlist share, co-occurrence |
| GEO-014 | Aspect sentiment / verified claims | **Deferred** (needs a model extractor + real gold set). Negative-wording mentions already feed a `negative_mention` action card |
| GEO-016 | Source gap rules + Action Center | Deterministic gap rules → opportunity cards with full spec §8.2 fields; approval workflow |
| GEO-017 | Drift alerts | Batch-vs-batch paired prompt-cluster bootstrap with Benjamini–Hochberg; changes under 5 pp or with too few clusters are not flagged |
| GEO-018+ | SEO crawler, experiments, discovery, attribution, briefs | Not started (P2/P3) |

## 3. Design summary

```
rules/geo_prompts.yaml ─► geo_prompts / geo_prompt_versions ─► geo_panels (draft → approved, frozen)
                                                         │
POST /api/geo/batches/estimate ─► POST /api/geo/batches (confirm, cap) ─► geo_batches + geo_runs (randomized)
                                                         │  job geo_batch (slice, re-queue)
                       budget.reserve (geo USD cap [+ Anthropic tokens]) ─► adapter.execute
                                                         │
             geo_raw_responses (immutable) ─► normalize ─► geo_answers, geo_sources, geo_answer_sources
                                                         │
                                   extractor rules-1 ─► geo_mentions, geo_recommendations (+ review queue)
                                                         │
                      metrics (live, + snapshot at batch end) ─► overview / visibility / competitors / sources
                                                         │
                                       gap rules ─► geo_opportunities ─► workflow (approve needs geo.approve)
```

Key rules carried from the spec:

* Collection surfaces are never mixed: every metric is per provider config (surface + model + mode); cross-provider headlines use equal-provider aggregation and show the strata.
* Denominators exclude invalid answers (errors, refusals, empty), which are reported as coverage; "no brand" is a valid observation.
* Sample size is shown as answers **and** prompt clusters; segments below the thresholds are descriptive only.
* No metric, card or chart is shown from invented data: empty states explain missing coverage. Fixture data exists only in development/test and is labelled.
* Agents and rules propose; people approve. No publication, outreach or CRM write.

## 4. Safety switches (all default off / zero)

| Setting | Default | Effect |
|---|---|---|
| `RI_GEO_ENABLED` | off | Module visible (API answers 404 when off) |
| `RI_GEO_PAID_RUNS_ENABLED` | off | Any paid provider call. Off = estimates only |
| `RI_GEO_MONTHLY_CAP_USD` | 0 | Hard monthly cap; 0 = nothing paid runs |
| `RI_GEO_SCHEDULE_ENABLED` | off | Weekly benchmark of the approved panel (needs the two above) |
| `OPENAI_API_KEY` / `GEMINI_API_KEY` / `PERPLEXITY_API_KEY` | unset | Provider blocked without a key |
| `RI_GEO_<PROVIDER>_PRICE_IN_PER_MTOK` / `_OUT_` / `_PER_SEARCH` | unset | A provider with no configured price is blocked: spend cannot be gated without a price |

## 5. Open items needing the owner

1. Approve the pilot panel (30 prompts proposed in panel `pilot-30`) and the provider pair (suggested: Anthropic web search + OpenAI web search).
2. Provide keys and current list prices; set the monthly cap (spec proposes $150 for the pilot).
3. Run the staging smoke test (spec DoD 2) and annotate 150–250 real answers for the gold set (DoD 5).
4. Approve the merge to `main` (= production deploy).

## 6. Delivered in this increment (2026-12-06)

* Backend `ri/aisearch/` (providers, extract, stats, registry, collect, metrics, opportunities), API `ri/api/geo_api.py`, job `geo_batch`, scheduler lane `geo_benchmark` (weekly, only with all switches on), `ri.cli seed` loads the registry.
* Frontend `/geo/{overview,answers,competitors,sources,actions,review,prompts,runs}`; the Market-trends AI tab links there for people with `geo.read`.
* Tests `test_r123`–`test_r127` (extractor, statistics, adapters with recorded response shapes, collection pipeline incl. budget/retry/stale-run paths, registry, API + Action Center). UI check covers the eight pages on desktop/tablet/phone.
* Product guide: `docs/product/geo-ai-search.md`.

Not done: real provider calls (no keys/approval), the staging smoke test, the real gold set, page fetching (GEO-012 part), GEO-014, GEO-018+.
