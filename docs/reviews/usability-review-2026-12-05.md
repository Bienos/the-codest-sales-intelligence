# Sales OS: an independent usability and product review

Written 5 Dec 2026. **A review, not a change: nothing in the app was modified.**

**How it was done.** I ran the app locally with the synthetic demo data and opened every main screen as an administrator. I read the code for navigation, Today, Buying signals, Tenders, Competitors and Accounts, and read the earlier reviews in `docs/`. Separately, I researched how comparable tools are built (section 5, with sources).

**Limits.** The demo data holds one company, so I could judge structure and flow but not real-world signal quality. I did not read production data or usage. The app does not record page views (section 3.6), so nobody can yet say which screens are used.

---

## 1. The verdict in brief

**The engine is strong. The product around it is too big, and its three pillars do not talk to each other in the place where sellers work.**

What is genuinely good, and better than most paid tools:
- **Evidence you can trust.** Every signal links to its source page, has a date and a grade, and says "not found" instead of guessing. Most intent tools give an unexplained score, and their users distrust it (section 5).
- **Today is the right idea.** It is one list of seven items, most urgent first: replies, then tenders that close soon, then fresh signals and follow-ups. Each item has a reason, a person and an opening line. This is the "one daily action list" pattern the best tools converge on.
- **Signal-led campaigns.** Every email opens with the lead's own signal, and a second person approves it before anything is sent. That is the right shape.
- **Original competitor ideas.** "Pressure" (rivals in trouble × their clients on our list) and tender award notices feeding the competitor tracker are things no CI tool on the market does.

What holds it back:

| # | Problem | Evidence |
|---|---|---|
| 1 | **Too many places to look.** The app has 46 routes, about 22 pages in the sidebar, 12 views inside Competitors, 5 inside Buying signals and 26 tabs in Administration. The guide that explains it all is about 6,000 px tall. | `App.tsx`, `Sidebar.tsx`, `Competitors.tsx`, `Admin.tsx` |
| 2 | **It grows faster than it is used.** In the last week alone, 16 "playbook builds" (pilots, offer matrix, meeting kit, proof library, growth board, ICP status, AI search, champions and others) each became a new page. The competitor review on 5 Dec found "11 tabs ordered by data type, not by job"; the fix added a 12th tab ("Deal focus"). | `git log`, `docs/plans/playbooks-into-the-platform-2026-12-05.md`, `docs/research/competitor-tab-research-2026-12-05.md` |
| 3 | **The three pillars are three islands.** Signals reach Today and campaigns. Tenders reach Today only when one closes soon. Competitors never reach Today (`api/today.py` does not mention them at all). | `backend/src/ri/api/today.py` |
| 4 | **Tenders have no workflow.** You can search, filter and read a summary. You cannot mark bid or no-bid, assign an owner, track a bid's progress or send it to Pipedrive. The tool finds tenders but does not help you win them. | `Tenders.tsx`: the only actions are Refresh, Write summaries, and Clear filters |
| 5 | **Nobody can see what gets used.** The app records actions on Today, but not which pages people open. Without that, every page looks equally important, so none gets removed. | `product_events` has no page-view event |

**The recommendation in one line:** stop adding pages for a month. Make **Today an inbox for all three pillars**, give **tenders a pipeline**, fold **Competitors** into three jobs, and **measure use** before deciding what to cut.

---

## 2. What the app is for, as a seller sees it

A seller at The Codest has three questions each morning:
1. **Who should I contact today, and what do I say?** (buying signals)
2. **Which tenders should we bid on, and what is due?** (tenders)
3. **Who are we up against, and how do I win?** (competitors)

Everything else, such as forecast, ICP status, offer matrix, proof library, sources and data health, either supports these three or is for a manager or an administrator. **The navigation should say so.** Today it gives the same weight to "Proof library" as to "Buying signals".

### The flow today

```
Sources ──► Findings ──► Buying signals ──► (Accounts / People) ──► Campaign ──► Approval ──► lemlist ──► Replies ──► Today
Tenders ──► Open tenders ──────────────────────────────────────────────────────────────────────────────► Today (only if closing soon)
Competitor sources ──► Review queue ──► Competitors (12 views) ─────────────────────────────────────────► (nowhere)
```

