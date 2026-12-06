# Signal to sequence, v2: stronger evidence, relationship tracking, automation, conversion levers and your three new decks

Written 4 Dec 2026, **for approval. Nothing in the app or in lemlist was changed.**

This extends v1, `docs/plans/signal-to-sequence-plan-2026-12-04.md`. Everything in v1 stands unless this document changes it. Section 1 lists the changes.

**How this was researched (4 Dec 2026):**
- Four research rounds: independent evidence, relationship tracking, automation and operations, and conversion levers across the whole funnel.
- A read-only check of the live lemlist account: rules of engagement, webhooks, mailboxes, warm-up and campaign statistics.
- The platform's code and rule files.
- Your four decks in Google Drive.

Paid search tools were out of credit, so everything comes from public pages. Some Gartner and Edelman figures come from press releases or named secondary coverage, and are marked as such where it matters.

**Labels:**
- **[PR]** peer-reviewed or academic study
- **[IND]** independent analyst or research firm
- **[CONS]** consultancy survey (the firm sells services in this area)
- **[V]** vendor or vendor-sponsored data: directional only
- **[LAW]** law, regulator or court; **[policy]** a platform's own terms
- **(J)** or "judgement": our recommendation, with no direct source

**Contents:**
1. Summary
2. What the more independent evidence adds
3. "Have we met?" Checking and tracking every relationship before we write
4. How to automate the whole loop
5. What to add, optimise and remove to win more deals
6. Your three new decks: what to adopt, adjust and drop
7. What changes in the v1 design
8. Updated action plan
9. Decisions needed from you
10. Sources (new in v2)

---

## 1. Summary

**What you asked this round:**
- more proof, from more independent sources, and what else to take into account;
- how to check whether we already know someone, and how to track and connect it;
- how to automate the loop, and what to add, optimise or remove to convert more;
- how your three new decks apply.

### 1.1 The short answers
1. **Proof (section 2).**
   - **No peer-reviewed study shows that trigger-based cold outreach beats untriggered outreach.** The case rests on vendor data, plus strong independent evidence for its parts: people moving between firms, new leaders, relevance, short sequences and fast answers. So the control group stays, and a firm answer will take more than a year.
   - **The strongest independent evidence is about our buyers.**
     - In Europe, AI capability is now the first criterion for choosing an IT-services provider (IDC).
     - 72% of German clients are satisfied with their current providers, yet 43% will increase nearshore delivery (Whitelane).
     - Procurement is a decision-maker in 53% of purchases (Forrester).
   - **Buyers mostly choose from a list they had before talking to anyone.** So the plan now runs **two tracks**:
     - signal plays for the minority who are in market now;
     - always-on content, so that everyone else knows us before they start looking.
2. **"Have we met?" (section 3).**
   - **The data is there, but most of it is not checked.** The platform already holds most of what it needs (Pipedrive, Gmail headers, lemlist, meetings), but checks only a few things before a send. Nine gaps can each cause a bad send today, starting with putting someone in two sequences at once.
   - **The fix:**
     - one touch ledger across every source;
     - a relationship-strength score;
     - an 11-step verdict, run when a card enters the queue and again at send time;
     - caps and cooldowns.
   - **LinkedIn connections** come only from sellers' own opt-in exports and lemlist's network check. No scraping.
   - **Tracking:** every touch carries its lineage to the deal, and every deal gets a "Source".
   - **Staff mailboxes:** reading colleagues' mailbox headers needs written staff notice first (2 weeks in Poland), and a data protection impact assessment.
3. **Automation (section 4).**
   - **Automate the plumbing now:** detection, checks, drafts, reply routing and logging to Pipedrive.
   - **Graduate plays one at a time.** A play sends automatically only after its manual pilot passes the gate (section 8). The plan stops at "gated at scale" (L2). With no meetings yet, nothing should send without a person for at least two quarters.
   - **The platform takes over the safety rules lemlist sets too loosely:** pause rules, address checks, and one planned test a month.
4. **Add, optimise, remove (section 5).** The ten that matter most, in order:
   1. work the warm people we already have;
   2. go in through procurement with a regulated-supplier pack;
   3. rewrite the angles around sector, named system and evidenced AI;
   4. entry offers that take the risk off the buyer;
   5. proof matched to the prospect;
   6. the warm lane and the engagement signals;
   7. three contacts and a mutual action plan before any proposal;
   8. stop what hurts deliverability;
   9. the second track: named experts, ads aimed at our account list, verified reviews;
   10. partners.
5. **Your decks (section 6).**
   - **The decks and this plan describe the same machine from opposite ends.**
   - **Three ideas from them change the plan most:**
     - every play needs an offer and an asset;
     - the lead magnet with a consent box is our lawful route to email in consent countries;
     - validate by hand before automating.
   - **17 ideas are adopted, 9 adjusted and 4 dropped.**
   - **Their reverse-funnel maths shows cold outreach alone cannot hit the target,** so the rates must improve before we add volume.

### 1.2 What changes from v1
| Area | v1 | v2 |
|---|---|---|
| Rollout | The engine sends from Phase 1 | Two plays by hand first. A play sends automatically only after it passes the graduation gate (8) |
| Before a send | Company owner, open deal, unsubscribed, bounced | An 11-step relationship verdict over a touch ledger, with caps and cooldowns (3.4) |
| Play cards | An angle and a call to action | An offer, an entry offer, an asset and a style per card. Three new cards: AI from pilot to production, Champion moved, Engaged and triggered (7.2) |
| Champion moves | Phase 2 | Phase 1, and one of the two first pilots |
| Automatic lane | Financial Services, Enterprise Software, Digital Commerce | Financial Services now; Enterprise Software after its proof asset; Commerce and Specialist manual; Banks on the strategic track (Decision 7) |
| Consent countries | Warm routes only | The warm lane: consent captured on report, webinar and event forms. LinkedIn steps done by hand, never automated (7.4, 5.3 R11) |
| Replies | Positive replies to Pipedrive in Phase 3 | Every reply, meeting and opt-out reaches Pipedrive the same day, from Phase 1. Interested replies become Pipedrive Leads, never deals (4.3) |
| Sequences | 4–5 emails | 3 emails, a 4th only with a new asset; at most 30 new people per inbox a day (6.3) |
| lemlist | Settings left as they are | Team rules on, webhook live, Heatwave check, synthetic warm-up off, domains cleaned up (Phase 0) |
| Negative rules | A hiring freeze was assumed to block | NEG-02 has no detector yet, so it blocks nothing (7.1) |

### 1.3 Do this week (Phase 0, section 8)
1. **Pause the risky campaigns.** Pause the DACH and Poland email campaigns and the Global campaign bouncing at 12.5% (v1 Decision 5). Check the Nordics campaigns for Danish contacts and for Norwegian and Finnish personal addresses, which our own rules say need consent.
2. **Turn on lemlist's team rules of engagement.** All are off today: one active campaign per person, a forced unsubscribe link, and team exclusion lists.
3. **Register the lemlist webhook.** None exists, so replies reach the platform only through the hourly read-back.
4. **Check all 10 sending domains against the Heatwave blocklist, and switch lemwarm off.** It has run on 6 of our 20 mailboxes since 23 Nov.
5. **Follow up the 30+ AI Banking Report downloaders.** Each gets a personal note from the account owner.

**Decisions.** v1's decisions 1–6 stand. Eight more (7–14) are in section 9.

---

## 2. What the more independent evidence adds

The first round leaned on vendor data: Hunter, Gong, Belkins and 6sense. This round looked for peer-reviewed studies, independent analysts, regulators and courts.

### 2.1 The honest headline
- **No peer-reviewed test shows that trigger-based B2B cold outreach beats untriggered outreach.** We found none. The premise rests on vendor data plus strong *analogue* evidence:
  - relationship moves;
  - leadership changes;
  - personalisation;
  - reminders;
  - AI-written copy.
- That is why the control group stays in the plan (2.7).
- **The best independent evidence covers three things:**
  - our buyers (Whitelane, ISG, IDC);
  - relationships (studies of people moving between firms);
  - the law.

### 2.2 What IT-services buyers in our markets say (independent analysts)
| Study | Finding | What it means for us (J) |
|---|---|---|
| Whitelane Germany 2026 (19 Nov 2026; 300+ organisations, 1,012 relationships) [IND] | 72% are satisfied with their IT providers; only 6% are dissatisfied. 43% will increase nearshore delivery, the strongest trend, and 41% will cut onshore. They outsource for cost (58%), access to AI and new technology (55%), focus (55%) and scalability (54%). The top complaint about providers is "no constructive challenge" (40%, up 9 points), then inexperienced staff (30%) and staff turnover (22%). 51% think AI reduces the need to outsource. | "Their supplier is a rival" is weak on its own: few clients are unhappy. Lead with challenge and AI capability, not spare capacity. The nearshore shift favours DACH, but DACH needs routes other than email (2.6). |
| Whitelane Nordics 2026 (26 Mar 2026; 450+ organisations) [IND] | 71% satisfied, 7% dissatisfied. 31% will increase outsourcing (Sweden 37%, Denmark 33%, Norway 19%). 29% of Finnish firms will decrease it. 30% will increase nearshore. Top complaint: "does not challenge enough" (41%). | Sweden is both our most open email market and the keenest buyer. Expect less from Finland. |
| ISG Index Q3 2026, EMEA (12 Oct 2026) [IND] | Managed-services contract value up 12% a year; standalone application development down 19%. DACH up 80%. The Nordics and banking/financial services were down by double digits. | Standalone build work is shrinking. Lead with defined workstreams and AI work. This is one quarter's data, so watch it rather than re-plan on it. |
| ISG, incumbency (2023) [IND] | Once a deal goes to competition, the incumbent loses some or all of the scope 70% of the time. Competitions start from contract or pricing problems, growing scope or poor delivery, often 18 months before renewal. | Scope growth, contract friction and new leaders are better triggers than the rival's name. |
| IDC EMEA IT Services Survey (Aug 2025, n=700) [IND] | AI capability is now the first criterion for choosing a provider, up from sixth in 2023. Industry expertise is in the top five. | Every play needs AI proof and a sector story, both from approved claims. |
| Deloitte Global Outsourcing Survey 2024 (500+ leaders) [CONS] | Access to talent is the top reason to outsource. | Still supports the capacity signals (hiring clusters, roles open a long time). |

### 2.3 Who is in market, and the "Day One" shortlist
- **The "95-5 rule" (5% of buyers in market each quarter) is a rule of thumb.** It comes from LinkedIn's B2B Institute [V].
  - Forrester's own category data puts it nearer **15–30% in market per year** [IND].
  - Whitelane's "30% plan to outsource more" fits that range.
- **Buyers mostly buy from a list they had before they started looking.** Every source here is sponsored, but they agree:
  - 86% have a Day One list and 92% buy from it (Google/Bain 2022) [V].
  - 81% have a preferred vendor at first contact (6sense 2024) [V].
- **Many more people decide than we write to.** Forrester 2026 (about 18,000 buyers) [IND]:
  - 13 internal and 9 external people take part in a purchase.
  - Procurement is a decision-maker in 53% of them.
  - 94% use AI while buying.
- **AI chatbots now shape shortlists.** They are the top single source for that (17%, G2 2025) [V].
- **"Hidden buyers" hold much of the influence.** 95% say strong thought leadership makes them more open to outreach (Edelman–LinkedIn 2025) [V]. The sample leans towards small firms.

**What it means (J): run two tracks.**
- Signal plays reach the minority who are in market now.
- Everyone else must already know us when their need starts.
- The second track is the always-on content in your decks (6): the report, webinars, round tables and visibility in AI search. The signal engine alone cannot get us onto shortlists that are drawn up before first contact.

### 2.4 Relationships beat cold outreach (peer-reviewed)
- **A firm's alumni bring work back.** People who leave for client firms can bring work back to the firm they left (Somaya, Williamson & Lorinkova, AMJ 2008) [PR].
- **A rival's alumni take work away.** A supplier gets less work when its client hires a competitor's alumni, down by up to about half when turnover is high. Having its own alumni at the client cushions this (Carnahan & Somaya, AMJ 2013, law firms and Fortune 500 clients) [PR].
- **When the client's manager leaves, supplier ties weaken.** The relationship becomes more likely to end (Broschak 2004; Broschak & Block 2014, advertising agencies) [PR]. This is the best analogue for our "new technology leader" trigger: a new leader is when incumbents become vulnerable.
- **References work best when they match.** A reference counts most when the client giving it resembles the prospect in industry, size and role (Kumar, Petersen & Leone, J. Marketing 2013) [PR]. Proof should match the prospect, not just be impressive.
- **No independent study measures warm introductions against cold outreach in B2B.** We will have to measure it ourselves (3.6).

### 2.5 Message, timing and follow-up (peer-reviewed field experiments)
- **Personal and relevant beats generic.** The recipient's name in the subject line raised leads by 31% and cut unsubscribes by 17%. This was across 2.5M+ marketing emails (Sahni, Wheeler & Chintagunta 2018) [PR].
- **A specific offer only works once the buyer's need is defined.** Before that it does worse (Lambrecht & Tucker 2013) [PR]. So:
  - a concrete capacity offer goes only with a defined-need signal (a tender, a role open a long time, a dated programme);
  - every other signal gets an insight or a challenge.
