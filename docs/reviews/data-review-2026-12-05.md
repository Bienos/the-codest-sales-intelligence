# What the live data says: buying signals, campaigns, tenders and competitors

Written 5 Dec 2026 from the production database (read-only queries, counts only), as a companion to `docs/reviews/usability-review-2026-12-05.md`.
**No data was changed.** Companies are named where it helps; no person is named.

**The short version.** The platform collects a lot (3,942 signals, 11,397 tender notices, 61,762 contract awards, 27,694 job ads), but very
little of it turns into sales action yet. **Not one signal campaign has been sent.** Every email that went out came from region and role lists, and
the signal list is flooded by one weak rule. The fix is less data and sharper choices, shown on **one Insights page** with four panels. Each
panel gets three numbers, one chart and one button that does something.

---

## 1. Buying signals

### What the data says

| Fact | Number |
|---|---|
| Signals in total / active now | 3,942 / 2,383 |
| Companies with an active signal | 410 |
| Signals from **CAP-03** ("same niche role reposted or open 60+ days", strength 1, the weakest) | **2,357 of 3,942 (60%)**, at 230 companies |
| Signals that arrived in the single week of 30 Nov | 2,763 (the weeks before: 63, 91, 134, 151, 236, 429) |
| Signals dated in the future | 1 (week of 28 Dec): a date bug |
| Companies with signals from more than one **family** (hiring, business event, buying route, project, relationship) | **60 of 410 (15%)**; 350 have only one family, almost always hiring |
| Companies with only CAP-03 | 128 |
| Companies with a signal that have **never been in Pipedrive** | 394 of 410 |
| Companies with a signal **and an open deal** | 16, of which 10 are in Discovery |
| Signal feedback given ("useful / not useful") | **0** |

### What it means

1. **The list is mostly one weak signal.** A job ad that stays open for 60 days is a hint, not a reason to write. The weekly jump from 429
   to 2,763 suggests a bulk re-read or backfill rather than a real change in the market. Today, Buying signals and the campaign lists are
   dominated by it.
2. **"Stacked" signals are mostly the same story counted many times.** Stripe shows six rules, but five are hiring rules read from the same job ads.
   Real stacking means *different families*: hiring **and** a new product line, or a funding round **and** a platform change. Only 60
   companies have that, which makes them the shortlist.
3. **Signals point at new logos, which is right,** but the 10 open Discovery deals with a fresh signal are the quickest wins in the whole database.
   Nobody is told about them.
4. **Nobody grades the signals,** so the rules cannot learn.

### What to show (Signals panel)

- **Three numbers:**
  - companies with a *multi-family* signal this month (60);
  - fresh strong signals this week (strength 2+, under 14 days);
  - share of the list that is weak-only (CAP-03 alone: 31%).
- **One chart:** signals per week **by family**, stacked, with a warning when one rule makes up over 40% of a week. That warning would have caught the 30 Nov spike.
- **One button:** "Campaign for the 60 multi-family companies", which opens the assistant with that preview ready (section 5).

### Creative data points to add

| Data point | How | Why it helps |
|---|---|---|
| **Why-now score** | Families × freshness: a different family counts more than another rule of the same family, and the score halves every 30 days | Ranks the 60 real stacks above the 128 CAP-03-only companies |
| **Hiring velocity** | Open engineering roles at the company now compared with 90 days ago, from the 27,694 job ads already stored | "Went from 4 to 19 backend roles" is a far better opening line than "a role has been open a long time" |
| **Stack match** | Share of their open roles in stacks where we hold proof (CAP-04 already knows the stacks) | Says how likely we can staff it, not just whether they hire |
| **Signal at an open deal** | Join signals to Pipedrive deals; a fresh signal on a Discovery or Passive deal becomes a Today item | 16 companies today, with 10 in Discovery |
| **Rule noise alarm** | Weekly share per rule; alert above 40% | Catches backfills and broken rules |
| **Rule → meeting rate** | For each rule: signals → contacted → replied → meeting (needs signal campaigns to be sent first) | Tells you which rules to turn off |

---

## 2. Campaigns

### What the data says

| Fact | Number |
|---|---|
| Signal campaigns in the app | 4, **all drafts, none sent** (two of them on CAP-03 or SRC-05 alone) |
| lemlist leads (region × persona campaigns, 24 Nov to 2 Dec) | 1,982 |
| Emails sent / opened / replied | 692 people reached, 523 opened, **12 replied (1.7%)**, **0 marked interested** |
| Bounced | **66 (9.5% of those reached)**. Above about 3–5%, inbox providers start to treat the sender as risky |
| Unsubscribed | 23 |
| Replies by persona | Procurement **10 of 578 reached (1.7%)**; Engineering leadership **1 of 605 (0.2%)**; "Tier 1 Signals" 1 of 110 |
| Campaigns still marked DRAFT in lemlist | CTO & CIO, Data AI & Platform, Product & Transformation (482 leads not yet contacted) |

