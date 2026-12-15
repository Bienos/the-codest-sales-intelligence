"""Saved signals: the shared list of buying signals the team starred (src/ri/saved_signals.py).

* ``GET /api/saved-signals``: the saved signals the caller may see, newest first.
* ``GET /api/saved-signals/keys``: only their keys, for the stars on Buying signals.
* ``PUT /api/saved-signals``: star an item by its key (the server reads the item itself); a ``note`` is stored when one is sent.
* ``DELETE /api/saved-signals?key=...``: take the star off.
* ``GET /api/saved-signals.csv`` and ``/api/saved-signals.xlsx``: the same list as a file.
An item outside the caller's scope answers 404, like the item itself would. Everything needs ``accounts.read``.
"""
from __future__ import annotations

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field

from .. import saved_signals as ss
from ..access import Principal
from .auth import require


class SaveIn(BaseModel):
    key: str = Field(min_length=5, max_length=200)
    note: str | None = Field(default=None, max_length=ss.MAX_NOTE * 2)


def register_saved_signals(app: FastAPI) -> None:
    def tx(request: Request):
        return request.app.state.db.tx()

    @app.get("/api/saved-signals")
    def saved_list(request: Request, p: Principal = Depends(require("accounts.read"))):
        with tx(request) as conn:
            rows = ss.items(conn, p)
        return {"items": rows, "total": len(rows), "limit": ss.LIST_LIMIT}

    @app.get("/api/saved-signals/keys")
    def saved_keys(request: Request, p: Principal = Depends(require("accounts.read"))):
        with tx(request) as conn:
            return {"keys": ss.keys(conn, p)}

    @app.put("/api/saved-signals")
    def save(body: SaveIn, request: Request, p: Principal = Depends(require("accounts.read"))):
        with tx(request) as conn:
            try:
                return ss.save(conn, p, body.key, note=body.note, set_note="note" in body.model_fields_set)
            except ss.SavedError as exc:
                raise HTTPException(404, str(exc)) from exc

    @app.delete("/api/saved-signals")
    def unsave(request: Request, key: str = Query(min_length=5, max_length=200), p: Principal = Depends(require("accounts.read"))):
        with tx(request) as conn:
            ss.remove(conn, p, key)
        return {"key": key, "saved": False}

    def _export(request: Request, p: Principal, fmt: str) -> Response:
        base = (getattr(request.app.state.settings, "public_url", None) or "").rstrip("/")
        with tx(request) as conn:
            rows = ss.export_rows(conn, p, base)
            ss.audit_export(conn, p, fmt, len(rows))
        if fmt == "csv":
            return Response(ss.to_csv(rows), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="saved-signals.csv"'})
        return Response(ss.to_xlsx(rows), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": 'attachment; filename="saved-signals.xlsx"'})

    @app.get("/api/saved-signals.csv")
    def saved_csv(request: Request, p: Principal = Depends(require("accounts.read"))):
        return _export(request, p, "csv")

    @app.get("/api/saved-signals.xlsx")
    def saved_xlsx(request: Request, p: Principal = Depends(require("accounts.read"))):
        return _export(request, p, "xlsx")
