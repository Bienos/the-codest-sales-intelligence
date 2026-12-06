# Playbooks into the platform: what we build from the four decks

Written 5 Dec 2026, **for approval. Nothing in the app was changed.** Say "go" (or "go on 1, 3 and 5") and the builds start, each as its own pull request.

**What this is.** You asked which ideas from your decks we can put inside the revenue intelligence tool, how, and in what order. This document answers that. It builds on two earlier pieces and does not repeat them:
- `docs/plans/signal-to-sequence-plan-v2-2026-12-04.md`, section 6, judged the decks against the outreach engine (adopt 17, adjust 9, drop 4);
- the decision board, *Signal to sequence: decision readiness and research plan* (Claude Doc, 5 Dec), which records decisions 1 to 19.

This round asks a different question: **which deck ideas become features a seller uses every day, and which already exist?**

**Decks read (Google Drive, 3–4 Dec 2026):**
- *Lead Generation Playbook* (28 slides): referred to below as **LG**
- *The Codest Growth Playbook (Internal)* (25 slides): **GP**
- *AI in B2B IT Sales* (15 slides): **AI**
- *Building High-Converting Sales Funnels in IT Services (20–100M PLN)*, the workshop deck the first two adapt: **WS**

Slide numbers are written as LG 8, GP 13 and so on.

**Contents**
1. The answer in brief
2. What the decks ask for, and what the platform already does
3. Batch 1: six builds before the pilots (detailed specs)
4. Batch 2: January
5. Batch 3: February, or waiting on a decision
6. What we will not build, and why
7. How the work runs
8. What I need from you before "go"
9. Research notes and sources

---

## 1. The answer in brief

**The platform already does more of the decks than the decks assume.** It reads the buying committee from job titles, measures our own stage-to-stage rates from Pipedrive with an uncertainty range, spots known contacts who move company (REL-03), checks country email rules, and keeps a client book. LG 26 even lists the tool as "an optional add-on". So the work is not a rebuild. It means filling five clear gaps:

1. **Plays have no offer.** The decks' core rule is "one asset, one problem, one offer" (LG 17, GP 13). Our 10 plays have a buyer and questions, but no offer, entry offer or asset.
2. **Nothing captures what buyers tell us.** The decks start every campaign with 10 research conversations per audience group (LG 11–13, LG 28). The decision board adds win and loss interviews in January. The platform has nowhere to record or add up the answers.
3. **No way to judge a pilot.** "Validate by hand first, then add tools" (LG 26; GP 25). Pilots start on 11 Jan, but nothing in the platform pre-registers a pilot or checks it against the gate each week.
4. **The funnel only runs forward.** The Forecast shows what today's pipeline will produce. The decks plan backwards from the clients we need (GP 22, LG 21, WS 13), and the platform cannot.
5. **The committee view exists but does not warn.** It shows who is there. It does not say "procurement is the only contact" or "no champion yet", the decks' first "Don't pursue" checks (GP 11, LG 8).

**I recommend six builds before the holidays (Batch 1),** each timed to a date already on the decision board:

| # | Build | Deck source | Needed by | Size |
|---|---|---|---|---|
| 1 | Every play carries an offer, an entry offer and an asset | GP 13, LG 17, AI 9 | Pilot copy, early Jan | Small |
| 2 | Buying committee: one map, gaps and "don't pursue" warnings | LG 8, GP 11 | Pilots, 11 Jan | Medium |
| 3 | Research and interview log, with a roll-up by audience group | LG 11–13, LG 28, AI 4 | Research calls from 5 Jan; win/loss interviews in Jan | Medium |
| 4 | Pilot board with the graduation gate | LG 26, GP 25, AI 15 | Pilots, 11 Jan | Medium |
| 5 | Champion moved: past champions, checked monthly | AI 13 | Card 8 pilot, 11 Jan | Small–medium |
| 6 | Plan backwards: a reverse funnel on the Forecast page | GP 22, LG 21, WS 13–14 | Q1 planning | Small |

**Then five in January (Batch 2):** the offer matrix for the entry-offer workshop (Decision 14), a reply sorter (yes / no / unsure), a meeting kit (readiness check, invite with recording consent, follow-up and proposal outline drafted from the Bluedot summary), engagement signals from data we already hold, and a journey stage per account.

**Four wait for February or a decision (Batch 3):** a growth board for clients (the 3×3 matrix), a proof library matched to the prospect, an AI-search visibility check, and ICP status badges (Decision 7).

**What it costs to run:** almost nothing new. Batches 1 and 2 use data we already hold. The only paid calls are a monthly Apollo look-up for about 30–60 past champions (subscription credits; see 8), Claude Haiku for sorting replies and drafting meeting follow-ups (well inside the existing assistant cap), and, in Batch 3, about 30 AI-search questions a quarter.

**What stays as decided:** nothing sends by itself, every Pipedrive write keeps its two-person approval (Decision 10), there is no LinkedIn automation (Decision 18) and no personal mailboxes (Decision 16), and no number reaches a template unless it is in `brand_claims.yaml`.

---

## 2. What the decks ask for, and what the platform already does

Status: **Have** = works today; **Part** = some of it; **Gap** = absent. "Build" points to section 3, 4 or 5.

| Deck idea | Where | Platform today | Status | Build |
|---|---|---|---|---|
| One asset, one problem, one offer; offers by funnel stage | LG 17, GP 13 | `sales_plays.yaml` has 10 plays with buyer, questions and disqualifiers. `service_fit.yaml` links plays to 3 offers. No entry offer, asset or stage. `proof_tags` is read by no code | Part | 1 |
| Buying committee: champion, economic buyer, gatekeepers, validators, influencers | LG 8, GP 11 | Three taxonomies that do not line up: `icp.committee_role` (C/E/G/V, shown as a tag), `profiles.committee_group` (drives the coverage squares) and `buyer_roles` per hypothesis (no screen). No manual override | Part | 2 |
| "Don't pursue": procurement as the only contact, a subsidiary that cannot buy, a client conflict | GP 11 | Not checked | Gap | 2 |
| "Weak on their own" signals (funding with no roadmap, size alone, generic AI news) | GP 11 | Funding is already treated this way in v1's card 6; the rest are not | Part | Batch 2 |
| Research conversations: four questions, 10 per audience group | LG 11–13, LG 28 | Nothing | Gap | 3 |
| Win and loss interviews | AI 4; decision board steps 9–10 | Lost-reason groups from Pipedrive only (Forecast, Win and loss) | Part | 3 |
| Score candidate offers 1–5 on six criteria, test the top two or three | LG 14 | Nothing | Gap | Batch 2 |
| Validate by hand, weekly review, exit criteria per stage | LG 26, GP 25 | Campaign results per lemlist campaign (people, replies, interest, bounces, opt-outs, deals after). No pilot, no gate | Part | 4 |
| Champion job changes | AI 13 | REL-03 fires for any known contact seen at a new target account (`signals/moves.py`). Not limited to champions, and no proactive re-check | Part | 5 |
| Plan backwards from the clients we need | GP 22, LG 21, WS 13 | Stage rates with an 80% range, blended with editable priors; median days per stage; a forward outbound layer. No reverse calculator | Part | 6 |
| Our own rates replace the benchmarks | GP 18, GP 25 | Already how the Forecast works (measured rates blended with priors) | Have | 6 shows it |
| Three-way reply router: yes, no, unsure | AI 7 | Only lemlist's own interested and not-interested flags. Replies sit at the top of Today, but are not sorted by type | Part | Batch 2 |
| Discovery call to follow-up and proposal draft in minutes | AI 10 | Bluedot summaries arrive as meeting records. No drafting from them | Part | Batch 2 |
| Agenda and recording consent in the invite; consent noted in Pipedrive | AI 11 | Nothing | Gap | Batch 2 |
| Technical team joins only after qualification: problem, buyer, agenda | GP 24 | Nothing | Gap | Batch 2 |
| First-party engagement: downloads, sign-ups, replies, "asked us" | AI 6, GP 14 | REL-01, 02, 07 and 08 exist as verdicts and weights, but nothing emits them. Pipedrive's "Webform MQL" stage already marks people who asked us | Gap | Batch 2 |
| Buying cycle stages: Awareness, Interest, Decision, Growth, Advocacy | LG 4, AI 3 | A relationship (none, prospect, in talks, past client, client) and a tier. No journey stage, no next move per stage | Gap | Batch 2 |
| Grow a client account: the 3×3 matrix and 24/7 account intelligence | AI 12 | A client book with running work, end dates, last contact, open job ads and signals at each client | Part | Batch 3 |
| Proof matched to the prospect; case studies | LG 9, GP 20 | A `proof_assets` table and API with no screen, tagged by service only | Part | Batch 3 |
| Visibility in AI search | AI 4–5 | The competitor tracker is strong, but nothing asks ChatGPT, Claude or Perplexity about us | Gap | Batch 3 |
| ICP status: focus now, build next, research only, strategic track | GP 10 | Segment priorities exist, and "research only" or "strategic" appear as text on two segments | Part | Batch 3 (Decision 7) |
| Email rules by country | GP 16 | `email_rules.yaml`, checked at request and push | Have | — |
| Signal-led personalisation on account signals | AI 6 | The whole signal engine | Have | — |
| Every reply, meeting and opt-out in Pipedrive the same day | GP 17 | Declined as a standing approval (Decision 10); each write is approved | Decided | — |

