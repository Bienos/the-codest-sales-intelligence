# Competitors tab: review, what a professional comparison includes, and how to show it

Research and review, 5 December 2026. It builds on `docs/product/competitor-tracker.md`, which is the design the tab was built from. This document does not change that design's rules: every value still needs a source, a date and a grade.

## 1. Summary

1. **The tab is already deeper than most CI tools on evidence.** Every value has a source and a date, every move has a "So what", there is no feature checklist and no radar chart. What it lacks is **focus**: there are 11 views plus Review, and a seller on a live deal has no single place that answers "I am up against X: what do I say?"
2. **Professional comparisons cover about 12 dimensions.** These come from ISG Provider Lens, Everest PEAK, the Gartner custom software development MQ, the Forrester Wave, Whitelane and bank due diligence under DORA, EBA and PRA SS2/21. Our scorecard covers four of them well: finance focus, AI, markets and reviews. It covers regulatory readiness, financial viability, talent stability, price, partner ecosystem and momentum thinly or not at all. For bank buyers, **regulatory readiness and financial viability are pass/fail gates** that come before any weighted score.
3. **Several missing measures are already collected but not compared.** Clutch rate and minimum, the AWS partner tier, the open-role mix (AI, sales, finance roles), and the KRS and Companies House checks are all collected now. They appear only as facts on a profile page, never in the scorecard, the duel or the "where we stand" ranges. Adding them to `MEASURES` is the cheapest gap to close.
4. **How to show it.** Lead with verdicts in words ("Behind on public proof: 27 reviews against a median of 51"). Then show one dot strip per measure, with all firms in grey, us highlighted and the deal rival in a second accent. Add a deal focus mode, a threat matrix once deal data exists, and movement trails on the map. Use one shared encoding for grade and freshness across every chart.
5. **The list now has 79 firms (it had 48).** We added 31: 21 Polish and 10 from elsewhere in Europe (section 6). Deviniti (overlap 80: banking and generative AI, Clutch 5.0 from 46 reviews) enters tier 1, and Software Mind drops to tier 2. Darize (7N under a new name, owned by Polaris and planning acquisitions in Poland) and Netcompany (core banking for 50+ Nordic banks, with staff in Warsaw) are the two most important new entries outside Poland.

## 2. Review of the tab as it is

Screens reviewed on a local build with the research seed and sample data. The views are Briefing, Landscape, Compare, Profiles, Moves, Patterns, Head-to-head, Their clients, Pressure, AI search, Method and Review.

### What works

- **The Briefing leads with verdicts and actions**: ahead, level or behind, then six findings, each with "For us".
- **Evidence grading is visible and honest**: grade shapes, source dates, "Not found" instead of guesses, and a flag on anything older than 18 months.
- **The positioning map has named quadrants and gives the reason for every placement.**
- **Moves carry an impact level about us, not about them, and a "So what".**
- **"Pressure" (rivals in trouble × their clients on our list) is a genuinely original sales view.** None of the CI tools we looked at has it.

### Problems found

