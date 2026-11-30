# Database egress review, 30 November 2026

Supabase's free plan includes 5 GB of egress a month. From 20 to 30 November the project used 6.16 GB, and the daily figure was still
rising (about 1.3 GB on 30 November). Egress is every byte the database sends back. The API, the worker and the scheduler all run on Render,
so every row they read counts, even when the page or the model then uses only a small part of it.

## How this was measured

`pg_stat_statements` has been on since the project was created, so it covers the whole period. For the 150 statements that returned the most
rows, Postgres' own estimate of the row width (`EXPLAIN (GENERIC_PLAN)`) was multiplied by the rows returned. Together, the top 40 come to
about 4 GB of the 6.16 GB. The rest is many small queries, protocol overhead and connection set-up. These are estimates: the plan widths
are stored (compressed) sizes, and the wire carries text, which is usually a little larger.

## The assistant (chat) is not the cause yet

Only 15 questions have been asked in the in-app assistant (28 to 30 November, two people), and nobody has called the MCP connector. Egress
was already climbing from 21 November, before the assistant existed.

What makes the assistant risky as it gets used: each look-up runs the same SQL as the page it reads. One `open_tenders` look-up read about
2.3 MB from the database to give the model at most 40 KB. An answer that looks up 4 to 6 things could cost 5 to 15 MB of egress. At ten
people asking twenty questions a day, that is gigabytes a day. The fixes below make those pages light, and the assistant now answers a
person's identical look-up from memory for two minutes (`ri/assistant/tools.py`, `ReadCache`). This also covers repeats inside one answer,
follow-up questions, and people's own Claude or ChatGPT through MCP.

## Where the egress went, and what changed

| # | What | Code | 10 days, before | After (est.) |
|---|------|------|-----------------|--------------|
| 1 | Open tenders list. Every call read all ~1,300 open notices with their full English and Polish summary and official extra fields (about 2.3 MB) to show 30 to 50. The tenders page, Today, the calendar and the assistant all used it. | `ri/tenders.py`, `ri/tender_sector.py`, `ri/calendar_events.py`, `ri/api/today.py` | ~1.2 GB | ~0.35 GB |
| 2 | Lead-list research rows, about 1.5 KB of JSON each, read whole. The hourly priority-account ranking used 2 values from each, and Today's research log used about half of each row. | `ri/discovery/plans.py`, `ri/api/today.py` | ~0.95 GB | ~0.25 GB |
| 3 | Syndication check. Each new page was compared with every grouped page within ±14 days (about 550 rows) in Python. Now the database returns only the candidates with the same title or similar text (trigram similarity of at least 0.25), and the exact 0.55 shingle test still decides. All 121 pairs grouped so far in production pass this pre-filter. | `ri/events/origin.py` | ~0.4–0.6 GB | ~0.01 GB |
| 4 | Job-queue polling. 435,000 checks found work 6,757 times, and each empty check returned the full 21-column row description. A claim now returns only the id, and the background lane slows from 5 s to at most 30 s while idle. Interactive jobs still start within 3 s. | `ri/jobs/queue.py`, `ri/cli.py` | ~0.3 GB | ~0.07 GB |
| 5 | Initiative refresh every 5 minutes. It read every active initiative and rewrote the same STALE note on each stale one: 130,000 needless updates. Now it reads only the stale ones (84 of 512) and writes only on a change. | `ri/initiatives/lifecycle.py` | ~0.22 GB | ~0.04 GB |
| 6 | Signal rule definitions (about 13 KB) were read again for every event judged (14,000 times). They are now kept in memory and read again only when a 32-character fingerprint of the active set changes. | `ri/signals/persist.py` | ~0.19 GB | ~0 |
| 7 | Relink scan read each unmatched event's whole `attrs` to use one key. | `ri/events/relink.py` | ~0.1 GB | ~0.01 GB |
| 8 | Collectors' upserts and tender event emission read whole notice and job rows (`SELECT *`) to compare four fields. | `ri/ingest/pipeline.py`, `ri/events/structured.py` | ~0.08 GB | ~0.02 GB |
| 9 | Regulatory deadlines on Today read each event's whole `attrs` to show five keys. | `ri/regulatory_calendar.py` | ~0.08 GB | ~0.02 GB |
| 10 | The platform health check (`/readyz`) queried the database about every 4 s. It now does so at most every 30 s. | `ri/api/app.py` | ~0.02 GB | ~0 |
| 11 | The sidebar's counts (worked out from the whole Today brief) were refreshed every 5 minutes in every open tab, including background tabs. Background tabs no longer ask, and they refresh when they come back into view. | `frontend/src/components/Sidebar.tsx` | grows with open tabs | — |

Second round (same day):

| # | What | Code | 10 days, before | After (est.) |
|---|------|------|-----------------|--------------|
| 12 | People list. All ~3,400 people were read whole for every page, then filtered and sorted in Python. Now a slim read (about a third of each row) filters, sorts and counts, and only the page shown is read in full, with its companies' full signals. | `ri/api/people.py`, `ri/signals/seller.py` | ~0.13 GB | ~0.05 GB |
| 13 | Job postings behind the best-fit service. Every open posting of each company was read, but only engineering roles count (36% of 2,131). Now the database returns the engineering roles plus one posting per company, so "they have open roles" still holds, and the exact pattern still decides. | `ri/solutions.py` | ~0.05 GB | ~0.02 GB |
| 14 | Competitor tracker. All ~6,500 distinct contract winners were read on every view, using about 1.4 s of database time each. They are now kept in memory and read again only when a fingerprint of the winners changes. | `ri/competitors.py` | ~0.03 GB | ~0 |
| 15 | Company name matching ran the same trigram search twice per name (340,000 searches, about 2,000 s of database time). It now runs once and both steps reuse the rows. | `ri/identity/resolver.py` | CPU | half |

Together, rows 1 to 14 were about 3.8 GB of the 6.16 GB and should come down to about 0.9 GB, **roughly 47% less egress overall**. Pages and
the assistant show exactly what they showed before. `tests/test_r83_database_egress.py` pins each saving, including that a light tender list
fills in to exactly the same items as the full one, and that a people page equals the same people read whole.

## What this does not solve

- **The free plan is still too small.** Halving 1.3 GB a day leaves about 0.6 GB a day, which is roughly 18 GB a month. Either the
  background work runs less often, or the project needs a paid plan (Supabase Pro included 250 GB of egress when this was written; check
  current pricing).
- **Connections are not the problem.** The pooler logged 54,000 `get_auth` calls, but its own logs show the app opens about 26 connections
  an hour (12 of them from the 5-minute scheduler cron, the rest from the API pool renewing its connections). That is roughly 4 MB a day of
  handshakes. The rest of those calls are the pooler checking credentials for itself, so nothing was changed there.
- **The relink job** re-checks up to 300 unmatched findings every 5 minutes whenever any new company appears. It is cheaper now (one trigram
  search per name), but if name matching shows up in database CPU again, the next step is to re-check only names that could match the new
  companies.

## Checking it after deploy

`render.yaml` has `autoDeploy: false`, so nothing changes until `ri-api`, `ri-worker` and `ri-scheduler` are deployed. Then:

1. Run `select pg_stat_statements_reset();` once, so the counts start fresh.
2. After a day, run the same top-rows query again and compare. The tenders list, `legacy_account_research` and `source_documents`
   statements should have dropped out of the top.
3. Watch the "Egress per day" chart in the Supabase dashboard. It refreshes hourly.
