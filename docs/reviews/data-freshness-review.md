# Data freshness review, 29 November 2026

Can sellers rely on what the app shows? This review answers three questions: how often each kind of data is refreshed, what the
production database showed on 29 Nov 2026 (about 23:00 UTC), and what was changed so that every screen says how fresh it is and can be
refreshed by hand. The buying-signal research behind section 4 is in `docs/research/buying-signals-research-2026-11-29.md`.

## 1. How often each kind of data is refreshed

The scheduler (Render cron `ri-scheduler`) wakes every 5 minutes and only queues work; the worker (`ri-worker`) does it. Every lane is
listed in Administration, System health, with its last run and result (`scheduler_lanes`).

| Data | What reads it | How often | Refresh by hand | Freshness shown to sellers |
|---|---|---|---|---|
| Buying signals: news, vendor, regulator, company and job sources (85 active sources) | `source_run` per source | each source's own interval, 24 to 48 h (average 27 h for news, 38 h for vendors) | Buying signals, "Refresh now" (15 min cooldown) | Buying signals page: last check, next check, running |
| Public tenders (TED, Find a Tender, Contracts Finder, BZP, German notices) | `source_run`, procurement family | every 24 h; open notices re-checked for status | Tenders, "Refresh now" | Tenders page: last updated; data-trust dot "Public tenders" (promise 36 h) |
| Tender summaries (AI) | `tender_summaries` | every 2 h while open tenders in our sectors have none, 150 a run | Tenders, ask for summaries (administrators) | per tender |
| Award notices (renewals) | `ted_awards_window` | daily, last five weeks | – | Renewals page |
| Target accounts' own pages | `account_scan` | 25 priority accounts daily; starred accounts weekly; the rest rotating, about 20 a day | Company page, "Check for news" | Company page: source coverage |
| Hiring signals (hard to fill) | `hard_to_fill_roles` | daily | – | on the signal |
| Competitors, per firm: homepage, sitemap, own feed, job systems | `competitor_watch` | weekly for tiers 1 and 2, monthly for tier 3 | **new**: Competitors, profile, "Check now" | **new**: strip on Competitors and badge on each profile |
| Competitors, per firm: news (Exa) | `competitor_watch` | weekly tier 1, monthly tier 2, none tier 3 | **new**: "Check now" | **new** |
| Competitors, per firm: Clutch, KRS, Companies House, AWS | `competitor_watch` | monthly | **new**: "Check now" | **new** |
| Competitors, all firms at once: contract awards and tenders won, justjoin.it offers, vendor partner pages | `competitor_watch` | daily, daily, weekly, monthly | – (a per-firm press would move the shared mark for every firm) | **new**: in the strip's details |
| **New**: competitor case studies (AI) | `competitor_cases` | weekly tier 1, every two weeks tier 2, monthly tier 3; the backlog a few pages a day; at most 25 pages a run | "Check now" on the profile reads them too | **new**: "What they build" card, with "read X ago" per case |
| Pipedrive deals and activities, Lemlist | `crm_sync`, `lemlist_sync` | hourly | Forecast, Sync Pipedrive | data-trust dots (promise 2 h) |

The freshness promises in `ri/freshness.py` (Pipedrive and Lemlist 2 h, tenders 36 h, findings 1 day, scheduler 15 min, worker 20 min) send
one Slack message when a feed falls behind and one when it recovers. `GET /healthz/freshness` answers 503 when the scheduler or the worker
stops, for an outside uptime monitor.

## 2. What production showed (29 Nov 2026, about 23:00 UTC)

Read-only queries against the production database.

**Healthy**
- Scheduler and worker: heartbeats 6 min and 22 s old.
- All 85 active sources were read successfully in the last 24 hours (42 news, 20 vendor, 8 regulator, 5 procurement, 4 jobs, 4 company
  sites, 1 event, 1 standards body).
- Tenders: last successful read 19:11 UTC; 1,047 open notices and 1,027 awards first seen in the last 7 days.
- Pipedrive and Lemlist synced within the hour. Daily pipeline snapshot present.
- Every tracked competitor had every applicable check run within the last 8 days (homepage 48 firms, news 39, sitemap 20 due so far, Clutch
  and AWS 30, careers 26).