---

## 3. Batch 1: six builds before the pilots

Each spec says what a seller sees, how it works, what changes in the code, how it is tested and what "done" means. Migration numbers start at 0100 (main ends at 0099). Every new screen string goes through `tr()` with its Polish text in `frontend/src/locales/pl.json`, as the rest of the app does.

Progress: all 16 builds are built (5 December 2026); 14 is empty until marketing adds case studies, 15 is switched off until the quarterly spend is approved, and 16 has no status set until Decision 7. The wording in `offers.yaml` still needs sales leadership's approval.

### Build 1. Every play carries an offer, an entry offer and an asset (built)
**Deck:** "One asset, one problem, one offer. Consistency from first touch to proposal is what converts" (LG 17). "Where each offer enters the funnel" (GP 13). The three new offer types (AI 9).

**What a seller sees.** Under every signal on Today, Buying signals and the company page, one line: *Offer: Staff Augmentation · First step: a short trial · Asset: matched case study · Style: insight*. The opportunity playbook (`/api/hypotheses/{hid}/playbook`) gains the same block.

**How it works.**
- **A new rule file, `backend/rules/offers.yaml`.** It is the one list of what we sell, taken from GP 13. Prices stay "to be set" until Delivery and Finance decide (Decision 14):

| Offer | Funnel role (GP 13) | Best-fit group | Typical trigger (GP 13) |
|---|---|---|---|
| Rapid AI Prototyping (paid) | BOFU entry offer | All three groups | A named app or AI workflow with an owner |
| AI-Assisted Engineering | MOFU to BOFU | Banks, enterprises | A review and testing backlog after an AI tool rollout |
| AI Solutions & Integration | BOFU, then expansion | All three groups | An AI use case moving from pilot to production |
| Staff Augmentation | BOFU | Scale-ups, enterprises | A hiring push tied to a delivery date |
| Product Development / Team Extension | BOFU, then expansion | Enterprises, banks | A defined module or workstream with acceptance criteria |

  It also lists **interest assets, which are not offers** (GP 13): the AI Banking Report 2027, a tailored landing page, and AI skills and MCP tools. Each has its stage (TOFU or MOFU), the problem it serves and the segments it fits. It adds **entry offers** from v2 (A4): Rapid AI Prototyping, an evidence review for banks, a short review for a new technology leader, and a low-risk start for Staff Augmentation. All are marked "scope and price to be set".
- **`sales_plays.yaml` gains five keys per play:** `offer`, `entry_offer`, `asset`, `style` (insight, defined need, warm or formal; v2 7.2) and `stage`. Play-to-card mapping, following v2 7.2:
  - SP-01 Specialist capacity and SP-02 Embedded team → Staff Augmentation (cards 1 and 2);
  - SP-03 and SP-05 → Product Development / Team Extension, with an evidence review as the bank entry offer (card 4);
  - SP-07 AI implementation → AI Solutions & Integration, entry offer Rapid AI Prototyping, asset the AI Banking Report for financial services (card 7);
  - SP-09 Supplier entry → the tender's lots, asset the supplier pack (card 5);
  - SP-10 Re-engagement → "what they bought before", style warm (card 8; build 5).
- **Two new plays:**
  - SP-11, *New technology leader* (MAN-01, today routed to SP-10): AI-Assisted Engineering, entry offer a short review, style insight (card 3);
  - SP-12, *Engaged and triggered*: any core signal plus REL-01, 02 or 07, using the core play's offer, with an offer email allowed (card 9). It switches on when Batch 2 makes those signals live.
- `feed.fit_for` and `buyer/plays.select_play` return the offer block. `service_fit.yaml` stays, for the fit labels it already drives.

**Guardrails.** Offer and asset text goes through `brand_check.py`: no client names, no numbers outside `brand_claims.yaml`. A play with no offer shows "Offer not set" rather than a guess.

**Tests.**
- The loader refuses a play whose offer, entry offer or asset is not in `offers.yaml`, and a trigger rule that is not in `signal_rules.yaml`.
- Every play passes `brand_check`.
- `fit_for` returns the offer for a CAP-01 signal.
- The playbook API includes the block.

**Done when:** every live signal type shows an offer line, and sales leadership has approved the wording in `offers.yaml`.

### Build 2. Buying committee: one map, gaps and "don't pursue" warnings (built)
**Deck:**
- "Enter from below, close at the top. For every VP there are several champions and many influencers" (LG 8).
- The champion enters first; the economic buyer comes through the champion; gatekeepers early in banks; validators surfaced early (GP 11).
- "Don't pursue" (GP 11).
- Three contacts before a proposal (v2 O2).

**What a seller sees.**
- The company page's *Buying committee* shows five lanes: Champion, Economic buyer, Gatekeeper, Validator, Influencer. Each person is marked *known* or *engaged* (replied or met).
- Warnings above the lanes, each with a one-line reason:
  - **No champion yet:** nobody owns the problem.
  - **Procurement is the only contact:** find the problem owner first (GP 11, "Don't pursue").
  - **Single-threaded:** one engaged person.
  - **Fewer than 3 engaged contacts** while a deal is at Proposal or later (v2 O2).
  - **Do not pursue: a subsidiary that cannot buy, or a conflict with a client.** Set by a seller, with a reason. The account then drops to tier 4, "Monitor", through the existing reason-to-stop rule in `tiers.py`.
