# ADR-0007 AI Search & Brand Intelligence as a module of the monolith

Status: accepted for the pilot (2026-12-06). Spec: `docs/AI_SEARCH_BRAND_INTELLIGENCE_SPEC.md`. Plan: `docs/plans/geo-ai-search-implementation-plan.md`.

## Decisions

1. **Module, not a service.** Package `ri/aisearch/`, tables `geo_*`, routes `/api/geo/*` and `/geo/*`, in the existing image, queue and database (ADR-0001, ADR-0002). No new orchestration framework, graph database, object store or ORM: raw provider payloads are JSONB rows (a few KB each; ~1,200/week at full MVP scale), the source graph is relational.
2. **Supersedes build 15 (`ri/ai_visibility.py`).** Build 15 asks Claude only, keeps no raw payloads, has no confidence intervals and conflates mention with recommendation. GEO is a superset, so no second collector is added: build 15 stays off (as it already was) and read-only; the Market-trends tab points to `/geo`. Its code and tables are removed in a later change once the pilot is approved, because removal deletes its history.
3. **Deterministic extraction first.** Brand mentions and recommendation semantics come from a versioned rules extractor (`rules-1`), measured against an annotated gold set; low-confidence results go to a human review queue whose decision overrides the extractor without rewriting it. A model-based extractor (aspects, claims) is a later version behind the same tables and the same budget gate. Arithmetic is never done by a model.
4. **Metrics are computed from answer-level rows** (answer × brand grain, never via citation joins) and snapshotted per completed batch with metric and extractor versions, so a later extractor does not silently rewrite history.
5. **Spend is gated twice.** A GEO USD hard cap in `provider_budgets` (reserve before each call, settle with the provider's own usage, release on failure), plus the company Anthropic token cap for Anthropic calls. A provider without a configured price cannot run. Unknown outcomes (timeout after sending) are settled at the reservation and never retried blindly.
6. **Single tenant.** The platform has one company and no tenant column; isolation is by permission (`geo.read`, `geo.manage`, `geo.approve`).
7. **Fixtures only in development/test.** The fixture adapter is not registered in staging or production, and anything it produced is flagged `synthetic` and labelled in the UI.

8. **Naming and scheduling.** The package is `ri/aisearch/` because `ri/geo.py` (where a company is located) already exists; tables and routes keep the `geo_` prefix from the spec. Collection runs on the existing queue as one resumable `geo_batch` job per batch (slices of ~150 s, re-queued, lease-safe); the weekly benchmark is a scheduler lane `geo_benchmark` that does nothing unless `RI_GEO_SCHEDULE_ENABLED`, paid runs and a cap are all set.

## Consequences

* A merge to `main` deploys the migration and the (switched-off) module; paid collection still needs three explicit switches and a cap.
* Source page fetching (snapshots, claim entailment) waits for a fetcher with SSRF protection reviewed against spec §12.3.
