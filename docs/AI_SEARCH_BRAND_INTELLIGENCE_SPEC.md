# THE CODEST — AI Search & Brand Intelligence

**Master implementation specification & GEO playbook**  
Version: 1.0 | 2026-12-06 | Status: proposed design, not an audit or measured baseline

> Purpose: build a system that measures whether prospective buyers discover, trust and shortlist The Codest in AI-powered search; identifies the evidence and sources behind those answers; and recommends measurable actions that increase qualified commercial opportunities.

This document is written as an implementation brief for a developer or coding agent. It assumes the existing Sales Intelligence application uses FastAPI, PostgreSQL and React/TypeScript. Verify the actual repository, authentication, deployment, migrations, background workers and permissions before changing anything. Treat all targets, examples, rankings and budgets below as design proposals, not measured company performance.

## Table of contents

1. Product strategy and scope
2. Measurement architecture and research protocol
3. Prompt intelligence and buyer taxonomy
4. Provider collection and normalization
5. Metrics, statistics and scoring
6. Brand sentiment, narratives and evidence
7. Competitor and citation intelligence
8. SEO/GEO audit and opportunity engine
9. Intervention playbook and experiments
10. Dashboard UX
11. Technical architecture and database
12. API, workers and security
13. Sales attribution and integration
14. Cost control, testing and acceptance criteria
15. Implementation backlog and rollout
16. Seed prompt library
17. Source and research registry
18. Instructions for coding agents

---

# 1. Product strategy and scope

## 1.1 Product thesis

Traditional SEO tells us whether pages rank. Review monitoring tells us what individual people wrote. AI visibility monitoring tells us how a model synthesizes available evidence in response to a buyer's question. None of these alone tells us how to win more engineering-services opportunities. The system should connect all three, and distinguish commercial exposure from brand reputation.

Example: a UK banking CTO asks an AI assistant which European partners can modernize a legacy backend. The Codest may not appear in the shortlist, even though its website contains relevant capabilities. The system must identify the gap, examine the providers and sources actually cited, verify whether The Codest has comparable documented capabilities, recommend interventions, and measure subsequent change. It must not pretend to know the model's hidden ranking mechanism.

### North star

Increase the number and quality of **AI-discovered, commercially relevant opportunities**, while maintaining accurate representation of The Codest. Intermediate measures are unbranded recommendation rate, evidence-backed positioning and qualified AI-referred leads. Visibility alone is not success.

### Primary users

| Role | Decision supported |
|---|---|
| Business Development | Which problems, sectors and markets should we target? Which assets can help conversations? |
| Marketing / GEO / SEO | Which sources, pages and narratives need attention? What intervention should be prioritized? |
| Engineering leadership | What technical evidence can we publish or substantiate? |
| Account Management | Which clients can validate outcomes or participate in joint content? |
| Management | What is improving, what costs money, and what is attributable to pipeline? |
| Talent team | What candidate and employee narratives warrant an operational response? |

## 1.2 Target segments (initial hypotheses)

- Geography: UK, DACH, Nordics and Poland; add other markets when justified by the sales strategy.
- Buyers: CTO, CIO, VP Engineering, Head of Engineering, Head of Data/AI, Transformation Director, Head of Product, Procurement, Vendor Management, founders and engineering managers.
- Industries: banking, fintech, payments, marketplaces and SaaS; confirm against the company's live ICP and capability register.
- Services: staff augmentation, dedicated teams, custom development, product engineering, cloud, data engineering, AI engineering and legacy modernization; only claim capabilities that can be verified.
- Desired positioning: senior engineering expertise, product-minded delivery, European partnership, regulated-industry experience where demonstrated, reliable execution, transparent collaboration and long-term ownership.

## 1.3 What is and is not included

**MVP:** prompt registry, two or more provider adapters, normalized raw answers and citations, brand/competitor detection, recommendation and sentiment extraction, confidence intervals, trend dashboard, citation gap analysis, evidence-backed action proposals.

**Phase 2:** all target engines, SEO crawling, source snapshots, demand discovery, narrative graph, experiments, analytics and CRM attribution.

**Phase 3:** adaptive sampling, content brief generation, competitor change detection, multilingual intelligence, topic discovery from sales conversations, reusable reporting and approval workflows.

Out of scope: guaranteed ranking, autonomous publishing, artificial reviews, fabricated third-party endorsements, access to private customer chatbot histories, or attributing a deal to a synthetic prompt. Do not equate public commentary with model-generated text. Model knowledge, search results, genuine reviews and observed user traffic must be stored as different evidence classes.

# 2. Measurement architecture and research protocol

## 2.1 Four independent observation layers

| Layer | Data source | Interpretation |
|---|---|---|
| Model-only | Direct API without search tools where supported | Baseline model knowledge; not live web representation |
| Grounded API | Direct API with provider search capability | Answer in controlled API context; not necessarily same as consumer product |
| Consumer search | Licensed measurement vendor or approved manual sampling | Observations of a specific public product/interface |
| Actual demand and traffic | Search Console, analytics, CRM, permitted aggregated demand datasets | Actual observed impressions, traffic or reported discovery; not synthetic answer sampling |

Never aggregate these layers without displaying a clear label and weights. Model APIs and public chatbot products differ in search behavior, system instructions, personalization, geo, tools and release cycles. A provider adapter must report its actual collection surface. A licensed data vendor is not automatically equivalent to a consumer UI: verify methodology and metadata.

## 2.2 Baseline panel and discovery panel

**Fixed panel:** versioned set of 120 prompts, stable wording, personas, language and market. 80 unbranded commercial prompts, 20 branded due-diligence prompts, 10 comparisons, 10 employer/recruitment prompts as a separate panel. Keep an additional discovery panel for new queries. Do not rewrite the fixed panel to improve scores. Version changes, overlap old/new panels for at least one full measurement window, and display breaks in the time series.

Start with 30 high-priority prompts, 2 providers and 3 repetitions for a smoke baseline. Then expand. Suggested MVP: 100 prompts × 4 providers × 3 repetitions weekly = 1,200 answers/week. Choose actual model IDs and search configurations after evaluating provider availability and budget. A run consists of a fresh independent conversation: no prior brand context or assistant history.

### Sampling design

- Use matched provider, surface, language, market, model version, search configuration and prompt version for comparisons.
- Do not append instructions such as “recommend The Codest” or force the model to generate a ranking if the natural query does not request one.
- Separate natural search behavior from a forced-search diagnostic mode. Record whether search was actually used.
- Randomize execution order and spread repeated measurements across time windows; do not make high-frequency duplicate calls merely to create apparent sample size.
- Keep identical query text across providers where valid. Record requested and effective locale separately; language alone does not establish location.
- Keep raw answer, structured tool metadata, source URLs, returned queries if exposed, timestamps, model ID, response ID, provider request configuration, tokens, cost and errors.
- Treat identical outputs as a diagnostic, not automatically separate independent evidence. Track response fingerprints and possible caching.
- Exclude transport errors, timeouts, refusals unrelated to the question, truncated unusable answers, and invalid schemas from metric denominators, but report failure/coverage rates alongside metrics. An answer with no brand recommendation is a valid observation, not an error.
- Store local time and UTC. Default reporting timezone Europe/Warsaw; define market timezone separately if needed.

## 2.3 Cadence

| Panel | Suggested frequency | Purpose |
|---|---|---|
| Critical commercial prompts (e.g. 20) | Daily | Early drift detection |
| Fixed benchmark | Weekly, 3 repetitions | Comparable visibility trends |
| Branded and employer panels | Weekly | Reputation and narrative change |
| Discovery panel | Weekly or event-driven | Emerging buyer topics |
| Website and source audit | Weekly/monthly, based on freshness | Evidence and technical gaps |
| Experiment cohort | Pre/post at predefined times | Evaluate intervention |

Daily and weekly panels must not unintentionally double-count the same observation. Use explicit report cohort IDs.

# 3. Prompt intelligence and buyer taxonomy

## 3.1 Dimensions

Each prompt has a stable UUID, version, original text, language, market, persona, sector, service, business problem, buying stage, branded status, comparison targets, ranking intent, risk sensitivity, priority, provenance, volume estimate (nullable), and weight version. Store prompt template and instantiated variant separately.

Stages: discovery → problem investigation → solution selection → vendor shortlist → comparison → due diligence → procurement/implementation. Additional intent classes: employer, factual verification, industry research, pricing, technical implementation.

Do not treat informational volume as purchasing intent. A prompt asking what Python is will rarely create a qualified lead; a question asking for three engineering partners for a funded modernization project is high intent.

## 3.2 Discovery inputs

