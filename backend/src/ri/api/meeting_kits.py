"""Meeting kit (build 9): plan a meeting with a prospect, check it is ready before the technical team is booked, copy the invite with the agenda
and the recording note, note the consent given for this meeting, and after the call draft the follow-up email and the proposal outline from the
meeting summary. Nothing here sends anything.

A kit is seen by whoever may see its company. Names of attendees, the summary and the drafts need contacts.read. Whoever planned the meeting,
or someone with forecast.manage, changes it."""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from pydantic import BaseModel, Field

from .. import meeting_kit as M
from ..access import Principal, org_scope_sql
from ..audit import audit
from ..db import q1, qa
from ..jobs.queue import enqueue
from .auth import require
from .profiles import _uuid, _visible_org, _visible_person

MAX_PEOPLE = 20


class KitIn(BaseModel):
    organization_id: str | None = None          # only when planning; a kit does not move to another company
    title: str = Field(min_length=1, max_length=160)
    kind: Literal["discovery", "technical", "follow_up"] = "discovery"
    planned_at: datetime | None = None
    language: Literal["en", "de", "pl"] = "en"
    problem: str | None = Field(None, max_length=1000)
    agenda: str | None = Field(None, max_length=2000)
    status: Literal["planned", "held", "cancelled"] = "planned"


class Attendee(BaseModel):
    person_id: str
    is_buyer: bool = False


class PeopleIn(BaseModel):
    people: list[Attendee] = Field(default_factory=list, max_length=MAX_PEOPLE)


class ConsentIn(BaseModel):
    consent: Literal["not_asked", "asked", "agreed", "declined"]
    note: str | None = Field(None, max_length=500)


class SummaryIn(BaseModel):
    meeting_user_id: str | None = None           # link a Bluedot meeting: whose connection delivered it, and its key
    meeting_key: str | None = Field(None, max_length=300)
    summary: str | None = Field(None, max_length=M.MAX_SUMMARY)    # or paste it


def _kit(conn, p: Principal, kid: str, *, lock: bool = False) -> dict[str, Any]:
    kid = _uuid(kid)
    where, params = org_scope_sql(p, "k.organization_id")
    k = q1(conn, f"SELECT k.*, o.display_name AS company FROM meeting_kits k JOIN organizations o ON o.id = k.organization_id "   # noqa: S608
                 f"WHERE k.id=%s AND ({where}){' FOR UPDATE OF k' if lock else ''}", [kid, *params])
    if not k:
        raise HTTPException(404, "not found")
    return k


def _may_edit(p: Principal, k: dict[str, Any]) -> bool:
    return k["owner"] == p.email or p.can("forecast.manage")


def _editable(conn, p: Principal, kid: str) -> dict[str, Any]:
    k = _kit(conn, p, kid, lock=True)
    if not _may_edit(p, k):
        raise HTTPException(403, "Only whoever planned the meeting, or a sales lead, changes it.")
    return k


def _people(conn, p: Principal, kid: str) -> list[dict[str, Any]]:
    """The attendees the reader may see, with their company and title. Readers without contacts.read get none (the count is shown instead)."""
    if not p.can("contacts.read"):
        return []
    where, params = org_scope_sql(p, "e.organization_id")
    return qa(conn, f"""
        SELECT DISTINCT ON (pe.id) pe.id::text AS id, pe.full_name AS name, e.title, o.display_name AS company, kp.is_buyer
        FROM meeting_kit_people kp JOIN people pe ON pe.id = kp.person_id
        JOIN employment e ON e.person_id = pe.id JOIN organizations o ON o.id = e.organization_id
        WHERE kp.kit_id=%s AND pe.erased_at IS NULL AND ({where})
        ORDER BY pe.id, (e.valid_to IS NULL) DESC, e.observed_at DESC NULLS LAST""", [kid, *params])          # noqa: S608


def _all_people(conn, kid: str) -> list[dict[str, Any]]:
    """Every attendee, for the readiness check (which counts people the reader may not see by name)."""
    return qa(conn, "SELECT kp.person_id::text AS id, kp.is_buyer, pe.full_name AS name FROM meeting_kit_people kp JOIN people pe ON pe.id = kp.person_id "
                    "WHERE kp.kit_id=%s AND pe.erased_at IS NULL", (kid,))


