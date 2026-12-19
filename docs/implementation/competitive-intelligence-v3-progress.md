# Competitive intelligence v3 — progress journal

Resume here after a break or a new session: read this file, then the [plan](competitive-intelligence-v3-plan.md), check `git status` and the
branch, and run the **next smallest task** below. Keep entries short; record only commands actually run and results actually seen.

## State

- Branch: `claude/optimistic-hamilton-kcxkc3` (restarted from `main` @ `783160e` after the merge).
- Phase: **4 — financials: slice 4.1–4.6 done** (legal entities, Polish statements by upload, UK accounts from Companies House, exact
  figures with history and restatements, peer distributions, restricted internal benchmark). Phases 2 and 3 done and reviewed.
  Phase 2–4 data is readable in the UI (Admin queues, identity, source plan; fact history and adverts on a rival).
  Phase 5.1 done: discovery of firms we do not track from data we already hold, promoted only by a person below the universe limit.
  Phase 5.2 done: web search query families for discovery, on a budget lane of their own, off until the owner sets it.
  Released to production 2026-12-10 (PR #78, merge 783160e): migrations 0122–0130 applied, web service and worker live, read model
  built and rebuilding, first daily split checks ran. `RI_COMPETITOR_SOURCES_OFF=aws,clutch` in effect; discovery search still off.
- Migrations added: `0122_competitor_watch_success.sql`, `0123_competitor_read_model.sql`, `0124_competitor_identity.sql`,
  `0125_competitor_observations.sql`, `0126_competitor_source_overrides.sql`, `0127_competitor_jobs.sql`,
  `0128_competitor_financials.sql`, `0129_competitor_discovery.sql`, `0130_competitor_discovery_search.sql` (additive; each re-runs on a migrated database without error; 0127's constraints validated).
- Feature switches: `RI_COMPETITOR_DISCOVERY_SEARCH_USD` (default 0 = off) is the monthly budget of discovery web search, inside
  the shared Exa cap; `RI_COMPETITOR_DISCOVERY_SEARCHES` (default 3, at most 20) its searches per day. `RI_COMPETITOR_DISCOVERY=0` turns the daily discovery check off; `RI_COMPETITOR_UNIVERSE_MAX` (default 250) caps
  the tracker for promotions. `RI_COMPETITOR_WATCH_MODE=legacy` → single weekly `competitor_watch` job (default: split daily `competitor_check` jobs).

## Next smallest task

0. (18 Dec 2026) Improvement plan Phase 2, after the Phase 1 fixes in the log: one search across accounts, signals, tenders, awards and
   competitors; saved searches with alerts; Today as the single to-do list (competitor moves at our accounts, market shift, the review
   queue); tender bid/no-bid with owner and deadline reminders (no CRM writes).
1. Financials in use (needs people, not code): upload the latest e-sprawozdanie of the 41 firms with a KRS company of their own (the
   review queue lists what the register shows as filed and not yet uploaded); set `COMPANIES_HOUSE_API_KEY` for UK accounts; the owner
   enters the internal benchmark through `PUT /api/internal/benchmark` once the figures are confirmed (never in the repository).
2. ~~Read paths for Phase 2–3 data in the UI~~ done 2026-12-08 (see the log). Left for Phase 7 consolidation: the observation history
   filtered by fact, and the internal benchmark entry form (`PUT /api/internal/benchmark` stays API-only until the owner wants a form).
3. Phase 1 remainder: ~~Competitors home on `/overview` + `/list`~~ done 2026-12-08. Left: (a) ~~per-firm endpoint for the rival page~~
   done 2026-12-09; ~~What changed, In our deals and Market map still load the whole tracker~~ done 2026-12-09 (each view, and Market
   trends' patterns and the admin method and review pages, reads the tracker cut to its fields); (b) ~~freshness strip~~ done 2026-12-09;
   (c) ~~compression~~ not needed: production answers through Render's Cloudflare edge, which already sends HTML, bundles and API JSON
   with Brotli (checked 2026-12-08 on the public page, a bundle and `/api/config`: `content-encoding: br`); only the local server is
   uncompressed; (d) ~~Operations view of check coverage, cost reporting from `budget_ledger`, per-check job telemetry~~ done 2026-12-08
   (Administration › Sources & data › Competitor checks).
4. Hiring follow-ups (not blocking): No Fluff Jobs as advert-by-advert history (each posting carries `reference` and `posted`); shared
   readers for Traffit, BambooHR and Breezy (6 firms on counts only).
5. Phase 5 — discovery and continuous monitoring: ~~5.1 candidates from data we hold~~ and ~~5.2 search query families~~ done
   2026-12-09. 5.3 directories: terms reviewed 2026-12-10, none usable now (see the log and the source registry). Next: (a) ~~the owner
   decides whether the existing `clutch` and `aws` collectors stay on~~ done 2026-12-10: both switched off in production; (b) the owner decides a discovery search budget (`RI_COMPETITOR_DISCOVERY_SEARCH_USD`; 52 queries at about $0.01
   each make a first full pass of about $0.50–1) and later reads the per-family yield; (c) SoDA's member list once its terms can be read;
   a Clutch API order or AWS consent if wanted; (d) ~~a reference sample to measure discovery recall~~ done 2026-12-10 (about 8% today, before web search runs); (e) staged rollout 84 → 250 → 500
   gated by the yield report, cost and the Operations view.

## Log

### 2026-12-08 — Phase 0 audit + Milestone 1

Baseline (before edits, commit `dbffa45`, local Postgres 16, Python 3.13):
- `pytest` competitor + scheduler + worker-memory files: **73 passed** (68 s).
- `ct.tracker()` on the 84-firm seed: 447 KB (EN) / 500 KB (PL); 36–96 ms locally (cold first call 96 ms). Local, near-empty DB: not production.

Changed (see plan table M1.1–M1.7):
- `backend/src/ri/competitor_watch.py` — attempt/success bookkeeping, back-off, `most_overdue`, `guarded`, `run_check`, split scheduling, mode switch, justjoin.it partial-read fix.
- `backend/src/ri/competitor_sources.py` — fair ordering, partial outcomes (careers, tenders, partners), tenders window from last complete read.
- `backend/src/ri/competitor_cases.py` — success-based due, fair ordering, guarded fetch, lease renewal.
- `backend/src/ri/competitor_freshness.py` — lateness from last success; `failing`/`partial`/`attempted` counts; per-check attempt/retry fields.
- `backend/src/ri/jobs/queue.py` — `renew_lease` (fenced on `claimed_by`), `LeaseLost`.
- `backend/src/ri/jobs/handlers.py` — `competitor_check`, `competitor_readmodel` handlers; lease renewal for competitor jobs.
- `backend/src/ri/scheduler.py` — `competitor_watch` lane daily (queues `competitor_check`), `competitor_cases` lane daily, new `competitor_readmodel` lane.
- `backend/src/ri/competitor_readmodel.py` (new), `backend/src/ri/api/competitors_api.py` (`/overview`, `/list`), `backend/src/ri/cli.py` (seed builds the read model).
- `frontend/src/pages/Competitors.tsx`, `frontend/src/locales/pl.json` — freshness table shows last success and incomplete reads.
- Tests: new `test_r123_competitor_runtime.py` (14), `test_r124_competitor_readmodel.py` (7); updated `test_r66` (lane contract: 12 small jobs a day; legacy weekly), `test_r71` (per-firm parsing tests run on the firm under test; ordering has its own tests), fake fetchers raise a 404 with a status like the real client.

Commands and results (after edits):
- `ruff check backend/src backend/tests --select F,E9,B --ignore B008,B904,B007` → All checks passed.
- `pytest` competitor + scheduler + worker-memory files + new files → 74 + 14 + 7 passed.
- Full backend suite (`pytest -q -n0 .`, 15 min) → **2884 passed, 1 failed**: `test_r84 ...slow_checks_run_weekly` — the egress guard pinned
  the competitor lanes to weekly. Resolved in the review entry below (not the reverted budget edit).
- `cd frontend && npm ci && npm run build` → built (tsc + vite) OK.
- Read model on the local 84-firm seed (20 runs each): overview p50 0.7 ms / 5.5 KB; list(50) p50 2.2 ms / 48 KB; list(200) p50 3.0 ms / 80 KB;
  `tracker()` p50 19.9 ms / 447 KB. Rebuild 139 ms (84 rows); unchanged inputs → skipped.

Decisions:
- Never-checked firms rank as 2 cadences overdue (aging bound) rather than strictly first, so a large intake of new firms cannot starve re-checks.
- Read model is built with an empty account scope; scoped data (where we meet them, head-to-head) stays on existing scoped endpoints.
- `budget.settle` left unchanged: `provider_budgets` enforces `reserved + spent <= cap`; true spend (incl. over-runs) is in `budget_ledger`.
- Cost: split mode runs checks on their configured cadence instead of ~1/7 of it. Free sources only, except Exa news (still per-firm cadence
  7 d tier 1 / 30 d tier 2, ≤ 10 searches a day, inside `RI_EXA_MONTHLY_CAP_USD`). Expected Exa searches ≈ (tier-1 firms × 4.3 + tier-2 firms × 1)
  a month — measure from `provider_usage` after deploy; not measured yet.

Not measured / not done:
- No production or staging measurement; no load test at 500/1,000/5,000 firms yet (Phase 8 gates).
- No live provider calls (all fixtures).
- UI visual check (`npm run check:ui`) not run in this session.

### 2026-12-08 — Milestone 1 independent review + fixes

An independent read-only review of `7043e7f` found (all verified against the code, then fixed with a regression test each):
- **High — tenders window could freeze.** It started at the last *complete* read and ran 14 days forward: a source failing every day kept
  re-reading the same old window and new notices were never fetched. Now the window always ends today (≤ `TENDER_WINDOW_DAYS` = 14), starts
  at the earliest day the last run could not read (`retry_from`), else one day before the last success; days older than the window are
  reported (`days_not_read`, partial), and a UK search that hits the 30-page cap is marked incomplete. Outcome counts answered requests
  (an empty answer is a complete read of nothing).
- **Medium — lease fence ineffective.** `LeaseLost` was an `Exception`, so collectors' per-firm `except Exception` swallowed it and marked
  every remaining firm failed; `complete`/`fail` were not fenced. Now `LeaseLost` is a `BaseException`; `run_one` passes `claimed_by` to a
  fenced `complete` (raises inside a wrapping transaction, rolling the handler back) and a fenced `fail`; a lost job returns `lease_lost`
  and writes nothing to the row. Worker names are unique per claim (`{lane}-{time_ns}`), so `claimed_by` is the fencing token.
- Low — read-model watermark now includes success time, failed/partial counts and failure totals (outcome changes inside one job were missed).
- Low — `competitor_check`: only an unknown check name is `invalid_payload`; a `ValueError` inside a check (bad JSON) retries.
- Low — failure count increments in SQL (`consecutive_failures + 1`), so two jobs failing the same firm both count.
- Low — a provider stop (budget, billing, key, rate limit) no longer records a failure against the firm being searched (`news_stopped`).
- Not changed: `ri seed` atomicity — `load_seed` already committed before this work (`dbffa45`). Migration lock: `0122`/`0124` take a brief
  ACCESS EXCLUSIVE lock (`lock_timeout` 15 s); deploy while no old-code competitor job is running (pause the lane) — a timeout fails safely.

Egress (the r84 guard): a daily check job read every full profile (255 KB on the seed; ~13 jobs/day ≈ 90× the old weekly read). Check
paths now use `tracked(lean=True)` — the profile without battlecard text, computed in the database: **69 KB (27%)**, tiers identical
(measured on the seed). The identity pass reads only `url` + `track`. Estimate: ≈ 1 MB/day ≈ 30 MB/month for the daily lanes (was ≈ 1.5 MB/month
weekly); `test_r84` now pins the competitor lanes as daily with this bounded read instead of weekly.

Commands and results:
- `ruff check backend/src backend/tests --select F,E9,B --ignore B008,B904,B007` → All checks passed.
- `pytest` on the 91 job/queue/competitor/scheduler/identity test files → **1253 passed** (8 min).
- New/changed tests: `test_r123` (+7: lost lease not swallowed, lost job writes nothing ×3 handler kinds, error class, watermark, lean read,
  tender window ×3), `test_r125_competitor_identity.py` (10), `test_r84` (competitor lanes daily + bounded read).

### 2026-12-08 — Phase 2.1 identity link (migration 0124)

- `competitors` gains `organization_id` (FK, unique when set), `link_status` (unlinked | linked | review | rejected, CHECK tied to
  `organization_id`), `link_reason`, `link_candidates`, `link_rejected`, `link_checked_at`, `linked_by`. `organizations` is not changed.
- `ri/competitor_identity.py`: the shared resolver with registry numbers from `profile.track` (KRS → `KRS/PL` zero-padded to 10;
  `ukCompany` → `COMPANIES_HOUSE/GB`), name, home country (PL/UA only; EU/US are regions) and website domain; `allow_create=False`.
  Stricter than the account policy: links only on a registry number, or exact name **and** the company's website is the firm's own;
  anything weaker waits for review with candidates; one firm per company. Daily as check `identity` (database only); also run by `ri seed`.
- Decisions: `link` (company must be in the person's account scope), `reject` (never proposed again), `reset` (undo). Audited; the
  automation never re-checks linked firms and never links a rejected company.
- API: `GET /api/competitors/identity?status=` and `POST /api/competitors/{key}/identity` — `identity.manage` (research analyst, admin);
  companies outside the person's scope are counted (`hiddenCandidates`), never named. The shared read model carries link **counts** only,
  for managers (which rival is in our company graph is account information).
- `identity/review._drop_created_org` treats a company a rival links to as in use.
- Decision: no `competitor_legal_entities` table yet — registry numbers stay in `profile.track` (seed-owned, not editable through the API),
  so there is one source; a per-entity table comes with Phase 4 financials, where filings attach to legal entities.

### 2026-12-08 — Phase 2.2 observations (migration 0125) and 2.3 source plan (migration 0126)

Observations (`ri/competitor_observations.py`):
- `competitor_observations`: typed rows per fact (predicate, `value_num` only where the source gave a number, `value_text`, unit), `as_of`
  at the source's precision (YYYY / YYYY-MM / YYYY-MM-DD; '' → NULL), `observed_at` (NULL when the read time is unknown), source, grade,
  extractor, completeness, `fingerprint` (firm, predicate, as_of, source, value: the same fact is one row). Append-only (UPDATE trigger
  raises); RLS on, anon/authenticated revoked.
- Written where facts are set: `competitor_sources.set_fact` (clutch: rating and reviews only — the widget does not give rate/minimum;
  roleMix: partial when a source failed or only No Fluff Jobs page 1 was read; aws), `competitor_watch.open_roles` (jobs, complete reads
  only), `competitors.review_move` (confirmed headline: read time = the move's creation), `competitors.update_profile` (a person's fact:
  `manual`, read time unknown). `ri seed` backfills facts already on profiles once (`extractor=profile`, read time unknown).
- Our own firm's figures are never recorded (restricted internal benchmark). Analyst scores (`fs`, `ai`) are inference, not observations.
- `GET /api/competitors/{key}/observations?predicate&limit&before` (competitors.read; keyset on id; 404 for our own row).
- Found while mapping: the Clutch collector re-stamps the seed's `rate`/`min` with today's `asOf` on the profile; observations record only
  what was read. The profile projection is unchanged for now (the page reads it).

Source plan (`ri/competitor_sourceplan.py`):
- Per firm × per-firm check (homepage, news, sitemap, feed, careers, clutch, krs, ch, aws, cases, gdelt): active / missing / not_applicable /
  blocked / unsupported with a reason, from the profile and the feed check's last result; never fetched.
- `competitor_source_overrides`: a person switches a source off (not_applicable / blocked / unsupported + reason); every collector skips it
  (`competitor_watch.switched_off` in `_due_firms`, homepages, news, cases, gdelt; a forced check included); DELETE undoes it. Audited.
- Read model (formula 3): overview `sources` = check × status counts; list rows carry `sources` {active, missing[], off[]}; the watermark
  includes overrides.
- `GET /api/competitors/sources?check&status`, `PUT|DELETE /api/competitors/{key}/sources/{check}` (competitors.manage).

Commands and results:
- `ruff check backend/src backend/tests --select F,E9,B --ignore B008,B904,B007` → All checks passed.
- `pytest tests/test_r125_competitor_identity.py tests/test_r126_competitor_observations.py tests/test_r127_competitor_sourceplan.py` → 20 passed.
- Seed facts: 41 firms have a KRS number (krs active 41/84); GDELT off → 0 active.

### 2026-12-08 — Phase 2 independent review + fixes

An independent read-only review of `git diff 7043e7f` (identity, observations, source plan, job fencing) found no high-severity defect;
each finding below was checked against the code, then fixed with a regression test (`test_r129_competitor_review_fixes.py`, 8 tests; the
identity, freshness and lease tests fail on the code before the fix — checked by restoring the committed modules):
- Medium — **Clutch rate and minimum re-dated.** The widget read re-dates the whole Clutch fact; `ri seed` backfills on every deploy, so
  rate/minimum would have been recorded again with the read date. The collector now keeps their date in `rateAsOf`; without it, a
  day-precise `asOf` (the seed dates Clutch by month) leaves them undated rather than wrongly dated (`research_as_of`).
- Medium — **"Not found" placeholders recorded as values** (about 90 seed facts). A note that nothing was found is not a value and is
  skipped; a note that goes on with a fact ("Not found for the group; the Ukrainian entity fell about 10%") is kept.
- Medium — **switched-off sources still late/failing.** `competitor_freshness` and the read model leave switched-off (firm, check) pairs out
  of late, failing, partial and the per-check totals, and list them as `switchedOff` (read model formula 4).
- Medium — **the identity pass could overwrite a decision made while it ran.** The write is a compare-and-set on the status, rejected list
  and `linked_by` the pass read; a rejected firm keeps the reason `manual`.
- Low — `decide` refuses our own row and retired firms (404) and turns a concurrent link of the same company into 409, not 500.
- Low — a failed UK tender read is no longer also reported as "stopped after N pages".
- Low — the source plan reads only `last_value->'feed'`, not the 400 seen hashes of each firm's feed check.
- Low — an A→B→A value is recorded again: an observation is skipped only when the **latest** row for that predicate says the same; the
  fingerprint chains on the previous row, so two writers recording the same change keep one row.
- Low — **a lost lease committed one unit of work.** `guarded` renews before it commits, and `renew_lease` rolls back (not commits) when the
  fence fails.
- Tests added for paths the review found untested: news, case studies and "Check now" skip switched-off sources; the Clutch collector
  path (not `set_fact` directly); the `link_all` UniqueViolation fallback.
- Not changed (by design): switching off `homepage` does not switch off `sitemap`, `feed`, `aws` or `cases` for the same site — each is its
  own source; a person switches off each one (the API takes one check at a time). `queue(scope="FALSE")` in the identity test exercises the
  function's hiding, which only managers with scope TRUE reach through the API today.

### 2026-12-08 — Phase 3 hiring (migration 0127)

- `job_postings` gains `competitor_key` (FK to `competitors`, NOT VALID then validated) and `missed_scans` (CHECK ≥ 0). Competitor rows
  carry no `organization_id` of their own, so the account hiring signals (`organization_id IS NOT NULL`) never fire on a rival's board.
- `ingest.pipeline.close_unseen_jobs(..., close_after=1)`: account boards unchanged (closed at the first complete listing without the
  advert); a miss short of `close_after` only counts; `upsert_job` resets the count when the advert is seen again.
- `ri/competitor_hiring.py`: the account scan's readers (`ats_connectors()`: Lever, Greenhouse, Ashby, SmartRecruiters, Workday, Personio,
  Teamtailor, Recruitee, Workable) read the firm's own board; adverts upserted with native id, posted date, first/last seen; closed after
  **2** complete listings without them; a failed read or an unfinished listing closes nothing. The board is read after a checkpoint
  (renew the lease, then commit): no transaction is open while the board answers. No `source_documents` are stored for rival adverts.
- `competitor_sources.careers`: one basis per firm, never summed — its own job system when recorded (advert by advert, or counts only for
  Traffit, BambooHR, Breezy and a Teamtailor feed on the firm's own domain), else No Fluff Jobs (complete when the first page holds
  `totalCount` results). Firms with both no longer get No Fluff Jobs added on top (6 firms; one request of ≈ 0.5 MB fewer each).
  `roleMix` carries `basis`, `complete` and, for advert-by-advert boards, `lifecycle` {listed, opened, closed, pending, firstScan}.
- Moves only between two complete reads on the same basis; the first read on a basis, a partial read and a change of basis are baselines.
  New move: "Hiring up/down: N to M open roles" when the change is ≥ 5 roles and ≥ 50 %. Grade follows the basis (No Fluff Jobs: reported).
- Source plan: careers on a job system without a shared reader is `active` with the note "counts only".
- API: `GET /api/competitors/{key}/jobs?status=open|closed&limit` (competitors.read; 404 for our own row).
- Seed coverage: 20 firms record a job system — 14 on a shared reader (advert by advert), 6 counts only; 6 more on No Fluff Jobs only.
- Egress: the careers job reads the open adverts of each due firm's board (title, location) after the scan — at most 15 firms a run.

Commands and results:
- `ruff check backend/src backend/tests --select F,E9,B --ignore B008,B904,B007` → All checks passed.
- `pytest` r71, r123–r129 (competitor sources, runtime, read model, identity, observations, source plan, hiring, review fixes) → **80 passed**.
- No Fluff Jobs response shape checked once against the live service (one public search): `postings` (one per city), `totalCount`.
- Full backend suite before the Phase 2 review fixes and Phase 3 (`pytest -q .`, 15 min) → **2912 passed**.
- Full backend suite with the Phase 2 review fixes and Phase 3 (`pytest -q .`, 17 min) → **2931 passed**, 0 failed.


### 2026-12-08 — Phase 4 financials (migration 0128)

- Access checked first, no undocumented bypass: the KRS API (`OdpisAktualny`, section 3) lists each filed statement's period, filing date,
  auditor's report and approval, but no figures; the register's document viewer (RDF) has no API and refuses automated reading, so Polish
  statements come only from a person's upload. Companies House accounts come from the official filing history and document API, with a key
  (`COMPANIES_HOUSE_API_KEY`; without one the collector reads nothing new, as before).
- Migration 0128 (new tables only): `competitor_legal_entities`, `competitor_filings`, `competitor_financials`, `internal_benchmarks`.
- Legal entities: `sync_entities` on seed load — the first KRS number of a profile is the firm's own company, further numbers and a UK company
  of a firm with a KRS number are group companies; one company belongs to one firm (a second claim is counted as a conflict, not moved); a
  company dropped from the profile is retired, never deleted. Seed: 71 companies — 41 firms with their own KRS company, 3 with a UK company
  as their own, 14 further Polish group companies (6 firms), 13 UK group companies; 44 of 84 firms have a company of their own.
- `ri/financials_pl.py`: e-sprawozdanie XML (plain, XAdES with the statement inline or base64, ZIP up to 20 files / 60 MB) parsed with
  defusedxml (DTDs refused); PDFs refused with a clear message. Layout from the section name (annex 1 full, 4 micro, 5 small, consolidated;
  comparative and by-function P&L), columns KwotaA / KwotaB / KwotaB1, złoty or thousands, period, KRS and NIP from the header. Net sales =
  A_I + A_IV (computed as A − A_II − A_III when the sub-lines are printed; marked derived), operating and net profit, assets, equity,
  liabilities, cash. Micro statements have no net sales line: revenue stays unknown. Sum checks per column (balance, liability parts,
  profit cascade, net sales); a failed check or a period that is not twelve months sends the filing to review.
- `ri/financials_uk.py`: inline XBRL facts without dimensions (scale, sign, European number formats, zero dashes); a concept with two
  different values in one context is left out with a warning; group accounts are consolidated and go to review. Filing history → document
  metadata → content on Companies House hosts only; the signed download link (S3) is fetched without the key; 15 MB cap; PDF-only accounts
  are remembered and not fetched again.
- `ri/competitor_financials.py`: each statement stored once per company (SHA-256; the document itself is not kept); filing date and
  "auditor's report filed" from the register when the KRS period matches (otherwise unknown, never "not audited"); a newer statement for the
  same company, scope and period supersedes the old one, and rejecting it restores the old one to review. A valid full-year statement of the
  firm's own company that is its newest period and has net sales adds one candidate move ("Filed accounts for FY2025 (standalone): net sales
  PLN 11.5m, up 16.2% on the year before"; grade official).
- History: YoY and margins only between full years of the same company, scope and currency — from the statement's own comparative (restated
  column preferred, shown next to the as-filed figure) when the prior period is known to be a full year, else the previous year's own
  statement; CAGR over full years. Peers: one statement per firm (newest valid) for a year, scope and currency, with the firms left out and
  why, coverage, and quartiles; never estimated.
- Internal benchmark: `internal_benchmarks`, permission `benchmark.internal` (admin only), `GET/PUT /api/internal/benchmark`; never seeded,
  never in a peer distribution; compared with peers only once confirmed and for the same year, scope and currency; the audit event records
  the metric and period, not the value. No internal figure is in the repository or its tests.
- API: `GET /api/competitors/{key}/financials`, `POST /api/competitors/{key}/financials/upload` (manage; 20 MB), `POST/DELETE
  /api/competitors/{key}/entities`, `GET /api/competitors/financials/peers`, `GET /api/competitors/financials/queue`,
  `POST /api/competitors/financials/{id}/review`. Reads are database-only.
- Collectors: `krs` records the filed-statement list on the existing request (no extra call); `companies_house` reads accounts after a
  checkpoint (no transaction open while the service answers), at most 3 new documents per company a run. KRS and Companies House checks for the seven tier-1 firms move
  from monthly to weekly so a new filing shows within a week (about three more small register reads per firm a month); tiers 2–3 stay
  monthly. No new paid source.

Commands and results:
- Schema check: every layout's lines checked against the Ministry of Finance v1-0 schemas (annexes 1, 4, 5, consolidated; złoty and
  thousands) → 0 mismatches across 8 layouts.
- Migration on a scratch database: up to 0127 (124 files), then 0128 alone → applied; second run → nothing to do; the file executed again →
  ok; tables dropped and the 0128 row removed → applied again.
- `ruff check backend/src backend/tests --select F,E9,B --ignore B008,B904,B007` → All checks passed.
- `pytest tests/test_r130_competitor_financials.py` → **16 passed** (all synthetic: the KRS numbers 000099000x and UK 01234567 are made up).
- `pytest` on the 17 competitor files (r65–r130) → **138 passed**.

### 2026-12-08 — Phase 4 independent security review + fixes

An independent security review (read-only) found the benchmark isolation, the Companies House host and key handling, XML entity handling
and authorization sound, and raised these, all fixed:
- Nested archives multiplied the upload allowance (each ZIP level had its own 20 files / 60 MB): one allowance of files and bytes now
  covers the whole upload, signed wrappers included (`financials_pl._take`).
- `NaN`, `Infinity` or a huge number in a statement line raised a decimal error (500) on upload; in UK accounts it could be stored and break
  the peer distribution. A Polish line must be a finite number below 10^15 (else a plain refusal); a UK fact that is not one, or has a scale
  outside −6…9, is left out.
- A deeply nested signed file raised `RecursionError` (500): now a plain refusal.
- Benchmark input: `periodEnd` is a real date and `value` finite and ≤ 10^15 (422 otherwise).
- A retired company with filings could be re-pointed to another firm, taking its history along: refused; it can be restored to its firm.
- A UK company number that is not one is no longer sent to the Companies House API (with the key); the firm's check records
  `InvalidCompanyNumber` (all 16 seeded numbers are valid).
- Found while checking: the financials upload fell under the 2 MB limit for JSON calls; it now has its own 21 MB limit, refused from
  `Content-Length` before the body is read.

Commands and results:
- `pytest tests/test_r130_competitor_financials.py` → **17 passed** (new cases: nested archives, non-finite and oversized numbers in both
  readers, deep nesting, retired-company takeover, benchmark date and value, a 2.5 MB statement through the API).
- `pytest` security hardening, outbound, connections API, competitor sources and financials → **102 passed**.
- `ruff check backend/src backend/tests --select F,E9,B --ignore B008,B904,B007` → All checks passed.
- Full backend suite with Phase 4 and the review fixes (`pytest -q .`, 18 min) → **2948 passed**, 0 failed.

### 2026-12-08 — Filed accounts on the rival page

- `frontend/src/pages/CompetitorFinancials.tsx`, on a firm's Facts tab (`/competitors/rival/{key}?tab=facts`), reads only
  `GET /api/competitors/{key}/financials`: the firm's companies, one table per company/scope/currency (net sales, operating and net profit
  with margins, average staff; change on the year with its basis on hover, or a dash with the reason; restated comparatives next to the
  figure as filed; growth a year only over two years or more), periods the register lists as filed but not read (with the register's
  document search), and every filing read with its sums, warnings, source and review. A line the statement does not have reads "not in the
  statement", never 0.
