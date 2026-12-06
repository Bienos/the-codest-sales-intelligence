# From buying signal to a ready sequence: research and action plan

> **Update, 4 Dec 2026:** `docs/plans/signal-to-sequence-plan-v2-2026-12-04.md` extends this plan. It adds more independent evidence, relationship checks and tracking, automation, what to add, optimise or remove to win more deals, and how the three new decks apply. Where the two differ, v2 applies.

Written 4 Dec 2026, **for approval. Nothing in the app was changed.** It builds on `docs/research/buying-signals-expansion.md`, `docs/research/buying-signals-research-2026-11-29.md` and `docs/research/buying-signal-map-2026-11-30.md`, which cover *which* signals to detect. This document covers what happens *after* a signal fires: matching it to the ICP and the right person, writing the sequence, choosing the channel, getting it approved and learning from the result.

"Judgement" marks a claim with no source behind it. "V" marks a source from a vendor that sells into this market. The evidence base for signal-based outbound is much weaker than its marketing (section 3), so the plan measures lift instead of assuming it.

---

## 1. Summary

**The ask:** keep looking for buying signals all the time, match each one to our ICPs, and have sequences ready.

**Where we are.** Detecting signals is the strong part of the platform. Turning them into outreach is still manual, sends email only, and is not reaching the right people:

- 1,379 people have been contacted across the 10 running lemlist campaigns. 13 replied (0.9%). None was marked interested and no meeting was booked. 25 people unsubscribed, which is more than replied.
- The campaigns are built by region and role, with the same copy for everyone. They are not triggered by signals. The one signal campaign ("Tier 1 Signals | Dec 2026") started on 1 Dec and is too new to judge.
- One campaign is bouncing at 12.5%. Email campaigns are also running in DACH and Poland, where our own rules file says cold email needs prior consent.

**Recommendation.** Build a **Signal-to-Sequence engine** inside the platform and use lemlist only to send:

- When a core signal is verified, the engine checks the company against the ICP and picks the play.
- It chooses one or two people, writes the sequence from the quoted evidence, and picks the channel the country allows.
- It puts the result in a daily **Ready to send** queue for the account owner. Approved leads go into standing ("evergreen") lemlist campaigns, one per play and market.
- Every lead is tagged with the signal that triggered it, and part of the matched companies are held back as a control. That tells us which signals actually lead to meetings and deals.

**What not to buy.** Do not buy an end-to-end platform (Clay, Unify, Common Room, Warmly) or an AI SDR (11x, Artisan):

- Their strength is website-visitor and product-usage intent, which an outsourcing firm does not have.
- None covers tenders, competitor-client displacement or per-country consent.
- Our platform already does more on all three.

**Timeline.** About 12 weeks in four phases (section 7). Phase 0 is a week of fixes to the current lemlist setup that should happen whatever is decided. **Six decisions need your approval** (section 8).

---

## 2. Where we are today

### 2.1 What the platform already does (strong)

| Step | Status | Where |
|---|---|---|
| Detect signals continuously | Yes. Tenders, job ads, news, regulators, company sites, registries, competitor case studies and Exa search. 36+ active rules, each with a core/test/cut verdict. | `backend/rules/signal_rules.yaml`, `signal_verdicts.yaml`, `scheduler.py` |
| Evidence | Every finding quotes its page. A seller can check every point. | ADR 0004 |
| ICP | 5 segments, sectors, size rules, markets, and a first persona and titles per sector | `backend/src/ri/icp.py` |
| Score and tier accounts | Fit × timing, a bonus for several signal families, negative rules | `scoring.py`, `tiers.py` |
| Signal campaigns | A seller picks signals. The platform builds the audience, a hook from the company's own evidence, a brand-checked sequence and a manager approval, then pushes to lemlist without launching. | `outbound/signal_campaigns.py` |
| Per-company sequence writer | A 3-email draft from verified facts, brand-reviewed, with up to two rewrites | `outbound/writer.py`, `brand_check.py` |
| Country email rules | Checked when a push is requested and again just before it | `outbound/email_rules.py`, `rules/email_rules.yaml` |
| Outcomes per signal | Signal → contacted → replied → Pipedrive deal → won, per rule | `signal_outcomes.py` |

### 2.2 What is missing (the gap this plan closes)

