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
| careers | ATS (Lever, Greenhouse, Ashby, SmartRecruiters, Workable, Teamtailor, Recruitee, Personio, TRAFFIT…) + No Fluff Jobs page 1 | public JSON/XML | per firm | 7 / 7 / 30 | free | `partial` when one sub-source fails; NFJ page 1 only (incomplete) | live — to be moved onto `sources/ats.py` (Phase 3) |
| clutch | Clutch widget | public fetch | per firm | 30 | free | single page | live |
| krs | KRS public API (board, latest entry) | public JSON | per firm | 30 | free | single record | live — not a financial statement |
| ch | Companies House officers | public page/API | per firm | 30 | free | single record | live |
| aws | AWS Partner Finder | public JSON | per firm | 30 | free | single record | live |
| gdelt | GDELT doc API | public | per firm | 7 / 7 / — | free | n/a | off (`RI_GDELT_ENABLED`; refuses cloud servers) |
| tenders (`_all`) | BZP, Contracts Finder, Find a Tender award notices | public JSON/OCDS | shared | daily | free | `partial` when a day/source fails, a UK search hits 30 pages, or days fell out of the 14-day window; next run starts at the first unread day (`retry_from`), window always ends today; dedup by notice id | live |
| identity | `organizations` via the identity resolver | database only | per firm | daily (unlinked/review only) | free | n/a | live — links on registry number or exact name + own website; else review |
| awards (`_all`) | stored contract awards (TED etc.) | database only | shared | daily | free | n/a | live |
| jobs (`_all`) | justjoin.it active-offers sitemap | public XML | shared | weekly | free | only a 404 ends the list; any other failed part = failed, counts kept | live |
| partners (`_all`) | core-banking vendor partner pages | public fetch | shared | 30 | free | `partial` when some pages fail | live |

## Not yet implemented (explicitly blocked/unsupported until built and approved)

- Financial filings: eKRS/RDF financial statements, Companies House accounts (iXBRL), Unternehmensregister — Phase 4; access terms to verify.
- Job boards beyond justjoin.it / NFJ page 1; LinkedIn (no unauthorized scraping — approved integration only).
- Public directories for discovery (SoDA members, Clutch directory, partner directories) — Phase 5; licence and terms per source.
- Exa Contents / Deep Search / Monitors — gated lanes, off until budgeted; verify current API docs and pricing before use.
