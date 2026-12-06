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