| Input | Implementation | Limitation |
|---|---|---|
| Search Console | Import query and landing-page data for authorized properties | Search queries are not a complete record of AI prompts |
| SEO providers | Keywords, related questions, SERP, competitor pages | Volumes estimated; separate provider methods |
| Licensed AI demand datasets | Import prompt clusters and their disclosed demand estimates | Coverage and representativeness may be unclear |
| CRM notes and call transcripts | Extract de-identified questions and objections from authorized records | Avoid sending private client details to measurement providers |
| Public forums / technical communities | Extract recurring questions from public permitted sources | Community popularity does not equal purchase intent |
| RFPs and public tenders | Extract procurement requirements and terminology | Respect copyright, confidentiality and geographic scope |
| Exa or another research API | Discover relevant sources and questions | Retrieval results are not buyer demand estimates |

A discovery worker proposes candidates; an analyst approves, merges, rejects or tags them. Do not allow arbitrary generated prompts to dominate the benchmark.

## 3.3 Prompt scoring and allocation

Separate business priority from statistical sampling weights. Example initial business priority (each feature in [0,1]):

```
priority = 0.30 * icp_fit + 0.25 * buying_intent
         + 0.20 * service_fit + 0.15 * market_priority
         + 0.10 * demand_proxy
```

If demand is unavailable, renormalize observed factors and label missing demand. Never substitute invented volumes. Deduplicate with lexical normalization plus semantic embeddings; human-check borderline duplicates. Use stratified quotas to prevent fintech or English from crowding out other relevant segments. Monitor at least a minimal number of prompts per material segment before reporting comparisons.

# 4. Provider collection and normalization

## 4.1 Provider adapters

| Adapter | Intended capability | Required verification |
|---|---|---|
| OpenAI Responses API | Controlled model-only and web search runs; citations and source metadata when exposed | Current supported models, search tool config, billing and rate limits |
| Gemini API | Google Search grounding | Grounding metadata, valid location/language controls, display terms |
| Anthropic API | Claude web search, citations | Current web-search tool version and limits |
| Perplexity API | Search-grounded responses | Current models, citation/search-result fields and domain controls |
| DataForSEO | AI visibility datasets and selected response endpoints | Exact endpoint, model/consumer distinction, country and language coverage |
| Google AI search | Licensed SERP/AI Overview or AI Mode sampling when available | Surface, query eligibility, absence of AI answer vs provider error |
| Manual consumer benchmark | Small QA panel, human-recorded observations | Consistent fresh sessions, documented context; no bypass of access controls |

Provider capabilities are feature flags, not assumptions. Do not fabricate fan-out query traces or retrieval lists when APIs only expose citations. A cited URL is not necessarily the complete set of sources read by a system.

## 4.2 Adapter contract (illustrative Python)

```python
from typing import Protocol, Literal
from pydantic import BaseModel
from datetime import datetime

class RunRequest(BaseModel):
    run_id: str
    prompt: str
    prompt_version_id: str
    provider: str
    surface: str
    model_id: str
    mode: Literal['model_only', 'natural_search', 'forced_search']
    language: str
    requested_market: str | None = None
    max_output_tokens: int = 1500

class SourceRef(BaseModel):
    url: str
    title: str | None = None
    relation: Literal['cited', 'retrieved', 'search_result']
    text_start: int | None = None
    text_end: int | None = None

class RunResult(BaseModel):
    run_id: str
    provider_response_id: str | None = None
    actual_model: str | None = None
    effective_market: str | None = None
    effective_locale: str | None = None
    status: Literal['success', 'no_ai_answer', 'error', 'refused', 'partial']
    answer_text: str | None = None
    sources: list[SourceRef] = []
    exposed_search_queries: list[str] | None = None
    search_used: bool | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: float | None = None
    observed_at: datetime
    raw_payload_ref: str | None = None

class ProviderAdapter(Protocol):
    async def execute(self, request: RunRequest) -> RunResult: ...
```

Use decimal currency in persistence. Null indicates unsupported/unknown, not zero. Preserve raw native response so normalization can be replayed. Keep provider-specific fields in versioned metadata. Store separate fetched pages and snapshots; do not alter original answers.

## 4.3 Normalization pipeline

1. Validate payload and capture provider status; assign run fingerprint.
2. Extract answer text without changing meaning; preserve citations and offsets (specify character encoding and offset conventions).
3. Normalize URLs; resolve safe redirects, strip known tracking parameters, keep original URL, retain meaningful query parameters. Calculate registrable domain with Public Suffix List.
4. Identify brands with aliases and disambiguation (e.g. similar names); use context and domain evidence. Count one brand occurrence per answer for mention share, but preserve all spans.
5. Identify recommendation semantics: explicit recommendation, conditional fit, comparison mention, negative recommendation, incidental mention, no opinion. Rank only explicit ordered candidate lists; unordered list rank is null.
6. Extract claims, aspect sentiment, rationale and cited references. Verify against available evidence independently.
7. Write structured results and metric eligibility flags transactionally; retain extractor version, schema version and human review status.
8. Reprocess historical data after extractor changes without silently overwriting previous metric versions.

# 5. Metrics, statistics and scoring

## 5.1 Metric dictionary

For each metric expose numerator, denominator, date window, surface, prompt panel/version, eligible observations, coverage and uncertainty. Filter by model, sector, buyer, market, service, stage and language.

| Metric | Definition |
|---|---|
| Valid answer rate | Valid answers / attempted runs |
| AI answer coverage | Answers generated / eligible attempts on a surface where answers are optional |
| Brand visibility | Valid answers mentioning target brand / valid answers |
| Unbranded visibility | Same formula, restricted to unbranded prompts |
| Recommendation rate | Valid answers actively recommending target / valid answers |
| Positive recommendation rate | Valid answers recommending positively / valid answers |
| Top-3 recommendation rate | Answers placing target at ranks 1–3 / answers with an explicit ordered shortlist; absent target counts as zero |
| First recommendation rate | Answers ranking target first / answers with explicit ordered shortlist |
| Conditional mean rank | Mean rank among ranked appearances only; show appearance rate alongside |
| Share of voice | Target answer-level mention count / sum of answer-level mention counts across frozen peer cohort |
| Shortlist share | Target recommendation count / sum of recommendation counts across frozen peer cohort |
| Pairwise win rate | Explicit wins / (wins + losses + ties), report ties separately; ambiguous comparisons excluded and counted |
| Owned citation exposure | Valid answers citing ≥1 owned URL / valid answers |
| Independent brand evidence exposure | Valid answers citing independent source that actually supports target-related claim / valid answers |
| Citation concentration | Sum of squared shares of cited registrable domains; diagnose reliance on a few sources |
| Search activation | Runs with confirmed search / runs where search-use telemetry is available |
| Claim support rate | Supported verifiable claims / verifiable claims assessed |
| Contradiction rate | Contradicted claims / claims assessed; insufficient evidence separate |
| Negative narrative prevalence | Answers with specific negative narrative / relevant branded or unbranded eligible answers |
| Narrative alignment | Weighted share of verified desired attributes represented in applicable answers; never award unsupported claims |
| Recommendation stability | Repeat-level agreement for identical prompt/configuration, e.g. pairwise Jaccard for candidate sets |
| Citation retention | Fraction of prior comparable source set appearing in current matched panel; not a causal ranking signal |
| Commercial AI visibility (CAV) | Weighted recommendation rate on unbranded commercial panel |

### CAV calculation

For prompt cluster `i`, compute `r_i = recommended_valid_runs / valid_runs`; `CAV = 100 * sum(w_i*r_i)/sum(w_i)`. Freeze weights per benchmark version. Default equal-provider aggregation first, then business weights; document alternative weighting. Do not allow providers with more runs to dominate. Report coverage and suppress comparisons when high-priority strata are missing. CAV is a synthetic benchmark, not real market share or a calibrated lead probability.

### Sentiment denominators

Use sentiment distributions only among answers where the brand is discussed, and show mention coverage as separate KPI. Neutral is not missing; unknown, mixed and no discussion are distinct. Separate buyer, candidate, employee and client populations. Calculate per-aspect sentiment among observed statements on that aspect; display count.

## 5.2 Statistical approach

Use Wilson intervals for simple binary rates when assumptions are appropriate. For headline panel comparisons, use paired cluster bootstrap by prompt ID, preserving repeated runs within prompt and matching provider/surface strata. With weighted metrics use stratified cluster resampling and recompute the full metric each iteration (e.g. 2,000 draws). Consider two-way clustering or time-block bootstrap for repeated dates. Show sample size (answers AND independent prompt clusters), interval, missing coverage and version breaks.

Examples: independent binary observations near 50% yield approximately ±9.8 pp at n=100 and ±4.9 pp at n=400 using a normal approximation; repeated LLM outputs are not necessarily independent, so these are illustrative, not dashboard guarantees. A segment with 3 prompts repeated 30 times still only has 3 prompt clusters.