**Problems found**
1. **Tender summaries were stuck (fixed in this branch).** Only 452 of 3,385 open notices had a summary. 32 summary jobs had failed with
   "the answer was cut off at the length limit (12,000 tokens)": a batch of eight notices in two languages did not fit. The queue treated
   that as a network error (`transient_network`), retried it five times, and the replay lane replayed it again for a week, paying each time
   for the same cut-off answer. 69 fit-check jobs from 25 and 26 Nov failed the same way. This is why the "Failed background work" freshness
   check was red since 28 Nov (114 waiting). Now an unusable model answer (cut off, declined, empty) is `invalid_payload`, which is never
   replayed, and a cut-off tender batch is asked again in halves, then one notice at a time.
2. **The Competitors page said "Data as of Nov 2026" for the research seed, although collectors run daily.** Nothing told a seller when a
   firm was last looked at, which checks were late, or that collected changes were waiting. Fixed (section 3).
3. **Collected competitor moves never reach the page.** 310 collected moves wait in Review; none collected since 27 Nov has been confirmed.
   The page shows only seed moves and the facts that update by themselves (open roles, Clutch, AWS, headline). 209 of the 310 are Exa news
   typed "content" (the type guess found no stronger word), which is the noise that buries the useful ones. The strip now shows the queue
   length; a reviewer should bulk-dismiss "collector:news" content items (Review, by source) and the news step should keep fewer of them
   (next steps).
4. **Case studies were noticed but never read.** The sitemap check saw new case-study addresses but nobody read the pages, so "who they
   work for and in which stack" came only from the hand-written seed. Fixed: the case-study reader (section 3).
5. **36 sources are not switched on** (`pending_connector_validation`): 9 job boards, 6 procurement, 4 news, 4 verification pages,
   3 registries and others. This is a coverage gap, not a freshness one: their families are missing, not late.
6. **Dates: show when it happened, not when we noticed.** First-seen minus publication date averages 12 days for tenders and 74 days for job
   ads, because sources switched on this month picked up older items. The pages already show the publication or event date; keep it that
   way, and do not read "new this week" as "happened this week".

## 3. What changed in this branch

**Freshness you can see and refresh**
- `GET /api/competitors/freshness` (`ri/competitor_freshness.py`): for every check, what it reads, how often by tier, when it last ran
  (newest and oldest firm), coverage, late (past twice its cadence) and failed; for every firm, when it was last checked, which checks are
  late or failed and whether a check runs now; the review queue; the case-study reader's state.
- Competitors page: a strip under the heading ("Checked automatically · last check 3 h ago · Late checks · Failed · Case studies read ·
  Waiting for review") that opens into the full table; "Data as of" became "Profiles as of", which is what that date is.
- Each competitor profile: a badge "Checked 4 h ago", with the late or failed checks named, and **Check now**.
- `POST /api/competitors/{key}/refresh` queues `competitor_refresh` on the interactive lane: every per-firm check for that firm at once,
  then its case studies. One at a time per firm, 30 min cooldown per firm, at most 12 presses an hour, refused while the worker is silent.
  Needs `research.request` (sellers, managers, analysts, admins). The checks that read one shared list for every firm (awards, tenders won,
  justjoin.it, partner pages, GDELT) are left to their daily run, so a press for one firm never moves the shared mark for the others.

**Case-study reader** (`ri/competitor_cases.py`, migration 0075, lane `competitor_cases`)
- Lists each tracked firm's case-study pages from its sitemap and reads each new one once with the page-reading model: client (named, or
  how the page describes it), industry, country, financial services or not, what was built, services, technologies, programming languages,
  engagement model, team size, duration, outcomes, year, whether the work is ongoing, and an exact quote.
- Checked against the page: a client name, technology or quote that is not on the page is dropped. The page text is untrusted (the model is
  told so, scripts are stripped, the answer is schema-constrained).
- The page's own publication date is read from its metadata (JSON-LD `datePublished`, `article:published_time`; never the footer year or
  `dateModified`).
- Confidence is a 0-10 score from what can be checked, not the model's opinion: named client +3, publication date +2 (or year of the work
  +1), team size, duration and what was built +1 each, a quote found on the page +1; older than two years caps it at 4. High 7+, medium 4-6,
  low 0-3.
- A named client that exactly matches one of our accounts is linked (never a fuzzy guess) and shown on that company's page under
  Suppliers: "Engineering firms we compete with that name them as a client". The account link is shown only to people who may see the
  account.
- A case study that appears after the first read becomes a candidate "client" move in Review; the back catalogue is a baseline.
- Cost and limits: one model call per page, 25 pages a run, 6 a firm; stops while less than 30% of the monthly AI budget is left.
- Profile card "What they build, for whom, in which stack": languages, technologies, client industries and countries, engagement models,
  named clients (ours marked), every case with its page, publication date and read date.

