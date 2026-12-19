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
        from ..market_now import build, cache_key
        from ..page_cache import cache
        if not p.can("today.read"):
            raise HTTPException(403, "missing permission today.read")
        db = request.app.state.db
        with db.tx() as conn:
            key = cache_key(conn, p)

        def load() -> dict[str, Any]:
            with db.tx() as conn:
                return build(conn, p)
        data, how = cache.get_or_load(key, load)
        return {**data, "cache": how}