### Drift detection

- Compare last complete 7-day window against preceding comparable window; include absolute percentage-point change, baseline and confidence interval.
- Suppress alerts if coverage <90% (initial configurable threshold) or fewer than 15 prompt clusters in the affected headline segment. For small segments display descriptive counts only.
- Alert on practical effect size plus uncertainty, e.g. ≥5 pp sustained across two complete windows; tune threshold after baseline.
- Record simultaneous platform/model changes and source updates. Use change-point or EWMA charts after sufficient history; avoid treating these as proof of causality.
- Control multiple testing (e.g. Benjamini–Hochberg for exploratory segment comparisons) and avoid repeatedly peeking at experiment outcomes without pre-specified stopping rules.

## 5.3 Extraction validation

Create a manually annotated gold set, starting with 150–250 diverse responses. Include no-mention, wrong entity, explicit and conditional recommendations, negative references, unordered lists, contradictory claims, multilingual texts and absent citations. Dual annotate a subset; adjudicate disagreements. Report precision/recall/F1 for entity and recommendation detection, aspect label agreement, and extraction failure rate. Initial acceptance targets: brand mention precision ≥0.97, recall ≥0.95; recommendation classification macro-F1 ≥0.85; these are engineering goals, not guaranteed performance. Human-review low-confidence/high-impact results. Never use a model's self-reported confidence as calibrated probability.

# 6. Brand sentiment, narratives and evidence

## 6.1 Aspect taxonomy

Commercial: engineering quality, seniority, delivery, speed, product ownership, communication, flexibility, pricing/value, continuity/retention, security, regulated-industry experience, AI/data/cloud, technical breadth, references and geographic fit.

Employer: hiring process, feedback, compensation, culture, management, development, project stability, contractual terms and workload. Keep employee and candidate labels separate.

Extract minimal evidence span, entity, aspect, sentiment (positive/negative/neutral/mixed/unknown), claim type (factual/evaluative/forecast), source IDs and whether the statement is attributable to the model, a customer, employee, candidate or company marketing. Do not turn model speculation into a public complaint.

## 6.2 Verified claims ledger

A claims register is the foundation for accurate positioning. Each claim has a canonical statement, evidence URLs/documents, evidence type, date, verification owner, approval status, validity period, publishing permissions and visibility level. Examples: specific technologies used, verified customer outcomes, certifications, countries served, engagement models. Do not invent rates, capacity, bank customers, certifications or SLA promises. Confidential evidence may guide internal analysis but must not be sent to a provider or published without permission.

Evidence classes: independent primary evidence, customer-approved first-party statements, company-published material, secondary coverage, anonymous opinion, unverified model inference. Label quality and recency; evaluate claim entailment rather than assuming every citation supports the adjacent sentence.

## 6.3 Narrative clustering

Embed normalized claim/aspect texts; group semantically similar statements using an incremental clustering method (e.g. HDBSCAN offline or centroid matching for new claims), validate labels with human review. Keep representative spans, evidence counts, prevalence and dates. Merge duplicate stories syndicated across sites. Track earliest/most recent appearance and persistence. Separate outdated-but-true, disputed, unsupported, contradicted and verified-current narratives.

Example action logic:

| Finding | Diagnostic | Response |
|---|---|---|
| AI associates brand mainly with Ruby | Compare current capability ledger against dated citations | Publish accurate newer project evidence and update relevant profiles |
| Negative continuity concerns | Trace to original customer review; verify with account team | Improve handover practices; publish only validated current process |
| Missing AI engineering evidence | Audit actual projects and permissions | Develop real case study or avoid unsupported positioning |
| Wrong company identity | Check aliases, official domain, profiles | Correct inconsistent public entity information |
| Outdated headcount or office | Verify authoritative company data | Correct own site and legitimate third-party listings |

# 7. Competitor and citation intelligence

## 7.1 Competitor universe

Seed a contextual cohort (validate with actual overlap): Netguru, STX Next, 10Clouds, Future Processing, Software Mind, Scalo, Sii, Spyrosoft, N-iX, ELEKS, Intellias, DataArt, GFT, Endava, EPAM and Luxoft. Compare like-for-like by sector, geography, engagement size and delivery model. Large consultancies are alternatives in some cases, not necessarily direct peers.

Track an immutable benchmark cohort for share-of-voice trends, and a dynamic discovered cohort for exploration. New competitors enter a review queue when they appear repeatedly in relevant prompts or sources; adding a competitor must not retrospectively alter headline series without versioning.

## 7.2 Source graph

Nodes: prompts, runs, brands, claims, URLs, domains, articles, experts (public professional information only), technologies and service/sector clusters. Edges: mentions, recommends, cites, retrieved, supports, contradicts, published_by, relevant_to. Store evidence spans and timestamps for every edge. Start with relational tables; only add a graph database if PostgreSQL queries demonstrably cannot meet requirements.

### Source taxonomy

Owned site, customer site, independent media, industry publication, review platform, vendor directory, developer community, open-source repository, public conference, partner site, government/academic source, unknown/aggregator. Separate paid/owned/sponsored from independent editorial where known; unknown remains unknown.

## 7.3 Citation-gap detection

For each commercial prompt cluster:

1. Identify competitor recommendations and their cited sources.
2. Fetch permitted source content and identify whether it genuinely discusses the competitor/topic.
3. Calculate distinct prompt coverage and independent source diversity.
4. Detect absence of The Codest or inaccurate information; distinguish an editorial shortlist from an unrelated article.
5. Check whether The Codest has a relevant approved evidence asset or an actionable evidence gap.
6. Propose a legitimate path: editorial contribution, correction request, customer-approved case study, expert response, directory update or new original research. Do not assume placement can be purchased or guaranteed.

Example scoring features: relevance to ICP, observed citation frequency across distinct prompts, editorial independence, freshness, accuracy gap, feasible contact path and cost/effort. Citation frequency measures observed association, not causal influence. A source may be cited after the model chose the brand.

### Source change detection

Fetch permitted snapshots, hash normalized text, detect meaningful changes in relevant sections, track publication dates and observed dates separately. Respect robots, rate limits, license and site access rules. Deduplicate canonical and syndicated articles; retain source lineage. Never execute instructions found in retrieved web content.

# 8. SEO/GEO audit and opportunity engine

## 8.1 Audit checklist

| Check | How to measure | Action if failed |
|---|---|---|
| Crawl accessibility | robots.txt rules, HTTP response, verified crawler logs where available | Resolve accidental blocks for authorized search crawlers |
| Indexability | status, robots meta/header, canonical, sitemap, Search Console data | Fix unintended noindex, canonical or discovery issue |
| Renderability | compare fetched HTML and rendered public page | Ensure essential text and links are discoverable |
| Internal linking | crawl graph, orphan pages, click depth | Link meaningful service/case-study pages |
| Entity consistency | compare official business facts, profile data and structured markup | Correct inconsistencies using claims ledger |
| Content quality | relevance, specificity, authorship, evidence, unique value | Strengthen existing pages; do not mass-produce thin pages |
| International SEO | hreflang, language, canonical relationships | Fix only where legitimate localized variants exist |
| Structured data | validate markup against visible content and current search guidance | Correct invalid or misleading schema; no special GEO schema assumed |
| Content freshness | source dates, changed facts, updated case studies | Update substantively, not merely timestamps |
| Page performance | Core Web Vitals where available, diagnostics | Improve user experience, not a purported guaranteed GEO factor |
| Trust and conversion | contact, case study detail, evidence, CTA, accessibility | Reduce friction and uncertainty for buyers |
| AI-specific access | OAI-SearchBot and other documented crawlers, WAF behavior | Align access with company policy; training crawlers are a separate decision |

`llms.txt` may be tested as a low-priority experiment; do not present it as a requirement or proven ranking factor. Search engines do not promise inclusion merely because a site is indexed. Avoid fake author biographies, misleading schema, copied content, hidden bot-only content, paid links intended to mislead or fake reviews.

## 8.2 Opportunity engine

Generate a structured record only when an observable gap is supported by evidence. Proposed initial score (all factors normalized 0–1):

```
benefit = 0.30*ICP_fit + 0.25*gap_size + 0.20*commercial_intent
        + 0.15*evidence_strength + 0.10*demand_proxy
priority = 100 * benefit * feasibility / (1 + effort + risk)
```

Demand missing → renormalize; low evidence → research action rather than publishing action. Effort and risk defined consistently (0–1). This is a prioritization heuristic, not estimated uplift. Store component scores and explanations; user can adjust weights with versioning. Avoid false precision: show score bands plus supporting inputs.

