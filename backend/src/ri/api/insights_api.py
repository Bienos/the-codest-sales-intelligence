"""Insights (src/ri/insights.py): four panels, each with three numbers, one chart and one action."""
from __future__ import annotations

from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request

from ..access import Principal
from .auth import principal_dep


def register_insights(app: FastAPI) -> None:
    @app.get("/api/insights")
    def insights(request: Request, p: Principal = Depends(principal_dep)) -> dict[str, Any]:
        """How signals, campaigns, tenders and competitors are doing: three numbers, one chart and one action each."""
        from ..insights import insights as build
        if not p.can("today.read"):
            raise HTTPException(403, "missing permission today.read")
        with request.app.state.db.tx() as conn:
            return build(conn, p)
