"""Proof library (build 14): the case studies, filtered by segment, size, named system and signal, and kept by marketing.

Read: anyone who drafts (draft.create) or keeps the library (proof.manage). Restricted proofs and the client of a proof not cleared for
clients show only to the keepers. Write: proof.manage. A proof is withdrawn, never deleted, so a draft that used it still says which.
The best two for a company are on its page (``/api/accounts/{id}``, ``proofs``); see ri/proof_library.py for the matching."""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from pydantic import BaseModel, Field

from .. import proof_library as P
from ..access import Principal
from ..audit import audit
from ..db import q1, qa
from ..icp import ICP_SEGMENTS, SEGMENTS
from .auth import principal_dep, require
from .profiles import _uuid


class ProofBody(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    approved_audience: str
    client_name: str | None = Field(default=None, max_length=160)
    service_tags: list[str] = Field(default_factory=list, max_length=10)
    segments: list[str] = Field(default_factory=list, max_length=5)
    size_bands: list[str] = Field(default_factory=list, max_length=3)
    named_systems: list[str] = Field(default_factory=list, max_length=20)
    trigger_rules: list[str] = Field(default_factory=list, max_length=20)
    claim_ids: list[str] = Field(default_factory=list, max_length=10)
    internal_note: str | None = Field(default=None, max_length=1000)
    approval_owner: str | None = Field(default=None, max_length=160)
    approved_by: str | None = Field(default=None, max_length=160)
    source_doc: str | None = Field(default=None, max_length=500)
    effective_date: date | None = None
    restrictions: str | None = Field(default=None, max_length=500)


def _clean(b: ProofBody) -> dict[str, Any]:
    v = {"title": " ".join(b.title.split()), "approved_audience": b.approved_audience,
         "client_name": (b.client_name or "").strip() or None, "service_tags": P.clean_list(b.service_tags, limit=10, length=40),
         "segments": sorted(set(b.segments), key=ICP_SEGMENTS.index) if set(b.segments) <= set(ICP_SEGMENTS) else list(b.segments),
         "size_bands": [s for s in P.SIZE_BANDS if s in b.size_bands] + [s for s in b.size_bands if s not in P.SIZE_BANDS],
         "named_systems": P.clean_list(b.named_systems), "trigger_rules": list(dict.fromkeys(r.strip().upper() for r in b.trigger_rules if r.strip())),
         "claim_ids": list(dict.fromkeys(c.strip().upper() for c in b.claim_ids if c.strip())),
         "internal_note": (b.internal_note or "").strip() or None, "approval_owner": (b.approval_owner or "").strip() or None,
         "approved_by": (b.approved_by or "").strip() or None, "source_doc": (b.source_doc or "").strip() or None,
         "effective_date": b.effective_date, "restrictions": (b.restrictions or "").strip() or None}
    errs = P.problems(segments=v["segments"], size_bands=v["size_bands"], trigger_rules=v["trigger_rules"], claim_ids=v["claim_ids"],
                      audience=v["approved_audience"])
    if v["approved_audience"] == "external_approved" and not (v["approved_by"] and v["approval_owner"]):
        errs.append("a proof cleared for clients needs who owns the approval and who approved it")
    if errs:
        raise HTTPException(422, "; ".join(errs))
    return v


COLS = ("title", "approved_audience", "client_name", "service_tags", "segments", "size_bands", "named_systems", "trigger_rules", "claim_ids",
        "internal_note", "approval_owner", "approved_by", "source_doc", "effective_date", "restrictions")


def register(app: FastAPI) -> None:
    def tx(request: Request):
        return request.app.state.db.tx()

    def reader(p: Principal = Depends(principal_dep)) -> Principal:
        if not (p.can("proof.manage") or p.can("draft.create")):
            raise HTTPException(403, "missing permission")
        return p

    @app.get("/api/proof-library")
    def library(request: Request, segment: str = Query("", max_length=20), size: str = Query("", max_length=20),
                system: str = Query("", max_length=60), rule: str = Query("", max_length=20), q: str = Query("", max_length=80),
                withdrawn: bool = False, p: Principal = Depends(reader)):
        manage = p.can("proof.manage")
        where, params = ["status = %s"], ["withdrawn" if withdrawn and manage else "active"]
        if not manage:
            where.append("approved_audience <> 'restricted'")
        if segment:
            where.append("%s = ANY(segments)"); params.append(segment)
        if size:
            where.append("%s = ANY(size_bands)"); params.append(size)
        if rule:
            where.append("%s = ANY(trigger_rules)"); params.append(rule.upper())
        if system:
            where.append("EXISTS (SELECT 1 FROM unnest(named_systems) x WHERE lower(x) = lower(%s))"); params.append(system.strip())
        if q.strip():
            where.append("(title ILIKE %s OR coalesce(internal_note, '') ILIKE %s" + (" OR coalesce(client_name, '') ILIKE %s)" if manage else ")"))
            like = f"%{q.strip()}%"; params += [like, like] + ([like] if manage else [])
        with tx(request) as conn:
            rows = qa(conn, f"SELECT * FROM proof_assets WHERE {' AND '.join(where)} "         # noqa: S608 - fixed fragments, values bound
                            "ORDER BY approved_audience='external_approved' DESC, effective_date DESC NULLS LAST, title", params)
            total = q1(conn, "SELECT count(*) AS n FROM proof_assets WHERE status='active'" + ("" if manage else " AND approved_audience <> 'restricted'"))
            systems = [r["s"] for r in qa(conn, "SELECT DISTINCT x AS s FROM proof_assets, unnest(named_systems) x WHERE status='active' ORDER BY 1 LIMIT 200")]
        rules = P.signal_rules()
        return {"items": [P.present(r, manage=manage) for r in rows], "total": int(total["n"]) if total else 0, "can_manage": manage,
                "options": {"segments": [{"key": k, "label": SEGMENTS[k].label} for k in ICP_SEGMENTS],
                            "size_bands": [{"key": k, "label": v} for k, v in P.SIZE_BANDS.items()],
                            "audiences": list(P.AUDIENCES), "systems": systems,
                            "rules": [{"id": k, "reason_code": v} for k, v in sorted(rules.items())],
                            "claims": [c for c in P.claims().values() if c["use"] != "never"]}}

    @app.post("/api/proof-library")
    def create(body: ProofBody, request: Request, p: Principal = Depends(require("proof.manage"))):
        v = _clean(body)
        with tx(request) as conn:
            row = conn.execute(f"INSERT INTO proof_assets({', '.join(COLS)}, created_by, updated_by, updated_at) "        # noqa: S608
                               f"VALUES ({', '.join(['%s'] * len(COLS))}, %s, %s, now()) RETURNING *", [*(v[c] for c in COLS), p.email, p.email]).fetchone()
            audit(conn, actor=p.email, operation="proof_asset_created", record_type="proof_asset", record_id=str(row["id"]),
                  detail={"audience": v["approved_audience"], "segments": v["segments"], "rules": v["trigger_rules"]})
            return P.present(row, manage=True)

    @app.put("/api/proof-library/{pid}")
    def update(pid: str, body: ProofBody, request: Request, p: Principal = Depends(require("proof.manage"))):
        _uuid(pid)
        v = _clean(body)
        with tx(request) as conn:
            before = q1(conn, "SELECT approved_audience, status FROM proof_assets WHERE id=%s FOR UPDATE", (pid,))
            if not before:
                raise HTTPException(404, "not found")
            if before["status"] != "active":
                raise HTTPException(409, "this proof was withdrawn")
            row = conn.execute(f"UPDATE proof_assets SET {', '.join(f'{c}=%s' for c in COLS)}, updated_by=%s, updated_at=now() WHERE id=%s RETURNING *",   # noqa: S608
                               [*(v[c] for c in COLS), p.email, pid]).fetchone()
            audit(conn, actor=p.email, operation="proof_asset_updated", record_type="proof_asset", record_id=pid,
                  detail={"audience": [before["approved_audience"], v["approved_audience"]]})
            return P.present(row, manage=True)

    @app.post("/api/proof-library/{pid}/withdraw")
    def withdraw(pid: str, request: Request, p: Principal = Depends(require("proof.manage"))):
        _uuid(pid)
        with tx(request) as conn:
            row = conn.execute("UPDATE proof_assets SET status='withdrawn', withdrawn_at=%s, updated_by=%s, updated_at=now() WHERE id=%s AND status='active' RETURNING id",
                               (datetime.now(timezone.utc), p.email, pid)).fetchone()
            if not row:
                raise HTTPException(404, "not found or already withdrawn")
            audit(conn, actor=p.email, operation="proof_asset_withdrawn", record_type="proof_asset", record_id=pid, detail={})
            return {"ok": True}
