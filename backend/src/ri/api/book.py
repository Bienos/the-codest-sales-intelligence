"""Client book (managers: team-wide money), campaign results (anyone who runs campaigns; the per-sender split is for managers) and what
followed each kind of buying signal (anyone who reads accounts: counts only)."""
from __future__ import annotations

from fastapi import Depends, FastAPI, Query, Request

from ..access import Principal
from .auth import require


def register(app: FastAPI) -> None:
    @app.get("/api/clients")
    def get_clients(request: Request, p: Principal = Depends(require("forecast.read"))):
        from ..clients import book
        with request.app.state.db.tx() as conn:
            return book(conn, request.app.state.settings)

    @app.get("/api/campaign-results")
    def get_campaign_results(request: Request, days: int = Query(90, ge=7, le=365), p: Principal = Depends(require("draft.create"))):
        from ..campaign_results import results
        with request.app.state.db.tx() as conn:
            out = results(conn, days=days, by_sender=p.can("team.read") or p.can("forecast.read"))
            return {**out, "can": {"senders": "senders" in out}}

    @app.get("/api/signals/outcomes")
    def get_signal_outcomes(request: Request, days: int = Query(365, ge=30, le=1095), p: Principal = Depends(require("accounts.read"))):
        from ..signal_outcomes import outcomes
        with request.app.state.db.tx() as conn:
            return outcomes(conn, days=days)

    @app.get("/api/signals/measured")
    def get_signal_measured(request: Request, days: int = Query(365, ge=90, le=1095), p: Principal = Depends(require("accounts.read"))):
        """Per kind of signal: of the companies that first showed it in the window (the last 60 days left out of the rate), how many then had
        a meeting or a new deal in Pipedrive within 60 days, and the "Was this useful?" answers. Counts only."""
        from ..signal_outcomes import measured
        with request.app.state.db.tx() as conn:
            return measured(conn, days=days)
