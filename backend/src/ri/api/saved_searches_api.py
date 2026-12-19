"""Saved searches, followed rivals and alerts (ri/saved_searches.py): each person's own, nothing else. The API only stores and lists; the
scheduler lane sends. Opening a saved search is navigating to its page with the saved address state, so nothing is searched here."""
from __future__ import annotations

from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from .. import saved_searches as ss
from ..access import Principal
from .auth import principal_dep


class SavedSearchIn(BaseModel):
    kind: str = Field(pattern="^(tenders|signals|competitor|renewals)$")
    name: str = Field(min_length=1, max_length=120)
    filters: dict[str, Any] = Field(default_factory=dict)      # the page's address state (what opens it again)
    query: dict[str, Any] = Field(default_factory=dict)        # the request the page sends with those filters (what the alert runs)
    channel: str = Field(default="email", pattern="^(email|slack|none)$")
    cadence: str = Field(default="daily", pattern="^(instant|daily|weekly)$")


class SavedSearchPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    channel: str | None = Field(default=None, pattern="^(email|slack|none)$")
    cadence: str | None = Field(default=None, pattern="^(instant|daily|weekly)$")
    enabled: bool | None = None


class BuiltinIn(BaseModel):
    on: bool
    channel: str = Field(default="email", pattern="^(email|slack|none)$")
    cadence: str | None = Field(default=None, pattern="^(instant|daily|weekly)$")


class BriefIn(BaseModel):
    on: bool


def register_saved_searches(app: FastAPI) -> None:
    def tx(request: Request):
        return request.app.state.db.tx()

    def guard(fn):
        try:
            return fn()
        except ss.NotAllowed as e:
            raise HTTPException(403, "your role does not cover this list") from e
        except ss.InvalidSearch as e:
            raise HTTPException(422, str(e)) from e

    @app.get("/api/saved-searches")
    def list_saved(request: Request, p: Principal = Depends(principal_dep)):
        """The person's own saved searches and followed rivals, the built-in alerts they may switch on, and whether they get the daily brief."""
        with tx(request) as conn:
            return {"items": ss.mine(conn, p.user_id), "builtins": ss.builtin_catalogue(conn, p), "brief": {"subscribed": ss.is_subscribed(conn, p.user_id)}}

    @app.post("/api/saved-searches")
    def create_saved(body: SavedSearchIn, request: Request, p: Principal = Depends(principal_dep)):
        with tx(request) as conn:
            return guard(lambda: ss.create(conn, p, kind=body.kind, name=body.name, filters=body.filters, query=body.query, channel=body.channel, cadence=body.cadence))

    @app.patch("/api/saved-searches/{sid}")
    def patch_saved(sid: str, body: SavedSearchPatch, request: Request, p: Principal = Depends(principal_dep)):
        with tx(request) as conn:
            out = guard(lambda: ss.update(conn, p, sid, name=body.name, channel=body.channel, cadence=body.cadence, enabled=body.enabled))
        if out is None:
            raise HTTPException(404, "not found")
        return out

    @app.delete("/api/saved-searches/{sid}")
    def delete_saved(sid: str, request: Request, p: Principal = Depends(principal_dep)):
        with tx(request) as conn:
            if not ss.delete(conn, p.user_id, sid):
                raise HTTPException(404, "not found")
        return {"ok": True}

    @app.put("/api/alerts/builtin/{key}")
    def switch_builtin(key: str, body: BuiltinIn, request: Request, p: Principal = Depends(principal_dep)):
        """Switch one built-in alert on or off for the person (all are off until they choose)."""
        with tx(request) as conn:
            return guard(lambda: ss.switch_builtin(conn, p, key, on=body.on, channel=body.channel, cadence=body.cadence))

    @app.put("/api/alerts/brief")
    def switch_brief(body: BriefIn, request: Request, p: Principal = Depends(principal_dep)):
        """The person switches their own daily brief email on or off, on top of the addresses the administrator listed."""
        with tx(request) as conn:
            return {"subscribed": ss.set_subscribed(conn, p.user_id, body.on)}