1. **A person starts every campaign.** Nothing runs when a signal fires, so the platform only acts as often as a seller opens the Campaigns page.
2. **One angle per rule.** `ANGLES` in `signal_campaigns.py` is a single sentence per signal. It does not change with the segment (a payments fintech and a SaaS company read "funding" differently) or with the person (CTO or Head of Procurement).
3. **The persona is matched by title regex** (`TITLE_PRIORITY`), and only for nine rules. The ICP map's persona per sector (`icp.py`) is not used when choosing who to write to.
4. **Email only.** DACH, Poland, Austria and Denmark need consent for cold email, so most of our main markets get no outreach through the platform. The lemlist account has no LinkedIn or call steps at all.
5. **Each push creates a new lemlist campaign and leaves it unlaunched.** That works for occasional batches but not for a steady flow of 5 to 20 new accounts a day.
6. **No control group.** `signal_outcomes.py` shows what followed a signal, but says itself that "afterwards is not because of". Without a held-back group we cannot tell whether signal outreach beats static lists.
7. **People signals are thin.** New leaders (MAN-01) and known contacts in new roles (REL-03) exist. Former champions from Pipedrive changing jobs are not tracked, and practitioners rank that among the strongest triggers (section 4).

### 2.3 What the live lemlist account shows (read 4 Dec 2026, all-time figures)

| Campaign group | People | Replies | Reply rate | Unsubscribed | Notes |
|---|---|---|---|---|---|
| Procurement (Global, UK, DACH, Nordics, PL) | 675 | 11 | 1.6% | 16 | Nordics best: 4 replies from 68 people. Global Procurement bounced 35 of 281 (12.5%). |
| Engineering Leadership (UK, DACH, Nordics, PL) | 596 | 1 | 0.2% | 9 | 0 replies in UK, DACH and Nordics |
| Tier 1 Signals (Dec 2026) | 108 | 1 | 0.9% | 0 | Started 1 Dec; only step 1 has been sent |
| **Total running** | **1,379** | **13** | **0.9%** | **25** | 0 interested, 0 meetings booked, 0 LinkedIn steps |

"Replies" can include auto-replies, so true positive replies are 13 or fewer. Our evidence research's cold-email benchmarks run from 0.45% (Belkins, all emails as denominator) to 3–4.5% average (Instantly, Hunter). We are at the bottom of that range, with more unsubscribes than replies. Two things stand out:

- **Procurement replies about 8× as often as engineering leadership.** This matches Gong's finding that C-level replies about 30% less than non-executives (section 3). It also suggests our offer reads as a supplier qualification, not as help with an engineering problem. Judgement.
- **There are two compliance and deliverability problems to fix this week (Phase 0):**
  - The 12.5% bounce rate. The safe norm is under 2%.
  - DACH and Poland email campaigns that our own `email_rules.yaml` says need prior consent: UWG §7 in Germany, and art. 398 of Poland's electronic communications law (PKE). UKE (the Polish regulator) and UOKiK also say you may not even contact someone to ask for consent.

---

## 3. What the evidence says (short version)

The full reports are summarised here. Sources are linked in section 9.

**Strong evidence (large samples, regulators, courts):**
- **Fewer recipients and fewer contacts per company work better.** Hunter 2026, 31M emails (V):
  - Writing to 1–2 people per company gets a 5.1% reply rate, against 3.5% for 3 or more.
  - 3 messages get 6.8%, against 3.3% for 1. Replies drop after the 3rd follow-up while unsubscribes rise.
  - With no open tracking the reply rate is 7.4%, against 4.4% with tracking.
  - Emails a person edited get 5.2%, against 4.4% for fully automated ones.
  - Campaigns of 50 or fewer recipients get 5.8%, against 2.1% for 1,000+. "Lack of relevance" is the main reason decision-makers do not reply (71%).
- **Short emails that do not pitch.** Gong, 28M emails (V):
  - 50–100 words works best.
  - Pitching cuts replies by up to 57%.
  - An interest CTA ("worth a look?") books more meetings in cold outreach than asking for a time.
  - C-level replies about 30% less than other roles.
- **The third email matters.** Belkins, 7.5M emails and 46k calls (V):
  - Step 3 produced 35.6% of the meetings that came from email.
  - Calls reach 18.6% of prospects, against 5% for LinkedIn and 0.45% for email.
  - Calls made up a third of all meetings.