- People with `competitors.manage` upload a Polish statement there (XML, signed XML or ZIP) and accept or reject filings.
- Polish text for every new string (`frontend/src/locales/pl.json`), including the server's reasons and bases.
- Correction to the Phase 4 entry: annex 4 is the micro layout and annex 5 the small one (the code was right; the entry had them swapped).

Commands and results:
- `npx tsc --noEmit` → no errors; `npm run build` → built.
- Throwaway database (migrate, seed, `frontend/visual/seed_sample.py`, synthetic filings for one firm with made-up KRS numbers), then
  `npm run check:ui` → **UI check passed: 100 screens** (desktop and iPhone: no page errors, nothing wider than the screen, readable
  controls).
- Browser run on that database: upload of a synthetic FY2023 statement → "Read: 8 figures, every sum adds up", FY2023 row added; accepting
  the filing waiting for review → it counts and the earlier FY2025 filing shows "Replaced by a later filing"; no page errors.
- Phone screenshot first showed the table widening the card past the screen (a grid item without `min-width: 0`); fixed, the table now
  scrolls inside the card.

### 2026-12-08 — Phase 2–4 data in the UI (queue, peers, identity, source plan, history, adverts)

- `frontend/src/pages/CompetitorOps.tsx`, three Admin pages, each read from the database only:
  - **Review → Competitor filings** (`/admin/competitor-filings`, `competitors.manage`): filings waiting for review across firms, periods
    the court register lists as filed but not uploaded, the UK key note, and the peer distribution (metric, year, scope, currency;
    quartiles, the firms in it, firms left out with the reason). The internal benchmark shows only when the server returns it (admin).
  - **Review → Competitor companies** (`/admin/competitor-companies`, `identity.manage`): each firm's match to a CRM organisation by status,
    with the candidates and the reason; "This is the firm", "Not this firm" and "Undo" post to `/api/competitors/{key}/identity`.
  - **Data → Competitor sources** (`/admin/competitor-sources`, `competitors.manage`): per-source counts and a firm × source matrix
    (active, missing, does not apply, blocked, unsupported; filter defaults to missing). A cell opens a panel to switch a source off with a
    reason (PUT) or back on (DELETE) on `/api/competitors/{key}/sources/{source}`.
