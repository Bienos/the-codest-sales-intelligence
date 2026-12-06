# The Codest Sales OS

An internal sales tool for The Codest. It watches public sources (tenders, news, job ads, company websites), finds **buying signals** at the companies we want to sell to, and turns them into clear next steps for sellers. A person always approves before anything goes to Pipedrive, Lemlist or a customer.

> Formerly "Revenue Intelligence". The code still uses the old short name **`ri`**: the Python package, the `RI_*` settings and the Render services.

---

## Contents

1. [What it does](#what-it-does)
2. [Repository layout](#repository-layout)
3. [Run it locally](#run-it-locally)
4. [Tests and checks](#tests-and-checks)
5. [Deployment](#deployment)
6. [Configuration and safety defaults](#configuration-and-safety-defaults)
7. [Documentation](#documentation)

---

## What it does

```
sources ──► pages read ──► quoted claims ──► verified findings ──► buying signals
                                                                        │
   Pipedrive / Lemlist ◄── human approval ◄── drafts ◄── opportunity cards on "Today"
```

| Area in the app | What a seller gets |
|---|---|
| **Today** | One inbox: open deals with news, bid / no-bid tenders, rival contracts ending, next steps |
| **Accounts** | Companies, buying signals, people, campaigns, research |
| **Tenders** | Open public tenders worth bidding for, and their deadlines |
| **Competitors** | Rivals, what they changed, where we meet them, a battlecard |
| **Market trends / Insights** | Published market figures, our own signal counts, how the sales OS is doing |
| **Assistant** | An AI chat over the app's data (also usable from your own Claude or ChatGPT through `/mcp`) |
| **Administration** | Sources, data health, users, approvals, usage and costs |

The full explanation of every source and automatic job is in [`docs/product/how-it-works.md`](docs/product/how-it-works.md).

## Repository layout

```
.
├── backend/              Python API, worker and scheduler (FastAPI + PostgreSQL)  → backend/README.md
│   ├── src/ri/           application code (package "ri")
│   ├── migrations/       numbered SQL migrations (checksummed: never edit an applied one)
│   ├── rules/            business rules in YAML/CSV: signals, sources, offers, competitors…
│   ├── prompts/          AI prompts
│   ├── scripts/          demo-data seeders (development only)
│   ├── kb/               placeholder for internal knowledge-base files (not in git)
│   └── tests/            pytest suite
├── frontend/             React + TypeScript single-page app (Vite)                → frontend/README.md
│   ├── src/pages/        one file per screen
│   ├── src/components/   shared UI pieces
│   ├── src/styles/       CSS per screen
│   ├── design-system/    tokens, fonts and component previews
│   └── visual/           headless-browser UI check used in CI
├── docs/                 everything written about the product                     → docs/README.md
├── deploy/               Docker Compose reference, backup and restore scripts, env template
├── reference/            the original 64-rule signal tracker (unmodified, SHA-256 checked)
├── .github/workflows/    CI (tests, build, UI check) and nightly backup
├── Dockerfile            one image for API, worker and scheduler
└── render.yaml           Render blueprint (production)
```

## Run it locally

You need **Python 3.12+**, **Node 22** and **PostgreSQL 16**.

**1. Backend and database**

```bash
cd backend
pip install -e ".[dev]"
export DATABASE_URL=postgresql://postgres@localhost/ri
export RI_ENV=development RI_AUTH_MODE=dev RI_DEV_AUTH_SECRET=$(openssl rand -hex 24)
python -m ri.cli migrate      # create / update the schema
python -m ri.cli seed         # rules, sources, admin users
PYTHONPATH=src python scripts/seed_demo.py   # optional: SYNTHETIC demo data, development only
```

**2. Frontend, then serve both from one address**

```bash
cd frontend && npm ci && npm run build
cd ../backend && python -m ri.cli serve       # http://localhost:8000
```

For live-reloading frontend work, keep the API running and use `cd frontend && npm run dev` instead (Vite forwards `/api` to `localhost:8000`).

**3. Background processes** (only if you want sources to be read)

```bash
python -m ri.cli worker       # does the queued work
python -m ri.cli schedule     # queues work; production runs it every 5 minutes
```

Other commands: `python -m ri.cli --help` (imports, CRM sync, digest, repairs).

## Tests and checks

```bash
cd backend && TEST_DATABASE_URL=postgresql://postgres@localhost/postgres pytest -q
cd backend && ruff check src tests
cd frontend && npm run typecheck
```

CI (`.github/workflows/ci.yml`) runs on every push: backend lint and tests, a migration dry run on an empty database, a secret scan, the frontend build, and a headless-browser check of every screen on desktop and phone.

## Deployment

Production runs on **Render** (Frankfurt) with **Supabase** PostgreSQL, as described in [`render.yaml`](render.yaml):

| Service | What it runs |
|---|---|
| `ri-api` (web) | `migrate`, `seed`, then the API and the built SPA. Every merge to `main` deploys. |
| `ri-worker` (worker) | `python -m ri.cli worker` |
| `ri-scheduler` (cron, every 5 min) | `python -m ri.cli schedule` |

Secrets live in the Render env group `ri-secrets`, never in git. A self-hosted alternative is in [`deploy/docker-compose.yml`](deploy/docker-compose.yml); backups and restore drills are in [`docs/runbooks/`](docs/runbooks/).

## Configuration and safety defaults

All settings are environment variables (`RI_*` and provider keys). See [`deploy/.env.example`](deploy/.env.example) and the comments in [`render.yaml`](render.yaml).

Out of the box the system is **safe by default**:

- CRM writes, outbound email and paid enrichment are **off** (`RI_CRM_WRITES_ENABLED`, `RI_OUTBOUND_ENABLED`, `RI_PAID_ENRICHMENT_ENABLED`).
- Paid providers (Exa, Anthropic, Apollo) have **hard monthly caps**.
- Every CRM change needs a **second person's approval**.
- Dev login (`RI_AUTH_MODE=dev`) is refused outside development.

## Documentation

Start with **[`docs/README.md`](docs/README.md)**, the index of all documents. The most useful ones:

- [How it works](docs/product/how-it-works.md): sources, automatic jobs, costs
- [Release report](docs/releases/RELEASE_REPORT.md): what is done and what is still missing
- [Spec package](docs/spec-package/README.md): the original design (source of truth)
- [Runbooks](docs/runbooks/RUNBOOKS.md): operating the system