| # | Problem | Where | Why it matters |
| --- | --- | --- | --- |
| 1 | 11 tabs plus Review, in two rows, ordered by data type rather than by job | Tab bar | A seller has to know which tab holds the answer. CI research is consistent that battlecards tied to a deal scenario get used and general pages do not. |
| 2 | No deal focus. You cannot say "this deal: Software Mind and Andersen" and see only what matters | Whole tab | This is the most common question sellers have, and the duel answers it for one rival only, with no talk track next to each gap. |
| 3 | "Markets" means two things: 4 of 4 in the scorecard and duel (UK, DACH, Nordics, PL) but 4 of 5 in Compare's headline numbers (with the US) | Compare | The same label with different denominators on one page reads as a data error. |
| 4 | "Where we stand on 6 measures: 3 2 1" sits above a chart with 8 rows | Briefing | Headcount and open roles are not counted (bigger is not better), but nothing says so next to the number. |
| 5 | The scorecard grid shades every column "darker means more", including headcount, moves and open roles | Compare | Darker reads as better, which contradicts the rule that these are not better or worse. |
| 6 | The positioning map labels only about 10 of the marks; with 79 firms the rest are anonymous until hovered | Landscape | The map cannot be read in a screenshot or a deck. |
| 7 | No time dimension except moves: scores, Clutch counts and map positions have no history | All charts | The "who is improving" question cannot be answered. Everest's Star Performers and ISG's Rising Stars are exactly this. |
| 8 | Grade and freshness show as a small glyph after each value, not on the chart marks themselves | Charts | Charts look equally certain whether the value is official or our estimate. |
| 9 | Clutch rate band, minimum, AWS tier and role mix are collected but never compared | Profiles only | The data exists; price and ecosystem are standard comparison dimensions (section 3). |
| 10 | Head-to-head and threat index are empty until deals name competitors | Head-to-head | Win/loss is the most valuable input in every CI survey. If production is also empty, the Pipedrive field is still step 1. |
| 11 | Zero and "not found" are hard to tell apart: Vacuumlabs shows "0" Clutch reviews and "–" for rating | Compare, Profiles | Check whether the profile really has no reviews; if it does, show "0, no reviews" instead. |

## 3. What a professional comparison includes

Analyst rubrics share two axes. **Market impact** covers scale, growth, adoption and satisfaction. **Capability** covers scope, industry depth, innovation, footprint and talent. Bank buyers add **third-party risk gates** on top (DORA Art. 30, EBA outsourcing guidelines, PRA SS2/21).

| # | Dimension | What pros score | Public proxy we can collect legally | We have it? |
| --- | --- | --- | --- | --- |
| 1 | Market impact and scale | Everest "market adoption" (clients, revenue, growth); ISG "competitive strength"; Gartner "viability" | eKRS statements, Companies House accounts, ITwiz BEST100, Deloitte Fast 50 CE, FT1000 | Headcount only; revenue is a profile fact, often "Not found" |
| 2 | Financial stability and ownership | EBA/PRA due diligence: financial position, ownership, group structure | Filings, shareholder records, private equity and M&A news | Ownership as text; no revenue trend in comparisons |
| 3 | Value delivered and satisfaction | Everest "value delivered"; Whitelane KPIs (delivery, account management, price, innovation); Forrester customer references | Clutch review recency, how fast reviews arrive and what they praise; named logos | Review count and rating only |
| 4 | Scope and engineering depth | Gartner Critical Capabilities (engineering approach, QA, cloud, API, UX, business acumen) | Service pages; case studies per service; Clutch service mix | Services as text |
| 5 | Financial-services depth | Gartner "vertical strategy"; Clutch industry expertise | Case studies split by banking, payments, lending, wealth and insurance; Mambu, Thought Machine, Temenos and 10x partner badges; DORA, PSD3 and ISO 20022 content | One 0–3 score |
| 6 | AI and innovation | Everest "innovation and investments"; Gartner GenAI and agentic expertise | ISO/IEC 42001; AI accelerators; OpenAI or Anthropic partner tier; AI share of open roles (`roleMix`) | 0–3 score plus an AI badge flag |
| 7 | Talent and delivery footprint | Everest "delivery footprint"; Gartner "talent operations"; buyers: team continuity and ramp-up speed | Seniority and stack mix in job ads; salary bands (Polish job ads must state pay from 24 Dec 2025); Glassdoor, Kununu and GoWork read by hand; delivery countries | Open-role count only |
| 8 | Regulatory and third-party risk readiness | DORA Art. 30 contract terms, subcontracting and exit; PRA SS2/21 | ISO 27001 and 22301 checked on IAF CertSearch; SOC 2 trust page; Cyber Essentials Plus; DORA statements; contracting entity and jurisdiction | One yes/no flag inside "proof points" |
| 9 | Commercial model and price | Gartner "pricing"; Whitelane "price"; buyer rate cards | Clutch rate band and minimum; pricing pages; named first step | Collected (`clutch.rate`, `clutch.min`, `entryOffer`) but not compared |
| 10 | Ecosystem and alliances | Everest alliances; ISG portfolio | AWS tier (collected: `aws`); Microsoft Solutions Partner; Google Cloud specialisations; Databricks and Snowflake tiers | AWS collected, not compared |
| 11 | Mindshare | HFS "market impact"; ISG "awareness" | SEO share of voice; AI-answer share (our AI search check); conference talks; analyst-report mentions | AI search (switched off); nothing else |
| 12 | ESG and employer brand | EBA ethical conduct; ESG sections in RFPs | EcoVadis medal (shown only by subscribers), Great Place to Work | No |

