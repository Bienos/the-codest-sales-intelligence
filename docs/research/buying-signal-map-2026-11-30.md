# Buying signal map: taxonomy, new signals, and how to show them

Written 30 Nov 2026. It builds on `docs/research/buying-signals-expansion.md` (27 Nov) and `docs/research/buying-signals-research-2026-11-29.md` (29 Nov) and does not repeat them. Nothing in the app changed. The mockups are a design canvas: https://claude.ai/artifact/CpCPKxHj32XtghBBZnZF1T (private until shared; all companies in it are fictional and every number is sample data).

"Judgement" marks a claim with no source behind it. Dates were checked on 30 Nov 2026; items in **bold** in section 5 could not be confirmed.

## 1. What was asked

A buying-signal view that shows, by sector, which signals are firing and which companies show the most of them, a directory of every signal, a way to turn signals into campaigns and messages, and a link into the competitors tab. The seller's list of signals (hiring, capital, product and delivery, stack, regulation, events and relationships) was the starting point; this document expands it and fits it to the rules the platform already runs.

## 2. The taxonomy

### 2.1 Eight families, plus reasons to wait

| Family | Code | The question it answers | Seller's list maps here | Existing rules |
|---|---|---|---|---|
| Capacity | CAP | Are they short of engineers? | 1. Hiring and capacity | CAP-01 to CAP-07 |
| Capital and corporate | COM | Did money or a deal create work? | 2. Capital (funding, expansion) | COM-01 to COM-08 |
| Leadership | MAN | Is someone new setting the agenda? | 2. Leadership transitions | MAN-01 to MAN-05 |
| Programmes and delivery | PRG | Is a dated programme or launch under strain? | 3. Product, delivery and roadmap | PRG-01, 03 to 09, 13, 14, 16 |
| Stack and modernisation | TEC | Is the technology forcing work? | 4. Technology stack | PRG-02, 10, 11, 12, 15 shown here |
| Regulation and compliance | REG | Does a rule force work by a date? | 5. Regulatory and compliance | REG-01 to REG-03 |
| Buying routes and suppliers | SRC | Is there a way in, or a supplier in motion? | 6. Dissatisfaction with an outsourcer | SRC-01 to SRC-10 |
| Relationships and moments | REL | Do they know us, or will we meet? | 6. Events and relationships | REL-01 to REL-07 |
| Reasons to wait | NEG | Should we hold back? | none | NEG-01 to NEG-12 |

Rule IDs stay as they are in `backend/rules/signal_rules.yaml`, so "Was this useful?" history is kept. A family is a display group; some PRG rules show under Stack and modernisation.

### 2.2 Four kinds of evidence

Every signal is also one of four kinds. The kind decides how its weight changes over time, which is the main thing a flat list hides:

| Kind | Meaning | Weight over time | Examples |
|---|---|---|---|
| Fit | Who they are | Flat; ranks a list, never starts a campaign alone | Client of a rival, alumni inside, warm path |
| Trigger | Something happened that creates work | Highest at once, fades over the window | New leader, funding, hiring cluster |
| Timing | A date that forces work | Rises as the date nears, then ends | Tender deadline, contract end, end of support, regulation |
| Engagement | They pay attention to us | Very high, very short | Replies, site visits, an inquiry |