def _owner_name(conn, email: str) -> str | None:
    r = q1(conn, "SELECT display_name FROM users WHERE lower(email)=lower(%s)", (email,))
    return (r or {}).get("display_name")


def _summary_row(conn, p: Principal, k: dict[str, Any], now: datetime) -> dict[str, Any]:
    everyone = _all_people(conn, str(k["id"]))
    return {"id": str(k["id"]), "title": k["title"], "kind": k["kind"], "status": k["status"], "planned_at": k["planned_at"], "owner": k["owner"],
            "company": {"id": str(k["organization_id"]), "name": k["company"]}, "language": k["language"], "people": len(everyone),
            "readiness": M.readiness(k, everyone, now), "consent": k["consent"], "drafts_status": k["drafts_status"]}


def register(app: FastAPI) -> None:
    def tx(request: Request):
        return request.app.state.db.tx()

    @app.get("/api/meeting-kits")
    def list_kits(request: Request, p: Principal = Depends(require("draft.create"))):
        now = datetime.now(timezone.utc)
        with tx(request) as conn:
            where, params = org_scope_sql(p, "k.organization_id")
            rows = qa(conn, f"SELECT k.*, o.display_name AS company FROM meeting_kits k JOIN organizations o ON o.id = k.organization_id WHERE ({where}) "  # noqa: S608
                            "ORDER BY (k.status = 'planned') DESC, k.planned_at DESC NULLS FIRST, k.created_at DESC LIMIT 100", params)
            return {"items": [_summary_row(conn, p, r, now) for r in rows],
                    "settings": {"retention_days": request.app.state.settings.recording_retention_days,
                                 "no_training": request.app.state.settings.note_taker_no_training, "note_taker": M.NOTE_TAKER}}

    @app.get("/api/meeting-kits/company-search")
    def company_search(request: Request, q: str = Query("", max_length=80), p: Principal = Depends(require("draft.create"))):
        term = q.strip()
        if len(term) < 2:
            return {"accounts": []}
        with tx(request) as conn:
            where, params = org_scope_sql(p, "o.id")
            return {"accounts": qa(conn, f"SELECT o.id::text AS id, o.display_name AS name, o.country_code AS country FROM organizations o "   # noqa: S608
                                         f"WHERE o.display_name ILIKE %s AND ({where}) ORDER BY o.in_master_list DESC, o.display_name LIMIT 10",
                                   [f"%{term}%", *params])}

    @app.post("/api/meeting-kits")
    def create_kit(body: KitIn, request: Request, p: Principal = Depends(require("draft.create"))):
        if not body.organization_id:
            raise HTTPException(422, "Choose the company the meeting is with.")
        with tx(request) as conn:
            org = _visible_org(conn, p, body.organization_id)
            r = q1(conn, """INSERT INTO meeting_kits(organization_id, kind, title, planned_at, status, owner, language, problem, agenda)
                            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                   (org["id"], body.kind, body.title.strip(), body.planned_at, body.status, p.email, body.language, (body.problem or "").strip() or None,
                    (body.agenda or "").strip() or None))
            audit(conn, actor=p.email, operation="meeting_kit_planned", record_type="meeting_kit", record_id=str(r["id"]),
                  detail={"organization_id": str(org["id"]), "kind": body.kind})
            return {"id": str(r["id"])}

    @app.get("/api/meeting-kits/{kid}")
    def get_kit(kid: str, request: Request, p: Principal = Depends(require("draft.create"))):
        s = request.app.state.settings
        now = datetime.now(timezone.utc)
        with tx(request) as conn:
            k = _kit(conn, p, kid)
            kid = str(k["id"])
            everyone = _all_people(conn, kid)
            people = _people(conn, p, kid)
            seen = {x["id"] for x in people}
            out = _summary_row(conn, p, k, now)
            names = p.can("contacts.read")
            out.update({
                "problem": k["problem"], "agenda": k["agenda"], "agenda_shared_at": k["agenda_shared_at"], "default_agenda": M.DEFAULT_AGENDA[k["language"]],
                "attendees": people, "attendees_hidden": len([x for x in everyone if x["id"] not in seen]),
                "consent_detail": {"value": k["consent"], "at": k["consent_at"], "by": k["consent_by"], "note": k["consent_note"] if names else None},
                "invite": M.invite(k, [x for x in everyone if x["id"] in seen] if names else [], owner_name=_owner_name(conn, k["owner"]),
                                   retention_days=s.recording_retention_days, no_training=s.note_taker_no_training),
                "after": {"meeting_linked": bool(k["meeting_key"]), "summary": k["summary"] if names else None, "has_summary": bool((k["summary"] or "").strip()),
                          "drafts_status": k["drafts_status"], "drafts_error": k["drafts_error"], "drafted_at": k["drafted_at"],
                          "follow_up": k["follow_up"] if names else None, "outline": k["outline"] if names else None,
                          "review": k["review"] if names else None, "extracted": k["extracted"] if names else None},
                "can": {"edit": _may_edit(p, k), "names": names, "draft": _may_edit(p, k) and bool(s.anthropic_api_key)},
                "ai_ready": bool(s.anthropic_api_key), "created_at": k["created_at"], "updated_at": k["updated_at"]})
            if names and (people or k["summary"]):
                audit(conn, actor=p.email, operation="pii_read", record_type="meeting_kit", record_id=kid, detail={"view": "meeting_kit", "people": len(people)})
            return out

    @app.put("/api/meeting-kits/{kid}")
    def edit_kit(kid: str, body: KitIn, request: Request, p: Principal = Depends(require("draft.create"))):
        with tx(request) as conn:
            k = _editable(conn, p, kid)
            agenda = (body.agenda or "").strip() or None
            planned_moved = body.planned_at != k["planned_at"]
            reset_shared = agenda != k["agenda"]                 # a changed agenda has not been shared yet
            conn.execute("""UPDATE meeting_kits SET title=%s, kind=%s, planned_at=%s, status=%s, language=%s, problem=%s, agenda=%s,
                            agenda_shared_at = CASE WHEN %s THEN NULL ELSE agenda_shared_at END, updated_at=now() WHERE id=%s""",
                         (body.title.strip(), body.kind, body.planned_at, body.status, body.language, (body.problem or "").strip() or None, agenda,
                          reset_shared, k["id"]))
            changed = sorted(f for f, new in (("title", body.title.strip()), ("kind", body.kind), ("status", body.status), ("language", body.language),
                                              ("problem", (body.problem or "").strip() or None), ("agenda", agenda)) if k[f] != new)
            if planned_moved:
                changed.append("planned_at")
            if changed:
                audit(conn, actor=p.email, operation="meeting_kit_changed", record_type="meeting_kit", record_id=str(k["id"]),
                      detail={"fields": changed, "agenda_unshared": reset_shared and bool(k["agenda_shared_at"])})
            return {"changed": changed, "agenda_unshared": reset_shared and bool(k["agenda_shared_at"])}

    @app.delete("/api/meeting-kits/{kid}")
    def delete_kit(kid: str, request: Request, p: Principal = Depends(require("draft.create"))):
        with tx(request) as conn:
            k = _editable(conn, p, kid)
            conn.execute("DELETE FROM meeting_kits WHERE id=%s", (k["id"],))
            audit(conn, actor=p.email, operation="meeting_kit_deleted", record_type="meeting_kit", record_id=str(k["id"]), detail={"title": k["title"]})
            return {"deleted": True}

    @app.put("/api/meeting-kits/{kid}/people")
    def set_people(kid: str, body: PeopleIn, request: Request, p: Principal = Depends(require("draft.create"))):
        if not p.can("contacts.read"):
            raise HTTPException(403, "forbidden")
        with tx(request) as conn:
            k = _editable(conn, p, kid)
            kid = str(k["id"])
            wanted: dict[str, bool] = {}
            for a in body.people:
                wanted[str(_visible_person(conn, p, a.person_id)["id"])] = a.is_buyer
            seen = {x["id"] for x in _people(conn, p, kid)}
            hidden = [x["id"] for x in _all_people(conn, kid) if x["id"] not in seen]       # people the editor cannot see stay: they could not have removed them
            conn.execute("DELETE FROM meeting_kit_people WHERE kit_id=%s AND NOT (person_id = ANY(%s::uuid[]))", (kid, list(wanted) + hidden))
            for pid, buyer in wanted.items():
                conn.execute("INSERT INTO meeting_kit_people(kit_id, person_id, is_buyer) VALUES (%s,%s,%s) "
                             "ON CONFLICT (kit_id, person_id) DO UPDATE SET is_buyer=EXCLUDED.is_buyer", (kid, pid, buyer))
            conn.execute("UPDATE meeting_kits SET updated_at=now() WHERE id=%s", (kid,))
            audit(conn, actor=p.email, operation="meeting_kit_people", record_type="meeting_kit", record_id=kid,
                  detail={"people": len(wanted) + len(hidden), "buyers": sum(1 for b in wanted.values() if b)})
            return {"people": len(wanted) + len(hidden)}

    @app.post("/api/meeting-kits/{kid}/agenda-shared")
    def agenda_shared(kid: str, request: Request, p: Principal = Depends(require("draft.create"))):
        with tx(request) as conn:
            k = _editable(conn, p, kid)
            if not (k["agenda"] or "").strip():
                raise HTTPException(422, "Write the agenda for this meeting first.")
            r = q1(conn, "UPDATE meeting_kits SET agenda_shared_at=now(), updated_at=now() WHERE id=%s RETURNING agenda_shared_at", (k["id"],))
            audit(conn, actor=p.email, operation="meeting_kit_agenda_shared", record_type="meeting_kit", record_id=str(k["id"]), detail={})
            return {"agenda_shared_at": r["agenda_shared_at"]}

    @app.put("/api/meeting-kits/{kid}/consent")
    def set_consent(kid: str, body: ConsentIn, request: Request, p: Principal = Depends(require("draft.create"))):
        with tx(request) as conn:
            k = _editable(conn, p, kid)
            asked = body.consent != "not_asked"
            conn.execute("UPDATE meeting_kits SET consent=%s, consent_at=CASE WHEN %s THEN now() END, consent_by=CASE WHEN %s THEN %s END, "
                         "consent_note=%s, updated_at=now() WHERE id=%s", (body.consent, asked, asked, p.email, (body.note or "").strip() or None, k["id"]))
            audit(conn, actor=p.email, operation="meeting_kit_consent", record_type="meeting_kit", record_id=str(k["id"]),
                  detail={"from": k["consent"], "to": body.consent})
            return {"consent": body.consent}

    @app.get("/api/meeting-kits/{kid}/bluedot")
    def bluedot_meetings(kid: str, request: Request, p: Principal = Depends(require("contacts.read"))):
        """Bluedot meetings with this company or these attendees that the reader may see, nearest the planned time first."""
        with tx(request) as conn:
            k = _kit(conn, p, kid)
            people = [x["id"] for x in _all_people(conn, str(k["id"]))]
            rows = qa(conn, f"""
                SELECT ci.user_id::text AS user_id, {_KEY} AS key, max(ci.title) AS title, min(ci.occurred_at) AS occurred_at,
                       max(ci.gist) AS gist, max(u.display_name) AS owner_name, count(DISTINCT ci.person_id) AS people
                FROM contact_interactions ci JOIN users u ON u.id = ci.user_id LEFT JOIN people pe ON pe.id = ci.person_id
                WHERE ci.channel='meeting' AND (ci.visibility='team' OR ci.user_id=%s)
                  AND (ci.organization_id=%s OR ci.person_id = ANY(%s::uuid[]))
                  AND (pe.id IS NULL OR (pe.erased_at IS NULL AND NOT pe.suppressed))
                GROUP BY ci.user_id, {_KEY}
                ORDER BY abs(extract(epoch FROM (min(ci.occurred_at) - coalesce(%s::timestamptz, now())))) LIMIT 10""",   # noqa: S608
                      (p.user_id, k["organization_id"], people, k["planned_at"]))
            return {"items": [{**r, "linked": r["key"] == k["meeting_key"] and r["user_id"] == str(k["meeting_user_id"] or "")} for r in rows]}

    @app.put("/api/meeting-kits/{kid}/summary")
    def set_summary(kid: str, body: SummaryIn, request: Request, p: Principal = Depends(require("draft.create"))):
        if not p.can("contacts.read"):
            raise HTTPException(403, "forbidden")
        with tx(request) as conn:
            k = _editable(conn, p, kid)
            key, uid, source = None, None, "pasted"
            if body.meeting_key:
                uid = _uuid(body.meeting_user_id or "")
                m = q1(conn, f"""SELECT max(ci.gist) AS gist FROM contact_interactions ci WHERE ci.channel='meeting' AND ci.user_id=%s AND {_KEY}=%s
                                 AND (ci.visibility='team' OR ci.user_id=%s) AND (ci.organization_id=%s OR ci.person_id IN
                                 (SELECT person_id FROM meeting_kit_people WHERE kit_id=%s)) HAVING count(*) > 0""",            # noqa: S608
                       (uid, body.meeting_key, p.user_id, k["organization_id"], k["id"]))
                if not m:
                    raise HTTPException(404, "That meeting is not one you may link to this kit.")
                text = M.bluedot_summary(conn, uid, body.meeting_key) or m["gist"]
                if not (text or "").strip():
                    raise HTTPException(422, "Bluedot sent no summary for that meeting. Paste it instead.")
                key, source = body.meeting_key, "bluedot"
            else:
                text = (body.summary or "").strip() or None
            status = "held" if text and k["status"] == "planned" else k["status"]          # a summary means the meeting took place
            conn.execute("""UPDATE meeting_kits SET summary=%s, meeting_key=%s, meeting_user_id=%s, status=%s, drafts_status='none', drafts_error=NULL,
                            extracted=NULL, follow_up=NULL, outline=NULL, review=NULL, drafted_at=NULL, drafts_model=NULL, updated_at=now() WHERE id=%s""",
                         (text, key, uid, status, k["id"]))
            audit(conn, actor=p.email, operation="meeting_kit_summary", record_type="meeting_kit", record_id=str(k["id"]),
                  detail={"source": source if text else "cleared", "chars": len(text or "")})
            return {"source": source if text else None, "chars": len(text or "")}

    @app.post("/api/meeting-kits/{kid}/drafts")
    def make_drafts(kid: str, request: Request, p: Principal = Depends(require("draft.create"))):
        if not p.can("contacts.read"):
            raise HTTPException(403, "forbidden")
        if not request.app.state.settings.anthropic_api_key:
            raise HTTPException(409, "AI is not configured (no API key), so drafts cannot be written. The kit works without them.")
        with tx(request) as conn:
            k = _editable(conn, p, kid)
            if not (k["summary"] or "").strip():
                raise HTTPException(422, "Link the Bluedot meeting or paste the summary first.")
            if k["drafts_status"] in ("queued", "running"):
                return {"status": k["drafts_status"]}
            digest = hashlib.sha256(k["summary"].encode("utf-8")).hexdigest()[:16]
            n = (q1(conn, "SELECT count(*) AS n FROM jobs WHERE kind=%s AND payload->>'kit_id' = %s", (M.JOB, str(k["id"]))) or {"n": 0})["n"]
            enqueue(conn, M.JOB, {"kit_id": str(k["id"])}, idempotency_key=f"{M.JOB}:{k['id']}:{digest}:{n}", max_attempts=1)
            conn.execute("UPDATE meeting_kits SET drafts_status='queued', drafts_error=NULL, updated_at=now() WHERE id=%s", (k["id"],))
            audit(conn, actor=p.email, operation="meeting_kit_drafts_requested", record_type="meeting_kit", record_id=str(k["id"]), detail={})
            return {"status": "queued"}


_KEY = "regexp_replace(ci.external_id, ':[^:]*$', '')"        # a meeting is stored once per attendee ('<meeting>:<person>')
