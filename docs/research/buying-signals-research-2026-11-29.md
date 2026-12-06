# Buying signals for The Codest: gaps, sources and a case-study field guide

Researched 29 Nov 2026 for the data-freshness review (docs/reviews/data-freshness-review.md). The research read the repo but did not change it. I checked endpoints from the server sandbox on 29 Nov 2026. "Judgement" marks a claim with no source behind it. Lead times are for the purchase of outsourced engineering, not for the regulatory or procurement event itself.

## (a) What the app already covers

| Family | Active rules (window, strength) | Source today |
|---|---|---|
| Procurement | SRC-01 live tender (until deadline, 3); SRC-02 panel open (90d, 1); SRC-03 supplier exit or re-tender (120d, 2); SRC-04 SI or prime award (120d, 2); SRC-05 platform vendor signed (120d, 2); SRC-06 contingent-labour call (21d, 3). The renewal radar (`renewals.py`) covers TED awards only, with the end date stated or assumed at 36 months. | TED, Find a Tender (FTS), Contracts Finder, BZP, German national notices |
| Capacity | CAP-01 3+ roles in one team in 45d (2); CAP-02 contract role on a named system (3); CAP-03 role open 60+ days or reposted (1); CAP-04 our stack, 2+ in 45d (2); CAP-05 production AI roles (2); CAP-06 QA or SRE roles (1) | JobTech (SE), Arbeitnow (DE), remote boards, ATS APIs, career pages |
| Programmes | PRG-01/02/03/04/06/08/10/11 (120–180d, 1–2); PRG-16 delayed programme (60d, 2) | News, vendor and SI newsrooms, Exa plans |
| People and relationships | MAN-01 new tech leader, days 30–120 (2); REL-03 known contact in a new role (180d, 3) | News, Exa |
| Commercial | COM-01 to COM-08 (60–180d, 1–2) | News, Exa |
| Negative | NEG-03, 05, 06, 07, 12 | Derived |
| Regulatory | Calendar of 8 EU deadlines (4 IPR, AMLR, EUDI wallet, AI Act high-risk, PSD3/PSR). REG-01/02/03 are not active. | `regulatory_calendar.yaml` |
| Vendor and competitor | Vendor picture (Exa, on demand per account). The competitor tracker reads 45 sitemaps, TED/BZP/FTS awards won by rivals, job systems, Clutch widget, KRS, Companies House. | `vendor_intel.py`, `competitor_watch.py` |

**Already proposed in `docs/research/buying-signals-expansion.md` and not repeated here:** A1–A6 (stack ageing, convergence, rescue pattern, warm path, closed-lost, replies), B1–B8 (leading notices, consultancy engaged, MAN-02/03, MAN-04, status pages, integrator ads, earnings statements, supplier trouble) and the C negatives (NEG-02/04/08/09). Below I add concrete sources, code-level gaps and evidence for those where it helps.

**Inactive tracker rules that matter most for this ICP:** PRG-05 (T+1 and post-trade), PRG-07 (cards), PRG-12 (legacy end of support), PRG-15 (build versus buy), CAP-07 (leader asks for contractors), MAN-02 to MAN-05, REG-01 to REG-03, and REL-05 (existing client starts a new programme).

## (b) Gaps ranked by expected value

### 1. Pre-tender notices are fetched but thrown away or never read (extends B1). Highest value, small effort.
- **What the code does now:**
  - `FTS_TAGS` in `backend/src/ri/sources/procurement.py` has no `planning` and no `contract*` tags. Find a Tender releases tagged only `planning` (UK1 pipeline, UK2 preliminary market engagement, UK3 planned procurement) are dropped before `canonicalize`, even though `canonicalize` has a planning branch. I confirmed that `GET /api/1.0/ocdsReleasePackages?stages=planning` returns planning-only releases.
  - TED PIN and PMC notices are stored as `notice_kind=planning`, but no active rule reads that status. SRC-01 needs `open` or `amended`.
  - The BZP connector fetches only `ContractNotice` and `TenderResultNotice`, so it never sees Polish annual procurement plans (*plan postępowań*).