### What it means

1. **The signal engine and the email engine are not connected in practice.** The emails that went out were not written from signals,
   so nobody knows yet whether signals work. The first measured signal campaign is the most valuable experiment you can run.
2. **Procurement answers, engineering leaders do not,** at least on generic copy. The replies are not yet sorted (interested, not now,
   out of office), so treat 1.7% as an upper bound.
3. **The bounce rate is a risk to your domain.** Clean the addresses before the three draft campaigns launch: verified emails only, and
   catch-all domains left out.

### What to show (Campaigns panel)

- **Three numbers:** reply rate, positive reply rate, bounce rate, each **by persona and by signal rule**. Bounce turns red above 3%.
- **One chart:** a funnel for each campaign (in list → sent → opened → replied → interested → meeting → deal).
- **One button:** "Start a signal campaign", in the page and in the assistant.

### Creative data points to add

| Data point | Why |
|---|---|
| **Signal vs. no signal, head to head** | Same persona, same market, half the list with a signal-led opening line and half without. This is the only way to prove signals earn their cost |
| **Reply quality** | Sort replies into interested, not now, wrong person, out of office, no (the reply sorter exists; show its counts per campaign) |
| **Days from signal to first email** | Signals lose value after about 30 days. Show the median per campaign |
| **Domain health** | Bounces and unsubscribes per sending mailbox per week |

---

## 3. Tenders

### What the data says

| Fact | Number |
|---|---|
| Tender notices read / open now | 11,397 / about 2,580 |
| Open tenders **without an AI summary or fit check** | **1,910 of 2,572 (74%)** |
| Open tenders rated strong / possible / weak / none | 104 / 233 / 238 / 87 |
| Open tenders from ICP buyers (banking, financial services) | 66, of which **10 are a strong fit** |
| Who these ICP buyers are | Mostly central and state development banks (Bulgarian, Croatian and Hungarian national banks, Bundesbank, SACE, ICO, NBP) |
| Days between first sight and deadline, ICP tenders | one in five gave under 10 days; the most common gap is 20 to 30 days |
| TED **planning** notices (pre-tender) | 350, but none tagged with an ICP sector |
| Relevant contract awards stored | 23,662; 3,000+ end in the next 18 months (806 in Q1 2027) |
| Top award winners | Asseco, adesso, Solita, CGI, Consid: large integrators |

### What it means

1. **There are too many tenders and too little judgment.** Three quarters of what is open has never been assessed, and the ones that matter
   (10 a fortnight) are mixed in with thousands. The tender feed should show only *summarised, fit-checked, ICP or strong* tenders, and say how
   many it hid.
2. **The buyers are public banks, and they buy from integrators.** A small Polish house wins these as a subcontractor or partner more often than
   as prime. The award data already says who wins. That makes **"which integrator to partner with for this tender"** a better question than
   "should we bid alone".