Not verifiable from public sources: the numeric axis weights used by ISG, Everest and Gartner (all paywalled), attrition rates, and time to staff a team. Treat any number for these as our estimate.

## 4. Gaps to fill, ranked by sales relevance for a finance-focused nearshore firm

1. **Regulatory readiness gate** (replaces the single "security" flag). Six checks shown as a row of pass, fail or unknown: ISO 27001 (IAF CertSearch, with its scope), ISO 22301, SOC 2, Cyber Essentials Plus, public DORA material, and contracting entity and jurisdiction. Show it **as a gate before any score**, the way bank procurement uses it. Our own row answers open question 2 in the tracker design (do we hold ISO 27001?).
2. **Price and terms** in the scorecard: Clutch rate band (as a band position, not a number), minimum project size, named first step and its price. Already collected. Several new rivals undercut us a band lower (Itexus, Geniusee, Clurgo, Profil Software at $25–49 an hour), and Andersen's and Vention's $50,000 minimum rules out a small first step.
3. **Financial viability**: revenue, year-on-year change and ownership type (founder, private equity, group, listed) from the KRS and Companies House checks, shown as a trend arrow plus the year.
4. **Talent signal**: from `roleMix`, the share of open roles that are AI, finance-domain or senior. With salary bands now mandatory in Polish job ads, add the median advertised senior band per firm.
5. **Finer finance depth**: case studies counted by sub-segment and core-banking partner badges, behind the 0–3 score so the score can be challenged.
6. **Ecosystem tier**: AWS (collected), then Microsoft, Google Cloud, Databricks and Snowflake by hand each quarter.
7. **Review quality**: date of the latest review, reviews in the last 12 months, and the share that mention finance work. This is G2's idea of weighting fresh reviews higher.
8. **Delivery footprint and language**: delivery countries, German or Nordic language, CET overlap. Regulated buyers ask about origin. Three new firms (Andersen, Innowise, Itexus) were founded in Belarus and are now headquartered in Warsaw.
9. **Momentum**: the 12-month change in each score, not just a count of moves. It needs score snapshots (see 5.4).
10. **Compete KPIs**: competitive win rate over time, share of deals with a named competitor, and battlecard opens before a won or lost deal. Fewer than half of CI teams have KPIs (Crayon 2025).

## 5. How to show it: creative but easy to read

Principles the sources agree on:
- Start in grey and colour only us and the rival in question (Storytelling with Data).
- Show the overview first, then filter, then detail on demand (Shneiderman). The first screen holds only verdicts (NN/g).
- No radar charts: area exaggerates small gaps and changing the axis order changes the shape (Scott Logic, Observable).
- Make movement explicit (Everest Star Performers, ISG Rising Stars).
- Show uncertainty as shaded bands, not as fine print (UK ONS).
- Freshness is the age of the newest data point, not the time of the last job run.
- Static trails beat animation for analysis. Animation suits presentations only (Robertson et al. 2008).

### 5.1 Restructure the tab around three jobs