- **Why it predicts buying:** the buyer has decided to buy and has published scope, often with an indicative date.
- **Free sources:**
  - FTS OCDS with `stages=planning`. The `stages` parameter takes one value at a time.
  - TED v3 search: eForms subtypes 1–6, E1 (PMC) and E2.
  - Contracts Finder with `stages=planning`.
  - Under Polish procurement law (art. 23 PZP), public buyers must publish their plan in BZP within 30 days of adopting their budget.
- **Confidence:** high. The notices are official.
- **False positives:**
  - Indicative UK1 lines that never proceed.
  - Non-IT lots inside an IT CPV code.
  - Public financial buyers (central banks, development banks, pension bodies) that are not commercial ICP. Tag them as such rather than drop them.
- **Lead time:**
  - A PIN used to shorten time limits must go out 35 days to 12 months before the contract notice (Directive 2014/24 art. 27).
  - A qualifying UK3 must go out 40 days to 12 months before the UK4 tender notice (Procurement Act 2023 s.15).
  - UK1 covers tenders expected in the 18 months from 1 April. It is mandatory over £2m for authorities that spend more than £100m a year.
  - The Polish plan covers the budget year.
- **Suggested rule:** a new SRC-07 "pre-tender notice". Make it D2, strength 2. It should expire at the indicated tender date plus 30 days, or after 12 months if no date is given. Upgrade to SRC-01 when the UK4 or contract notice appears on the same OCID or procedure.

### 2. Contract end dates from stated notice fields, not a 36-month guess (improves SRC-03 and the renewal radar)
- **What the code does now:**
  - The radar reads TED only and assumes 36 months when no duration is stated.
  - FTS and Contracts Finder awards carry `awards[].contractPeriod.endDate`, but they are not read.
  - UK7 contract details, UK10 contract change and UK11 contract termination notices are dropped by `FTS_TAGS`.
- **Why it predicts buying:** an incumbent contract ending forces a renew-or-replace decision. ISG reported that incumbents kept fewer than half of renewals, down from over 80% five years earlier (2015 figure, dated).
- **Free sources:**
  - FTS/CF OCDS award and contract releases.
  - TED eForms fields `contract-duration-end-date-lot` (BT-537) and `contract-duration-start-date-part` (BT-536).
  - TED E5 contract completion notices, and contract modification notices (CMN).
  - Framework agreements are capped at 4 years in the EU (art. 33) and under UK and Polish law. Use 48 months as the fallback for frameworks instead of 36.
- **Confidence:** high where the date is stated, medium where it is assumed.
- **False positives:**
  - A UK10 extension means the incumbent was kept. Treat it as a negative until the new end date.
  - Optional renewals beyond the stated end.
- **Lead time:** re-procurement starts 6–24 months before expiry. MinterEllison advises starting 6–12 months out. Practitioners cite 12–18 months for complex IT and 18–24 months for large deals (CIO.com, PA Consulting).
- **Suggested window:** alert at the end date minus 18 months with strength 1. Raise to 2 at minus 12 months. Expire 3 months after the end date. UK11 or E5 at a buyer with an active PIN or UK1 should be strength 3.

### 3. Turn competitor case studies into account signals (detail in section c)
- **What the code does now (29 Nov 2026, after this review):**
  - `backend/src/ri/competitor_cases.py` (migration 0075) reads each tracked firm's case-study pages once: client, industry, country, what was built, technologies, programming languages, engagement model, team size, duration, outcomes, year, the page's own publication date (JSON-LD `datePublished`), whether the work is ongoing, and an exact quote. Confidence is the factor score in section (c), not the model's judgement. A named client that exactly matches one of our accounts is linked and shown on the account page.
  - Still open from this research:
    - It creates no event or rule yet, so a linked account gets no buying signal or score (VEN-01 below).
    - It reads no sitemap `lastmod` or Wayback first capture when the page carries no publication date.
    - It does not cross a rival's known clients with that rival's confirmed moves (VEN-02 below).