### The flow it should have

```
Everything that happened (signal, tender, competitor move, reply)
        │
        ▼
   TODAY: one inbox ──► for each item: Act · Snooze · Not relevant (with a reason)
        │                       │
        │                       ├─ Act on a signal  → contact + opening line → campaign / email / Pipedrive
        │                       ├─ Act on a tender  → Qualify (bid / no-bid) → tender pipeline → Pipedrive deal
        │                       └─ Act on a rival   → their clients on our list → campaign; or battlecard into a deal
        ▼
   Every "Not relevant" reason and every outcome trains the scoring
```

---

## 3. Findings and recommendations

### 3.1 Navigation: from 22 pages to 4 places

The sidebar has six sections and about 22 pages. Several pages are a single card, or empty until a decision is taken (Pilots, Proof library, Growth board, Clients). Suggested structure:

| New place | What goes in it | Comes from |
|---|---|---|
| **Today** (inbox) | Everything to act on: replies, signals, tenders to qualify or due, competitor openings, approvals | Today, Approvals, the "new" counts of Signals and Tenders |
| **Accounts** | One list of companies with filter chips (P1, has signal, hot, watching, ICP segment). The **account page** becomes the hub: signals, people, committee, champions, research, offers, proof, meeting kit, competitors at this account | Companies, People, Champions, ICP status, Research, Meeting kit, Offer matrix, Proof library, Growth board |
| **Tenders** | A pipeline: Inbox, Qualifying, Bidding, Submitted, Won / Lost, plus Renewals and Deadlines as views | Open tenders, Renewals, Deadlines |
| **Market** | Competitors (three jobs, 3.4), Signal library, All news, Sector map | Competitors, Signal library, All news, Sector map |

**Campaigns** stay reachable from Today and Accounts (the "Act" button) and as a small item under Outreach for managers. **Forecast, Clients and Results** become a manager's **Reports** area. **Settings** (sources, data health, usage, connections, team) stays under the account menu. That is 4 places for a seller plus Reports and Settings, instead of 22 pages.

Rules that keep it small:
- **A new feature is a panel on an existing page first.** It gets its own page only when people use it weekly (3.6).
- **One way to reach each thing.** Today, "Competitors' clients" appears in both Buying signals and Competitors, and "Signal library" in both Buying signals and Library.
- **Explanations live behind a "How this works" link,** not at the top of the page. Campaigns opens with a six-step explainer, and Buying signals ends with "How companies get on this list". Show them once, then fold them away for good.

### 3.2 Today: make it the inbox for all three pillars

Today already does the hard part well. Extend it rather than build around it:

1. **One item type for everything.** A signal, a tender, a competitor opening or a reply each becomes a card with the same parts: *what happened · why it matters to us · who to contact · suggested next step · source*.
2. **Three actions on every card:** **Act**, **Snooze** (pick a date) and **Not relevant** with a one-tap reason (wrong company, wrong timing, not our service, already in touch, bad data). Today has "Not now" (3 days), but no reason is captured. The reasons are the cheapest way to improve signal quality (3.5).
3. **Add the missing feeds:**
   - *Tenders to qualify:* new tenders that fit (strong fit) arrive here for a 30-second bid / no-bid decision, not only when they close.
   - *Competitor openings:* "Rival X lost key people / is in trouble, and 3 of its clients are on our list", straight from the Pressure view. Also "Rival X won a tender at a company on our list" from award notices.
   - *Approvals* waiting for you.
4. **Keep the cap of seven,** which is good, and keep the "Up next" queue.
5. **Send it where people already are.** A Slack digest and the Monday competitor digest exist in code but depend on optional settings. Make the morning digest the default, with each item's three actions as links, so the app is opened to act, not to look.

### 3.3 Tenders: from a search page to a bid pipeline

The finding and reading part is good: official sources (TED, Find a Tender, Contracts Finder, e-Zamówienia), CPV codes, ICP chips, an AI summary and "the facts that decide a bid". What is missing is everything after "this looks interesting".

