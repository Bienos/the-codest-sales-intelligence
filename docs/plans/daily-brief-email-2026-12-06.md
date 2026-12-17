# Daily brief by email: design

Status: **first version built** (see "What is built" below). Date: 2026-12-06.

## What is built (first version)

- **Email**: `backend/src/ri/notify/daily_brief.py`. English only. Plan for the day (from the Today list, with time estimates),
  "In your calendar" (Google Calendar + Pipedrive activities due today), tenders closing and new, what changed on your accounts,
  confirmed competitor moves (last day; last week on Mondays), and a data note when a feed is late. Plain text + HTML.
- **Who gets it**: only the addresses in `RI_DAILY_BRIEF_TO` that belong to active app users. The brief is worked out as that person.
- **When**: from `RI_DAILY_BRIEF_AT` (07:30) in `RI_DAILY_BRIEF_TZ` (Europe/Warsaw), Monday to Friday, once a day, from the 5-minute
  scheduler. A quiet day sends nothing (Mondays always go). Reading the brief does not count as a Today visit.
- **Google Calendar connection**: Connections page, "Google Calendar" card. Read-only scope `calendar.events.readonly`; events are read
  live each morning and never stored. It reuses the Gmail sign-in and its callback address, so the Google client needs no new redirect.
- **Preview and test**: Connections page, "Daily brief email": preview today's email, and "Send it to me now" for people on the list.
  Command line: `python -m ri.cli daily-brief <email>` prints it; add `--send` to send it now.

### To switch it on in production (once)