- **Why it predicts buying:**
  - A named client in a rival's case study is an account that already buys outsourced engineering. That removes the biggest unknown, "will they outsource at all". This is judgement, supported by displacement-play practice at ZoomInfo, Cognism and Apollo.
  - The stack in the case study says what they run and whether we hold proof (CAP-04).
  - "2016–present" style ranges mean an active incumbent. The play there is second supplier or a specialist gap, not displacement.
- **Free sources:** competitor sitemaps (already crawled for 45 firms), case-study index pages, JSON-LD and `article:*` metadata, the Wayback availability API (works), AWS Partner Finder reference counts, and vendor partner pages (Mambu, Thought Machine, 10x).
- **Confidence:** a named client is a `vendor_claim` and medium on its own. A client inferred only from an image filename is low. An anonymised client is not an account signal.
- **Lead time:** none on its own. This is a fit and route signal. It becomes timed when it combines with a trigger:
  - **VEN-02 (proposed): rival in trouble at a known client.** A confirmed High or Medium competitor move (ownership change, investigation, cuts, exit from the market) crossed with that rival's named clients. Window 120 days, strength 2 (SRC-03 analogue). The seed already holds such moves: Endava's audit investigation, Software Mind's failed sale, Miquido's model change.
  - The relationship crossed with MAN-01 at the client: a new leader re-checks suppliers.
- **Suggested rules:**
  - **VEN-01 (proposed): known outsourcer.** Strength 1, D4, kept for 24 months from the page date. This follows the existing two-year currency rule.
  - **VEN-02:** as above. Never quote a rival's client relationship in outreach.

### 4. Polish job boards for target accounts, not only competitors
- **What the code does now:** justjoin.it and NoFluffJobs are read for rivals only. For Polish banks, insurers and fintechs, CAP-01 to CAP-06 depend on career-page checks in rotation, which visit each account about every six weeks. The rules need 45-day windows.
- **Free sources:**
  - justjoin.it publishes `active-jobs.xml` and `top-companies.xml` sitemaps. Its robots file allows them and disallows `/api/`.
  - NoFluffJobs company pages, which robots allows apart from `/posting/` and `/api/`.
  - pracuj.pl sits behind Cloudflare. Skip it, per the platform rule.
  - Germany: the Bundesagentur für Arbeit Jobsuche API is documented at bund.dev but returned 403 from the sandbox, so test it from the worker.
  - Norway: the NAV feed needs a free token (401 without one).
- **Confidence:** medium.
- **False positives:**
  - Evergreen ads.
  - Agency posts "for a client". Route these to B6.
  - Pure posting counts. An analysis of about 1M software purchases (Bloomberry, 2025) found only +7% lift for job-posting increases, against +28% for VP hires and +38% for headcount growth. It is correlational and about software, not services. Keep the cluster, hard-to-fill and contract-role logic and do not score raw counts.
- **Lead time:** 0–3 months (judgement). Use the existing CAP windows.

### 5. Registry signals that corroborate or come before the press (feeds COM-01, COM-03, COM-04, MAN-01 and the negatives)
- **Companies House:**
  - SH01 return of allotment, filed within one month of the allotment (s.555 CA 2006). It confirms a UK fintech round, often before or without a press release.
  - AP01 and TM01 officer changes. At fintechs the CTO is often a director.
  - `accounts.overdue` and strike-off notices feed NEG-08.
  - A new UK subsidiary of an EU fintech feeds COM-03.
  - The Streaming API is free but needs its own key.
- **KRS:**
  - `OdpisAktualny` returns the board (checked live). A new board member for IT, operations or digital at a Polish bank or insurer feeds MAN-01.
  - A new "Technology Poland sp. z o.o." owned by a foreign group feeds NEG-04.
