# AI search & brand intelligence (GEO)

How the app measures whether AI assistants (ChatGPT, Claude, Gemini, Perplexity) name and recommend The Codest when buyers ask them for
software partners, which sources they rely on, and what to change. Spec: [`AI_SEARCH_BRAND_INTELLIGENCE_SPEC.md`](../AI_SEARCH_BRAND_INTELLIGENCE_SPEC.md);
decisions: [ADR-0007](../architecture/adr/0007-geo-module.md); build plan and status: [plan](../plans/geo-ai-search-implementation-plan.md).

**State (6 Dec 2026): approved for production with a $50 monthly cap, Anthropic only; weekly schedule off until the first manual batch is checked.** Code defaults stay off; production sets the switches in `render.yaml`. Numbers shown in development come from a labelled synthetic fixture.

## 1. The flow

1. **Prompts.** 120 buyer questions in `rules/geo_prompts.yaml`, each with an intent, market, service, persona and a *cluster* (paraphrases of the
   same question share one). Versions are immutable; seeds load as *proposed*. A person with `geo.approve` approves prompts and freezes a
   **panel** (the seed proposes `pilot-30`). Only an approved panel can be used for a benchmark.
2. **Estimate → submit.** `Runs` page: choose panel, providers ("surfaces": provider + mode), repetitions. The estimate shows runs, price per
   provider, what is blocked and why (no key, no price, paid runs off, cap too small). A paid batch needs the person to confirm an amount at
   least the estimate. Run order is shuffled (seeded) so providers and prompts do not drift together in time.
3. **Collection** is one `geo_batch` job on the existing queue. Each answer: reserve money from the GEO monthly cap (and Anthropic tokens from
   the company cap) → call the provider → settle with the provider's reported usage → store the **raw response immutably** → normalise →
   extract. Rate limits and server errors retry with back-off (1, 5, 15, 60 min, 4 attempts); a timeout after sending is "uncertain" and is
   settled at the reservation and never retried blindly; a billing error stops the batch. Runs stuck in progress for 15 min are recovered.
4. **Extraction** (`rules-1`, deterministic): which tracked brands are named, where (list position), and how (explicit recommendation,
   conditional, comparison, incidental, negative). Cited URLs are canonicalised and classified (owned, competitor, review platform, media…).
   Low-confidence items go to the **review queue**; a person's decision overrides the extractor without rewriting it.
5. **Metrics** are computed per batch and snapshotted with metric and extractor versions when the batch completes.
6. **Action Center**: rules turn measured gaps into proposed cards; people review, approve (`geo.approve`), assign and close them.

## 2. Metrics and how to read them

All rates are over **valid answers** (errors, refusals, empty or truncated answers are excluded and shown as coverage). "No brand named" is a
valid answer. Every rate carries a 95% interval.

| Metric | Meaning |
|---|---|
| Visibility | Share of answers naming the brand at all |
| Recommendation rate | Share of answers recommending it (explicit or conditional) |
| Top-3 / first | Share where it is in the first three / first place of a ranked list |
| Share of voice | Its mentions as a share of all cohort-brand mentions |
| Shortlist share | Its recommendations as a share of all cohort recommendations |
| Independent evidence | Share of its mentions backed by a citation that is not its own site |
| Owned citation rate | Share of answers citing its own site |
| CAV | Cross-provider average visibility: each provider weighted equally, so a provider with more answers does not dominate |

**Intervals.** A single provider and a single prompt set use Wilson intervals. When prompts are grouped in clusters, intervals come from a
bootstrap over clusters (answers to paraphrases of one question are not independent). A segment with fewer than **15 clusters** or under
**90% coverage** is shown greyed as *descriptive only*.

**Drift** compares two batches prompt-by-prompt (paired cluster bootstrap), overall and per provider, with Benjamini–Hochberg correction.
Changes below 5 percentage points are not flagged even when "significant".

**Never mixed.** Each metric is per provider configuration (provider + model + mode). Numbers from different models are not pooled into one
trend.

## 3. Action cards

| Rule | Fires when |
|---|---|
| `citation_gap` | A source domain is cited in answers recommending peers but not us |
| `cluster_gap` | A prompt cluster where peers are recommended and we are absent |
| `branded_owned_citation` | Branded questions answered without citing our own site |
| `negative_mention` | We are named with negative wording |
| `discovered_competitor` | An untracked firm keeps being recommended |

Priority = 100 × (0.5 gap size + 0.3 business value of the segment + 0.2 confidence); bands high ≥ 60, medium ≥ 35. Each card carries the
evidence (answer ids), hypotheses, alternatives, success and guardrail metrics, a test design, an owner role and a review date. Regenerating
refreshes only untouched *proposed* cards. Cards from synthetic batches start with "[synthetic test data]". Nothing is published, sent or
written to the CRM automatically.

## 4. Switches (all off / zero by default)

| Setting | Effect |
|---|---|
| `RI_GEO_ENABLED` | Pages and API (404 when off) |
| `RI_GEO_PAID_RUNS_ENABLED` | Any paid provider call; off = estimates only |
| `RI_GEO_MONTHLY_CAP_USD` | Hard monthly cap; 0 = nothing paid runs |
| `RI_GEO_SCHEDULE_ENABLED` | Weekly benchmark (approved panel × unblocked providers × 3 repetitions); needs the two above |
| `OPENAI_API_KEY`, `GEMINI_API_KEY`, `PERPLEXITY_API_KEY` (Anthropic uses the existing key) | A provider without a key is blocked |
| `RI_GEO_<PROVIDER>_MODEL`, `_PRICE_IN_PER_MTOK`, `_PRICE_OUT_PER_MTOK`, `_PER_SEARCH`, `_PER_REQUEST` | A provider without a price is blocked: spend cannot be gated without one |

Permissions: `geo.read` (BDM and up: view), `geo.manage` (marketing, admin: submit batches, review answers, edit prompts and cards),
`geo.approve` (admin: approve prompts, panels and action cards).

## 5. Known limits

* **Extractor accuracy is not yet measured on real answers.** The 30 hand-written fixture answers score 1.0 after the rules were tuned on
  them: that is an in-sample check, not an accuracy claim. The spec's gold set (150–250 annotated real answers) is needed before metrics
  are reported outside the team.
* Provider adapters are written against the providers' documented response shapes and tested with recorded shapes; no real call has been
  made from this code yet. A staging smoke test with a few dollars is the first step after approval.
* Pages behind cited URLs are not fetched (needs an SSRF-hardened fetcher). Aspect sentiment and claim verification (GEO-014) are not built.
* Assistant answers vary run to run and differ from what a logged-in user with history sees; the benchmark measures a clean, repeated sample.