- On a person's page, the role can be corrected by hand. The correction wins and is audited.

**How it works.**
- **One taxonomy.** `icp.committee_role` becomes the single classifier and gains I (influencer: engineers, architects, team leads). `profiles.committee_group` is derived from it, so the coverage squares and the tag can no longer disagree. Hypothesis-level `buyer_roles` map onto the same letters.
- **Title patterns in German, Polish and the Nordic languages** are added (section 9). Examples: *Leiter Softwareentwicklung, Bereichsleiter IT, Einkauf, Informationssicherheit, Dyrektor IT, Kierownik zespołu, Zakupy, IT-chef, Inköp*. Gatekeepers and validators are still checked first, as today.
- **Migration 0100:**
  - `people.committee_role_override` (C/E/G/V/I), `committee_role_set_by`, `committee_role_set_at`;
  - `organizations.pursue_hold` (`subsidiary_cannot_buy`, `client_conflict`) with `pursue_hold_reason`, `pursue_hold_parent_id`, `set_by` and `set_at`.
- **"Engaged"** comes from what is already recorded: a reply in `lemlist_activities`, a meeting in `contact_interactions`, or a Pipedrive activity.
- The account read model (`api/profiles.py`) returns the lanes and the warnings. The assistant's `get_account` tool gets them for free.

**Measuring it.** Rules first, because they can be checked (9.5). About 200 real titles from the lead database are labelled by hand and kept as a test set, and precision per lane is reported. An AI fallback, limited to the five labels, is added later only for titles the rules miss, and only if precision there is poor.

**Tests.**
- Titles in four languages land in the right lane: about 60 cases, including "Security Engineer" as a validator and "Procurement Director" as a gatekeeper.
- An override wins over the classifier.
- Each warning appears and disappears on the right data.
- A pursue-hold sets tier 4 with its reason.

**Done when:** the pilot accounts (card 1 has 211) show lanes and warnings, and a seller can correct a role in two clicks.

### Build 3. Research and interview log, with a roll-up by audience group (built)
**Deck:**
- "Ask four questions before writing the offer" (LG 11).
- "A real reply writes the offer for you" (LG 12).
- Turn interview notes into a testable offer (LG 13).
- "Run 10 research conversations per audience group … Log answers" (LG 28).
- Interview 10 buyers: clients, prospects and lost deals (AI 4).
- Steps 9–12 of the decision board: win interviews, loss interviews, and 10–15 research conversations before each pilot, from 5 Jan.

**What a seller sees.**
- **"Log a conversation"** on any person or company page. Pick a script, type the answers, and tag what you heard: *pain, how they choose, gap in the market, value anchor, objection, trigger, competitor named*. Mark a sentence as a quote when it is worth keeping word for word.
- **A Research page** under Accounts. It shows conversations per audience group (banks, enterprises, scale-ups) and per script, against the target of 10. The roll-up beneath:
  - the pains, selection criteria and value anchors heard most, each with its quotes and who said them;
  - filters by group, script, market and date.

  This is the input for the offer matrix (Batch 2) and the entry-offer workshop (Decision 14).
- **Optional, per conversation: "Send to Pipedrive as a note."** This creates an ordinary two-person approval (`kind='crm_write'`), so Decision 10 holds.

**How it works.**
- **Migration 0102:**
  - `research_scripts`: kind (market research, win, loss, pilot research), audience group, ordered questions, version;
  - `research_conversations`: script, person, organisation, optional Pipedrive deal ID, channel (LinkedIn, call, email, meeting), held at, interviewer, status (planned, held, declined), link to a Bluedot meeting record;
  - `research_answers`: conversation, question key, text, tags, quote flag.
- **Scripts seeded from the decks and the board:**
  - LG 11's four questions: current challenges; selection and budget; market gaps; and the value anchor, "What would be worth €1,000 to you in this area right now?";
  - LG 11's outreach message;
  - the decision board's eight win questions and its loss questions.

  Sales leadership can edit them, and old answers keep the version they answered.
- **The roll-up is plain counting over tags, with no AI.** A later option: "pre-fill from the meeting summary" with Claude Haiku, which a person confirms.
- **Privacy.** Only business answers are stored. Erasing a person (`people.erased_at`) erases their answers. Quotes are internal; external use needs the speaker's permission. In DACH, research invitations go by LinkedIn, not email (BGH VI ZR 225/17; v2 6.2 #8). The platform shows that hint on the script.

**Tests.**
- Answers survive a script edit.
- Erasure removes the answers.
- The roll-up counts by tag and group.
- "Send to Pipedrive" creates an approval and writes nothing until a second person approves.

**Done when:** a seller can log a research call in under two minutes, and the page shows progress toward 10 per group.

### Build 4. Pilot board with the graduation gate (built)
**Deck:**
- "Validate by hand first, then add tools. Tools speed up a funnel that already works" (LG 26).
- The rollout in three stages with exit criteria: "Weekly review of held meetings", "at least 30 days of results per channel", and "keep, change or stop each channel" (GP 25).
- "Pick two plays to pilot" (AI 15).
- From the board: the gate (v2 8) and step 15, pre-registering each pilot.

**What a seller or manager sees.** Under Outreach, a **Pilots** tab with one card per pilot:
- **Before the start:** the pre-registration, which locks at the start date (later edits are audited). It holds:
  - the hypothesis;
  - the pool: accounts and people, from a saved filter;
  - the play and the channel;
  - the linked lemlist campaign(s);
  - the gate and the stop rule.
- **Each Monday,** one row of figures:
  - people contacted;
  - positive replies;
  - opt-outs;
  - bounces;
  - meetings held;
  - median days to the first reply;
  - each as a running total and a rate.
- **The gate checklist:**
  - at least 100 people or 6 weeks, whichever comes later;
  - positive replies at 2% or more;
  - positive replies at or above opt-outs;
  - at least one meeting held;
  - bounces under 2%;
  - no spam complaint.

  Each item shows ✓, ✗ or "not yet". It ends with "minimum reached on <date>".
- **Pilots judged on meetings.** Card 8 (Champion moved, about 30 people) is judged on meetings held, not rates, as the board decided. The pilot's gate type says so.
- **The verdict:** a manager records graduate, rewrite once or drop. Graduating does **not** switch on automatic sending. Decision 3 still decides that, play by play, in the week of 22 Feb.

**How it works.**
- **Migration 0101:** `pilots` (fields above, gate thresholds as JSON with the v2 defaults, status, verdict), plus `pilot_weeks` (a frozen Monday snapshot, so the figures a decision was made on never move later).
- **Figures** reuse `campaign_results.py`'s counting: people, not events; opens never count.
- **"Positive"** is lemlist's interested flag, plus a reply marked interested by a person or, since build 8, by the reply sorter.
- **Meetings held** come from `contact_interactions` (channel `meeting`, from Bluedot) and Pipedrive meeting activities with pool people after their first email.
- A scheduler lane writes the Monday snapshot. The Slack digest includes it when a webhook is set.

**Tests.**
- The gate passes, fails and stays at "not yet" on synthetic data.
- The weekly snapshot is frozen.
- The pre-registration locks at the start and edits after it are audited.
- Opens never count.

**Done when:** both pilots are pre-registered on the board before 11 Jan, and the first Monday row appears on 18 Jan.

### Build 5. Champion moved: past champions, checked monthly (built)
**Deck:** "Champion job changes: past client engineering leaders joining peer firms in the same vertical and tech stack" (AI 13). Also card 8 in v2, one of the two pilots on 11 Jan.

