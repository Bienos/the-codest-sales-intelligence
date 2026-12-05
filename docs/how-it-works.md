# How the platform works, and what runs by itself

Updated 27 Nov 2026. The live version of the source and task tables below is **Administration, Sources & data, Data health**, which reads real figures.

## The flow in one line
**A source or workbook, then a page is read, then a quoted claim, then a verified finding, then a buying signal, then a programme, then seven gates, then an opportunity card on Today, then a draft that a second person approves.**

## Where the information comes from
The registry holds 98 sources. On 26 Nov 2026, 70 were live. The rest are internal or search sources used on request, or are waiting for a key, an address or a terms check. Data health shows the live number today.

| Channel | What it reads | How often | Cost |
|---|---|---|---|
| Public tenders | EU (TED), UK Find a Tender, UK Contracts Finder, Poland (e-Zamówienia). Award notices of the last five weeks, for renewals. | Daily | Free |
| News and trade press | About 35 news feeds. A cheap word check skips off-topic articles; the AI reads the rest. | Daily, some every two days | AI tokens |
| Regulators, vendors, integrators | About 29 single pages (their news pages), compared with last time. | Daily or every two days | AI tokens, only when a page changes |
| Job ads | Open job APIs for Sweden and Germany, Austria and Switzerland. Company career pages through the company website checks. | Daily | Free |
| Company websites | An account's own news, careers and supplier pages. The top 25 accounts daily, starred accounts weekly, every other target account in rotation (about 20 accounts a day, so each roughly every six weeks; P1 and P2 accounts never checked go first, at up to 60 a day until all have been checked), and any account on request. | As described | Free; the AI reads changed pages |
| Web search (Exa) | Saved searches, and searches for target accounts that have had no finding for 90 days. Finds pages about companies that no feed covers. Every hit is only a lead: it is queued as a page check. | Daily run | Paid, capped (see below) |
| Page checks | One page, when a seller presses a button or web search finds it. | On request | AI tokens |
| Account lists | The lead-list workbooks (upload, or Google Sheets sync when set up). | On request | Free |
| Lemlist | Replies, opens and opt-outs (read only). | Hourly | Free |

Rules for every page: robots.txt and AI content signals are obeyed, no login is ever used, social networks are not read, and a site that blocks the app is skipped, never worked around. Blocked or broken feeds are listed as such in Data health.

**Pipedrive** deals are read into the app (another round connected it). Every hour, an account linked to a Pipedrive organisation gets its relationship with us from its deals: client, past client, in talks, or a prospect with lost deals. A relationship a person set is never changed.

## What starts what

| Step | What starts it | Runs by itself? |
|---|---|---|
| Scheduler tick | Render cron, every 5 minutes. It only queues work; the worker does it. | Yes |
| Read a source | The scheduler, when the source is live and its interval has passed | Yes |
| Switch a source on | A daily test from the server switches safe public sources on. Sources that need a key, an address or a terms check wait for a person. | Mostly |
| Check company websites | Daily, weekly and hourly rotation lanes | Yes |
| Web search | Once a day, when the Exa key and a monthly cap are set | Yes |
| Read a page, keep only quoted claims | Every source run and page check | Yes |
| Finding, signal, programme, card, score | Every verified finding, straight away | Yes |
| Read a news or regulator feed item with the AI | Only when its title or summary names one of our accounts (name, alias or the name without its legal ending), or names a sector we sell to with a funding, new-leader, vendor, programme, licence or acquisition word. Everything else is kept as seen and skipped for free. Short items are read up to six to one AI call | Yes |
| Company research (profile) | A person presses "Research with Exa", or the scheduler, every hour, for up to three target accounts that got a verified core signal in the last three days and whose profile is missing or older than 90 days, at most 10 a day (`RI_PROFILE_AUTO_PER_DAY`), while automatic web search is under 60% of the month's Exa budget | Yes, for new core signals |
| Web search after a first free signal | Scheduler, every hour: one Exa search (last 30 days: funding, a new technology leader, a programme, a vendor chosen) for a target account whose free signal just fired and that has no core signal, once per company in 30 days, at most 15 a day (`RI_EXA_FOLLOWUP_PER_DAY`). Found pages go through the normal page check | Yes |
| Pause a feed that brings nothing | Scheduler, once a day: a news or regulator feed read for 60 days that cost AI money and brought no verified signal is paused with its reason. An administrator switches it on again in Library, Sources, which also shows each source's cost per signal | Yes |
| Find hard-to-fill roles | Scheduler, once a day: engineering ads at our accounts still open after 60 days, or posted again after an earlier ad for the same role closed (rule CAP-03) | Yes |
| Expire old signals, move programmes on | Scheduler | Yes |
| Daily digest to Slack | Scheduler, only if a Slack webhook is set | If set |
| Import the workbooks | A person uploads them, or Google Sheets sync | Manual unless sync is set up |
| Send an email | Nothing. The platform never sends | Never |
| Add someone to a Lemlist campaign | A seller, then a second person approves. The country email rules are checked when it is requested and again just before the push | Never by itself |
| Approve a draft | A second person | Always a person |