- **Follow-ups raise replies and opt-outs together.** Reminders lifted survey response from 49.5% to 65.6% (meta-analysis, 246,040 people; Göritz & Crutzen 2012) [PR]. In a charity field experiment, reminders raised donations *and* unsubscribes. Ignoring the unsubscribes overstated the benefit about tenfold (Damgaard & Gravert 2018) [PR]. So keep sequences short, and count unsubscribes as a cost in every test.
- **Answer fast.** Firms that answered an inbound lead within an hour qualified it far more often (Oldroyd et al., HBR 2011) [PR, co-author vendor-linked; the figures could not be checked against the original].
  - Target: a reply or download gets a person's answer within one working hour.

### 2.6 AI-written copy (peer-reviewed)
- **AI copy matches staff copy at a fraction of the cost.** Three randomised trials found this (Dubé & Xu 2026, consumer email) [PR].
- **Exposure of AI use costs trust, most when a third party reveals it.** This held across 13 experiments with 5,000+ people (Schilke & Reimann 2025) [PR]. Messages written mostly by AI read as less sincere (Coman & Cardon 2025) [PR].
- **The rollout decides the result.** An AI tool fitted to how each rep works gave 40% more meetings. A standard, one-size rollout gave about 20% *fewer* (Krakowski et al. 2025, pharma reps) [PR].
- **The EU AI Act transparency duties (Art. 50) have applied since 2 Aug 2026** [LAW].
  - An AI system that talks to people directly, for example one that answers replies by itself, must say it is an AI.
  - A draft that a person reviews and sends as their own is outside that duty.
- **What it means (J):**
  - AI researches and drafts; a named seller edits and sends in their own voice.
  - No fake familiarity ("loved your post").
  - Each seller's edits teach the drafts.
  - Nothing answers a prospect without a person.

### 2.7 What this changes in the plan
1. **Champion and alumni moves move up to Phase 1.** They are the best-evidenced trigger we have (2.4). Today they are in Phase 2.
2. **"A rival's client" goes to manual only.** Few clients are unhappy (2.2). It still counts as a second signal.
3. **Two tracks.** Signal plays for the in-market minority, plus the always-on content from your decks for everyone else (2.3, 6).
4. **The offer depends on the signal.** A concrete capacity offer only on defined-need signals; insight or challenge otherwise (2.5).
5. **The holdout stays, but expect the answer to take more than a year to become firm.**
   - Telling a 2% meeting rate from 4% with 80% confidence needs about **1,140 companies in each group**.
   - Telling 5% from 10% needs about 430 in each.
   - At 15 cards a day per seller, the 20% control group fills slowly. Phase 3 gives a direction; proof comes from pooling quarters (J, standard two-proportion arithmetic).
6. **Copy:** AI drafts, a person owns and sends (2.6).

---

## 3. "Have we met?" Checking and tracking every relationship before we write

### 3.1 Why it matters
- **Relationship triggers are the best-evidenced ones** (2.4).
- **The reverse also holds.** A cold sequence to someone a colleague met last week costs trust, and so does one to someone who said "not now" a month ago. It also adds unsubscribes, and we already have more of those than replies (v1, 2.3).

### 3.2 What the platform already knows
| Source | What it tells us | Where it lives | Checked before a send today? |
|---|---|---|---|
| Pipedrive | Company and person owners; open, won and lost deals with the lost reason; calls and meetings logged by sellers; the account's relationship (client, past client, in talks, prospect) | `crm_organizations`, `crm_persons`, `crm_deals`, `crm_activities`, `crm/relationships.py` | Company owner and open deal: **yes**, for linked companies only. Person owner, activities, lost deals: **no** |
| Gmail (headers only) | Who emailed whom, when, in which direction | `contact_interactions` (email) | **No** |
| lemlist activity | Sends, replies, bounces, interested / not interested | `contact_interactions` (lemlist), `outbound_enrolments` | Unsubscribed and bounced: **yes**. Replied or not interested in another campaign: **no** |
| lemlist campaign membership | Who is in which campaign, including campaigns built directly in lemlist | `lemlist_campaign_leads` | **No** (shown on pages only) |
| Meetings (Bluedot) | Meetings held, with summaries | `contact_interactions` (meeting) | **No** |
| Identity | One person per LinkedIn URL, email aliases, merged duplicates | `people`, `person_emails`, `people_merge.py` | Yes |
| Consent and suppression | Opt-outs, erasure, consent recorded on a person's page | `people.suppressed`, `erased_at`, `email_consent_at` | Yes |

### 3.3 The gaps: each one can cause a bad send today
1. **Double sequencing.** Someone already in a running campaign built directly in lemlist can be enrolled again from the platform.
2. **Recent conversations are ignored.** A colleague's email thread or meeting last week does not stop a cold sequence.
3. **"Not interested" does not carry over.** It stops one campaign, not the next.
4. **No cooldown after a lost deal.** The lost date and reason are already on the account, but nothing reads them.
5. **Sellers' calls and meetings in Pipedrive are not read** (`crm_activities`).
6. **Only the company owner is checked.** The person's owner in Pipedrive is not.
7. **No caps across campaigns**, per person or per company.
8. **No record of who knows whom on LinkedIn.**
9. **Some touches cannot be stored.** LinkedIn, call and event touches have no place: `contact_interactions` accepts only email, lemlist and meeting.

### 3.4 The design: one touch ledger, one verdict
**The touch ledger.** One view across all the sources above.
- One row per touch: person, company, colleague, channel, direction, time, source and source ID.
- Add `linkedin`, `call`, `event` and `crm_activity` to the channels `contact_interactions` accepts.
- Deduplicate on the source ID.

**Relationship strength.** A score per person and per company (J, from the relationship research; to be tuned on our own data):
- **Formula:** 100 × (0.30 F + 0.15 R + 0.20 T + 0.15 M + 0.10 L + 0.10 H), where:
  - **F (frequency):** two-way touches, fading with a 180-day half-life. A call or meeting counts more than an email, and a sequence email counts zero.
  - **R (reciprocity):** they write back.
  - **T (recency).**
  - **M (met):** a meeting or call.
  - **L (LinkedIn):** first-degree connection with a colleague.
  - **H (shared history):** past client, past deal or former colleague.
- **Cap:** at most 30 if the person has never replied or met us. Being emailed many times is not a relationship.
- **Bands:** 60+ strong, 35–59 known, 15–34 weak, under 15 none.

**The verdict.** It is checked in this order when a card enters the Ready to send queue, and again at push time. The first row that applies decides:

| # | Condition | Verdict |
|---|---|---|
| 1 | Suppressed, erased, unsubscribed, bounced or objected | **Block** on every channel |
| 2 | A client, or an open deal | **Route** to the account owner as an expansion card, not outreach (5.1) |
| 3 | In any running sequence, ours or one built in lemlist | **Block** until it ends |
| 4 | "Not interested", or a lost deal: 180 days for the person, 90 days for the company | **Hold** |
| 5 | Touched in the last 30 days, or the company cap is reached | **Hold** |
| 6 | Owned by a colleague (person or company) with activity in the last 90 days | **Route** to that owner; the hold lapses after 3 working days without action |
| 7 | A colleague has a strong relationship | **Suggest** a personal note from that colleague |
| 8 | A colleague knows them, or they are a former colleague, past champion or partner | **Suggest** an introduction first; cold outreach only after 7 days |
| 9 | Consent country with no consent recorded | No email or phone: LinkedIn or warm routes only |
| 10 | Identity match below 0.9 | **Manual review** |
| 11 | None of the above | **Proceed** |

**Caps** (J, anchored on Hunter, Gong and the reminder studies):
- **Per person:**
  - one active sequence at a time;
  - at most 4 emails and 2 LinkedIn actions in a sequence;
  - at most 6 direct touches in 30 days and 10 in 90 days.
- **Cooldowns after a sequence:**
  - no reply: 90 days, and then only with a new signal;
  - "not now": 180 days;
  - "no need": 365 days;
  - objection or unsubscribe: permanent.
- **Per company:**
  - at most 3 people in sequences at once;
  - at most 1 new person a week;
  - at most 15 touches in 30 days;
  - a positive reply from anyone pauses everyone else at that company.

### 3.5 Knowing who knows whom on LinkedIn, without scraping
LinkedIn offers no compliant API for connections. There are three lawful routes, in this order:
1. **Each seller who agrees uploads their own LinkedIn data export** (`Connections.csv`: name, company, position, date connected). The platform matches it to people and records "colleague X is connected". It is used only to suggest introductions, never to send.
2. **lemlist's "is in my LinkedIn network" check** on a lead. It is rate-limited (the relationship research found about 30 checks a day), so keep it for Tier 1 accounts.
3. **Sales Navigator TeamLink, by hand,** for Tier 1 accounts. Sales Navigator's CRM sync does not support Pipedrive, so nothing flows back automatically.

### 3.6 Tracking and attribution
- **Every touch carries its lineage:** signal → queue card → approval → touch → reply → meeting → Pipedrive deal.
- **A "Source" field on every Pipedrive deal.** Values: signal play (with rule ID), warm introduction, referral, inbound or report download, event, partner, existing client.
  - It is set when a deal is created from a reply.
  - It is checked at the first meeting by asking "How did you hear about us?" This fills the evidence gap in 2.4.
- **The holdout is drawn per company family** (a group and its subsidiaries together), so outreach to one subsidiary cannot leak into its parent's control group.

### 3.7 Rules for reading colleagues' mailboxes
The ledger reads email headers from employees' Gmail. That is data about our own staff, close to monitoring:
- **Poland:** an employer must announce email monitoring at least 2 weeks before it starts (Labour Code art. 22³ with art. 22²). Before the ledger reads anyone's Gmail:
  - give staff written notice;
  - complete a data protection impact assessment;
  - read headers only;
  - never report activity per employee [LAW; counsel to confirm].
- **Germany:** if we have a German establishment with a works council, any system that can monitor performance needs its agreement (BetrVG §87(1) no. 6).
- **Visibility:** each person still sees only their own threads unless they share them. Today's owner/team setting stays.

---

## 4. How to automate the whole loop

### 4.1 What the leading teams automate, and what they keep human
Every published build has the same shape. The sources are the teams' own write-ups [V]:

trigger → **look for reasons not to send** → research → structured decision → draft with its sources shown → **a person approves or edits** → send through the sequencer → keep the edit → automated tests on every change.

- **Vercel**
  - An agent researches and drafts. A person approves in Slack.
  - Ten inbound SDRs became one, who checks the agent's work. Conversion **held flat**: it did not rise.
  - It took about six weeks before the team trusted it. One engineer built it with about a quarter of his time.
- **LangChain**
  - The agent first checks for reasons *not* to write: an open support ticket, or a colleague who emailed that week.
  - The rep gets the draft with its reasoning and sources. Every edit is turned into style notes for that rep's next draft.
  - It reports +250% lead-to-opportunity conversion, with no control group.
- **SaaStr**
  - Five AI agents needed 15–20 hours a week of human management.
  - They ran 30–60 days in draft mode before getting more freedom.
  - "Generic training produces mediocre results."
- **What broke elsewhere**
  - AI first lines that restate profile facts did *worse* than plain templates: 0.15% positive replies against 0.56% (Sales.co, 1.28M emails, observational [V]).
  - Autonomous AI-SDR vendors have had trust problems (v1, section 3).

**What it means for us (J).** v1's design already has this shape: a queue and an approval. Four things are missing:
1. The "reasons not to send" step. This is the relationship verdict (3.4).
2. Evidence shown beside every draft. We have it: the quotes.
3. Seller edits kept as training data.
4. Automated tests on every prompt or model change.

**Never auto-send a first message because an approval timed out.**

### 4.2 The loop, step by step
Times are targets (J). "Today" says what the platform already does.

