# The Codest experience library

The projects we have delivered, by technology, industry, engagement model and capability. Part of the [sales kit](sales-kit/README.md) (call cheat sheet, proposal snippets, where to aim, asks). Use it to answer a prospect's question quickly: **"Have you done something like this before?"** Then check what you are allowed to say about it.

Compiled 6 Dec 2026 from three sources:
- the 21 case studies published on thecodest.co
- the internal **Codest Sales Field Guide**, which holds the proof library, the claims register and the permission rules
- one internal case study for an anonymised client (B-01)

> **How to read this.** It lists what we have **shown** we can do, not everything we **can** do. A missing technology or industry means we have no recorded proof for it yet. It does not mean we can't deliver it. When the closest match is only adjacent, say so, and check the current bench (Delivery and Recruitment) before qualifying the lead in or out.
>
> **This file is for internal sales use only.** It is not approved external copy. Section 6 says what you may say about each case.
>
> **In the app:** all 28 cases are loaded into the proof library from `backend/rules/proof_seed.yaml` on every deploy (`ri.cli seed`), so a company's page shows the two best-matched cases. The 19 cases already published on thecodest.co (all C- cases except C-12 Bright and C-15 Yogobe) are **cleared for written use** on Sales leadership's decision of 6 Dec 2026, so they can go into email drafts and proposals, client name included. The rest stay 1:1. B-01 and B-02 are stored without a client name. G-04 and G-05 are kept as `restricted` and never shown to sellers. Once someone edits or withdraws a case in the app, the seed leaves it alone. To change a case before then, edit the seed file. This document and the sales kit are also in the app's **Knowledge base** and its search (top bar and assistant): ask "Java logistics" or "lending" and you get the matching rows. Edits here go live with the next release.

---

## 1. Who we are and who we sell to

| | |
|---|---|
| Anchor line (CLM-001, public) | We take responsibility for the systems a client's business makes money on, as if they were our own. |
| Offers (CLM-003, public) | **Staff augmentation** · **Product development / team extension with delivery responsibility** · **AI services**: rapid AI prototyping, AI solutions and integration, AI-assisted engineering |
| Heritage (CLM-002, conditional) | We built our own products first (AdTaily, Yieldbird), then set up the development services business in 2020. **Do not say "since 2008" or "17+ years".** |
| Offices | London (HQ), Kraków and Warsaw |
| Target customers (ICP) | Banks of 5,000+ staff, enterprises of 1,000+ and tech scale-ups of 500+, in **DACH, the Nordics and the UK**; Poland for major banks only |
| ICP segments used in the proof library | Financial Services · Strategic Bank Accounts · Digital Commerce · Enterprise Software · Specialist Technology |
| Things we do not have | **No ISO 27001** or any other certification. No win/loss data against other types of vendor. |

> **Size caveat.** Our sources rarely give the client's size, and many of the clients below are probably under our 500-employee minimum. A case proves **relevance to a sector or a kind of problem, not a comparable scale**, until Marketing confirms the size.

---

## 2. Index of cases

Model: **SA** = staff augmentation · **TE** = team extension · **PD** = product development (we own the delivery or a layer of it) · **DT** = long-running dedicated / multidisciplinary team · **PR** = partner route

Permission: **Cleared** = may be used in writing (emails, proposals), client named as on our website; never with a website figure · **1:1 ⚠** = in conversation only, after a contract check and approval; never named or hinted in anything a prospect can keep · **1:1** = in conversation only (not yet published, or the public page has problems) · **Anon** = describe the work, don't name the client · **Blocked** = not for prospects

