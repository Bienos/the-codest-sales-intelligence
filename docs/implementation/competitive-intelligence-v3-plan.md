# Competitive & Market Intelligence v3 — implementation plan

Approved scope and order of work for upgrading the competitor tracker into an evidence-driven market intelligence system. The master
specification is kept outside this repository (it holds internal company context); this file is the code-facing, sanitized plan.
**This repository is public: never commit internal benchmarks (headcount, revenue), rate cards, client or deal data, or credentials.**

Progress, commands run and results: [`competitive-intelligence-v3-progress.md`](competitive-intelligence-v3-progress.md).
Sources and their status: [`competitive-intelligence-v3-source-registry.md`](competitive-intelligence-v3-source-registry.md).

## Principles

- Reuse what works: Postgres job queue (`ri/jobs/queue.py`), hard-cap budgets (`ri/budget.py`), the public-address fetcher
  (`ri/sources/safe.py`), ATS adapters (`ri/sources/ats.py`, `ats_more.py`), identity resolver (`ri/identity/resolver.py`), move review queue.
- Additive migrations (expand → backfill → validate → switch reads → observe → optional contract). Legacy routes and data stay until parity.
- Evidence and inference are separate. Unknown is never zero. No invented metrics, dates or financials.
- No network call on a dashboard read; no transaction or lock held across a network call; background work never starves CRM/sales lanes.
- Paid collection stays off until the owner sets a budget; nothing new writes to the CRM or sends outreach.

## Phase 0 audit — findings (commit `dbffa45`)

| # | Finding | Where |
|---|---|---|
| 1 | Cadence mismatch: lane weekly, job key daily, per-firm 7 days, but per-run caps (12 homepages, 10 news, 10–15 per source) meant a full cycle of 84 firms took ~7 weeks | `scheduler.py`, `competitor_watch.py`, `competitor_sources.py` |
| 2 | Errors refreshed the "last run" clock: a failing source looked fresh; no success/complete distinction | `competitor_watch.remember` |
| 3 | Capped batches ordered by tier then name: the same firms were always skipped; one Exa error stopped news for every remaining firm | `_due_firms`, `news()` |
| 4 | Transactions open across network fetches (commit only per source step, up to 15 fetches × 20 s) | `competitor_sources.run_all` |
| 5 | One weekly job ran every source for every firm on the single background lane (shared with CRM/Lemlist syncs), with no lease renewal past 300 s | `cli.py` worker lanes, `jobs/queue.py` |
| 6 | Competitor careers uses a thin adapter (title/location only); the rich ATS adapters with job IDs and complete-listing flags are not used | `competitor_sources.ats_jobs` |
| 7 | Generic news query, no query cache | `competitor_watch.news` |
| 8 | Competitors keyed by text key, not linked to `organizations` | `competitors` table |
| 9 | `budget.settle` keeps `provider_budgets.spent` within the cap (DB invariant `reserved + spent <= cap`, migration 0002); the full actual charge is in `budget_ledger` (settle entry). Not a bug: cost reports must read the ledger, not `spent` | `budget.py` |
| 10 | `/api/competitors` ≈ 447 KB (EN) / 500 KB (PL) for 84 firms, built per request; grows linearly (~26 MB at 5,000) | `competitors.tracker` |
| 11 | Frontend: one big payload, no pagination/virtualization, hand-written `any` types | `Competitors.tsx` |

Also found and fixed in M1: the justjoin.it sitemap reader treated any failed part as "end of list", so an incomplete read under-counted
every firm and could raise false "cuts job ads" moves.

## Milestone 1 — protect the runtime (Phase 1 slice)