**Build:**
1. **Saved searches with alerts** (CPV + words + country + value). New matches go to Today.
2. **A bid / no-bid card, filled in automatically from the notice:** deadline, value, lots, required references, certificates (ISO 27001, DORA, security clearance), language, consortium allowed or not, and the award criteria and their weights. The seller adds two or three judgments, such as "do we have a matching reference?" and "do we know the buyer?". The card ends in a decision with a reason.
3. **A pipeline:** Inbox → Qualifying → Bidding → Submitted → Won / Lost, with an owner and the deadline on Today.
4. **A Pipedrive deal on "Bidding",** sent through the existing approval step.
5. **Learn from awards.** Award notices already feed the competitor tracker and Renewals. Show on each tender "who won the last similar contract from this buyer, and for how much", and set a reminder for the renewal date.
6. **Question the scope honestly.** Most public tenders favour large integrators, and the sources page shows 1 of 5 tender sources working on the demo. If after a quarter fewer than one tender a month reaches "Bidding", tenders should become a weekly digest and a section of Today, not a whole area of the app.

### 3.4 Competitors: three jobs, not twelve views

The 5 Dec competitor review is right that "a seller on a live deal has no single place that answers *I am up against X: what do I say?*". It proposed grouping the views by job, and the code now groups them under three headings (Win this deal / Know the market / Find openings). But all 12 views are still there, in a tab bar of three rows plus Method and Review.

**Suggested:**
1. **Win this deal: a battlecard per rival, opened from the deal or account.** Show it on the account page when Pipedrive or the account names a competitor. Keep it to one screen: *their pitch, where they're stronger, where we're stronger with proof, three landmine questions, a recent win against them*. The field research is consistent that cards tied to a live deal get used and general pages do not.
2. **Find openings: route them to Today** (3.2). "Their clients" and "Pressure" are prospecting lists, not analysis. They belong where the seller acts.
3. **Know the market: a weekly digest,** with Moves and Briefing in it. Landscape, Compare, Patterns, AI search and Method move behind one "Analysis" link for whoever owns positioning.
4. **Win/loss is the missing input.** Head-to-head is empty until deals name competitors. A required "Competitor" field on Pipedrive's lost and won stages is worth more than any new chart.

### 3.5 Buying signals: close the loop

The signal model is thorough (64 base rules, 43 active, grades, rules for leaving out off-market ads). What it lacks is evidence of **which signals lead to meetings.**