| # | Step | Who | Target time | Guardrail | Today |
|---|---|---|---|---|---|
| 1 | Capture the signal | Automatic | ≤ 1 h | Approved sources, duplicates removed | Done (scheduler lanes) |
| 2 | Verify it | Automatic, with a 5% sample checked by a person | ≤ 2 h | The quote must match the source text; low confidence goes to a person | Quotes done; add the sample and a precision figure (target ≥ 90%) |
| 3 | Fit gate and relationship verdict | Automatic | ≤ 1 h | 7.1 and 3.4 | Partial: the 9 gaps in 3.3 |
| 4 | Choose the play card | Automatic, from versioned cards | At once | Approved cards only | To build (Phase 1) |
| 5 | Choose 1–2 people | Automatic; a person if no persona fits | ≤ 2 h | Caps and cooldowns (3.4) | Partial (title patterns for nine rules) |
| 6 | Verify the email | Automatic | Within 7 days before the first send, and again after 30 days | Valid addresses only; catch-all addresses at most 5% of a day's sends | Partial (verification status exists) |
| 7 | Choose the channel | Automatic | At once | Country rules (7.4) | Partial (email rules only) |
| 8 | Draft and check | Automatic | ≤ 4 h | Draft from quotes only, then verify each claim; brand check; pass/fail checks (4.6) | Partial (`writer.py`, `brand_check.py`) |
| 9 | Ready to send | **A person** | Reviewed within 1 working day; the card expires with its play window | Reason codes; every edit kept | To build |
| 10 | Push to lemlist | Automatic | ≤ 15 min after approval | Idempotency key, lemlist's limit of 20 requests per 2 seconds, kill switch | Partial (`execute_push`) |
| 11 | Watch deliverability | Automatic | Real time | Pause rules (4.4) | To build |
| 12 | Classify the reply | Automatic; low confidence goes to a person | ≤ 5 min (needs the webhook) | Fixed rules handle opt-outs before any model | Statuses only |
| 13 | Answer a positive reply or referral | **A person**; AI suggests the reply | 2 working hours (stretch: 1) | The seller sends | To build |
| 14 | Out-of-office | Automatic (lemlist does this) | Same day | A named alternate contact becomes a referral | lemlist |
| 15 | Confirm the meeting and remind | Automatic | 24 h and 1 h before | Book within about 10 working days | To build |
| 16 | Log to Pipedrive; suggest a Pipedrive Lead | Automatic; **a person converts** the Lead to a deal | ≤ 15 min | Deals are never created automatically | Partial (write-back exists, one approval at a time) |
| 17 | Discovery call → follow-up → proposal | **A person**; AI drafts from the Bluedot summary | — | The owner checks scope and price | To build |
| 18 | Learn: tests and holdout | Assignment automatic; decisions human | Monthly and quarterly | Tests written down before they start | To build |
| 19 | "Not now", lost deals, champions | Detection automatic; outreach needs a person | ≤ 1 working day | Goes to the original owner | Partial (REL-03) |

### 4.3 Replies, meetings and Pipedrive
- **Classify every reply,** not just the first. The categories are:
  - interested (meeting) or interested (information);
  - referral to a named person, or wrong person;
  - out of office: with or without a date, with an alternate contact;
  - not now: with or without a date;
  - objection: price, vendor, timing or insourcing;
  - not interested;
  - unsubscribe;
  - hostile;
  - auto-reply or bounce.
- **Fixed rules run before the model.** An unsubscribe or a hostile reply suppresses the person on every channel at once.
- **Interested:** the reply goes to the owner with a suggested answer offering 2–3 times, plus a booking link as fallback. Target: answered within 2 working hours.
- **Referral:** a new contact with a draft within 4 hours. It still passes the relationship check and the country rule.
- **"Not now" with a date:** a dated Pipedrive task with a note drafted 7–10 days before the date. The person is held out of every other play until then.
- **Pipedrive:**
  - every reply, meeting and opt-out becomes an activity the same day (Decision 10);
  - an interested reply becomes a Pipedrive **Lead**, not a deal;
  - a person converts it.
- **Meetings:** a confirmation, then reminders 24 hours and 1 hour before. Text-message reminders raised attendance by 14% in healthcare trials [PR].
- **After the discovery call:** Bluedot's summary already reaches the platform. With recording consent (the AI deck's invite template), the platform drafts the follow-up email and a proposal outline for the owner to check. This is the decks' "call to proposal in minutes".

### 4.4 Data and deliverability, run by the platform
- **Addresses go stale by about 2% a month,** 22–25% a year [V/J]. So:
  - verify within 7 days before the first send, and again after 30 days;
  - check the person still works there before every new sequence.