- `frontend/src/pages/CompetitorHistory.tsx`, on a rival's Facts tab, each loaded only when opened: **How these facts changed** (the
  dated observations, 50 at a time, with date as given by the source, source, grade and partial reads marked) and **Their job adverts**
  (open/closed from the firm's own board, with the "missing from the last listing" note).
- Backend: `competitor_financials.queue()` also returns `inReview` (filings with status `review`, failed-check count, warnings; oldest
  first, bounded), so the cross-firm queue needs no per-firm call.
- Polish text for the new strings (126), including the server's reasons, exclusion reasons and labels.

Commands and results:
- `npx tsc --noEmit` → no errors; `npm run build` → built.
- `ruff check backend/src backend/tests --select F,E9,B --ignore B008,B904,B007` (the CI rule set) → all checks passed. With the full
  project config the three changed Python files show 82 findings, all present before the change (84 at `HEAD`).
- `pytest tests/test_r130_competitor_financials.py` → 17 passed (review test asserts the filing is listed in `inReview` and leaves it
  after acceptance); `pytest -k competitor` → 142 passed.
- Throwaway database (migrate, seed, `seed_sample.py`, synthetic filings, adverts and one firm set to identity review with a made-up
  candidate), `frontend/visual/check.mjs` extended with the three Admin routes, then `npm run check:ui` → **UI check passed: 106
  screens**.
- Browser run on that database: link the candidate, then Undo → back to "No match"; switch a source off with a reason → the cell shows
  "does not apply", switch it on → active; change the peer metric → distribution reloads; open both Facts-tab sections → rows load;
  no page errors.
- Fixed on the way: the cross-firm queue crashed against a server started before the backend change (guarded with an empty list); the
  matrix squeezed the firm column and wrapped dates (min width, no wrap); two labels collided with existing translations (renamed); the
  floating source panel was see-through because `.main .card` sets a translucent background (more specific rule, solid white).

### 2026-12-08 — Competitors home on the read model (Phase 1 remainder)

- The landing view (`/competitors/rivals`) and "Their clients" no longer fetch the whole tracker (`GET /api/competitors`, 453 KB for 84
  firms and growing with every firm). They read the precomputed overview, the paginated list (50 rows a page, "Show more") and a small
  live `GET /api/competitors/record`. "What changed", "In our deals", "Market map" and the rival page still load the tracker, once, when
  first opened; going back to Rivals does not fetch it again.
- Read model (formula 5): each row now carries what the home shows (one-liner, place, Clutch rating, reviews, rate and smallest project,
  revenue trend, the latest move that changes something for us); the overview carries the three latest such moves with what they mean for
  us, move counts, move-type labels and the closest firms' Clutch prices. Polish is looked up on the read (text fields only; keys, check
  names and dates untouched). The list sorts by tier then overlap (`sort=overlap`) as the page does; names compare in lower case.
- Fixed on the way: the read model stored `hq` as a dated fact, but profiles hold a plain place name, so every row had `hq: null`.
- After a deploy the stored copy is from the previous formula: the API now says `status: "outdated"` for it, and the page falls back to
  the whole tracker until the scheduler's rebuild (one tick). Checked both ways in the browser.
- `GET /api/competitors/record`: met, won, lost and win rate per firm, with names; counts only (no deal or account names, no reasons).
- Also fixed: the Polish price note read "$50–99/h za godzinę" (per hour twice); the rate's "/h" is now stripped as "/hr" was.

Commands and results:
- `pytest tests/test_r124_competitor_readmodel.py` → 12 passed (new: rows and overview agree with the tracker for every firm and the top
  three moves; overlap order pages every firm once and refuses a cursor from the other order; Polish on read leaves keys and check names;
  an earlier formula's copy is `outdated` until rebuilt; `/record` is counts only and 403 without `competitors.read`).
- `ruff check backend/src backend/tests --select F,E9,B --ignore B008,B904,B007` → all checks passed.
- `npx tsc --noEmit` → no errors; `npm run build` → built.
- Throwaway database (seed, sample data, three made-up deals naming two firms): the home read from the read model and the same home with
  the copy marked outdated (whole tracker) give **identical text** on all three tabs (7, 57 and 84 rows after "Show more") in English and
  Polish, and pixel-identical desktop screenshots; no page errors. The first comparison found the row's latest-move line missing (the list
  nests it under `moves`) and a tie order that depended on the database collation; both fixed before the identical run.
- Walk-through: Rivals and Their clients fetch no tracker; What changed fetches it once; back to Rivals and opening a rival fetch nothing
  more; adding a firm lands on its new page.
- Sizes and times on that database (median of 5, no other load): before, the landing view fetched the tracker, 453 KB in 60 ms; now
  overview 14 KB in 7 ms (Polish 14 KB, 7 ms), the first tab's list 10 KB in 10 ms, `/record` 0.2 KB in 6 ms: about 25 KB instead of
  453 KB, and it stays that size as firms are added. A full 50-row page (Next closest) is 67 KB in 22 ms. The freshness strip's 104 KB is
  unchanged (next task 3b).
- `npm run check:ui` → **UI check passed: 106 screens**. Full backend suite → **2953 passed** (17 min).

### 2026-12-08 — Competitor checks in Administration (Phase 1 remainder 3d)

- New `ri/competitor_ops.py` and `GET /api/competitors/operations?days=30|7` (needs `competitors.manage`; spend only with `admin.costs`,
  otherwise `null`). Database only, no network. Shown at Administration › Sources & data › **Competitor checks** (`/admin/competitor-checks`).
- Coverage per source and the firms that need a look (a check late, failing or read in part; at most 200 listed, with the total): read
  from the read model, so the page says when that was built and costs nothing on the busy tables.
- How the checks ran over the last 7 or 30 days, per daily check (one `competitor_check` job a day) and per other competitor job: finished,
  failed, needed a retry, waiting or running, typical (median) and slowest time, last finished, the last problem, and the numbers the last
  finished run reported. Time is what the job measured itself (`seconds`, or `build_ms` for rebuilds), else last claim to last update.
  `jobs` keeps only a job's last attempt, so a retried job counts once. A check with no finished run in the window shows no time (unknown,
  not zero).
- What competitor work cost, this month and last, from `budget_ledger`: per budget the limit, what the gauge shows, the full charge (sum of
  settle entries), what the limit hid and how far over it went; per use (case-study reading, news search) calls, refusals, reserved,
  charged, above the reservation and still open. Plan finding 9: `budget.settle` keeps `provider_budgets.spent` at the cap, so the gauge
  alone under-reports; this is the first place that shows the difference. Amounts stay in the budget's unit (tokens, US dollars).
- Usage pages: `competitor_cases` and `competitor_news` now have labels in the per-purpose table, and case studies read count as its
  useful result (`ri/api/admin_ops.py`).
- Fixed on the way: `.ct-data td.ct-nw` never applied inside `.ct` (outranked by `.ct table td:nth-child(n)`), so dates wrapped in every
  competitor admin table; the rule is now `.ct .ct-data td.ct-nw`.
- Cost of the queries: `jobs` has no index on kind or `updated_at` and `budget_ledger` none on period, so both are scanned; the settle and
  release rows are joined through the unique `idempotency_key`. The page is admin-only, read on demand and bounded (a window, a kind list,
  two months, 200 firms). If `jobs` grows enough for this to be slow, add an index on `(kind, updated_at)` then, not now.

Commands and results:
- `pytest tests/test_r131_competitor_ops.py` → 4 passed (coverage lists the failing and partial firms and honours the limit; per-check
  counts, median and slowest time inside the window only, the latest run's numbers, a permanent failure after the last success marked
  failing with its error on one line, a check that never ran has no time; spend leaves out non-competitor calls, counts a refusal, shows
  the 1000 tokens the cap hid, an open and a released Exa call; the API is 403 for sellers, `spend: null` for marketing, 422 for 14 days).