**Queue fix**: `ModelAnswerError` (cut off, declined, empty) is permanent for the queue; tender batches cut off at the length limit are
split in halves. Tests: `test_r79_model_cutoff.py`, `test_r80_competitor_cases.py`.

## 4. What signals we look for, and how sure they are

The live rules are in `backend/rules/signal_rules.yaml`; the table groups them. Confidence is how often the signal means a real purchase
of outside engineering, judged from the evidence type (official notice, the company's own words, a third party) and from the research.

| Family | Examples (rule) | Typical lead time | Confidence | Main false positives |
|---|---|---|---|---|
| Public procurement | live tender (SRC-01), supplier panel (SRC-02), re-tender or supplier exit (SRC-03), SI or platform award (SRC-04, SRC-05), contingent labour call (SRC-06) | 0-3 months (already buying) | High: official notices | non-IT lots in IT codes; public buyers outside our market |
| Capacity | 3+ engineering roles in one team (CAP-01), contract role on a named system (CAP-02), role open 60+ days (CAP-03), our stack (CAP-04), production AI roles (CAP-05), QA or SRE (CAP-06) | 0-3 months | Medium; raw posting counts are weak (+7% lift in a 1M-purchase study), clusters and hard-to-fill roles are stronger | evergreen ads; agencies posting "for a client" |
| Programmes | announced, delayed, vendor selected, implementation launched (PRG family) | 3-12 months | Medium; high when the company itself says it | press releases about plans that never get budget |
| People | new technology leader, days 30-120 (MAN-01); known contact in a new role (REL-03) | 1-4 months | Medium (VP hires +28% lift in the same study) | interim titles; group titles without budget |
| Commercial | funding, acquisition, licence, market launch (COM family) | 1-6 months | Medium on its own, high with a capacity or programme signal | money for marketing, not engineering |
| Regulatory | EU deadlines pinned to accounts (calendar) | 6-18 months before the date | Low until the firm's own evidence exists | applies to everyone, so it says nothing about one firm |
| **New: competitor case study names our account** | shown on the account; rule VEN-01 proposed | none on its own: a fit and route signal | Medium (a vendor's own claim); low if older than two years | anonymised clients (never linked); old work |

Stronger together: the scoring already rewards convergence (two independent families on one account). The research's best additions,
ranked by value (details, sources and windows in `docs/research/buying-signals-research-2026-11-29.md`):

1. **Pre-tender notices are fetched but dropped or never read.** Find a Tender planning releases (UK1, UK2, UK3) are filtered out by
   `FTS_TAGS`; TED prior information notices are stored as `planning` but no rule reads them; Polish annual procurement plans are not
   fetched. These give 35 days to 18 months of warning. Proposed rule SRC-07, strength 2.
2. **Contract end dates from the notices, not a 36-month guess.** UK award notices carry the end date; UK contract-change and termination
   notices are dropped; TED has stated end-date fields. Frameworks are capped at four years. Alert 18 months before the end.
3. **Competitor case studies as account signals**: VEN-01 "known outsourcer" (24 months from the page date) and VEN-02 "rival in trouble
   at a known client" (a confirmed rival move crossed with its named clients).
4. Polish job boards (justjoin.it, NoFluffJobs) for our Polish target accounts, not only for competitors.
5. Registry facts that come before or confirm the press: Companies House allotments and officer changes, KRS board changes, FCA, EBA
   and ESMA registers.
6. UK and cross-market deadlines missing from the calendar (T+1 settlement Oct 2027, UK Basel 3.1 and EU FRTB Jan 2027, Swift MT end of
   life Nov 2027), each to be verified by a person before it is pinned.

Do not use: "new leaders spend 70% of their budget in the first 100 days" has no traceable source.

## 5. Next steps (not done here)

1. Clear the competitor review queue: bulk-dismiss "collector:news" items typed "content", then make the news step keep a page only when
   its title names a move type (not "content").
2. Add VEN-01 so a linked case study gives the account a buying signal and a score, with the page date as the event date.
3. Read Find a Tender planning releases and TED prior information notices into SRC-07 (gap 1), then the stated contract end dates (gap 2).
4. Replay or dismiss the 101 old dead letters from before the queue fix (Administration, System health, Jobs), so the "Failed background
   work" check turns green.
5. Switch on the 9 job-board and 6 procurement sources still pending validation, or record why each stays off.