1. Render, env group `ri-secrets`: set `RI_DAILY_BRIEF_TO` (the recipient's address in the app).
2. Google Cloud project of the sign-in client: switch on the **Google Calendar API**, and add the `calendar.events.readonly` and
   `gmail.send` scopes to the OAuth consent screen.
3. The recipient opens Connections. In "Daily brief email" they press **Connect Gmail for sending** (Google asks for send-only access),
   connect Google Calendar, then press "Send it to me now".

**How it is sent.** Through the recipient's own Gmail, over the Gmail API (HTTPS): connection `gmail_send`, scope `gmail.send` only
(`connections/gmail_send.py`). It is tried once per brief, never retried after a server error, so it cannot arrive twice. SMTP
(`RI_SMTP_*`) is still the fallback for someone with no Gmail sending connection, but from Render the connection to
`smtp.gmail.com:587` was closed before login (Dec 7), which is why the Gmail API path exists. Someone with neither sender is skipped
without anything being recorded, so the brief goes on the next tick once they connect.

Not built yet (later phases below): Done/Snooze buttons in the email, manager and analyst editions, the AI note, the Friday recap,
per-person settings in the app.

## The idea in one line

Every working morning, each seller gets one email that answers "what should I do today, and what changed out there since yesterday?", built from the same data and ranking as the **Today** page, so the email and the app never disagree.

## What already exists (and what we reuse)

| Piece | Where | Reuse |
|---|---|---|
| Today page logic: ranked actions, queue, tender deadlines this week, what's new since last visit, replies waiting | `api/today.py` → `brief()` | **The email's main source.** No second ranking. |
| Daily Slack digest of opportunity cards, dedup per material change | `notify/digest.py` → `send_digest()` | Dedup pattern (`notifications_sent`), signed links (`sign_link`) |
| SMTP sender (plain text) and the Monday competitor digest | `competitor_digest.py` → `SmtpSink`, `weekly_step()` | Sender, "once per recipient per period" pattern; fold the Monday digest into the Monday edition |
| Market pulse: competitor moves, growers/decliners, demand by market, job market | `market_pulse.py` → `pulse()`, `recent_moves()`, `focus()` | Market section |
| Market trends (published figures, our signal counts) | `market_trends.py` | Monday edition only |
| Regulatory deadlines (DORA, NIS2, …) per account | `regulatory_calendar.py` | "Coming up" line |
| Pipedrive activities mirror | `crm_activities` table | "Calls and meetings today" |
| Tender AI summaries | `tender_summary.py` | One-line "why bid" per tender |
| Source health | `readmodel.coverage_health()`, `freshness.py` | Honesty footer |
| 5-minute scheduler with lanes | `scheduler.py`, `cli.py schedule` | Send step |

So this is mostly **composition + rendering + preferences**, not new data collection.

## What the email contains

Order = most actionable first. Every section is skipped when empty; a section never says "nothing here".

```
Subject: Your day, Tue 8 Dec · 4 actions · 2 tenders close this week

Good morning Anna,

PLAN FOR TODAY (about 1h 40m)
 1. Bid / no-bid: Ministry of Finance – mobile app tender (closes Thu)   ~30m   [Open] [Done] [Snooze]
    Why: fits Fintech offer; similar case study (Bank X). Rival Y won the last one.
 2. Reply to Jan Kowalski (Acme) – asked about pricing yesterday        ~10m
 3. Acme hired a new CTO – reach out while the seat is fresh            ~15m
    Who: Piotr N. (CTO) · Offer: Team extension · Opener drafted
 4. Follow up: Globex proposal sent 9 days ago, no answer               ~10m
 + 6 more in your queue →

IN YOUR CALENDAR (Pipedrive)
 10:00 Call – Initech (discovery)   → meeting kit
 14:30 Demo – Umbrella              → meeting kit

TENDERS
 Closing this week: Thu MinFin mobile app · Fri PKP data platform
 New since yesterday (3 relevant): … one line each with the AI "why bid"

YOUR ACCOUNTS: WHAT CHANGED
 • Acme – new CTO (LinkedIn, verified)
 • Globex – raised €20m Series B (news, verified)
 • Initech – contract with rival Z ends in 60 days

MARKET IN 30 SECONDS
 • Rival Z acquired by W (confirmed move) – 3 of your accounts are their clients
 • Demand: fintech job ads +12% w/w in PL, DACH flat
 • Coming up: DORA register deadline in 24 days – 5 of your accounts in scope

Data note: Pipedrive last synced 07:52 · tenders 06:10 · 1 source degraded (absence of news ≠ no news)
[Open Today] · Settings · Unsubscribe
```

### The "plan for the day"

Two layers. The first is enough on its own; the second is optional.

1. **Deterministic plan (always).** Take `brief()["actions"]` (already capped and de-duplicated per company), add a time estimate per kind (tender decision 30m, reply 10m, signal outreach 15m, follow-up 10m, configurable in `rules/`), and fit them around the Pipedrive activities due today. The sum is the headline ("about 1h 40m"). Nothing invented, fully reproducible, testable.
2. **AI "editor's note" (optional, off by default).** Two or three sentences on top ("Thursday is the crunch: two tender decisions. Acme is the warmest lead you have; do it before the 10:00 call."). Generated by the worker with a prompt in `prompts/`, fed **only** the items in this email, so it cannot cite anything not shown. Counted against the existing AI budget (`budget.py`); if the budget is spent or the call fails, the email goes out without the note.

### Per-role editions

| Role | Gets |
|---|---|
| `bdm` | The full email above, scoped to their accounts |
| `sales_manager` | Team roll-up: deals with no next step, tenders nobody has picked up, replies unanswered for 48h+, approvals waiting, and who's overloaded. Plus their own plan if they own accounts |
| `research_analyst` / `marketing` | Competitor moves waiting for review, sources failing, market section |
| `admin` | Data health only (or nothing; an opt-in) |

### Weekly rhythm

- **Monday edition**: the daily plus "the week ahead" (all deadlines Mon–Fri, regulatory dates) and the **market week-over-week** block from `market_trends` / `market_pulse`. The existing Monday competitor digest folds in here, so people get one email on Monday, not two.
- **Friday edition** (optional): a short recap: what you did this week (from `done_today` history), replies won, signals that turned into deals. Good for the habit, cheap to build.
- **Quiet day**: nothing new and no actions → no email (Monday still sends).

## How it's built

### Flow

```
scheduler tick (every 5 min)
  └─ daily_brief lane: for each active user whose local send time has passed today
       and who has no notifications_sent row for "daily_brief|<date>|email|<user>"
         ├─ freshness gate: Pipedrive and tenders synced in the last N hours?
         │     no → wait (retry next tick) until a hard cut-off (e.g. 09:00), then send with a warning
         ├─ compose(user) → dict  (brief() + calendar + tenders + market + health)
         ├─ [optional] queue AI note job; send when done or after 10 min without it
         ├─ render → HTML + plain-text parts
         ├─ SmtpSink.send (multipart)
         └─ INSERT notifications_sent (status sent / blocked / failed)
```

### New code (small)

| File | What |
|---|---|
| `notify/daily_brief.py` | `compose(conn, principal, now)` → plain dict, `render_text()`, `render_html()`, `step(conn, settings, now)` called by the scheduler |
| `notify/templates/daily_brief.html` | Inline-CSS table layout (email clients ignore `<style>`); brand tokens from `frontend/design-system` |
| `SmtpSink` | Extend to send `multipart/alternative` (text + HTML), plus `List-Unsubscribe` and `List-Unsubscribe-Post` headers |
| `migrations/01xx_notification_prefs.sql` | `notification_prefs(user_id, kind, channel, enabled, send_at_local time, tz text DEFAULT 'Europe/Warsaw', weekdays int[], language text, sections jsonb, ai_note bool)` |
| `api/notifications.py` | GET/PUT own prefs; `GET /n/<token>` one-click actions (see below); "send me a preview now" |
| Frontend | A "Daily email" card in the user's settings: on/off, time, days, language, sections, preview button |
| `scheduler.py` | New lane `daily_brief`, pausable like the others, visible in Administration |

### Timing and time zones

Send by **local time** (`zoneinfo`, default `Europe/Warsaw`, default 07:30, Mon–Fri), not a UTC hour. The existing Monday digest uses `07:00 UTC`, which drifts an hour with daylight saving.

### Buttons in the email (Done / Snooze / Open)

- Each link is a signed token (`sign_link`, short TTL) to `/n/<token>`.
- **Link scanners** (Outlook Safe Links, Google) open every link in an email. So `Done` and `Snooze` must **not** act on GET: GET shows a one-button confirm page, the POST does it. `Open` just redirects.
- The redirect records the click (`notification_clicks`). This gives a free precision signal: which kinds of items people act on from email, which they ignore. Feed it into `precision.py` / `signal_outcomes.py`.
- Done / Snooze call the same code as the Today page's done/hide, so the app reflects it at once.

### Privacy and safety

- Email goes only to the user's own company address, from a company sender (Google Workspace SMTP relay, already supported by `SmtpSink`).
- Account names and the reason for an action: yes. Personal contact details (emails, phone numbers), CRM notes and reply text: **no**. Show "Reply to Jan K. (Acme)" and link to the app, which requires login. This matches the rule already stated in `notify/digest.py`.
- Each user sees only what their principal can see: compose runs `brief()` as that user.
- One send per user per day (dedup key), recorded in `notifications_sent`, visible in Administration → usage.

### Honesty rules (as in the rest of the app)

- Every number has a "since" or "as of".
- If a source is stale or failing, the footer says so; a short email on a broken-data day must not read as a quiet market.
- Market lines only use confirmed competitor moves and published figures, never unreviewed candidates.

## Delivery channel options

| Option | Pros | Cons | Verdict |
|---|---|---|---|
| **SMTP via Google Workspace relay** (existing `SmtpSink`) | Already coded, from a company address, no new vendor | Plain text today; needs the `RI_SMTP_*` env vars set on Render | **Start here** |
| Transactional provider (Resend, Postmark) | Open/bounce tracking, nicer deliverability tooling | New vendor and DPA, new secret | Later, only if deliverability is a problem |
| Gmail API "send as user" | Comes from the user's own address | Needs `gmail.send` scope; the current connection is deliberately `gmail.readonly` | No |
| Slack DM | Where people already are | The existing digest is Slack; email was the ask | Keep as an optional second channel using the same `compose()` |

## Phases

1. **MVP (2–3 days).** `compose` + plain text + HTML, plan from `brief()` actions, tenders closing and new, account changes, data footer. Opt-in for a pilot group via a simple pref row. Send at 07:30 Warsaw. "Send me a preview" button.
2. **Calendar and market (2 days).** Pipedrive activities due today with meeting-kit links; market-in-30-seconds; regulatory dates; Monday edition merged with the competitor digest.
3. **One-click actions and the feedback loop (2 days).** `/n/<token>` confirm pages, click logging, precision report.
4. **Manager and analyst editions, AI note, Friday recap (3 days).**
5. **Settings page and rollout to everyone.**

## Open questions

1. Send time and days: 07:30 Mon–Fri Warsaw for everyone, or per person from the start?
2. Language: English, Polish, or per user? (The app has `locales/pl.json`, and fit summaries already exist in both.)
3. Do managers want their team roll-up in the same email or a separate one?
4. Is it OK to set `RI_SMTP_*` (Google Workspace relay or an app password on a `sales-os@` mailbox)?
5. AI editor's note: worth the cost (about 1 short call per person per day), or keep the plan purely deterministic?
6. Should "meetings today" also read Google Calendar? That needs a new `calendar.readonly` connection; Pipedrive activities cover booked sales calls without it.

## Team brief in Slack (built 17 Dec 2026)

`notify/slack_brief.py`: one post each working morning (from `RI_SLACK_BRIEF_AT`, 08:00 Warsaw) to the `SLACK_WEBHOOK_URL` channel. It is
**off until `RI_SLACK_BRIEF_ENABLED=true`**. Preview with `python -m ri.cli slack-brief`; `--send` posts it now.

- Tenders: open notices in our markets (UK, DACH, Nordics, Poland) whose AI fit check says possible or strong. New ones (last day; the
  weekend on Mondays) and ones closing within 7 days, each with the fit reason marked as an AI assessment. A notice with no fit check yet is not shown.
- Competitors: confirmed moves as facts; new unreviewed candidates in a separate, labelled block, with the count waiting for review.
- Market (Mondays): open IT offers in Poland and buying-signal counts by market. Counts only.
- Public facts only: no account, deal, contact or CRM data is read. A day with nothing to say posts nothing. Recorded in `notifications_sent`
  (kind `slack_brief`, migration 0134).
- Not built: per-segment channels, links back from Slack to a tender decision.

## Slack agent (built 17 Dec 2026)

`slack_agent.py` and `api/slack_events.py`: message the bot in Slack and the app's assistant answers **as you** (your role and account
visibility), **read-only** (no campaign drafts), **in direct messages only**. An @mention in a channel gets a pointer to a direct message.

- Identity: the Slack account's email (`users.info`) must be an active app user; otherwise it says it cannot match you.
- Cost and limits: the in-app assistant's allowance (`RI_ASSISTANT_MONTHLY_TOKEN_CAP`) or your own saved key; 30 questions an hour, one at a time.
- Memory: a direct chat is one assistant conversation (also visible in the app, titled "Slack: ...") until quiet for 4 hours; a thread is its own.
- Safety: Slack's v0 signature and a 5-minute window are checked; each event id is handled once; the answer is posted in the background (Slack needs a reply in 3 s).

To switch it on: create a Slack app with bot scopes `chat:write`, `im:history`, `app_mentions:read`, `users:read.email`; enable the Messages tab;
Event Subscriptions to `https://<app>/webhooks/slack/events` with `message.im` and `app_mention`; set `SLACK_SIGNING_SECRET`, `SLACK_BOT_TOKEN`,
then `RI_SLACK_AGENT_ENABLED=true`. Not built: answers in channels, proactive alerts to one person, file attachments.