- **Buyers decide early.** 6sense, about 4,000 buyers (V): first contact comes about 61% of the way through the purchase, and 94–95% of winners were on the day-one shortlist. Being early, which is what a signal buys us, matters more than a clever message.
- **The mailbox providers' rules.**
  - Gmail: spam complaints under 0.1%, never 0.3%, with stricter enforcement since Nov 2025.
  - Outlook.com: SPF, DKIM and DMARC have been required for bulk senders since 5 May 2025.
- **The law.** Per country, see section 6.4. GDPR enrichment fines, including Kaspr (€240k, CNIL, Dec 2024) and Informa D&B in Spain, came down to Art. 14 notice and retention.
- **What drives outsourcing.** Deloitte Global Outsourcing Survey 2024 (500+ executives): **access to talent** is the number-one reason to outsource. That supports our capacity signals (hiring clusters, roles open 60+ days, contract roles) as the triggers best backed by evidence.

**Weak or hype (do not plan on these numbers):**
- "Signal-based outbound gets 6–20% replies, 3–10× cold." Vendor-only, with no sample size. Unify, a vendor, admits the audience is self-selected.
- "Timeline hooks 10% vs problem hooks 4.4%." No sample or method.
- "New executives spend 70% of their budget in their first 100 days." No primary source. Deloitte calls the 90-day window a myth and suggests about 6 months.
- "Stacked signals convert 5–10×." Illustrative numbers only.
- "AI SDRs replace SDRs." TechCrunch reported claims of 70–80% churn at 11x, and a SaaStr poll found 83% of users got nothing from them.

**What this means for us:**
1. Signal lift is a hypothesis. **Build the control group into the engine from day one.**
2. **Quality beats volume.** Use 1–2 people per company, 3–4 short steps, no open tracking, a person approves every draft, and send small daily batches.
3. **Channel choice is decided by the law as much as by performance.** In our markets phone and LinkedIn are core channels, not extras.

---

## 4. Who else does this, and where we can do better

The market consolidated sharply in 2026:
- Trigify went to HubSpot and was shut down on 22 Oct.
- Persana went to Rox.
- Pocus went to Apollo.
- Keyplay went to Inflection.
- Common Room went to Zoom.
- Salesloft merged with Clari.

The full loop (signal → ICP → contacts → copy → sequencer) is now a standard feature in Clay, Apollo, lemlist and Unify.

| Option | What it is good at | Why it does not fit us as the core |
|---|---|---|
| **Clay** (agent, Sequencer, custom signals) | The most flexible builder; GTM engineers like it | We would rebuild what the platform already does in a tool billed by credits. Steep learning curve. No EU data-residency statement found. |
| **lemlist Signal Agents + lemAgent** | Native loop with manual-review mode, LinkedIn and calls, EU hosting (OVH, France). **External signals API**: we can push our own signals into it. | Its own signals are generic (hiring, funding, job change). AI variables only work for person-level signals. Credits per signal. It cannot see our evidence, tenders or consent rules. |
| **Apollo** (agents with Slack approval, Pocus) | Approval in Slack, learns from past outbound | Its data on EU contacts draws complaints; its signals are built for SaaS. Keep it as a contact source only. |
| **Unify, Warmly, Common Room** | Website and product-usage intent | We have neither. Person-level website identification mostly fails outside the US. |
| **UserGems, Champify** (job changes) | Tracking former champions | $15–40k a year. We can build it from Pipedrive contacts (Phase 2). |
| **6sense, Demandbase, Bombora** | Topic intent | Too coarse for staff augmentation, with accuracy complaints outside North America. A Bombora watch list in lemlist is already sitting at "insufficient credits". Leave it off. |
| **11x, Artisan** (AI SDRs) | Volume | Churn and brand risk (section 3). Autonomous sending is the opposite of what works in enterprise. |
| **Feeds: Sumble, PredictLeads, Exa Websets Monitors** | Raw job and technology data | Worth buying **only if** Phase 3 shows our coverage is the bottleneck (today about a tenth of target accounts had a finding in 90 days). |

**Where the market is empty and we can lead (judgement, supported by the survey):**
1. **Signals backed by quotes.** No vendor reviewed uses a quoted, dated finding as its basic unit. Our copy can open with a fact the buyer can check.
2. **Procurement signals.** Pre-tender notices, contract end dates and awards across TED, the UK, Poland and the German national notices. Only Stotles does this, and only for UK public buyers.
3. **Channel choice by country and consent.** None of the products reviewed chooses email, LinkedIn, phone or a partner by country.
4. **Displacing a competitor at its clients.** Tools sell software-install displacement. Case studies from services rivals, crossed with a trigger, are ours alone (we never name the rival to the client).
5. **Learning per signal, through to a Pipedrive deal**, over cycles of 6–10 months (Gartner reports an average of 8.2 months for IT services sourcing). No vendor reviewed links a deal back to the signal rule that started it.