- `pytest tests/test_r30_admin_ops.py` → 11 passed (usage pages with the new purposes).
- `ruff check backend/src backend/tests --select F,E9,B --ignore B008,B904,B007` → all checks passed.
- `npx tsc --noEmit` → no errors; `npm run build` → built.
- Throwaway database with sample runs, a Clutch failure, a partial careers read, a late homepage and case-study and news charges: the page
  shows them in English and Polish on desktop and phone with no page errors and nothing wider than the screen; the 7/30-day switch fetches
  again. Endpoint 9 KB in 10–12 ms (median of 5; tiny tables there, so this says little about production).
- Full backend suite → **2957 passed** (18 min).
- `npm run check:ui` → **UI check passed: 108 screens** (after shortening two Polish headers and keeping the first column readable on a
  phone; the first runs flagged squeezed text).

### 2026-12-09 — Rival page without the whole tracker (Phase 1 remainder 3a)

- `GET /api/competitors/{key}/page?lang=` (`competitors.read`): the tracker's entry for the firm (or for us), our entry, move types, the
  head-to-head threshold, certificate registers, regulatory labels and what this person may do. It is the same `ct.tracker` build with the
  firm's entry cut out, not a second way to compute a firm, so it cannot drift from the tracker. Unknown firm → 404.
- The rival page reads it instead of `GET /api/competitors`; data for another firm or language counts as not loaded, so the page never
  shows the last firm. After an edit everything reloads; a tracker already fetched is fetched again the next time a view needs it.
- Server time is mostly sending the JSON: on the throwaway database (median of 5) the tracker is 463 KB in 58 ms, a rival page 13 KB in
  21 ms (Polish 13.5 KB in 28 ms); the build itself is about 20 ms and is unchanged.

Commands and results:
- `pytest tests/test_r132_competitor_rival_page.py` → 3 passed (English and Polish page equals the tracker's entry and lists, under a
  tenth of its size; our own page; 404, 422 for another language, 401 signed out). With the read-model, tracker, Polish and ops tests: 34 passed.
- Browser, English and Polish, two firms × five tabs and an unknown firm: text identical to the previous build on all 26 views; the
  previous build fetched the tracker 12 times per language, this one never (also from the home to a rival and back); no page errors.
- `ruff check backend/src backend/tests --select F,E9,B --ignore B008,B904,B007` → all checks passed; `npx tsc --noEmit` → no errors;
  `npm run build` → built; `npm run check:ui` → **UI check passed: 108 screens**.

### 2026-12-09 — Freshness strip without every firm's detail (Phase 1 remainder 3b)

- `GET /api/competitors/freshness?firms=all|none|<key>`: `all` (default) is unchanged; `none` leaves out the 84 per-firm entries, which
  only the rival page's badge reads; a key sends that firm's entry alone. A new top-level `refreshing` lists the firms a "Check now" runs
  for, so a page that asked for no firm still polls fast and reloads when the check ends.
- Rivals and Market map now poll `?firms=none`, a rival page `?firms=<its key>`.
- Throwaway database: `all` 106 KB in 27 ms, `none` 4.5 KB in 12 ms, one firm 5.7 KB in 11 ms; polled every 2 minutes while open.