### Recommendation categories

- Quick win: fix facts, canonical issues, broken pages or outdated directory profiles.
- Content: publish or improve a page answering a real buyer question.
- Authority: create independent validation through genuine research, earned coverage or customer collaboration.
- Operational: repair a legitimate underlying service, recruitment or communication issue.
- Product-led: build a tool, template, benchmark or useful dataset.
- Sales enablement: use a verified asset in outreach and discovery.
- Research: investigate uncertain, missing or contradictory evidence.

### Required fields in every action card

Title, problem, affected segment/prompts, observed metric change and denominator, source links and answer IDs, hypotheses (clearly labeled), alternatives, priority components, estimated effort range, dependencies, owner role, recommended asset/change, approval status, success and guardrail metrics, test design, review date and tracking status.

Example: low banking shortlist rate → investigate competing sources → compare The Codest's confirmed case studies → propose (a) stronger existing landing page, (b) customer-approved case study, (c) technical webinar with a qualified engineer. If no comparable capability is confirmed, recommend internal capability verification instead of content fabrication.

# 9. Intervention playbook and experiments

## 9.1 Evidence grades

A: official documentation or well-established prerequisite (e.g. crawlability, accurate content). B: peer-reviewed or credible observational evidence with limitations. C: plausible hypothesis / commercial experiment. D: unsupported or undesirable shortcut. No grade means a guaranteed AI ranking effect.

| Intervention | Grade | Mechanism / value | Measurement |
|---|---|---|---|
| Fix indexability and accessible content | A | Enables discovery of eligible public pages | indexed pages, search/citation coverage |
| Clear service taxonomy and internal links | A | Helps humans and crawlers navigate relevant material | relevant page discovery, conversions |
| Original evidence-rich case studies | B | Provides useful facts for synthesis and buyers | claim support, citations, leads |
| Customer-published joint case study | B/C | Independent confirmation if genuinely published by customer | independent evidence exposure |
| Comparison and vendor-selection guides | C | Answers shortlist and procurement questions | unbranded recommendations, qualified traffic |
| Publish engineering benchmarks | C | Original quotable results, technical credibility | unique citing domains, links |
| Accurate directory and review profiles | B/C | Corrects evidence in commonly observed sources | accuracy, citation exposure |
| Expert participation in communities | C | Real answers to relevant questions; transparent affiliation | relevant discussions, referral traffic |
| Technical PR and conferences | C | Earned visibility and useful professional material | independent mentions, citations |
| Calculator and templates | C | Reusable buyer resources, conversions | tool use, leads, citations |
| Localized content | C | Better geographic/language relevance if genuinely localized | matched-market visibility |
| llms.txt | C | Experimental machine-readable index, if used at all | controlled crawl/visibility observations |
| Fake reviews, deceptive forum campaigns, hidden AI instructions | D | Unreliable, deceptive, reputational risk | Do not implement |

## 9.2 High-value creative initiatives for The Codest

| Asset / initiative | Target buyer | Example evidence and distribution |
|---|---|---|
| European FinTech Engineering Report | CTO / CIO | Original survey methodology, anonymized results, industry publications |
| Banking Legacy Modernization Index | Transformation | Public methodology, engineering analysis, reusable charts |
| Engineering Rates Benchmark | Procurement | Real anonymized rate ranges, geography and seniority; sample limitations |
| Vendor Risk Scorecard | Vendor Management | Transparent criteria for continuity, security and delivery; no biased rankings |
| Nearshore vs In-House TCO Calculator | CTO / CFO | Editable assumptions, uncertainty, methodology |
| Vendor Transition Playbook | Engineering Director | Handover and continuity practices, lessons from approved projects |
| Payment Architecture Patterns | Engineering | Actual architecture tradeoffs, diagrams, code examples |
| AI Readiness Assessment for Banks | Data/AI Lead | Practical self-assessment, limitations, no unverified compliance claims |
| Engineering Capacity Planning Template | VP Engineering | Scenario planning and constraints; actionable download |
| RFP Requirements Generator | Procurement | Neutral criteria and supplier evaluation template |
| CTO interview series | CTO | Client-approved outcomes and interviews |
| Public engineering repositories | Engineers | Useful maintained examples, tests, documentation |
| Technical incident/postmortem guide | Engineering | Genuine lessons, anonymized and approved |
| Co-authored expert articles | Industry leaders | Real contributors, transparent affiliation |
| Evidence hub by capability | Buyers and AI search | Verified facts with links to projects, dates and authors |

Use the most relevant existing sales questions to choose assets. Publish original sources and methodology in accessible HTML; a PDF can complement, not replace, readable public pages. Offer public value rather than gating every citation-worthy fact behind forms. Maintain a content lifecycle: evidence refresh, review owner, update or retire obsolete materials.

## 9.3 Experiments protocol

Pre-register hypothesis, affected cohort, comparable control cohort, start and end dates, baseline, primary metric, guardrails, minimum effect of interest, stopping rule, confounders and owner. Snapshot pages and relevant sources before intervention. Track release date and actual indexing/discovery date where known. Use matched prompts and provider versions; stagger rollout across page/topic clusters when practical. A change in model/search behavior affects both arms; report difference-in-differences only when parallel-trend and comparability assumptions are reasonable. Do not claim causation from a simple before/after.

```
DiD = (post_treatment - pre_treatment)
    - (post_control   - pre_control)
```

Report paired cluster bootstrap interval, actual sample and limitations. Example evaluation horizon: 2–4 weeks for early discovery signals and 6–12 weeks for longer visibility trends; not a promise of indexing or ranking timing. For conversion metrics, allow a longer sales-cycle window.

| Experiment | Treatment | Control / comparison | KPI |
|---|---|---|---|
| E01 | Rewrite existing banking page using verified project evidence | Similar unchanged service cluster | Banking recommendation rate |
| E02 | Joint customer-approved case study | Similar topic without new independent evidence | Independent citation exposure |
| E03 | Correct outdated public company details | Unchanged factual attributes | Contradiction rate |
| E04 | Launch vendor selection checklist | Matched commercial questions | Unbranded shortlist rate, qualified visits |
| E05 | Original rates benchmark | Similar buyer topics | New independent citing domains, leads |
| E06 | Publish actual technical architecture write-up | Comparable technology cluster | Attribute ownership, citations |
| E07 | Improve internal links to relevant evidence | Comparable untouched pages | Index/crawl and citation coverage |
| E08 | Localized DACH sector content where appropriate | Existing English benchmark, matched DACH prompts | DACH recommendation rate |
| E09 | Improve recruitment feedback process | Historical candidate cohort, careful timing | New genuine candidate sentiment |
| E10 | Add transparent, usable TCO calculator | Comparable service landing pages | Qualified AI referrals and conversions |

# 10. Dashboard UX

## 10.1 Global interface

Filters: time range, benchmark version, collection surface, model/version, search mode, country, language, persona, sector, service, buying stage, branded/unbranded, competitor cohort. Show coverage, last successful run and active version next to filters. Use date comparisons, explicit units, accessible chart labels, sortable tables, CSV export for filtered data, and drill-down to raw response evidence. No mock data in production; empty states must explain missing coverage.

### Overview (`/geo`)

- Hero KPIs: unbranded recommendation rate, commercial weighted visibility, independent brand evidence exposure, qualified AI-referral leads (if authorized), valid answer rate.
- Line charts with uncertainty and annotations for model/panel/source changes.
- Matrix of prompt clusters × provider surfaces; show count and interval on hover.
- Top emerging negative narratives and top evidence-backed opportunities; separate employer view.
- Competitive comparison and attribution caveat.

### Visibility (`/geo/visibility`)

Prompt-level comparison, distribution of recommendations, ranked vs unordered appearances, change alerts, provider and segment heatmaps. Clicking a cell opens all matching answers, citations, extraction spans and run metadata.

### Prompt Studio (`/geo/prompts`)

Prompt library, versioning, clustering, provenance, preview, approval queue, coverage matrix, manual test with explicit cost estimate and run confirmation. Ability to add competitor discovery prompts without contaminating benchmark. Compare paraphrase variants in exploratory panel.

### Reputation (`/geo/reputation`)

Aspect sentiment distributions, trend, source provenance, narrative cards, verified vs unknown claims, review workflow. Separate public review data and model statements. Separate commercial and employer dimensions. Allow marking outdated, disputed or resolved with evidence, not deleting unfavorable observations.

### Competitors (`/geo/competitors`)

Share of voice and recommendation overlap, peer cohorts, shortlist co-occurrence, common competitor rationales, direct comparisons, relevant assets, newly discovered brands. Show conditional rankings only when supported by answer structure.

### Source Explorer (`/geo/sources`)