- **ESPI/EBI current reports:** listed Polish banks must disclose board changes and material contracts promptly.
- **FCA Register API:** free key, about 10 requests per 10 seconds, endpoints `/V0.1/Firm/{FRN}` and `/Permissions`.
- **EBA PSD2 register:** EU law requires the EBA to offer an automated download of the register of payment and e-money institutions.
- **ESMA MiCA register:** gives new crypto-asset service provider authorisations.
- **Use of these four:** new PI, EMI or crypto authorisations, or new passports, feed COM-04.
- **Confidence:** high for the fact, low for intent on its own.
- **Lead time:** a licence comes 1–6 months before launch build peaks; a new leader 1–4 months before a supplier review (judgement).
- **Window:** the existing COM and MAN windows. A registry fact should upgrade a press signal's tier, not stand alone.

### 6. UK and cross-market deadlines missing from the calendar, plus switching on REG-01 and PRG-05
- **What the calendar does now:** all 8 entries are EU. The calendar file says a person must research and add each date. These are candidates, not dates to add from memory.
- **Candidate deadlines:**
  - **T+1 settlement** in the EU, UK and Switzerland on 11 Oct 2027, with industry testing in 2027. This is PRG-05 territory for brokers, custodians and wealth managers.
  - **UK Basel 3.1** from 1 Jan 2027 (PRA PS1/26), with FRTB-IMA from 1 Jan 2028.
  - **EU FRTB** from 1 Jan 2027. The Commission says it cannot postpone it again.
  - **Swift MT end of life** in Nov 2027.
  - **Unstructured addresses:** Swift says fully unstructured addresses are allowed only until Nov 2026. The Bank of England expects that change, for CHAPS, to slip to Nov 2027. Confirm before pinning.
  - **CHAPS purpose codes** on all payments from Nov 2027.
- **DORA:** already in force (Jan 2025). Treat its yearly register and exit-plan duties as a talking point, not a dated trigger. I found no evidence that DORA pushes banks toward or away from small suppliers.
- **REG-01:** a deadline that applies to the entity plus its own programme evidence (hiring, a tender, an investor-report mention). This is exactly the convergence logic the platform already scores.
- **Confidence:** dates high. Need at a given entity: low until that firm's own evidence exists.
- **Lead time:** external capacity is bought roughly 6–18 months before a hard date, with a peak in test phases (judgement).
- **Window:** from the deadline minus 18 months to the deadline. Strength 2 only with entity-level evidence.

### 7. Leadership-change detection that does not depend on press coverage (MAN-01, and MAN-02/03 from B3)
- **Sources:** gap 5's registries, ESPI reports, the German ad-hoc feed (already a source), and the job feeds (MAN-02: senior engineering role open, 60 days).
- **Evidence:** the often-quoted "new leaders spend 70% of budget in their first 100 days" has no traceable primary source. Do not use it. First-100-days guidance (Info-Tech, Forrester, EY) puts the supplier review in days 30–90. In the software-purchase data above, VP hires correlate with +28% more purchases.
- **Recommendation:** keep the MAN-01 window of days 30–120, confidence medium. False positives: interim appointments, and group-level titles with no budget.

### 8. Vendor-forced migrations and end-of-life (makes A1 and PRG-11/PRG-12 concrete)
- **Sources:**
  - The endoflife.date v1 API (`/api/v1/products/{slug}/`, keyless, returns cycles with EOL dates; checked live). Cross it with `job_postings.tech_keywords`.
  - Payment-vendor developer changelogs and API version sunset pages, which work for fintech accounts.
  - Swift and CHAPS dates (gap 6).
- **Confidence:** medium, because job ads name versions loosely.
- **Lead time:** 6–12 months before end of support (judgement).
- **Window:** 180 days, strength 2. The signal fires only when the version is named or a repo or changelog shows it.

### 9. Reliability and channel pain (extends B5 and backlog D)
- **Sources:**
  - Statuspage `/api/v2/incidents.json` (keyless, checked live).
  - Apple's customer-review RSS (`itunes.apple.com/{cc}/rss/customerreviews/id={app}/json`, checked live) and iTunes Lookup for release cadence.
  - Google Play has no official API.
