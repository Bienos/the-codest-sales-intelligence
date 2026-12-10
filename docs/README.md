# Documentation index

Every document about the Sales OS, grouped by what it is for. Dated files are snapshots: they describe the state on that day.

| Folder | What is in it |
|---|---|
| [`product/`](#product--how-the-app-works) | How the app works today and the design of its main features |
| [`architecture/`](#architecture--technical-decisions) | Technical decisions (ADRs), risks, requirement traceability |
| [`spec-package/`](spec-package/README.md) | The original design package: **source of truth** for requirements |
| [`integrations/`](#integrations) | Outside services we connect to, and their status |
| [`runbooks/`](#runbooks--operating-the-system) | Step-by-step operating instructions |
| [`releases/`](#releases) | What was shipped, and what is still missing |
| [`plans/`](#plans--proposals-for-approval) | Proposals and build plans |
| [`implementation/`](implementation/competitive-intelligence-v3-progress.md) | Competitive intelligence v3: plan, progress journal, source registry |
| [`research/`](#research) | Background research behind features |
| [`reviews/`](#reviews--audits) | Security, design, performance, data and usability reviews |
| [`prototypes/`](prototypes/) | Stand-alone HTML prototypes (open through a local web server) |

**New here?** Read in this order: [How it works](product/how-it-works.md) → [Release report](releases/RELEASE_REPORT.md) → [Spec package](spec-package/README.md) → [Runbooks](runbooks/RUNBOOKS.md).

---

## Product: how the app works

| Document | About |
|---|---|
| [how-it-works.md](product/how-it-works.md) | Every source, every automatic job, and what each costs |
| [competitor-tracker.md](product/competitor-tracker.md) | Design of the competitor tracker |
| [sales-metrics-and-forecast.md](product/sales-metrics-and-forecast.md) | Sales metrics and the revenue forecast |
| [geo-ai-search.md](product/geo-ai-search.md) | AI search & brand intelligence: how answers are collected, measured and turned into actions |
| [it-services-sales-data-pl.md](product/it-services-sales-data-pl.md) | Which data to collect for forecasting IT-services sales (in Polish) |

## Architecture: technical decisions

| Document | About |
|---|---|
| [00-architecture-validation.md](architecture/00-architecture-validation.md) | Architecture validation, conflicts and decisions |
| [traceability-matrix.md](architecture/traceability-matrix.md) | Each requirement mapped to code and tests |
| [risk-register.md](architecture/risk-register.md) | Known risks and how they are handled |
| [adr/](architecture/adr/) | Architecture decision records 0001–0007: modular monolith, Postgres queue, SPA, evidence model, approval executor, sheet contracts, AI search module |

## Integrations

| Document | About |
|---|---|
| [INVENTORY.md](integrations/INVENTORY.md) | Every connector and its status |
| [ai-assistants.md](integrations/ai-assistants.md) | Using your own Claude / ChatGPT with the app, and the in-app assistant |

## Runbooks: operating the system

| Document | About |
|---|---|
| [RUNBOOKS.md](runbooks/RUNBOOKS.md) | All operational runbooks, mapped to code |
| [RB-backup.md](runbooks/RB-backup.md) | Database backups and restoring one |
| [connect-google-sheets.md](runbooks/connect-google-sheets.md) | Connecting Google Sheets (read-only) |
| [import-workbooks.md](runbooks/import-workbooks.md) | Importing the two lead-list workbooks |

## Releases

| Document | About |
|---|---|
| [RELEASE_REPORT.md](releases/RELEASE_REPORT.md) | Release report R0–R5: what is done and what is not |
| [2026-11-25-security-people-campaigns.md](releases/2026-11-25-security-people-campaigns.md) | 25 Nov 2026: security fixes, people database, signal campaigns |

## Plans: proposals for approval

| Document | About |
|---|---|
| [signal-to-sequence-plan-2026-12-04.md](plans/signal-to-sequence-plan-2026-12-04.md) | From a buying signal to a ready outreach sequence (v1) |
| [signal-to-sequence-plan-v2-2026-12-04.md](plans/signal-to-sequence-plan-v2-2026-12-04.md) | v2 of the same plan; where they differ, v2 applies |
| [playbooks-into-the-platform-2026-12-05.md](plans/playbooks-into-the-platform-2026-12-05.md) | What we build from the four sales playbook decks (builds 1–16) |
| [competitive-intelligence-v3-plan.md](implementation/competitive-intelligence-v3-plan.md) | Competitive & market intelligence v3: audit, milestones, rollout ([progress](implementation/competitive-intelligence-v3-progress.md), [sources](implementation/competitive-intelligence-v3-source-registry.md)) |

## Research

| Document | About |
|---|---|
| [buying-signals-expansion.md](research/buying-signals-expansion.md) | Which buying signals we track and what to build next |
| [buying-signals-research-2026-11-29.md](research/buying-signals-research-2026-11-29.md) | Signal gaps, sources and a case-study field guide |
| [buying-signal-map-2026-11-30.md](research/buying-signal-map-2026-11-30.md) | Signal taxonomy, new signals, and how to show them |
| [competitor-tab-research-2026-12-05.md](research/competitor-tab-research-2026-12-05.md) | Review of the Competitors tab and what a good comparison includes |
| [market-intel-sources-2026-12-06.md](research/market-intel-sources-2026-12-06.md) | Market trends: every source, how they join, cost, and what to add next |
| [landing-visuals-research-2026-12-05.md](research/landing-visuals-research-2026-12-05.md) | Landing page visuals (screenshots and scripts in the folder next to it) |

## Reviews: audits

| Date | Document | About |
|---|---|---|
| 21 Nov | [security-review-2026-11-21.md](reviews/security-review-2026-11-21.md) | Security review |
| 23 Nov | [design-review-2026-11-23.md](reviews/design-review-2026-11-23.md) | Design and plain-language review (before/after screenshots in the folder next to it) |
| 29 Nov | [data-freshness-review.md](reviews/data-freshness-review.md) | How fresh the data is |
| — | [finance-signal-review.md](reviews/finance-signal-review.md) | Banking and financial-services signals |
| 30 Nov | [egress-review-2026-11-30.md](reviews/egress-review-2026-11-30.md) | Database egress (data transfer) |
| 1 Dec | [egress-review-2026-12-01.md](reviews/egress-review-2026-12-01.md) | Database egress, round three |
| 1 Dec | [performance-review-2026-12-01.md](reviews/performance-review-2026-12-01.md) | Why pages felt slow, and the fix |
| 5 Dec | [usability-review-2026-12-05.md](reviews/usability-review-2026-12-05.md) | Independent usability and product review |
| 5 Dec | [data-review-2026-12-05.md](reviews/data-review-2026-12-05.md) | What the live data says |

---

### A note on old paths

These documents used to sit directly in `docs/`. Code and rule files now point to the new folders. **SQL migrations still mention the old paths** (`docs/<file>.md`) in their comments: migrations are checksummed and must never be edited, so look the file up in the tables above.
