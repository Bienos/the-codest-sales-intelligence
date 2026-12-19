# Competitive intelligence v3 — source registry

What each competitor source is, how it is read, and its verified status. "Verified" means checked against the code and its test fixtures in
this repository; **no live provider call was made while writing this** (sessions run with mocks; live smoke tests need owner approval).
Costs are not hardcoded anywhere: paid lanes reserve against `provider_budgets` and settle the provider-reported charge.

| Check (`competitor_watch.check_name`) | Source | Method | Scope | Cadence by tier 1/2/3 (days) | Cost | Completeness signal | Status |
|---|---|---|---|---|---|---|---|
| homepage | firm's own homepage | public fetch (`sources/safe.py`) | per firm | 7 / 7 / 30 | free | single page | live |
| news | Exa `/search` | paid API, monthly Exa cap | per firm | 7 / 30 / — | Exa reported cost | n/a | live when `EXA_API_KEY` + cap set |
| sitemap | firm sitemap (robots, index) | public fetch, ≤25k URLs, ≤12 child sitemaps | per firm | 7 / 7 / 30 | free | partial not yet tracked | live |
| feed | firm RSS/Atom | public fetch | per firm | 7 / 7 / 30 | free | single feed | live |
| cases | case-study pages + model extraction | public fetch + Anthropic (monthly token cap) | per firm | 7 / 14 / 30 | model tokens | per page | live when AI configured |
| careers | The firm's own job system, else No Fluff Jobs — one basis, never summed. Shared readers (`sources/ats.py`, `ats_more.py`: Lever, Greenhouse, Ashby, SmartRecruiters, Workday, Personio, Teamtailor, Recruitee, Workable) keep adverts in `job_postings` (`competitor_key`); Traffit, BambooHR, Breezy and own-domain Teamtailor feeds give counts only | public JSON/XML | per firm | 7 / 7 / 30 | free | an advert closes after 2 complete listings without it; a failed or unfinished read closes nothing; No Fluff Jobs complete only when page 1 holds `totalCount` results; Traffit partial at a full 100-advert page | live (Phase 3, migration 0127) |
| clutch | Clutch widget | public fetch | per firm | 30 | free | single page | live |
| krs | KRS public API `OdpisAktualny` (board, latest entry; section 3: annual statements filed, filing date, auditor's report and approval filed per period) | public JSON | per firm (first KRS number) | 7 / 30 / 30 | free | single record | live — lists filings, never their figures |
| ch | Companies House officers; with `COMPANIES_HOUSE_API_KEY` also accounts from the filing-history and document APIs (inline XBRL only; PDF/paper filings recorded as not readable) | public page / official API | per firm | 7 / 30 / 30 | free (key needed for accounts) | single record; accounts: at most 3 new documents per firm per run | officers live; accounts live once the key is set (Phase 4) |
| financials (upload) | Polish e-sprawozdanie (structured annual statement) a person downloads from the register's document viewer (rdf-przegladarka.ms.gov.pl, which refuses automated reading) and uploads: plain XML, signed `.xades`, or a ZIP | deterministic parser (`ri/financials_pl.py`, MF schemas v1-0, all 8 layouts) | per filing | on new filing (the upload queue lists periods the register shows as filed but not read) | free | the statement's own sums are checked; a failed check sends it to review | live (Phase 4, migration 0128) |
| aws | AWS Partner Finder | public JSON | per firm | 30 | free | single record | live |
| gdelt | GDELT doc API | public | per firm | 7 / 7 / — | free | n/a | off (`RI_GDELT_ENABLED`; refuses cloud servers) |
| tenders (`_all`) | BZP, Contracts Finder, Find a Tender award notices | public JSON/OCDS | shared | daily | free | `partial` when a day/source fails, a UK search hits 30 pages, or days fell out of the 14-day window; next run starts at the first unread day (`retry_from`), window always ends today; dedup by notice id | live |
| identity | `organizations` via the identity resolver | database only | per firm | daily (unlinked/review only) | free | n/a | live — links on registry number or exact name + own website; else review |
| awards (`_all`) | stored contract awards (TED etc.) | database only | shared | daily | free | n/a | live |
| jobs (`_all`) | justjoin.it active-offers sitemap | public XML | shared | weekly | free | only a 404 ends the list; any other failed part = failed, counts kept | live |
| partners (`_all`) | core-banking vendor partner pages | public fetch | shared | 30 | free | `partial` when some pages fail | live |

Per-firm status of each source (active / missing / not_applicable / blocked / unsupported, and who switched one off and why):
`GET /api/competitors/sources` (`ri/competitor_sourceplan.py`). Every fact a source produces is kept as a dated observation
(`competitor_observations`, `GET /api/competitors/{key}/observations`).

## Discovery sources (live since Phase 5.1)

| Source | What it gives | Cost | Notes |
|---|---|---|---|
| `supplier_edges` (our findings) | Suppliers named as SI, prime or partner at an account | free (already held) | website only from the supplier's own company record |
| `account_vendor_intel` (latest finished per account) | Engineering partners, integrators, staffing vendors | free (already held) | website only from evidence the vendor wrote itself |
| `awarded_contracts` (relevant) | Firms that won at least two relevant public IT contracts | free (already held) | country from the notice |
| Exa search (`type: lite`, `category: company`) | Company sites for 52 fixed discovery queries | paid, own lane cap (default 0 = off), ≤ 3 queries a day, about $0.01 each | provider estimates (size, revenue) are not stored; the query's country is not the firm's |
| Candidate's own homepage | Whether it sells engineering services, quoted | free, ≤ 20 pages a day | `ri/sources/safe.py` fetch through `guarded`; re-read after 180 days |

## Not yet implemented (explicitly blocked/unsupported until built and approved)

- Financial filings: eKRS/RDF financial statements, Companies House accounts (iXBRL), Unternehmensregister — Phase 4; access terms to verify.
- Job boards beyond justjoin.it / NFJ page 1; LinkedIn (no unauthorized scraping — approved integration only).
- Public directories for discovery — terms reviewed 2026-12-10 (read from the sites; not legal advice):
  - **Clutch directory: not allowed.** clutch.co/terms (updated 13 Jul 2026), Prohibited Activities: "Use manual or automated software,
    devices, scripts, robots, or other means or processes to access, "scrape," "crawl," "spider," or index any web pages or any other portion
    of the Services", and no copying of information found on Clutch to "create a searchable database". The API terms
    (clutch.co/terms/api-terms-use) allow access only under a signed order, forbid using it "to update or create your own database of business
    listing information" and caching beyond 24 hours. robots.txt does not disallow /developers, but robots.txt does not grant permission.
  - **AWS Partner Solutions Finder: not allowed without AWS's consent.** partners.amazonaws.com/robots.txt: "Block all bots from crawling the
    "search" URLs" (Disallow: /search). AWS Site Terms (aws.amazon.com/terms, updated 4 Jun 2025): the licence excludes "any use of data mining,
    robots, or similar data gathering and extraction tools". No documented public partner-search API was found.
  - **SoDA member list: not checked.** soda.software could not be reached from this environment (the proxy refused the connection), so its
    member list, robots.txt and terms are unknown. Check from a normal network before any use.
  - Consequence for the existing collectors (live before Phase 5): `clutch` reads Clutch's widget endpoint for each firm and `aws` calls the
    Finder's search API (api.finder.partners.aws.a2z.com/search) for each firm. Both are automated collection that the terms above appear to
    forbid. They are unchanged; the owner can switch them off for every firm with `RI_COMPETITOR_SOURCES_OFF=aws,clutch` (the collectors then
    fetch nothing and the source plan shows them blocked with the reason), and either ask Clutch for an API order and AWS for written consent,
    or retire them.
- Exa Contents / Deep Search / Monitors — gated lanes, off until budgeted; verify current API docs and pricing before use.

## Tender portals checked on 19 Dec 2026 (read from this environment; not legal advice)

- **Doffin (Norway), doffin.no.** `robots.txt` allows everything. The site's own search backend answers without a key, but that is the website's
  internal interface; the **official public API (`api.doffin.no/public/v2`) answers 401 without a free subscription key**. Not built: the
  response shape of the official API is not verified without a key, and the internal interface is not used. To build: register for a key, then a
  connector gated on it (like Companies House).
- **simap.ch (Switzerland).** A public JSON API answers without a key: list `GET /api/publications/v2/project/project-search` (keyset cursor
  `pagination.lastItem`; `pubType` tender, advance_notice, award, direct_award, revocation, abandonment; no deadline or CPV in the list) and
  detail `GET /api/publications/v1/project/{projectId}/publication-details/{publicationId}` (CPV `procurement.cpvCode.code`, deadline
  `dates.offerDeadline`, buyer `project-info.procOfficeAddress.name`, award vendors and price in `decision.vendors`). There is no `robots.txt`
  (404). Its documentation page (`/api-doc/`) is rendered by JavaScript and its terms of use could not be read here. **Not built yet:** the owner
  should read the terms at www.simap.ch before a connector is certified; the human-facing project link pattern is also unverified.
- **Hilma (Finland), Udbud (Denmark), platformazakupowa.pl:** not checked (no time); still listed as missing in the plan.