3. **The renewal calendar is the hidden gold.** Around 800 relevant contracts end each quarter. Each one is a dated reason to contact the buyer
   (or the incumbent's rival) months before the new tender.
4. **Planning notices are collected but not used,** because the sector tagging skips them.

### What to show (Tenders panel)

- **Three numbers:** strong-fit ICP tenders open now (10); tenders that need a decision this week; contracts ending in the next 90 days at ICP buyers.
- **One chart:** a timeline of the next 60 days, with deadlines above the line and contract end dates below it.
- **One button:** "Bid / no-bid" on each strong tender, which records the decision and the reason.

### Creative data points to add

| Data point | How | Why |
|---|---|---|
| **Usual winner for this buyer** | For each open tender, the buyer's past awards: who won, how often, at what value | Shows whether the buyer re-awards to the same firm (do not bid alone) or rotates (bid) |
| **Partner suggestion** | Integrators that win this buyer's or this CPV's contracts and are not our competitors | Turns "too big for us" into "subcontract with X" |
| **Prep time left** | Days from first sight to deadline, highlighted when under 15 | Says why the alert must come the day a tender is published |
| **Renewal radar** | Contracts ending in 6 to 12 months, by ICP buyer and incumbent | A dated, evidence-backed reason to call |
| **Planning notices** | Apply the same sector tagging to `status='planning'` notices | Months of warning before the tender |

---

## 4. Competitors

### What the data says

| Fact | Number |
|---|---|
| Moves recorded / confirmed / dismissed | 411 / about 140 / about 255 |
| Dismissed moves that were "content" (blog posts and similar) | **209**. The watcher collects mostly noise |
| Busiest competitors (confirmed moves) | Sii, Britenet, Billennium, Sigma Software, DataArt (13 to 14 each) |
| Tracked competitors that **win public contracts** | Comarch (29 wins, 20 in 24 months, PL), Netcompany (20, DE/DK/NO), Euvic (12, AT/PL), Andersen (5, DE/SE), Britenet, Billennium, ELEKS, Connectis, Software Mind |
| Their next contract ends | Comarch 29 Dec 2026, Netcompany 23 Feb 2027, ELEKS 25 Mar 2027, Andersen 31 Mar 2027, Euvic 16 Apr 2027 |
| Lost deals in Pipedrive: reasons | 167 of 387 have **no reason**; the common reasons are spam, not fit, no potential and timing. **None of the common reasons names a competitor** |
| Deals won, all time in Pipedrive | 10 (9 created by hand) |

### What it means

1. **The win/loss input is missing.** Without the competitor named on lost deals, Head-to-head, the threat matrix and the win rate against
   each rival can never fill. One required Pipedrive field solves more than any new chart.
2. **The watcher's noise costs review time.** Over half of all moves were dismissed. Stop collecting blog content, or score it before review.
3. **The most useful competitor data is about their contracts,** not their posts. Knowing when a rival's contract ends tells you whom to
   call and when.

### What to show (Competitors panel)

- **Three numbers:**
  - confirmed high-impact moves this month;
  - rivals' contracts ending in the next 6 months;
  - lost deals that name a competitor, as a share of all lost deals. This shows whether the data is being captured at all.
- **One chart:** a **displacement calendar**, showing each rival's public contracts by end date, with the buyer.
- **One button:** "Battlecard" next to each rival, which opens on the account page when a deal names them.

### Creative data points to add

| Data point | How | Why |
|---|---|---|
| **Displacement calendar** | Awards won by tracked rivals × expected end date | The best-timed outreach you have: "your contract with X ends in March" |
| **Rival momentum** | Confirmed moves, Clutch reviews, open roles and public wins per quarter, as a trend | Shows who is growing into our space |
| **Rival hiring mix** | Their open roles by stack and seniority, from job ads | Shows what they are about to sell |
| **Clients at risk** | A rival in trouble (layoffs, sale, lost certification) × its clients on our list | The "Pressure" view, sent to Today |
| **Noise ratio** | Dismissed / all moves, per source | Turn off sources that are mostly dismissed |

---

## 5. Creating campaigns from buying signals, in the app and in chat

**Built in this change:** the in-app assistant can now prepare a signal campaign in conversation. For example:

> "Start a campaign for fintechs in the UK that are hiring AI engineers."

1. The assistant looks up the signals that fit (`campaign_signals`), with how many companies are reachable.
2. It runs a **preview** (`preview_campaign`): which companies, who would get the email, who is left out and why, and the first email. Nothing is saved.
3. It asks one question: prepare the draft?
4. Only after a clear yes, it saves a **draft** (`create_campaign`) and links to it.
5. Nothing is sent. The person checks the people and the emails, asks for approval, a second person approves, and it is created in lemlist, where someone presses Launch.

**Safety, as built:**
- **What the assistant can change.** Its internal token opens exactly two changes (preview and create draft) and only for the **in-app** assistant. Outside assistants connected through MCP (a person's own Claude or ChatGPT) still only read, and never see these tools.
- **Everything else stays closed,** even to the in-app assistant: approval, steps, sending and sign-in.
- **Same permissions as the page.** The draft is saved as the person asking, with their permissions and their accounts, and the audit log records it.
- **Tests:** `backend/tests/test_r116_assistant_campaigns.py`.

**Good first campaigns, from the data above:**
1. **Multi-family stack** (hiring + new product line, `match: all` on a CAP rule with COM-06): about 60 companies, the strongest list you have.
2. **AI engineering roles** (CAP-05): 87 companies, a strength-2 signal, and a clear offer.
3. **Signal at an open Discovery deal:** 10 companies. This is a seller task, not a campaign. Put it on Today.

Avoid a CAP-03-only campaign. It is the weakest signal and makes up most of the list.

---

## 6. One Insights page, not more pages

All of the above fits on **one page**: four panels (Signals, Campaigns, Tenders, Competitors), each with **three numbers, one chart and one action**.
- **Simplicity rules:**
  - No panel has more than one chart.
  - Every number links to the list behind it.
  - Every panel ends in a button that does something: start a campaign, decide on a tender, open a battlecard.
- **Fewer pages, not more:** the Insights page replaces the scattered overview cards on Buying signals, Tenders, Competitors' Briefing and Campaign results, which then become plain lists.
- **The assistant reads the same numbers,** so "how are signals doing this month?" gets the same answer in chat as on the page.

**Fix first, because the panels would show wrong numbers otherwise:**
1. Down-weight CAP-03, and find the cause of the 30 Nov spike.
2. Fix the future-dated signal.
3. Write summaries for the 1,910 unsummarised open tenders, or hide them by default.
4. Tag planning notices with a sector.
5. Make "competitor" a required field on lost deals in Pipedrive.
6. Verify the email addresses before the draft lemlist campaigns launch.