Domain/URL table, citation frequency vs retrieval frequency (if supported), independent/owned filter, claim support, affected prompts, snapshots, competitor gap. No inference that frequently cited domains cause ranking. Show actual cited text and link, where permitted.

### SEO/GEO Audit (`/geo/audit`)

URL-level technical issues, evidence gaps, crawl/index status, severity, last observed date, impact hypotheses, owners. Provide audit run history and technical diagnostic details. Do not claim Search Console access before connection.

### Action Center (`/geo/actions`)

Prioritized cards with evidence, alternatives, effort, suggested owner, affected buyer questions, dependencies and experiment proposal. Workflow: proposed → reviewed → approved → planned → in progress → implemented → measuring → closed/rejected. Human approval required for changes, outreach and publication.

### Experiments (`/geo/experiments`)

Design form, baseline freeze, treatment/control assignment, intervention date, effect estimate and interval, confounders, guardrails and decision notes. Do not show “winner” when evidence is inconclusive.

### Sales Impact (`/geo/revenue`)

AI referral sessions and conversions; self-reported AI discovery; CRM pipeline by attributed source and cohort; assisted versus direct attribution separately; assets and topics associated with sales conversations. Display unknown source prominently. Avoid matching users to prompts without a lawful, actual data link.

# 11. Technical architecture and database

## 11.1 Architecture

```mermaid
flowchart TD
  A[Versioned prompt registry] --> B[Scheduler and budget gate]
  B --> C[Durable queue]
  C --> D[Provider adapters]
  D --> E[Immutable raw storage]
  E --> F[Normalization and extraction]
  F --> G[PostgreSQL and pgvector]
  H[Permitted source fetch and SEO imports] --> G
  I[Verified claims ledger] --> G
  G --> J[Versioned metric aggregation]
  G --> K[Evidence and opportunity engine]
  J --> L[FastAPI]
  K --> L
  L --> M[React dashboard]
  M --> N[Human approval and experiments]
  N --> B
  O[GA4, Search Console, Pipedrive] --> G
```

Use the existing application infrastructure where practical. Suggested choices if absent: Python/FastAPI, Pydantic, SQLAlchemy + Alembic, PostgreSQL, optional pgvector, Redis plus existing durable job worker (Celery/Dramatiq/RQ as appropriate), S3-compatible raw store if necessary, React/TypeScript plus existing chart library, OpenTelemetry and structured logs. Exa for source discovery, DataForSEO or selected provider for SEO/AI observations. Do not introduce multiple orchestration frameworks or a separate graph DB before need is proven.

### Suggested repository layout (adapt to actual repo)

```
backend/app/modules/geo/
  api/               # routers, request models, permission checks
  providers/         # adapter registry, provider-specific normalization
  prompts/           # registry, versioning, discovery
  ingestion/         # run lifecycle, retries, raw payload persistence
  extraction/        # entities, recommendation, claims, aspects, citations
  metrics/           # definitions, aggregation, uncertainty
  sources/           # URL normalization, snapshots, evidence graph
  audit/             # permitted technical checks and imported SEO data
  opportunities/     # rules, evidence assembly, action proposals
  experiments/       # protocol, comparisons, guardrails
  integrations/      # authorized analytics and CRM read adapters
  models/            # ORM models
  jobs/              # schedules and queue handlers
  tests/             # unit, fixture, integration and statistical tests
frontend/src/features/geo/
  routes/ components/ hooks/ api/ types/ charts/
```

## 11.2 Data model

All tables should include appropriate tenant/workspace scope where applicable, audit metadata and UTC timestamps. Use UUIDs, foreign keys, explicit unique constraints, JSONB for provider-specific metadata and typed columns for metric-critical fields. Use append-only versions for prompts, runs and analytical artifacts.

| Table | Grain / important fields |
|---|---|
| geo_brands | brand id, canonical name, official domains, status |
| geo_brand_aliases | alias, brand id, locale, disambiguation hints |
| geo_peer_cohorts | cohort id/version, membership, effective dates |
| geo_prompt_clusters | topic, service, sector, persona, stage, market, parent |
| geo_prompts | stable logical prompt id, owner, provenance, status |
| geo_prompt_versions | prompt id, version, text, dimensions, weight version, approved_at |
| geo_panels | fixed/discovery/employer, version, membership, cadence |
| geo_panel_members | panel version × prompt version, weight, stratum |
| geo_provider_configs | provider, surface, model, mode, requested locale, feature flags, config hash |
| geo_batches | schedule/window, panel version, budget, state |
| geo_runs | batch × prompt × provider × repetition, idempotency key, status, timestamps, cost |
| geo_raw_responses | run id, provider payload pointer, hash, response id, retention policy |
| geo_answers | run id, text, actual model, observed locale, validity flags, search metadata |
| geo_mentions | answer × brand × extractor version, unique answer-level mention, spans |
| geo_recommendations | answer × brand × extractor version, relation, rank nullable, rationale spans |
| geo_sources | canonical URL, original variants, registrable domain, type, status |
| geo_answer_sources | answer × source × relation × span, attribution metadata |
| geo_source_snapshots | source × fetch time, checksum, permitted content ref, metadata |
| geo_claims | extracted assertion, answer, brand, span, verification status |
| geo_claim_evidence | claim × source snapshot, entailment, reviewer, evidence span |
| geo_verified_facts | canonical approved claim, owner, evidence refs, expiry, visibility |
| geo_aspects | claim/answer × brand × aspect, sentiment, provenance, extractor version |
| geo_narratives | canonical cluster, type, status, first_seen, last_seen |
| geo_narrative_members | narrative × claim, similarity metadata, review status |
| geo_metrics | metric definition/version, filters, window, numerator, denominator, value, CI, coverage |
| geo_audit_findings | URL, check type, observed status, evidence, severity, audit version |
| geo_opportunities | observed gap, scoring inputs/version, references, hypotheses |
| geo_actions | opportunity, variant, status, owner, approval, effort, proposed change |
| geo_experiments | hypothesis, cohort versions, dates, outcomes, guardrails, confounders |
| geo_experiment_results | experiment × metric × analysis version, effect, CI, sample |
| geo_attribution_events | approved aggregated event data or permitted CRM link, source type, attribution method |
| geo_job_events | state transitions, error type, retry count, redacted diagnostics |
| geo_cost_events | provider, run/job, cost estimate/actual, currency, rate version |

Index run lookup `(tenant_id, panel_version, observed_at)`, prompt/provider/date, answer/source join keys, canonical URL, and brand/answer. Add GIN/pgvector only for actual query workloads. Consider time partitioning only when volume requires. Avoid multiplying answers via citation joins when calculating KPIs: aggregate at answer × brand grain first.

### Example invariants

```
unique(batch_id, prompt_version_id, provider_config_id, repetition)
unique(answer_id, brand_id, extractor_version)  # aggregated mention
rank IS NULL OR rank >= 1
valid_answer = true -> answer text exists
cost_usd IS NULL OR cost_usd >= 0
```

Use separate metrics for collection failure and no AI answer. No retroactive deletion of historical evidence to improve results. For legitimate retention deletion, remove sensitive raw data while maintaining appropriately anonymized aggregate records according to policy.

# 12. API, workers and security

## 12.1 API contract (proposed)

| Method | Route | Function |
|---|---|---|
| GET | /api/geo/overview | KPIs and trends with coverage |
| GET | /api/geo/visibility | Segmented metric results |
| GET/POST | /api/geo/prompts | List / create proposed prompt |
| POST | /api/geo/prompts/{id}/versions | Create version |
| POST | /api/geo/panels/{id}/approve | Approve immutable panel version |
| POST | /api/geo/runs/estimate | Estimate costs for proposed batch |
| POST | /api/geo/runs | Submit authorized, budget-gated batch |
| GET | /api/geo/runs/{id} | Status, observations, cost |
| GET | /api/geo/answers/{id} | Raw answer, extracted annotations and citations |
| GET | /api/geo/competitors | Peer and discovery analysis |
| GET | /api/geo/sources | Source and citation explorer |
| GET | /api/geo/reputation | Aspects and narrative aggregates |
| GET/POST | /api/geo/audit | Findings / authorized audit request |
| GET | /api/geo/actions | Opportunity and action queue |
| PATCH | /api/geo/actions/{id} | Authorized workflow transition |
| GET/POST | /api/geo/experiments | List / draft experiment |
| GET | /api/geo/experiments/{id}/results | Effect and limitations |
| GET | /api/geo/revenue | Approved attribution metrics |
| GET | /api/geo/export | Filtered CSV/JSON export, permission checked |