| Group | Views | Who |
| --- | --- | --- |
| **Win this deal** | Deal focus (new), Profiles and battlecards, Head-to-head | Sellers |
| **Know the market** | Briefing, Landscape, Compare, Patterns, Moves, AI search | CEO, marketing |
| **Find openings** | Their clients, Pressure | Sellers, marketing |
| Method and Review | Behind a "How this works" link, not in the main bar | Analysts |

Three groups with three to six views each, instead of twelve tabs at the same level.

### 5.2 Top ideas, ranked by value for effort

| Rank | Idea | Answers | Data | Effort |
| --- | --- | --- | --- | --- |
| 1 | **Verdict sentences with a tolerance band.** Replace "3 2 1" with "Behind on public proof: 27 reviews against a median of 51 (Clutch, Nov 2026)". "Level" needs a stated band (for example within 10% or one rubric step). | Are we ahead, and by how much? | Existing `standing` | Low |
| 2 | **Deal focus mode.** Pick the deal or the rivals; the whole tab filters to them. Show a dumbbell per measure, sorted by gap size, with the talk track and the proof next to each gap (Klue's know, say, show). One printable screen. | What do I say against them? | Scorecard, battlecard, deal competitors | Medium |
| 3 | **Dot strip per measure** (replaces the range strips). Every firm as a grey dot, us in magenta, the deal rival in a second accent, a tick at the tier 1 median. It shows the whole spread and outliers; a min–max bar hides them. | Where do we sit among all 79? | `MEASURES` | Low |
| 4 | **One encoding for grade and freshness on every chart**: solid for official, half-filled for reported, hollow for estimate; a small clock glyph past 18 months; one legend for the whole tab. | How sure is this? | `grade`, `asOf` | Low |
| 5 | **Scorecard heatmap shaded by percentile within each column**, with a neutral grey for "not better or worse" columns and a sparkline per row once history exists. | Who is strong where? | Scorecard | Low–medium |
| 6 | **Threat matrix**: how often we meet a firm (x) against our win rate against it (y), bubble size for pipeline value, with n printed on every bubble and grey below 5 decided deals. Quadrants: fight, defend, farm, monitor. | Who should we fight? | Deal competitors | Medium (needs deal data) |
| 7 | **Map trails and a "Mover" badge**: hollow ghost marks for last quarter's position, trails only for us, the deal rivals and the top three movers, and a Play button for board decks only. Label all tier 1 firms and any firm in the deal. | Who is moving toward us? | Quarterly snapshots of `pos` | Medium |
| 8 | **Weights a seller can adjust, with presets**: an RFP preset (gates, then price, then proof), a CEO preset (growth, finance depth), a marketing preset (proof, mindshare). Always show the default ranking next to it and keep the weights in exports. | How do we rank for this buyer? | Scorecard | Medium |
| 9 | **Bullet graphs instead of traffic lights** for single measures on profiles: a bar for us, a marker for the rival, and bands in one hue. | How far apart are we? | Scorecard | Low |
| 10 | **Win/loss as a unit chart**: the last 20 decided deals against a firm as 20 squares marked W or L. It is honest about small numbers where a percentage is not. | How do we do against them? | Deal competitors | Low (needs deal data) |

Use with care: a Sankey diagram of deal outcomes (only after 50+ closed deals), Elo ratings (too few head-to-heads), and sentiment streamgraphs (hard to read; use small-multiple lines).

### 5.3 Signature ideas

- **Competitor weather report**: a weekly card per tier 1 rival, built from moves, roles and deals. It shows a forecast line ("Storm front: new Nordic office, +40 roles, met on 3 deals this month"), a confidence grade and its sources. It could become the top of the Monday digest.
- **Deal radar**: concentric rings by threat for the rivals on one deal. Clicking a rival opens its duel with the gaps sorted and talk tracks attached.
- **"They say / we say" overlay**: every gap bar in the duel links to the objection response and the proof point that answers it.
- **Persona lens**: one toggle (CEO, seller, marketing) that trims every chart to the five measures that persona uses.

### 5.4 One data change behind several of these

Trails, momentum, sparklines and the "Mover" badge all need history. Add a quarterly snapshot table (`competitor_score_snapshots`: key, quarter, scorecard JSON, `pos`) written by the scheduler. It is append-only and follows the repo's existing conventions.

## 6. Competitor list: what was added

Research on 5 December 2026: Clutch profiles, company sites, deal press. A sample of the figures was re-checked by hand: Deviniti's and SoftwareMill's Clutch pages and the Darize rebrand. Profil Software's finance score was corrected from 2 to 1 (Clutch shows 20% financial services). Every value carries its source and date; "Not found" where we found nothing. Map placements and finance and AI scores are our estimates, each with its reason.

**Polish (21):** Deviniti, ITMAGINATION (Virtusa since April 2024), Scalo, SoftwareMill (VirtusLab group), Clurgo, Grape Up, Decerto (insurance), Profil Software, Pretius (merged with IN Team in January 2026), BlueSoft (Orange Polska), Startup House, Euvic, Vstorm, deepsense.ai, Comarch, and six light profiles with little or no finance focus, marked "research pending": RST Software, nomtek, j-labs, SoftKraft, ARDURA Consulting, Bright Inventions (Framna since September 2025). Their map position is a placeholder, so their overlap score (about 40) means nothing until they are researched; all six are tier 3.

**Rest of Europe (10):**
- Darize (formerly 7N; Polaris; Denmark)
- Netcompany (Denmark; core banking for 50+ Nordic banks after buying SDC, with Warsaw staff)
- Zühlke (Switzerland)
- Xebia Poland (PGS Software and GetInData)
- Objectivity (Accenture since May 2023; Coventry and Wrocław)
- Luxoft (DXC; Murex and Calypso from Polish centres)
- Itexus, Andersen and Innowise (Warsaw headquarters, founded in Belarus)
- Geniusee (Ukrainian roots, recorded as Ukraine)

**Tier effects**, computed by the existing overlap rule:
- Deviniti (80) enters tier 1 and Software Mind (75) moves to tier 2. The tie at 75 goes to firms with a higher finance score or a size closer to ours.
- Luxoft also scores 80 but is marked as a reference, so it sits in tier 3.
- Itexus, Geniusee, ITMAGINATION and Decerto land near the top of tier 2.
- Sellers should confirm tier 1 now, as the tracker design asks.

**US-headquartered (5), added later the same day:** Vention, Itransition, Intellectsoft, Softjourn and Grid Dynamics. They needed a fourth origin, US ("US-headquartered, delivers from Europe"): migration `0114`, a triangle on the map and a filter. Softjourn (payments, 50% financial services on Clutch, Wrocław office) is the most relevant, and it lands in tier 2. Grid Dynamics (Nasdaq-listed, $411.8 million revenue in 2025, 4,961 people) is a tier 3 reference. Its Clutch listings conflict (some date from its Daxx acquisition), so no Clutch figures are used for it.

**Checks on firms already tracked:** Brainhub (STX Next, December 2024), Droids On Roids (Apadmi, January 2025), Tooploox (Solvd, June 2025), Monterail's three acquisitions and Avenga under KKCG with Qinshift are all already recorded. A listicle claim that Infosys bought Netguru found no support; we treat it as false.

**Also changed:** 27 new names in `backend/rules/vendor_lexicon.yaml`, so vendor intelligence can tag these firms as suppliers at target accounts. Darize is filed as staffing; the rest as engineering partners. Netcompany, Comarch, Luxoft and Xebia were already there.

The new firms' text is in English only. The Polish dictionary (`competitors_pl.json`) needs their strings added; until then the Polish page shows English text for these firms.

## 7. Suggested build order

1. Quick fixes (no new data): the markets denominator (3), the "6 measures" label (4), neutral shading for columns that are not better or worse (5), labels for tier 1 and deal firms on the map (6), and zero against not-found (11).
2. Add price, AWS tier, role mix and review recency to `MEASURES` (gaps 2, 4, 6, 7): the data is already collected.
3. Regulatory readiness gate (gap 1), starting with IAF CertSearch by hand for tier 1 and tier 2.
4. Restructure the tabs into three groups and build deal focus mode (5.1, 5.2 #2).
5. Dot strips, one grade encoding, percentile heatmap (5.2 #3–5).
6. Quarterly score snapshots (5.4), then map trails, a "Mover" badge and momentum.
7. Once deals name competitors: threat matrix, win/loss unit chart, compete KPIs.
8. A fourth origin and the US-headquartered firms; Polish translations for the new firms.

### 7.1 Status (5 December 2026)

| Step | Status |
|---|---|
| 1. Quick fixes | Done |
| 2. Price, AWS tier, role mix, review recency | Done. Clutch's widget shows no review dates, so recency is measured as reviews gained since the quarterly snapshot up to a year earlier. It shows on each profile's Clutch line from the second quarter of snapshots |
| 3. Regulatory gate | Done as a recorded check by hand. IAF CertSearch renders only in a browser, and its API needs an agreement with IAF. Each profile has a "Certificates a bank will ask for" card that links to the register search, already filled in (IAF for ISO 27001 and 22301, IASME for Cyber Essentials). A manager records valid (with number, issuer and expiry), not found or expired (migration `0115`). A register result replaces the firm's own claim everywhere. A certificate past its expiry date counts as expired. The checks themselves (tier 1 first) are still to be done |
| 4. Three tab groups and deal focus | Done (`/competitors/deal/<firm,firm>`) |
| 5. Dot strips, percentile heatmap, grade encoding | Done. Every scorecard value carries the grade and date of the fact behind it. On chart marks, hollow means our estimate and dashed means older than 18 months. In the grid, estimates are italic and old figures are faded |
| 6. Quarterly snapshots, trails, Mover | Done: migration `0113`, a weekly lane that fills in the missing quarter, trails on the map, a movers card on the briefing and a Moved chip on profiles. Each profile shows an overlap-by-quarter sparkline once two quarters are stored |
| 7. Threat matrix, win/loss units, compete KPIs | Done. The KPIs are deals with a named rival, the win rate when a rival is named against the overall rate, and the share of decided deals that name a competitor (how complete the records are) |
| 8. Fourth origin, US firms, Polish strings | Done: 84 firms tracked |

## 8. Sources

Analyst and buyer frameworks:
- ISG Provider Lens quadrant method: https://isg-one.com/research/isg-provider-lens/isg-provider-lens-quadrant
- Everest PEAK Matrix and RFI overview (2025): https://www.everestgrp.com/wp-content/uploads/2025/07/Everest-Group-PEAK-Matrix-Assessment-and-RFI-Overview.pdf
- Gartner Magic Quadrant FAQ: https://www.gartner.com/en/about/magic-quadrant-faq
- Gartner Critical Capabilities for custom software development (abstract, Oct 2026): https://www.gartner.com/en/documents/8502377
- Forrester Wave, modern application development services (Q1 2025): https://www.forrester.com/blogs/announcing-the-modern-application-development-services-wave-q1-2025/
- Forrester Wave changes: https://www.forrester.com/press-newsroom/forrester-wave-enhancements
- Clutch methodology: https://clutch.co/service-providers/how-we-choose-global-2021
- G2 research guidelines (review-age weighting): https://research.g2.com/research-guidelines
- PRA SS2/21 (March 2026 update): https://www.bankofengland.co.uk/-/media/boe/files/prudential-regulation/supervisory-statement/2026/ss221-march-2026-update.pdf
- EBA outsourcing guidelines: https://www.eba.europa.eu/sites/default/files/documents/10180/2551996/38c80601-f5d7-4855-8ba3-702423665479/EBA%20revised%20Guidelines%20on%20outsourcing%20arrangements.pdf
- EIOPA DORA Art. 30 Q&A: https://www.eiopa.europa.eu/qa-regulation/questions-and-answers-database/3474-dora279_en
- IAF CertSearch: https://help.iso.org/en/articles/424922-how-to-verify-an-accredited-certification
- AWS partner tiers: https://aws.amazon.com/partners/services-tiers
- Pay transparency in Polish job ads: https://www.taylorwessing.com/de/insights-and-events/insights/2026/02/eu-pay-transparency-directive

CI platforms:
- Crayon State of CI 2025: https://www.crayon.co/state-of-competitive-intelligence-2025
- Klue and Gong integration: https://klue.com/blog/know-when-your-competitors-are-showing-up-in-deals-introducing-the-klue-gong-integration
- Klue battlecards: https://klue.com/blog/competitive-battlecards-101/
- Clozd competitor view: https://help.clozd.com/hc/en-us/articles/9790096758299

Visualisation:
- Storytelling with Data on colour: https://www.storytellingwithdata.com/blog/apply-color-thoughtfully-in-your-graphs
- Shneiderman 1996: https://webspace.science.uu.nl/~telea001/uploads/VACourse/Shneiderman96.pdf
- NN/g on progressive disclosure: https://www.nngroup.com/articles/progressive-disclosure/
- Against radar charts: https://observablehq.com/blog/avoid-radar-charts
- ONS on showing uncertainty: https://service-manual.ons.gov.uk/data-visualisation/guidance/showing-uncertainty-in-charts
- Robertson et al. 2008, animation against trails: https://faculty.cc.gatech.edu/~stasko/papers/infovis08-anim.pdf
- Datawrapper range and bump charts: https://www.datawrapper.de/docs/how-to-create-a-range-plot, https://www.datawrapper.de/docs/how-to-create-a-bump-chart
- Bullet graph specification: https://en.wikipedia.org/wiki/Bullet_graph
- OECD Better Life Index (weights a user can set): https://truth-and-beauty.net/projects/oecd-better-life-index
- FT Visual Vocabulary: https://github.com/Financial-Times/chart-doctor/blob/main/visual-vocabulary/README.md

New firms (main sources; every seed value carries its own):
- Clutch profiles for Deviniti, Itexus, Scalo, Andersen, Innowise, Geniusee, SoftwareMill, Clurgo, Grape Up, Decerto, Profil Software, Startup House and Vstorm (clutch.co/profile/…, read 5 Dec 2026)
- Darize rebrand (7 Oct 2026): https://www.mainsights.io/ma-news/polaris-backed-danish-it-consultancies-7n-group-and-globeteam-will-operate-under-new-unified-brand-darize-and-pursue-acquisitions-in-poland-norway-and-germany
- Virtusa buys ITMAGINATION: https://www.prnewswire.com/news-releases/virtusa-announces-acquisition-of-itmagination-to-strengthen-digital-transformation-capabilities-302108306.html
- Accenture completes Objectivity: https://newsroom.accenture.com/news/2023/accenture-completes-acquisition-of-objectivity
- Netcompany Poland and Banking Services: https://netcompany.com/careers/poland
- Luxoft Poland: https://career.luxoft.com/pl/
- Comarch squeeze-out: https://biznes.pap.pl/wiadomosci/firmy/comarch-it-parties-now-hold-100-pct-companys-shares-following-compulsory-buyout
- Euvic and Moretime: https://www.euvic.com/post/finnish-company-moretime-joins-the-euvic-group-portfolio/
- Framna buys Bright Inventions: https://framna.com/insights/framna-expands-european-presence-with-acquisition-of-bright-inventions