Commands and results:
- `pytest tests/test_r123_competitor_runtime.py` (new test: one firm or none gives the same totals, review, cases and running list as the
  full answer, and that firm's entry unchanged) with the cases, review-fixes, rival-page, tracker and watch tests → 59 passed.
- Browser: the strip on Rivals and Market map reads the same totals and opens to its 15 rows; the rival badge shows "Checked 8 h ago" and
  Check now; with a refresh job queued by hand it shows "Checking now…", and when the job is marked completed the badge returns and the
  page reloads itself (8-second poll). Requests seen: `?firms=none` twice, `?firms=stx-next` once; no page errors.
- `ruff check backend/src backend/tests --select F,E9,B --ignore B008,B904,B007` → all checks passed; `npx tsc --noEmit` → no errors;
  `npm run check:ui` → **UI check passed: 108 screens**.

### 2026-12-09 — New competitors from what we hold (Phase 5.1, migration 0129)

- `competitor_candidates` + `competitor_candidate_sightings` (RLS on, no anon/authenticated access; rollback: drop both tables). A firm is
  keyed by its website host, or by its normalised name while no website is known; each sighting keeps source, reference, link and a short
  excerpt, recorded once.
- `ri/competitor_discovery.py`, run as the daily `discovery` competitor check (no firm list; `guarded` fetch, so no transaction is open
  during a request). Free sources only: suppliers in `supplier_edges` with role si/prime/partner (website from the supplier's own company
  record), engineering/integrator/staffing vendors in the latest finished account vendor research (website only from evidence the vendor
  wrote itself, never a press page), and winners of at least two relevant public IT awards. Product vendors and one-off winners are skipped;
  firms already tracked are marked `known`; our own firm is never a candidate.
- Qualification reads up to 20 homepages a run for free: visible text only (scripts and styles dropped), English/Polish/German service
  phrases and other-business phrases, each quoted. Two or more service phrases and nothing else → "sells engineering services"; any
  service phrase → a person decides; none → rejected with the reason, re-read after 180 days. A site that does not answer is tried again
  after 7 days and set aside after 3 tries. A person's decision is never overwritten by a later run.
- Nothing is promoted automatically. Administration › To review › New competitors (`competitors.manage`): status tabs, where each firm was
  seen, the homepage quotes, Add to the tracker (origin from the website's country domain or chosen), Add its website, Reject with a reason;
  a yield table per source (found first, qualified, to decide, rejected, added, already tracked, no website). Promotion goes through the
  existing `add_competitor`, is audited, and is refused at `RI_COMPETITOR_UNIVERSE_MAX`.
- API: `GET /api/competitors/candidates?status=`, `POST /api/competitors/candidates/{id}/promote`, `POST /api/competitors/candidates/{id}`
  (reject | website).

Commands and results:
- Migration 0129 on a scratch database: applied, re-run without error, file run again by psql, tables dropped and the migration
  re-applied.
- `pytest tests/test_r133_competitor_discovery.py tests/test_r131_competitor_ops.py` → 10 passed. All competitor test files
  (`test_*compet*`, `test_r12*`, `test_r13*`, `test_r66*`) → 287 passed, 1 failed in 330 s; the failure was the new test still expecting
  the raw role code "si" in an excerpt after the excerpt was changed to "systems integrator"; expectation updated, then 10 passed.
- Browser on a throwaway database with made-up firms (English and Polish, 1400 px and 390 px): no page errors, no horizontal overflow;
  Add to the tracker created the firm (origin PL) and linked it, Reject stored the reason, Add its website set the host from a full URL.
  The phone first squeezed the four-column table; it now stacks each firm and wraps the status tabs. A Polish count sentence was reworded
  to avoid a wrong plural.
- `ruff check backend/src backend/tests --select F,E9,B --ignore B008,B904,B007` → all checks passed; `npm run build` → built;
  `npm run check:ui` → **UI check passed: 110 screens**.

### 2026-12-09 — Discovery by web search (Phase 5.2, migration 0130)

- Exa's current search reference and OpenAPI spec were read before choosing parameters. `type: "lite"` is its low-cost mode;
  `category: "company"` is supported and refuses date filters; `excludeDomains` takes up to 1,200 entries; the response reports
  `costDollars.total`; a search is priced at $0.007–0.015.
- A fixed matrix in code (`competitor_discovery.matrix`): 4 English families (custom software, dedicated teams, banking and payments
  consultancies, data and AI services) × 12 delivery countries, plus 2 Polish and 2 German local-language queries, 52 queries in all. Each
  is a row in `competitor_discovery_queries`, keyed by a fingerprint of the exact request, with runs, last results, new firms, cost, error
  and next due date. A query that found no new firm is asked again after 60, then 120, then 180 days; one that did, after 30. Queries dropped
  from the code are retired with their history kept.
- A run asks `RI_COMPETITOR_DISCOVERY_SEARCHES` queries (default 3): never-asked first, least-covered countries first, one per family
  before any family gets a second. Every company site found (directories, networks and job boards excluded, one per host) becomes a
  candidate with source `search` and the query's fingerprint as its reference, then goes through the same free homepage check. The
  query's country is never stored as the firm's country.
- Budget: a lane of its own (`provider_budgets` exa / `competitor_discovery` / month; the kind check is widened as 0103 did). It is set
  only from `RI_COMPETITOR_DISCOVERY_SEARCH_USD` (default 0, so off), by the daily check, never on a page read. Each query reserves $0.02 in
  the lane before the call (idempotent per query and day), then the searcher reserves in the shared Exa cap as usual. The lane settles at
  the cost Exa reported, or is released when the call fails. The lane's cap, the shared cap, billing, key or rate-limit errors stop the run;
  any other error marks that query and tries it again in 7 days.
- The New competitors page gains "Web search for new firms": on/off with the cap, searches and spend this month, and per family the
  queries, how many were asked, firms found, how many sell engineering services, and how many we already track. Search spend is labelled
  in Usage & cost and the Operations view.

Commands and results:
- Migration 0130 on a scratch database: applied, re-run without error, file run again by psql, rolled back by hand as its header says,
  re-applied.
- `pytest tests/test_r134_competitor_discovery_search.py` (new, 6 tests) covers:
  - the matrix and request shape;
  - the lane off with no budget (no call, no ledger row);
  - a budgeted run with nothing held open during calls, directories and duplicates skipped, a tracked firm marked known, TTL halving and
    family spread;
  - the lane cap, the shared cap and a single query's failure;
  - the cost Exa reported settled to the lane;
  - the daily check passing search, and the page read writing nothing.
  
  With r133 and r131 → 15 passed (after fixing two test expectations and a missing budget kind found by the first run).
- Browser on a throwaway database (sample search results, lane at $2): English and Polish, 1400 px and 390 px, no page errors, no
  overflow. The first look showed "0 searches" beside $0.06 spent (the count read usage rows the fake search had not written) and all three
  queries from one family; the count now reads the lane's ledger and a run spreads across families.
- `ruff check backend/src backend/tests --select F,E9,B --ignore B008,B904,B007` → all checks passed; `npm run build` → built;
  `npm run check:ui` → **UI check passed: 110 screens**.
- Full backend suite (`pytest tests`, after migration 0130 widened the shared budget-kind check) → **2973 passed (22 min)**.

### 2026-12-09 — Every tracker view reads only its fields (Phase 1 remainder 3a, finished)

- `GET /api/competitors?view=changed|map|deals|patterns|method|review`: the same build as the whole tracker, with the top-level lists that
  view uses and every firm cut to the fields it reads (`competitors.VIEWS`); our own entry is sent whole. Without `view` the answer is
  unchanged. The field lists come from scanning each view's components and helpers, keeping a field whenever in doubt. The seller views
  also carry what the page header reads (moves, Clutch, head-to-head, permissions).
- Frontend: `useCompetitors(enabled, view)`. A view counts its data as loaded only when the answer is for that view, and an older answer
  that arrives after a newer request is dropped. What changed, Market map and In our deals ask for their view; Market trends' patterns,
  the method and the review queue ask for theirs. The whole tracker is now read only by the Rivals home in the first minutes after a deploy,
  before the overview is built.
- Sizes on the throwaway database (84 firms):

  | Request | Size | Time |
  |---|---|---|
  | Whole tracker | 463 KB | 82 ms |
  | `changed` | 122 KB | 36 ms |
  | `map` | 317 KB | 42 ms |
  | `deals` | 226 KB | 39 ms |

  By projection: patterns 80 KB, method 68 KB, review 50 KB. The map still needs most of each firm (scores, positions, facts).

Commands and results:
- Browser, English and Polish, 1400 px: 10 seller pages first, then Market trends, the two admin pages and 3 seller pages again. The
  seller pages were What changed (both periods), the 4 map modes, In our deals (one deal, the record, 2 named deals); "show small moves"
  was opened where offered. Each page was rendered from its slice and again with the whole tracker put in the slice's place; the page
  HTML, charts included, was identical on every page. Only `?view=` requests were made, and there were no page errors.
- `pytest tests/test_r132_competitor_rival_page.py` (new: every view is the same build cut to its fields, every firm present, values
  unchanged, smaller; no view gives the whole tracker; an unknown view is refused) → 10 passed. All competitor test files → 301 passed.
- `ruff check backend/src backend/tests --select F,E9,B --ignore B008,B904,B007` → all checks passed (after adding `strict=True` to one
  zip in the new test); `npm run build` → built; `npm run check:ui` → **UI check passed: 110 screens**.

### 2026-12-10 — Directory sources: terms review, and a switch for sources the terms forbid (Phase 5.3)

- Before building directory discovery, the robots.txt and terms of each candidate were read (quotes in the source registry). Not legal advice.
  - Clutch: its terms forbid automated access, scraping and crawling of any part of the service, and building a database from it. The
    API is by signed order only.
  - AWS Partner Solutions Finder: robots.txt blocks bots from search, and the AWS Site Terms exclude data mining and robots. There is no
    documented public API.
  - SoDA: soda.software could not be reached from this environment.
  
  No directory source was built.
- The same terms bear on two collectors that were live before Phase 5: `clutch` (Clutch's widget endpoint, per firm) and `aws` (the
  Finder's search API, per firm). They were left unchanged: switching them off changes what the tracker shows, which is the owner's call.
- New switch `RI_COMPETITOR_SOURCES_OFF` (comma separated check names, empty by default), for the owner to stop a source for every firm.
  With it set:
  - `competitor_watch.switched_off` returns every firm, so every collector skips it, including the old weekly job and "Check now";
  - `run_check` returns `skipped` without fetching;
  - the source plan shows the source as blocked, with the reason.

Commands and results:
- `pytest tests/test_r135_competitor_sources_off.py` (new) → 2 passed. It covers:
  - with `aws, Clutch` set: no request in the daily check, the weekly path or either collector, and the source plan shows both blocked;
  - with the switch empty: the AWS check fetches as before.
- All competitor test files → 303 passed; `ruff check backend/src backend/tests --select F,E9,B --ignore B008,B904,B007` → all checks
  passed.
- 2026-12-10, owner approved: `RI_COMPETITOR_SOURCES_OFF=aws,clutch` saved on the production Render services: the web service
  (`the-codest-sales-os`, which serves the source plan) and the worker (`ri-worker-oust`, which runs the collectors). It was saved without a
  deploy, and Render lists the key on both. The running code predates the switch and ignores it. It takes effect when this branch reaches
  `main` and deploys; until then the `aws` and `clutch` collectors keep running as before.

### 2026-12-10 — Released to production (PR #78)

The owner asked for a live merge. What happened:

- **CI fixes, commit 8a27e97.** The first CI run on the PR failed two backend tests. Both are fixed:
  - `test_r124` (read-model paging order). CI's database (postgres:16, glibc `en_US.utf8`) ignores hyphens when sorting, so it put
    "netguru" before "n-ix", while the page cursor compares by code point. Pages could skip or repeat a firm. The read model now sorts
    names and keys with `COLLATE "C"`. Reproduced on an ICU `en-US-u-ka-shifted` database: the test fails without the fix and passes with
    it.
  - `test_r114` (journey touches). This failure predates this work. Touches 3 and 3.1 days back fell on two calendar days for 2.4 hours
    after midnight UTC. The test's clock is now the last midday already past; no product code changed.
  - Checks: the affected files → 192 passed; competitor and r13x tests → 207 passed; ruff clean. CI on 8a27e97: backend, frontend and
    ui all passed.
- **Merge.** Merged into `main` at 01:28 UTC as 783160e.
- **Web service (`the-codest-sales-os`).** It auto-deployed and was live at 01:30. Its start log reads `applied: ['0122_competitor_watch_success', …,
  '0130_competitor_discovery_search']`: all nine migrations, with no errors. There were no error or warning logs and no 5xx
  responses in the first four minutes.
- **Worker (`ri-worker-oust`).** It was deployed by hand after the web service was live, as `render.yaml` prescribes. It was live at 01:34, and its
  background lane lists `competitor_check` and `competitor_readmodel`.
  - The log line "job waker: … notifications are not arriving; polling until it works again" was already there before the deploy, every
    few minutes on the old instance. It is not from this release, and jobs still run by polling.
- **Scheduler (`ri-scheduler-oust`).** It deploys automatically with `main`.
- **Now in effect:**
  - `RI_COMPETITOR_SOURCES_OFF=aws,clutch`: the `aws` and `clutch` collectors no longer fetch.
  - Discovery web search stays off: `RI_COMPETITOR_DISCOVERY_SEARCH_USD` is unset, so its cap is 0.
- **Still to verify:** the first daily `competitor_check` run in production, and the competitor read model, which fills from its first rebuild.

### 2026-12-10 — Discovery recall (Phase 5, reference sample)

Goal: measure how much of the known market discovery finds by itself, before it is trusted to grow the tracker 84 → 250.

- **Reference sample.** The tracker as people built it: every tracked firm (not ours, not retired), minus the firms discovery promoted
  itself (counting those would flatter it). No new data; nothing internal is stored or committed. The sample leans to well-known firms,
  so the share is an upper bound for small ones. The page says so.
- **`competitor_discovery.recall(conn)`** (new):
  - per lane (`awards`, `supplier_edges`, `vendor_intel`, `search`): the tracked firms that lane saw. Two spellings of one firm count once.
  - A lane that never produced a sighting, or a search lane never asked, is `measured: false` with `found: null`: unknown, never 0%.
  - Splits by tier (from the read model; unknown when it has no row) and by origin, and the tracked firms no lane has found
    (the first 25, strongest tiers first, plus the total).
- **API and UI.** `GET /api/competitors/candidates` adds `recall`. Administration › competitor candidates gets a card,
  "How much of the known market discovery finds", in English and Polish.

Production baseline (read-only query, 2026-12-10, before this change shipped): 7 of the 85 tracked firms are already seen by discovery;
6 through public IT contract awards and 1 through supplier links. Account vendor research has seen only untracked firms; web search
has not run (no budget). So recall today is low (about 8%). Discovery from the data we hold finds new firms, but not most of the market
people know; the web search lane is the one meant to close that gap, and its recall will show here once it has a budget.

Commands and results:
- `pytest tests/test_r136_competitor_discovery_recall.py` (new) → 3 passed. It covers:
  - lanes, the second spelling and promoted firms left out;
  - a lane that ran and found none is a real 0, a lane never run is not measured;
  - search counts as measured once a query ran;
  - an empty tracker gives an empty result.
- r133 + r134 + r136 + r124 → 27 passed; ruff (CI selection) → all checks passed.
- Throwaway database `ri_ui` (seed, sample, 8 tracked firms sighted): browser check of the card, English and Polish, 1400 px and 390 px.
  No page errors and no horizontal overflow. A first version put the lanes in a table that was cut off at 390 px; it is now a list.
- `npm run check:ui` → 110 screens passed.

### 2026-12-10 — Failing competitor checks in production: what they are, and two fixes

Read-only look at production (`competitor_watch`, `provider_usage`, `provider_budgets`) after the release:

| Check | Firms | Error | What it is |
|---|---|---|---|
| news | 10 | `ExaStopped` | Every news search of the first daily run (05:10 UTC) came back `error:schema_drift`: Exa answered with a status we do not accept, most likely a 400. No money was spent (reservations released). The other Exa users (`search`, `company_facts`) worked the same day, the request body and the Exa client did not change in the release, and the same body worked on 8 Dec. The cause cannot be read: only the class name was kept. Retried 12:00 UTC. |
| gdelt | 6 | `HTTPStatusError` | Errors from 28 Nov. GDELT is off (`RI_GDELT_ENABLED`, it refuses cloud servers), yet the coverage view still counted them as failing. |
| homepage, sitemap, feed, careers | 1–3 each | connect / protocol errors, a Greenhouse board gone | Single sites refusing or down; the back-off handles them. |

The Exa budget is not the cause: $10.02 of $40 was used this month.

Fixes:
- **`competitor_watch.why(exc)`.**
  - A failed check now keeps its reason: the class first (as before), then the message and the underlying error, folded and capped at
    200 characters.
  - Example: `ExaStopped (schema_drift): Exa did not accept the request. — SchemaDrift: unexpected status 400: {...}`.
  - Used at all 9 places that kept only `type(exc).__name__` (watch, sources, cases). In `competitor_cases` it is imported as
    `error_text`, because a local variable there is called `why`.
- **Coverage view counts a source switched off for every firm as switched off.** This is `competitor_freshness.globally_off`: the owner's
  `RI_COMPETITOR_SOURCES_OFF`, and GDELT unless `RI_GDELT_ENABLED`.
  - Before, coverage read only the per-firm overrides. So after the release `aws` and `clutch`, switched off in production, would have
    turned "late" for every firm once their last reads aged, and GDELT's old errors counted as failing.
  - Old results and errors stay as history.

Commands and results:
- `pytest tests/test_r137_competitor_check_error_reason.py` (new) → 3 passed. It covers:
  - the reason text;
  - a refused news search recording the provider's answer;
  - a source switched off for everyone being neither failing nor late, while a source still read keeps its real failure, and GDELT
    counting again when switched on.
- Per firm, the "switched off" list shows a person's or the owner's switch, not GDELT's platform default (else every rival page would
  list it); GDELT is still left out of that firm's late and failing checks.
- Competitor test set (`-k "competitor or freshness or r123 or r131 or r137"`) → 205 passed. A first run had 1 failure:
  `test_r129` expected the per-firm list without GDELT, which led to the rule above. Ruff clean.

### 2026-12-11 — Why the news searches fail: the Exa account is out of credit

The daily news check ran again at 05:10 UTC, the first run on the code that keeps the reason (PR #79). All 10 firms failed again, now with
the cause recorded:

`ExaStopped (schema_drift): Exa did not accept the request. — SchemaDrift: unexpected status 402: {"requestId":"…","error":"You have
exceeded your credits limit. Please t…`

What production shows (read-only):

| Exa use | Last success | Since then |
|---|---|---|
| `company_facts` | 9 Dec 16:00 UTC | none |
| `search` (sales research) | 10 Dec, the 00:00 hour | 16 failures, 11 Dec, the 00:00 hour |
| `competitor_news` | 8 Dec | 10 failures on 10 Dec and 10 on 11 Dec, all 402 |

So the Exa account itself ran out of credit around 10 Dec. Our own budget is not the limit: $10 of the $40 monthly cap is used. Every Exa
feature is affected, not only competitor news. **A person must top up the Exa account**; nothing in code can fix that.

Our bug: `sources/http.classify` treated a 402 as billing only when the body used certain words ("credit balance", "billing", ...). Exa
says "credits limit", so it was filed as schema drift. Because of that:
- the competitor news check tried all 10 firms instead of stopping at the first answer;
- the jobs were not held as `provider_billing`;
- the app's existing out-of-credit messages (Administration, outreach, the account-research queue) never showed.

Fix:
- Any 402 is now `BillingError`; a 400 is billing only when its body says so (`BILLING_WORDS` adds "credits limit" and "out of credit").
- The Administration error explainer also recognises "credits limit".

Commands and results:
- `test_r137` +2 tests → 5 passed. They cover:
  - 402 with and without a body, a 400 that says "credits limit", a plain bad request staying schema drift;
  - the news check stopping after one out-of-credit answer and blaming no firm.
- Billing-related files (r16 reliability, r124 GEO providers, r30/r39 admin, r14 outbound) and r137 → 117 passed; ruff clean.

### 2026-12-11 — test that depended on the date (`test_r9_account_scan`)
- Failed on `main` too, from 11 Dec: a feed or job board's first scan reads only items dated within 30 days (`page_items.FIRST_SCAN_DAYS`), and the fixture's job ad is dated 10 Nov 2026, so on the real clock it became a baseline and no event was made.
- Fix: the test passes a fixed `now` (21 Nov 2026) to `run_scan`. Product behaviour unchanged.
- Checks: `tests/test_r9_account_scan.py` 18 passed; ruff clean. Full suite on 09b0ce5 before this fix: 2989 passed, 1 failed (this test).

### 2026-12-11 — Claude web search in Exa's place (competitor news and discovery)
- Why: the Exa account is out of credit (HTTP 402), so competitor news and discovery search found nothing; the owner asked to use Anthropic's search for now.
- `research/claude_search.py`: `claude_post` takes an Exa search body and answers in Exa's shape, so `ExaSearcher` and the checks are unchanged. One basic `web_search` per call (`max_uses` 1), Exa's excluded domains as `blocked_domains`, the date window in words and enforced on `page_age` afterwards (an undated page is kept as unknown, never treated as old).
- Evidence: a result's text is only the passages Claude cited from that page (`cited_text`, copied by the API); Claude's own sentences are not stored. A page it did not quote keeps address and title with empty text.
- Budget: `ExaSearcher(provider="claude_search")` reserves and settles against its own monthly dollar cap (`RI_CLAUDE_SEARCH_MONTHLY_CAP_USD`); cost = $0.01 per search + tokens at list price from `usage`. The discovery lane cap still applies, and its settled cost is read from either provider. The ops view lists the `claude_search` budget.
- Switch: `RI_COMPETITOR_SEARCH=claude` (default `exa`); off without an Anthropic key and a cap. `RI_CLAUDE_SEARCH_MODEL` overrides the model (default: the app's model). Other research (company facts, profiles) stays on Exa.
- Checks: `tests/test_r138_claude_search.py` 9 passed; competitor, research and account-scan tests 299 passed; ruff clean.

### 2026-12-11 — Phase 6.1: is a case study still listed? (migration 0131)
- `competitor_cases.last_listed_at` / `delisted_at`. Each sitemap read marks the read cases it lists; a read case it no longer lists gets `delisted_at` (cleared when listed again).
- A delisted case with a named client raises one candidate move: "Case study no longer listed: X (the work may still continue)". It never says the work or the relationship ended.
- Guards: a sitemap listing under half the case pages of the previous read is treated as a partial read (nobody delisted, and the previous count is kept for the next comparison). More than 3 cases and over 30% gone at once is treated as a site rebuild (marked, no moves). The first read is a baseline.
- The case list shows "No longer listed since …"; cases not checked since the migration are `unknown`.
- Rollback: drop the two columns.
- Checks: `tests/test_r139_competitor_case_listing.py` 3 passed; existing case tests (r80, r81) passed.

### 2026-12-11 — Phase 6.2: score axes per firm (`competitor_axes.py`, read model formula 6)
- Seven axes, no single ranking: overlap, momentum, capability evidence, commercial pressure, data coverage, plus threat and opportunity. Threat and opportunity have no value in the shared read model (they need deals or segment demand).
- Each axis records: value, version `axes-1`, explicit heuristic weights, the inputs it used and the inputs it could not use.
- Unknown is never zero. Overlap scales only over the known parts (`competitors.overlap`, which sets tiers, is unchanged). An axis lacking its main input has no value and says why, e.g. "Never checked" or "Case studies not read yet". A case study not found is not a weakness.
- Momentum counts confirmed active moves in 90 days (content posts and pressure moves excluded), not news volume. Pressure reuses `competitor_pressure.score_moves`. Coverage is kept separate from every performance axis.
- List rows carry only the axis values (page size budget kept). `GET /api/competitors/{key}/axes` gives the full detail. The rival page has a "Scores, one per question" panel.
- Checks: `tests/test_r140_competitor_axes.py` 5 passed; read-model tests (r124) passed; `tsc` clean (the frontend has no lint script; an earlier note said "lint clean", which checked nothing). Full suite on c8d5404 with 6.1–6.2: 2999 passed.

### 2026-12-11 — Phase 6.3: intelligence cards with review and feedback (migration 0132)
- `competitor_cards`: one card per confirmed move of medium or high impact, or per confirmed client move that names one of our accounts (through the case study's exact account match). Made when a move is confirmed (review or add); `competitor_readmodel.rebuild` backfills moves confirmed in the last 90 days that happened in the last 180 (a move dated only by year is left to a person).
- Each card holds: what changed and its evidence (the move's source, grade and date as precise as the source), why it matters (the reviewer's "So what", never generated), unknown codes, one action from the 8 in the spec (by move type, rule `cards-1`), the account when it matches, state (proposed, accepted, done, dismissed), owner, outcome and expiry (60 days for a proposed card).
- Unknown codes: source reported or estimate, imprecise date, no "So what", client claim unconfirmed, page taken down (the work may continue), no buyer-side signal, not our account.
- Client claims: a card proposes account research only when the account has its own active signal in the last 90 days. Otherwise the action is to monitor, and the card lists "no buyer-side signal". A delisted case is always monitor. No dissatisfaction or displacement is assumed.
- A move dismissed after it was confirmed dismisses its still-proposed card. Closing a card requires an outcome; closed cards stay closed.
- Never writes to the CRM or creates outreach.
  - Accepting, closing or dismissing needs competitors.record or competitors.manage, and each decision is audited.
  - The account on a card is shown only inside the reader's account scope.
- Feedback (useful / incorrect / duplicate / irrelevant / action taken) goes into the existing `feedback` table (`target_type` `competitor_card`), one vote per person per card. `GET /api/competitors/cards/quality` (manage) shows votes and outcomes per action type, for tuning the mapping.
- API: `GET /api/competitors/cards` (open / proposed / accepted / done / dismissed / expired / all, optional firm), `POST …/cards/{id}/decision`, `POST …/cards/{id}/feedback`.
- UI:
  - "Cards to decide" at the top of What changed, and "Cards about this firm" on the rival page's Moves tab. Each shows 5 cards, then a "Show all" button.
  - Polish strings added.
- Rollback: `DROP TABLE competitor_cards; DELETE FROM feedback WHERE target_type='competitor_card';`
- Checks:
  - `tests/test_r141_competitor_cards.py`: 4 passed.
  - Competitor test set (r65, r6x, r12x–r14x, r80, r81): 329 passed.
  - ruff clean; `npm run build` (tsc and vite) passed.
  - `check:ui`: 110 screens passed.
  - Screenshots en 1400 and pl 390 on both pages: no horizontal overflow and no console errors. 15 cards were made from the seeded moves.
- Not done: links to deals (needs deal-scope rules) and to proof assets. Planned with the battlecard slice.

### 2026-12-11 — Phase 6.4: demand and supply by segment, white-space hypotheses (`market_segments.py`, no migration)
- Cells are sector × market. Sectors are 12 keyword groups on free text (account segment, case client industry) plus "other". Markets are the `market_pulse` regions plus Rest of Europe and Elsewhere. Empty text is unknown and is not put in any sector.
- Demand per cell: the reader's accounts there, and how many have a buying signal of their own (active or expired, not a negative rule) in the last 90 days. Only accounts inside the reader's scope (`org_scope_sql`). Roles without `accounts.read` see supply only.
- Supply per cell: tracked rivals with a read case study whose client is in that sector and country, from the last 3 years. Undated cases are kept and counted apart. Cases with no client country count toward services only. Coverage (how many rivals' cases we have read, older, undated, no sector, no country) is returned and shown.
- Services: what rivals deliver per sector, from case services (8 groups). Demand by service is not known and the page says so.
- Our proof: active proof assets per sector.
- White space: a cell with at least 3 accounts with a signal, at most one rival with a case study there, and a known European or listed market. Always labelled a hypothesis, with what weakens it: case studies read from only n of m rivals, cases with no country, no proof of ours, and "a signal is a reason to look, not a confirmed need". Capped at 12.
- API: `GET /api/competitors/segments` (competitors.read). Database only, no external call.
- UI: Market map gets a "Demand and supply" view: white-space list, then a sector × market table (scrolls inside its own box on a phone; each cell has a full text label for screen readers). Polish strings added.
- Rollback: none needed (no schema change); remove the route and module.
- Checks:
  - `tests/test_r142_market_segments.py`: 3 passed (keyword groups and unknowns; counts with scope, the 90-day window, old and countryless cases; white space and its counter-evidence; API demand by role).
  - Competitor test set (r65, r6x, r12x–r14x, r80, r81, r116, r117): 352 passed. ruff clean.
  - `npm run build` passed. `check:ui`: 112 screens passed (the new view added to the list).
  - Screenshots en 1400 and pl 390: no page overflow, no console errors. The local sample shows one white-space hypothesis (Insurance · DACH, 4 of 5 accounts, no rival case) after adding demo accounts to the throwaway UI database.
- Not done: threat and opportunity axes from segment demand (Phase 6.2 left them without a value); demand by service.
- Deployed: PR #83 merged (0d48f06); the web service was live at 20:44. No worker change was needed.

### 2026-12-11 — Phase 6.5: growth journeys from filed accounts (`growth_journeys.py`, no migration)
- Production data on 11 Dec: 71 linked companies, **0 filings read**, and one revenue point and one headcount point per firm in observations. A path or cohort cannot be built from that without inventing history, so this slice uses filed accounts only. It shows its coverage, and is empty until filings are read.
- A firm's path is its full-year revenue from valid standalone filings of its main company. Each filing gives its own year, plus the year before as printed in the same statement. A figure for a year that a later statement prints differently is kept and marked `restatedTo`. Filings in review, consolidated filings, estimates, profiles and job adverts are never used. Currency is never converted.
- Trajectory needs at least 2 years between the first and last full year (periods ending on the same day of the year). The compound annual rate is classed grew (≥15%), shrank (≤−5%) or flat. These are heuristic thresholds, version `journeys-1`, and are stated on the page. A firm whose last year read ends more than 2 years ago is marked: the record stops, without saying why.
- Cohorts are grouped by revenue band in the first year, per currency (PLN and GBP bands). Each cohort lists the firms that stayed flat or shrank next to those that grew, to avoid survivorship bias.
- A single firm's journey lists its confirmed moves dated inside the window, beside the path. The page says plainly that order in time does not show cause. No lesson is generated.
- Our own firm is excluded (the internal benchmark stays in its restricted view).
- API: `GET /api/competitors/journeys` and `GET /api/competitors/{key}/journey` (competitors.read). Database only.
- UI: a "Growth journeys" view on the Market map, with cohort cards, a per-firm year table and moves, an empty state linking to the competitor filings page, and Polish strings.
- Rollback: none needed (no schema change).
- Checks:
  - `tests/test_r143_growth_journeys.py`: 3 passed. It covers the path from own and prior columns; review and consolidated filings left out; classes; the stale mark; GBP kept apart; restatement; moves inside the window only; 404 for our own firm and unknown firms; and role access.
  - Competitor test set: 355 passed. ruff clean.
  - `npm run build` passed. `check:ui`: 114 screens passed.
  - Screenshots en 1400 and pl 390 with three demo filings pairs in the throwaway UI database: no page overflow, no console errors.
- Not done:
  - Headcount paths: there is one dated headcount per firm, and filings' `employees_avg` is not read into paths yet.
  - Lessons with evidence, alternatives, transferability and an experiment: they need a person to write them, and a review flow.
  - Paths stay empty in production until filings are uploaded (41 Polish firms) or a Companies House key is set.
- Deployed: PR #84 merged (8822bb9); the web service was live at 21:19.

### 2026-12-11 — Fix to 6.4: "our proof" per sector used the wrong vocabulary
- Found by checking production. Proof assets are tagged with ICP segment keys (`fs`, `banks`, `software`, `commerce`, `specialist`), not free text. The keyword matcher put `fs` and `specialist` under "other". So the matrix understated our proof in every financial sector and could list "no proof of ours" as counter-evidence where we have some.
- `market_segments.PROOF_SECTORS` now maps the keys explicitly:
  - `fs` counts toward insurance, payments, banking, wealth and other financial services. It is a broad tag, and this is stated in the code.
  - `banks` counts toward banking, `software` toward software, and `commerce` toward retail and e-commerce.
  - `specialist` names no sector and is not counted.
  - Each asset counts once per sector.
- Account segments (demand) were checked against every label in production: the 30 most common map as expected ("Internet" goes to other).
- Checks: `test_r142` 4 passed (new: key mapping, withdrawn left out); r143, r65 and r116 passed; ruff clean.
- Card links to deals and proof were not built this session. Production has no rival recorded on any deal (`deal_competitors` is empty) and no card naming an account, so the links would show nothing yet. They wait until sellers record rivals on deals.

### 2026-12-11 — Market trends redesign: brief, explorer, sources (no migration)
- Why: the page was 15 sections of equal weight in one scroll. "What it means for us" was repeated in 5 places. Sources were 11 px grey text or hover-only, there was almost no time axis, and live and quarterly data looked the same.
- Backend (`ri/market_trends.py`): `HEADLINE`, `NEW` (what came in with the last check) and `TRENDS` (5 trends). Each trend has one claim, one chart (bars, buyer journey or regulation timeline), graded sources and one action with a link.
  - Every figure reuses one already on the page, with the same source and link. Nothing new is estimated.
  - Source levels: filing, regulator, analyst, industry, survey, secondary. A date that is month-only in the source stays month-only.
  - `GET /api/market-trends` adds `headline`, `new` and `trends`. Every existing key is kept.
- Frontend: `/market` now has three views (`?view=`):
  - Brief: headline, what is new, 5 trend cards and one focused chart with its sources panel and action, then our live data marked "Live data".
  - All trends and signals: an evidence map of the 75 research findings by market × topic (click a cell to filter), filters by market and kind of source, and a findings table (12 rows, then "Show all"; a row opens its statement and what it means for us). Below that sit every earlier section: decisions (now with a primary/secondary bar), the money, where it goes, who wins, rival groups, moves, buyers, fintech and actions.
  - Sources: the reports library, rival patterns and AI search.
  - Old `#section` links open the view that holds the section.
- Other changes:
  - A source chip (word and icon, not colour alone) on every trend source.
  - Quarterly SEC growth is drawn as a sparkline instead of a tooltip.
  - Charts grow once when drawn; reduced motion turns this off.
  - The "Market by market" grid was replaced by the explorer, so the `Markets` component was removed. Its data is unchanged.
  - Polish strings added.
- Rollback: revert the commit (no schema or data change).
- Checks:
  - `tests/test_r121_market_trends.py` (with a new brief test) and `tests/test_r122_market_pulse.py`: 12 passed.
  - `npm run build` (tsc and vite) passed.
  - `check:ui` on seeded sample data: 110 screens passed.
  - Screenshots of all three views, desktop 1440 and iPhone 13, en and pl: no horizontal overflow and no page errors. The only console error was a 401 on the sign-in page before login.
  - ruff on the changed files: one existing UP017 on an untouched line.
  - With `tests/test_r36_today.py` (its fixture is shared): 24 passed.
  - The full backend suite was started but stopped at this session's 30-minute limit before it finished, so it has no result here. CI runs it.

### 2026-12-11 — Phase 7 plan: map the five destinations onto the existing views
- The product already has five competitor views from the 5 Dec usability review: Rivals, What changed, Their clients, In our deals and Market map. The admin pages cover operations. The spec asks to keep the design system and navigation, so the destinations are mapped onto these views rather than renamed:
  - Command Center → Rivals home plus What changed (cards).
  - Competitor Explorer → the rival list (keyset pages) plus the rival page.
  - Market & Growth → Market map (positions, compare, pressure, demand and supply, growth journeys, where we stand) plus /market.
  - Sales Strategy → In our deals, Their clients and the proof library.
  - Operations → the admin competitor pages.
- Legacy URLs already redirect (`MOVED` in Competitors.tsx).
- Slices:
  - 7.1 Ask the Market through the existing assistant.
  - 7.2 A guard that every legacy and deep link resolves.
  - 7.3 An accessibility pass on the competitor views.
  - 7.4 Measured response size and time for the competitor read endpoints against the spec's gates.
  - 7.5 Gaps the audit finds (evidence drawer, compare selected firms).

### 2026-12-11 — Phase 7.1: Ask the Market (assistant tools, no migration)
- The existing assistant (in app and MCP) gains seven read tools on the competitor read model:
  - `competitor_overview`
  - `find_competitors` (keyset list)
  - `get_competitor`: one firm's page entry plus up to four sections (axes, cases, observations, financials, jobs, journey, presence) and, on request, its cards, with a link to the rival page.
  - `competitor_cards`
  - `market_segments`
  - `growth_journeys`
  - `financial_peers`
- Each tool sits behind its endpoint's permission and reads as the signed-in person through the app's own API, so account scope and role rules apply unchanged. All are read-only, with no web research.
- `financial_peers` removes our own restricted benchmark before the answer reaches a model. The figure stays on the peers page for people with `benchmark.internal`.
- The old `competitors` tool (the whole 500 KB tracker) stays, for existing MCP clients. Its description now points to the small tools.
- Instructions: a "Competitors and the market" section in the in-app prompt, plus one line in the shared MCP instructions. They require:
  - stating the period, filters, freshness and coverage;
  - linking rival pages and sources;
  - treating unknown as unknown, never zero, and never estimating a rival's figures;
  - labelling tiers, scores, white space and card actions as judgements, and giving counter-evidence;
  - saying that order in time is not cause;
  - saying plainly when the data cannot answer.
- Checks:
  - `tests/test_r144_ask_the_market.py`: 5 passed. Covered: tools by role (compliance gets none); one firm with sections, a page link, and invalid or unknown keys refused; segments with and without demand by role; journeys coverage; the benchmark present on the person's page but absent from the tool answer; the instruction text.
  - All assistant and MCP tests (r105, r116, r123, r124, r144, r2, r41, r71, r83): 107 passed. ruff clean.
- Not checked: answer quality against a live model (it needs a paid call). The tools and rules are tested, the model's wording is not.

### 2026-12-11 — Phase 7.2: link guard for the competitor views (no migration, no app change)
- New `frontend/visual/links.mjs` (`npm run check:links`). It reads the routes from `Competitors.tsx` itself (moved addresses, views, map modes, rival tabs, list tabs), so it cannot drift from the page.
  - Static part: every `/competitors/...` link written anywhere in `src` names a view that exists, and only query values that view reads (map `mode`, rival and list `tab`, deals `mode`, changed `period`). A link to an old address fails and says where it moved.
  - Browser part, as a signed-in admin: each of the 11 old addresses (`briefing`, `profiles`, `landscape`, `compare`, `pressure`, `moves`, `head-to-head`, `patterns`, `ai-search`, `method`, `review`), plus `/competitors`, an unknown view, `profile/<key>`, `profile`, `deal` and `deal/<id>`, lands exactly on its target. Admin targets must show a heading; anchor targets (`/market#patterns`, `/market#ai-search`) must show that section, which still holds after the Market trends redesign (#86) moved the sections into views. Each map mode, each rival tab and `deals?mode=record` opens with that mode or tab selected, not the fallback.
- CI: the static part runs in the `frontend` job; the browser part runs in the `ui` job after `check:ui`, on the sample data.
- Checks (local, `ri_ui` sample database):
  - Static: 53 links read, links OK. A probe file with four bad links (an old address, an unknown mode, an unknown tab, an unread parameter) failed with four messages that name each.
  - Browser: 17 old addresses and 12 deep links, links OK, no page errors. Run again after merging #86: still OK.
  - Deliberately broken build (`profile/<key>` dropping `?tab=facts`, one map mode removed): the guard failed on both. Source restored, rebuilt, passing again.

### 2026-12-11 — Phase 7.4: competitor read speed (migration 0133)
- Measured, without load on production: the app already logs every API answer slower than 1.5 s (`ri.api.timing`). Render logs since 4 Dec show `GET /api/competitors` (the whole tracker, and each view's cut) at 1.8 to 42 s, usually 2 to 4 s after warm-up. Rival pages (`/page`, `/presence`) and `/freshness` sometimes take 2 to 5 s. The gate is 500 ms warm.
- Locally (sample data) every competitor read answers in 5 to 55 ms, so the cost is production's data and storage, not the code path. One tracker build runs about 15 queries. `EXPLAIN ANALYZE` on production (read-only) found the two that scan the 62k-row award table:
  - the winner fingerprint in `competitors.winner_keys` hashed all 23,748 relevant awards on every build: 1.7 s;
  - the awards a tracked firm won (`winners && names`) filtered every relevant award: about 0.8 s.
  - Reads of that table are slow on production storage (62k rows in 4 s, while 200k generated rows count in 55 ms).
- Changes:
  - Migration 0133: a btree index on `awarded_contracts(updated_at)` and a GIN index on `winners` where relevant. Rollback: drop both indexes.
  - `winner_keys` fingerprints on `max(updated_at)` (one index probe). `renewals.recheck_awards` now sets `updated_at`, so every write moves it.
    - `updated_at` is the writing transaction's start time. A long transaction that commits after a later one can therefore leave the maximum unchanged, so the names are also read again at least hourly (`WINNER_KEYS_MAX_AGE`).
  - The tracker build is kept in `ri.page_cache`, keyed by account scope and language: two minutes, emptied by any change through the API. The tracker, each view's cut and a rival's page share one build. What is added per person (`can`, `waiting`) is added to a copy. A worker's news shows within the two minutes, the same rule as Buying signals and Today. `X-Page-Cache` says hit or miss.
- Checks:
  - `test_r83` (winner fingerprint rewritten: unchanged means no re-read, a new winner is seen at once, a winner that stops counting drops out, a late-stamped write shows once the names are old, and the relevance recheck moves `updated_at`): 10 passed.
  - New `test_r145_competitor_read_speed.py`, 3 passed. It checks that:
    - views and the rival page share one build;
    - language and scope get builds of their own;
    - per-person fields never leak;
    - a change through the API shows at once.
  - Competitor set plus r83, r97, r10x and r36: 561 passed. ruff clean.
- Not yet measured: production after deploy. To check: the slow-request log for `/api/competitors` over the next days, and `EXPLAIN` of the new fingerprint.

### 2026-12-12 — Market trends: one page per decision
- Finishes the redesign mock-up's "one trend opened" board, which #86 left out. Each of the six decisions in the research file now has its own page at `/market?view=decision&d=<key>`. The decision cards in "All trends and signals" link to it.
- The page shows:
  - **How sure are we?** Findings, primary against secondary, who published them, the markets they cover, confidence and the newest date, in words.
  - **When the evidence was published.** One dot per finding on a date line; a dot opens its finding.
  - **From evidence to action.** Each finding, with its source chip, statement, what it means for us and a link to the source. Then the decision and one place to act on it.
  - **Watch in our own data.** Three live signals per decision.
  - Previous and next decision.
- The watch list per decision is `DECISION_PAGES` in `ri/market_trends.py`. Signals come from the pulse: rival moves by kind, IT job offers, demand by market, US-listed revenue, AI-first and finance-heavy shares of rival groups, plus one new figure:
  - `pulse.billing`: won deals by the CRM's billing-model field, the last 12 months against the 12 before.
  - Deals without the field count as not known, and a share needs at least three known deals.
  - Shown to `forecast.read` only (sales managers, admins), as it is company-wide.
- A signal the reader may not see, or that has no reading yet, says so in words and never shows as zero.
- Checks (local):
  - `test_r121` + `test_r122` + `test_r36_today`: 26 passed. New tests: the billing mix (unknown is not zero, older and lost deals left out, too few for a share, not shown to a BDM) and every decision having a page whose signals exist.
  - ruff: no new findings (the UP017/UP035 ones were there before).
  - `tsc` and `npm run build` pass.
  - `npm run check:ui` with the decision page added to its routes: "UI check passed: 116 screens".
  - Playwright on desktop 1440 and iPhone 13, en and pl: no overflow, no page errors. A dot opens its finding, and next goes to decision 2 of 6.

### 2026-12-12 — Phase 7.4 on production
- Migration 0133 applied on deploy (`dep-dce7ta8u01pc73cuv7d0`, live 22:53 UTC, 11 Dec). `EXPLAIN ANALYZE` on production, read-only:
  - Winner fingerprint `max(updated_at)`: an index-only scan on `awarded_contracts_updated_idx`, **4.4 ms**. The hash it replaced took 1.7 s.
  - Awards that tracked firms won (`relevant AND winners && …`, five names): a bitmap scan on `awarded_contracts_winners_idx`, **66 ms**. It took about 0.8 s before.
- Still to read: the slow-request log for `/api/competitors` over the coming days. A cold tracker build still runs about 15 queries, so the 500 ms gate is not yet shown for a cold read.

### 2026-12-12 — Phase 7.3: accessibility of the competitor views (no migration)
- Method: axe-core 4.14 (WCAG 2.0 and 2.1, A and AA) on the 24 competitor screens (6 views, 6 map modes, 5 rival tabs, 7 admin pages), signed in as admin with sample data, on desktop 1440 and iPhone 13. Then a keyboard pass: Tab through each competitor view and report focused controls with no visible focus.
  - A first axe run reported almost nothing, because the local database was down and pages rendered empty. It was discarded and every result below comes from runs with data.
- Fixed:
  - Source grades (Official, Reported, Estimate) were `<i aria-label>` with no role, so screen readers dropped them, and a fact was read without its evidence grade. They now have `role="img"` (64 findings on 6 screens).
  - Positioning map: each rival marker opens its page but was announced as an image. Markers are now links ("Name: open their page"), and the chart is a labelled group, not an image holding controls.
  - Price columns (rival list): a focusable `div` whose label most screen readers ignore. They now have `role="img"`.
  - Freshness strip: managers' "Waiting for review" link sat inside the `<summary>`, a control inside a control. The summary keeps the count as text, and the link is the first line of the opened panel ("Review the moves waiting: N").
  - Their clients: the case-study links' accessible name did not contain their visible text ("case study 2024"), which breaks speech control. The visible text now forms the name, with the firm before it and the host and "opens in a new tab" after it, in screen-reader-only text.
  - Phones: tables that scroll sideways but hold no control (compare-mode table and three admin tables) could not be scrolled by keyboard. The app-wide scroll helper (`useScrollHints`) now gives such a strip a tab stop while it overflows (`data-kbd`) and removes it when the strip fits. `.ct-scroll` gets the same edge fade as other wide tables.
- Not defects, and allowed in the check with their reasons:
  - the Sales OS wordmark's contrast (a logotype, exempt under WCAG 1.4.3);
  - pressure bubbles' "label does not contain visible text". The label starts with the firm's name; axe joins the hidden count and the name into one string.
- Keyboard pass: every focused control in the 16 competitor views shows focus. The script flagged two charts at first, but both draw focus on a child: the pressure bubble's ring and the price column's bar outline with its tooltip.
- New `frontend/visual/a11y.mjs` (`npm run check:a11y`, `axe-core` dev dependency) runs in the CI `ui` job. It fails on any violation outside the allowed two.
  - It catches regressions: with the grade role removed again, it reported 125 problems; with the role restored, it passes.
- Checks:
  - `check:a11y` OK (24 screens × 2 views);
  - `check:links` OK;
  - `check:ui`: 114 screens passed;
  - `npm run build` passed.
- Polish strings added: "{}: open their page", "Review the moves waiting: {}", "on {}, opens in a new tab".
- Still needs a person: screen-reader wording in NVDA or VoiceOver, and the order of the 126 tab stops on the positioning map (each rival is one stop; the ranked lists below carry the same data).

### 2026-12-12 — Phase 7.5: evidence drawer and shareable comparisons (no migration, no new endpoint)
- Evidence drawer (`EvidenceDrawer` in `pages/CompetitorHistory.tsx`):
  - In the side-by-side comparison, each rival's value for ownership, headcount, revenue, homepage headline and open roles has an "Evidence" button.
  - The button opens a modal (native `<dialog>`) listing every dated reading of that one fact, newest first: the date the source gives, when we read it, the value, the source link and its grade. A partial reading is marked.
  - Readings load only when the drawer opens, from the existing read-only `GET /api/competitors/{key}/observations?predicate=` (database only, no external call).
  - A value with no readings says it was entered by hand or before readings were kept, and to check its source. Nothing is filled in.
  - Escape, the Close button or a click on the backdrop closes it, and focus returns to the button. Screen readers hear the firm and fact with the button name ("Evidence: STX Next, Ownership").
- Shareable comparison:
  - The picked firms live in the address (`/competitors/map?mode=compare&firms=a,b`). A link reopens the same comparison. Unknown keys and our own firm are dropped, and at most 4 firms are kept. With no `firms`, the default picks apply as before.
  - Each rival's page has "Compare side by side" in its header, which opens the comparison with that firm picked.
- Bug found by looking at the screenshots: the comparison table's line clamp (`.ct-cmp.clamp td .small`) also matched the drawer's table cells, because the drawer sits inside a comparison cell, so each reading's cells stacked in one column. A scoped override fixes it. The phone and desktop screenshots now show three columns.
- Guards:
  - `check:links`: per-view query keys (`firms` on the map) and a new deep link that must open with the rival picked.
  - `check:a11y`: the comparison screen is now also checked with the drawer open. With the Close button's name removed, it reported the problem inside the dialog on desktop and phone; restored, it passes.
- Checks:
  - `npm run build` passed.
  - `check:links` OK: 56 links, 17 old addresses, 13 deep links.
  - `check:a11y` OK: 25 screens × 2 views.
  - `check:ui`: 116 screens passed.
  - Browser script on desktop and iPhone 13: rival link to `firms=stx-next` with STX Next picked; 5 evidence buttons; drawer "STX Next: Ownership" with 1 reading; Escape closes it and focus returns; picking Endava updates the URL to `firms=stx-next,endava`; no page errors.
- Phase 7 is complete with this slice: Ask the Market (7.1), link guard (7.2), accessibility (7.3), read speed (7.4), evidence drawer and comparisons (7.5). Still open: reading the production slow-request log for cold `/api/competitors` reads, and screen-reader wording checked by a person.

### 2026-12-18 — Speed, the morning email's competitor and market review, "the market right now", every-signal campaigns
- Measured on production first (read-only: pg_stat_statements, the API's slow-request log, job and coverage counts). Production figures
  are kept out of this public repository; in short:
  - the sidebar counts, Today and Buying signals answered in tens of seconds on a cold read, and a budget-row lock held work for long;
  - the page-watch rotation paused for several days when monthly AI use passed its 70% reserve line, and many companies had no website
    or tracked pages yet; the Global lead database import was out of date;
  - collection only began in late November, so a "last 14 days against the 14 before" comparison is still mostly the initial load.
- Changes:
  - Sidebar counts never block a page (cold read answers `{"pending": true}`, background read); `ri.page_cache.get_or_load`: stale while
    refreshing (30 min), one shared read per key; Buying signals, the competitor tracker and Today use it. A change still empties the cache.
  - Budget reservations commit before the provider call (champions, research planner, approved enrichment), as `jobs/modelcall.py` does.
  - Forecast reads `RI_FORECAST_PIPELINE_ID` (10, New Business Pipeline); outreach deals stay on `RI_PIPEDRIVE_PIPELINE_ID`.
  - Signal campaigns: "Every buying signal" (each company written to about its strongest live signal), baskets, strongest first past the
    cap, signals re-read before approval. Lemlist push unchanged and off.
  - Morning email: your deals (pipeline bars, what moved, stuck 30+ days), buying signals by basket, and "Competitors and market" (most
    active rivals and themes, 30 days against 30; demand per market; Polish IT job market), with the market_pulse helpers the page uses.
  - `ri/market_now.py`, `GET /api/market-now`, "The market right now" on Market trends: fixed rules (5 items, 25% move), plain words,
    baseline guard (14 days after collection began) and collection guard (25% fewer pages read: falls hidden), refreshed under a data
    fingerprint. Evidence only; no model call.
  - Coverage: company facts 120 companies a day (`RI_COMPANY_FACTS_PER_DAY`); malformed links no longer fail a page scan.
- Checks: targeted suites for every change passed; the full backend suite passed locally and in CI; `tsc` and `vite build` passed.
  Screens and emails looked at with invented data only.
- Still needs a person: upload the current Global lead database (.xlsx) in Admin > Imports; after deploy, re-read the slow-request log.

### 2026-12-18 — Review of the whole system and Phase 1 of the improvement plan (migrations 0138, 0139)
- Review (read-only, production aggregates only; figures kept out of this repository): collection works, delivery did not. The fixes below
  are the parts where data was collected and then lost, hidden or broken. Remaining plan: one search across everything, saved searches
  with alerts, Today as the one to-do list, tender bid workflow; then new sources (Nordic/Swiss/Polish portals, renewals from award
  history, missing signal detectors, LinkedIn signals via lemlist watch lists); then outcome feedback into rule weights.
- **e-Zamówienia (Polish national tenders).** From 1 Dec `/Board/Search` answered the production worker 403 while `/notice` on the same
  host kept answering it; one 403 marked the source failed and every later run was skipped.
  - Checked against the live service: `/notice` ignores `PageNumber`, requires `PublicationDateTo` (compared by date), returns notices
    oldest first and honours `PublicationDateFrom` to the second. The connector now reads by publication time, 100 a request, 0.5 s
    apart, at most 150 s a run (lease 300 s), every 6 hours; the HTML body (~35 KB a notice) is dropped; an old `page=` cursor re-reads
    its window from contract notices. Live read from here: two days of notices in 20 requests, 23 s.
  - `ingest/pipeline`: a 403 (`access_denied`) keeps a source scheduled, degraded, until 7 refused runs in a row; a bad key (401) still
    stops it at once. Migration 0138 brings back sources the old rule stopped and sets Poland's interval and endpoint.
  - Polish award winners (names, national ids), below-threshold flag and order type are kept in `source_detail` (were read and dropped).
- **TED change notices.** eForms change notices carry `change-notice-version-identifier` and arrive as notices of their own. Each was a
  second tender and the original kept its old deadline (an extended tender could be expired). Now the change is applied to the original
  (it stays the tender; status `amended`), the change notice is kept as `superseded` with `merged_into` (migration 0139: `procedure_ref`,
  `merged_into`, status value; CHECK replaced NOT VALID then validated). Re-reading the original does not undo the change. Counts of new
  tenders (market now, morning email) and the account page leave superseded rows out. TED's estimated value and currency are read at
  intake, so the value filter sees TED notices before their AI summary.
- **Competitor moves.** Every collected move waited for a person and the review queue had stopped the page since late November; most
  of the queue was the firms' own blog posts. `competitor_watch.triage` after every check: low-impact official facts (register awards,
  complete job scans, new case study/service/team pages, homepage headline) are published as "Automatic · not reviewed"
  (`reviewed_by` = `auto:<rule>`); a feed or site-news item whose title announces nothing (English, Polish, German verbs; how-to and list
  titles excluded) is set aside; candidates unreviewed for 30 days expire. Medium/high impact still waits (needs a "so what"). The feed
  check no longer makes blog posts into moves. Checked against the real queue's titles: only the genuine announcements are kept.
- **Buying signals.** One 600-row cut over all companies became at most 12 signals per company (3,000 in all), so no company drops off
  and the per-kind counts are whole. `worth_showing`: rules with a `cut` verdict never count; CAP-03 counts only next to a signal of
  another family at the same company (its own verdict note).
- **Web search.** Exa answers 402 (out of credit) since about 10 Dec for every Exa use except competitor checks, which already used
  Claude web search. `research/web_search.py`: one switch (`RI_WEB_SEARCH`, else `RI_COMPETITOR_SEARCH`, already `claude` in
  production) now also moves discovery searches and follow-ups, company facts, identity matching and company/person research to Claude
  web search, booked to the `claude_search` cap. `includeDomains` maps to the tool's `allowed_domains`. People search and the champion
  re-check stay on Exa (they look up LinkedIn profile pages).
- Checked, not a problem: country codes stored as ISO-3 (TED) and ISO-2 (others) are normalised on read (`market.alpha2`).
- Commands and results:
  - `pytest tests/test_r9_account_scan.py tests/test_r1_pipeline.py` → 45 passed (BZP by time, old cursor, time limit, no-progress
    guard; 403 rule; migration 0138; TED change notice end to end incl. re-read order and idempotence; TED value at intake).
  - `pytest tests/test_r146_competitor_triage.py` → 5 passed; competitor/freshness/market/digest set → 357 passed.
  - tender/procurement/Today/intel/market/pipeline/source set → 873 passed; profile/account set → 41 passed.
  - buying/signal/campaign/people/heat/lead set → 943 passed; `test_r29` new tests → 2 passed.
  - `pytest tests/test_r147_web_search_choice.py` → 5 passed; discovery/research/identity/competitor/search set → 637 passed.
  - ruff (CI selection) → all checks passed; `tsc --noEmit` and `vite build` passed; `STATIC_ONLY=1 npm run check:links` → links OK.
  - full backend suite (`pytest backend`) → 3104 passed.
- Needs a person: deploy (migrations 0138/0139 run on start); confirm `RI_CLAUDE_SEARCH_MONTHLY_CAP_USD` covers the added searches
  (each about $0.01–0.03); decide whether to activate the lemlist watch lists (they spend lemlist credits) or top up Exa for people search.

### 2026-12-19 — Phase 2 (one place to act) and the first part of Phase 3 (migrations 0140–0143)
- How it was built: seven parallel workers were tried first and stopped on the usage limit with only scaffolding; their unreviewed files were
  read, and what was kept was tested before use. Three things in them did not exist and were fixed (a market cache key and `PageCache.peek`,
  an `awards=False` argument of `competitors.presence`, a request model that clashed in name with another). Everything below was then
  built and tested here.
- **One search** (0140). `/api/search` also finds public tenders (open first; superseded change notices never), relevant awarded contracts,
  tracked rivals and their confirmed moves, live buying signals and people by name, with the scope and permissions of the pages each hit
  opens; when nothing matches it offers close company and rival names (trigram word similarity; one misspelt word is found, two typos in
  short words are not). Trigram indexes sit on exactly the searched expressions (checked with `EXPLAIN` with sequential scans off on a fresh
  migrated database). `GET /api/tenders/notice/{id}` and a "the tender you searched for" card; the Search page's target-market restriction
  is now a switch; event hits open the account, not the retired explorer page.
- **Bid / no bid** (0142). One audited decision per tender (stage, owner, reason required for a no bid, notes); a Today answer lands in it
  with the reason given there, and undo puts back what was before (a later change stands). Hourly lane `tender_reminders`: in-app reminders
  14, 7 and 2 days before a deadline, once per step and deadline. Tenders show the decision, the reminder and the buyer's usual winners from
  earlier awards (or "no award history"). No CRM write anywhere.
- **Today** now also shows: your tender deadlines, rivals' moves at your accounts (a move published by a fixed rule is marked), the market's
  top changes (read from the cache the Market page uses; Today never waits for it), and the review queue for reviewers.
- **Saved searches and alerts** (0141). Save the filters of Tenders or Buying signals, follow a rival, or switch on one of four ready-made
  alerts; matching runs the pages' own code as that person. The first check is the starting point; an item is alerted at most once (claimed
  before the send); a send that provably never left is retried three times, any other failure is recorded and not repeated. Email or Slack
  direct message, only to the person; the daily brief now also goes to people who switched it on (My alerts under Connections).
- **Awards**. `renewals.link_buyers` now uses the shared company matcher (auto_link only), remembers names that matched nothing for 30 days
  (0143); more linked buyers widen the Renewals page, the "contract ending" alert and "usual winners".
- **Competitor news**: six kinds of question per firm in rotation, Polish wording for Polish firms; same number of searches per run.
- **Signals**: COM-01 (funding) 1.1.0 counts any classified round, still weak alone.
- **Market trends**: technology demand index (weekly, share of the ads read, no trend before a baseline; nothing stored from under 200 ads).
- Checked, not built: Doffin (official API needs a free key; the site's internal interface is not used) and simap.ch (public JSON API found,
  terms unreadable from here) — see the source registry.
- **Not done** (each is a separate piece): the Swiss connector (terms to be read first); Hilma, Udbud, platformazakupowa (not checked); UK award
  winners into `awarded_contracts`; signal rules CAP-09, MAN-02/03 and broader MAN-01 roles (the AI extractor's vocabulary must change too),
  regulation (KSeF, NIS2, CRA, DORA register) and stop signals; discovery beyond finance; job readers for Traffit, BambooHR, Breezy and No Fluff
  Jobs advert history; competitor case-study rotation; the salary index and competitors' share of public wins; reading lemlist watch-list
  signals (the team's lists are drafts or out of credit, so there is nothing to read yet); merging Feed, Insights and Market now into one view.
- Commands and results (actual):
  - `pytest tests/test_r148_unified_search.py` + existing search tests → 31 passed.
  - `pytest tests/test_r149_tender_decisions_today_hub.py` → 7 passed; Today, market, page cache, feedback, scheduler set → 445 passed.
  - `pytest tests/test_r150_saved_search_alerts.py` → 9 passed (includes a smoke run of every kind through the pages' own code).
  - `pytest tests/test_r151_award_buyer_links.py` + renewal/award set → 36 passed; `test_r152_competitor_news_families.py` + competitor set → 285 passed.
  - COM-01: rule/fixture/signal set → 1226 passed, then 2 deliberate updates (the fixture-coverage gate needs 3 negatives; the weak-alone test pins
    versions) → 453 passed.
  - `pytest tests/test_r153_skill_demand.py` + pulse tests → 21 passed.
  - `tsc --noEmit`, `vite build`, `STATIC_ONLY=1 npm run check:links` → passed after each frontend change. `npm run check:ui` and `check:a11y`
    (they need a running server and a seeded database) were NOT run.
  - Full backend suite (`pytest backend`) → 3139 passed in 24 min (started before the last test below was added).
  - `test_r149` migration test (0142 copies earlier Today answers once, re-runnable) → passed on its own.
