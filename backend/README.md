# Backend

Python 3.12+, FastAPI and PostgreSQL. One package, **`ri`**, runs as three processes from the same code:

| Process | Command | Job |
|---|---|---|
| API | `python -m ri.cli serve` | HTTP API under `/api`, webhooks, `/mcp`, and the built frontend |
| Worker | `python -m ri.cli worker` | Does queued jobs: reading sources and pages, AI extraction, enrichment |
| Scheduler | `python -m ri.cli schedule` | Queues due work (production: every 5 minutes) |

Other commands (`python -m ri.cli <cmd>`): `migrate`, `seed`, `import-sheets`, `import-dry-run`, `sync-crm`, `backfill-deal-history`, `digest`, `sheet-writeback` and a few one-off repairs.

## Folders

```
backend/
├── src/ri/        application code (see below)
├── migrations/    numbered SQL files, applied in order by `ri.cli migrate`
├── rules/         rules in YAML/CSV, edited without code changes
├── prompts/       AI prompts
├── scripts/       demo-data seeders (synthetic, development only)
├── kb/            internal knowledge-base files, local fallback only (git-ignored)
└── tests/         pytest suite (fixtures in tests/fixtures)
```

## Code map (`src/ri/`)

| Area | Where |
|---|---|
| Entry points | `cli.py`, `config.py`, `db.py`, `migrate.py`, `scheduler.py`, `jobs/` |
| HTTP API | `api/` (one file per area; `app.py` wires them together, `auth.py` handles sign-in) |
| Collecting data | `sources/`, `ingest/`, `sheets/`, `discovery/`, `research/` |
| From page to signal | `events/` (extraction), `verify/`, `findings.py`, `signals/`, `initiatives/`, `scoring.py` |
| Companies and people | `identity/`, `people.py`, `enrichment/`, `icp.py`, `committee.py`, `champions.py` |
| Selling | `opportunity/`, `buyer/`, `deal/`, `outbound/`, `approvals.py`, `crm/` (Pipedrive), `lemlist_campaigns.py` |
| Tenders | `tenders.py`, `tender_summary.py`, `tender_sector.py`, `renewals.py` |
| Competitors | `competitors.py`, `competitor_*.py` |
| Reporting | `forecast/`, `insights.py`, `market_trends.py`, `metrics.py`, `usage.py` |
| AI assistant | `assistant/` (in-app chat and the MCP server) |
| Safety and audit | `access.py`, `audit.py`, `budget.py`, `vault.py`, `brand.py` |

## Rules (`rules/`)

| File | What it controls |
|---|---|
| `signal_rules.yaml`, `signal_extensions.csv`, `signal_verdicts.yaml` | Buying signals, their strength and how far each can be trusted |
| `sources.yaml`, `discovery_plans.yaml`, `prefilter.yaml`, `relevance.yaml` | What is read and what is skipped |
| `vendor_lexicon.yaml`, `competitors_*.json` | Suppliers and competitors we recognise |
| `offers.yaml`, `sales_plays.yaml`, `service_fit.yaml`, `codest_capabilities.yaml` | What we sell and when |
| `email_rules.yaml`, `brand_claims.yaml` | What drafts may and may not say |
| `regulatory_calendar.yaml`, `ai_visibility.yaml`, `connections.yaml` | Deadlines, AI-search checks, connection directory |

## Migrations

- File names are `NNNN_description.sql`; add a new file with the next number.
- Each applied migration is checksummed: **never edit a migration that has been applied** (the next `migrate` fails on purpose).
- Forward-only. See `docs/runbooks/RUNBOOKS.md`.

## Tests

```bash
pip install -e ".[dev]"
TEST_DATABASE_URL=postgresql://postgres@localhost/postgres pytest -q   # integration tests need PostgreSQL
ruff check src tests
```