**Today.** REL-03 already fires when a known person (in Pipedrive or in a conversation) is seen at a new target account (`signals/moves.py`, hourly). Two gaps:
- it does not know who was a **champion**;
- it only notices a move when a new employment record happens to arrive; nothing re-checks past champions.

**What a seller sees.**
- A **Champions** view under People: everyone who bought from us or championed a deal, where they work now, when that was last checked, and who on our side knew them.
- When one moves to a target account, Today shows a card such as: *"Anna K., who led the platform work with us at <client>, is now Head of Engineering at <new company>. Suggested: a personal note from <the deal owner>."* It is routed to the colleague who knew them (SP-10, style warm).
- **The reverse case is shown too:** a champion who has **left** a client is a risk on that client, shown on the client book.

**How it works.**
- **"Past champion"** is computed and can be set by hand (migration 0100, with build 2: `people.past_champion`, `set_by`, `set_at`). It covers anyone linked in Pipedrive to a won deal or an Active Delivery deal, anyone marked champion on a deal (`q_champion`) or as a `buyer_roles` champion, and anyone a seller marks.
- **Re-check, monthly, for past champions only** (about 30–60 people). A people-match look-up returns the current employer and title. If it differs from the stored employment, a new employment row is written with its evidence, and the existing move detector does the rest.
  - The provider is a choice for you (section 8). Apollo's people match returns the current employer and the job history. It costs 1 credit when it finds the person and 0 when it does not (9.2).
  - The look-up is capped, logged in Usage, and runs only while Apollo's monthly budget allows. It ships switched off until you set the cap and counsel has seen the notice question.
  - No LinkedIn scraping, and no automation on staff profiles (Decision 18). Sellers' own LinkedIn exports remain a second source.
- The Clay run's 16 "possible job moves" from 2–3 Dec are imported once, as candidates a seller confirms.
- A REL-03 signal for a past champion is marked `former_champion` and ranks first in its tier, as the evidence supports (v2 2.4).

**Tests.**
- A won-deal contact becomes a past champion.
- A changed employer from the look-up creates exactly one REL-03 signal.
- The cap stops the look-ups.
- A suppressed or erased person is never looked up.

**Done when:** the Champions view lists the card 8 pool with a "checked on" date, and at least one monthly re-check has run.

**As built (5 December 2026).**
- Migration 0103, not 0100: `crm_deals.person_crm_id` (the deal's contact, kept from the next Pipedrive sync on), `people.champion_mark` (true: marked; false: not a champion, which wins over Pipedrive; empty: as Pipedrive says) with the client, who set it and when, `people.champion_checked_at`, and `champion_checks` (one row per look-up). Erasing a person removes their look-ups and the mark.
- The pool (`ri/champions.py`): the contact on a won or Active Delivery deal, anyone met on such a deal (a done activity), a deal's champion field when the name matches someone working at the client, a `buyer_roles` champion, and anyone a seller marks.
- The monthly look-up uses Apollo's people match, 1 credit when found and 0 when not, under its own budget (`champion_recheck`, 100 credits a month by default). It runs with the scheduler, looks up only people not checked in 30 days, never a suppressed or erased person, and ships switched off (`RI_CHAMPION_RECHECK_ENABLED`, `RI_CHAMPION_RECHECK_MONTHLY_CAP`). A new employer becomes an employment row marked `provider_reported`, with the evidence, and `signals/moves.py` makes the REL-03.
- Changed on 5 December, after the switch-on: the look-up now uses Exa and Claude when both are set up, and Apollo only as the fallback. One Exa search of public profiles (name plus the company we know them at), then one Haiku call on at most three profiles that have the same first and last name and name that company. The model picks the profile and gives the current company and title; the company must be written in that profile, or nothing changes. About a cent per person, capped at $3 a month (`RI_CHAMPION_RECHECK_MONTHLY_CAP_USD`, budget `exa`/`champion_recheck`), on top of the Exa and AI monthly caps. The profile address is the evidence on the new employment row; the search is logged in Usage without the name.
- REL-03 for a past champion carries `former_champion`, the client and the colleague who knew them. A job move from our own records has no word-for-word quote, so it never passed Buying signals' evidence check; Today reads champion moves directly instead, puts them first among fresh signals, suggests a personal note from that colleague, and keeps the line on a company's tender when that leads. The client book flags "A past champion has left" and lists them.
- Accounts, Champions lists everyone with where they work now, when that was checked and the reasons; a seller with draft rights marks someone or takes them off.
- **Not done:** the Clay run's 16 possible job moves (2–3 Dec) are not in the repository. Once the file is shared, they can be loaded as marks a seller confirms.

### Build 6. Plan backwards: a reverse funnel on the Forecast page (built)
**Deck:**
- "Plan the funnel backwards from the revenue goal" (LG 21).
- "L = C ÷ (l × m × s × w)", with "tighter ICP lists raise l; a narrow paid entry offer raises w" (GP 22).
- WS 13–14: baseline against target with levers, and the lead-time cascade that puts the first client in month 4.

**Today.** The Forecast already measures each stage's rate from Pipedrive, with an 80% range (Wilson). It blends that rate with editable priors weighted by `prior_strength`, and holds median days per stage and the chance of getting from any stage to won (`forecast/outlook.py: reach`). It just never runs that backwards.

**What a manager sees.** A new Forecast view, **Plan backwards**:
- Type the clients needed this quarter.
- Read off the arrivals each stage needs, with a low–high range from the same intervals:
  - won ← Commercials ← Proposal ← SQL ← Discovery ← MQL;
  - then the pre-deal layer: people to contact, from the outbound rates (reply × positive × deal from positive), and inbound per month.
- **Start by:** the latest date the first touch must happen, from the median stage times. This is the decks' lead-time cascade.
- **Ours against the decks:** each of our rates beside the decks' benchmark midpoints (Lead→MQL 5.5%, MQL→SQL 20%, SQL→Opportunity 40%, Opportunity→Client 25%; GP 22), always labelled "external, not ours". The gap is where the work is. Our SQL-to-won rate is 7.1% against the decks' implied 10%, and the board shows the steepest drop at the last step.
- **Levers:** move one rate (the win rate with a narrow entry offer, the reply rate with a tighter list) and see the volume needed fall. This is the decks' point, "rates before volume", made visible.
- **Honesty:** each stage shows how many deals its rate rests on. Under 20, it says "mostly the prior".

**How it works.**
- **Pure computation** over what `forecast/service.py` already returns. There is no new table; the target and benchmark midpoints sit in the existing forecast settings.
- **The blending is already the right method.** The Forecast's `prior_strength` is the textbook beta-binomial blend: our rate is pulled toward the prior by a fixed number of pseudo-deals (9.7).
- **The deck benchmarks enter only as a labelled comparison.** If they are ever used as a prior, they count for at most 10–20 pseudo-deals, because they come from other firms.
- **Ranges** come from Beta quantiles, and the end-to-end range multiplies draws across stages.

**Tests.**
- The reverse result run forwards gives back the target.
- The ranges widen as samples shrink.
- The "start by" date equals the sum of median days.
- Benchmarks are never mixed into our measured rates.

**Done when:** the Q1 target produces a stage-by-stage requirement with ranges and a start-by date.

---

## 4. Batch 2: January

Sized and ordered. Each gets a full spec like those above when Batch 1 is merged.

| # | Build | Deck | What it does | Size |
|---|---|---|---|---|
| 7 | **Offer matrix** (built) | LG 13–14 | Candidate offers scored 1–5 on dream outcome, likelihood, time delay, client effort, USP strength and strategic fit, by several people. Averages and spread are shown, each score is linked to the research quotes behind it, and the strategic filter (LG 13) comes first. It feeds the entry-offer workshop, Decision 14 | Small |
| 8 | **Reply sorter: yes, no, unsure** (built) | AI 7 | Every lemlist reply gets one label: interested, not now, no, wrong person, out of office or unsure. A few words plus Claude Haiku decide it, and a person can change it. "Interested" and "unsure" go to the top of Today for the owner. "Not now" gets a revive date (v2 O7). The Pipedrive note goes through approval (Decision 10). lemlist's own guide recommends exactly this: a model run on each first reply. Its out-of-office detection does not reach the API, so the sorter catches out-of-office itself (9.3). It sorts by what the reply asks for, never by emotion | Medium |
| 9 | **Meeting kit** (built) | AI 10–11, GP 24 | (a) **Technical-call readiness:** the problem, the buyer and attendees, and an agenda shared in advance, before the technical team is booked. (b) **Invite text** with the 30-minute agenda and the plain recording-consent note from AI 11. (c) **Recording consent noted on the meeting.** (d) **After the call,** two separate drafts from the Bluedot summary: a follow-up email and a proposal outline. They follow AI 10's two-agent idea (one extracts challenge, solution, scope and USP; one formats to our deck rules) and are checked by `brand_check`. The owner reviews everything; nothing is sent. The consent wording follows the clearest regulator guidance (Spain's AEPD, Apr 2026): tell everyone before the call, ask each time, say how long it is kept, and make "no" a real option. Check Bluedot's terms on training with our recordings (9.6) | Medium |
| 10 | **Engagement signals from data we already hold** (built) | AI 6, GP 14 | REL-07 "asked us": a deal entering Pipedrive's Webform MQL stage. REL-02 "replied or engaged": an interested reply. REL-01 "downloaded or attended": imported from wherever report-form leads land (section 8, question 4). This turns on SP-12, Engaged and triggered. No person-level website tracking | Small–medium |
| 11 | **Journey stage per account, with the next move** (built) | LG 4, LG 6, LG 16, AI 3 | Awareness (in our ICP, no engagement), Interest (engaged), Decision (SQL or an open deal), Growth (client) and Advocacy (a client giving a reference or intro). Each is worked out from data we hold, and each stage names the decks' next move: TOFU content and LinkedIn, MOFU nurture with a count toward 10–14 touches (one-to-many included, v2 6.3), BOFU the offer email | Small |
| 12 | **"Weak on their own"** (built) | GP 11 | Funding with no roadmap, size alone, generic AI news with no named owner, and annual-report priorities with no owner count only as a second signal: alone they reach "watch", never "now". A rule attribute is added; the locked rule names are untouched | Small |