## Suppliers and what is changing
On a company page, **Suppliers and what is changing** shows who the company already buys technology and engineering from, and what is happening to those relationships. It works in layers, strongest first:
1. **Our own records, free and immediate:** suppliers named in verified findings, public IT contract awards where the company is the buyer (with the contract end date, labelled *stated* or *assumed 36 months*), supply events (a vendor chosen, a go-live, a supplier exit, a delay) and the technology named in their open job ads.
2. **"Find suppliers with Exa"** (about ten searches, around 15 US cents, from the interactive part of the Exa budget). Five searches look by who is writing: the supplier's customer stories and press releases, an integrator's or engineering firm's client stories, the company's own partner pages, independent news, and news of a change or problem. A second round then looks at the top three suppliers (an engineering partner first, then an integrator, then a platform): news about the supplier and the company together, and news about the supplier itself (acquired, product retired, cuts, outage).
3. **One AI reading** (a second one after the second round). Every supplier and every happening must quote a page that was really returned, that names the supplier and is about this company. Anything else is dropped and counted.

Each supplier shows how far its evidence can be trusted, by who wrote it: *their own site or an official record*, *press or our verified findings*, or *the supplier's own claim*. A supplier is never called current on evidence older than two years, or on undated evidence that is not official.

**Why this could matter to us** lists plain suggestions worked out by code (not the AI) from the verified items, each naming the tracker rule it relates to (for example a platform implementation under way relates to SRC-05, a contract nearing its end to SRC-03). They are suggestions for a seller, not findings.

The pages behind a supplier or a happening are also queued as ordinary page checks, so the normal pipeline can turn them into findings and signals. The supplier names and categories come from `backend/rules/vendor_lexicon.yaml`, which sales leadership can extend; a name that is not listed is still found and shown as "Other supplier". See `docs/buying-signals-expansion.md` for the thinking behind the signals and what to build next.

## Email rules by country
Before anyone is added to a Lemlist campaign, the company's country is checked against `backend/rules/email_rules.yaml`. Cold email is allowed with an opt-out in the UK and Sweden. Germany, Austria, Switzerland, Denmark, the Netherlands and Poland need the person's prior consent, and Finland and Norway need it for a personal address. A seller records consent on the person's page, with how and when it was given. A country the file does not list, or a company with no country, is held back until it is added. A personal mailbox (Gmail, Hotmail, GMX, WP and the others in the file's `personal_domains`) is held back in every country unless consent is recorded (decision of 5 Dec 2026). The file is a summary of public guidance, not legal advice: sales leadership changes it after counsel confirms. Replies to someone who wrote to us are not checked.

## One account tier
Every account carries one tier, the same on Today, Accounts, Buying signals and its own page. It crosses the lead list's priority (P1, P2, P3) with timing: hot signals or being in talks with us is "now", warm signals "soon", a weak signal "watch". Tier 1 is "Act now" (P1 or P2 with timing now, or P1 with warm signals), 2 "Work this month", 3 "Keep warm", 4 "Monitor". An account with a reason to stop or wait is tier 4. The reason is shown with the badge. It orders work and is not a win probability.

## Plan backwards (Forecast)
Forecast, Plan backwards runs the funnel in reverse. A manager types the clients a quarter needs and reads off the deals each stage must see (won, Commercials, Proposal, SQL, Discovery, MQL), the people outbound has to contact, what inbound brings at its current pace, and the window for the first touches (the quarter less the median days from the entry stage to won). It uses the forecast's own rates, the measured rate blended with the prior by `prior_strength`. Each range is an 8-in-10 range drawn from the same Beta distribution, so a rate that rests on few deals gives a wide range, and a stage with fewer than 20 decided deals is marked "mostly the prior". One rate can be moved to see the volume fall. The sales decks' benchmark rates are shown beside ours, labelled "external, not ours", and never enter our rates. Deals already open are left out; the outlook covers them. Code: `backend/src/ri/forecast/backwards.py`.

