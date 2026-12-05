"""ICP status badges and the 60/40 split (build 16): GET /api/icp-status (every segment, its status and the split; accounts.read) and
PUT /api/icp-status/{segment} (a manager sets or clears a status; forecast.read, audited). See ri/icp_status.py."""
from __future__ import annotations

from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from .. import icp_status as S
from ..access import Principal
from ..audit import audit
from ..icp import ICP_SEGMENTS
from .auth import require


class StatusIn(BaseModel):
    status: str | None = None
    note: str | None = Field(default=None, max_length=S.NOTE_MAX)


def register(app: FastAPI) -> None:
    def tx(request: Request):
        return request.app.state.db.tx()

    @app.get("/api/icp-status")
    def icp_status(request: Request, split: bool = True, p: Principal = Depends(require("accounts.read"))):
        with tx(request) as conn:
            return {**S.board(conn, split=split), "can_set": p.can("forecast.read")}

    @app.put("/api/icp-status/{segment}")
    def icp_status_set(segment: str, body: StatusIn, request: Request, p: Principal = Depends(require("forecast.read"))):
        if segment not in ICP_SEGMENTS:
            raise HTTPException(404, "not an ICP segment")
        if body.status is not None and body.status not in S.STATUSES:
            raise HTTPException(422, f"status must be one of {', '.join(S.STATUSES)}, or empty to clear it")
        note = (body.note or "").strip() or None
        with tx(request) as conn:
            before = S.statuses(conn).get(segment)
            if body.status:
                conn.execute("""INSERT INTO icp_segment_status(segment, status, note, updated_by, updated_at) VALUES (%s,%s,%s,%s,now())
                                ON CONFLICT (segment) DO UPDATE SET status=EXCLUDED.status, note=EXCLUDED.note, updated_by=EXCLUDED.updated_by,
                                updated_at=EXCLUDED.updated_at""", (segment, body.status, note, p.email))
            else:
                conn.execute("DELETE FROM icp_segment_status WHERE segment=%s", (segment,))
            audit(conn, actor=p.email, operation="icp_segment_status_set", record_type="icp_segment", record_id=segment,
                  detail={"from": before["status"] if before else None, "to": body.status})
            return {**S.board(conn), "can_set": True}