**As built.**
- **Build 7, offer matrix.** Migration 0104: `offer_candidates` and `offer_scores` (one row per candidate, person and criterion, with the cited research answers). Outreach, Offer matrix. Time to result and client effort are scored so that 5 is better, so the value is a plain average. Anyone who drafts can add and score; who added a candidate, or sales leadership, renames it or takes it off.
- **Build 8, reply sorter.** `ri/reply_sorter.py`, job `reply_sort`, hourly lane "Reply sorter" (can be paused), migration 0105 (a third label source, `rule`). Two fixed rules decide alone: an automatic away message and an explicit request to stop. Claude Haiku reads the rest with structured output, at most 1,500 characters of the reply's own words with the quoted emails, signature, addresses, phone numbers, links and the writer's name taken out. Without the AI key, or once the month's AI limit is reached, the rules decide. Replies of the last 30 days, 40 a run; a person's label is never changed. On Today: wrong person ranks after close deadlines, no falls behind the company's news, out of office leaves the list, and not now comes back as a follow-up on its revive date for 14 days. A seller who picks "not now" without a date gets the date the reply names, else 90 days. "Note it in Pipedrive" (crm.propose) proposes an `add_note` with the reply, its label and its words, written only once approved. The label control is under the reply on Today and on the pilot page.
- **Build 9, meeting kit.** `ri/meeting_kit.py`, `api/meeting_kits.py`, migration 0106 (`meeting_kits`, `meeting_kit_people`), interactive job `meeting_drafts`. Outreach, Meeting kit. Readiness lists five checks: the problem is written, a buyer is named, the attendees from their side, an agenda, and the agenda sent at least 24 hours before the meeting. A technical call shows "Ready to book the technical team" only when all five pass. Whether consent was asked is shown and never holds the call. The invite is a plain template in English, German or Polish, with no AI: the agenda (the standard 5, 15 and 10 minutes when none is written) and the recording note naming Bluedot. The note says we record only if everyone agrees at the start, that a no changes nothing, how long we keep the recording and that it is deleted on request. The period comes from `RI_RECORDING_RETENTION_DAYS`; until it is set the invite carries a placeholder and a warning. The sentence that recordings are not used to train AI appears only once someone has checked Bluedot's terms and set `RI_NOTE_TAKER_NO_TRAINING` (9.6). The invite passes `brand_check`, without the cold-email rules (one approved call to action, a verified fact, 120 words). Changing the agenda clears "agenda sent". Consent is noted per meeting: not asked, asked, everyone agreed, or declined. After the call the owner links a Bluedot meeting with this company or these attendees, which reads the whole summary from the kept delivery rather than the 600-character gist, or pastes the notes. Two model calls follow. Claude Haiku writes down what the summary says (challenge, outcome, solution, scope, why us, next steps, open questions, numbers; nothing on mood or emotion), with attendee names, addresses and phone numbers taken out first. The research model then writes the follow-up email and the seven-section proposal outline from those notes only, never from the summary. Both drafts are checked by `brand_check`, with numbers checked against the summary. Erasing or deleting an attendee clears the summary, the drafts and the consent note; the kit stays. A merge carries the buyer mark over. Names, the summary and the drafts need contacts.read; whoever planned the meeting, or a sales lead, changes it.
- **Build 10, engagement signals.** `ri/signals/engagement.py`, migration 0107 (event type `first_party_engagement`), hourly lane "People who know us engaging" (can be paused). One event per engagement, judged by three rules that were defined but never fired: REL-07 (a deal entering Webform MQL; D2, strength 3, 7 days), REL-02 (an interested reply; D4, strength 2, 14 days) and REL-01 (a report or webinar lead; D4, strength 3, 30 days). Each has the nine fixtures the rule tests ask for. Webform MQL is read from the stage log, else from a deal added or moved into that stage; the stage names are a setting (`RI_ASKED_US_STAGES`). An interested reply is the reply sorter's or a seller's label, or lemlist's interested flag when no label on that person's replies says otherwise; one per person and company while the signal lasts. REL-01 waits on question 4 (where report-form leads land): it reads a deal's Pipedrive lead source once `RI_DOWNLOAD_LEAD_SOURCES` names the values, and is off until then. A suppressed person's engagement is recorded and excluded by the rules; REL-01 also excludes interns and students; erased people are never read. Today shows "Wrote to us" right behind replies, for the deal's owner and for target accounts, with the person, the Pipedrive deal and a next step rather than an opening line. The signals stay off Buying signals and the findings list, like a champion's move. SP-12 is live: `select_play` and Today give an engaged company's core signal SP-12, keeping the core play's offer, first step and asset, with "an offer email is fine"; a tender or a prime route keeps its own play. The three rules name SP-12 as their play, so on their own the offer line reads "the offer of the signal it comes with".
- **Build 11, journey stage.** `ri/journey.py`, migration 0108 (the advocate mark on `organizations`), `PUT /api/accounts/{id}/advocacy`. Not stored: worked out on each read, in a few queries for a whole list page. The first stage that holds wins: Advocacy (a client or past client marked as a reference, an introduction or a case study), Growth (marked client, a deal in Active Delivery, or one won in the last year), Decision (an open deal outside Webform MQL and parking stages, or marked in talks), Interest (in the last year: a reply, a message or meeting from a connected mailbox or calendar, a Pipedrive meeting or call marked done, or an active REL-01, 02 or 07 signal; or a deal in Webform MQL), Awareness (a target account). Outside the ICP with none of these: no stage. Touches toward 10 to 14 are counted as days with an outbound touch in the last 180 days, one-to-many included (a download or webinar). The next move is a fixed sentence per stage; on hold, it says not to pursue. Only a client or past client can be marked; who marked it and when are kept and audited. The company page has a five-step strip under "Why talk to them now"; the Accounts list shows the stage of each row on the page (not a filter: the stage is worked out per page).
- **Build 12, weak on their own.** A rule attribute, `weak_alone: true`, in `rules/signal_rules.yaml`, read from the file, so no rule is renamed and no version changes. Marked: COM-01 (funding, even with a stated use: the money is not a roadmap), COM-06 (a new product line, AI features included: news with no named owner), COM-07 (a partnership), COM-08 (a cost or efficiency programme: an annual-report priority with no owner) and SRC-08 (a rival's case study names them: a fit, not a trigger). `ri/scoring.py` caps an account whose every live signal is weak at 3.9, under "warm", so it is "watch" however many there are, never "now"; one other signal lifts the cap, and the weak ones still add their weight and family. Each weak signal is marked in the score's top list, and the tier's reason reads "an early signal that counts only with a second one". Size alone is not a signal anywhere: it is the lead list's priority. Being in talks with us is still "now".

---

## 5. Batch 3: February, or waiting on a decision

| # | Build | Deck | Waits on |
|---|---|---|---|
| 13 | **Growth board for clients (the 3×3 matrix)** (built). Protect, Expand and Advocacy against Market, Client and Internal. Market is filled from our signals (funding, hiring, new leaders); Client from Pipedrive (end dates, no contact, a champion who left: build 5); Internal from a short note the account owner keeps (delivery gaps, tech debt). Suggestions go to the account owner, never as outreach (v2 A6) | AI 12 | Phase 2 of v2; client owners named |
| 14 | **Proof library matched to the prospect** (built, empty). A screen for the existing `proof_assets` table, indexed by sector, size, named system and trigger. The company page then shows the two best-matched proofs. Wording only from `brand_claims.yaml`; client names only where cleared | LG 9, GP 20, v2 A3 | Marketing supplies case studies |
| 15 | **AI-search visibility, checked quarterly** (built, off). A fixed set of about 30 buyer questions (for example, "nearshore engineering partners for banks in DACH") put to Claude with web search, and to Perplexity if we add a key, several times each. The check records whether we are named, our position, which rivals are named and which pages are cited, and adds the result to the competitor tracker. Answers change almost every run, so we report how often we are named, not our rank. With Claude Haiku and web search, at about $0.02–0.05 a question, 30 questions × 10 runs is about $6–15 a quarter (9.4) | AI 4–5 | Your OK on a small quarterly spend |
| 16 | **ICP status badges and the 60/40 split** (built, unset). Each segment shows focus now, build next, research only or strategic track, with filters, and a view of prospecting time against the 60/40 split (GP 10) | GP 10 | Decision 7 |

**As built.**
- **Build 13, growth board.** `ri/growth.py`, `api/growth.py`, migration 0110 (`client_growth_notes`: one note per client account, three rows). Revenue, Growth board, for anyone who reads accounts: the client book's clients without money, a count per cell (click to filter), "My clients" by Pipedrive owner, and each client's nine cells. Market comes from active signals (MAN-01, COM-02, COM-08 and SRC-03 under Protect; COM-03, COM-04 and COM-06 under Advocacy; the rest under Expand; REL signals left out), open job ads and active negative findings. Client comes from the client book's flags (ending within 90 days, no contact for 30 days, a champion who left, on hold), open delivery roles, the advocate mark, and 12+ months of work with nothing at risk. Internal is the owner's note, written on the company page ("Grow this client") by the account's Pipedrive owner or a manager, audited. Each item has a fixed suggestion for the owner; there are no campaign links. A company with no Pipedrive deal returns at once, without building the client book.
- **Build 14, proof library.** Migration 0109 adds to `proof_assets` the segments (ICP keys), size bands (under 1,000, 1,000 to 4,999, 5,000+), named systems, signal rules, claim ids, an internal note and who changed it when. `ri/proof_library.py` matches; `api/proof_library.py` serves Outreach, Proof library (filters by segment, size, system, signal and words) and lets marketing (proof.manage) add, edit and withdraw. Wording for prospects comes only from `brand_claims.yaml` by claim id; a claim never allowed in drafts cannot be attached, one needing clearance shows that. The company page's "Proof that fits" shows the two best: 3 points per signal answered (at most two), 2 per named system shared with the findings behind its signals (at most two), 2 for the segment, 1 for the size; size alone never matches, restricted and withdrawn proofs are never matched, a cleared proof wins a tie. The client is named to sellers only when cleared for clients. It ships empty.
- **Build 15, AI-search visibility.** `rules/ai_visibility.yaml` (version 1.0.0, 30 questions, a test refuses one naming us), `ri/ai_visibility.py`, `api/ai_visibility.py`, migration 0111 (`ai_visibility_runs`, `ai_visibility_answers`). Claude Haiku with the `web_search_20260318` tool, at most three searches an answer; each call reserves its tokens in the AI budget first and records tokens plus searches ($10 per 1,000) in provider_usage. The lane `ai_visibility` starts a check every 90 days; the job asks 8 questions and queues the next batch, so it never outlives a lease. Each answer row keeps whether we were named and where, the tracked rivals named (by name, alias and site), the cited pages, the model and the first 4,000 characters. Competitors, AI search shows the rate we are named, by persona, market and language, the top rivals and cited sites, and the trend across checks. Perplexity is not wired: no key. Off until `RI_AI_VISIBILITY_ENABLED`; runs per question from `RI_AI_VISIBILITY_RUNS` (10).
- **Build 16, ICP status.** Migration 0112 (`icp_segment_status`: one row per segment once set), `ri/icp_status.py`, `api/icp_status.py`. Accounts, ICP status lists the five segments with their status, the map's scope and rule, a manager's short note and a link to the segment's companies, with filters by status and "not decided". Sales managers (forecast.read) set or clear a status, audited. The badge also shows on the Companies ICP filter. The 60/40 view counts outbound touches in the last 30 days, one per company per day (lemlist sent steps and outbound mailbox interactions), by the company's stored ICP segment, against 60% on focus-now segments (on target within 5 points); touches outside the ICP are shown apart. It ships with no status set.

---

## 6. What we will not build, and why
Each item already settled stays settled. The v2 plan (6.4) and the decision board are the record.

- **Sorting prospects by their profile photos for ad creative** (AI 8). It is automated profiling of images and breaks LinkedIn's terms (v2 6.4).
- **An AI video avatar on the website** (AI 10). The deck flags the risk itself. The EU AI Act's disclosure duty applies (v2 6.4).
- **Person-level website visit tracking** (AI 6). Company level only, as the deck itself says.
- **LinkedIn automation of any kind** (LG 26 lists Linked Helper). Decision 18.
- **Automatic Pipedrive writes for replies, meetings and opt-outs** (GP 17). Decision 10 was declined, so every write is approved by a second person.
- **Automatic sending after a pilot passes.** Decision 3 decides, play by play, in late February.
- **Open and click tracking as signals** (AI 6). Opens are meaningless under Apple Mail Privacy Protection, and tracking lowers replies (v2 R6).
- **Unverified numbers in templates** (LG 25's "15%" and "9 out of 10"). `brand_check.py` already blocks them.

---

## 7. How the work runs
- **One pull request per build,** in the order of section 3, each with its tests. CI runs ruff, pytest, the migration dry run, the frontend build and the visual check, as it does today. Nothing deploys until you merge.
- **Safe by default.** New lanes ship switched on only where they read data we hold. The monthly champion re-check ships switched off until you set its cap.
- **Reversible.** Each migration only adds columns or tables. Removing a build means dropping its screen and leaving the data.
- **Guide and docs.** `docs/product/how-it-works.md` and the in-app Guide get one short section per build.

---

## 8. What I need from you before "go"
1. **Scope.** Batch 1 as listed (builds 1–6), or a subset?
2. **Offer names.** May `offers.yaml` use the Growth Playbook's names and triggers word for word (table in build 1), with prices "to be set" until Decision 14? Who signs off the wording?
3. **Champion re-checks (build 5).** May the platform use Apollo subscription credits for a monthly look-up of about 30–60 past champions?
   - **Cost:** 1 credit per match, 0 when nothing is found, so at most about 60 credits a month. I suggest a cap of 100 credits a month (9.2).
   - **Alternatives:**
     - lemlist's job-change watch list, at 100 credits per move found;
     - only the Clay flags and sellers' own exports.
   - **Counsel:** add one line to the counsel brief. Keeping track of where former contacts work needs a legitimate-interest assessment and an Art. 14 notice. The re-check ships switched off until both are settled.
4. **Where do AI Banking Report form leads land today?** Website form tool, Pipedrive (Webform MQL), or the lead database? This decides how REL-01 is read in Batch 2. Not needed for Batch 1.
5. **Pilot gate.** Keep v2's thresholds as the defaults on the pilot board, with card 8 judged on meetings held?
6. **Research log.** Keep conversations in the platform, with an optional approved note to Pipedrive? The alternative is Pipedrive notes only, which under Decision 10 means an approval per note.

---

## 9. Research notes and sources
Researched on 5 Dec 2026 from public pages, mostly vendor documentation and regulators. The paid search tools were out of credit, so nothing was charged; about 20 ordinary web searches were used. Dates are each page's own date where it gives one. Where a point could not be confirmed, it says so.

### 9.1 Pipedrive (builds 4 and 6)
- **The platform is already on the current API.**
  - It reads deals through API v2 and takes stage moves from a v2 deal webhook (`crm/pipedrive.py`). The v2 payload carries a `previous` block, which is how `deal_stage_transitions` is filled.
  - The v1 deal endpoints have been out of support since 1 Aug 2026 and can be removed without notice. The platform does not use them for deals.
- **The remaining v1 calls** are the deal flow, deal and organisation fields, users, notes and webhooks. Per-deal history comes only from v1 `GET /deals/{id}/flow`, one deal at a time; no v2 equivalent was found.
  - None of these was found on the out-of-support list. **Small check during build 6:** confirm this again.
- **Pipedrive has built-in source fields on deals and leads** (since 20 May 2024):
  - `origin` is set by Pipedrive, with values such as Web forms, Import, API and Campaigns;
  - `channel` can be written.

  For the board's "required Source field" (step 2), the built-in `channel` may serve instead of a custom field. The platform already falls back to the built-in origin.
- **Rate limits:** a daily budget of 30,000 × plan multiplier × seats. A v1 list call costs 20 tokens, a single read 2. Our hourly sync is far inside this.
- Sources: [v2 migration guide](https://pipedrive.readme.io/docs/pipedrive-api-v2-migration-guide); [v1 out of support](https://developers.pipedrive.com/changelog/post/deprecated-apiv1-endpoints-become-out-of-support); [webhooks v2](https://pipedrive.readme.io/docs/guide-for-webhooks-v2); [source fields](https://developers.pipedrive.com/changelog/post/introducing-4-new-fields-for-codeleadscode-and-codedealscode); [rate limits](https://pipedrive.readme.io/docs/core-api-concepts-rate-limiting).

### 9.2 Champion moved without scraping (build 5)
- **Apollo people match** (`POST /api/v1/people/match`, docs dated 1 Dec 2026):
  - It matches on email, LinkedIn URL, or name plus company domain.
  - It returns the current organisation and an `employment_history` with a `current` flag.
  - It costs 1 credit when it returns the person, 0 when no match, and 8 more only if a mobile number is asked for. We never ask.
  - Paid plans allow 1,000 calls a minute, so credits are the only limit.
  - Apollo's job-change alerts in the app have no API.
- **lemlist's "Contact changed jobs" watch list:**
  - It checks daily and costs 100 credits per move found.
  - It is readable with `GET /watchlist/signals?type=jobChange`.
  - It can only be created in lemlist's own screens.
  - lemlist does not say where the data comes from.
  - It is more expensive per move than Apollo for our 30–60 people.
- **LinkedIn's User Agreement** (§8.2, effective 3 Nov 2025) bans scraping and unauthorised automation. This confirms Decision 18.
- **Tracking where former contacts now work is processing personal data:** it needs a legitimate-interest assessment and an Art. 14 notice (our assessment, for counsel).
- Sources: [Apollo enrichment](https://docs.apollo.io/reference/people-enrichment); [Apollo limits](https://docs.apollo.io/reference/rate-limits); [lemlist job-change watch list](https://help.lemlist.com/en/articles/14076077-how-to-create-a-job-change-watchlist-in-signals); [lemlist signals API](https://developer.lemlist.com/api-reference/endpoints/watch-list/get-signals.md); [LinkedIn User Agreement](https://www.linkedin.com/legal/user-agreement).

### 9.3 lemlist replies (Batch 2, the reply sorter)
- **Webhook events:**
  - `emailsReplied`, `emailsInterested` and `emailsNotInterested`;
  - the LinkedIn equivalents;
  - `manual…` and `api…` interested events;
  - an `isFirst` filter.
- **lemlist can let AI mark a reply interested or not, per campaign.** No label or score reaches the API. It could not be confirmed which webhook such a mark fires, so test it.
- **Out-of-office detection** reschedules the next step inside lemlist, but sends no event through the API.
- **lemlist's own developer guide** suggests running your own model on the first reply and marking interest through the API.
- Sources: [webhooks](https://developer.lemlist.com/api-reference/endpoints/webhooks/add-webhook.md); [AI interested marking](https://help.lemlist.com/en/articles/4452776-mark-leads-as-interested-or-not); [out of office](https://help.lemlist.com/en/articles/13702727-out-of-office-detection); [guide](https://developer.lemlist.com/guides/send-slack-notification-upon-lead-positive-reply.md).

### 9.4 Visibility in AI search (Batch 3)
- **Answers vary almost every time.** In 2,961 runs, the same list of brands came back under 1% of the time (SparkToro and Gumshoe, Jan 2026; not peer-reviewed). So measure how often we are named across repeated runs, not our rank.
- **The question set:**
  - keep it fixed and versioned;
  - cover persona × market × language;
  - keep it free of our own name;
  - log the model and the date, because models change.
- **The academic reference** is the GEO paper (Aggarwal et al., KDD 2024).
- **Cost per question:**
  - **Claude with web search:** $10 per 1,000 searches plus tokens; with Haiku, about $0.02–0.05. Citations always come back.
  - **Perplexity's Agent API:** $2.50 per 1,000 searches plus tokens. Its older Sonar endpoint ended on 27 Sep 2026.
  - **OpenAI with web search:** about $0.01–0.03.
- **API answers differ from what a person sees in the consumer apps,** which add memory and location.
- Sources: [SEJ on SparkToro](https://www.searchenginejournal.com/ai-recommendations-change-nearly-every-query-sparktoro/566242); [GEO paper](https://arxiv.org/abs/2311.09735); [Claude web search](https://platform.claude.com/docs/en/agents-and-tools/tool-use/web-search-tool); [Perplexity pricing](https://docs.perplexity.ai/docs/getting-started/pricing.md); [OpenAI pricing](https://developers.openai.com/api/docs/pricing).

### 9.5 Job titles to committee roles (build 2)
- **Apollo's seniority values:** owner, founder, c_suite, partner, vp, head, director, manager, senior, entry and intern. LinkedIn publishes seniority and job-function tables, including Purchasing, Legal, IT, Engineering and QA.
- **Rules against models:**
  - A plain regular-expression baseline reached about 50% on experience level.
  - On résumé seniority, a simple statistical model reached 81%, zero-shot GPT-4 79% and a fine-tuned model 91%.
  - Practitioners combine keyword rules with a model for the rest.

  Hence the plan in build 2: rules first, a labelled test set, and a model only for what the rules miss.
- **Local title patterns** come from the researcher's knowledge. Check them against ESCO's multilingual occupation labels before relying on them. Match parts of words, to catch German compounds (*Einkaufsleiter*) and Polish endings (*dyrektora*):
  - **DE:** Leiter, Bereichsleiter, Abteilungsleiter, Geschäftsführer, Vorstand, Prokurist, Einkauf, Einkäufer, Beschaffung, Lieferantenmanagement, Auslagerungsmanagement, Informationssicherheit, Datenschutzbeauftragter, Compliance, Syndikus, Revision;
  - **SV:** IT-chef, avdelningschef, VD, inköp, upphandling, informationssäkerhet, dataskyddsombud;
  - **NO:** IT-sjef, daglig leder, innkjøp, informasjonssikkerhet, personvernombud;
  - **DA:** indkøb, informationssikkerhed;
  - **FI:** tietohallintojohtaja, IT-päällikkö, hankinta, tietoturva, tietosuojavastaava, toimitusjohtaja;
  - **PL:** Dyrektor, Kierownik, Prezes, Członek Zarządu, Zakupy, Dział Zakupów, Kupiec, Bezpieczeństwo informacji, Inspektor Ochrony Danych, Radca prawny.
- At banks, outsourcing and third-party-risk roles count as gatekeepers, because DORA makes them part of every supplier decision.
- Sources: [Apollo people search](https://docs.apollo.io/reference/people-api-search); [LinkedIn seniority codes](https://learn.microsoft.com/en-us/linkedin/shared/references/reference-tables/seniority-codes); [LinkedIn job functions](https://learn.microsoft.com/en-us/linkedin/shared/references/reference-tables/job-function-codes); [arXiv 2509.09229](https://arxiv.org/pdf/2509.09229); [ESCO](https://esco.ec.europa.eu).

### 9.6 Recording calls with an AI note-taker (Batch 2, the meeting kit)
- **Spain's AEPD (20 Apr 2026)** is the clearest regulator guidance found:
  - tell everyone before the session;
  - keep a visible or audible sign while recording;
  - "joining means you agree" is not consent, so ask each session;
  - say how long audio and transcripts are kept;
  - check the vendor: a vendor that trains on our recordings becomes a controller in its own right.
- **Poland's UODO** requires an Art. 13 notice whatever the lawful basis. This comes from a secondary summary.
- **No dedicated guidance was found** from the ICO, CNIL or EDPB.
- **The workable approach** (assessment, for counsel): legitimate interest with an assessment, advance notice and an easy "no"; consent where local law asks for it.
- **The EU AI Act** has applied its transparency duties since 2 Aug 2026. Emotion recognition at work is banned (Art. 5), so nothing here analyses emotions.
- Sources: [AEPD](https://www.aepd.es/en/press-and-communication/blog/ai-voice-transcription-ii-accountability-rights-and-transparency); [Covington summary](https://www.insideprivacy.com/artificial-intelligence/spains-supervisory-authority-issues-new-guidance-on-ai%E2%80%91based-voice-transcription/); [Morgan Lewis on Art. 50](https://www.morganlewis.com/ru/blogs/sourcingatmorganlewis/2026/08/eu-ai-acts-transparency-rules-what-went-into-effect-on-2-august).

### 9.7 Funnel rates from few deals (build 6)
- **The standard method is the beta-binomial blend:**
  - a stage's rate = (our successes + a) ÷ (our trials + a + b);
  - a and b come from the prior;
  - this is a weighted average, with weight trials ÷ (trials + a + b) on our own data.
- **Turning a benchmark range into a and b:**
  - take the midpoint m;
  - read the range as a 90% interval, so the spread sd ≈ (high − low) ÷ 3.29;
  - n₀ = m(1 − m) ÷ sd² − 1, a = m·n₀, b = (1 − m)·n₀.

  For a 12–30% benchmark this gives about 52 pseudo-deals. That is too strong for figures from other firms, so cap n₀ at 10–20.
- **Show our raw rate and the blended rate side by side.** Ranges come from Beta quantiles, and the end-to-end range multiplies draws across stages.
- The Forecast's `prior_strength` already works this way.
- References: Gelman et al., *Bayesian Data Analysis*, 3rd ed., chapters 2 and 5 ([free PDF](https://sites.stat.columbia.edu/gelman/book/)); Brown, Cai and DasGupta (2001), "Interval Estimation for a Binomial Proportion", *Statistical Science* 16(2), on why Wilson or Jeffreys intervals beat the simple one at small samples. The Forecast already uses Wilson.

### 9.8 Internal sources
- The four decks in Google Drive, read on 5 Dec 2026.
- `docs/plans/signal-to-sequence-plan-v2-2026-12-04.md`, sections 5–8.
- The decision board (Claude Doc, 5 Dec 2026): decisions 1–19, the research steps and the timeline.
- The platform's code and rule files: `backend/rules/sales_plays.yaml`, `service_fit.yaml`, `signal_rules.yaml`, `brand_claims.yaml`; `backend/src/ri/icp.py`, `api/profiles.py`, `signals/moves.py`, `campaign_results.py`, `forecast/outlook.py`, `crm/pipedrive.py`, `approvals.py`.