- **Use:** repeated incidents in 30 days, or a jump in 1-star reviews after a release, feed CAP-06 and PRG-03.
- **Confidence:** low to medium. Never cite it in outreach.
- **Lead time:** 1–3 months. Window 60 days, strength 1.

### 10. Proxies for private RFPs (banks rarely tender in public)
- **Signals:**
  - A bank hiring an "IT sourcing / category manager – professional services" or a "vendor manager".
  - A sourcing advisor (ISG, Everest and the like) named for a bank.
  - Annual-report wording on "vendor consolidation" or "strategic partner selection".
- **Sources:** the same job feeds, news and Exa. Supplier-qualification portals such as FSQS or Ariba Discovery are behind logins, so skip them.
- **Confidence:** low. The "vendor consolidation" wording often also means NEG-05.
- **Lead time:** 3–9 months (judgement). Window 120 days, strength 1. Pair with SRC-02.

**Smaller additions:**
- Detectors for the C negatives. Sources: The Gazette's insolvency notices (UK data service), the Companies House overdue flag, Poland's KRZ insolvency register, FCA final notices (the FCA RSS returned 403 in the 23 Nov review), and GDELT for layoffs. GDELT rate-limits to one request per 5 seconds and returned 429 at a faster rate.
- New FS client reviews on rivals' Clutch widgets feed VEN-01 with low volume.

## (c) Case-study mining: field guide and confidence scoring

**Sample (29 Nov 2026):** detail pages from TSH, Neontri (iPKO biznes), STX Next (Mattioli Woods) and Software Mind (a Nordic credit company), plus Software Mind's financial-services index of 9 studies. It is small, so treat the rates as indicative.

| Field | How often present | Where to read it | Pitfalls |
|---|---|---|---|
| Client name | 2 of 4 pages. 0 of 9 on the Software Mind index in visible text, but 4 of 9 appear in logo image filenames. | Title, H1, logo `alt` and filename, testimonial byline | "A leading European bank"-style anonymisation. Filename-only names (low confidence). A parent-group name used for a subsidiary. |
| Industry, country | Usually present, sometimes as a region only ("Nordic") | Body text, tags | "Fintech" covering lenders, brokers and SaaS |
| Problem, what was built | 4 of 4 | Challenge and Solution sections | Marketing framing |
| Technologies | 4 of 4, but Neontri gave only standards (OWASP MAS, mTLS), no languages | Stack chips, body | Generic lists. Separate languages and frameworks from platforms (Mambu, Form3) and cloud. |
| Cloud | 2 of 4 (AWS, Azure) | Stack | Absent is not the same as on-premise |
| Team size and roles | 3 of 4 (22, 8, 7) | "Team" box | Peak versus average size, unstated |
| Duration, start year | Partial: "6 months", "2016–present", absent | Body, facts box | "Delivered in X months" is phase one only. Neontri gives 6 months on one page and 7 on another. |
| Engagement model | Named on 1 of 4 ("dedicated team") | Body | Infer it only from explicit words. Otherwise leave it null. |
| Outcome metrics | 4 of 4 | Results | Vendor-reported and unaudited. Superlatives such as "#1 app in the world". |
| Publication date | 0 of 4 visible. JSON-LD `datePublished` and `dateModified` were on both pages I checked. | JSON-LD, `article:published_time`, sitemap `lastmod`, Wayback first capture, `/uploads/YYYY/MM/` paths | The footer "©2026" is not a date. `dateModified` changes on redesigns. |

