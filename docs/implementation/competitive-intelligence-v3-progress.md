# Competitive intelligence v3 — progress journal

Resume here after a break or a new session: read this file, then the [plan](competitive-intelligence-v3-plan.md), check `git status` and the
branch, and run the **next smallest task** below. Keep entries short; record only commands actually run and results actually seen.

## State

- Branch: `claude/optimistic-hamilton-kcxkc3` (base `main` @ `dbffa45`).
- Phase: **1 — protect the runtime: Milestone 1 complete** (local; not deployed; production migration needs owner approval).
- Migrations added: `0122_competitor_watch_success.sql`, `0123_competitor_read_model.sql` (additive, re-runnable).
- Feature switch: `RI_COMPETITOR_WATCH_MODE=legacy` → single weekly `competitor_watch` job (default: split daily `competitor_check` jobs).

## Next smallest task

1. Phase 1 remainder: use `GET /api/competitors/list` + `/overview` on the Competitors page (Rivals list paginated; overview card), keeping
   `/api/competitors` for the views that still need the full profiles; add `/competitors/clients`, `/competitors/deals` to `frontend/visual/check.mjs`.
2. Operations: per-check job duration/outcome in Administration (data is already in `jobs.result` of `competitor_check`).
3. Then Phase 2 (identity link to `organizations`, source registry table, append-only observations).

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
- Full backend suite → _see entry below_.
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