**Architecture decision (recommended):**
- **In-house:** detection, evidence, ICP and play matching, persona choice, the consent and channel router, approval and learning.
- **lemlist:** sending, LinkedIn steps, call tasks and reply capture.
- **Apollo:** filling contact gaps, plus an EU-strong provider (Cognism or Leadfeeder) only if the data shows Apollo's DACH/Nordic coverage is the problem.

---

## 5. Target design: the Signal-to-Sequence engine

```
verified core signal ─▶ 1 FIT GATE ─▶ 2 PLAY MATCH ─▶ 3 PEOPLE ─▶ 4 CHANNEL ROUTER ─▶ 5 DRAFT ─▶ 6 READY QUEUE ─▶ 7 PUSH ─▶ 8 LEARN
   (already instant)     ICP, size,     signal ×        1–2 by       country law ×        evidence,     owner approves   evergreen      tag, holdout,
                         market, NEG,   segment ×       persona      consent ×            ≤90 words,    / edits /        lemlist        reply → deal,
                         open deal,     persona →                    channel              brand check   rejects + why    campaign       reweight
                         cooldown       play card
```

### 5.1 Fit gate (runs as soon as a signal is verified; free)
An account goes forward only if all of these hold:
- Its ICP segment is `fs`, `software` or `commerce`. `banks` goes to the strategic lane: a seller task, never an automatic sequence. `specialist` stays research-only, as `icp.py` already says.
- It meets the size rule and is in one of our markets.
- It has no active NEG rule (pending acquisition, hiring freeze, and so on).
- It has no open Pipedrive deal.
- It is not owned by another seller. If it is, the item goes to that owner's queue instead.
- It has not been contacted in the last 90 days, or has opted out.
- The signal's verdict is `core`. `test` signals go to the queue labelled "manual only" and never into automatic plays.

### 5.2 Play cards (the matrix of signal × segment × persona)
Expand `rules/sales_plays.yaml` from 10 plays into **play cards** that sales leadership edits. Each card holds:
- **Triggers:** rules, plus an optional *stack*. Example: A3, the rescue pattern, is PRG-16 + CAP-02.
- **Segments**, with one angle sentence per segment. This replaces the single `ANGLES` entry.
- **Persona order:** taken from `icp.py`'s sector persona and titles first, then the rule's `buyer_roles`.
- **Proof:** only approved proof assets, as `brand_claims.yaml` already enforces.
- **CTA:** an interest question.
- **Channel order per country group** (5.4).
- **Window:** how fast to act, and when the card expires. Event signals go within 72 hours; MAN-01 is good for 30 to 180 days.
- **Holdout share.**

Start with **6 cards** that cover most core signals:

| # | Card | Triggers | First persona | Why first |
|---|---|---|---|---|
| 1 | Hiring is the bottleneck | CAP-01, CAP-03, CAP-04 (stack: 2+) | VP Eng / Head of Engineering | Best-supported trigger: access to talent is the top reason to outsource (Deloitte 2024) |
| 2 | Contract roles on a named system | CAP-02, SRC-06 | Engineering / Delivery Director, then procurement | The buyer has already decided to use outside capacity |
| 3 | New technology leader | MAN-01, REL-03 | The new leader by name | A person-level trigger with a known person |
| 4 | Platform chosen or programme dated | SRC-05, PRG-01/03/04/08/11, COM-05 | Programme / Platform owner | Integration work around the vendor's own scope |
| 5 | Pre-tender and supplier entry | SRC-07, SRC-01/02/03 | Procurement + technical sponsor | Procurement already gets the most replies (2.3) |
| 6 | Funding or a new market with a stated build | COM-01 (strength 2), COM-03, COM-04 | CTO / founder | Common, but weak alone: needs a second family before it auto-queues |

### 5.3 People
- Pick **at most 2 people** per company: the card's first persona, then the second one only on no reply, staggered by 7 days and on a different channel.
- Read existing contacts first: workbooks, Pipedrive, past lemlist leads.
- If no one fits the persona, run **one** capped Apollo search for the card's titles (subscription credits only, as today). If that finds no one, the queue item says so ("no Head of Payments found") and offers a LinkedIn task. Nothing is guessed.
- **Automatic lane: verified emails only.** Today's rule (25 Nov) also sends to unverified addresses, and the 12.5% bounce rate shows the risk. Unverified addresses stay allowed for manual campaigns.