- **Catch-all addresses are risky.** In Hunter's test they bounced 27%, against 1% for verified addresses [V]. Keep them to 5% of a day's sends or less. Otherwise use LinkedIn or the phone.
- **The platform owns the pause rules.** lemlist's defaults are far too loose: they alert at 10% bounces and pause only at 50%.

  | Condition | Action |
  |---|---|
  | A mailbox's hard bounces go above 2% of its last 100 sends | Pause the mailbox |
  | Spam complaints reach 0.1% | Alert a person |
  | Spam complaints reach 0.3% | Pause the domain (Google's limits) |
  | Unsubscribes go above 1% over 200 sends | Pause the play |
  | A domain appears on any blocklist, Heatwave included | Pause the domain |
- **Warm-up networks have become a liability.**
  - Validity launched the Heatwave blocklist on 3 Sep 2026. Comcast, Proofpoint, Spamhaus and SURBL use it or are evaluating it.
  - It lists domains warmed by synthetic warm-up networks. Lookalike sibling domains are one of its detection patterns, and a listing does not clear by itself.
  - **lemlist's warm-up (lemwarm) has been running since 23 Nov 2026 on 6 of our 20 mailboxes, on 3 of our 10 lookalike domains** (read 4 Dec 2026).
  - Recommendation (J):
    - check every sending domain against Heatwave this week;
    - switch synthetic warm-up off;
    - build reputation with small real volumes to people likely to engage.
- **Monitoring.** Google's Postmaster Tools may show nothing at our volume, and its reputation dashboards are being retired. The main health signals are bounces, complaints and replies per 100 sends. Seed tests are directional only.

### 4.5 Testing at our volume
**The baseline:**
- 13 replies from 1,379 people is 0.94%. The 95% range is 0.55–1.61%.
- No meetings means the true meeting rate is at most about 0.22% (95% upper bound).

**People needed per group** (80% power, two-sided, equal groups):

| Lift to detect | People per group |
|---|---|
| Replies 1% → 2% | 2,319 |
| Replies 1% → 3% | 769 |
| Replies 2% → 4% | 1,141 |
| Meetings 0.3% → 1% | 2,068 |

An 80/20 holdout needs about 67% more people in total than a 50/50 split.

**So:**
- **One planned "big swing" test a month.**
  - Test in this order: offer, then angle, then persona, then copy details.
  - Main metric: positive reply rate. Guardrails: unsubscribes and bounces.
  - At most 2–3 planned looks at the data. Checking daily produced 23% false winners in a simulation.
- **No bandits.** Replies take days and meetings take weeks.
- **No subject-line or wording tests** below about 5,000 people per group.
- **The holdout is read quarterly and pooled** (2.7).

### 4.6 Guardrails for the AI steps
- **Grounding, in three stages** (Anthropic's guidance [V]):
  1. Extract the quotes.
  2. Draft only from those quotes.
  3. Check every claim against them, and remove what fails.

  Code then checks that every quoted fact matches our stored evidence word for word. Our evidence store makes this easy.
- **Structured output for every model step.** Lengths and ranges are enforced in code.
- **Four to six pass/fail checks run before a person sees a draft:**
  - grounding;
  - signal relevance;
  - persona fit;
  - brand and tone;
  - banned claims;
  - length.

  `brand_check.py` stays as the fixed-rule layer underneath. The model checks are recalibrated monthly against sellers' decisions. A grounding failure blocks the card.
- **Pin the model versions.** Re-run a fixed test set before any model or prompt change.
- **Log for every message:**
  - model and prompt version;
  - evidence IDs;
  - check results;
  - the seller's edit;
  - the approver.
- **Watch for rubber-stamping.** Flag approvals faster than 10 seconds, or a 100% approval rate.
- **Cost is trivial:** about $0.02 per draft and $0.01 per check. Seller time is the real cost.
- **EU AI Act** [LAW, from law-firm summaries; counsel to confirm]:
  - A draft that a named seller approves and sends is very likely outside Art. 50(1).
  - Any agent that answers prospects by itself must say it is an AI.
  - Art. 50(2) requires machine-readable marking of AI-generated text. That duty falls on *providers*, and a company that builds an AI system for its own use can count as one. Its grace period ended on 2 Dec 2026.

### 4.7 The automation ladder: where we are and where we stop for now
| Level | What runs | When a play may move up (J, partly from SaaStr, Google and the published judge-evaluation practice) |
|---|---|---|
| L0 Manual | People research and send: today's static campaigns | — |
| L1 Assisted | The engine detects, checks, drafts and suggests; a person approves and edits every message | Signal precision ≥ 80% on 100 labelled signals; suppression wired in; bounces under 3% |
| L2 Gated at scale | Checks pre-screen; the owner approves leads into an approved card; opt-outs and replies handled automatically | The play passes the graduation gate (8), **and** at least 70% of its last 100 drafts were approved without a substantive edit, **and** replies are classified correctly at least 90% of the time |
| L3 Conditional autonomy | Follow-up steps, then first messages, send without per-lead approval in proven play × country cells; 10–20% audited afterwards | Two quarters at L2; zero factual errors in the last 100 audited; positive replies at or above the L2 average |
| L4 Autonomous | First messages, plus an agent answering logistics replies with an AI disclosure | Measured lift against the holdout, audited errors under 1%, legal sign-off |

**This plan takes us to L1 in Phase 1, and to L2 for the plays that graduate in Phase 2. L3 is not in this plan.** With 0 meetings today, nothing should send on its own for at least two quarters.

### 4.8 How it runs
- **Each step is an idempotent job.** It is keyed on (signal, person, play, campaign) and runs on the existing Postgres job lanes, which already use idempotency keys.
- **State and its outgoing event are written in one transaction.**
- **Failed jobs** retry with backoff, then go to a dead-letter table that can be replayed.
- **Service targets:**
  - a Tier 1 signal reaches Ready to send within 24 hours;
  - approval reaches lemlist within 15 minutes;
  - a positive reply is answered within 2 working hours.
- **Alerts:**
  - the pause rules in 4.4;
  - a queue card older than 24 hours;
  - a positive reply unanswered after 2 working hours;
  - the dead-letter table not empty for 4 hours;
  - grounding failures at double their normal rate, which freezes the prompt version.

---

## 5. What to add, optimise and remove to win more deals

The engine finds the moment. What follows decides whether that moment becomes a meeting, and the meeting a deal.

**Where we lose today (v1, 2.3, read with this round's evidence):**
- 13 replies and 25 unsubscribes from 1,379 people, and no meetings. Procurement replies about 8× as often as engineering leaders.
- That pattern fits a supplier who arrives late, through one contact, with a generic pitch (J). Buyers draw up most shortlists before they talk to anyone (2.3).
- Procurement takes part in most decisions. Price ranks low for buyers, and AI capability ranks first (IDC, Gartner, Forrester; 2.2–2.3).

**How to read the tables.**
- Most buyer studies here cover all industries, not IT services alone. Vendor figures [V] are directional.
- "Impact" and "Effort" are judgement (J).
- IDs are used across the plan (A2 is the warm lane, R11 is LinkedIn automation, and so on).

### 5.1 Add

| ID | What | Why (evidence; strength) | Impact / effort (J) | Owner | Where in the plan |
|---|---|---|---|---|---|
| A1 | **Engagement signals.** Turn on four rules the signal map already defines but that are not live: REL-01 (downloaded or attended), REL-02 (replied or engaged), REL-07 (asked us) and REL-08 (company-level site visits) | Buyers make first contact about 59% of the way through their journey, so their own research is the first visible step (6sense 2026 [V]). An offer works once the need is defined (Lambrecht & Tucker [PR]). Answering within an hour qualifies far more leads (Oldroyd et al. [PR]). Moderate | High / Low–Med | Platform | Card 9 (7.2); Phase 1 |
| A2 | **The warm lane.** A separate, unticked consent box on report, webinar and round-table forms writes `email_consent_at` and names the form. Email nurture and the offer email then become possible in every consent country in `email_rules.yaml`: Germany, Austria, Switzerland, Denmark, the Netherlands and Poland, and personal addresses in Norway and Finland | Cold email needs prior consent there (for example UWG §7 in Germany, Art. 398 PKE in Poland) [LAW]. The decks' lead magnet already brought 30+ report downloads. Strong (law) | High / Low | Marketing + platform | Phase 0 (form), Phase 1 |
| A3 | **A proof library matched to the prospect.** Quantified case studies indexed by sector × size × system × trigger, anonymised where an NDA requires it. Add a reference programme: clients who agree to take a call | A reference counts most when the client giving it resembles the prospect (Kumar, Petersen & Leone 2013 [PR]). Past performance is the top selection criterion (Hinge 2018, n=1,475 [V]). Case studies are among the formats buyers value most (40%, Demand Gen 2022 [V]). Moderate | High / Med | Marketing + delivery | The asset in email 3 (7.5); proof per card below |
| A4 | **Entry offers that take the risk off the buyer.** 4–6 fixed-scope, fixed-price offers of 2–6 weeks, each tied to a card, each with a firm recommendation and an exit at every milestone. Candidates: Rapid AI Prototyping (cards 3, 6, 7); an evidence review or implementation-readiness assessment (card 4, banks); a 2–4-week delivery and AI-readiness review with a 90-day plan for a new leader (card 3); a capacity trial for card 1, with the first two weeks free or credited on conversion and an option to build, operate and transfer the team | 40–60% of qualified pipeline ends in "no decision", mostly from fear of choosing wrong. The remedy is a firm recommendation and taking risk off the table (Challenger JOLT, 2.5M calls [V]). Over 60% of buyers have bought a trial or pilot (Forrester 2026 [IND]). Toptal's no-risk trial: 98% of engagements pass it [V]. 50% of outsourcing buyers have used build-operate-transfer (Deloitte 2024 [CONS]). Moderate | High / Med | Delivery + finance + sales | Decision 14; cards (7.2) |
| A5 | **The regulated-supplier pack, and procurement as a way in (card 5).** One pack behind an NDA trust centre, listed below. Procurement, third-party risk and security get the pack and a clear process answer, never a cold pitch, and they are never the only contact | Procurement decides in 53% of purchases (Forrester 2026, ~18,000 buyers [IND]). Information-security review is the top cause of onboarding delay (57%), then risk management (56%) and background checks (55%) (KPMG TPRM 2026, n=851 [CONS]). Only 8% of financial firms fully met DORA's third-party requirements (Deloitte, Mar 2025 [CONS]). Banks may rely on certificates and audit reports (Del. Reg. 2024/1773 [LAW]). Our procurement contacts already reply most. Moderate | High / Med | Delivery (security) + sales | Card 5 asset; Phase 1 (contents), Phase 2 (trust centre) |
| A6 | **Expansion cards at client accounts.** A signal at a client goes to its owner as a suggestion, never as outreach (verdict row 2, 3.4) | 52% of new revenue came from existing accounts. Likelihood to expand rises from 18% at low engagement to 52% at high (Ebsta & Pavilion 2025, 655k opportunities [V]). 70% say ongoing thought leadership matters more from existing suppliers (Edelman–LinkedIn 2026 [V]). Moderate | Med–High / Low | Account owners + platform | Phase 2 |
| A7 | **A partner route.** 1–2 platform vendors whose implementations need engineering capacity (core banking and payments vendors run accredited partner programmes, for example 10x Banking and Thought Machine). Add one hyperscaler programme whose funds can pay for a client's assessment or pilot (Azure Accelerate; AWS MAP for migrations). SRC-04 (an integrator won a programme) and SRC-05 (a platform vendor signed) then become joint openings | Partner referrals are about 30% more efficient than the average channel (Ebsta & Pavilion [V]). Partner programmes and funding are documented on the vendors' own pages [V]. Moderate; slow to build | High / High (months) | Leadership + sales | Card 4; "partner" as a deal Source (3.6) |
| A8 | **Verified reviews.** A two-quarter drive for 15–25 verified reviews on Clutch in our target sectors. Clutch verifies the reviewer and can show the review anonymously or under the company name only, which works under an NDA | 94% of B2B buyers read reviews (Clutch 2020 [V]); 74% use them in 2026 (TrustRadius [V]). Verified profiles get 8.6× more citations in AI answers (Clutch 2026 [V]). AI chatbots are now the top single source for shortlists (G2 2025 [V]). Weak–moderate | Med / Low | Marketing + delivery | Second track (2.3); quarterly AI-search check (6.2, #16) |
| A9 | **Named experts, plus LinkedIn ads aimed at our account list.** The platform exports Tier 1 accounts to LinkedIn's company-list targeting, which is still allowed in the EU (group targeting is not). Named engineers and leaders post, and colleagues share by hand | 59% of decision-makers say weak or absent thought leadership helped get a vendor removed; 48% say it shaped their shortlist (Edelman–LinkedIn 2026, n=1,135 incl. UK and Germany [V]). LinkedIn's help pages [policy]. Moderate | Med / Med | Marketing + platform | Second track; feeds REL-02 and REL-08 |
| A10 | **Small round tables,** co-hosted with a partner or client in London, Munich or Berlin, Stockholm or Copenhagen, and Warsaw. Sign-up captures consent (A2) | Only vendor event data, unverified (Vendelux [V]). Weak | Med / Med | Marketing | Test once; REL-01 and REL-09 |

**What goes in the supplier pack (A5).** The list follows the rules each client must apply; the selection is judgement:
- a DORA Art. 30 clause matrix and a pre-agreed contract addendum;
- a data sheet for the client's Register of Information: legal entity, LEI, the functions we support, data locations and subcontractors;
- our security certificates and assurance reports where we hold them (ISO 27001:2022 with its Statement of Applicability, SOC 2 Type II or ISAE 3000/3402), and a dated roadmap where we do not. Certificates under ISO 27001:2013 expired on 31 Oct 2025;
- a penetration-test summary, and business-continuity and disaster-recovery test evidence;
- incident-notification commitments that match DORA and the UK rules (PRA PS7/26 and FCA PS26/2 apply from 18 Mar 2027);
- an exit-plan template, the subcontractor list and the background-screening policy;
- the GDPR processing agreement (Art. 28) and the sub-processor list;
- our AI-use policy and a statement of our role under the AI Act;
- NIS2 security attestations, including Poland's KSC amendment (obligations due by 3 Apr 2027, from secondary coverage);
- our measured onboarding time at other regulated clients.

**Proof per card (A3).** These pair with the assets in 7.2; the pairings are judgement.

| Card | Proof to show |
|---|---|
| 1 Hiring is the bottleneck | Time to start and retention, CVs of named engineers, a reference on the same stack |
| 2 Contract roles on a named system | A case study on that system, certifications or partner status, a walkthrough with an architect |
| 3 New technology leader | Delivery metrics before and after, a reference from a peer leader, a point of view |
| 4 Platform chosen or programme dated | Platform accreditation, migration references, named architects |
| 5 Pre-tender and supplier entry | The supplier pack, our onboarding record at other regulated clients, references |
| 6 Funding or new market with a stated build | Time-to-market case studies, references from regulated launches |
| 7 AI from pilot to production | Measured AI-delivery results from `brand_claims.yaml` only |
| 8 Champion moved | Their own past project with us |

### 5.2 Optimise

| ID | What | Why (evidence; strength) | Impact / effort (J) | Owner |
|---|---|---|---|---|
| O1 | **Message: sector × named system × evidenced AI delivery.** Lead with their system and sector and a challenge, not a capability list. AI claims come from approved claims only | AI capability is now the first selection criterion in Europe, up from sixth in 2023 (IDC 2025, n=700 [IND]). Sellers rate price as the biggest factor; buyers rank it among the least important (Gartner [IND]). The top complaint about current providers is that they do not challenge (Whitelane [IND]). Moderate–strong | High / Low | Marketing + sales leadership |
| O2 | **At least three engaged contacts before a proposal:** an engineering sponsor, someone from architecture or security, and procurement. The company caps (3.4) already allow three people in sequences at once | 13 internal and 9 external people take part in a purchase (Forrester 2026 [IND]). Won deals have twice the buyer contacts of lost ones (Gong, 1.8M opportunities [V]). Moderate | High / Low | Sales |
| O3 | **Momentum after discovery.** A short options memo within 48 hours, then a mutual action plan written with the buyer that includes their own onboarding steps (third-party risk review, processing agreement, register entry). The AI drafts both from the Bluedot summary (4.2, step 17) | Win rates fall from 18% for deals that slip a week to 8% at three months and 3% beyond six months (Ebsta & Pavilion [V]). Deals with a mutual action plan close 26% more often (Outreach [V], weak). Weak–moderate | Med–High / Low | Sales |
| O4 | **A price ladder.** Rate-card capacity → a capacity team tied to KPIs → fixed-price milestones, or a managed service with SLAs that shares AI productivity gains | 67% of outsourcing buyers use outcome-based relationships (Deloitte 2024 [CONS]). 75% of enterprises want to renegotiate IT-services contracts, against 40% in 2020 (HFS 2026 [IND]). Standalone application development fell 19% while bundled work grew (ISG [IND]). Moderate | Med–High / Med | Sales + delivery + finance |
| O5 | **The website.** Price ranges and engagement models, a case-study index by sector and system, the trust-centre entry, and question-and-answer blocks that AI tools can read | Buyers rate transparent costs (25%) and case studies (23%) as the most useful content on a supplier's site (Clutch 2020 [V]). 67% prefer to buy without a rep, yet 69% go to reps to check what AI told them (Gartner 2026 [IND]). Weak–moderate | Med / Low | Marketing |
| O6 | **Dated triggers already in the signal map.** Build REG-01 (a deadline applies and the account shows its own programme), with a calendar holding the UK third-party rules (18 Mar 2027), Poland's KSC obligations (3 Apr 2027) and DORA contract fixes. Add REG-06 (a visible DORA or NIS2 programme, including third-party-risk hiring) and PRG-15 (a platform implementation). They feed cards 4 and 5 | A dated deadline makes a need defined, which is when a concrete offer works (Lambrecht & Tucker [PR]). The dates are law [LAW]; the lift is judgement | Med–High / Med | Platform |
| O7 | **Revive "not now" and lost deals on a date or a new signal, with something new each time.** Use a budget window (REL-11), a platform decision, a regulatory date, a leader change or REL-06 (lost deal plus a new trigger). Bring a benchmark, a DORA supplier checklist or Polish rate data, never "just checking in". It goes to the original owner. Track how revived deals win against new ones | 40–60% of lost deals end in "no decision", not a rival's win (Challenger JOLT [V]). No public benchmark exists for revival rates, so we measure our own. Weak | Med / Low | Sales + platform |
| O8 | **Bid or no-bid for tenders.** Bid where we shaped the tender or have a sponsor inside; quality over speed | The average RFP win rate is 45%, and the teams that submit fastest win least (Loopio 2023–2026 [V]). Weak | Med / Low | Sales |
| O9 | **Win/loss.** Interview every lost or "no decision" deal above a set size, and read lost reasons and meeting summaries each quarter (6.2, #17) | 63% of firms report higher win rates from win/loss programmes (Clozd 2025 [V]). Weak | Med / Low | Sales |

**Already covered elsewhere:** answering within two working hours (4.3), short sequences and the asset in email 3 (6.3), caps and cooldowns (3.4), and the offer style per card (7.2).

### 5.3 Remove

| ID | Stop | Why (evidence; strength) |
|---|---|---|
| R1 | **Static region × role campaigns with no signal** | 25 unsubscribes against 13 replies (v1, 2.3). Accounts with no trigger and a broad profile convert worst (Ebsta & Pavilion [V]). The evergreen play campaigns replace them (v1, 5.7). Moderate |
| R2 | **Cold email without consent where our own rules require it:** DACH, Poland and Denmark, and personal addresses in Norway and Finland | The law [LAW]; v1 Decision 5; Phase 0 item 10. Strong |
| R3 | **Sending to unverified or catch-all addresses** | One campaign bounces at 12.5%. In Hunter's test, catch-all addresses bounced 27% against 1% for verified ones [V]. Moderate |
| R4 | **Synthetic warm-up (lemwarm) and mass-registered lookalike domains** | Validity's Heatwave blocklist (3 Sep 2026) targets both, and a listing does not clear by itself [V]. 4.4. Moderate |
| R5 | **lemlist's default bounce thresholds as the safety net** | They alert at 10% and pause at 50% (lemlist [V]). The platform's own pause rules replace them (4.4). Moderate |
| R6 | **Open tracking, and opens as a signal or a metric** | Tracking lowers replies (Hunter [V]), and Apple Mail Privacy Protection makes opens meaningless. Moderate |
| R7 | **"Personalised" first lines that restate profile facts** | They did worse than plain templates: 0.15% positive replies against 0.56% (Sales.co, 1.28M emails [V], observational). Weak–moderate |
| R8 | **Price- or discount-led messages** | Buyers rank price among the least important factors (Gartner [IND]). Discounts lengthen sales cycles and can signal a poor fit (Gong [V]). Moderate |
| R9 | **Capability menus, "we have great engineers", and AI productivity claims without numbers** | Buyers choose on proven sector and AI work (IDC [IND]; Hinge [V]). AI raises delivery throughput but can hurt stability (Google's DORA report 2025, ~5,000 people [IND]). `brand_check.py` already blocks numbers that are not in `brand_claims.yaml`. Moderate |
| R10 | **Single-contact targeting:** only the top executive, or only procurement | Buying groups are large (Forrester [IND]); won deals have twice the contacts (Gong [V]). The decks list "procurement as the only contact" under "Don't pursue". Moderate–strong |
| R11 | **LinkedIn automation tools:** automated invitations, messages or profile visits from any tool | LinkedIn's User Agreement bans them and restricts the accounts involved [policy]. In consent countries a seller's profile is our main lawful route. Use lemlist's manual LinkedIn steps instead (7.4). Strong (policy) |
| R12 | **Test habits that mislead at our volume:** daily peeking, winners declared on fewer than 50 events per group, subject-line micro-tests, bandits | Peeking produced 23% false winners in a simulation (4.5). Replies take days and meetings take weeks. Strong (statistics) |
| R13 | **Automation habits:** sending when an approval times out; one prompt that researches, qualifies and writes; 1–5 rating scales in AI checks; creating Pipedrive deals automatically; any agent that answers prospects without saying it is an AI | 4.1, 4.6 and 4.7. The last one is a legal duty (AI Act Art. 50(1) [LAW]). Strong for the AI Act item; the rest moderate |
| R14 | **Fast, generic answers to tenders we did not shape** | Loopio [V]. Weak |

The decks' own risky ideas are dropped in 6.4: sorting prospects by their profile photos, an AI video avatar on the website, tracking individual website visitors in the EU, and unverified numbers in templates.

### 5.4 The ten levers that matter most
Ranked by impact for the effort (J):
1. **Work the warm people we already have.** The 30+ report downloaders this week, champions who moved (card 8), and every reply answered within two working hours.
2. **Go in through procurement with the supplier pack** (A5, card 5). They already answer most.
3. **Rewrite the angles** around sector, named system and evidenced AI. Use insight or challenge unless the need is defined. Drop price-led and capability-list copy (O1, R8, R9).
4. **Entry offers that take the risk off the buyer** (A4, Decision 14).
5. **Proof matched to the prospect** (A3).
6. **The warm lane and the engagement signals** (A2, A1).
7. **Three contacts and a mutual action plan** before any proposal (O2, O3).
8. **Stop what hurts deliverability:** static campaigns, unverified addresses, synthetic warm-up, open tracking (R1, R3, R4, R6).
9. **The second track:** named experts, ads aimed at our account list, verified reviews (A9, A8).
10. **Partners:** 1–2 platform vendors and one hyperscaler programme. They take months to build, so start now (A7).

### 5.5 What nobody has measured
No public benchmark exists for any of these. Our own Source field (3.6) and holdout (2.7) will answer them over time:
- how many lost or "not now" deals later convert;
- warm introductions against cold outreach for IT services;
- demand for Polish nearshoring, country by country;
- how often European buyers ask for SOC 2;
- whether paid discovery raises close rates;
- how fast a proposal should follow discovery outside a tender.

---

## 6. Your three new decks: what to adopt, adjust and drop

Reviewed:
- *The Codest Growth Playbook (Internal)*
- *Lead Generation Playbook*
- *AI in B2B IT Sales*
- the workshop deck the first two adapt, *Building High-Converting Sales Funnels in IT Services Companies (20–100M PLN)*

All four were read from Google Drive on 4 Dec 2026.

### 6.1 The short verdict
The decks and this plan describe the same machine from opposite ends:
- **The decks** are strong on **market → offer → funnel**: what we sell, to whom, with which asset, and how a cold contact becomes a client over 10–14 touches.
- **The plan** is strong on **signal → person → channel → proof of lift**: when to act, whom to write to, what each country allows, and whether it works.

Neither has the whole picture alone. Together: a signal opens the conversation, an asset warms it, and an entry offer closes it.

Three ideas from the decks change the plan the most:
1. **Every play needs an offer and an asset, not just an angle.** One asset, one problem, one offer. Today's play cards (v1, 5.2) have an angle and a call to action but no offer.
2. **The lead magnet is our lawful route to email in DACH, Poland and Denmark.** A report download or event sign-up with a consent box gives us the consent that cold email lacks there. v1 offered these countries "warm routes only"; this is the warm route, and it scales.
3. **Validate by hand, then automate.** The Lead Generation Playbook lists this platform as an optional add-on, to add "only where a manual step is proven". The AI deck ends with "pick two plays to pilot". So the plan now runs two plays by hand first (8, Phase 1). A play starts sending automatically only after it has earned it.

### 6.2 Adopt: ideas that fill gaps in the plan
| # | From the decks | How it enters the plan |
|---|---|---|
| 1 | **Offers by funnel stage:** Rapid AI Prototyping as a paid entry offer; AI-Assisted Engineering; AI Solutions & Integration; Staff Augmentation ("hiring push tied to a delivery date"); Product Development / Team Extension ("a defined module with acceptance criteria"). Evidence review as the smaller first step for banks. | Each play card gets an `offer`, an `entry_offer` and an `asset` (mapping in 7.2) |
| 2 | **Lead magnet with a consent box** (AI Banking Report 2027, webinars, round tables) | A **warm lane**: a form with consent writes `email_consent_at` automatically, naming the form. That contact can then get email nurture and the offer email, even in consent countries (5.1, A2) |
| 3 | **First-party engagement as signals:** report downloads, webinar and event sign-ups, replies, comments on our LinkedIn posts, company-level website visits | The signal map already defines them: REL-01 (downloaded or attended), REL-02 (replied or engaged), REL-07 (asked us) and REL-08 (company-level site visits). None is live yet. Turn them on. A core signal plus one of these is the highest-priority stack in the queue (5.1, A1) |
| 4 | **Three-way reply router** (yes → book a call; no → exit or nurture; unsure → a person follows up), and **"every reply, meeting and opt-out lands in Pipedrive the same day"** | Moves from v1 Phase 3 to Phase 1, for every reply, not only positive ones (4.3) |
| 5 | **Enter at the champion** (the person who owns the problem), reach the economic buyer through them, and surface gatekeepers and validators early | Persona order on every card: problem owner first. In banks, procurement and risk are mapped from day one, but never as the only contact |
| 6 | **The "Don't pursue" list** | Three checks missing from the fit gate: procurement as the only contact, a subsidiary that cannot buy on its own, and a conflict with an existing client (7.1) |
| 7 | **"Weak on their own" signals:** funding with no roadmap, size alone, generic AI news with no named owner, annual-report priorities with no owner | Already the rule for funding (v1 card 6); extend to the rest: they count only as a second signal |
| 8 | **Research conversations first:** 10 per audience group, using the four questions, logged in Pipedrive | Before a new play is scaled, run its research round. The answers give the play its offer and its words. Send these by **LinkedIn in DACH**: Germany's highest civil court treats even a feedback request by email as advertising (BGH VI ZR 225/17, 2018) |
| 9 | **A tailored landing page per Tier 1 account**, with a prototype request form | The asset in step 3 of the sequence, at company level (no per-person tracking links) |
| 10 | **MOFU nurture:** one useful piece every 5–7 days, at most two a week; one report prediction per touch | Nurture by email only for people who engaged or consented. For everyone else, LinkedIn content and retargeting ads |
| 11 | **Reverse funnel maths and "our Pipedrive rates replace benchmarks"** | The funnel page (v1, Phase 3) computes our own stage rates and the volume each quarter's target needs (6.5) |
| 12 | **Champion job changes** (past client engineering leaders joining peer firms) | Moves up to Phase 1, matching the evidence (2.4) |
| 13 | **Account expansion (the 3×3 matrix) and 24/7 account intelligence** | Signals at client accounts go to the account owner as **expansion cards**, not outreach (5.1, A6) |
| 14 | **Discovery call → follow-up and proposal draft in minutes**, with recording consent | Bluedot meetings already reach the platform. Add a follow-up and proposal outline drafted from the summary, which the owner checks (4.3) |
| 15 | **Overlapping campaign waves** to smooth lead flow | Evergreen campaigns (v1, 5.7) give a steady daily flow instead of waves |
| 16 | **Visibility in AI search:** ask ChatGPT, Claude and Perplexity how they describe us; question-and-answer blocks; `llms.txt` | A cheap side task with a quarterly check. Chatbots now shape shortlists (2.3) |
| 17 | **Win/loss research:** interview buyers, including lost deals; mine Pipedrive and call notes | Lost reasons and meeting summaries feed play tuning each quarter |

### 6.3 Adjust: good ideas set wrong for our situation
| The deck says | Evidence, law or the platform says | Adjust to |
|---|---|---|
| 4–5 emails over 14–21 days; 30–50 sends per mailbox a day | Replies fall after the third follow-up and unsubscribes rise (Hunter); follow-ups raise opt-outs (2.5); about 30 new people per inbox a day is the safe norm; we already have more unsubscribes than replies | **3 emails, a 4th only if it brings something new.** Keep the deck's idea of the asset in email 3 (Belkins: step 3 brings about a third of email meetings). **At most 30 new people per inbox a day** |
| Cold email at the bottom of the funnel with a direct offer (the MCP server template) | Pitching in cold email cuts replies by up to 57% (Gong); a specific offer works only when the need is defined (2.5). The deck itself says "for a warmed-up list only" | **Cold:** observation → implication → interest question. **Offer email:** only to contacts who engaged, consented or replied, or after a defined-need signal |
| Email opens and clicks as personal signals | Open tracking lowers replies (7.4% vs 4.4%, Hunter); Apple Mail Privacy Protection makes opens meaningless | **Drop opens.** Use replies, downloads, sign-ups and company-level visits |
| ICP status: 02 Digital Commerce **research only**; 03 Enterprise Software **build next** | `icp.py` treats commerce as an active priority-3 segment, and v1's fit gate let `fs`, `software` and `commerce` into the automatic lane | **Follow the deck.** Automatic lane: Financial Services now; Enterprise Software once its proof asset is approved; Commerce and Specialist manual only, with a dated trigger and approved proof; Banks on the strategic track (Decision 7) |
| LinkedIn steps through Linked Helper *or* lemlist | LinkedIn's User Agreement bans tools that automate activity and restricts the accounts involved. In consent countries a seller's own profile is our main lawful route, so losing it costs more than the time saved. One suppression list, one sequence and caps across channels still argue for lemlist over a second tool | **lemlist, with LinkedIn steps marked as manual.** lemlist then creates a task, and the seller sends the invitation or message by hand from their own profile. Set this before a campaign launches: lemlist sends a step automatically if it is switched to manual after launch. Blank invitations by default, at most 80–100 a week per profile, profile improved first (as the deck says) |
| Benchmarks: 2–5% reply, 1.5–3% positive, 0.34–0.87% meetings per contact | The deck labels them external and unverified | Starting values only. The holdout and our own rates replace them in Phase 3 |
| Norway needs consent; Finland "only with a documented role link" | `email_rules.yaml` already treats the two alike: consent for a personal address, while a generic role address (info@, sales@) may be emailed with an opt-out. The engine writes only to named people, so for us both work as consent countries | **Keep the rules.** Counsel confirms both, and whether Finland's role link allows more. Check the static Nordics campaigns for Danish contacts and for Norwegian and Finnish personal addresses (Phase 0) |
| "Gated workshop waitlist: SQL conversion close to 100%"; "hard qualification at entry doubles the close rate" | Each comes from one anonymised source | **Test them; do not plan on them.** The paid entry offer is still worth testing (5.1, A4) |
| 10–14 touchpoints before a buyer is ready | Our caps allow at most 6 direct touches in 30 days and 10 in 90 (3.4) | The 10–14 touches include one-to-many content: posts, ads, webinars, events. **The caps apply only to one-to-one touches** |

### 6.4 Drop: the risk outweighs the value
- **Sorting prospects' profile photos by dress style to pick ad creative** (the Clay vision model).
  - It means automated profiling of people's images, which they would not expect. Under GDPR it needs a lawful basis and an Art. 14 notice.
  - Collecting LinkedIn photos breaks LinkedIn's terms.
  - Senior engineering buyers who found out would not take it well.
- **An AI video avatar on the website** (the deck already flags the risk).
  - Since 2 Aug 2026 an AI that talks to visitors must say it is an AI (EU AI Act Art. 50).
  - Revisit only after the basics work.
- **Person-level website visit tracking in the EU.** The deck itself limits this to company level. Keep it that way.
- **Unverified numbers in templates** ("cuts time by 15%", "9 out of 10 teams"). The deck flags these too. `brand_check.py` already blocks any number that is not in `brand_claims.yaml`.

### 6.5 What the decks' numbers mean for the plan
**Starting inputs (3 Dec 2026):**
- 8,396 contacts in our core markets (13,017 in all);
- 1,941 buying signals logged in November;
- 30+ report downloads.

**Reverse funnel, using the deck's example of 2 new clients a quarter and its benchmark rates:**

2 clients ← 8 opportunities (25% win) ← 40–53 meetings (15–20% become an opportunity) ← **about 4,600–15,700 people contacted** (0.34–0.87% meetings per contact).

**Our live rate today is 0 meetings from 1,379 people** (v1, 2.3). Two conclusions, both judgement:
1. **Cold outreach alone will not hit the target.** At benchmark rates it needs several thousand new people a quarter. Most of our core-market contacts are in consent countries where cold email is closed.
   - The warm lanes must carry a large share: champions, introductions, lead magnet, events, partners and existing clients.
   - Signal-led outreach is the precision tool, not the whole funnel.
2. **The rates have to move before the volume.** Sending more of today's emails would mostly add unsubscribes. Section 5 is about moving the rates.

---

## 7. What changes in the v1 design

v1's eight steps stay: fit gate → play → people → channel → draft → queue → push → learn. This section lists only what changes.

### 7.1 Fit gate (v1 5.1)
1. **Segments follow the decks** (Decision 7):
   - **Automatic lane:** 01 Financial Services.
   - **03 Enterprise Software** joins once its proof asset is approved in `brand_claims.yaml`.
   - **02 Digital Commerce and 04 Specialist:** manual cards only, with a dated trigger and approved proof.
   - **05 Banks:** the strategic track. The card is a seller task to map the buying group and the supplier route, never an automatic sequence.
   - **Poland:** banks only. The decks and `icp.py` agree, except that `icp.py` also lists AdTech/MarTech, which is research-only anyway.
2. **The relationship verdict (3.4)** replaces "not contacted in the last 90 days".
3. **Three checks from the decks' "Don't pursue" list are added:**
   - **Procurement is the only contact found:** a manual card, "find the problem owner".
   - **A subsidiary that cannot buy on its own:** routed to the parent. A seller sets a flag on the account.
   - **A conflict with an existing client:** checked against a client-conflict list kept by sales leadership.
4. **Correction to v1.** The hiring rules name NEG-02 (layoffs or a hiring freeze), but NEG-02 has no detector yet (signal map, backlog C), so it never blocks anything. The negative rules that can fire today are:
   - NEG-03: an existing contract covers the scope;
   - NEG-05: the supplier panel is closed;
   - NEG-06: the programme is cancelled or paused;
   - NEG-07: an acquisition is pending;
   - NEG-12: an ownership conflict.

   The decks treat a hiring freeze as a weak second signal, not a block.

### 7.2 Play cards (v1 5.2): each card gets an offer, an asset and an offer style
The offers are the Growth Playbook's. "Defined need" means the buyer has already named the work, so a concrete offer is welcome; otherwise lead with an insight (2.5).

| # | Card | Triggers | Offer | Entry offer | Asset for step 3 | Style |
|---|---|---|---|---|---|---|
| 1 | Hiring is the bottleneck | CAP-01, CAP-03, CAP-04 (stack of 2+) | Staff Augmentation tied to a delivery date | none (a short trial is the natural first step) | A case study matched on sector and size (Kumar 2013) | Defined need when a role has been open 60+ days; insight otherwise |
| 2 | Contract roles on a named system | CAP-02, SRC-06 | Staff Augmentation or Team Extension | none | Matched case study | Defined need |
| 3 | New technology leader | MAN-01 | AI-Assisted Engineering, or a first-100-days workstream | Rapid AI Prototyping (paid, scoped by Delivery) | A short point of view: a challenge, not a capability list (Whitelane's top complaint) | Insight |
| 4 | Platform chosen or programme dated | SRC-05, PRG-01/03/04/06/08/11, COM-05; later REG-01 and PRG-15 (5.2, O6) | Product Development / Team Extension for a defined module | Evidence review (banks) or a scoped workshop | Integration case study | Defined need |
| 5 | Pre-tender and supplier entry | SRC-07, SRC-01/02/03; later REG-06 (5.2, O6) | As the tender's lots | none | The supplier pack: security, compliance, DORA readiness, references (5.1, A5) | Defined need, formal |
| 6 | Funding or new market with a stated build | COM-01 (+1 family), COM-03, COM-04 | Team Extension / Product Development | Rapid AI Prototyping | Report chapter or case study | Insight |
| 7 | **New:** AI from pilot to production | CAP-05 (AI roles), AI programmes with a named owner | AI Solutions & Integration | Rapid AI Prototyping | AI Banking Report 2027 (FS) | Insight |
| 8 | **New:** Champion moved | REL-03 extended to past Pipedrive contacts at clients and won deals | What they bought from us before | none | Their own past project | Warm: a personal note from the colleague who knew them |
| 9 | **New:** Engaged and triggered | Any core signal + REL-01, REL-02, REL-07 or REL-08 (5.1, A1) | The card's own offer | The card's own entry offer | — | Offer email allowed (they engaged) |

Each card also states its **research round** (6.2, #8). A card's automatic sending turns on only after its manual pilot has met the gate in 8 (Phase 1).

### 7.3 People (v1 5.3)
- **Warm before cold.** Alumni, past champions and people a colleague knows, found through the ledger (3.4), come before any cold persona.
- **Then the champion,** the person who owns the problem, as both the decks and Gong's executive-reply data suggest.
- **The economic buyer** only through the champion, or after 7 days with no reply, on a different channel.
- **Procurement, risk and security** (banks above all) get the supplier pack and a clear process answer, never a cold pitch. They are never the only contact.

### 7.4 Channel router (v1 5.4)
1. **The warm lane.** Consent captured on our forms (report, webinar, event) is written to the person automatically, naming the form. Email is then allowed in every country (5.1, A2).
2. **LinkedIn first in consent countries, done by hand.** LinkedIn steps are marked as manual in lemlist, so each one becomes a task the seller completes from their own profile. LinkedIn bans automation tools and restricts the accounts involved (5.3, R11). The account is on an email-only plan today, which is why no LinkedIn steps have ever run; check whether that plan allows manual LinkedIn steps before buying multichannel seats (Decision 12).
3. **Norway and Finland stay as they are** in `email_rules.yaml`: consent for a personal address. Counsel confirms both, and settles whether Finland's role link allows more.
4. **Phone:** counsel's review (v1 Phase 0) still decides DE, AT, CH and PL calls.

### 7.5 Draft (v1 5.5)
- **3 emails.** A 4th only when it brings a new asset. The asset goes in email 3.
- **The offer style is set by the card** (7.2).
- **A person owns every message:**
  - AI drafts it;
  - the owner edits and sends in their own name;
  - edit distance is tracked per card, and recurring edits feed back into the angle text.

### 7.6 Ready to send (v1 5.6)
- **Each card now also shows:**
  - the relationship verdict and strength;
  - the warm path (who knows the person);
  - the offer and entry offer.
- **Replies come into the same queue, at the top,** sorted by the reply router (4.3), with a one-working-hour target (2.5).

### 7.7 Push (v1 5.7)
- **Turn on lemlist's team rules of engagement.** All are off today (read 4 Dec 2026):
  - **one active campaign per person:** closes gap 1 in 3.3, for campaigns built directly in lemlist too;
  - **a forced unsubscribe link in every email;**
  - **team exclusion lists,** fed by the platform: clients, open deals, suppressed people, partners and rival sellers. This blocks them in every campaign, including ones built outside the platform.
- **Register the lemlist webhook.** None is registered, so replies, bounces and unsubscribes reach the platform only through the hourly read-back.
- **Connect replies to Pipedrive.** lemlist is not connected to Pipedrive. The platform writes reply, meeting and opt-out activities itself, the same day, under a standing approval for that one narrow kind of write (Decision 10).

### 7.8 Learn (v1 5.8)
- **The holdout is pooled across quarters** (2.7). Phase 3 gives a direction; proof comes later.
- **A "Source" field on every deal,** and the question "How did you hear about us?" (3.6).
- **Our own stage rates replace the decks' benchmarks** in the reverse funnel (6.5).
- **Each quarter, lost reasons and meeting summaries are read** for win/loss patterns (6.2, #17).

---

## 8. Updated action plan

**The principle:**
- **Automate the plumbing now:** detection, matching, the relationship check, drafting, reply routing and logging. It is cheap, safe and saves seller time.
- **Automate the decision to send one play at a time,** and only after its manual pilot has met the gate below. Three reasons:
  - your decks say to validate by hand first;
  - the evidence cannot yet prove that signal outreach lifts results;
  - today's live rate is 0 meetings from 1,379 people.

**The graduation gate (J).** A play moves from manual to automatic sending in one country group when its pilot has, after at least 100 people or 6 weeks, whichever comes later:
- positive replies at or above 2% of people contacted;
- positive replies at or above unsubscribes;
- at least one meeting held;
- bounces under 2% and no spam complaint.

A play that misses the gate gets one rewrite and one more round, then is dropped or kept manual.

### Phase 0: fix what is live (week 1, mostly settings)
v1's six items stand:
1. Pause the 12.5%-bounce Global campaign.
2. Pause the DACH and Poland email campaigns.
3. Turn tracking off and check SPF, DKIM and DMARC.
4. Counsel review.
5. Verify the lemlist API.
6. Record a baseline.

Add:

7. **Turn on lemlist's three team rules:**
   - one active campaign per person;
   - a forced unsubscribe link;
   - exclusion lists, seeded from the platform with clients, open deals, suppressed people, partners and rival sellers.
8. **Register the lemlist webhook,** so replies arrive in minutes, not after the hourly read-back.
9. **Clean up the sending setup.** Today there are 20 mailboxes on 10 lookalike secondary domains, all in one seller's name, sending up to 40 emails a day each. lemwarm (synthetic warm-up) runs on 6 of them.
   - **Check all 10 domains against the Heatwave blocklist, then switch synthetic warm-up off** (4.4).
   - Retire any domain that looks like a typo of our brand. A bank's security team is trained to treat those as phishing.
   - Check that every domain redirects to our website and has DMARC.
   - Plan a mailbox per seller, so the owner sends in their own name.
   - Add the platform's own pause rules (4.4). Do not rely on lemlist's defaults.
10. **Check the static Nordics campaigns against our own country rules.** Under `email_rules.yaml`, Denmark needs consent, and so do personal addresses in Norway and Finland. Campaigns built directly in lemlist skip that check. Remove those people or pause the campaigns, as with DACH and Poland. Counsel confirms the Norway and Finland wording.
11. **Give every one of the 30+ AI Banking Report downloaders a personal follow-up from the account owner this week.** They are the warmest people we have.
12. **Check the report form.** It needs a separate, unticked box for marketing consent, not a condition of the download, with the purpose stated. Counsel to say whether the CJEU's *Inteligo Media* ruling lets a download count without the box.

**Exit:**
- bounces under 2%;
- nothing running against our own country rules;
- lemlist's team rules on;
- the webhook live;
- the 30+ downloaders followed up.

### Phase 1: the queue, the ledger and two plays by hand (weeks 2–5)
1. **The touch ledger, relationship verdict and caps** (3.4), including the new channels on `contact_interactions`.
2. **Play cards with offer, entry offer, asset and style** (7.2): the model and the editor. Sales leadership writes the angles and confirms the offers.
3. **The `signal_match` lane and the Ready to send queue** (v1 5.6), now showing the verdict, the warm path and the offer.
4. **The reply router** (4.3): every reply, meeting and opt-out written to Pipedrive the same day (Decision 10).
5. **The warm lane** (5.1, A2): form consent recorded automatically; downloads and sign-ups as signals.
6. **Champion moves (card 8),** moved up from Phase 2.
7. **Tags on every enrolment, and the deal "Source" field.**
8. **Two pilots by hand** (Decision 8):
   - **card 8, Champion moved:** warm, every market, through whichever channel the country allows;
   - **card 1, Hiring is the bottleneck:** cold, Financial Services, UK and Sweden by email.

   Each runs its research round first (6.2, #8). Sellers write or edit every message.

**Exit:**
- the queue fills every day without anyone starting it;
- the ledger blocks double sequencing;
- replies reach Pipedrive the same day;
- both pilots have at least 100 people or 6 weeks of data for the gate.

### Phase 2: channels, markets and graduation (weeks 6–9)
1. **The channel router with LinkedIn steps and call tasks, all done by hand.** LinkedIn steps are marked as manual before each campaign launches, so the seller acts from their own profile (7.4). Confirm the lemlist plan first (Decision 12). Countries switch on as counsel clears them.
2. **The persona engine,** with a capped Apollo search (v1).
3. **Opt-in import of sellers' LinkedIn connections** for warm-path suggestions (3.5). Test lemlist's Warm Intros agent on Tier 1 accounts: it is in beta on our account, costs 100 credits per lead found, and runs in manual review.
4. **Art. 14 notices and suppression across channels** (v1).
5. **Expansion cards** for client accounts (5.1, A6).
6. **Graduation.** Pilots that pass the gate start sending automatically after the owner approves. The other cards start their own manual pilots, two at a time.

**Exit:** every market has a lawful default route, and at least one play sends automatically under the gate.

### Phase 3: measure and tune (weeks 10–13)
1. **The pooled holdout and the funnel per card and rule** (v1). Our own stage rates go into the reverse funnel (6.5).
2. **Card demotion and rule re-weighting** (v1).
3. **The coverage review** before buying any data feed (v1).
4. **The first quarterly win/loss read and the check on how AI search describes us** (6.2, #16–17).

**Exit:**
- a direction on lift;
- our own rates in place of the benchmarks;
- a list of plays to keep, change or stop.

---

## 9. Decisions needed from you
v1's decisions 1–6 stand. Decision 5 (pause DACH, Poland and Global) is still the most urgent.

| # | Decision | Recommendation |
|---|---|---|
| 7 | ICP lanes follow your decks: Financial Services automatic now; Enterprise Software once its proof asset is approved; Commerce and Specialist manual only; Banks on the strategic track. Update `icp.py` to match. | **Yes** |
| 8 | Validate by hand first: pilot cards 8 and 1, and let a play send automatically only after it passes the gate | **Yes** |
| 9 | The warm lane: consent boxes on report, webinar and event forms write consent automatically; counsel checks the wording | **Yes** |
| 10 | A standing approval for the platform to write reply, meeting and opt-out activities to Pipedrive the same day. Deals are still never created automatically. | **Yes** |
| 11 | Turn on lemlist's team rules and register the webhook. Check the domains against Heatwave and switch synthetic warm-up off. Clean up the sending domains and mailbox names. | **Yes, this week** |
| 12 | LinkedIn steps in lemlist for the 1–2 seats covering DACH and the Nordics, always marked as manual, so sellers act by hand and no automation touches their profiles. First check whether the current email plan allows manual LinkedIn steps. If it does not, buy multichannel seats (the decks quote from $99 per seat a month; confirm the price). | **Yes, in Phase 2** |
| 13 | Read colleagues' mailbox headers for the ledger only after written staff notice (2 weeks in Poland) and a data protection impact assessment | **Yes** |
| 14 | Delivery and Finance scope and price the entry offers (5.1, A4): Rapid AI Prototyping, an evidence review for banks, a short review for new technology leaders, and a low-risk start for Staff Augmentation (for example, the first two weeks credited if the client continues). The Growth Playbook's Stage 1 already asks for a paid entry offer | **Yes** |

---

## 10. Sources (new in v2)

v1's sources (its section 9) are not repeated here. Every page was read on 4 Dec 2026. Dates are publication dates where the page shows one. [V] marks vendor or vendor-sponsored sources.

### Buyers and the IT-services market (2.2, 2.3, 5)
- Whitelane Research, IT sourcing study Germany 2026 (19 Nov 2026): https://whitelane.com/germany-2026/
- Whitelane Research, Nordics 2026 (26 Mar 2026): https://whitelane.com/nordics-2026/
- ISG Index EMEA Q3 2026 (12 Oct 2026): https://via.tt.se/pressmeddelande/4590434/demand-for-tech-services-in-europe-continues-to-surge-led-by-ai-driven-infrastructure-spending-in-q3-isg-indextm?lang=en
- ISG, "Incumbency is a double-edged sword" (3 Oct 2023): https://isg-one.com/articles/index-insider-incumbency-is-a-double-edged-sword
- ISG, 1H26 Index recap (10 Jul 2026): https://isg-one.com/articles/index-insider---1h26-isg-index-recap
- IDC, EMEA IT Services Survey, n=700 (blog, 27 Aug 2026): https://www.idc.com/resource-center/blog/how-service-provider-selection-criteria-have-shifted-what-we-learned-and-what-comes-next/
- Deloitte, Global Outsourcing Survey 2024: https://www.deloitte.com/content/dam/assets-zone3/us/en/docs/services/consulting/2024/us-global-outsourcing-survey-2024-report.pdf
- Forrester, State of Business Buying 2026 (21 Jan 2026): https://www.forrester.com/blogs/state-of-business-buying-2026/
- Forrester, "The 95-5 rule is not a rule" (12 May 2025): https://www.forrester.com/blogs/the-95-5-rule-is-not-a-rule-but-its-not-a-myth-either/
- Forrester, trials and proofs of concept as a go-to-market motion (22 Apr 2026): https://www.forrester.com/blogs/proof-is-the-product-how-trials-and-pocs-have-become-a-real-go-to-market-motion/
- LinkedIn B2B Institute, the 95-5 rule [V]: https://business.linkedin.com/it/it/advertise/resources/b2b-institute/b2b-research/trends/95-5-rule
- Google/Bain 2022, via Marketing Dive [V]: https://www.marketingdive.com/spons/the-new-b2b-landscape-a-guide-to-connecting-with-b2b-buyers/636099/
- 6sense 2024 buyer study [V]: https://www.businesswire.com/news/home/20241009142556/en/
- 6sense, Buyer Experience Report 2026 [V]: https://6sense.com/buyer-experience-report-2026
- G2, buyer behaviour 2025 [V]: https://company.g2.com/news/buyer-behavior-in-2025
- Edelman–LinkedIn, B2B Thought Leadership Report 2025 [V]: https://www.edelman.com/expertise/business-marketing/2025-b2b-thought-leadership-report
- Edelman–LinkedIn 2026, via PPC Land (14 Nov 2026) [V]: https://ppc.land/82-of-b2b-buyers-value-thought-leadership-more-as-ai-spreads-edelman-finds/
- Gartner, sellers overrate price (abstract, 6 Jan 2025): https://www.gartner.com/en/documents/6055963
- Gartner, 67% of buyers prefer a rep-free experience (9 Mar 2026): https://www.gartner.com/en/newsroom/press-releases/2026-03-09-gartner-sales-survey-finds-67-percent-of-b2b-buyers-prefer-a-rep-free-experience
- Gartner, 69% turn to reps to validate AI-generated insights (20 May 2026): https://www.gartner.com/en/newsroom/press-releases/2026-05-20-gartner-survey-finds-sixty-nine-percent-of-b-two-b-buyers-turn-to-sales-reps-to-validate-ai-generated-insights
- Gartner, regional factors in vendor engagement (21 Oct 2025): https://www.gartner.com/en/newsroom/press-releases/2025-10-21-gartner-survey-reveals-50-percent-of-non-us-cios-and-technology-executives-anticipate-changes-to-vendor-engagement-based-on-regional-factors
- Gartner, Western European CIOs and local cloud providers (12 Nov 2025): https://www.gartner.com/en/newsroom/press-releases/2025-11-12-gartner-survey-reveals-geopolitics-will-drive-61-percent-of-cios-and-information-technology-leaders-in-western-europe-to-increase-reliance-on-local-cloud-providers
- Gartner, services buyers want more providers (abstract, 2024 survey): https://www.gartner.com/en/documents/5921175
- Gartner, what AI services buyers need: https://www.gartner.com/en/articles/ai-services
- Gartner, IT spending forecasts: worldwide (21 Oct 2026) https://www.gartner.com/en/newsroom/press-releases/2026-10-21-gartner-forecasts-worldwide-it-spending-to-grow-15-percent-in-2027-totaling-7-point-35-trillion ; Europe (24 Nov 2026) https://www.gartner.com/en/newsroom/press-releases/2026-11-24-gartner-forecasts-information-technology-spending-in-europe-to-grow-9-9-percent-in-2027
- HFS Research, application-management contracts (27 Apr 2026): https://www.hfsresearch.com/research/ams-contract-museum-piece/
- Hinge Research Institute, Inside the Buyer's Brain 2018 [V]: https://hingemarketing.com/wp-content/uploads/2018/09/Research-2018-IBB-SecondEdition-ExSumm.pdf
- Clutch, criteria for hiring service providers (7 May 2025) [V]: https://clutch.co/resources/criteria-for-hiring-service-providers
- Responsive, B2B buyer decisions report (16 Oct 2025) [V]: https://responsive.io/blog/2025-b2b-buyer-decisions-report
- Bitkom, IT skills gap (Sep 2026): https://www.bitkom.org/Presse/Presseinformation/IT-Fachkraeftemangel-in-den-letzten-drei-Jahren-halbiert
- Just Join IT, salary report 2026: https://justjoin.it/salary-report/salary-statistics
- EPAM, Q3 2026 results (SEC filing): https://www.sec.gov/Archives/edgar/data/0001352010/000135201026000048/exhibit99_q3x2026.htm
- Endava, Q3 FY2026 results: https://www.barchart.com/story/news/2060205/endava-announces-third-quarter-fiscal-year-2026-results
- Google, DORA report 2025: https://blog.google/technology/developers/dora-report-2025/

### Relationships, messages and AI-written copy (2.4–2.6)
- Somaya, Williamson & Lorinkova, Academy of Management Journal 2008: https://pure.psu.edu/en/publications/gone-but-not-lost-the-different-performance-impacts-of-employee-m/
- Carnahan & Somaya, Academy of Management Journal 2013 (university summary): https://news.illinois.edu/study-for-a-competitive-edge-keep-an-eye-on-your-competitions-ex-employees/
- Broschak 2004 and Broschak & Block 2014: https://experts.arizona.edu/en/publications/managers-mobility-and-market-interface-the-effect-of-managers-car/
- Kumar, Petersen & Leone, Journal of Marketing 2013, business reference value: https://pure.psu.edu/en/publications/defining-measuring-and-managing-business-reference-value/
- Sahni, Wheeler & Chintagunta, Marketing Science 2018 (summary): https://www.chicagobooth.edu/review/open-name-why-personalized-email-subject-lines-work
- Lambrecht & Tucker, Journal of Marketing Research 2013: https://dspace.mit.edu/handle/1721.1/88160
- Göritz & Crutzen, reminders meta-analysis, 2012: https://cris.maastrichtuniversity.nl/en/publications/reminders-in-web-based-data-collection-increasing-response-at-the/
- Damgaard & Gravert, Journal of Public Economics 2018: https://econpapers.repec.org/RePEc:eee:pubeco:v:157:y:2018:i:c:p:15-26
- Oldroyd, McElheran & Elkington, HBR 2011: https://hbr.org/2011/03/the-short-life-of-online-sales-leads
- Dubé & Xu 2026 (summary): https://www.chicagobooth.edu/review/2026/july/ai-is-coming-marketing-department
- Schilke & Reimann, OBHDP 2025: https://ideas.repec.org/a/eee/jobhdp/v188y2025ics0749597825000172.html
- Coman & Cardon 2025 (summary): https://news.ufl.edu/2025/08/writing-ai-work/
- Krakowski et al., Management Science 2025 (summary): https://www.hhs.se/news/sse/2025/ai-that-fits-your-personality-boosts-sales-meetings-by-40-percent-new-study-shows/
- Gurol-Urganci et al., Cochrane review of text-message reminders, 2013: https://pubmed.ncbi.nlm.nih.gov/24310741/

### Relationship tracking, LinkedIn and sequencer rules (3, 7.4)
- LinkedIn Connections API (restricted to approved developers): https://learn.microsoft.com/en-us/linkedin/shared/integrations/people/connections-api
- LinkedIn, downloading your data (Connections.csv): https://www.linkedin.com/help/linkedin/answer/50191
- LinkedIn, prohibited software and extensions: https://www.linkedin.com/help/linkedin/answer/a1341387
- LinkedIn Sales Navigator, supported CRMs: https://www.linkedin.com/help/linkedin/answer/68183
- lemlist, "is in my LinkedIn network" condition: https://help.lemlist.com/en/articles/13673162-build-smarter-linkedin-sequences-with-the-is-in-my-linkedin-network-condition
- lemlist, mark steps as manual: https://help.lemlist.com/en/articles/10301600-mark-steps-as-manual
- lemlist, manual tasks in a sequence: https://help.lemlist.com/en/articles/5017366-how-to-add-and-manage-manual-tasks-in-a-sequence
- lemlist, pause a company's other leads when one engages: https://help.lemlist.com/en/articles/13338246-how-to-pause-a-campaign-when-one-lead-from-a-company-engages
- lemlist, unsubscribe links and do-not-contact: https://help.lemlist.com/en/articles/4452779-how-to-add-and-manage-unsubscribe-links
- lemlist, views and lists as exclusion lists: https://help.lemlist.com/en/articles/18172851-what-s-new-views-and-lists
- HubSpot, one sequence per contact: https://knowledge.hubspot.com/sequences/enroll-contacts-in-a-sequence
- Outreach, "not contacted within" ruleset: https://support.outreach.io/support/solutions/articles/159000425941
- Pipedrive, email privacy and sharing: https://support.pipedrive.com/en/article/email-privacy-and-sharing-emails-in-pipedrive
- Gmail API scopes (`gmail.metadata`): https://developers.google.com/workspace/gmail/api/auth/scopes
- Microsoft Dynamics 365, relationship analytics scoring: https://learn.microsoft.com/dynamics365/sales/relationship-analytics-kpi-calculations
- The Swarm, connection strength [V]: https://help.theswarm.com/en/articles/8117404-how-is-connection-strength-calculated
- Commsor, Warm Intro Gap report [V]: https://www.commsor.com/guide/warm-intro-gap-report

### Employment, privacy and marketing law (3.7, 6, 7.4, 8)
- EDPB Guidelines 1/2024 on legitimate interest, v2.0: https://www.edpb.europa.eu/system/files/2026-11/edpb_guidelines_202401_legitimateinterest_v2_en.pdf
- Article 29 Working Party, Opinion 2/2017 on data processing at work: https://ec.europa.eu/newsroom/article29/items/610169
- Poland, monitoring work email (Labour Code art. 22³): https://www.ecovis.com/poland/?p=2807 ; https://www.parp.gov.pl/component/content/article/83370:monitoring-pracodawcy-kontrola-poczty-sluzbowej-pracownika-i-inne-formy-monitoringu
- Poland, UODO on notice before monitoring (via JD Supra): https://jdsupra.com/legalnews/polish-data-protection-authority-54178/
- Germany, Federal Labour Court 1 ABR 31/19 (23 Mar 2021), works-council co-determination for email software: https://www.bundesarbeitsgericht.de/wp-content/uploads/2021/07/1-ABR-31-19.pdf
- Poland, Art. 398 of the Electronic Communications Law (prawo.pl): https://www.prawo.pl/biznes/zgody-marketingowe-i-kontakty-handlowe-co-mowi-prawo-komunikacji-elektronicznej
- Germany, UWG §7 applied to B2B email, LG Nürnberg-Fürth (21 Sep 2022): https://www.gesetze-bayern.de/Content/Document/Y-300-Z-GRURRS-B-2022-N-36507
- Germany, BGH VI ZR 225/17 (2018): a feedback request by email counts as advertising
- UK ICO, business-to-business marketing under PECR: https://ico.org.uk/for-organisations/direct-marketing-and-privacy-and-electronic-communications/business-to-business-marketing/
- UK ICO, the right to object: https://ico.org.uk/for-organisations/uk-gdpr-guidance-and-resources/individual-rights/individual-rights/right-to-object
- Fieldfisher, EU e-marketing requirements (Jan 2024): https://res.cloudinary.com/fieldfisher/image/upload/v1706627634/PDFs/EU_e-marketing_requirements_-_January_2024_lqpl6s.pdf
- CJEU, *Inteligo Media*, C-654/23 (13 Nov 2025), the soft opt-in for free accounts (law-firm summary): https://www.taylorwessing.com/en/insights-and-events/insights/2025/11/european-court-of-justice-backs-the-advocate-general

### EU AI Act (2.6, 4.6)
- Art. 50 (transparency) and Art. 3 (definitions): https://artificialintelligenceact.eu/article/50/ ; https://artificialintelligenceact.eu/article/3/
- European Commission, guidelines on Art. 50 (20 Jul 2026): https://eur-lex.europa.eu/eli/C/2026/6005
- DLA Piper on those guidelines (10 Aug 2026): https://www.dlapiper.com/en/insights/publications/2026/08/the-eus-new-guidelines-on-ai-transparency
- Code of Practice on AI-generated content (10 Jun 2026): https://digital-strategy.ec.europa.eu/en/policies/code-practice-ai-generated-content
- Regulation (EU) 2026/1744 (OJ, 24 Jul 2026): https://eur-lex.europa.eu/eli/reg/2026/1744/oj
- Cloud Security Alliance, the Art. 50(2) deadline (21 Sep 2026): https://labs.cloudsecurityalliance.org/research/csa-research-note-eu-ai-act-article50-watermarking-deadline/
- Council approval of the AI Act simplification (30 Jun 2026): https://eeas.europa.eu/delegations/chile/artificial-intelligence-council-gives-final-green-light-simplify-and-streamline-rules_en
- EBA, AI Act implications for EU banking (Nov 2025): https://www.eba.europa.eu/sites/default/files/2025-11/d8b999ce-a1d9-4964-9606-971bbc2aaf89/AI%20Act%20implications%20for%20the%20EU%20banking%20sector.pdf

### Automation, deliverability and testing (4)
- Vercel, what we learned building agents (6 Nov 2025) [V]: https://vercel.com/blog/what-we-learned-building-agents-at-vercel
- Tom Tunguz on Vercel's AI sales agents (30 Nov 2025): https://tomtunguz.com/vercel-ai-sales-agents-jeanne-grosser/
- LangChain, how we built our GTM agent (9 Mar 2026) [V]: https://www.langchain.com/blog/how-we-built-langchains-gtm-agent
- SaaStr, six months of AI SDRs: https://www.saastr.com/6-months-of-ai-sdrs-whats-worked-how-they-brought-in-1m/
- Sales.co, "Personalization no longer matters", 1.28M emails (27 Sep 2026) [V]: https://sales.co/research/personalization-no-longer-matters
- TechCrunch on 11x (24 Mar 2025): https://techcrunch.com/2025/03/24/a16z-and-benchmark-backed-11x-has-been-claiming-customers-it-doesnt-have
- Anthropic, reducing hallucinations [V]: https://platform.claude.com/docs/en/test-and-evaluate/strengthen-guardrails/reduce-hallucinations ; citations: https://platform.claude.com/docs/en/build-with-claude/search-results ; structured outputs: https://platform.claude.com/docs/en/build-with-claude/structured-outputs ; pricing: https://platform.claude.com/docs/en/about-claude/pricing
- Hamel Husain, using LLMs as judges (29 Oct 2024): https://hamel.dev/blog/posts/llm-judge/
- Shankar et al., "Who Validates the Validators?", UIST 2024: https://arxiv.org/abs/2404.12272
- Validity, Heatwave blocklist launch (3 Sep 2026): https://www.validity.com/press-releases/validity-launches-heatwave-blocklist-to-combat-unethical-cold-email-practices-and-synthetic-domain-warming/
- Warmy, what is known about Heatwave (5 Oct 2026) [V]: https://www.warmy.io/blog/product-updates/validitys-heatwave-blocklist-what-we-know-email-deliverability/
- lemlist, bounce thresholds (8 Oct 2026): https://help.lemlist.com/en/articles/4511285-reduce-email-bounces
- lemlist API rate limits: https://developer.lemlist.com/api-reference/getting-started/rate-limits
- Google, email sender guidelines: https://support.google.com/mail/answer/81126 ; spam-rate limits: https://support.google.com/a/answer/14229414 ; the old Postmaster Tools being retired: https://support.google.com/mail/answer/16594218
- Hunter, catch-all addresses: https://hunter.io/email-verification-guide/accept-all-catch-all ; data decay: https://hunter.io/email-verification-guide/email-data-decay ; State of Cold Email 2025: https://hunter.io/the-state-of-cold-email-2025
- ZeroBounce, email list decay 2026 [V]: https://zerobounce.net/email-list-decay
- US Bureau of Labor Statistics, employee tenure (24 Sep 2026): https://www.bls.gov/news.release/archives/tenure_09242026.htm
- Belkins, follow-up statistics [V]: https://belkins.io/blog/sales-follow-up-statistics
- Evan Miller, "How Not To Run an A/B Test": https://www.evanmiller.org/how-not-to-run-an-ab-test.html
- Johari et al., peeking at A/B tests (KDD 2017): https://arxiv.org/abs/1512.04922
- Spotify, choosing a sequential testing framework (Mar 2023): https://engineering.atspotify.com/2023/3/choosing-sequential-testing-framework-comparisons-and-discussions
- Kohavi et al., A/B testing (2023): https://exp-platform.com/Documents/2023-03-11EncyclopeiaMLDSABTestingFinal.pdf
- Unify, outbound holdout design [V]: https://www.unifygtm.com/explore/outbound-incremental-pipeline-alongside-inbound
- Brandur, idempotency keys in Postgres: https://brandur.org/idempotency-keys
- Transactional outbox pattern: https://microservices.io/patterns/data/transactional-outbox.html
- Google SRE Workbook, alerting on SLOs: https://sre.google/workbook/alerting-on-slos/
- Pipedrive, Leads API: https://developers.pipedrive.com/docs/api/v1/Leads
- UserGems, previous champions [V]: https://www.usergems.com/lp-how-much-are-previous-champions-worth-to-your-pipeline
- Challenger, the JOLT research on customer indecision [V]: https://challengerinc.com/losing-to-customer-indecision/

### Conversion levers, procurement and regulated suppliers (5)
- KPMG, Global Third-Party Risk Management Survey 2026, financial services: https://kpmg.com/kpmg-us/content/dam/kpmg/pdf/2026/global-tprm-survey-2026-report-fs.pdf
- Deloitte, DORA survey (Mar 2025): https://www.deloitte.com/lu/en/services/consulting/research/dora-european-survey.html
- TheNextWeb, DORA readiness (20 Mar 2026): https://thenextweb.com/news/dora-compliance-european-financial-firms-not-ready
- DORA Art. 30: https://www.springlex.eu/en/packages/dora/dora-regulation/article-30/
- Delegated Regulation (EU) 2024/1773: https://eur-lex.europa.eu/eli/reg_del/2024/1773/oj/eng ; Delegated Regulation (EU) 2025/532: https://eur-lex.europa.eu/eli/reg_del/2025/532/oj
- Register of Information: CSSF guide https://cssf.lu/wp-content/uploads/CSSF-guide-for-submission-of-RoI.pdf ; Central Bank of Ireland https://centralbank.ie/regulation/digital-operational-resilience-act-dora/reporting-registers-of-information
- ESAs designate critical ICT third-party providers (18 Nov 2025): https://www.esma.europa.eu/press-news/esma-news/european-supervisory-authorities-designate-critical-ict-third-party-providers
- PRA SS2/21, updated 18 Mar 2026: https://www.bankofengland.co.uk/prudential-regulation/publication/2021/march/outsourcing-and-third-party-risk-management-ss
- PRA PS7/26 (18 Mar 2026): https://www.bankofengland.co.uk/prudential-regulation/publication/2026/march/operational-incident-and-third-party-reporting-policy-statement
- FCA PS26/2 (18 Mar 2026): https://www.fca.org.uk/publications/policy-statements/ps26-2-operational-incident-third-party-reporting
- UK Critical Third Parties: MoFo (16 Jul 2026) https://www.mofo.com/resources/insights/260716-uk-announces-list-of-first-critical-third-parties ; GOV.UK https://www.gov.uk/government/news/five-further-critical-third-parties-designated
- BSI, moving to ISO 27001:2022: https://www.bsigroup.com/en-GB/insights-and-media/insights/blogs/transition-to-the-iso-iec-27001-2022-standard
- Advisera, NIS2 Art. 21: https://advisera.com/nis2/cybersecurity-risk-management-measures/
- Clifford Chance, Poland's NIS2 implementation (Mar 2026): https://www.cliffordchance.com/briefings/2026/03/poland--delayed-implementation-of-the-nis2-directive-.html
- GDPR Art. 28: https://gdpr-info.eu/art-28-gdpr/
- Toptal FAQ [V]: https://www.toptal.com/faq
- Clutch, trust ecosystem and AI citations (Aug 2026) [V]: https://clutch.co/resources/clutch-trust-ecosystem-ai ; review attribution: https://help.clutch.co/en/knowledge/client-review-attribution ; buyers and transparent costs (26 Feb 2020): https://clutch.co/press-releases/b2b-buyers-most-concerned-about-transparent-costs-b2b-companies-websites
- TrustRadius, 2026 B2B buying disconnect [V]: https://hginsights.com/news/trustradius-2026-b2b-buying-disconnect-report-reveals-ai-has-changed-how-buyers-research-but-not-what-they-trust/
- Demand Gen Report, content preferences 2022 [V]: https://sb.marketingprofs.com/charts/2022/47199/the-content-preferences-of-b2b-buyers
- Microsoft, Azure Accelerate (7 Jul 2025): https://azure.microsoft.com/en-us/blog/introducing-azure-accelerate-fueling-transformation-with-experts-and-investments-across-your-cloud-and-ai-journey/
- AWS, Migration Acceleration Program: https://aws.amazon.com/migration-acceleration-program/
- Ebsta & Pavilion, GTM Benchmarks 2025 [V]: https://benchmarks.ebsta.com/hubfs/V3%202025%20Benchmark%20Report/gtm_benchmarks_digital_report.pdf
- 10x Banking partners: https://www.10xbanking.com/platform/partners ; Thought Machine partners: https://www.thoughtmachine.net/partners
- LinkedIn ads in the EU: targeting limits (TechCrunch, 7 Jun 2024) https://techcrunch.com/2024/06/07/linkedin-to-limit-targeted-ads-in-eu-after-complaint-over-sensitive-data-use ; company-list targeting https://www.linkedin.com/help/lms/answer/a423102 ; Irish DPC fine (24 Oct 2024) https://www.dataprotection.ie/en/news-media/press-releases/irish-data-protection-commission-fines-linkedin-ireland-eu310-million
- Gong, buyer contacts in won deals (28 Apr 2025) [V]: https://www.gong.io/blog/data-shows-top-reps-dont-just-sell-they-orchestrate-with-ai ; Gong Labs 2024 [V]: https://www.gong.io/resources/labs/the-best-sales-insights-of-2024/
- Outreach, mutual action plans [V]: https://www.outreach.ai/resources/blog/how-to-use-mutual-action-plans
- Loopio, RFP trends: 2025 https://link.loopio.com/hubfs/loopio-trends-report-2025-digital.pdf ; 2026 https://loopio.com/trends-report/ ; writing (2023) https://loopio.com/trends-report/writing [V]
- Clozd, State of Win-Loss 2025 [V]: https://www.clozd.com/guides/2025-state-of-win-loss-report
- Vendelux, event benchmarks [V]: https://vendelux.com/event-marketing/b2b-event-marketing-benchmarks/

### Internal sources
- **Your decks in Google Drive** (read 4 Dec 2026):
  - *The Codest Growth Playbook (Internal)*
  - *Lead Generation Playbook*
  - *AI in B2B IT Sales*
  - *Building High-Converting Sales Funnels in IT Services Companies (20–100M PLN)*
- **The live lemlist account**, read only (4 Dec 2026): team rules of engagement, webhooks, mailboxes and warm-up, campaign statistics.
- **The repository:**
  - `backend/rules/email_rules.yaml`, `signal_rules.yaml`, `signal_verdicts.yaml`
  - `backend/src/ri/icp.py`, `outbound/enrol.py`, `crm/pipedrive.py`, `crm/relationships.py`, `connections/lemlist_sync.py`
  - migrations `0022_outbound`, `0053_user_connections`, `0061_email_consent`, `0088_lemlist_campaign_leads` and `0089_person_emails`
  - `docs/research/buying-signal-map-2026-11-30.md`
