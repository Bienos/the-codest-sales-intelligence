"""Growth board for clients (build 13): GET /api/growth (every client's nine cells, or only the reader's own with mine=true),
GET /api/growth/{account_id} (one client's, for its company page) and PUT /api/growth/{account_id}/note (the Internal column: the account's
Pipedrive owner or a manager). No money is served here; see ri/growth.py."""
from __future__ import annotations

from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from .. import growth as G
from ..access import Principal
from ..audit import audit
from ..db import q1
from .auth import require
from .profiles import _uuid


class NoteIn(BaseModel):
    protect: str | None = Field(default=None, max_length=G.NOTE_MAX)
    expand: str | None = Field(default=None, max_length=G.NOTE_MAX)
    advocacy: str | None = Field(default=None, max_length=G.NOTE_MAX)


def register(app: FastAPI) -> None:
    def tx(request: Request):
        return request.app.state.db.tx()

    @app.get("/api/growth")
    def growth_board(request: Request, mine: bool = False, p: Principal = Depends(require("accounts.read"))):
        with tx(request) as conn:
            b = G.board(conn, request.app.state.settings)
        if mine:
            b["clients"] = [c for c in b["clients"] if p.pipedrive_user_id is not None and c["owner_id"] == p.pipedrive_user_id]
            b["totals"] = {r: {k: sum(1 for x in b["clients"] if x["cells"][r][k]) for k in G.COLS} for r in G.ROWS}
        b["clients"].sort(key=lambda c: (-c["count"], c["name"] or ""))
        b["can_mine"] = p.pipedrive_user_id is not None
        return b

    @app.get("/api/growth/{account_id}")
    def growth_one(account_id: str, request: Request, p: Principal = Depends(require("accounts.read"))):
        _uuid(account_id)
        with tx(request) as conn:
            if not G.has_deals(conn, account_id):         # most companies: no Pipedrive deal at all, so no need to build the client book
                return {"client": None, "rows": G.ROW_LIST, "cols": G.COL_LIST, "can_edit": False}
            b = G.board(conn, request.app.state.settings, account_id=account_id)
            client = b["clients"][0] if b["clients"] else None
            return {"client": client, "rows": b["rows"], "cols": b["cols"], "can_edit": bool(client) and G.can_edit(conn, p, account_id)}

    @app.put("/api/growth/{account_id}/note")
    def growth_note(account_id: str, body: NoteIn, request: Request, p: Principal = Depends(require("accounts.read"))):
        _uuid(account_id)
        v = {k: (getattr(body, k) or "").strip() or None for k in G.ROWS}
        with tx(request) as conn:
            if not q1(conn, "SELECT 1 FROM organizations WHERE id=%s", (account_id,)):
                raise HTTPException(404, "not found")
            if not G.can_edit(conn, p, account_id):
                raise HTTPException(403, "only the account owner or a manager keeps this note")
            if not G.board(conn, request.app.state.settings, account_id=account_id)["clients"]:
                raise HTTPException(422, "only a client has a growth board")
            if any(v.values()):
                conn.execute("""INSERT INTO client_growth_notes(organization_id, protect, expand, advocacy, updated_by, updated_at) VALUES (%s,%s,%s,%s,%s,now())
                                ON CONFLICT (organization_id) DO UPDATE SET protect=EXCLUDED.protect, expand=EXCLUDED.expand, advocacy=EXCLUDED.advocacy,
                                updated_by=EXCLUDED.updated_by, updated_at=EXCLUDED.updated_at""", (account_id, v["protect"], v["expand"], v["advocacy"], p.email))
            else:
                conn.execute("DELETE FROM client_growth_notes WHERE organization_id=%s", (account_id,))
            audit(conn, actor=p.email, operation="client_growth_note_set", record_type="organization", record_id=account_id,
                  detail={k: bool(x) for k, x in v.items()})
            b = G.board(conn, request.app.state.settings, account_id=account_id)
            return {"client": b["clients"][0] if b["clients"] else None}