### 5.4 Channel router (by country and consent)
A new `rules/channel_rules.yaml` sits next to `email_rules.yaml`. **Sales leadership and counsel sign it off before it is switched on.**

| Country group | Email (cold) | LinkedIn | Phone | Default sequence |
|---|---|---|---|---|
| UK (companies and LLPs), SE | Allowed with an opt-out | Allowed | UK: check TPS/CTPS | Email 1 → LinkedIn connect → Email 2 → call task (high fit) → Email 3 |
| DE, CH | Consent needed (DE). CH: "mass" advertising needs consent; arguably 1:1 emails do not count (counsel) | Flagged: the court treats inbox ads as electronic mail (C-102/20); counsel | DE: legal entities with presumed interest (C-528/25 now covers natural persons). CH: allowed unless the number is starred | Call task → LinkedIn (if counsel clears) → email only after consent or a reply |
| AT, PL, DK | Consent needed, B2B included | Flagged, as above | AT, PL: consent also needed | Warm routes only: intro, event, partner, content. Email or call only with recorded consent or an inbound message |
| NO, FI, NL | Unclear for employees at work addresses | Flagged | Mostly allowed | Held until counsel rules, like a missing country today |

Every first contact carries the **GDPR Art. 14 notice** in the local language (source of data, right to object). Opt-outs are suppressed **across all channels**.

### 5.5 Draft
Reuse `writer.py` and `brand_check.py`, with five changes:
- The input is the play card's angle for the segment and persona, plus the account's quoted facts.
- 3–4 steps over about 14 days.
- Under 90 words.
- Pattern: observation (the public fact) → implication (the likely engineering consequence) → interest question.
- Step 3 brings something new: an approved proof asset or a relevant insight.

Rules for every draft:
- Cite company-level public facts openly: tenders, press releases, job ads.
- Never cite tracking of a person.
- Never name a rival, its client relationship or its trouble (keep `NO_OUTREACH`).
- No open or click tracking.

### 5.6 Ready to send (the daily queue)
This is the heart of "sequences ready". A new page, plus one Slack digest a day if the webhook is set:
- **One card per company:** the signal with its quote and link, why it passed the fit gate, the play, the person(s) and why, the channel plan and why (country rule), and the draft.
- **Actions:** Approve / Edit and approve / Snooze / Reject with a reason (wrong company, bad timing, wrong person, poor copy, already in talks). Reasons feed the rule and play tuning, like "Was this useful?" today.
- **Limits:**
  - A daily cap per seller, default 15 cards, ordered by tier.
  - Cards expire when the play window ends. A stale signal is never sent.
- **Who approves (Decision 2):**
  - The **owner** approves leads into an **approved play template**.
  - A new or changed template still needs the second person, as the approval model does today.
  - The kill switch (`RI_OUTBOUND_ENABLED`) and the final checks at push time stay as they are.

### 5.7 Push to standing ("evergreen") lemlist campaigns (Decision 3)
- Build **one running campaign per play card and country group**, for example "SIG | Hiring bottleneck | UK+SE".
- An approved lead is added with its variables (`signalHook`, `signalAngle`, the step texts and the source rule). The step texts can be fully custom per lead through variables.
- **The difference from today:** adding a lead to a running campaign means lemlist sends it. **The person who approves in the queue is the one who launches it.** Today's "campaign created, never launched" rule is replaced by "lead approved, then sent".
- Per-inbox and per-domain caps and a bounce auto-pause run in the platform before every push:
  - At most about 30 new people per inbox per day.
  - Pause a campaign whose 7-day bounce rate goes above 2%, or at any spam complaint.
- **Alternative:** lemlist's external signals API into a Signal Agent in manual review. Not recommended as the main path. It costs credits per signal, adds a second review screen, and sits outside our consent checks. Keep it as a fallback if the API for adding leads to running campaigns falls short (verify in Phase 0).

