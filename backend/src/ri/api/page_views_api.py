"""Page views (src/ri/page_views.py): the browser records each page a person opens; an administrator reads which pages are used."""
from __future__ import annotations

from typing import Any

from fastapi import Depends, FastAPI, Query, Request
from pydantic import BaseModel, Field

from ..access import Principal
from .auth import principal_dep, require


class PageIn(BaseModel):
    path: str = Field(min_length=1, max_length=300)
    view: str | None = Field(default=None, max_length=32)


def register_page_views(app: FastAPI) -> None:
    # under /api/telemetry/: recording a view is not a change, so it does not empty the page cache (ri.page_cache)
    @app.post("/api/telemetry/page-viewed")
    def page_viewed(body: PageIn, request: Request, p: Principal = Depends(principal_dep)) -> dict[str, Any]:
        """Record that the signed-in person opened this page. Never fails the page: an address that is not an app page is ignored."""
        from ..page_views import record
        with request.app.state.db.tx() as conn:
            return {"route": record(conn, p.user_id, body.path, body.view)}

    @app.get("/api/admin/usage/pages")
    def page_use(request: Request, days: int = Query(28, ge=1, le=180), p: Principal = Depends(require("admin.costs"))) -> dict[str, Any]:
        """Each page's views and the people who opened it in the last `days`, most used first."""
        from ..page_views import page_use as read
        with request.app.state.db.tx() as conn:
            return read(conn, days=days)
