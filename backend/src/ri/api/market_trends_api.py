"""Market trends (src/ri/market_trends.py): published figures on financial-services technology spending, and our own signal counts."""
from __future__ import annotations

from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request

from ..access import Principal
from .auth import principal_dep


def register_market_trends(app: FastAPI) -> None:
    @app.get("/api/market-trends")
    def market_trends(request: Request, p: Principal = Depends(principal_dep)) -> dict[str, Any]:
        """Report figures with their sources, plus companies in the reader's accounts with each kind of signal in the last 90 days."""
        from ..market_trends import market_trends as build
        if not p.can("today.read"):
            raise HTTPException(403, "missing permission today.read")
        with request.app.state.db.tx() as conn:
            return build(conn, p)

    @app.get("/api/market-now")
    def market_now(request: Request, p: Principal = Depends(principal_dep)) -> dict[str, Any]:
        """The market right now (ri.market_now): patterns found by fixed rules in our live data, in plain words. Kept per account scope and
        permissions under a fingerprint of the newest data, so it is worked out again as soon as a new signal, move, tender or finding
        arrives, and answered from memory until then."""
        from ..access import org_scope_sql
        from ..market_now import build, fingerprint
        from ..page_cache import cache
        if not p.can("today.read"):
            raise HTTPException(403, "missing permission today.read")
        db = request.app.state.db
        with db.tx() as conn:
            fp = fingerprint(conn)
        scope, args = org_scope_sql(p, "o.id")
        key = ("market_now", scope, tuple(str(a) for a in args), p.can("accounts.read"), p.can("competitors.read"), fp)

        def load() -> dict[str, Any]:
            with db.tx() as conn:
                return build(conn, p)
        data, how = cache.get_or_load(key, load)
        return {**data, "cache": how}


def register_market_live(app: FastAPI) -> None:
    @app.get("/api/market/live")
    def market_live(request: Request, p: Principal = Depends(principal_dep)) -> dict[str, Any]:
        """The Market page's charts (ri/market_live.py): 12 weeks of findings and ICP tenders, tenders by country, competitor moves and the
        forecast pipeline. Reads only what we collected; no search or model call."""
        from datetime import datetime, timezone

        from ..market_live import build
        if not p.can("today.read"):
            raise HTTPException(403, "missing permission today.read")
        with request.app.state.db.tx() as conn:
            out = build(conn, datetime.now(timezone.utc), settings=request.app.state.settings, with_competitors=p.can("competitors.read"))
            if not p.can("forecast.read"):
                out["pipeline"] = None
            return out