## Buying committee (account and person pages)
An account's People tab shows its buying committee in five lanes: champion (owns the problem and brings us in), economic buyer (holds the budget), gatekeeper (procurement, legal, vendor risk), validator (security, compliance, risk) and influencer (engineers, architects, team leads). A person's lane comes first from a seller's correction on their own page, then from the lead list's committee role, then from the job title, read in English, German, the Nordic languages and Polish. The colour groups the lists already use (decision, technical, procurement, influencer) follow from the lane, so the two always agree. Engaged means the person answered: a reply in lemlist or an account sequence, an email to us, a meeting from a connected calendar, or a meeting or call logged as done in Pipedrive. Opens and clicks do not count, and people who asked not to be contacted are counted but not placed. The panel warns, each time with the reason, when there is no champion, when procurement is the only contact, when only one person has answered, and when an open deal is at Proposal or later with fewer than three engaged people (Pipedrive's stage order decides "later"; on-hold and nurture stages do not count). A seller can mark an account "do not pursue", either as a subsidiary that cannot buy on its own or for a conflict with a client, with a reason. The account then shows as tier 4 with that reason everywhere until the hold is lifted. Every correction and hold is in the audit log. Code: `backend/src/ri/committee.py`, `backend/src/ri/icp.py`.

## Offers on every play
Every signal on Today, Buying signals and a company page carries one line: the offer, the first step (an entry offer), the asset and the style of the first message. It comes from the signal's play: `rules/signal_rules.yaml` names the play (`related_play`), `rules/sales_plays.yaml` names the play's offer, entry offer, asset, style and stage, and `rules/offers.yaml` is the one list of what we sell. The offers keep the Growth Playbook's names and triggers: Rapid AI Prototyping, AI-Assisted Engineering, AI Solutions & Integration, Staff Augmentation and Product Development / Team Extension. The entry offers are Rapid AI Prototyping, an evidence review for banks, a short review for a new technology leader and a low-risk start. The interest assets (the AI Banking Report 2027, a tailored landing page, AI skills and MCP tools, a matched case study, the supplier pack) start a conversation and are not offers. Every price and scope reads "to be set" until Delivery and Finance decide. A new technology leader (MAN-01) has its own play, SP-11, with AI-Assisted Engineering and a short review. SP-12, engaged and triggered, waits for the engagement signals and is switched off. A play that names something not in `offers.yaml`, a trigger rule that does not exist, or offer text that fails the brand check (a client name, a number that is not a year, an avoid-list word) stops the loader's check and its test. A signal whose play has no offer says "Offer not set" rather than guess. The opportunity playbook carries the same block. Code: `backend/src/ri/offers.py`.

## Pilots (Outreach)
Outreach, Pilots is where a play is tried by hand before anything is automated. A pilot is registered before it starts: its hypothesis, the play and channel, the linked lemlist campaigns, the pool (everyone emailed in those campaigns, plus accounts, meaning everyone working there, and named people for a pilot run by hand), the gate and a stop rule. From the start date the registration is locked: a change needs a reason, and the before, the after and the reason are kept with the pilot and in the audit log. The figures count people, not events, and opens never count: contacted (the first email in a linked campaign or from a connected mailbox), positive (lemlist's interested flag or a reply a seller marked "interested"; a seller's mark of no, wrong person or out of office takes a positive away), opt-outs, bounces, spam complaints (entered by hand, because lemlist does not report them), meetings held after the person's first touch (a calendar meeting or a Pipedrive meeting marked done, counted once per person and day) and the median days to the first reply. The default gate is the plan's: at least 100 people and 6 weeks, whichever comes later, then positive replies of 2% or more and at or above opt-outs, at least one meeting, bounces under 2% and no spam complaint. A small warm pool, such as "champion moved", is judged on meetings held instead, with no people minimum. Until the minimum is reached every line reads "not yet", except that a meeting held counts at once and a spam complaint fails at once. Every Monday the scheduler writes one row per running pilot with the figures and the gate as they stood at 00:00 UTC; a row is never changed afterwards, and the week's rows go to Slack when a webhook is set. A manager records the verdict (graduate, rewrite once or drop) with what it rests on. Graduating does not switch on automatic sending. Code: `backend/src/ri/pilots.py`, `backend/src/ri/api/pilots.py`.

## Research (Accounts)
Accounts, Research is where sellers log research conversations before writing an offer: market research (LG 11's four questions, ending with "What would be worth €1,000 to you in this area right now?", and its invitation message), win and loss interviews (the decision board's questions) and research before a pilot. Every person and company page has "Log a conversation". Each answer is tagged with what it was about (a pain, how they choose, a gap in the market, a value anchor, an objection, a trigger or a competitor named), can carry a short theme for counting, and can keep one sentence word for word as a quote. The page counts held conversations per audience group (banks, enterprises of 1,000 staff or more, scale-ups) and per script against the target of 10, and lists the themes heard most under each tag with their quotes, filtered by group, script, market and date. The roll-up is plain counting, with no AI. Counts are team-wide; quotes and who said them are shown only for accounts the reader may see. Sales leadership edits the scripts; a change to the wording raises the version, and an answer keeps the question as it was asked. Only business answers are stored. Erasing a person (or deleting them) removes their answers and the conversation's summary; the conversation still counts. Quotes are internal; using one outside needs the speaker's permission. In Germany, Austria and Switzerland the script says to invite on LinkedIn, not by email. "Send to Pipedrive as a note" only asks for an ordinary two-person approval: nothing is written until a second person approves it. Code: `backend/src/ri/api/research.py`, migration `0102_research.sql`.

## Offer matrix (Outreach)
Outreach, Offer matrix is where candidate offers are scored before the entry-offer workshop (Decision 14). Each person scores a candidate from 1 to 5 on strategic fit, dream outcome, likelihood of success, time to result (5: fast), client effort (5: little) and how unique it is, with a sentence on why, and can cite research answers that carry a quote or a value anchor. The table shows per criterion the average, the spread and how many scored; a spread of 2 or more says "Talk about it". Strategic fit comes first (LG 13): a candidate averaging under 3 on it is set aside, whatever its other scores. The value is the average of the other five. A cited quote shows only to people who may see that account, and erasing the person behind it removes it. Plain arithmetic, no AI. The four entry offers start on the matrix. Code: `backend/src/ri/api/offer_matrix.py`.

## Champions (Accounts)
Accounts, Champions lists past champions: the contact on a won or Active Delivery deal in Pipedrive, anyone met on such a deal, the person named as a deal's champion when they work at the client, a champion in an opportunity's buyer roles, and anyone a seller marks. A seller can also say someone is not a champion, which wins over Pipedrive. Each row shows the client, where the person works now, when that was last checked and the colleague who knew them. When a past champion is seen at a target account, the REL-03 signal says so, Today puts it first and suggests a personal note from that colleague, and the client they left shows "A past champion has left" on the client book. A monthly look-up of each past champion's current employer (Apollo's people match, 1 credit when found, 0 when not, at most 100 credits a month) is built but switched off until the cap is agreed; it never looks up a suppressed or erased person, and it writes a new job only as an employment record with its evidence. Code: `backend/src/ri/champions.py`, `backend/src/ri/api/champions.py`.