**Extraction rules (these fit ADR-0004).** `competitor_cases.py` does 1, part of 3, the publication date from JSON-LD and a simplified version of the score below (`competitor_cases.score`: named client, date, specifics, quote, two-year cap). Rules 2 and 4, the corroboration and inflation factors, and the filename-only client names are still to do:
1. Every field must quote a span from the page. Anything without a quote is null.
2. Normalise technologies to a fixed taxonomy and suppliers to `vendor_lexicon.yaml`.
3. Pick the engagement model from a closed list: staff augmentation, dedicated team, fixed scope, managed service, consulting, unknown.
4. Store outcome metrics with `vendor_reported=true`.
5. Never re-identify an anonymised client automatically. A stack plus market plus ownership description can point to one bank (the TSH example). At most, queue it as a low-confidence hint for a person, and never use it in outreach.

**Confidence score (0–10):** the score maps to high (≥7), medium (4–6) and low (≤3). Everything here stays `vendor_claim` unless the client corroborates it, which moves it to `reported` or `official`.

| Factor | Points |
|---|---|
| Client named in visible text or a testimonial byline | +3 |
| Client named only in an image filename or alt text | +1 |
| Anonymised | 0, and the page is not an account signal |
| Date | Visible or JSON-LD `datePublished` +2; sitemap `lastmod` or Wayback first capture +1; no date 0 |
| Age | Over 24 months: cap at 4. This follows the existing two-year currency rule. |
| Specificity: a named system or programme, a team size, a stated period | +1 each, up to 3 |
| Corroboration: client press, a vendor partner page, an award notice, or a client job ad naming the same stack or partner | +2 |
| Inflation flags: superlatives, figures that differ across pages, metrics with no baseline | −1 each |
| An ongoing range ("2016–present") | No score change. Set `relationship=active`, which switches the play from displacement to second supplier. |

## (d) Sources

**Procurement**
- Find a Tender notice types: https://www.find-tender.service.gov.uk/Home/NoticeTypes
- Find a Tender OCDS API: https://www.find-tender.service.gov.uk/apidocumentation/1.0/GET-ocdsReleasePackages
- Contracts Finder API: https://www.contractsfinder.service.gov.uk/apidocumentation/Notices/1/GET-Published-Notice-OCDS-Search
- UK1 pipeline guide: https://www.gov.uk/government/publications/procurement-act-2023-short-guides/uk1-the-new-pipeline-notice-html
- UK3 guidance: https://www.gov.uk/government/publications/procurement-act-2023-guidance-documents-define-phase/guidance-planned-procurement-notice-html
- Procurement Act 2023 s.15: https://legislation.gov.uk/ukpga/2023/54/section/15
- Directive 2014/24 (art. 27, 33): https://eur-lex.europa.eu/eli/dir/2014/24/2026-01-01/eng
- eForms notice types: https://docs.ted.europa.eu/eforms/1.13/schema/documents-forms-and-notices.html
- eForms FAQ (E1–E5): https://docs.ted.europa.eu/home/FAQ/eforms.html
- TED field list (BT-536/537): https://docs.ted.europa.eu/ODS/latest/reuse/field-list.html
- UZP on the plan postępowań: https://www.uzp.gov.pl/__data/assets/pdf_file/0013/50341/Plan_postepowan_okreslony_w_nowej_ustawie_Pzp.pdf
- BZP guide: https://media.ezamowienia.gov.pl/pod/2025/11/1.BZP-Public_Procurement_Bulletin-EN.pdf

**Renewals and switching**
- ISG, incumbent advantage: https://sta.isgcr.cloud.sitefinity.com/research/articles/full-article/the-incredible-shrinking-incumbent-s-advantage
- MinterEllison, ICT renewal: https://www.minterellison.com/articles/your-ict-contract-is-coming-up-for-renewal-now-what
- PA Consulting, start early: https://www.paconsulting.com/insights/complex-procurement-start-early-talk-more-think-like-a-supplier
- Consultancy.uk, sourcing steps: https://www.consultancy.uk/news/13121/a-nine-step-approach-for-successful-strategic-it-sourcing
- PwC, TSA exits (12–24 months): https://www.pwc.com/us/en/services/consulting/deals/library/tsa-exit.html
- Gartner, TSA typical 17 months: https://www.gartner.com/en/documents/5381563

