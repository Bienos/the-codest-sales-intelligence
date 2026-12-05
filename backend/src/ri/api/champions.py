"""Champions (build 5): past champions, where they work now and when that was last checked; a seller marks someone a champion or not.

Names show only where the reader may see the client or the company the person works at now. The monthly look-up's state (switched on or
off, the cap and what it has used this month) is shown with the list."""
from __future__ import annotations

from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel

from .. import champions as C
from .. import usage
from ..access import Principal, org_scope_sql
from ..audit import audit
from ..db import q1
from .auth import require
from .profiles import _visible_org, _visible_person


class MarkIn(BaseModel):
    mark: bool | None                    # true: a past champion; false: not one (wins over Pipedrive); null: as Pipedrive says
    client_org_id: str | None = None     # the client they championed us at; their current company when not given


def register(app: FastAPI) -> None:
    def tx(request: Request):
        return request.app.state.db.tx()

    @app.get("/api/champions")
    def list_champions(request: Request, p: Principal = Depends(require("contacts.read"))):
        s = request.app.state.settings
        with tx(request) as conn:
            items = C.listing(conn, org_scope_sql(p, "o.id"))
            via = "exa" if (s.exa_api_key and float(s.exa_monthly_cap_usd or 0) > 0 and s.anthropic_api_key and float(s.anthropic_monthly_token_cap or 0) > 0) \
                else ("apollo" if s.apollo_api_key else None)
            b = q1(conn, "SELECT cap, spent, reserved FROM provider_budgets WHERE provider=%s AND kind=%s AND period=%s",
                   (C.EXA_PROVIDER if via == "exa" else C.PROVIDER, C.KIND, usage.period_now()))
        counts: dict[str, int] = {"moved": 0, "at_client": 0, "unknown": 0}
        for x in items:
            counts[x["status"]] += 1
        return {"items": items, "counts": counts, "reasons": C.REASONS, "can_mark": p.can("draft.create"),
                "recheck": {"enabled": bool(s.champion_recheck_enabled), "provider_ready": via is not None, "provider": via,
                            "unit": "usd" if via == "exa" else "credits",
                            "cap": float(s.champion_recheck_monthly_cap_usd if via == "exa" else s.champion_recheck_monthly_cap),
                            "used": float(b["spent"]) if b else 0.0, "every_days": C.RECHECK_DAYS}}

    @app.put("/api/people/{pid}/champion")
    def mark_champion(pid: str, body: MarkIn, request: Request, p: Principal = Depends(require("draft.create"))):
        if not p.can("contacts.read"):
            raise HTTPException(403, "forbidden")
        with tx(request) as conn:
            person = _visible_person(conn, p, pid)
            pid = str(person["id"])
            client: Any = None
            if body.mark:
                client = str(_visible_org(conn, p, body.client_org_id)["id"]) if body.client_org_id else str(person["organization_id"])
            before = q1(conn, "SELECT champion_mark, champion_org_id::text AS org FROM people WHERE id=%s", (pid,))
            conn.execute("UPDATE people SET champion_mark=%s, champion_org_id=%s, champion_set_by=%s, champion_set_at=CASE WHEN %s THEN now() END WHERE id=%s",
                         (body.mark, client, p.email if body.mark is not None else None, body.mark is not None, pid))
            audit(conn, actor=p.email, operation="champion_marked", record_type="person", record_id=pid,
                  detail={"from": {"mark": before["champion_mark"], "client": before["org"]}, "to": {"mark": body.mark, "client": client}})
            return {"mark": body.mark, "client_org_id": client, "champion": C.champion_of(conn, pid)}