| Step | Change | Status |
|---|---|---|
| M1.1 | Migration 0122: attempt / success / complete-success clocks, completeness, failure count, retry time on `competitor_watch` (backfill credits success only to error-free rows) | done |
| M1.2 | Bookkeeping: failures back off (6 h doubling to 7 d, ±15% deterministic jitter), keep last good value, never move the success clock; partial = fresh but not complete; freshness API reports lateness from the last success | done |
| M1.3 | Fair rotation: most overdue relative to own cadence first; never-checked ranks as 2 cadences late (bounded aging); tier only breaks ties; news continues past one failed query, stops on budget/billing/auth/rate limit | done |
| M1.4 | Short transactions: every fetch/post/search is wrapped (`competitor_watch.guarded`) to commit before the network call | done |
| M1.5 | Split job: daily lane queues one `competitor_check` job per check, 20 min apart; long competitor jobs renew their lease, fenced on `claimed_by` (`queue.renew_lease`); `RI_COMPETITOR_WATCH_MODE=legacy` restores the single weekly job | done |
| M1.6 | Read model (migration 0123) + `GET /api/competitors/overview` and `GET /api/competitors/list?cursor&limit&tier&origin&q&late`; rebuilt by job `competitor_readmodel` only when the input watermark changes; built with an empty account scope | done |
| M1.7 | This plan, progress journal, source registry | done |

Exit gate: existing tests pass; new tests for failure clocks, fairness, no-network-in-transaction, idempotent check jobs, lease fencing,
partial sources, read model and API scope; overview ≤ 30 KB for 84 firms. Results in the progress journal.

Review of M1 (independent, read-only): tenders window freeze, ineffective lease fence, watermark gaps, error class, failure-count race,
provider stops charged to firms — all fixed with tests; daily lanes read a lean profile copy (27% of the bytes) to respect the egress guard.

## Phase 2 — evidence and identity (in progress)

| Step | Change | Status |
|---|---|---|
| 2.1 | Migration 0124 + `ri/competitor_identity.py`: link each firm to its company via the shared resolver (registry numbers; exact name + own website); review queue with candidates; link / reject / reset audited; `identity.manage` API; daily `identity` check | done |
| 2.2 | Append-only `competitor_observations` written where collectors set facts; profile facts become a projection; honest backfill | next |
| 2.3 | Source plan per firm × check (status, manual override) feeding coverage | planned |

## Next phases (each a reviewable slice, owner approval before production rollout)

- **Phase 1 remainder** — wire the overview/list endpoints into the Competitors page (Rivals list paginated, overview card), so the 450 KB
  payload is only fetched by views that still need it; Operations view of check coverage (late/failing/partial) from the read model;
  cost reporting from `budget_ledger` (true spend, including over-runs); record per-check job duration/outcome telemetry in Administration.
- **Phase 2 — evidence and identity** — link each competitor to a canonical `organizations` row via the existing resolver (legacy key kept
  as stable alias); source registry table (per firm × source: endpoint, rights, cadence, applicability, status); append-only observations
  (subject, predicate, typed value, period, evidence excerpt, document hash) alongside the profile JSON, with the profile becoming a projection.
- **Phase 3 — hiring vertical slice** — route competitor careers through `sources/ats.py`/`ats_more.py` (native job IDs, posted dates,
  complete-listing flag); per-job lifecycle (first/last seen, closed only after two complete scans without it); job history and drill-down.
- **Phase 4 — financial vertical slice** — KRS/eKRS and Companies House filings for mapped legal entities; exact units, currency, period,
  scope; restricted internal benchmark stored outside the public repo.
- **Phase 5 — discovery and continuous monitoring** — directory/query matrix, staged rollout 84 → 250 → 500 gated by quality, cost, performance.
- **Phase 6 — market and strategy** — cases/relationships, demand vs supply, growth journeys, interpretable scoring axes, action journal.
- **Phase 7 — UI consolidation** — five destinations, legacy redirects, Ask the Market over read models.
- **Phase 8 — scale** — 1,000 → 5,000+ firms after repeated load tests.

## Rollout and rollback (Milestone 1)

- Migrations 0122/0123 are additive and re-runnable; no data is dropped. The read-model tables can be dropped and rebuilt at any time.
- `RI_COMPETITOR_WATCH_MODE=legacy` (worker + scheduler env) returns to the single weekly `competitor_watch` job. The bookkeeping, fairness and
  short-transaction fixes apply in both modes.
- New endpoints are additive; `/api/competitors` and every existing route are unchanged.
- Production migration/deploy needs owner approval (render `ri-api` auto-deploys `main` and runs `migrate` on start).