**Signal evidence**
- Bloomberry, 1M purchases: https://bloomberry.com/blog/i-analyzed-1m-software-purchases-to-find-the-strongest-buyer-intent-signals/
- Prospeo summary of Bloomberry: https://prospeo.io/s/buying-signals-data
- Critique of the "70% of budget in 100 days" stat: https://www.indiehackers.com/post/the-most-repeated-stat-in-trigger-based-selling-has-no-source-and-the-real-research-says-the-opposite-1611a8c260
- Info-Tech, first 100 days: https://www.infotech.com/research/the-first-100-days-as-cio-executive-brief
- ZoomInfo displacement play: https://www.zoominfo.com/plays/quiet-quitter-competitor-account
- Apollo, competitor customers: https://www.apollo.io/insights/find-companies-using-a-competitors-tool-so-i-can-target-them-for-a-switch-campaign
- Indeed Hiring Lab on postings and outsourcing: https://www.hiringlab.org/2025/10/15/emerging-economies-avoided-global-tech-hiring-freeze/

**Regulatory**
- PRA PS1/26 (Basel 3.1): https://www.bankofengland.co.uk/prudential-regulation/publication/2026/january/implementation-of-the-basel-3-1-final-rules-policy-statement
- EU FRTB postponement: https://finance.ec.europa.eu/news/commission-proposes-postpone-one-additional-year-market-risk-prudential-requirements-under-basel-iii-2025-06-12_en
- T+1 roadmap: https://www.pwc.co.uk/industries/financial-services/understanding-regulatory-developments/eu-industry-committee-finalises-roadmap-to-transition.html
- T+1 testing plan: https://www.six-group.com/dam/download/sites/swiss-sptc/t1/eu-uk-ch-t1-testing-plan.pdf
- Bank of England on ISO 20022: https://www.bankofengland.co.uk/payments/rtgs-renewal-programme/iso-20022
- Swift on unstructured addresses: https://www.swift.com/standards/iso-20022/iso-20022-faqs/iso-20022-removal-unstructured-address
- FCA PS25/12 (safeguarding): https://www.fca.org.uk/publications/policy-statements/ps25-12-changes-safeguarding-regime-payments-and-e-money-firms
- FMA on DORA third-party risk: https://www.fma.gv.at/en/?p=158458

**Registries and free data**
- Companies House Streaming API: https://developer-specs.company-information.service.gov.uk/streaming-api/reference/filing-history
- FCA Register API client documentation: https://financial-services-register-api.readthedocs.io/en/latest/sources/financial-services-register-api.html
- EBA PSD2 register: https://www.eba.europa.eu/risk-and-data-analysis/data/registers/payment-institutions-register
- endoflife.date: https://endoflife.date
- justjoin.it robots file: https://justjoin.it/robots.txt
- NoFluffJobs robots file: https://nofluffjobs.com/robots.txt

**Case-study sample**
- TSH: https://tsh.io/portfolio/fintech-case-study-two
- Neontri: https://neontri.com/case-study/ipko-biznes-banking-app/
- STX Next: https://stxnext.com/case-study/mattioli-woods
- Software Mind index: https://softwaremind.com/case-studies/financial-services
- Software Mind, credit company (via casestudies.com): https://www.casestudies.com/company/software-mind/case-study/credit-market-company-boosts-speed-and-scalability-with-software-mind

**Repo files read:**
- `docs/research/buying-signals-expansion.md`
- `docs/product/how-it-works.md`
- `docs/product/competitor-tracker.md`
- `docs/reviews/finance-signal-review.md`
- `backend/rules/signal_rules.yaml`
- `backend/rules/regulatory_calendar.yaml`
- `backend/rules/sources.yaml`
- `backend/rules/discovery_plans.yaml`
- `backend/rules/sales_plays.yaml`
- `reference/signals/The_Codest_Buying_Signal_Tracker_Original_64_Rules.csv`
- `backend/src/ri/sources/procurement.py`
- `backend/src/ri/renewals.py`
- `backend/src/ri/competitor_sources.py`
