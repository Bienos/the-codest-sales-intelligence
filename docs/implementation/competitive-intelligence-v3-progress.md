# Competitive intelligence v3 — progress journal

Resume here after a break or a new session: read this file, then the [plan](competitive-intelligence-v3-plan.md), check `git status` and the
branch, and run the **next smallest task** below. Keep entries short; record only commands actually run and results actually seen.

## State

- Branch: `claude/optimistic-hamilton-kcxkc3` (base `main` @ `dbffa45`).
- Phase: **2 — evidence and identity, in progress**: identity link done (2.1); observations (2.2) and source plan (2.3) next.
  Milestone 1 complete and reviewed (fixes in the 2026-12-08 review entry). Local only; not deployed; production migration needs owner approval.
- Migrations added: `0122_competitor_watch_success.sql`, `0123_competitor_read_model.sql`, `0124_competitor_identity.sql` (additive, re-runnable).
- Feature switch: `RI_COMPETITOR_WATCH_MODE=legacy` → single weekly `competitor_watch` job (default: split daily `competitor_check` jobs).

## Next smallest task

1. Phase 2.2 — append-only `competitor_observations` (predicate, typed value/unit, period + precision, source URL, grade, excerpt, extractor
   version, completeness, idempotency key); collectors append where they `set_fact` (clutch `competitor_sources.py`, roleMix, aws; jobs in
   `competitor_watch.open_roles`; hero in `competitors.review_move`); backfill the seed facts with their own `asOf` precision only.
2. Phase 2.3 — source plan per firm × check (active / missing / not_applicable / blocked / unsupported, manual overrides) feeding coverage.
3. Phase 1 UI remainder (deferred to Phase 7 consolidation unless needed earlier): Competitors page on `/overview` + `/list`; identity review screen.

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