| ID | Client | Industry | HQ | Model | Core stack | Evidence | Permission |
|---|---|---|---|---|---|---|---|
| B-01 | *Global Tier-1 financial group (anonymised)* | Banking / capital markets (post-trade) | Global; teams in EU, UK, Canada | DT | Vue 3, Python, data engineering, QA automation, AWS | **Measured** (staffing record) + client scores | 1:1 ⚠ |
| B-02 | *Enterprise online marketplace (anonymised)* | Digital commerce | TBC | PD (owns workstreams) | TBC | Not documented: the case file is missing | 1:1 ⚠ |
| C-01 | SupplierPlus | Fintech: supply-chain / invoice finance | Tallinn, EE | SA / TE | Ruby on Rails, JS, Sidekiq, Docker | Client testimonial + our description | Cleared |
| C-02 | Ramp Network | Fintech: payments / Web3 | London, UK | PD (two-week sprints) | React, TypeScript, PostgreSQL | Our description | Cleared |
| C-03 | Avobis | Real estate / mortgage fintech | Switzerland | TE (senior, leadership) | Vue, TypeScript, Vuex, Mapbox, Chart.js | Our description | Cleared |
| C-04 | Kesko Senukai Digital | E-commerce (Baltics) | Vilnius, LT | TE (backend team) | Ruby on Rails, Docker, IaC | Client quote | Cleared |
| C-05 | KAYAK (through partner NFQ) | Travel / booking | Vilnius, LT (NFQ) | SA via partner | PHP, Symfony | Our description | Cleared |
| C-06 | US clothing subscription store | E-commerce | USA | SA (React lead) | React, Shopify, micro-frontends | Our description | Cleared (anonymous: describe, don't name; never mention the US) |
| C-07 | Helpling | Marketplace (home services) | Berlin, DE | TE | Rails 7/3, PostgreSQL, Redis, React, Apollo, GraphQL, AWS | Client quote | Cleared |
| C-08 | Mittmedia / Bonnier News ("Reacher") | AdTech / media | Stockholm, SE | PD | Ruby on Rails, Vue, AWS | Client quote | Cleared |
| C-09 | Yieldbird | AdTech (programmatic) | Warsaw, PL | PD (our own product heritage) | Ruby on Rails, PostgreSQL, GraphQL, Vue, Docker, AWS | Our description | Cleared (our own product, heritage (CLM-002)) |
| C-10 | Agora Performance | AdTech (affiliate) | Warsaw, PL | PD (greenfield) | Ruby on Rails, Sinatra, Resque, MongoDB, PostgreSQL | Our description | Cleared |
| C-11 | Pixie | B2B SaaS (accounting) | London, UK | SA / PD (whole MVP frontend) | Vue 3, Composition API, TypeScript, Storybook | Client testimonial | Cleared |
| C-12 | Bright | EdTech (e-books + AI study tools) | Stockholm, SE | SA (one senior engineer, CTO-level advice) | Next.js, NestJS, AWS | Client testimonial + Clutch 5.0 | 1:1 |
| C-13 | Consultport | Consulting marketplace | Berlin, DE | SA | Ruby on Rails | Client quote | Cleared |
| C-14 | Mixfit | Health tech + IoT device | Boston, US | SA → PD (backend) | Ruby on Rails, PostgreSQL, DevOps | Our description | Cleared (never mention the US) |
| C-15 | Yogobe | Wellness video platform | Stockholm, SE | TE (legacy work, upskilling) | Ruby, Rails, React | Client testimonial | 1:1; what we actually delivered is TBC |
| C-16 | Estimote | IoT (BLE sensors) | NYC, US | PD (frontend + backend) | not published | Client quote | Cleared |
| C-17 | German data-protection SaaS | Data protection / GDPR | Germany | SA (Java tech lead) | Java, Angular, MySQL, AWS, Python | Our description | Cleared (anonymous: describe, don't name) |
| C-18 | Min-Mave | Media / online community | Copenhagen, DK | PD + TE (API team) | PHP, MySQL, JavaScript, design | Client quote | Cleared |
| C-19 | BP2 (SOLROOF) | Manufacturing / construction / PV | Kraków, PL | PD | React, Three.js, Paper.js, Dexie, Workbox, jsPDF | Our description | Cleared |
| C-20 | Global automotive manufacturer | Automotive supply chain | Munich, DE | PD | Java, Kubernetes, ERP integration | Our description | Cleared (anonymous: describe, don't name) |
| C-21 | Central-European logistics company | Logistics | Central Europe | PD | Java, React, Kubernetes, AWS, PostgreSQL | Our description | Cleared (anonymous: describe, don't name) |
| G-01 | Folkefinans | Fintech: consumer lending | Oslo, NO | PD (built from scratch) | Java, React, TypeScript, DatoCMS | Not documented | 1:1 |
| G-02 | Mogo Finance | Fintech: car loans / consumer lending (14 countries) | TBC | not stated | Ruby on Rails, Vue, SOAP integration | Our description | 1:1 |
| G-03 | Lynceus Partners | Wealth / alternative investments | TBC | SA (closest) | React, Next.js, Redux, Tailwind, Ruby on Rails, PostgreSQL | Our description | 1:1 |
| G-04 | Onventis | Enterprise SaaS: e-procurement | TBC | not documented | Ruby on Rails, AWS | Not documented | 1:1, **not usable yet** (our role is TBC) |
| G-05 | Partner route: GFT → HSBC | Banking, through an integrator | n/a | PR (one candidate placed) | n/a | Candidate accepted, start planned | **Blocked**: internal context only |

"Website only" means the case is public on thecodest.co but the guide has no card or register entry for it. Talk about the work. Do not send the page or quote its figures (see section 6).

---

## 3. Experience matrices

### 3.1 Languages and frameworks → cases

| Technology | Cases | Depth |
|---|---|---|
| **Ruby / Ruby on Rails** | C-01, C-04, C-07, C-08, C-09, C-10, C-13, C-14, C-15, G-02, G-03, G-04 | Deepest bench: greenfield products, scale-ups, Rails 3 → 7 upgrades, fintech, lending, wealth, adtech, marketplaces |
| **Vue.js (2/3, Composition API, Vuex, Storybook)** | B-01, C-03, C-08, C-09, C-11, G-02 | Very strong: enterprise design systems, component libraries, moving from Vuex to the Composition API, modernisation |
| **React / Next.js / Redux / Apollo** | C-02, C-06, C-07, C-12, C-15, C-19, C-21, G-01, G-03 | Strong: single-page apps, Shopify, 3D / offline apps, white-labelling, fintech front ends |
| **TypeScript / Node.js (NestJS)** | C-02, C-03, C-11, C-12, G-01 | |
| **Python** | B-01 (backend services, data pipelines, test automation), C-17 | Enterprise backend in banking, data engineering, QA frameworks |
| **Java** | C-17 (tech lead), C-20, C-21, G-01 | Enterprise platforms on Kubernetes, ERP integration, lending products |
| **PHP / Symfony** | C-05, C-18 | |
| **Angular** | C-17 | |
| **GraphQL** | B-01, C-07, C-09 | |
| **SOAP / legacy integration** | G-02 | |
| **Headless CMS (DatoCMS)** | G-01 | |
| **3D / canvas (Three.js, Paper.js)** | C-19 | |
| **Shopify / Liquid** | C-06 | |

### 3.2 Data, cloud, DevOps and QA → cases

| Area | Cases |
|---|---|
| **AWS** | B-01 (delivery processes, Systems Manager, Bedrock), C-07, C-08, C-09, C-12 (cost reduction), C-17, C-21, G-04 |
| **Kubernetes** | C-20, C-21 |
| **Docker / IaC / staging environment per branch** | C-01, C-04, C-07, C-09 |
| **PostgreSQL** | C-02, C-07, C-09, C-10, C-14, C-21, G-03 |
| **MySQL / MongoDB / Redis / IndexedDB** | C-17, C-18 / C-10 / C-07 / C-19 |
| **Data engineering (ingestion, validation, enrichment, reconciliation)** | B-01 (post-trade, 7 FTE), C-09, C-21 |
| **QA automation (Python, Selenium, Playwright, GraphQL, Page Object Model, scheduled regression)** | B-01 (10 QA FTE, shared framework and libraries), C-02, C-15, G-03 (more test coverage) |
| **CI/CD** | B-01, C-04, C-14 |
| **Data anonymisation (GDPR)** | C-04 |

### 3.3 AI / ML → cases

| Use | Cases | Status |
|---|---|---|
| AI-assisted engineering: merge-request review on AWS Bedrock, Playwright tests generated from Storybook, test-failure classification, semantic search over components, generated docs and test ids, prompt-written Jira tasks | B-01 | From proofs of concept to implemented components. **The only AI-assisted engineering evidence we have, and it is 1:1 ⚠ only.** |
| AI features in a product: study assistant, flashcard generation | C-12 | 1:1 |
| ML for ad revenue optimisation | C-09 | Heritage |
| AI spend-analysis product | G-04 | **Our role is not confirmed. Do not use it as AI proof.** |
| Rapid AI prototyping / AI integration case | none | TBC with Delivery: no approved demo and no documented AI-integration case yet |

### 3.4 Industries and domains → cases

| Industry / domain | Cases | Notes |
|---|---|---|
| **Banking / capital markets** | B-01; G-05 (partner route only) | Post-trade, reconciliation, regulated enterprise |
| **Lending / consumer finance** | G-01 (Nordics), G-02, C-01 | Loan calculators, car-loan ERP, invoice finance |
| **Wealth / investments** | G-03 | |
| **Payments / bank integrations / Web3** | C-02, C-04 (Citadele, Inbank, Baltic banks), C-01 | |
| **Real-estate fintech** | C-03 | |
| **E-commerce / marketplaces** | B-02, C-04, C-05, C-06, C-07, C-13 | B-02 is our only documented case of owning a module at an enterprise |
| **Enterprise SaaS / procurement** | G-04, C-20 | |
| **AdTech / media** | C-08, C-09, C-10, C-18 | Product heritage |
| **Health / wellness** | C-14 (HIPAA), C-15 | |
| **IoT / devices** | C-16, C-14 | |
| **Manufacturing / automotive / logistics** | C-19, C-20, C-21 | ERP / WMS integration |
| **EdTech** | C-12 | |
| **B2B SaaS / data protection** | C-11, C-17 | |

### 3.5 Engagement models → cases

| Model | Cases | What it shows |
|---|---|---|
| **One senior specialist, placed fast** | C-05, C-06, C-12, C-13, C-14, C-17 | Speed, seniority, fit with the client's team. Never promise "X days" without sign-off from Delivery and Recruitment (CLM-008). |
| **Team extension** | C-01, C-03, C-04, C-07, C-15, C-18, G-03 | |
| **Growing into a multidisciplinary team** | B-01 | 1 → 34 FTE. The client directs the work, so this is **not** proof that we own outcomes. |
| **Owning a module or workstream inside a large programme** | B-02 | Our only enterprise evidence (1:1 ⚠) |
| **Product development (MVP → scale)** | C-02, C-08, C-10, C-11, C-16, C-19, C-20, C-21, G-01 | Who owned delivery is often not stated: check with Delivery |
| **Rescue / modernisation** | C-11, C-15, C-18, C-03, G-03, B-01 (Vue modernisation) | |
| **Partner / subcontract route** | C-05 (NFQ), G-05 (GFT) | |

### 3.6 Buyer concerns → our strongest evidence (from the field guide)

| Buyer concern | What we show | Evidence |
|---|---|---|
| "A supplier will deliver tasks without understanding the business" | Product experience; owning defined outcomes | Product heritage (CLM-002); relevant product cases (C-02, G-01, C-12, C-15). These are judgement calls. |
| "A team will struggle inside our organisation" | Engineers chosen for technical context and team fit, and supported after they join | **B-01** (1:1 ⚠); judgement calls: C-01, C-11 |
| "A large programme needs one owner for each part" | Delivering modules inside an existing client ecosystem | **B-02** (1:1 ⚠) |
| "We want to explore AI without a big bet" | Bounded experiments tied to one workflow | **Gap:** no approved demo yet (TBC: Delivery) |
| "We need honest commitments" | Delivery and Recruitment confirm scope, people and start dates before we promise | Process only; no records of start dates met (TBC) |

---

## 4. Case cards

### B-01 · Global Tier-1 financial group: multi-year engineering partnership *(anonymised)*
> **Never named or hinted at in anything a prospect can keep:** no country of origin, no cities, no internal system names, and not the Portfolio PDF. Name it only in a 1:1 conversation, after a contract check and approval from the Business Growth & Partnerships Lead (CLM-009), and check current figures with the account owner first.

- **Period:** 2021 to today. Delivery still has to reconcile the start date: the case says July 2021, but the first recorded staffing is in 2022.
- **Model:** team extension that took on the traits of a dedicated team. We find, screen and onboard the engineers; **the client directs the work.**
- **Team (measured):** 1 Vue engineer (2022) → 15 FTE (2023) → 24 (Oct 2024) → **34 at peak (Jun–Jul 2025)** → 31 (Jul 2026: 5 Vue, 7 data engineering, 8 Python, 10 QA, 1 DevOps). A Scrum Master and a BA were also supplied.
- **Work:**
  - a post-trade platform: trade-file ingestion, validation, enrichment, reconciliation, sending trades to external venues, one status view for operations
  - three new outbound integrations (API and CSV) delivered by a fixed go-live date
  - a greenfield workflow-integration module
  - a shared Python test-automation framework, shared libraries and a CI manager for scheduled regression runs
  - a Vue 3 component library and a core design system
  - AWS pipelines
  - AI-assisted engineering, including merge-request review on Bedrock
- **Client feedback (Jun 2026):** 4.67 / 5 for each of the backend, QA and data engineering teams. Recurring themes: reliability, ownership, collaboration.
- **Use with:** a bank or large financial institution that worries external engineers won't fit into regulated product teams, or a conversation about growing a team across disciplines over several years.
- **Don't use for:** proof that we own outcomes, any written or forwardable material, or the client's business results.

### B-02 · Enterprise online marketplace: owning workstreams *(anonymised)*
> Same rule as B-01 (CLM-010): 1:1 only after approval, never named or hinted in anything a prospect can keep.

We delivered agreed workstreams inside the client's existing platform, across dependencies with other teams. It is **our only documented enterprise evidence of owning a module.** The problem, stack, team and result are all TBC: Marketing has to provide the case file (Guidebook S6). **Read the case file before you use this.** Use it with an enterprise with a large programme that is thinking of handing one defined module to a supplier.

### C-01 · SupplierPlus: invoice finance platform
Multi-bank supply-chain finance (releases cash from unpaid invoices), Tallinn. Ruby on Rails, JS, Sidekiq, Docker. A dedicated team on a security-sensitive platform: digital documents, e-signatures, multi-factor authentication, encryption, testing and QA before launch. A homepage testimonial from their CTO praises the team for teaching themselves what they needed. **Use with:** fintech or payments scale-ups that need Rails capacity on a regulated product. **Not proof for** a 1,000+ enterprise or a bank.

### C-02 · Ramp Network: companion app for a crypto on-ramp
London. React, TypeScript, PostgreSQL. Built next to the client's main platform and under its API and code rules: host registration, verification, real-time transaction monitoring, API key management, branding; later phases added liquidity and invoicing. Two-week sprints with a demo at the end of each. **Use with:** a UK fintech or payments scale-up building a new product on top of an existing platform. Delivery has to confirm who owned delivery and whether it was the MVP app or a companion app.

### C-03 · Avobis: senior Vue team extension (Swiss real-estate fintech)
Senior Vue / TypeScript engineers with leadership skills: less duplicated code, shared conventions, a focus on quality. **Use with:** DACH fintech; Vue leadership.

### C-04 · Kesko Senukai Digital: Baltic e-commerce backend team
Ruby on Rails, Docker. GDPR database anonymisation; a staging environment per branch built with IaC; bank payment integrations (Citadele MultiLink, Inbank, Latvia and Estonia); a multilingual, localised storefront. **Use with:** payments and bank integrations, GDPR, multi-market retail.

### C-05 · KAYAK (through NFQ): PHP / Symfony developer
A backend developer vetted and placed in about 3 weeks, through a partner. **Use with:** travel or booking platforms, PHP, partner and subcontract routes.

### C-06 · US clothing subscription store: React lead on Shopify
Added single-page-app features to Shopify with React and micro-frontends. **Use with:** headless or hybrid Shopify. Never mention the US in public material (CLM-015).

### C-07 · Helpling: marketplace team extension (Berlin)
Rails 7/3, React, Apollo, GraphQL, AWS. Partner white-labelling (design tokens, admin forms, permissions), design consolidation, GA4 → server-side tracking, several Ruby engineers in the team. **Use with:** marketplaces, multi-tenant or white-label products, Rails upgrades.

### C-08 · Mittmedia / Bonnier News: "Reacher" adtech platform
Ruby on Rails, Vue, AWS. One platform for creating, booking, running and reporting on campaigns, integrated with DSPs, SSPs and CRMs. Nominated for INMA 2019. **Use with:** publishers; consolidating several systems into one.

### C-09 · Yieldbird: programmatic ad platform (product heritage)
Rails, Vue, GraphQL, AWS. Header bidding and RTB, neural-network optimisation, DSP/SSP integrations, AWS infrastructure we ran ourselves. **Use it as heritage** (CLM-002: "we built products first"), not as a client case.

### C-10 · Agora Performance: affiliate network built from scratch
Rails, Sinatra, Resque, MongoDB, PostgreSQL. Affiliate management and real-time traffic detection.

### C-11 · Pixie: Vue MVP front end (London accounting SaaS)
Built the whole MVP front end: replaced Vuex with composables, moved to TypeScript, added Storybook, fixed what was blocking launch. The founder's testimonial names our staff augmentation. **Use with:** a SaaS scale-up whose front end is blocking a launch.

### C-12 · Bright: e-book and AI study platform (Stockholm)
One senior engineer (per the Clutch review), from Jan 2024: frontend and backend features, AWS cost reduction, automated book import, CTO-level advice while AI study tools were added. Co-founder testimonial; Clutch 5.0 (Apr 2025). **Use with:** scale-ups that want a senior engineer who also gives CTO-level advice.

### C-13 · Consultport: urgent senior Rails developer (Berlin)
A senior Rails developer placed fast; the CTO credits the team with higher productivity.

### C-14 · Mixfit: health tech backend with a device
Rails, PostgreSQL. Health data, fitness-tracker integrations, syncing with a nutrient device, HIPAA. **Use with:** health data, IoT.

### C-15 · Yogobe: legacy Ruby modernisation (Stockholm)
A legacy codebase with no tests and an outdated framework. The website describes a *plan* (tests, upgrade, refactor) and upskilling; **Delivery has to confirm what was actually delivered.** The CEO's testimonial calls the team honest and solution-oriented. **Until Delivery confirms, say only:** "our Ruby engineers worked on a legacy codebase with no tests and an outdated framework."

### C-16 · Estimote: IoT office-space platform (NYC)
Frontend and backend: BLE distance alerts, contact tracing, real-time data at scale, encrypted health data. The CEO praises quality and transparent estimates.

### C-17 · German data-protection SaaS: Java tech lead
A senior Java developer from our own bench, onboarded in about a month, who then led the project (Java, Angular, MySQL, AWS).

### C-18 · Min-Mave: platform consolidation and redesign (Copenhagen)
PHP / MySQL. Consolidated systems that had gone about 20 years without updates, redesigned the site, moved the content without losing SEO, and staffed the API team.

### C-19 · BP2 / SOLROOF: 3D roof planner and quote tool
React, Three.js, offline web app, ERP integration. Roof design on Google Maps, tile optimiser, quotes generated and sent to production.

### C-20 · Global automotive manufacturer: supply-chain platform (Munich)
Java, Kubernetes. Procurement and supplier automation, real-time ERP integration, secure handling of financial data.

### C-21 · Central-European logistics company: logistics platform
Java, React, Kubernetes, AWS. Order automation, shipment tracking, route optimisation, predictive inventory, ERP / WMS integration.

### G-01 · Folkefinans: consumer-lending service (Oslo)
Java, React, TypeScript. Built a new online service for managing consumer loans from scratch, a loan price calculator and a customised DatoCMS. **Our clearest Nordic lending product.** The "350,000 customers" figure is the client's own size, not our result.

### G-02 · Mogo Finance: car-loan ERP (lending group in 14 countries)
Rails, Vue. Improved the ERP, built interactive forms for the car-loan process, and integrated a third-party SOAP API. **Use with:** lenders with legacy back-office systems. Not proof that we own a product.

### G-03 · Lynceus Partners: wealth-management web app
React, Next.js, Redux, Tailwind, Rails, PostgreSQL. New features and usability fixes, plus refactoring underneath; worked with the client's business team every day; test coverage went up (no figure). **Use with:** wealth or investment firms with an ageing web app.

### G-04 · Onventis: e-procurement SaaS
Rails, AWS. The Portfolio describes their AI-based Spend Analytics product (with ERP integration) but **not what we did**. **Do not use it yet,** and never as AI proof, until Delivery confirms our role.

### G-05 · Partner route: GFT → HSBC
We supplied one candidate through GFT; the candidate was accepted and a start was planned. Delivery has not confirmed the start. **Internal context on partner routes only.** Never present GFT as a client (CLM-016, blocked) or HSBC as a direct client.

---

## 5. Qualification helper: what is the closest proof?

| Prospect needs… | Direct proof | Adjacent proof and argument |
|---|---|---|
| Bank / capital markets engineering | B-01 | G-05 (we work through integrators), C-04 (bank payment integrations) |
| A bank wants engineers who fit inside regulated teams | B-01 | C-01, C-11 |
| An enterprise wants one supplier to own a module | B-02 | C-20, C-21 (whole platforms, anonymised) |
| Lending / consumer finance | G-01, G-02 | C-01 (invoice finance), C-03 (mortgages) |
| Wealth / asset management | G-03 | B-01 (financial data rigour) |
| Payments / bank integrations / ISO 20022 | C-04, C-02 | B-01 (external venue integrations). **No ISO 20022 or card-scheme case:** say "bank integration and reconciliation experience" |
| Data platform / ETL / reconciliation | B-01 | C-09, C-21 |
| QA automation | B-01 | C-15, G-03, C-02 |
| AI prototype or AI integration | **Gap** | C-12 (AI in a product), B-01 (AI in engineering, 1:1 ⚠). Offer a bounded prototype and don't over-claim (CLM-004, CLM-014). |
| One senior specialist, fast | C-13, C-05, C-17, C-12 | Promise no number of days without sign-off |
| Rescuing or modernising a legacy app | C-11, C-15, C-18, G-03 | C-07 (Rails 3 → 7), B-01 (Vue modernisation) |
| Design system / white-label | B-01, C-07 | C-11 |
| E-commerce / marketplaces | C-04, C-07, B-02 | C-05, C-06 |
| Enterprise SaaS / procurement | C-20 | G-04 (once Delivery confirms our role) |
| Nordic financial services | G-01 | C-12, C-15, C-08 (Sweden), C-18 (Denmark) |
| DACH | C-07, C-13, C-17, C-20, C-03 | |
| Media / adtech | C-08, C-10, Yieldbird heritage | C-18 |
| Health / IoT | C-14, C-16 | C-15 |
| Manufacturing / automotive / logistics | C-19, C-20, C-21 | G-02 (ERP) |
| .NET, Go, native mobile, Flutter, Salesforce, SAP, Azure, GCP, insurance, public sector | **No recorded case** | Not a reason to disqualify. Check the bench with Delivery first, then use the cross-cutting proof: integration (C-20, C-21, G-02), regulated delivery (B-01), placement speed (C-13). Never claim a case we don't have. |

---

## 6. What you may say: rules from the field guide

1. **Published cases are cleared; the rest are 1:1.** Since 6 Dec 2026 (Sales leadership's decision), the 19 cases marked **Cleared** may be used in writing with the client named as on our website. C-12, C-15 and the G- cases stay 1:1 (not published, or the page has problems). B-01 and B-02 carry the extra rule: approval first, and never named or hinted.
2. **Don't quote any figure from the website.** Every headline number on thecodest.co (for example €2.5M, 67%, 85%, 5 h → 23 min, 50K+, 38%, 45%, 60%, €120K, 10 days, 55%, 68%, 40%, 33%, 42%, 71%) has no register entry, and several pages contradict themselves. Don't send those pages to prospects either. Talk about **the work**, not the outcomes. That is why this version of the file leaves out the headline results.
3. **Quarantined statistics:** NPS 92, 71% faster, 42% lower costs, 85% of sprints on time, 99.9% uptime, 37% release time; "20+ countries", "top 3 globally", "top 5%".
4. **Never say:** "senior-only", "a team in X days", "we can start next week" (without Delivery and Recruitment sign-off); "AI-first", "10x", guaranteed productivity gains; any certification (no ISO 27001); "since 2008" or "17+ years"; GFT or HSBC as clients; the US in any public material.
5. **Logos with no case material:** Deutsche Bank (it may be a prospect, so check the CRM), Alpha Bank, PassBase, Domaine, Half Helix (Domaine and Half Helix are private). The homepage also shows logos that must not appear in public; Marketing has been asked to remove them.
6. **Size:** a case proves relevance to a sector, not comparable scale, until the client's size is confirmed.
7. Wording for outbound drafts still goes through `backend/rules/brand_claims.yaml`.

### Open items that would strengthen this library

| Owner | Ask |
|---|---|
| Marketing | Consent for the unpublished cases (Onventis, Mogo, Lynceus, Folkefinans) and for the Yogobe and Bright pages; the B-02 case file; client sizes; a public product-development case; fix the figures on the website pages |
| Delivery | Our role at Onventis; who owned delivery at Ramp; what was delivered at Yogobe; model, team size and dates for the G cases; an approved AI prototype demo; records of start dates met; the B-01 start date |
| Recruitment + Delivery | A definition of "senior" and evidence of team start times |
| Sales leadership | Record loss reasons by vendor type in the CRM |

## 7. Sources
- thecodest.co/en/case-studies (21 case studies, retrieved 6 Dec 2026), plus the home and about pages
- *Codest Sales Field Guide (internal)*: proof library, claims register (CLM-001 to CLM-017), buyer concerns, open items
- Internal case study PDF for B-01 (anonymised here)
