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

## Phase 2 — evidence and identity

| Step | Change | Status |
|---|---|---|
| 2.1 | Migration 0124 + `ri/competitor_identity.py`: link each firm to its company via the shared resolver (registry numbers; exact name + own website); review queue with candidates; link / reject / reset audited; `identity.manage` API; daily `identity` check | done |
| 2.2 | Migration 0125 + `ri/competitor_observations.py`: append-only typed observations written wherever a fact is set (collectors, confirmed headline, a person's edit); seed/profile backfill with unknown read time; history API | done |
| 2.3 | Migration 0126 + `ri/competitor_sourceplan.py`: source plan per firm × check (active/missing/not_applicable/blocked/unsupported); switch-off with reason, honoured by every collector; coverage in the read model; ops API | done |

Not in Phase 2 (deliberately): a `competitor_legal_entities` table (comes with Phase 4 filings), switching page reads from the profile JSON to
observations (the profile stays the projection until a UI needs history), a canonical events table (moves keep that role for now).

## Phase 3 — hiring vertical slice (done 2026-12-08; see the progress journal)

Reuse, do not rebuild: the account side already has the job lifecycle — `job_postings` (provider, board, native job id, posted date,
first/last seen, open/closed), the source registry (`sources`, `source_health`, `monitoring_runs`), the ingest pipeline
(`ingest/pipeline.py`: upsert, close on an affirmative complete listing) and async ATS connectors with `complete_listing`
(`sources/ats.py`, `ats_more.py`: Lever, Greenhouse, Ashby, SmartRecruiters, Workday, Personio, Teamtailor, Recruitee, Workable).

| Step | Change |
|---|---|
| 3.1 | The competitor `careers` check reads `track.ats` boards with the account scan's readers (`ats_connectors()`) for due firms instead of `competitor_sources.ats_jobs` (kept for job systems without a shared reader: counts only). Built: no per-board `sources` row — the account scan reads boards the same way, without registering each one; documents for rival adverts are not stored |
| 3.2 | `job_postings.competitor_key` (nullable, indexed) so competitor jobs are attributable without an organization link; account job signals keep keying on `organization_id` only (no new account signals from rival boards) |
| 3.3 | Closure after N complete scans: `job_postings.missed_scans`; `close_unseen_jobs` closes when `missed_scans + 1 >= close_after_misses` (source config; default 1 = today's account behaviour; competitor boards 2); a job seen again resets the count; an incomplete or failed scan never counts |
| 3.4 | Role mix and counts from `job_postings` (open jobs per firm with first-seen / closed dates), observations `jobs.ats_open` with completeness, and the coverage qualifier (ATS complete vs NFJ page 1 vs justjoin.it sitemap — never summed as one total) |
| 3.5 | Moves: "hiring up/down" only from complete scans, against the previous complete scan; first scan is the baseline |

Gates: account-side job tests unchanged; a failed or partial scan closes nothing; replaying a scan is idempotent; egress per careers job bounded.

## Phase 4 — financial vertical slice (done 2026-12-08; see the progress journal)

Access verified before building (no undocumented bypass): the KRS API (`api-krs.ms.gov.pl`) is official and lists filed statements per
period (section 3) but not their figures; the register's document viewer (RDF) has no API and refuses automated reading, so Polish statements
come from a person's upload; Companies House documents come from the official document API with a key. Statement layouts were checked line
by line against the Ministry of Finance schemas (v1-0: annexes 1, 4, 5 and the consolidated structure, in złoty and in thousands).

| Step | Change |
|---|---|
| 4.1 | `competitor_legal_entities` (migration 0128): KRS and Companies House companies per firm, from `track.krs`/`track.ukCompany` (first KRS = the firm's own company) or added by a person; one company belongs to one firm; retired, never deleted |
| 4.2 | `ri/financials_pl.py`: e-sprawozdanie XML (plain, XAdES, ZIP) read with defusedxml (no DTD), layout per section, columns KwotaA/B/B1, unit (złoty or thousands), period, KRS; net sales, line A, operating and net profit, assets, equity, liabilities, cash; sum checks |
| 4.3 | `ri/financials_uk.py`: inline XBRL facts without dimensions, scale and sign, conflicts left out; filing history → document metadata → content, key never sent to the signed download link |
| 4.4 | `competitor_filings` / `competitor_financials`: document hash, layout, standard, unit, filing and audit facts from the register, review state, supersession; every figure with its column, line and printed text |
| 4.5 | History: YoY and margins only between matching full years (same company, scope, currency), restated comparatives shown next to the as-filed figure, CAGR; peer distributions per year/scope/currency with exclusions and coverage |
| 4.6 | Restricted internal benchmark (`internal_benchmarks`, permission `benchmark.internal`, admin only): never seeded, never in a distribution, compared only once confirmed for the same year, scope and currency; the audit trail never holds the value |

Gates: unit/scope/restatement tests, unknown stays unknown (micro statements have no net sales line; UK filleted accounts no P&L), no automated
download from RDF, no internal figures in the repository.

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
  - 5.1 (done 2026-12-09): candidates from data we hold (supplier edges, account vendor research, repeated public IT awards), free homepage
    check with quoted phrases, person-only promotion under `RI_COMPETITOR_UNIVERSE_MAX`, yield per source.
  - 5.2 (done 2026-12-09): 52 search query families (service × country, Polish and German synonyms) through Exa's low-cost mode, on a
    budget lane of their own (off until `RI_COMPETITOR_DISCOVERY_SEARCH_USD`), fingerprints, TTL that lengthens with low yield, yield per family.
  - 5.3: public directories — terms reviewed 2026-12-10: Clutch and the AWS Partner Finder forbid automated collection (not built;
    `RI_COMPETITOR_SOURCES_OFF` lets the owner stop the existing per-firm collectors), SoDA unreachable from here. Recall against a reference sample (the tracked firms) is measured and shown (2026-12-10).
    Left: staged rollout 84 → 250 → 500.
- **Phase 6 — market and strategy** — cases/relationships, demand vs supply, growth journeys, interpretable scoring axes, action journal.
- **Phase 7 — UI consolidation** — five destinations, legacy redirects, Ask the Market over read models.
- **Phase 8 — scale** — 1,000 → 5,000+ firms after repeated load tests.

## Rollout and rollback (Milestone 1)

- Migrations 0122/0123 are additive and re-runnable; no data is dropped. The read-model tables can be dropped and rebuilt at any time.
- `RI_COMPETITOR_WATCH_MODE=legacy` (worker + scheduler env) returns to the single weekly `competitor_watch` job. The bookkeeping, fairness and
  short-transaction fixes apply in both modes.
- New endpoints are additive; `/api/competitors` and every existing route are unchanged.
- Production migration/deploy needs owner approval (render `ri-api` auto-deploys `main` and runs `migrate` on start).