1. **Show results by signal type:** for each rule, *signals → contacted → replied → meeting → deal*. There is a `SourceYield` page and campaign results. Join them per rule and show the result on the Signal library card. Turn off rules that produce no meetings in a quarter.
2. **Use the "Not relevant" reasons** from Today (3.2) to tune the rules and the account matching.
3. **Stack signals, don't list them.** Several weak signals at one company (hiring + new CTO + funding) mean more than one strong one. Rank accounts by combined, recent signals ("why now" score), and say in words why ("3 signals in 30 days: 6 backend roles, new CTO from Revolut, Series B").
4. **Fewer views.** Buying signals has five views (Companies, Sector map, Who is lighting up, Signal library, Competitors' clients). Keep Companies as the default. Sector map and "Who is lighting up" can merge into a single "Trends" view under Market.

### 3.6 Measure before cutting

1. **Record a `page_viewed` product event** (route + user) in the SPA's router. It's a few lines in `App.tsx` and one endpoint, using the existing `product_events` table.
2. **After two to four weeks, look at use per page per person.** Remove or fold into the account page anything used less than once a week by anyone. Add the numbers to the Usage page.
3. **Track three numbers that show the tool works:** *items acted on in Today per seller per week*, *time from signal to first contact*, and *meetings per 100 signals acted on*. These matter more than the number of sources or rules.

### 3.7 Smaller usability fixes seen on the screens

- **The empty states are too long.** For example, Buying signals with no data shows a status box, a pulse card, four filters, two switches and a large empty card, and then explains how companies get on the list. For a new user, show one sentence and one button ("Import your lead list").
- **Status boxes speak like engineers:** "Checks are paused: the background worker is not running." That belongs to the administrator. A seller should see "Updated 2 hours ago" or nothing.
- **Big serif headings take a third of the first screen** on every page (for example, "Who we compete with, and what they are doing"). On working pages, a smaller heading puts the list above the fold.
- **The section name "Tenders and deadl…" is truncated** in the sidebar at 1440 px.
- **Two kinds of tab look different on one page:** sidebar sub-items and the page's own tab row repeat the same list (for example, Accounts shows its 7 pages both in the sidebar tree and as tabs at the top).

---

## 4. What to remove, merge or keep

| Page | Suggestion | Why |
|---|---|---|
| Today | **Keep and extend** (3.2) | The heart of the product |
| Companies, account page | **Keep**; the account page becomes the hub | Where a seller works on one company |
| People | **Merge** into the account page and global search | People are found through their company |
| Champions | **Merge** into account page (committee panel) + Today items ("a champion moved") | An event, not a place |
| Buying signals | **Keep**, with fewer views (3.5) | The core list |
| ICP status | **Move** to Settings / Reports | Decided once a quarter, by a manager |
| Research | **Merge** into account page (a "Research notes" panel) and a Reports roll-up | Notes belong to an account |
| All news | **Move** to Market | Browsing, not acting |
| Campaigns, Results | **Keep**, reached from Act; Results → Reports | |
| Pilots | **Move** to Reports | A manager's weekly review |
| Meeting kit | **Merge** into the account page / meeting panel | Tied to one meeting |
| Offer matrix | **Move** to Settings (playbook) | Edited rarely |
| Proof library | **Merge**: proof appears inside the draft and the battlecard; editing in Settings | Used while writing, not visited |
| Open tenders, Renewals, Deadlines | **Keep** as one Tenders area with a pipeline (3.3) | |
| Forecast, Clients, Growth board | **Move** to Reports | Manager views |
| Competitors | **Fold** to 3 jobs (3.4) | |
| Guide | **Shorten** to one page; link "How this works" from each page | The length of the guide measures the complexity |
| Assistant ("Ask") | **Keep**; make it able to answer "what should I do today?" and act on a card | A natural front door |

---

## 5. What the market does, and what to copy

Researched on 5 Dec 2026. Much of the pricing in this category comes from vendor pages or from comparison blogs written by competitors, so treat prices as rough. Anything I could not confirm is marked *unverified*.

### 5.1 How comparable tools are built

| Pillar | Tools looked at | The flow they share |
|---|---|---|
| **Buying signals** | Unify, Common Room, Clay, UserGems, Amplemarket Duo, Apollo, lemlist Signals, TheirStack, Sumble, PredictLeads | **The "play" is the unit of work:** trigger + ICP filter + exclusions (open deal, client, competitor) + persona + sequence, with **results measured for each play** ([Unify](https://unifygtm.com/explore/what-is-an-outbound-play)). An agent researches the account and drafts the email, and a person approves it (UserGems Gem-E, [Amplemarket Duo](https://www.amplemarket.com/duo)). The research is sent to the account owner in Slack ([Common Room](https://www.commonroom.io/playbooks/auto-deliver-prospect-intel-to-reps-with-an-ai-agent/)). |
| **Competitors** | Klue, Crayon, Kompyte, Contify | Competitor changes produce **automatic draft updates to battlecards**. Battlecards are **delivered inside the deal** ("Deal Tips") and through an "Ask" bot in Slack or Teams ([Klue](https://klue.com/compete-agent)). Win/loss interviews feed back in. |
| **Tenders** | Stotles, Tendium, Mercell, Open Opportunities, Altura | Saved search (CPV + words) → alert → AI summary and relevance score → **bid / no-bid checklist with similar past tenders** → requirements matrix → drafting from a **library of past answers, with citations** → tracking awards and expiring contracts ([Stotles](https://www.stotles.com/), [Tendium](https://tendium.com/product/louie)). Stotles also reads **pre-tender intent**: buyer budgets, strategies and planning notices, months before a tender is published. |

**What the market moves say.**
- Standalone signal tools are being bought or closed. Trigify closed (Oct 2026) and its team joined HubSpot ([SyncGTM](https://syncgtm.com/blog/trigify-review)). HubSpot bought Warmly ([Valley](https://www.joinvalley.co/blog/warmly-alternatives-2026)). Koala was acquired and shut down. Common Room was reportedly bought by Zoom (*unverified*).
- **The lesson for The Codest:** own the signal, competitor and tender "brain", which is what makes you different. Treat data vendors as feeds you can swap. Keep Pipedrive as the record and lemlist as the sender ([build vs buy](https://www.amplemarket.com/blog/build-vs-buy-your-gtm-stack)).

**Price check: why building is defensible here.**
- **Competitor intelligence:** Klue, Crayon and Contify cost roughly $20k–60k a year.
- **Intent data:** 6sense and Bombora cost $20k–200k+ a year and fit small teams badly.
- **Signal tools:** Common Room starts around $2.5k a month; UserGems around $2.75k a month plus setup (third-party figures).
- **Tenders:** Stotles is free for discovery and £50 per user per month at the Basic tier, but it covers only the UK and Ireland.
- No single product covers *Polish and EU tenders + IT-services competitors + engineering hiring signals*. That combination is your edge. Keep it, and spend the effort on the flow, not on more pages.

### 5.2 Why small teams drop tools like this

- **Too much technology hurts results.** In Gartner's survey of 1,026 B2B sellers, half felt overwhelmed by the technology they need, and those sellers were **45% less likely to reach quota** ([Gartner, Sep 2024](https://www.gartner.com/en/newsroom/press-releases/2024-09-16-gartner-sales-survey-reveals-sellers-who-partner-with-ai-re-three-point-seven-times-more-likely-to-meet-quota)). This is the strongest argument for fewer pages.
- **Alert fatigue sets in quickly.** One seller can properly judge about **20–40 signal-led actions a week**. A useful test is *alerts per meeting booked*: drop sources worse than 100:1 and keep those better than 30:1 ([Boomerang](https://getboomerang.ai/post/signal-fatigue-b2b); a vendor's opinion).
- **Sellers ignore tools that live in a separate tab.** What works is push delivery: signal + recommended action + context, in the place the seller already works, with a ready-to-edit draft ([Salesmotion](https://salesmotion.io/blog/sales-reps-ignore-intelligence-tools-adoption)).
- **Intent shown as a chart does not change behaviour** unless it links to the seller's next step ([UserGems](https://www.usergems.com/blog/7-reasons-buyer-intent-tracking-misses-pipeline)).
- **Battlecards get used inside competitive deals,** about 2–3.6 views per deal, and most for rivals sellers rarely meet ([Crayon](https://www.crayon.co/blog/battlecard-views-per-competitive-deal)). The most common reason they fail is that they are not action-oriented ([Klue](https://klue.com/blog/sales-battlecard-mistakes-according-to-the-data)).
- **AI SDRs that send by themselves have had high churn,** and those figures are disputed ([TechCrunch](https://techcrunch.com/2025/03/24/a16z-and-benchmark-backed-11x-has-been-claiming-customers-it-doesnt-have)). What is winning is the **copilot that queues drafts for approval**. Your "a second person approves" rule is in line with that.

### 5.3 Patterns to copy, and where the app stands

| # | Pattern | Who does it | In the app today | Do |
|---|---|---|---|---|
| 1 | **One ranked daily list, about 7 items, each explained** | Common Room, Unify | ✅ Today | Add tenders to qualify and competitor openings (3.2) |
| 2 | **Signal → play → sequence, measured per play** | Unify, lemlist | 🟡 Campaigns per signal; results per lemlist campaign | Results per signal rule (3.5) |
| 3 | **Graduated automation per play:** manual review → task → auto-enrol once proven | [lemlist Signals](https://help.lemlist.com/en/articles/14321798-signals-overview) | 🟡 Everything is manual review + approval | Let a play that has proved itself move up a level; keep approval for new plays |
| 4 | **A score you can explain** (which signals, how old, which source) | Common Room, lemlist | ✅ Strong: evidence grades | Add a combined "why now" line per account (3.5) |
| 5 | **Signal decay:** older than about 30 days counts for less | Unify | 🟡 90-day window | Rank by age; fade cards older than 30 days |
| 6 | **Agent drafts, person sends** | Gem-E, Duo, Apollo | ✅ Opening lines + approved drafts | Keep |
| 7 | **Job ads read down to team and project** ("5 Java roles for a cloud migration") | [Sumble](https://www.saastr.com/saastr-ai-app-of-the-week-sumble-the-kaggle-founders-rebuilt-sales-intelligence-around-context-not-contacts/), TheirStack | 🟡 Job-ad rules with role filters | Pull the project or technology from the ad into the signal text; consider TheirStack's free tier for countries without a job API |
| 8 | **Past champions changing job** | UserGems, Champify | ✅ REL-03 + monthly champion check | Show as Today items, not a separate page |
| 9 | **Alerts per meeting, per source; retire weak sources quarterly** | Boomerang framework | 🟡 Source yield exists | Add meetings to it (3.5, 3.6) |
| 10 | **Every saved tender search is an alert** | Open Opportunities, Mercell | ❌ | 3.3 step 1 |
| 11 | **Bid / no-bid card with requirements and similar past tenders** | Tendium, Altura | ❌ | 3.3 step 2 |
| 12 | **Pre-tender intent:** planning notices, expiring contracts, buyer strategies | Stotles; UK pipeline notices ([Tussell](https://www.tussell.com/insights/what-are-pipeline-notices)) | 🟡 Renewals from award notices; **no UK pipeline notices** | Read UK pipeline and planned-procurement notices (UK Procurement Act 2023, over £2M) and EU prior-information notices as Today items, months before the tender |
| 13 | **Drafting from a library of past answers, with citations** | Stotles, Tendium | 🟡 Proof library (no tender drafting) | Later, only if tenders reach "Bidding" often (3.3 step 6) |
| 14 | **Battlecard inside the deal + "Ask" in Slack** | [Klue](https://klue.com/compete-agent) | ❌ Battle content sits in the Competitors tab | 3.4 step 1; let the Assistant answer "how do I beat X?" |
| 15 | **Competitor change → draft battlecard update** | Klue | 🟡 Moves wait in the Review queue | When a move is approved, propose the changed battlecard line |
| 16 | **A competitor's new client review is also a buying signal** | (no tool does this) | ❌ Clutch rating and count are tracked; the client named in a review is not | A new Clutch review names a client that buys outsourced engineering, and from whom. Log it as a signal on that client's account (check Clutch's terms first) |
| 17 | **Value on day one, no setup** | Stotles free tier | ❌ New user meets empty states and explanations | Short empty states, one action (3.7) |

**Where the app is ahead of the market:** evidence grading; "Pressure" (rivals in trouble × their clients on our list); award notices feeding both renewals and the competitor tracker; a two-person approval before anything is sent. Keep all four. They are the reasons to build rather than buy.

---

## 6. Suggested order of work

**Week 1 to 2: measure and simplify (no new features)**
1. Add `page_viewed` events (3.6).
2. Regroup the sidebar into Today, Accounts, Tenders, Market, plus Reports and Settings (3.1). Pages keep their addresses, so nothing breaks.
3. "Not relevant" with a reason on every Today card (3.2).

**Week 3 to 5: connect the pillars**
4. Tenders to qualify, and competitor openings, as Today items (3.2).
5. Bid / no-bid card and tender pipeline, with a Pipedrive deal on "Bidding" (3.3).
6. Battlecard on the account page when a competitor is named (3.4).

**Also in weeks 3 to 5, if tenders matter:** read UK pipeline notices and EU prior-information notices (5.3, row 12).

**Week 6 to 8: learn**
7. Results per signal rule (3.5), and rules that never produce a meeting turned off.
8. Stacked "why now" ranking of accounts (3.5).
9. Review page use; remove or fold in anything unused (3.6).

**Rule for after that:** one in, one out. A new page needs a page to leave.
