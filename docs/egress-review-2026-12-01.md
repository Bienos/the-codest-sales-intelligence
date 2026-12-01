# Database egress, round three (1 December 2026)

Goal: stay on Supabase's free plan (5 GB of egress a month, nothing paid). Rounds one and two cut the biggest reads; the 7.01 GB shown for
the billing period is a running total and does not go down. Measured on 1 December, once those rounds were live, the heavy statements had stopped
(no new calls to the initiative rewrite, the rule re-read or the full-document syndication read), and in four minutes the busiest statement read
about 4,000 rows. What is left is mostly pages people open and the background loops below.

## What changed

| # | What | Where | Why it saved |
|---|------|-------|--------------|
| 15 | **Workers are woken by the database.** A trigger on `jobs` sends a notification (`ri_jobs`) when a job is ready; each worker lane waits for it. | `migrations/0091_jobs_wake.sql`, `ri/jobs/wake.py`, `ri/cli.py` | The two lanes asked for work about every 3 s and every 5 to 30 s, and almost always found nothing (about 30,000 round trips a day). Now an idle lane looks on its own once a minute. |
| 16 | **Account scores are read only when something changed.** The scheduler asks the database for a fingerprint of the active signals and stops (a few bytes) when it matches the last run; a full recompute still happens once an hour because signals fade with time. | `ri/scoring.py` | Every 5 minutes it read every active signal (about 185 rows a call, 2,700 calls so far) to write the same scores back. |
| 17 | **Slow checks run weekly instead of daily or hourly**: top-accounts page check, source test, competitor checks, competitor case studies, tender re-judging. The saved web searches stay hourly: they keep newly added priority accounts covered. | `ri/scheduler.py` (lane cadences), Polish labels | Fewer runs, fewer reads. Gmail and Lemlist sync, new tenders, the rotating page check, AI summaries and the job queue are unchanged. |

## Safety

* The worker never depends on a notification. The listener checks that the migration's trigger exists and that it hears its own probe; if it does
  not (an old database, a lost connection, a pooler that does not pass notifications) the lanes poll as before, by themselves, and the listener
  reconnects every 15 seconds. Needs the Supabase **session** pooler (the one `render.yaml` already asks for).
* Migration 0091 is a function and a trigger only. To undo it: `DROP TRIGGER jobs_wake ON jobs; DROP FUNCTION jobs_wake();`.
* A lane can still be run at once from Administration; the weekly cadence only changes the automatic run.

## Not done, and why

* Staying on the free plan is not guaranteed. The numbers above are from row counts, not bytes; check the Supabase "Egress per day" chart after
  deploy. The pages people open (company and people lists, Today) are now the largest remaining reads.
* Moving the database to Render would remove egress entirely (traffic would stay on Render's network) but costs money and takes a migration.
