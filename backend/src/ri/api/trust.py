"""Data trust: how fresh each feed is (ri/freshness.py). Signed-in people see the feeds behind their pages; administrators see every check
with who fixes it and how. /healthz/freshness is for an outside uptime monitor: no sign-in, counts only, 503 when the scheduler or the
worker has stopped."""
from __future__ import annotations

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse

from ..access import Principal
from .auth import require


def register(app: FastAPI) -> None:
    @app.get("/api/data-trust")
    def data_trust(request: Request, p: Principal = Depends(require("accounts.read"))):
        from ..freshness import evaluate, from_settings
        admin = p.can("admin.sources") or p.can("admin.jobs")
        _, configured = from_settings()
        with request.app.state.db.tx() as conn:
            rows = evaluate(conn, configured=configured)
        keep = ("key", "label", "state", "last_good_at", "age_s", "max_age_s")
        items = [r if admin else {k: r[k] for k in keep} for r in rows if admin or r["sellers"]]
        return {"items": items, "admin": admin,
                "worst": "failing" if any(r["state"] == "failing" for r in items) else "late" if any(r["state"] == "late" for r in items) else "ok"}

    @app.get("/healthz/freshness")
    def health_freshness(request: Request):
        from ..freshness import health
        with request.app.state.db.tx() as conn:
            ok, body = health(conn)
        return JSONResponse(body, status_code=200 if ok else 503)
