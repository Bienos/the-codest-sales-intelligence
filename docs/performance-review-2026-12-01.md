# Performance review, 1 December 2026: why pages feel slow, and the fix

## What was measured (production, read-only)

| | |
|---|---|
| Database size | 371 MB, about 16,000 events; 99.97% of reads served from memory. **Data volume is not the problem.** |
| Buying signals main query | best 5.7 ms, average 102 ms, worst 811 ms (pg_stat_statements) |
| Same query, timed once | 1,584 ms with every page in memory; key lookups 50-100x slower than normal |
| `count(*)` on 1,129 in-memory rows | 104 ms, then 0.7 ms a moment later |
| Tenders read used by the same page | average 542 ms, worst 5 s |
| Most expensive statement overall | `UPDATE provider_budgets ... reserved` average 1.2 s, worst 112 s (lock waits) |
| Worker's heaviest repeated reads | several 1-2 s whole-table scans (events by notice id, newest workbook row, ...) |

The same work taking 6 ms or 800 ms points to a database **short on CPU**: the Supabase compute looks like the smallest size (shared,
burstable CPU: 224 MB shared buffers, 60 connections), and the background worker (six page-watch threads plus lanes) uses it all day. The
API runs on Render's 0.5 CPU plan and redeployed about 18 times in three days (auto-deploy on every commit), each time starting cold.

## How it is connected

```
Browser ──► Render web (0.5 CPU, 1 instance) ──┐  pool of up to 10 connections, Supabase session pooler
                                                ▼
Render worker (page watch, research, sync) ──► Supabase Postgres (Frankfurt, Micro-size compute)
Render scheduler (every 5 minutes)        ──►
```

The shape is the usual, sound one for a product this size: one modular monolith, one Postgres, the job queue in Postgres
(ADR 0001, 0002), app and database in the same region. What differed from common practice was how the pieces share the database and
*when* the work is done:

| Practice | Common | Before | Now |
|---|---|---|---|
| Heavy page work done once, reused | cached or precomputed read model | recomputed on every click | kept per person and view for 2 minutes (`ri.page_cache`) |
| Filters reshape rows already read | yes | every filter re-read the database | answered from the kept rows |
| Returning to a page | shows the last view at once, refreshes behind | blank, then a full read | shown at once, refreshed behind |
| Request timing visible | Server-Timing / slow log | none | `Server-Timing` header, warning past 1.5 s |
| Jobs never hold shared locks across network calls | yes | discovery held the Exa budget row during the Exa call | committed before the call |
| Hot lookups indexed | yes | two worker lookups read whole tables | indexed (migration 0093) |
| Background work isolated from interactive reads | replica or separate compute | shared small CPU | unchanged (costs money: see below) |

## What changed (no new services, no cost)

* **`ri/page_cache.py`**: an in-memory cache (the API is one process). Buying signals is split into `_base` (every database read for one
  person and view: window, region, search, your research) and `_view` (filters and order). The base is kept 2 minutes. Correctness:
  per person (never shared), cleared by any change made through the API, bypassed with `fresh=1` (the page sends it when a signal check
  finishes or on "Try again"), and a read started before a change is never stored. Answer header `X-Page-Cache: hit|miss`.
* **Buying signals page**: remembers the last 12 views in memory, shows one at once when you come back, then refreshes it.
* **`ri/api/app.py`**: `Server-Timing: app;dur=…` on every answer, and `slow request: …` in the log past 1.5 s.
* **`ri/discovery/run.py`**: the Exa reservation is committed before the web call (as `ri.research.exa_search` already did), and given
  back if the call fails unexpectedly.
* **Migration 0093**: indexes on `events (attrs->>'notice_id')` and `staging_sheet_rows (observed_at)`.

## Still open, and they cost money (owner's decision)

1. **Supabase compute one size up**, then watch Database → Reports → CPU. The single largest lever for the slow first load.
2. **Render web service to 1 CPU** and **auto-deploy off** (render.yaml already says `autoDeploy: false`; the live service has it on).
3. If the worker still crowds out the app after 1.: lower `RI_PAGE_WATCH_THREADS` in working hours, or a read replica for the API.