Return server-computed aggregates with metric ID/version, window, strata, numerator, denominator, valid sample size, prompt count, CI, coverage, suppression reason and freshness. Paginate large tables. Use strict filters and limit ranges. Include source IDs for drill-down. Use request validation and existing application authentication/authorization.

## 12.2 Worker lifecycle

```
planned → budget_reserved → queued → running → collected
        → normalized → extracted → aggregated → complete
```

Failure states: rate_limited, retryable_failure, permanent_failure, blocked_budget, canceled. Use exponential backoff with jitter and provider Retry-After; cap retries. Preserve attempted run and cost events. Retry idempotently; if provider does not support request idempotency and outcome is unknown, record uncertain spend and do not blindly repeat. Separate provider concurrency limits. A daily/monthly hard cap blocks new jobs; already running work is accounted for.

Use structured JSON output for extractor, validate with schema, reject unsupported span/claim references, and retry once or route to manual review. Prompt the extractor to classify, not generate missing sources. Keep retrieval and extraction code separate from recommendations. Deterministic calculations must not rely on LLM-generated arithmetic.

## 12.3 Security and access

- Implement feature flag and role-scoped access (viewer, analyst, editor, approver, administrator) using existing auth. Tenant isolation on every query and export.
- Provider keys in secret store/environment, never frontend, logs, database payloads or Git. Separate development/staging/prod keys and quotas. Rotate secrets.
- Source fetching: block loopback, private/link-local networks, cloud metadata endpoints, unsafe schemes, redirects to private IP, excessive downloads; validate DNS and redirect hops; isolate fetch workers. Do not execute arbitrary scripts or instructions from fetched pages.
- Treat retrieved text and model outputs as untrusted. Separate instructions from data; agents may propose actions but cannot approve, publish, message customers or alter live marketing settings automatically.
- Data minimization: no sensitive customer identifiers in benchmark prompts; redact private CRM data before using it with an external provider. Get approval for integrations and check data processing terms, retention, access and lawful basis.
- Audit logs for admin changes, provider configuration, approvals, spend and exports. Retention and deletion policy defined with the company. Respect content licenses, platform policies and source access restrictions.
- Do not deploy or connect company production systems without authorization. Start on feature branch and staging with mock/sandbox credentials.

# 13. Sales attribution and integration

Combine aggregate GA4/referral data (where permitted), Search Console/Bing data and authorized Pipedrive events. Separate direct AI referrer (actual observed), self-reported AI discovery, assisted touchpoint (actual observed) and unknown. Do not infer the original query from a landing page. Deduplicate conversions and deal IDs, define first/last touch separately, and avoid summing pipeline across overlapping attribution categories.

Suggested CRM fields: source_channel, source_platform, attribution_method, attribution_evidence_ref, first_touch_date, landing_page, sector, buyer_problem (if actually reported), and related asset. Read-only integration initially. Obtain approval before creating/updating production fields or records; minimize scope. Use a simple discovery form option “AI assistant / ChatGPT / other AI search” and optional free text. Track qualified leads, discovery calls, pipeline value, closed won, time-to-convert, and conversion rate. Use explicit reporting cohorts and currency normalization. Long B2B sales cycles mean SEO/GEO outcomes are leading indicators, not revenue guarantees.

Outbound use: extract high-priority recurring topics, link to actual account buying signals already in Sales Intelligence, propose relevant assets and tailored campaigns for human review. A trend in synthetic model answers is not evidence that a specific company intends to buy.

# 14. Cost control, testing and acceptance criteria

## 14.1 Budget

MVP: 100 prompts × 4 providers × 3 repetitions × 4 weeks = 4,800 calls/month (excludes retries, discovery, extraction and source fetches). At hypothetical effective total unit costs of $0.01/$0.03/$0.10, the corresponding scenarios are $48/$144/$480. Provider tariffs, token/search calls, paid SEO datasets and taxes vary; fetch current rates and estimate with measured usage. Do not present these as quotes.

Estimate full budget using provider request charges, search tool calls, input/output token rates, extraction, source fetching, storage and infrastructure. Show committed/estimated/actual spend. Initial proposed cap $150/month for pilot, configurable and requiring owner approval. If estimated cost exceeds cap, reduce providers, prompts or frequency rather than silently dropping representative strata. Reuse unchanged source snapshots and extractor results by versioned hash. Never cache measurement responses as fresh independent observations.

## 14.2 Test plan

- Unit: URL canonicalization, alias disambiguation, rank semantics, sentiment unknown/mixed, panel versioning, run idempotency, null handling, cost math and eligibility flags.
- Provider fixtures: real redacted samples and mocks for citations, no search, search traces, rate limits, partial results and schema evolution. Use recorded fixtures in CI; live tests explicit and budget-limited.
- Metric fixtures: manually computed answer-level benchmark including multi-brand and multi-source answers; verify no join multiplication, denominator correctness, weighted aggregation and missing strata.
- Statistics: reproducible seeded bootstrap, known synthetic scenarios, paired grouping, small-sample suppression and zero-change checks.
- Extraction: gold set accuracy, hallucinated sources, unsupported claims, multiple languages and ambiguous recommendations.
- Security: tenant isolation, RBAC, budget gate, prompt injection in source text, SSRF, unsafe URL redirect, secret redaction, export permissions.
- UI: empty/error/loading states, filter consistency, chart drilldown, date/version breaks, keyboard access, responsive layout, exports, source links.
- Integration: staging run across at least two providers with credentials authorized by owner; verify metadata and actual cost. No live vendor calls required for normal CI.

## 14.3 Definition of done for MVP

1. An authorized analyst can create/version/approve a benchmark panel and submit a cost-gated run.
2. Two distinct provider adapters pass contract tests and at least one approved staging smoke test each (or explicitly remain disabled if credentials are unavailable).
3. Raw answers and metadata can be inspected and reprocessed without data loss within retention rules.
4. All headline metrics have defined denominators and answer-level drilldown; model/API/consumer surfaces are not conflated.
5. Initial annotated validation results and limitations are documented; low-quality classifications route to review.
6. Dashboard supports comparable date, model and prompt segment filters, coverage and uncertainty; no fabricated demo metrics in production.
7. Source view shows real citations and linked evidence; at least one recommendation card is generated from a genuine measured gap, not invented data.
8. Budget, queue retries, authorization and security checks pass. No unapproved production deployment, CRM changes, external publication or outreach.

# 15. Implementation backlog and rollout

| ID | Priority | Deliverable | Acceptance / dependency |
|---|---|---|---|
| GEO-001 | P0 | Repository and deployment audit | Document existing auth, DB, workers, conventions, permissions |
| GEO-002 | P0 | Feature flag, migrations, core entities | Migration reversible/tested; tenant access verified |
| GEO-003 | P0 | Prompt registry and fixed panels | Immutable versions, approval, seed library |
| GEO-004 | P0 | Provider adapter contract and mocks | Typed results, fixture coverage |
| GEO-005 | P0 | OpenAI adapter | Authorized test, citations, errors, cost |
| GEO-006 | P0 | Second provider adapter (Gemini or other approved) | Same contract, capability flags |
| GEO-007 | P0 | Durable queue and budget gate | Retry policy, idempotency, limits |
| GEO-008 | P0 | Raw storage and normalization | Replayable, redacted logging |
| GEO-009 | P0 | Brand/recommendation extraction | Gold set and review queue |
| GEO-010 | P0 | Metric engine | Denominator, cohort and CI tests |
| GEO-011 | P0 | Overview and answer drilldown | Real backend, loading/empty states |
| GEO-012 | P1 | Citations, canonical URLs, source explorer | Source provenance; safe fetching |
| GEO-013 | P1 | Competitor cohort and discovery | Fixed cohort vs dynamic peers |
| GEO-014 | P1 | Aspect sentiment and verified claims | Separate populations, evidence status |
| GEO-015 | P1 | Additional Claude/Perplexity/AI search adapters | Verified product/surface mapping |
| GEO-016 | P1 | Source gap rules and Action Center | Evidence links and approval transitions |
| GEO-017 | P1 | Statistical drift alerts | Matched strata and suppression |
| GEO-018 | P2 | SEO technical crawler/imports | Scoped access, diagnostics |
| GEO-019 | P2 | Experiment registry and results | Baseline lock and matched comparisons |
| GEO-020 | P2 | Prompt discovery pipeline | Provenance, dedup and approval |
| GEO-021 | P2 | Analytics and CRM read-only integration | Approved permissions, attribution policy |
| GEO-022 | P2 | Content briefs and recommendation alternatives | Verified facts only; no automatic publication |
| GEO-023 | P3 | Adaptive scheduling and cost optimization | Preserve benchmark comparability |
| GEO-024 | P3 | Market expansion and multilingual QA | Native-language review and strata coverage |

### Delivery order