### 5.8 Learn
- **Tag every lead** with its rule ID, play card, variant, persona and channel. Store them on `outbound_enrolments` and as lemlist custom variables.
- **Holdout (Decision 6):** 20% of companies that pass the fit gate get no signal play for 90 days. They stay in whatever static campaign they were in. Comparing meetings and Pipedrive opportunities between the two groups gives the only honest measure of lift.
- **Funnel per card and per rule:**
  - matched → approved → contacted → positive reply → meeting → Pipedrive opportunity (90/180 days) → won;
  - plus unsubscribes and bounces as guardrails.
- **Quarterly re-weighting** of rule strengths and card priorities from this table. That replaces opinion with outcomes, as `buying-signals-expansion.md` section 5 already asks.
- **Automatic demotion:** a card whose unsubscribes exceed its positive replies over 100 contacts goes back to manual-only and is flagged for a rewrite.
- **Positive replies** create a Pipedrive activity for the owner. A deal is never created automatically.

---

## 6. Risks and how the plan handles them

| Risk | Handling |
|---|---|
| Domain damage from always-on sending | Verified emails only, per-inbox caps, bounce auto-pause, no tracking pixels, a separate sending domain (check the current setup in Phase 0), small daily batches |
| Breaking country law | Channel router signed off by counsel; Art. 14 notice; suppression across channels; held-back countries stay held. **The current DACH/PL email campaigns are paused in Phase 0** until counsel confirms |
| AI copy that sounds generic or claims too much | Facts only from quoted evidence; brand check; a person approves every lead; edit rate tracked per card |
| Writing to the wrong company or at the wrong moment | Core-only automatic lane, NEG rules, cooldown, open-deal check, card windows, rejection reasons fed back |
| Sellers ignore the queue | Daily cap of 15, ordered by tier; Slack digest; cards expire; the weekly pipeline review reads queue age |
| Spending more on data | No new paid tools until Phase 3 shows coverage, not copy or channel, is the bottleneck |

---

## 7. Action plan

Effort assumes one engineer working with Claude Code, as in the recent releases. Each phase ends with a demo and a go/no-go from you.

### Phase 0: fix what is live now (week 1, mostly no code)
1. **Pause "Global | Procurement | Urgent Engineering Gaps"** (12.5% bounce). Remove unverified addresses and re-verify before resuming.
2. **Pause the email-only DACH and Poland campaigns** (Procurement and Engineering Leadership) until counsel confirms a lawful basis. Write down the decision.
3. Turn off open and click tracking on running campaigns. Check SPF, DKIM, DMARC and the sending domain for each sending inbox.
4. **Counsel review** of the draft `channel_rules.yaml`, covering DE, AT, CH, PL, DK, NO, FI, NL, LinkedIn messages, and the Art. 14 notice text.
5. Verify the lemlist API in our account:
   - adding a lead to a running campaign with custom variables;
   - LinkedIn and call steps (needs the Multichannel plan per seat);
   - per-campaign sending limits;
   - the external signals endpoint and its credit cost.
6. Record a **baseline**: the table in 2.3, plus meetings and opportunities from Pipedrive over the last 90 days.

**Exit:** bounce under 2% on everything running, no campaign running against our own country rules, and the API capabilities confirmed.

### Phase 1: the engine for UK and Sweden, email only (weeks 2–4)
1. A `play_cards` data model and the editor, with the 6 cards in 5.2. Sales leadership writes the angle per segment. Migration, tests and fixtures, as the CI gate requires.
2. A `signal_match` worker lane that runs when a core signal is verified: fit gate → card → people → draft → queue item. Each step is idempotent and records its reason when it stops.
3. The **Ready to send** page, the daily Slack digest, the approval actions with reasons, and expiry.
4. Evergreen campaigns: create one per card per country group once, push approved leads into it, keep the push-time re-checks, add inbox caps and bounce auto-pause.
5. Tags on every enrolment.

**Exit:** for two weeks, the UK and SE queue fills every day without a person starting it. Owners approve at least half the cards. Bounce stays under 2%.

### Phase 2: channels, people and the other markets (weeks 5–8)
1. The channel router from `channel_rules.yaml`, with LinkedIn and call steps and seller tasks in lemlist. DACH, CH and the Nordics switch on as counsel clears them, and only those.
2. The persona engine: sector personas from `icp.py` plus card order, a second person on no reply, and a capped Apollo search.
3. **Champion moves (REL-03+):** Pipedrive contacts at past clients and won deals who show up at a new ICP company. This builds the UserGems/Champify feature from our own data.
4. Art. 14 notice handling and suppression across channels.

**Exit:** every market has a lawful default sequence, and at least 30% of queue items include a LinkedIn or call step.