This matches how the signal tools surveyed separate scores: 6sense keeps fit, intent and engagement apart, Bombora scores intent against a rolling baseline, ZoomInfo alerts only when intent rises, and Keyplay makes every weight visible ([6sense](https://support.6sense.com/docs/score-definitions-and-data-inputs), [Bombora](https://surfing.bombora.com/knowledge/what-is-a-company-surge-score-and-what-factors-are-used-to-calculate-it), [ZoomInfo](https://docs.zoominfo.com/docs/signals-insights), [Keyplay](https://docs.keyplay.io/en/articles/9363396-keyplay-score-definitions)). The platform should stay with visible weights: a seller must be able to check every point.

## 3. The directory: 79 signals and 9 reasons to wait

Status: **Live** = an active rule today; **Backlog** = proposed in the earlier docs, not built; **New** = proposed here. Strength is 1 to 3, as in the rule file.

| Code | Signal | Family | Kind | Str. | Window | Status | Main source |
|---|---|---|---|---|---|---|---|
| CAP-04 | Hiring in our stacks | CAP | Trigger | 2 | 45 d | Live | ATS feeds, JobTech, Arbeitnow, justjoin.it |
| CAP-01 | Hiring cluster (3+ roles, one team) | CAP | Trigger | 2 | 45 d | Live | Same |
| CAP-03 | Stalled vacancy (60+ days or reposted) | CAP | Trigger | 1 | 30 d from day 60 | Live | First-seen dates, reposts |
| CAP-08 | Technical debt named in job ads | CAP | Trigger | 2 | 60 d | New | Job ad text classifier |
| CAP-02 | Contract engineering roles | CAP | Trigger | 3 | 30 d | Live | Job feeds |
| CAP-09 | Engineering headcount growth (20%+ in 6 months) | CAP | Trigger | 2 | 90 d | New | Statements, filings, profile counts (looked at, not scraped) |
| CAP-05 | AI roles in production | CAP | Trigger | 2 | 60 d | Live | Job feeds |
| CAP-06 | QA and reliability roles | CAP | Trigger | 1 | 45 d | Live | Job feeds |
| CAP-10 | First hire of a kind (first platform, data, mobile, security engineer) | CAP | Trigger | 2 | 90 d | New | Job feeds against the company's earlier ads |
| CAP-11 | Projects posted on freelance platforms | CAP | Trigger | 2 | 30 d | Cut (30 Nov) | No usable source: Upwork RSS ended Aug 2024, API is approval-only and its terms forbid ongoing monitoring |
| CAP-12 | Agency or integrator ads for their account | CAP | Trigger | 1 | 30 d | Backlog (B6) | Job boards by employer |
| CAP-13 | Engineers say it is hard (reviews mention legacy, on-call, burnout) | CAP | Trigger | 1 | 90 d | New | Glassdoor, Kununu, GoWork by hand; ranks only, never cited |
| COM-01 | Funding with a build use | COM | Trigger | 1–2 | 90 d | Live | Press, SH01, KRS |
| COM-02 | Acquisition with integration or TSA | COM | Trigger | 2 | 180 d | Live | Press, filings |
| COM-03 | New market with a date | COM | Trigger | 2 | 90 d | Live | Press, job ads, new entities |
| COM-04 | New licence for a launch | COM | Trigger | 2 | 120 d | Live | FCA, EBA, ESMA registers |
| COM-09 | Public grant with a software scope | COM | Timing | 2 | Project period | New | PARP lists, Kohesio, Gateway to Research API, CORDIS, Förderkatalog |
| COM-10 | Investment named in results or calls | COM | Trigger | 2 | 120 d | Backlog (B7) | Reports, ESPI/EBI, transcripts |
| COM-06 | New product line | COM | Trigger | 2 | 90 d | Live | Press, product pages |
| COM-07 | Partnership with integration scope | COM | Trigger | 1 | 90 d | Live | Press |
| COM-05 | Enterprise go-live (vendor side) | COM | Trigger | 2 | 60 d | Live | Vendor press |
| COM-08 | Cost programme with a technology scope | COM | Trigger | 1 | 180 d | Live | Results, press |
| COM-11 | IPO or refinancing preparation | COM | Timing | 1 | 180 d | New | Press, prospectus filings |
| MAN-01 | New technology leader (days 30–120) | MAN | Trigger | 2 | Days 30–120 | Live | Press, AP01, KRS, ESPI |
| MAN-02 | Senior engineering role open | MAN | Trigger | 1 | 60 d | Backlog | Job feeds |
| MAN-03 | Head of AI or data created | MAN | Trigger | 2 | 120 d | Backlog | Job feeds, press |
| MAN-04 | Leader names a priority in public | MAN | Trigger | 2 | 90 d | Backlog | Agendas, podcasts, blogs |
| MAN-05 | Reorganised around a programme | MAN | Trigger | 1 | 120 d | Backlog | Press, job ads |
| MAN-06 | Sourcing or vendor manager hired | MAN | Trigger | 1 | 120 d | New | Job feeds (proxy for a private RFP) |
| MAN-07 | New technology mandate on the board | MAN | Trigger | 1 | 120 d | New | KRS, Companies House, reports |
| PRG-17 | Launch deadline announced | PRG | Timing | 2 | Until launch | New | Press, product pages |
| PRG-16 | Delayed programme | PRG | Trigger | 2 | 60 d | Live | Press |
| PRG-18 | Roadmap slip (public roadmap items past their date) | PRG | Trigger | 1 | 60 d | New | Public roadmaps, changelogs, Wayback |
| PRG-19 | Scaling pain (growth plus latency or outages) | PRG | Trigger | 2 | 90 d | New | Status pages, blogs, CrUX |
| PRG-20 | Maintenance drift (fix-only release notes for 2+ quarters) | PRG | Trigger | 1 | 90 d | New | Changelogs, app version history |
| PRG-21 | Reliability incidents (3+ in 30 days) | PRG | Trigger | 1 | 60 d | Backlog (B5) | Statuspage APIs |
| PRG-22 | App rating drop after a release | PRG | Trigger | 1 | 60 d | Backlog | Apple review feed |
| PRG-03 | Digital channel rebuild | PRG | Trigger | 2 | 120 d | Live | Press, job ads |
| PRG-01·04·06·08 | Named finance programme (core, lending, rails, fraud) | PRG | Trigger | 2 | 120–180 d | Live | Press, newsrooms |
| TEC-01 | Framework or language migration | TEC | Trigger | 2 | 180 d | New | Job ads naming both stacks, blogs, repos |
| PRG-12 | End of support for a runtime or platform | TEC | Timing | 2 | −12 months to the date | Backlog (A1) | endoflife.date × job ads, headers, repos |
| PRG-02 | Cloud or data migration | TEC | Trigger | 2 | 180 d | Live | Press, job ads |
| PRG-15 | Platform implementation (Salesforce, SAP S/4, Shopify Plus, commercetools, Guidewire, Mambu) | TEC | Trigger | 2 | 120 d | Backlog | Vendor press, partner directories |
| PRG-11 | API or open-banking rebuild | TEC | Trigger | 1 | 120 d | Live | Developer portals |
| PRG-10 | AI moving to production | TEC | Trigger | 2 | 120 d | Live | Press, job ads |
| TEC-02 | Stack change detected on site or app | TEC | Trigger | 1 | 90 d | New | BuiltWith first/last-detected dates, Wappalyzer, HTTP Archive |
| TEC-03 | New subdomain or environment | TEC | Trigger | 1 | 60 d | New | Certificate transparency (crt.sh); ranks only, never cited |
| TEC-04 | Open-source shift | TEC | Trigger | 1 | 90 d | Backlog | GitHub API, GH Archive |
| TEC-05 | Forced vendor change with a date | TEC | Timing | 2 | Until the date | New | Vendor changelogs × detected stack |
| REG-01 | Deadline applies and they show their own programme | REG | Timing | 2 | −18 months to the date | Backlog | Calendar × the account's own signals |
| REG-04 | Accessibility gap under the European Accessibility Act | REG | Trigger | 2 | 120 d | New | axe-core, Pa11y, Lighthouse on public pages |
| REG-05 | Cyber Resilience Act scope | REG | Timing | 2 | Until 11 Dec 2027 | New | Product catalogues, app stores |
| REG-06 | DORA or NIS2 programme visible | REG | Trigger | 1 | 180 d | New | Job ads, reports |
| REG-07 | E-invoicing mandate applies | REG | Timing | 2 | Until the date | New | Tax authority timetables × country and size |
| REG-08 | Certification push (SOC 2, ISO 27001, HIPAA, GxP, PCI DSS) | REG | Trigger | 2 | 120 d | New | Job ads, trust pages |
| REG-09 | Data residency requirement | REG | Trigger | 1 | 120 d | New | Tenders, contract terms |
| REG-02 | Supervisory finding | REG | Trigger | 2 | 180 d | Backlog | Regulator notices; never cited |
| REG-10 | Security incident disclosed | REG | Trigger | 2 | 90 d | New | Regulator notices, HIBP; never cited |
| REG-03 | Scheme or standard change with test dates | REG | Timing | 1 | Until the test date | Backlog | Scheme timetables |
| SRC-01 | Open tender | SRC | Timing | 3 | Until deadline | Live | TED, FTS, CF, BZP |
| SRC-07 | Tender announced ahead | SRC | Timing | 2 | Up to 12 months | Live | PIN, UK1–UK3, plans |
| SRC-02 | Supplier panel open | SRC | Trigger | 1 | 90 d | Live | Portals |
| SRC-03 | Contract ending | SRC | Timing | 2 | −18 to +3 months | Live | Award notices, renewal radar |
| SRC-04 | Integrator won a programme | SRC | Trigger | 2 | 120 d | Live | Awards, press |
| SRC-05 | Platform vendor signed | SRC | Trigger | 2 | 120 d | Live | Vendor press |
| SRC-06 | Contract engineers requested (MSP/VMS) | SRC | Trigger | 3 | 21 d | Live | Manual |
| SRC-08 | Client of a rival | SRC | Fit | 1 | 24 months | Live | Competitor case studies |
| SRC-09 | Their supplier in trouble | SRC | Trigger | 2 | 120 d | Live | Competitor moves × their clients |
| SRC-10 | Job ad names an outside engineering partner (added 4 Dec 2026) | SRC | Trigger | 2 | Until the ad closes, 90 d at most | Live | Job readers keep the one sentence naming the partner; justjoin.it for our accounts; weekly search on Polish, German and UK job boards |
| REL-03 | Known contact in a new role | REL | Trigger | 3 | 180 d | Live | CRM, mail, profiles |
| REL-06 | Lost deal, new trigger | REL | Trigger | 2 | 90 d | Backlog (A5) | CRM × signals |
| REL-02 | Replied or engaged | REL | Engagement | 2 | 14 d | Backlog (A6) | lemlist |
| REL-01 | Downloaded or attended | REL | Engagement | 3 | 30 d | Backlog | Forms, webinars |
| REL-08 | Visiting our site (company level) | REL | Engagement | 2 | 14 d | New | Dealfront or Snitcher (EU, company level only) |
| REL-07 | Asked us directly | REL | Engagement | 3 | 7 d | Backlog | Inbox |
| REL-09 | At the same event | REL | Timing | 1 | −30 to +14 d | New | Exhibitor and speaker lists |
| REL-04 | Warm path | REL | Fit | 2 | 90 d | Backlog (A4) | CRM, mail, partners |
| REL-10 | Alumni inside | REL | Fit | 1 | 12 months | New | CRM, profiles |
| REL-11 | Budget planning window | REL | Timing | 1 | −4 to −1 months before their year | New | Fiscal year end from reports |

Reasons to wait (unchanged from the tracker, now shown together): NEG-02 layoffs or freeze, NEG-04 own hub, NEG-08 distress, NEG-07 deal pending, NEG-03 integrator covers scope, NEG-05 supplier list cut, NEG-06 programme cancelled, NEG-09 compliance flag, NEG-12 owned by another rep. NEG-02, 04, 08 and 09 still have no detector (backlog C).

Totals: 31 live, 19 in the backlog, 29 new.

### 3.1 Why the new ones earn a place

Each new signal passes the five tests in `docs/research/buying-signals-expansion.md` §5 (dated, scoped, separable, observable, checkable). The ones worth building first, and the evidence:

| Signal | Why | Main false alarm | Evidence |
|---|---|---|---|
| CAP-09 Headcount growth | +38% software purchases at 20%+ growth in about 1M purchases (an enterprise AI-tool purchase showed +46%); talent access is now the top reason to outsource (42%, against cost at 34%) | Growth by acquisition | [Bloomberry 2025](https://bloomberry.com/blog/i-analyzed-1m-software-purchases-to-find-the-strongest-buyer-intent-signals/); [Deloitte 2024 via secondary](https://thearcforth.com/blogs/software-outsourcing-statistics/) |
| CAP-08 Technical debt in ads | The company states its own bottleneck | Boilerplate | judgement |
| TEC-05 Forced vendor change | Hard dates nobody planned for. Shopify script tags stop running 1 Mar 2027; Adobe Commerce 2.4.7 regular support ends 31 May 2027; Heroku went to maintenance-only on 6 Feb 2026; Google Play needs API level 36 from 31 Aug 2026 | Already migrated | [Shopify](https://shopify.dev/changelog/posts/online-store-script-tags-deprecation), [Adobe](https://experienceleague.adobe.com/en/docs/commerce-operations/release/planning/lifecycle-policy), [Heroku](https://www.heroku.com/blog/an-update-on-heroku), [Google Play](https://support.google.com/googleplay/android-developer/answer/11926878) |
| TEC-02 Stack change detected | A stack decision was just made | Marketing tags | [HG Insights (vendor)](https://hginsights.com/blog/how-to-accelerate-deals-with-technographic-intent-triggers/) |
| REG-04 Accessibility gap | The Act has applied since 28 Jun 2025; Carrefour was ordered to comply on 4 Jun 2026 (the Auchan case was dismissed and is under appeal); 95.9% of top home pages fail automated checks | Microenterprises are exempt | [Directive 2019/882](https://eur-lex.europa.eu/eli/dir/2019/882/oj), [WebAIM Million](https://webaim.org/projects/million), [enforcement tracker](https://accessmandate.com/eaa-enforcement-tracker/) |
| COM-09 Public grant | Funded, time-boxed projects where outside services are often eligible costs | Research-only grants | [PARP list](https://www.parp.gov.pl/storage/grants/documents/743/18112026Sciezka-SMART-1_2026---Aktualizacja-nr-1-listy-ocenionych-projektow-Etap-2.pdf), [Gateway to Research API](https://gtr.ukri.org/find-research-and-innovation/getting-started-with-the-gtr-api), [Kohesio](https://kohesio.ec.europa.eu/en/faq) |
| "Unhappy with their outsourcer" (planned as SRC-10, merged into SRC-09; the ID now belongs to the job-ad rule above) | They are already looking | Generic complaints | judgement |
| SRC-10 Job ad names an outside engineering partner | Their own words prove they already pay for outside engineering, and the person hired will manage (and judge) that supplier | A staffing firm, consultancy or software house advertising for a client; the partner may be under a long contract | the ad itself |
| MAN-06 Sourcing manager hired | Banks rarely tender in public; this is a proxy for a private review | Routine vendor admin | judgement (as in the 29 Nov doc, gap 10) |
| REL-08 Site visits | Buyers make first contact about 59% of the way through, so their own research is the first visible step | Partners, job seekers | [6sense 2026](https://6sense.com/buyer-experience-report-2026) |

Also found and worth a later look: Core Web Vitals getting worse (free CrUX API; 0.1 s faster gave +8.4% retail conversions, [web.dev](https://web.dev/case-studies/milliseconds-make-millions)), regulatory sandbox cohorts ([FCA accepted firms](https://www.fca.org.uk/firms/innovation/regulatory-sandbox/accepted-firms)), marketplace or developer-portal launches, enterprise features added to the site (SSO, audit logs, trust centre), and cloud exits ahead of the EU Data Act ban on switching charges from 12 Jan 2027 ([Commission](https://digital-strategy.ec.europa.eu/en/factpages/data-act-explained)). Bought intent data (Bombora, G2) is left out, as before: it cannot be checked by a seller.

## 4. What a buying moment looks like, by sector

These are the recipes the map's side panel shows. They are judgement, to be replaced by measured combinations once outcomes are linked (section 8).

| Sector | Usual combination | Forcing dates to watch |
|---|---|---|
| Banking | A deadline that applies to them + a payments hiring cluster + an incumbent contract ending | Basel 3.1 (1 Jan 2027), EUDI wallet acceptance (24 Dec 2027), AMLR (10 Jul 2027), DORA register (31 Mar 2027) |
| Payments and e-money | A new licence or market + scaling pain + hiring in our stacks | PSD3/PSR (not adopted yet), EUDI wallet acceptance |
| Insurance | Core or claims platform end of support + new CIO + Java roles that stay open | AI Act high-risk for insurance pricing (2 Dec 2027) |
| Lending and credit | Funding + a lending platform programme + contract roles | AI Act high-risk for credit scoring (2 Dec 2027) |
| Wealth and capital markets | T+1 programme + reliability incidents + supplier change | T+1 in the EU and UK (11 Oct 2027) |
| Fintech and crypto | Series A or B + headcount growth + a first platform or data hire | MiCA licences, sandbox cohorts |
| E-commerce and retail | Replatforming + accessibility gap + roles before peak season | EAA (in force), Shopify script tags (1 Mar 2027), Adobe Commerce 2.4.7 (31 May 2027) |
| SaaS and software | Funding + scaling pain + a SOC 2 or ISO 27001 push | CRA (11 Dec 2027) for installable software, EU Data Act (12 Jan 2027) |
| Health and life sciences | Certification push + a new product line + data residency | EHDS (26 Mar 2027; EHR systems 26 Mar 2029), AI Act Annex I (2 Aug 2028) |
| Logistics and mobility | An e-invoicing or integration mandate + a framework migration + a new market | KSeF (small firms 1 Jan 2027), German B2B e-invoicing (2027–28), French (Sep 2026–27) |

## 5. Dated forcing functions, 2026–2028

For `backend/rules/regulatory_calendar.yaml`. The calendar's own rule holds: a person adds each date from the source, never from this table alone.

| Item | Date | Who | Status | Source |
|---|---|---|---|---|
| European Accessibility Act | Applies since 28 Jun 2025; products already in use until 28 Jun 2030 | E-commerce, consumer banking, ticketing, telecoms | Law; **EU infringement cases unconfirmed** | [EUR-Lex](https://eur-lex.europa.eu/eli/dir/2019/882/oj) |
| Cyber Resilience Act | Reporting since 11 Sep 2026; full 11 Dec 2027 | Makers of apps, firmware, installable software | Law | [Commission](https://digital-strategy.ec.europa.eu/en/policies/cra-summary) |
| NIS2 | DE 6 Dec 2025, PL 3 Apr 2026, AT 1 Oct 2026 | Banks, health, digital infrastructure, managed IT | 24 of 27 transposed; **FR result unconfirmed** | [tracker](https://www.resiplan.eu/en/blog/nis2-transposition-tracker) |
| EU AI Act high-risk | Annex III 2 Dec 2027; Annex I 2 Aug 2028 | Lenders, insurers, HR tech, medtech | The delay is law: Regulation (EU) 2026/1744 | [EUR-Lex](https://eur-lex.europa.eu/eli/reg/2026/1744/oj/eng) |
| EUDI wallet | States offer by 24 Dec 2026; regulated private services accept by 24 Dec 2027 | Banking, payments, health, telecoms | Law | [Matheson](https://www.matheson.com/insights/european-digital-identity-wallets-preparing-for-implementation) |
| KSeF (Poland) | 1 Feb 2026 large, 1 Apr 2026 others, 1 Jan 2027 remaining small firms | All Polish VAT payers | Law; **penalty delay to end 2027 is a draft** | [KSeF](https://ksef.podatki.gov.pl/informacje-ogolne-ksef-20/zakres-obowiazkowego-ksef) |
| E-invoicing DE, BE, FR | DE issue from 1 Jan 2027 (over €800k), all 1 Jan 2028; BE since 1 Jan 2026; FR receive and large issue 1 Sep 2026, SMEs 1 Sep 2027 | All B2B | Law (DE and BE from secondary sources) | [French ministry](https://www.economie.gouv.fr/actualites/facturation-electronique-entre-entreprises-coup-denvoi-de-la-reforme) |
| PSD3 / PSR | About 21 months after publication, so likely H2 2028 (judgement) | Banks, PIs, EMIs | Not adopted; Parliament vote expected 14 Dec 2026 | [summary](https://europelicensing.com/guides/psd3-psr-what-changes/) |
| FiDA | none | none | On the withdrawal list: drop it | [tracker](https://www.openbankingtracker.com/blog/state-of-fida-financial-data-access-regulation) |
| T+1 settlement | 11 Oct 2027 in the EU and UK | Brokers, custodians, asset managers | EU adopted; **UK instrument not laid; Swiss date unconfirmed** | [ESMA](https://www.esma.europa.eu/press-news/esma-news/one-year-go-t1-settlement-regulatory-framework-complete-now-lets-make-it) |
| Swift ISO 20022 addresses | The 14 Nov 2026 change was deferred | Banks, PSPs | **New date not set** | [Bank of England](https://www.bankofengland.co.uk/news/2026/august/delay-to-the-november-2026-rtgs-standards-release) |
| DORA register | Data as of 31 Dec 2026, due 31 Mar 2027 | EU financial firms and IT suppliers | Applies | [timeline](https://www.resiplan.eu/en/blog/dora-timeline) |
| European Health Data Space | 26 Mar 2027; EHR system duties 26 Mar 2029 | Health-record software, healthtech | Law | [Commission](https://health.ec.europa.eu/ehealth-digital-health-and-care/european-health-data-space-regulation-ehds_en) |
| UK Basel 3.1 | 1 Jan 2027; trading-book models 1 Jan 2028 | UK banks | Final rules | [PRA](https://www.bankofengland.co.uk/prudential-regulation/publication/2026/january/implementation-of-the-basel-3-1-final-rules-policy-statement) |
| EU Data Act switching | No switching or egress charges from 12 Jan 2027 | Cloud users | Law | [Commission](https://digital-strategy.ec.europa.eu/en/factpages/data-act-explained) |
| AMLR | 10 Jul 2027 | Banks and obliged entities | Law | [timeline](https://deriskhub.com/blog/eu-amlr-timeline) |

Already in the calendar: the AI Act, EUDI wallet, AMLR and PSD3 rows. New for it: EAA, CRA, NIS2, e-invoicing, T+1, DORA register, EHDS, Basel 3.1, Data Act. The calendar only covers banks, payment firms and insurers today; the e-commerce, SaaS, health and logistics rows need new `kinds`.

## 6. How to show it: the six mockups

The canvas has two pages. **v2** (the one to use) follows the app's current layer, `frontend/src/styles/v3.css` plus the sidebar and `signals-calendar-v4.css`: lavender ground with a slow aurora and a faint grid, Instrument Serif titles with the last word in the pink-to-purple italic, Inter Tight text, JetBrains Mono labels, rounded cards with soft shadows, pill tabs and chips, navy primary buttons that turn pink on hover, the real logo from `frontend/public/brand/` unchanged. v1 used the older square Iosevka tokens and is kept only for comparison.

Family colours in v2 come from the brand: Capacity `#F2096E`, Capital `#4253D9`, Leadership `#FF7A45`, Delivery `#8A4FE0`, Stack `#1FA971`, Regulation `#C2189A`, Buying routes `#B87DFF`, Relationships `#0E8FA8`, in that order (it passes the colour-blind checks in that order; orange and lilac need their text label beside them, which every screen gives). Green and teal sit outside the core palette and need the brand owner's sign-off, as `tokens.css` already notes for green. Secondary label text uses `#6B6F99` instead of the app's `#8487AE`, which is under 4.5:1 at 11px.

Motion follows the sign-in page: the aurora drifts over 26 to 32 seconds, content rises in once with a short stagger, lines and rings draw in, numbers count up, the "act now" clients and the live dot pulse slowly, and the change ticker scrolls and pauses on hover. Nothing flashes or loops fast, and all of it stops for people who set "reduce motion".

1. **Signal map.** Sectors down the side, the eight families across, one square per pair, darker when more companies show it; a switch between count and share of the sector; a "wait" column. Picking a square shows what drives it, the top companies by heat and the sector's buying-moment recipe. Under it: the three hottest squares written as fact, meaning and action (the competitor briefing's format), and a "small changes" strip with the feed of everything noticed, because one reposted job means little but five small changes at one company is a pattern.
2. **Directory.** A periodic table of every signal: eight columns, one per family; each square has its code, symbol, strength bars, live count and kind. Dashed squares are not scored yet; pink tags mark new ones. Filters by status and kind. Picking a square shows definition, why, source, window, lead time, false alarm, who to contact and what to say.
3. **Who is lighting up.** Accounts ranked by heat, each with a fingerprint (one square per family, count inside) and a 90-day pulse strip. Side cards: the combinations seen most (these become campaign recipes), rising fastest, and going cold this fortnight.
4. **Account story.** One account's signals on swimlanes by family over 180 days, plus nine months ahead, with each signal's useful window drawn as a bar so a seller sees when it goes cold; the heat broken into signals, convergence, fit and reasons to wait; numbered evidence with grade and source; who to contact, linked to the signals that point at them; the play; and a "safe to say / never say" split.
5. **Campaign builder.** A recipe (must show, either of, sectors, markets, window, leave out), the matching accounts and people, the five-part message frame, a strength ladder that sets how hard to push, and a drafted sequence with variables traced to the signal that fills them; a toggle fills them in for one account.
6. **Competitors tab: their clients.** A new tab beside Moves and Head-to-head. A quadrant of rivals' named clients: heat at the client against pressure on the rival (from confirmed moves). Top right is "act now: be the second supplier". Rival cards show each rival's pressure, its latest move and its clients; a ranked table lists the openings.

Placement: a new "Buying signals" section with Map, Directory, Who is lighting up and Campaign builder, keeping today's list (`/signals`) as a fifth tab; "Their clients" goes into `/competitors`.

## 7. From signal to message

Frame for every message: the signal (one public fact, with its date) → what it usually means for teams like theirs → the offer (the play) → proof (approved assets only) → one small question.

Strength sets how hard to push: 1 = share an insight and ask; 2 = tie the fact to the play and ask for a call; 3 = they are buying now, answer the same day.

Never in a message: a rival's or supplier's trouble, incidents, outages, app reviews, breaches, delays, findings, layoffs, how long a role has been open, subdomains or page changes, a rival's client relationship. These raise an account's rank; they are not things to say. This extends the existing rules on PRG-16, REG-02 and SRC-09.

Timing: answering a reply within 24 hours led to meetings 21.4% of the time against 3.6% after 48 hours ([Prospectio 2026, vendor](https://www.prospectio.ai/data/outbound-benchmarks-2026)); engagement signals should page the owner, not wait for a digest.

## 8. Build order

| Step | What | Effort | Notes |
|---|---|---|---|
| 1 | Add `family`, `kind` and `window_shape` (fading, rising-to-date, flat, spike) to each rule in `signal_rules.yaml`; show families on today's list | S | No new data |
| 2 | Signal map and Who is lighting up, from `signals` and `account_scores` | M | The convergence bonus already exists in `scoring.py` |
| 3 | Directory page from the rule file plus counts | S | Text from this doc |
| 4 | "Their clients" tab from SRC-08 and SRC-09 | S | Both rules are live |
| 5 | Cheap new detectors on data we already fetch: CAP-08, CAP-10, CAP-09 where headcount is stated, MAN-06, PRG-12 with endoflife.date, TEC-05 for a short vendor-deadline list | M | Job ads and the stack are already read |
| 6 | New sources: certificate logs (TEC-03), stack detection (TEC-02), accessibility scans (REG-04), grant lists (COM-09) | M–L | Check terms and cost first; free options exist for all four |
| 7 | Campaign builder with recipes, the frame and the never-say list as a check before approval | M | Builds on `/campaigns/new?rules=` |
| 8 | Measure each signal and each pair against meetings within 60 days in Pipedrive, and set weights from that every quarter | M | No outsourcing-specific study exists; the published figures are SaaS purchases |

## 9. Sources not cited above

Signal-tool design: [6sense buying stages](https://support.6sense.com/docs/predictive-buying-stages), [Apollo intent](https://knowledge.apollo.io/hc/en-us/articles/8047704465933-Buying-Intent-Overview), [Common Room scoring](https://www.commonroom.io/product/ai-scoring/), [UserGems signals](https://help.usergems.com/article/signals-overview), [Clay signals](https://docs.clay.com/docs/signals), [lemlist signals](http://help.lemlist.com/en/articles/14321798-signals-overview), [HG Insights data](https://data-docs.hginsights.com/v2/guides/understanding-hg-data). Response time: [HBR 2011](https://hbr.org/2011/03/the-short-life-of-online-sales-leads).

## 10. Audit of all 79 signals (30 Nov 2026)

Every signal was checked for two things: evidence that it predicts buying (A = measured study, B = practitioner or analyst guidance, C = logic only, D = the signal is the purchase itself), and whether its source is real and allowed. Core = good evidence or direct, with a working source. Test = plausible; measure against Pipedrive meetings within 60 days before weighting it. Cut = weak, unusable or legally risky. The Bloomberry and UserGems figures are about software purchases, not services; ISG is the only services-specific measured figure, and it is from 2018.

**Core (17):** SRC-01 open tender (D), SRC-07 tender announced ahead (D), SRC-02 panel open (D), SRC-03 contract ending (A: ~65% of outsourcing deals at risk of not renewing with the incumbent, [ISG 2018](https://www.prnewswire.com/news-releases/digital-urgency-driving-demand-for-outsourcing-services-isg-report-says-300622348.html)), SRC-06 contract engineers requested (D), SRC-08 client of a rival (fit), CAP-03 stalled vacancy (B: talent access is the top reason to outsource, [Deloitte](https://www.deloitte.com/global/en/issues/work/global-outsourcing-survey.html)), CAP-02 contract roles (D), CAP-09 headcount growth 20%+ (A: +38%), CAP-05 AI roles (A, proxy: +46%), COM-01 funding (A: +25%), COM-02 acquisition with integration (B: [EY](https://www.ey.com/content/dam/ey-unified-site/ey-com/en-cn/insights/strategy-transactions/documents/ey-integration-costs-mergers-and-acquisitions.pdf)), MAN-01 new tech leader (A: +28%), REL-03 known contact in a new role (A: +114% win rate, [UserGems 2023](https://www.usergems.com/news/new-study-reveals-past-customers-can-substantially-boost-revenue)), REL-02 replied (A: [HBR 2011](https://hbr.org/2011/03/the-short-life-of-online-sales-leads)), REL-01 downloaded or attended (A: [6sense 2026](https://6sense.com/buyer-experience-report-2026)), REL-07 asked us (D). Purchase figures without a link are from [Bloomberry 2025](https://bloomberry.com/blog/i-analyzed-1m-software-purchases-to-find-the-strongest-buyer-intent-signals/).

**Test (33):** CAP-01 (weak A: +7%), CAP-08, CAP-06, CAP-10, CAP-12; COM-03 (weak A: +11%), COM-04, COM-09, COM-10, COM-06, COM-05, COM-08; MAN-06; PRG-16, PRG-01·04·06·08, PRG-19, PRG-22 (the Apple review feed is unreliable); PRG-12, TEC-01, TEC-02 (start with HTTP Archive, free; BuiltWith is $295–995 a month); REG-01, REG-04 (a message hook, not a ranking signal: it fires on almost every site), REG-08, REG-05, REG-02; SRC-04, SRC-05, SRC-09; REL-06, REL-08 (company level only; Leadfeeder Lite is free), REL-09, REL-04, REL-11.

**Cut (10):** CAP-11 freelance platforms (no usable source; terms), CAP-13 employee reviews (Glassdoor and Kununu terms ban scraping), COM-07 partnership, COM-11 IPO, MAN-05 reorganisation, PRG-18 roadmap slip, PRG-20 maintenance drift, TEC-03 new subdomain (certificates renew every 90 days: noise), TEC-04 open-source shift, REG-09 data residency (not observable).

**Merged (19):** CAP-04→CAP-01 (stack match becomes a weight), PRG-10→CAP-05, MAN-02/03/07→MAN-01, MAN-04→COM-10, PRG-17→COM-06, PRG-21→PRG-19, PRG-03/02/11→PRG-01·04·06·08, TEC-05→PRG-12, PRG-15→SRC-05, REG-03/06/07→REG-01, REG-10→REG-02, "unhappy with their outsourcer" (then SRC-10)→SRC-09, REL-10→REL-04.

## 11. Verified signals found, 1 Sep – 30 Nov 2026

Each source was opened and the quote confirmed on it. Official = the company's own site, a filing or a notice; reported = press.

| Company | Country | Signal | Date | Grade | Source |
|---|---|---|---|---|---|
| Financial Conduct Authority | UK | SRC-07 Digital Capability Framework, market engagement (reply by 8 Dec) | 27 Nov | Official | https://www.find-tender.service.gov.uk/Notice/112811-2026 |
| Bank of Lithuania | LT | SRC-02 dynamic purchasing system, ~€8.7m, open to 2031 | 10 Nov | Official | https://ted.europa.eu/en/notice/-/detail/782182-2026 |
| Deutsche Bundesbank | DE | SRC-01 tender, IBM MQ and T2 data work, due 14 Dec | 16 Nov | Official | https://ted.europa.eu/en/notice/-/detail/794553-2026 |
| Bankowy Fundusz Gwarancyjny | PL | SRC-01 tender, finance system with migration, due 15 Dec | 16 Oct | Official | https://ted.europa.eu/en/notice/-/detail/715186-2026 |
| KfW Bankengruppe | DE | SRC-01 tender, IT financial management, participation due 7 Dec | 5 Nov | Official | https://ted.europa.eu/en/notice/-/detail/770873-2026 |
| KfW Bankengruppe | DE | MAN-01 new CIO and COO | Oct | Reported | https://www.cio.de/article/4243218/die-cio-auf-und-aussteiger-im-oktober-2026.html |
| Pliant | DE | COM-01 Series C $80m; COM-03 US and Canada; CAP-01 five engineering roles | 4 Nov | Official | https://www.getpliant.com/en/press/80-million-series-c |
| Payhawk | UK | COM-01 Series C $280m | 18 Nov | Official | https://payhawk.com/en-us/blog/payhawk-series-c-280m-funding |
| Griffin | UK | COM-01 Series B $20m (check size) | 12 Nov | Official | https://griffin.com/blog/series-b-announcement |
| Bizcap | PL | COM-03 launched in Poland | 25 Nov | Official | https://www.prnewswire.com/pl/komunikat-prasowy/bizcap-launches-in-poland-accelerating-european-expansion-302950066.html |
| Fourthline + Veridas | NL | COM-02 merger closed, phased integration | 3 Nov | Official | https://www.fourthline.com/news/fourthline-and-veridas-complete-merger |
| Liberis + Qred | UK/SE | COM-02 merger completed | 2 Nov | Official | https://www.liberis.com/insights/liberis-and-qred-complete-merger-following-regulatory-approval-to-create-global-s |
| Morrow Bank | SE | COM-02 MedMera portfolio transfer, 1 Dec | 25 Nov | Official | https://www.tradingview.com/news/modular_finance:d8822b73e96d6:0-morrow-bank-receives-sfsa-approval-to-transfer-medmera-bank-s-consumer-loan-and-deposit-portfolios/ |
| BayernLB | DE | MAN-01 new CTO (wants less reliance on outside providers) | 1 Nov | Reported | https://www.ciomatch.de/henning-soller-mckinsey-cto-bayernlb/ |
| Hiscox | UK | MAN-01 new Group CIO (internal) | 10 Nov | Reported | https://businesscloud.co.uk/news/hiscox-appoints-london-market-tech-chief-as-group-cio/ |
| LiveMore | UK | MAN-01 new CTO | 9 Nov | Reported | https://www.credit-connect.co.uk/news/livemore-appoints-new-chief-technology-officer/ |
| Coop Norge | NO | SRC-05 live on Mambu, Knowit integrator | 17 Nov | Official | https://www.knowit.no/nyheter-og-presse/coop-norge-i-drift-pa-ny-kjernebankplattform-fra-knowit-og-mambu/ |
| Docplanner | PL/ES | CAP-01 19 of 38 open roles are engineering | Oct–Nov | Official | https://jobs.ashbyhq.com/docplanner |
| Allica Bank | UK | CAP-01 60 roles planned in Manchester | 27 Nov | Reported | https://www.investmanchester.co.uk/news/allica-bank-opens-expanded-manchester-office-with-plans-to-create-60-new-jobs/ |
| Bitpanda | AT | CAP-01 Java roles in Vienna | 17–20 Nov | Official | https://boards.greenhouse.io/bitpanda |
| Monzo | UK | CAP-05 four Lead ML roles (builds in-house) | Nov | Official | https://boards.greenhouse.io/monzo |
| Endava (competitor) | UK | SRC-09 restatement, NYSE notice, interim CEO | 19 Nov | Official | https://stockhouse.com/news/press-releases/2026/11/19/endava-receives-notice-from-nyse-regarding-delayed-filing-of-annual-report-on |

Searched with nothing found: e-commerce replatforming in our markets; bank, insurer or payments tenders on BZP (all 80 open IT notices were public bodies); new CTOs in Polish and Swedish news; core banking selections in our markets; trouble at rivals other than Endava.

## 12. Build spec: the Buying signals tab and Today

Mockups: the "Final" page of the canvas, frames "Today, improved" and "Buying signals tab, redesigned". Both keep the current pages' structure (`frontend/src/pages/BuyingSignals.tsx`, `frontend/src/pages/Today.tsx`) and change only what the audit supports.

**Buying signals tab (`/signals`)**
1. Keep: header and lede, freshness box with "Refresh now", signal pulse (new this week, companies by kind over 7/30/90 days, news per week), search and filters, rows that open into evidence, people and next step, "How companies get on this list", the closing "Ready to reach out" call to action.
2. Add a `verdict` (core or test) to each rule in `backend/rules/signal_rules.yaml` from section 10, and a "Core signals only" switch, on by default. Rank by Core signals only; show Test signals with a Test badge.
3. One row per company (already true) showing every signal as a chip with its date, a fingerprint of the eight families, and a "stays warm" bar from each rule's window or deadline. Replace the 1 to 3 strength bars with the verdict.
4. In the opened row: each signal's exact quote, grade (official or reported) and source link; "why it matters"; "check first"; people; Start a campaign, Add to Pipedrive; "Was this useful?" (the feedback endpoint exists).
5. A view switch: Companies, Sector map (sector × family, last 30 days), and links to the Signal library and Competitors' clients.
6. Competitor moves stay on the Competitors page; a rival's client gets a badge only when it shows its own signal.

**Today (`/today`)**
1. Keep: greeting, purpose line, progress squares, glance tiles, two-week tender strip, list and brief, Mark done and Not now.
2. Group items per company (KfW's tender and its new CIO are one item), with the fingerprint, a warmth bar and the verdict on each row; "Core signals only" on by default.
3. In the brief: every signal with quote, grade and source, what to offer, who to contact, what to say, check first, "Was this useful?".

**Measure:** for each rule, the share of companies that reach a meeting within 60 days (Pipedrive). Re-rank Core and Test every quarter from that, not from the published studies.