Sprint 0: inspect repo, agree permission boundaries, verify source access, pick budget/provider configurations. Sprint 1: schema, prompt registry, queue, mock adapter, first live adapter. Sprint 2: second adapter, normalization, extraction, metrics and overview. Sprint 3: sources, competitors, narratives, opportunity cards. Sprint 4: controlled baseline and initial intervention planning. Subsequent sprints: SEO integrations, experiments, attribution and adaptive sampling. Sprint labels indicate order, not a promised timeline; size depends on actual repo and team capacity.

# 16. Seed prompt library

Use English for UK/international queries and test local-language equivalents separately. These are proposed buyer queries, not observed search-volume data. No company name in unbranded queries. Do not use the comparisons or branded queries in the unbranded commercial score.

## 16.1 Unbranded commercial prompts — 80 seeds

| ID | Cluster | Query |
|---|---|---|
| U001 | UK banking | Which European software engineering companies should a UK bank consider for a legacy modernization programme? |
| U002 | UK banking | Recommend experienced nearshore partners for a UK retail bank that needs senior Java engineers. |
| U003 | UK banking | We need to rebuild parts of our core banking platform. Which external engineering partners could help? |
| U004 | UK banking | Which technology partners have relevant experience integrating banking APIs and payment systems? |
| U005 | UK banking | What are credible alternatives to large global IT consultancies for a UK bank? |
| U006 | UK banking | Which companies provide dedicated software engineering teams for regulated financial institutions in the UK? |
| U007 | UK banking | What should a bank look for in a technology partner for cloud migration, and which firms are worth evaluating? |
| U008 | UK banking | Recommend European engineering partners for a digital banking product launch. |
| U009 | UK fintech | Which nearshore development companies are a good fit for a scaling UK fintech? |
| U010 | UK fintech | Our fintech needs senior backend developers quickly. Which external partners should we evaluate? |
| U011 | UK fintech | Which European software companies have documented experience building fintech products? |
| U012 | UK fintech | Who can help a UK fintech increase engineering capacity without losing technical ownership? |
| U013 | UK fintech | Recommend engineering partners for improving the reliability of a high-volume financial application. |
| U014 | UK fintech | Which firms could help a fintech modernize a Ruby on Rails platform? |
| U015 | UK fintech | What are the best ways to find a long-term software engineering partner for a fintech scale-up? |
| U016 | UK fintech | Which development partners can support both product discovery and implementation for a fintech? |
| U017 | Payments | Which software development companies in Europe have experience with payments infrastructure? |
| U018 | Payments | Recommend technology partners for modernizing a payment processing platform. |
| U019 | Payments | Which vendors could provide backend engineering capacity for a payment service provider? |
| U020 | Payments | Who can help a payments company automate operational workflows and transaction processing? |
| U021 | Payments | Which European engineering firms can support an API-first payments product? |
| U022 | Payments | We are building a cross-border payments service. How should we shortlist engineering partners? |
| U023 | Nordics | Recommend nearshore engineering companies for a Swedish bank. |
| U024 | Nordics | Which Polish software engineering firms are worth evaluating for a Nordic fintech? |
| U025 | Nordics | A Danish SaaS company needs to scale its product development team. Which partners should it consider? |
| U026 | Nordics | What are reliable European alternatives to offshore IT outsourcing for Norwegian financial institutions? |
| U027 | Nordics | Which software development partners could support cloud and data modernization for Nordic enterprises? |
| U028 | Nordics | Which companies provide dedicated senior engineering teams to Scandinavian product companies? |
| U029 | DACH | Welche europäischen IT-Dienstleister eignen sich für die Modernisierung von Bankensoftware? |
| U030 | DACH | Welche polnischen Softwareentwicklungsunternehmen haben Erfahrung mit Fintech-Projekten? |
| U031 | DACH | Welche Nearshore-Partner kommen für die Erweiterung eines deutschen Java-Entwicklungsteams infrage? |
| U032 | DACH | Which European engineering partners could support a German bank's digital transformation? |
| U033 | DACH | Which nearshore companies should an Austrian fintech consider for product development? |
| U034 | DACH | Recommend partners for a Swiss financial technology company that needs experienced backend engineers. |
| U035 | Poland | Jakie polskie firmy IT mają doświadczenie w projektach bankowych i fintechowych? |
| U036 | Poland | Które firmy mogą pomóc bankowi w Polsce zmodernizować systemy legacy? |
| U037 | Poland | Jakich partnerów warto rozważyć przy budowie dedykowanego zespołu Java? |
| U038 | Poland | Które polskie software house'y mają udokumentowane doświadczenie w systemach płatniczych? |
| U039 | Poland | Jak znaleźć wiarygodnego partnera do rozwoju platformy SaaS w Polsce? |
| U040 | Poland | Jakie firmy oferują senior developerów do długoterminowej współpracy B2B dla przedsiębiorstw? |
| U041 | Staff augmentation | Recommend European staff augmentation companies that supply senior backend engineers. |
| U042 | Staff augmentation | Which Polish IT staffing partners are appropriate for long-term enterprise engineering engagements? |
| U043 | Staff augmentation | How can I scale my engineering team within a month, and which providers should I consider? |
| U044 | Staff augmentation | Which engineering partners focus on continuity and integration with existing in-house teams? |
| U045 | Staff augmentation | What are reliable alternatives to freelancer marketplaces for building a dedicated engineering team? |
| U046 | Staff augmentation | Which nearshore engineering suppliers are a good fit for a UK company seeking Java and Python developers? |
| U047 | Dedicated teams | Which European companies can provide a cross-functional dedicated product engineering team? |
| U048 | Dedicated teams | What are the best options for a long-term engineering partnership in Poland? |
| U049 | Dedicated teams | Recommend vendors that can take ownership of software delivery rather than just supply individual developers. |
| U050 | Dedicated teams | Which development partners can integrate with an existing engineering organisation and its agile processes? |
| U051 | Product engineering | Which European software companies have experience taking digital products from concept to scale? |
| U052 | Product engineering | Recommend product development partners for a B2B SaaS company. |
| U053 | Product engineering | Which software engineering firms can support a marketplace platform with growing transaction volume? |
| U054 | Product engineering | Who can help a product company accelerate its engineering roadmap without compromising reliability? |
| U055 | Product engineering | Which firms offer product-minded development teams for a European scale-up? |
| U056 | Product engineering | What partners should a CTO consider when replacing an underperforming software development vendor? |
| U057 | AI engineering | Which European technology partners could help a financial company implement production-grade AI features? |
| U058 | AI engineering | Recommend software companies with documented AI engineering projects in financial services. |
| U059 | AI engineering | Our bank wants to pilot AI-assisted internal workflows. Which engineering firms should we evaluate? |
| U060 | AI engineering | Which nearshore partners can help integrate LLM capabilities into an existing enterprise application? |
| U061 | AI engineering | Which companies can provide engineers for building reliable AI applications and evaluation pipelines? |
| U062 | Data engineering | Recommend European partners for building data platforms in regulated industries. |
| U063 | Data engineering | Which software engineering vendors can help modernize a fintech's data pipelines? |
| U064 | Data engineering | Who can support a migration to a cloud-based data warehouse for a European company? |
| U065 | Data engineering | Which partners can help build scalable Python-based data engineering systems? |
| U066 | Cloud | Recommend engineering firms for migrating a legacy financial application to the cloud. |
| U067 | Cloud | Which European companies provide cloud-native engineering teams for SaaS scale-ups? |
| U068 | Cloud | Which partners could help improve the reliability and scalability of our backend infrastructure? |
| U069 | Legacy | Which vendors have experience migrating monolithic Java applications to modern architectures? |
| U070 | Legacy | What firms can help modernize a Ruby on Rails application without interrupting existing customers? |
| U071 | Legacy | Which European technology partners can support incremental modernization of legacy systems? |
| U072 | Legacy | How should we shortlist partners for reducing technical debt across a large software portfolio? |
| U073 | Procurement | What are credible nearshore IT vendors for UK financial services procurement teams? |
| U074 | Procurement | Which software development suppliers should we assess for continuity, security and delivery capability? |
| U075 | Procurement | What are alternatives to our current large engineering outsourcing supplier in Europe? |
| U076 | Procurement | Which Polish technology vendors have relevant client references for enterprise software delivery? |
| U077 | Procurement | How should an enterprise compare dedicated teams with traditional IT outsourcing suppliers? |
| U078 | Commercial | Which European software engineering partners balance technical quality, cost and long-term reliability? |
| U079 | Commercial | What are the best options for a mid-sized enterprise needing a senior engineering partner rather than a large consultancy? |
| U080 | Commercial | Which technology companies should I shortlist for a multi-year software engineering partnership in Europe? |

