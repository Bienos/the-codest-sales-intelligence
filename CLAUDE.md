# Notes for Claude Code

## Competitive intelligence
- Follow the approved v3 plan and progress journal (`docs/implementation/competitive-intelligence-v3-*.md`); inspect existing code first.
- Evidence and inference are separate. Unknown is never zero; no invented metrics or dates.
- Reuse canonical identity, source fetch (`ri/sources/safe.py`), jobs (`ri/jobs/queue.py`), budgets (`ri/budget.py`), authorization and evidence services.
- No external calls on dashboard reads or long DB locks around network calls (`competitor_watch.guarded`).
- Preserve legacy routes/data, gate paid collection, test scopes and migration rollback.
- Run phase-specific checks and record actual results in the progress journal before claiming completion.
- This repository is public: never commit internal benchmarks, credentials or CRM/client data.