### Phase 3: measure and tune (weeks 9–12)
1. The holdout running, and the funnel page per card and per rule (extends `signal_outcomes.py`).
2. Automatic demotion of cards; first re-weighting of rule strengths.
3. Positive reply → owner activity in Pipedrive.
4. **Coverage review:** a match rate, meaning how many fit companies got a core signal in 30 days. Decide on paid feeds (Sumble, PredictLeads, Exa Monitors) only with this number in hand.

**Exit:** a first read on lift against the holdout. It will be directional at this volume, judgement. Targets to judge it by, all judgement anchored on the section 3 benchmarks:
- positive replies at 2% or more of people contacted;
- meetings at 0.5–1% of people contacted;
- unsubscribes below positive replies;
- bounces under 2%.

### Later (not in this plan)
- Stack alerts on Today (A2, A3 from the expansion doc).
- Partner routes (SRC-04, SP-08) as their own channel.
- Event-based plays (conference speaker lists, MAN-04).

---

## 8. Decisions needed from you

| # | Decision | Recommendation |
|---|---|---|
| 1 | Build the engine in-house and keep lemlist for sending. No Clay, Unify, AI SDR or intent-data purchase now. | **Yes** |
| 2 | Approval model: the account owner approves leads into a play template that is already approved. New or changed templates keep two-person approval. | **Yes.** Two-person approval on every lead will not keep up with a daily flow. |
| 3 | Evergreen lemlist campaigns: an approved lead is sent automatically. This replaces today's "never launched from the platform" rule. | **Yes**, with the kill switch, caps and bounce auto-pause |
| 4 | The automatic lane sends only to verified emails (manual campaigns keep today's rule) | **Yes** |
| 5 | Pause the email-only DACH and Poland campaigns and the 12.5%-bounce Global campaign now, and get counsel on `channel_rules.yaml` | **Yes, this week** |
| 6 | Hold back 20% of matched companies for 90 days as a control | **Yes.** It is the only way to know whether this works. |

When you approve, Phase 0 can start straight away. Phase 1 starts as a branch with the play-card model and the matching lane.

---

## 9. Sources

The two research reports behind this document were compiled on 4 Dec 2026. Each claim above traces to one of these. Vendor sources are marked V.

**Evidence on what works**
- Hunter, *State of Email Outreach 2026* (31M emails) and *2025* (11M emails; n=217 survey) (V): https://hunter.io/the-state-of-cold-email , https://hunter.io/the-state-of-cold-email-2025
- Gong Labs: cold email (28M emails), executive replies (1M+ sales cycles), CTA study (V): https://www.gong.io/resources/labs/does-cold-email-even-work-any-more-heres-what-the-data-says/ , https://www.gong.io/blog/do-execs-really-reply-to-cold-email-here-s-what-the-data-says , https://www.gong.io/blog/this-surprising-cold-email-cta-will-help-you-book-a-lot-more-meetings
- Belkins, response rates and follow-up/channel data (7.5M emails, 46k calls) (V): https://belkins.io/blog/cold-email-response-rates , https://belkins.io/blog/sales-follow-up-statistics.md
- Instantly *Cold Email Benchmark 2026* (V): https://instantly.ai/cold-email-benchmark-report-2026
- 6sense *Buyer Experience Report 2025* (~4,000 buyers) (V): https://6sense.com/report/buyer-experience/
- Gartner: personalisation regret (3 Jun 2025), buyers validating AI with reps (20 May 2026), rep-free preference (9 Mar 2026), IT services sourcing 8.2 months: https://www.gartner.com/en/newsroom/press-releases/2025-06-03-gartner-survey-reveals-personalization-can-triple-the-likelihood-of-customer-regret-at-key-journey-points , https://www.gartner.com/en/newsroom/press-releases/2026-05-20-gartner-survey-finds-sixty-nine-percent-of-b-two-b-buyers-turn-to-sales-reps-to-validate-ai-generated-insights , https://www.gartner.com/en/documents/5381263
- Forrester *State of Business Buying 2026*: https://www.forrester.com/blogs/state-of-business-buying-2026
- Deloitte *Global Outsourcing Survey 2024*: https://www.deloitte.com/global/en/issues/work/global-outsourcing-survey.html ; Deloitte on the first-90-days myth: https://www2.deloitte.com/us/en/insights/focus/executive-transitions/myth-first-90-days.html
- Unify on why signal cohorts don't prove causation (V): https://www.unifygtm.com/explore/signal-based-outreach-metrics

**Deliverability**
- Google sender guidelines FAQ: https://support.google.com/mail/answer/14229414
- Microsoft Outlook high-volume sender requirements (5 May 2025): https://techcommunity.microsoft.com/blog/microsoftdefenderforoffice365blog/strengthening-email-ecosystem-outlook%E2%80%99s-new-requirements-for-high%E2%80%90volume-senders/4399730

**Law (not legal advice; counsel to confirm)**
- ICO, B2B marketing: https://ico.org.uk/for-organisations/direct-marketing-and-privacy-and-electronic-communications/business-to-business-marketing/ ; DUAA 2025 PECR factsheet: https://www.gov.uk/government/publications/data-use-and-access-act-2025-factsheets/data-use-and-access-act-factsheet-pec-regulations
- Germany, CJEU C-528/25 on presumed consent for calls (secondary, 1 Dec 2026): https://www.rosepartner.de/blog/eugh-kippt-b2b-privileg-bei-werbeanrufen.html
- Austria §174 TKG: https://www.wko.at/internetrecht/e-mail-fax-telefonwerbung-telekommunikationsgesetz-detail
- Poland art. 398 PKE and UKE practice (secondary): https://www.prawo.pl/biznes/zgody-marketingowe-i-kontakty-handlowe-co-mowi-prawo-komunikacji-elektronicznej,530981.html
- Denmark (Forbrugerombudsmanden guidance): https://forbrugerombudsmanden.dk/media/46522/2016-guidance-unsolicited-communications-with-specific-customers.pdf
- CNIL, Kaspr fine (5 Dec 2024): https://www.cnil.fr/en/data-scraping-kaspr-fined-eu240000 ; CJEU C-654/23 Inteligo Media: https://www.reedsmith.com/our-insights/blogs/viewpoints/102luvt/ecj-rules-on-soft-opt-in-for-freemium-newsletters-no-separate-gdpr-legal-basis-r/

**Vendors and the market**
- lemlist Signal Agents and the external signals API: https://help.lemlist.com/en/articles/14321798-signal-agents-overview , https://developer.lemlist.com/api-reference/endpoints/watch-list/push-external-signals , pricing https://www.lemlist.com/pricing , GDPR/hosting https://help.lemlist.com/en/articles/10213761-stay-gdpr-compliant-with-lemlist
- Clay, Sculpt 2026 recap and pricing change: https://www.clay.com/blog/sculpt-2026-recap , https://www.clay.com/blog/introducing-clays-new-pricing
- Apollo agents with Slack approval and the Pocus acquisition: https://www.apollo.io/magazine/apollo-launches-agents , https://www.apollo.io/newsroom/announcements/apollo-acquires-pocus-to-advance-its-vision-for-an-ai-native-gtm-operating-system
- Consolidation: HubSpot/Trigify https://cxfoundation.com/news/hubspot-acquires-trigify ; Rox/Persana https://www.rox.com/articles/persana-ai-joins-forces-with-rox ; Zoom/Common Room https://www.zoom.com/en/blog/zoom-to-acquire-common-room/ ; Inflection/Keyplay https://www.geekwire.com/2026/seattle-startups-combine-inflection-io-acquires-keyplay-reuniting-longtime-entrepreneurs/
- AI SDR reporting: TechCrunch on 11x (24 Mar 2025) https://techcrunch.com/2025/03/24/a16z-and-benchmark-backed-11x-has-been-claiming-customers-it-doesnt-have ; SaaStr poll https://www.saastr.com/83-percent-of-you-havent-gotten-ai-sdrs-to-work-yet
- Website identification limits outside the US: https://www.leadfeeder.com/blog/website-visitor-identification/company-level-vs-person-level-identification/
- Procurement intent (UK only): https://stotles.com/stotles-ai
- Practitioner playbooks for dev and outsourcing sellers: https://www.lemlist.com/blog/how-to-sell-web-and-app-dev-services , https://www.outsourceaccelerator.com/articles/hiring-signals-ready-to-outsource/ , https://amplemarket.com/skills/competitor-displacement-targeting

**Could not be verified:** official list prices for most vendors (third-party figures only), whether lemlist charges per external signal (0 or 1 credit), Polish B2B consent law from the primary text (secondary sources only), and any per-signal reply benchmark specific to IT services (none exists publicly; we will produce our own in Phase 3).