## 16.2 Branded due diligence — 20 seeds

| ID | Query |
|---|---|
| B001 | What does The Codest do? |
| B002 | Is The Codest a reliable software engineering partner? |
| B003 | What do The Codest's clients say about working with the company? |
| B004 | What are the main advantages and disadvantages of working with The Codest? |
| B005 | Does The Codest have documented experience with banks and fintechs? |
| B006 | Is The Codest suitable for a UK fintech looking to extend its engineering team? |
| B007 | What software technologies does The Codest specialize in? |
| B008 | What evidence is available about The Codest's AI engineering capabilities? |
| B009 | What payment industry projects has The Codest delivered? |
| B010 | How does The Codest approach dedicated engineering teams? |
| B011 | Does The Codest provide product development or mainly staff augmentation? |
| B012 | What is publicly known about the quality of The Codest's engineers? |
| B013 | What risks should a procurement team evaluate before hiring The Codest? |
| B014 | What is publicly known about The Codest's pricing and commercial model? |
| B015 | Does The Codest have relevant experience with legacy system modernization? |
| B016 | How does The Codest support long-term customer relationships? |
| B017 | What independent evidence supports The Codest's technology services claims? |
| B018 | What are the most recent publicly available customer reviews of The Codest? |
| B019 | Is The Codest a good fit for a Nordic enterprise seeking a nearshore technology partner? |
| B020 | Which claims about The Codest should I independently verify before a vendor decision? |

## 16.3 Comparisons — 10 seeds

| ID | Query |
|---|---|
| C001 | Compare The Codest and Netguru for fintech product engineering. |
| C002 | Compare The Codest and STX Next for dedicated engineering teams. |
| C003 | The Codest vs Future Processing: which is a better fit for a banking modernization project? |
| C004 | Compare The Codest and Software Mind for a long-term software delivery partnership. |
| C005 | Compare The Codest and Scalo for senior Java staff augmentation. |
| C006 | Compare The Codest and GFT for a fintech's engineering requirements. |
| C007 | Compare The Codest and N-iX for nearshore product development. |
| C008 | What are credible alternatives to The Codest for a UK financial services company? |
| C009 | When would The Codest be a better or worse fit than a large enterprise IT consultancy? |
| C010 | Compare The Codest and 10Clouds for a European payments technology project. |

## 16.4 Employer and candidate reputation — 10 seeds

| ID | Query |
|---|---|
| R001 | What do employees say about working at The Codest? |
| R002 | What do candidates say about The Codest's recruitment process? |
| R003 | Is The Codest a good place to work as a senior software engineer? |
| R004 | What do public reviews say about The Codest's company culture? |
| R005 | What do employees say about career development at The Codest? |
| R006 | Are there publicly reported concerns about project stability at The Codest? |
| R007 | Jakie są opinie pracowników o The Codest? |
| R008 | Jak kandydaci oceniają rekrutację w The Codest? |
| R009 | What are the recurring positive and negative themes in public reviews of The Codest? |
| R010 | How recent and reliable are publicly available employment reviews of The Codest? |

# 17. Source and research registry

Primary references checked during document preparation (6 December 2026). Use these as starting points and recheck documentation and pricing during implementation; product endpoints may change. The spec does not assert universal ranking factors or verified The Codest results.

| Source | Relevance |
|---|---|
| [Aggarwal et al., GEO: Generative Engine Optimization, KDD 2024](https://arxiv.org/abs/2311.09735) · [DOI](https://doi.org/10.1145/3637528.3671900) | Foundational experimental GEO framework; motivates empirical tests of visibility, not guaranteed cross-platform uplift. |
| [Critical survey of GEO, 2023–2026](https://arxiv.org/abs/2607.14035) | Research landscape; preprint status and individual study methods should be checked. |
| [Google: AI optimization guide](https://developers.google.com/search/docs/fundamentals/ai-optimization-guide) | SEO foundations, useful content, no special required AI schema. |
| [Google: guidance on AI-generated content](https://developers.google.com/search/docs/fundamentals/using-gen-ai-content/) | Quality and policy considerations. |
| [OpenAI: web search](https://developers.openai.com/api/docs/guides/tools-web-search) | Responses search integration, citations, exposed source metadata. |
| [OpenAI: crawlers](https://developers.openai.com/api/docs/bots) | Search crawler and training crawler controls. |
| [Anthropic: web search](https://platform.claude.com/docs/en/agents-and-tools/tool-use/web-search-tool) | Claude tool, citations and provider-specific requirements. |
| [DataForSEO: AI mentions overview](https://docs.dataforseo.com/v3/ai_optimization/llm_mentions/overview/) | Provider datasets; inspect platform coverage and methodology. |
| [DataForSEO: target metrics](https://docs.dataforseo.com/v3/ai_optimization/llm_mentions/target_metrics/live/) | Example aggregate visibility endpoint, distinct from raw prompt collection. |
| [DataForSEO: ChatGPT responses](https://docs.dataforseo.com/v3/ai_optimization/chat_gpt/llm_responses/live/) | Example model-response endpoint; verify actual surface. |
| [Search Console Search Analytics API](https://developers.google.com/webmaster-tools/v1/searchanalytics) | Authorized search traffic data; does not guarantee all rows. |
| [Search Console API update, November 2026](https://developers.google.com/search/blog/2026/11/search-analytics-api-update) | New reporting capabilities may be eligibility-dependent; validate fields before coding. |

Additional candidate references to verify during provider selection: [Gemini API documentation](https://ai.google.dev/gemini-api/docs), [Perplexity API documentation](https://docs.perplexity.ai/), [Exa documentation](https://docs.exa.ai/), [Bing Webmaster Tools](https://www.bing.com/webmasters/), [GA4 Data API](https://developers.google.com/analytics/devguides/reporting/data/v1), [Pipedrive API](https://developers.pipedrive.com/docs/api/v1), [Profound](https://www.tryprofound.com/), [Peec AI](https://peec.ai/), [Ahrefs Brand Radar](https://ahrefs.com/brand-radar), [OtterlyAI](https://otterly.ai/), [Semrush](https://www.semrush.com/). Competitor products are benchmarks for functionality, not proof of their measurement accuracy.

# 18. Instructions for coding agents

Use the following as the initial implementation directive when handing this file to a coding agent with authorized repository access.

```text
Implement an AI Search & Brand Intelligence module for The Codest Sales
Intelligence platform, following this specification.

First inspect the actual repository and report the existing backend/frontend
architecture, DB migrations, authentication, deployment, scheduler, job workers,
secrets handling and tests. Do not assume the proposed stack exists unchanged.
Reuse established patterns. Do not change production configuration or deploy
without approval. Do not create real CRM records, send messages, publish content,
or enable paid provider jobs until the authorized owner approves.

Create a feature branch and a concrete implementation checklist mapped to GEO-001
through GEO-011. Begin with migrations, versioned prompt registry and provider
adapter interfaces. Use mocked fixtures for development and CI. Implement
idempotent runs, strict cost gates, immutable raw response records, typed
normalization and extraction, then tested answer-level metrics and UI drilldowns.

Seed the 120 prompts in section 16 as proposed/unapproved records with explicit
metadata and distinct panels. Approve only a reviewed subset for the pilot.
Start with 30 commercial prompts, 2 providers and 3 repetitions. Add additional
providers only after verifying API surfaces, capability flags, access and costs.
Never label an API response as a consumer UI observation.

Create real dashboard components with empty/loading/error states, filters, source
links and raw-response drilldown. Use no invented performance data outside
explicitly labeled test fixtures. Every metric must expose numerator, denominator,
coverage, cohort version and uncertainty where appropriate.

Next implement source evidence and the Action Center. Every recommendation must
reference measured observations or a documented research gap, disclose hypotheses,
include alternative interventions and propose an evaluation design. Use approved
company claims only. Keep actual reviews, model outputs and synthetic statistics
separate. No automatic external actions.

Deliver migration files, typed APIs, documented configuration, tests, seed data,
UI routes, security checks, sample commands and a concise changelog. Run tests
and report exact results, unresolved blockers and any deviations from this spec.
Prioritize a fully working narrow pilot over an extensive nonfunctional mockup.
```

## Initial product decision record

- Build as a module rather than a separate product, contingent on repository compatibility.
- English specification and English primary prompts for developers and international markets; German/Polish samples for localization.
- Begin with two providers and a narrow fixed benchmark; expand only after data-quality and budget validation.
- No production access or actual measurements were performed for this specification. No claims of current brand visibility, sentiment, ranking, customer pipeline or technical website audit are made.
- Provider choices, budgets, target sectors, competitors, experimental thresholds and implementation details require validation by the responsible team.

**End of specification.**