## Was this useful?
Every buying signal and tender on Today and Buying signals has "Was this useful?" under its evidence. "No" asks why (wrong company, out of date, not our kind of work, job ad not real, already talking to them, no real need). The answer never hides the item. Library, Signals shows per rule how often sellers found it useful and the reasons against it, for tuning the rules. Replies and meetings count for more than these answers.

## Limits on the parts that cost money
- **Exa: $40 a month.** Automatic searches stop at 60% of it ($24). The rest is kept for sellers pressing "Research with Exa" or "Find suppliers with Exa", so those buttons always work.
- **AI: 60 million tokens a month.** Background reading stops at 70%. Sellers' own checks keep the last 30%.
- **Apollo:** subscription credits only. The platform never buys more. The monthly champion look-up has its own cap of 100 credits and is switched off.
- Every paid call is recorded with what it was for (Administration, Usage). Feeds, tender APIs, company pages and job APIs cost nothing to read.

## What Data health shows
- **Every source:** how often it is read, when it was last read and will be next, what it found in 30 days and how much of that is about target accounts, with a plain state such as working, late, failing or no findings.
- **Every automatic task** (scheduler lane): last run, result, next run. Tasks that start work can be paused and some can be run at the next tick. Tasks that keep the data correct cannot be paused.
- **Background jobs** of the last 7 days, with the cause of a failure in plain words.
- **What is waiting:** pages to read, page checks, company names to match.
- **The AI limit used so far** and the 70% line.
- **How big the stored tables are.**

The Library (Reference, Library, Sources) shows the same for sellers in one line per source: what it brought in the last 30 days, how many findings were about target accounts, and a quiet label when a source reads many pages but finds little for our accounts, or is paused after a review.

## Setting up
1. Upload the lead-list workbooks (Administration, Sources & data) so Today has accounts.
2. Look at Data health once a week: failing or late sources first.
3. Optional: a Slack webhook for the digest; a Google service account for hourly sheet sync.

## Known limits
- Scores are provisional weights, not win probabilities.
- PDFs are not read yet.
- German, Polish and Nordic extraction has not been tested against a gold set.
- Tenders mostly come from public buyers that are not our accounts. They appear on the Tenders page, but few become findings about an account.
- Only about a tenth of the target accounts had a finding in the last 90 days when this was written. Rotating company website checks and web search for accounts with no finding are meant to change that.
