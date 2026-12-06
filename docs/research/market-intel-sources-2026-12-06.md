# Market intelligence: sources, how they fit together, what to add next

*6 December 2026. Goes with `backend/src/ri/market_pulse.py`, `backend/src/ri/market_trends.py` and the Market trends page (`/market`).*

## 1. What leadership needs to decide, and the question behind each

| Decision | Question the page must answer | Where the answer comes from |
|---|---|---|
| Which markets get sales effort (UK, DACH, Nordics, PL, US) | Where is demand rising or falling, for us and for rivals? | Our buying signals by market (live), ISG/Bitkom/TechMarketView figures (curated), rivals' "sell to" mix (live) |
| Which segment to fight in | Are firms like us growing or shrinking? Who takes the share? | Rival groups (live), registry revenue (KRS, Companies House), SEC filings (automatic) |
| What to offer and how to price it | What are rivals launching? Are they moving from hours to outcomes? | Rival moves by kind (live), Forrester/ISG notes (curated) |
| Whom to partner with or buy | Who is buying, selling, raising money? | Rival moves: acquisitions, capital (live), deal news (Exa) |
| How hard hiring is, and what it costs | Is the Polish IT job market tightening or loosening? | justjoin.it offer count per week (automatic), rivals' open roles (live) |
| Where to aim campaigns this quarter | Which accounts and sectors light up? | Buying signals, tenders, regulation calendar (live) |

## 2. The four layers

1. **Curated published figures** (`market_trends.py` and `backend/rules/market_research.json`): market size and growth, buyer studies,
   regulation dates, and 75 findings by market (Poland; Polish firms abroad and foreign firms in Poland; Europe; the US; worldwide) on how
   IT services firms sell, grow, shrink and what they focus on. Each with source, date, link, English and Polish text and what it means for
   us; six strategic decisions on top, each naming the findings it rests on. Re-checked by hand each quarter: edit the JSON file, the
   test `test_every_research_finding_has_a_source_a_date_and_both_languages` checks it.
2. **Live from our own collectors** (`market_pulse.py` reading the competitor tracker): ~85 rivals with registry revenue and its direction,
   headcount, open roles, Clutch reviews, AI and financial-services scores, markets served, and dated moves. Nothing new is fetched: the
   page only rolls up what the weekly competitor checks already keep.
3. **Automatic official data**: quarterly revenue of seven US-listed IT services firms from SEC filings (new), and the weekly size of the
   Polish IT job board (new, from the file the competitor check already downloads).
4. **Our own demand**: companies in our accounts with buying signals, by market, this 90 days against the last 90.

## 3. How they join

* One history table, `market_metrics (metric, subject, period, value, source_url)`. Subjects are competitor keys, tickers or a site name;
  periods are ISO weeks or quarter-end dates. The collectors overwrite a rival's numbers on its profile; this table keeps one reading a week,
  so "open roles down 18% in 13 weeks" becomes possible without any new fetching. About 250 rows a week.
* Firms are grouped once, by `segment_of`: Polish software houses (under 500 people), Polish scale firms, foreign firms delivering from
  Poland (the `plDelivery` flag), other European firms (Ukrainian ones included), US firms. Every number on the page is a roll-up of one of
  these groups, so a reader can compare "firms like us" with "foreign firms in Poland" directly.
* A revenue direction counts only when its figure is from this year or last year. A 2022 figure no longer says anything about the market.
* A group's share or median needs at least three firms with a known value; below that the page shows a dash, not a guess.
* Moves count only when a person confirmed them (or they came from the reviewed seed). Candidates waiting on review are left out.

## 4. Cost and cadence

| Source | Cadence | Cost | Load |
|---|---|---|---|
| Rival roll-ups | every page view, from the database | none | one read of `competitors` and `competitor_moves` |
| Weekly history (`market_pulse` lane) | weekly | none | ~250 inserts |
| SEC company concepts | only when a new quarter can be out (100 days after the last stored quarter end) | free, no key | 14 small JSON requests (7 firms x 2 concepts) a quarter |
| justjoin.it offer count | weekly, with the competitor check | none: the file is already downloaded | one insert |
| Curated figures | quarterly, by hand | ~1 day of research | none |

No AI calls are added. Set `RI_SEC_USER_AGENT` to a name and contact address of The Codest if the SEC ever refuses the default name.

## 5. What to add next, by value for effort

| # | Source | What it adds | Region | Effort | Notes |
|---|---|---|---|---|---|
| 1 | **eKRS financial statements** (Repozytorium Dokumentów Finansowych) | Annual revenue and profit of every Polish rival straight from the register, not by hand from bizraport | PL | M | XML statements are public; `track.krs` already holds the numbers |
| 2 | **GPW ESPI/EBI reports** (Spyrosoft, Asseco, Comarch, Ailleron, Sygnity, Vercom) | Quarterly revenue of listed Polish IT firms, like the SEC bars | PL | M | RSS of current reports; quarterly figures in the periodic report |
| 3 | **Companies House accounts** (iXBRL) | Annual revenue of UK-registered rivals and Polish firms' UK subsidiaries | UK | S | API already used for officers (`COMPANIES_HOUSE_API_KEY`) |
| 4 | **NBP balance of payments**, computer services exports | Quarterly Polish IT services exports: the "Polish firms abroad" number | PL abroad | S | Quarterly CSV |
| 5 | **Eurostat** (ICT specialists, ICT services trade) | EU context per country, yearly | EU | S | JSON API, no key |
| 6 | **Win/loss against rivals** from Pipedrive (`deal_competitors`) | Which segment we actually lose to, by market | ours | S | Data exists; needs a roll-up by segment |
| 7 | **No Fluff Jobs** totals and salary bands | Second Polish hiring index, with rates | PL | S | The competitor check already reads it per firm |
| 8 | **Clutch category pages** (finance, Poland) | Review velocity of the whole category, not only tracked firms | PL, EU | M | Public pages; respect the rate limit |

Recommended order: 6, 3, 4 (one day each, data or access already there), then 1 and 2 (the two that end hand work on Polish revenue).

## 6. Gaps in the December 2026 research (look again next quarter)

* No Q3 2026 results found for Comarch, Ailleron, Text, Atende or Wasko; Sii's results page refused the reader.
* No Q3 2026 justjoin.it or Bulldogjob report; no PMR 2026 market size; no 2026 IT budgets for Pekao, mBank or PZU.
* No Poland-specific 2026 headcount for EPAM, GlobalLogic, Luxoft/DXC, Capgemini Polska or Accenture in Poland.
* No TechMarketView UK figures (paid) and no EU-wide financial-services technology spend figure.
* Latin America against Central Europe: cost data only, no demand volumes.

## 7. Rules that keep it honest

* Every figure keeps its source link and date; a figure the source gives as a range stays a range.
* Computed numbers (shares, medians, changes) say what they were computed from and over how many firms.
* A trend is shown only when the history exists; until then the page says how many weekly readings it has.
* The curated set names the date it was last checked; anything older than two quarters is re-checked or dropped.
