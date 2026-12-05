"""Research and interview log, with a roll-up by audience group (build 3).

A seller logs a conversation with a person or a company against a script (market research, win, loss or research before a pilot): the
answers, what each one was about (tags) and a sentence kept word for word. The roll-up is plain counting over tags: conversations held per
audience group and script against the target of 10, and the themes heard most with their quotes. Counts are team-wide; quotes and who
said them are shown only for accounts the reader may see. Sales leadership (forecast.manage) edits the scripts; each edit raises the
version and an answer keeps the question as it was asked. "Send to Pipedrive" only asks for an ordinary two-person approval."""
from __future__ import annotations

import json
import re
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from pydantic import BaseModel, Field

from .. import approvals as appr
from ..access import Principal, org_scope_sql
from ..audit import audit
from ..db import q1, qa
from ..icp import ENTERPRISE_STAFF, market_of
from .auth import require
from .profiles import _uuid, _visible_org, _visible_person

GROUPS = ("banks", "enterprises", "scale_ups")
TAGS = ("pain", "choosing", "value_anchor", "gap", "objection", "trigger", "competitor")      # the order the roll-up shows them in
KINDS = ("market", "win", "loss", "pilot")
TARGET = 10                                     # conversations per audience group (LG 28; AI 4)
KEY = re.compile(r"^[a-z0-9_]{1,40}$")


class AnswerIn(BaseModel):
    key: str = Field(min_length=1, max_length=40)
    answer: str = Field(default="", max_length=4000)
    tags: list[Literal["pain", "choosing", "gap", "value_anchor", "objection", "trigger", "competitor"]] = Field(default_factory=list, max_length=7)
    theme: str | None = Field(default=None, max_length=80)
    quote: str | None = Field(default=None, max_length=600)


class ConversationIn(BaseModel):
    script_id: str = Field(min_length=2, max_length=40)
    person_id: str | None = None
    org_id: str | None = None
    crm_deal_id: int | None = Field(default=None, ge=1)
    audience_group: Literal["banks", "enterprises", "scale_ups"] | None = None
    channel: Literal["linkedin", "call", "email", "meeting"] = "call"
    status: Literal["planned", "held", "declined"] = "held"
    held_at: date | None = None
    meeting_ref: str | None = Field(default=None, max_length=300)
    summary: str | None = Field(default=None, max_length=4000)
    answers: list[AnswerIn] = Field(default_factory=list, max_length=40)


class QuestionIn(BaseModel):
    key: str = Field(min_length=1, max_length=40)
    text: str = Field(min_length=1, max_length=400)


class ScriptIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    intro: str | None = Field(default=None, max_length=2000)
    hint: str | None = Field(default=None, max_length=1000)
    audience_group: Literal["banks", "enterprises", "scale_ups"] | None = None
    questions: list[QuestionIn] = Field(min_length=1, max_length=20)
    active: bool = True


class NoteIn(BaseModel):
    justification: str = Field(min_length=1, max_length=500)


def group_of(org: dict[str, Any] | None) -> str | None:
    """The audience group a company falls in: a bank (the strategic lane), an enterprise (1,000 staff or more) or a scale-up."""
    if not org:
        return None
    if org.get("icp_segment") == "banks":
        return "banks"
    n = org.get("employees_estimate")
    if n is None:
        return None
    return "enterprises" if n >= ENTERPRISE_STAFF else "scale_ups"


def _org_row(conn, oid: str | None) -> dict[str, Any] | None:
    if not oid:
        return None
    return q1(conn, "SELECT id::text AS id, display_name AS name, country_code, icp_segment, employees_estimate FROM organizations WHERE id=%s", (oid,))


def _subject(conn, p: Principal, person_id: str | None, org_id: str | None) -> tuple[str | None, str | None]:
    """The person and company a conversation is about, both visible to the caller. A person brings their current company."""
    if not person_id and not org_id:
        raise HTTPException(422, "Say who the conversation was with: a person or a company.")
    pid = oid = None
    if person_id:
        if not p.can("contacts.read"):
            raise HTTPException(403, "forbidden")
        r = _visible_person(conn, p, person_id)
        pid, oid = str(r["id"]), str(r["organization_id"])
    if org_id:
        o = _visible_org(conn, p, org_id)
        if oid and oid != str(o["id"]):
            raise HTTPException(422, "That person does not work at that company now.")
        oid = str(o["id"])
    return pid, oid


def _script(conn, sid: str) -> dict[str, Any]:
    s = q1(conn, "SELECT * FROM research_scripts WHERE id=%s", (sid,))
    if not s:
        raise HTTPException(404, "not found")
    return s


def _can_see(conn, p: Principal, c: dict[str, Any]) -> bool:
    if c["organization_id"] is None:
        return c["interviewer"] == p.email or p.can("forecast.manage")
    where, params = org_scope_sql(p, "o.id")
    return bool(q1(conn, f"SELECT 1 FROM organizations o WHERE o.id=%s AND ({where})", [c["organization_id"], *params]))      # noqa: S608


def _conversation(conn, p: Principal, cid: str, *, lock: bool = False) -> dict[str, Any]:
    c = q1(conn, "SELECT * FROM research_conversations WHERE id=%s" + (" FOR UPDATE" if lock else ""), (_uuid(cid),))
    if not c or not _can_see(conn, p, c):
        raise HTTPException(404, "not found")          # 404, not 403: do not reveal what exists outside the caller's scope
    return c


def _answers(body: ConversationIn, asked: dict[str, str]) -> list[dict[str, Any]]:
    """Answers with text, against the questions that may be answered (key -> question as asked). Unknown keys are refused."""
    out, seen = [], set()
    for a in body.answers:
        if a.key in seen:
            raise HTTPException(422, "A question is answered twice.")
        seen.add(a.key)
        if a.key not in asked:
            raise HTTPException(422, "An answer is to a question that is not in the script.")
        text, quote, theme = a.answer.strip(), (a.quote or "").strip() or None, (a.theme or "").strip() or None
        if not (text or quote):
            continue
        out.append({"key": a.key, "question": asked[a.key], "answer": text, "tags": sorted(set(a.tags), key=TAGS.index), "theme": theme, "quote": quote})
    return out


def _held_at(body: ConversationIn) -> datetime | None:
    if body.status != "held":
        return None
    d = body.held_at or datetime.now(timezone.utc).date()
    if d > datetime.now(timezone.utc).date():
        raise HTTPException(422, "A held conversation cannot be dated in the future.")
    return datetime.combine(d, time(12, 0), tzinfo=timezone.utc)


def _write_answers(conn, cid: str, answers: list[dict[str, Any]]) -> None:
    conn.execute("DELETE FROM research_answers WHERE conversation_id=%s", (cid,))
    for a in answers:
        conn.execute("INSERT INTO research_answers(conversation_id, question_key, question, answer, tags, theme, quote) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                     (cid, a["key"], a["question"], a["answer"], a["tags"], a["theme"], a["quote"]))


def _detail(conn, p: Principal, c: dict[str, Any]) -> dict[str, Any]:
    s = q1(conn, "SELECT id, kind, title, version, questions FROM research_scripts WHERE id=%s", (c["script_id"],))
    person = None
    if c["person_id"] and p.can("contacts.read"):
        person = q1(conn, """SELECT pe.id::text AS id, pe.full_name AS name, e.title FROM people pe
                             LEFT JOIN employment e ON e.person_id = pe.id AND e.valid_to IS NULL
                             WHERE pe.id=%s AND pe.erased_at IS NULL ORDER BY e.observed_at DESC NULLS LAST LIMIT 1""", (c["person_id"],))
    org = _org_row(conn, str(c["organization_id"])) if c["organization_id"] else None
    answers = qa(conn, "SELECT question_key AS key, question, answer, tags, theme, quote FROM research_answers WHERE conversation_id=%s", (c["id"],))
    order = {q["key"]: i for i, q in enumerate(s["questions"])}
    answers.sort(key=lambda a: (order.get(a["key"], 99), a["key"]))
    approval = q1(conn, "SELECT id::text AS id, status, created_at FROM approvals WHERE id=%s", (c["crm_approval_id"],)) if c["crm_approval_id"] else None
    linked = bool(c["organization_id"] and q1(conn, "SELECT 1 FROM crm_organizations WHERE organization_id=%s AND link_status='linked'", (c["organization_id"],)))
    mine = c["interviewer"] == p.email or p.can("forecast.manage")
    return {"id": str(c["id"]), "script": {"id": s["id"], "kind": s["kind"], "title": s["title"], "version": c["script_version"], "current_version": s["version"]},
            "person": person, "person_erased": bool(c["person_id"]) and person is None and p.can("contacts.read"),
            "org": {"id": org["id"], "name": org["name"]} if org else None, "crm_deal_id": c["crm_deal_id"], "audience_group": c["audience_group"],
            "market": c["market"], "channel": c["channel"], "status": c["status"], "held_at": c["held_at"], "interviewer": c["interviewer"],
            "meeting_ref": c["meeting_ref"], "summary": c["summary"], "answers": answers, "created_at": c["created_at"], "updated_at": c["updated_at"],
            "pipedrive": {"linked": linked, "approval": approval},
            "can": {"edit": mine, "send": mine and linked and p.can("crm.propose") and c["status"] == "held"}}


def note_text(d: dict[str, Any]) -> str:
    """The Pipedrive note for a conversation: business answers only, no personal details beyond what the account record already holds."""
    held = d["held_at"].date().isoformat() if d["held_at"] else "not held"
    lines = [f"Research conversation: {d['script']['title']} ({held}, {d['channel']}).", f"Logged by {d['interviewer']} in the sales intelligence platform."]
    if d["summary"]:
        lines += ["", d["summary"]]
    for a in d["answers"]:
        lines += ["", f"Q: {a['question']}", f"A: {a['answer']}" if a["answer"] else "A: (quote only)"]
        if a["quote"]:
            lines.append(f"Quote: \"{a['quote']}\"")
    return "\n".join(lines)[:9000]


def register(app: FastAPI) -> None:
    def tx(request: Request):
        return request.app.state.db.tx()

    @app.get("/api/research/scripts")
    def list_scripts(request: Request, p: Principal = Depends(require("draft.create"))):
        manage = p.can("forecast.manage")
        with tx(request) as conn:
            rows = qa(conn, "SELECT * FROM research_scripts WHERE active OR %s ORDER BY array_position(%s::text[], kind), id", (manage, list(KINDS)))
        return {"items": rows, "can_edit": manage, "groups": list(GROUPS), "tags": list(TAGS)}

    @app.put("/api/research/scripts/{sid}")
    def edit_script(sid: str, body: ScriptIn, request: Request, p: Principal = Depends(require("forecast.manage"))):
        qs = [{"key": q.key.strip(), "text": q.text.strip()} for q in body.questions]
        if any(not KEY.match(q["key"]) for q in qs) or len({q["key"] for q in qs}) != len(qs):
            raise HTTPException(422, "Each question needs its own short key: lower-case letters, digits and underscores.")
        with tx(request) as conn:
            s = q1(conn, "SELECT * FROM research_scripts WHERE id=%s FOR UPDATE", (sid[:40],))
            if not s:
                raise HTTPException(404, "not found")
            new = {"title": body.title.strip(), "intro": (body.intro or "").strip() or None, "hint": (body.hint or "").strip() or None,
                   "audience_group": body.audience_group, "questions": qs, "active": body.active}
            changed = sorted(k for k, v in new.items() if s[k] != v)
            if not changed:
                return {"version": s["version"], "changed": []}
            wording = any(k in changed for k in ("title", "intro", "questions"))
            r = q1(conn, """UPDATE research_scripts SET title=%s, intro=%s, hint=%s, audience_group=%s, questions=%s::jsonb, active=%s,
                                   version = version + %s, updated_by=%s, updated_at=now() WHERE id=%s RETURNING version""",
                   (new["title"], new["intro"], new["hint"], new["audience_group"], json.dumps(qs), new["active"], 1 if wording else 0, p.email, s["id"]))
            audit(conn, actor=p.email, operation="research_script_changed", record_type="research_script", record_id=s["id"],
                  detail={"fields": changed, "version": r["version"]})
            return {"version": r["version"], "changed": changed}

    @app.get("/api/research/subject")
    def subject(request: Request, person: str | None = Query(None, max_length=40), org: str | None = Query(None, max_length=40),
                p: Principal = Depends(require("draft.create"))):
        """Who a new conversation is with, and the audience group and market it defaults to."""
        with tx(request) as conn:
            pid, oid = _subject(conn, p, person, org)
            o = _org_row(conn, oid)
            pe = q1(conn, """SELECT pe.id::text AS id, pe.full_name AS name, e.title FROM people pe LEFT JOIN employment e ON e.person_id=pe.id AND e.valid_to IS NULL
                             WHERE pe.id=%s ORDER BY e.observed_at DESC NULLS LAST LIMIT 1""", (pid,)) if pid else None
        return {"person": pe, "org": {"id": o["id"], "name": o["name"]} if o else None, "audience_group": group_of(o),
                "market": market_of(o["country_code"]) if o else None}

    @app.post("/api/research/conversations")
    def log_conversation(body: ConversationIn, request: Request, p: Principal = Depends(require("draft.create"))):
        with tx(request) as conn:
            s = _script(conn, body.script_id)
            if not s["active"]:
                raise HTTPException(422, "That script is switched off.")
            pid, oid = _subject(conn, p, body.person_id, body.org_id)
            o = _org_row(conn, oid)
            grp = body.audience_group or s["audience_group"] or group_of(o)
            if not grp:
                raise HTTPException(422, "Choose the audience group: the company's size is not known.")
            answers = _answers(body, {q["key"]: q["text"] for q in s["questions"]})
            r = q1(conn, """
                INSERT INTO research_conversations(script_id, script_version, person_id, organization_id, crm_deal_id, audience_group, market, channel,
                                                   status, held_at, interviewer, meeting_ref, summary)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                   (s["id"], s["version"], pid, oid, body.crm_deal_id, grp, (market_of(o["country_code"]) or o["country_code"]) if o else None, body.channel,
                    body.status, _held_at(body), p.email, (body.meeting_ref or "").strip() or None, (body.summary or "").strip() or None))
            _write_answers(conn, r["id"], answers)
            audit(conn, actor=p.email, operation="research_conversation_logged", record_type="research_conversation", record_id=str(r["id"]),
                  detail={"script": s["id"], "version": s["version"], "status": body.status, "answers": len(answers)})
            return {"id": str(r["id"])}

    @app.get("/api/research/conversations")
    def list_conversations(request: Request, person: str | None = Query(None, max_length=40), org: str | None = Query(None, max_length=40),
                           limit: int = Query(50, ge=1, le=200), p: Principal = Depends(require("draft.create"))):
        with tx(request) as conn:
            if person:
                if not p.can("contacts.read"):
                    raise HTTPException(403, "forbidden")
                cond, arg = "c.person_id = %s::uuid", str(_visible_person(conn, p, person)["id"])
            elif org:
                cond, arg = "c.organization_id = %s::uuid", str(_visible_org(conn, p, org)["id"])
            else:
                cond, arg = "%s::text IS NULL", None
            where, params = org_scope_sql(p, "c.organization_id")
            rows = qa(conn, f"""
                SELECT c.id::text AS id, c.script_id, s.title AS script, s.kind, c.audience_group, c.market, c.channel, c.status, c.held_at, c.interviewer,
                       o.id::text AS org_id, o.display_name AS company, CASE WHEN %s THEN pe.full_name END AS person, CASE WHEN %s THEN pe.id::text END AS person_id,
                       (SELECT count(*) FROM research_answers a WHERE a.conversation_id = c.id) AS answers,
                       c.crm_approval_id IS NOT NULL AS sent_to_pipedrive
                FROM research_conversations c JOIN research_scripts s ON s.id = c.script_id
                LEFT JOIN organizations o ON o.id = c.organization_id LEFT JOIN people pe ON pe.id = c.person_id AND pe.erased_at IS NULL
                WHERE ({cond}) AND ((c.organization_id IS NOT NULL AND ({where})) OR (c.organization_id IS NULL AND (c.interviewer = %s OR %s)))
                ORDER BY coalesce(c.held_at, c.created_at) DESC LIMIT %s""",            # noqa: S608
                      [p.can("contacts.read"), p.can("contacts.read"), arg, *params, p.email, p.can("forecast.manage"), limit])
        return {"items": rows}

    @app.get("/api/research/conversations/{cid}")
    def get_conversation(cid: str, request: Request, p: Principal = Depends(require("draft.create"))):
        with tx(request) as conn:
            return _detail(conn, p, _conversation(conn, p, cid))

    @app.put("/api/research/conversations/{cid}")
    def edit_conversation(cid: str, body: ConversationIn, request: Request, p: Principal = Depends(require("draft.create"))):
        with tx(request) as conn:
            c = _conversation(conn, p, cid, lock=True)
            if c["interviewer"] != p.email and not p.can("forecast.manage"):
                raise HTTPException(403, "Only the person who logged it, or a manager, changes a conversation.")
            if body.script_id != c["script_id"]:
                raise HTTPException(422, "A conversation keeps its script. Log a new one for another script.")
            s = _script(conn, c["script_id"])
            # an answer keeps the question as it was asked; a question not yet answered is asked as the script reads now, if it is the same version
            asked = {q["key"]: q["text"] for q in s["questions"]} if s["version"] == c["script_version"] else {}
            asked.update({a["question_key"]: a["question"] for a in qa(conn, "SELECT question_key, question FROM research_answers WHERE conversation_id=%s", (c["id"],))})
            answers = _answers(body, asked)
            if body.person_id != (str(c["person_id"]) if c["person_id"] else None) or body.org_id != (str(c["organization_id"]) if c["organization_id"] else None):
                pid, oid = _subject(conn, p, body.person_id, body.org_id)
            else:
                pid, oid = body.person_id, body.org_id
            o = _org_row(conn, oid)
            grp = body.audience_group or c["audience_group"]
            conn.execute("""
                UPDATE research_conversations SET person_id=%s, organization_id=%s, crm_deal_id=%s, audience_group=%s, market=%s, channel=%s, status=%s,
                       held_at=%s, meeting_ref=%s, summary=%s, updated_at=now() WHERE id=%s""",
                         (pid, oid, body.crm_deal_id, grp, ((market_of(o["country_code"]) or o["country_code"]) if o else None), body.channel, body.status,
                          _held_at(body), (body.meeting_ref or "").strip() or None, (body.summary or "").strip() or None, c["id"]))
            _write_answers(conn, c["id"], answers)
            audit(conn, actor=p.email, operation="research_conversation_changed", record_type="research_conversation", record_id=str(c["id"]),
                  detail={"status": body.status, "answers": len(answers)})
            return {"id": str(c["id"])}

    @app.delete("/api/research/conversations/{cid}")
    def delete_conversation(cid: str, request: Request, p: Principal = Depends(require("draft.create"))):
        with tx(request) as conn:
            c = _conversation(conn, p, cid, lock=True)
            if c["interviewer"] != p.email and not p.can("forecast.manage"):
                raise HTTPException(403, "Only the person who logged it, or a manager, deletes a conversation.")
            conn.execute("DELETE FROM research_conversations WHERE id=%s", (c["id"],))
            audit(conn, actor=p.email, operation="research_conversation_deleted", record_type="research_conversation", record_id=str(c["id"]),
                  detail={"script": c["script_id"]})
            return {"deleted": True}

    @app.post("/api/research/conversations/{cid}/pipedrive-note")
    def send_note(cid: str, body: NoteIn, request: Request, p: Principal = Depends(require("crm.propose"))):
        settings = request.app.state.settings
        with tx(request) as conn:
            c = _conversation(conn, p, cid, lock=True)
            if c["interviewer"] != p.email and not p.can("forecast.manage"):
                raise HTTPException(403, "Only the person who logged it, or a manager, sends it to Pipedrive.")
            if c["status"] != "held":
                raise HTTPException(409, "Only a held conversation goes to Pipedrive.")
            crm = q1(conn, "SELECT crm_id, owner_id FROM crm_organizations WHERE organization_id=%s AND link_status='linked'", (c["organization_id"],)) \
                if c["organization_id"] else None
            if not crm:
                raise HTTPException(409, "This company is not linked to Pipedrive. Link it first.")
            if crm["owner_id"] and p.pipedrive_user_id != crm["owner_id"] and p.role != "sales_manager":
                raise HTTPException(403, "This account is owned by another seller: route it to the owner.")
            payload = {"content": note_text(_detail(conn, p, c))}
            if c["crm_deal_id"]:
                payload["deal_id"] = c["crm_deal_id"]
            try:
                a = appr.request(conn, kind="crm_write", target_system="pipedrive", target_id=str(crm["crm_id"]), operation="add_note", payload=payload,
                                 requested_by=p.email, justification=body.justification.strip(),
                                 idempotency_key=f"research-note:{c['id']}:{appr.payload_hash(payload)[:16]}", ttl_hours=settings.approval_ttl_hours)
            except appr.ApprovalError as exc:
                raise HTTPException(409, str(exc)) from None
            conn.execute("UPDATE research_conversations SET crm_approval_id=%s, updated_at=now() WHERE id=%s", (a["id"], c["id"]))
            return {"approval_id": str(a["id"]), "status": a["status"],
                    "diff": {"target": f"Pipedrive organisation {crm['crm_id']}", "operation": "add_note", "payload": payload}}

    @app.get("/api/research/rollup")
    def rollup(request: Request, group: str | None = Query(None, pattern="^(banks|enterprises|scale_ups)$"), script: str | None = Query(None, max_length=40),
               market: str | None = Query(None, max_length=20), since: date | None = None, until: date | None = None,
               p: Principal = Depends(require("draft.create"))):
        """Held conversations per group and script against the target, and per tag the themes heard most with their quotes."""
        f = ["c.status = 'held'"]
        args: list[Any] = []
        for col, v in (("c.audience_group", group), ("c.script_id", script), ("c.market", market)):
            if v:
                f.append(f"{col} = %s")
                args.append(v)
        if since:
            f.append("c.held_at >= %s")
            args.append(datetime.combine(since, time.min, tzinfo=timezone.utc))
        if until:
            f.append("c.held_at < %s")
            args.append(datetime.combine(until + timedelta(days=1), time.min, tzinfo=timezone.utc))
        cond = " AND ".join(f)
        with tx(request) as conn:
            scripts = qa(conn, "SELECT id, kind, title, audience_group FROM research_scripts WHERE active ORDER BY array_position(%s::text[], kind), id", (list(KINDS),))
            counts = qa(conn, f"SELECT c.script_id, c.audience_group, count(*) AS n FROM research_conversations c WHERE {cond} GROUP BY 1, 2", args)   # noqa: S608
            tags = qa(conn, f"""
                SELECT t.tag, coalesce(a.theme, '') AS theme, count(*) AS n, count(DISTINCT c.id) AS conversations
                FROM research_answers a JOIN research_conversations c ON c.id = a.conversation_id CROSS JOIN LATERAL unnest(a.tags) AS t(tag)
                WHERE {cond} GROUP BY 1, 2 ORDER BY 3 DESC, 2""", args)        # noqa: S608
            where, params = org_scope_sql(p, "c.organization_id")
            quotes = qa(conn, f"""
                SELECT t.tag, coalesce(a.theme, '') AS theme, a.quote, c.id::text AS conversation_id, c.held_at, c.audience_group,
                       o.display_name AS company, CASE WHEN %s THEN pe.full_name END AS person, CASE WHEN %s THEN e.title END AS title
                FROM research_answers a JOIN research_conversations c ON c.id = a.conversation_id CROSS JOIN LATERAL unnest(a.tags) AS t(tag)
                JOIN organizations o ON o.id = c.organization_id
                LEFT JOIN people pe ON pe.id = c.person_id AND pe.erased_at IS NULL
                LEFT JOIN LATERAL (SELECT title FROM employment e WHERE e.person_id = pe.id AND e.valid_to IS NULL ORDER BY e.observed_at DESC NULLS LAST LIMIT 1) e ON TRUE
                WHERE {cond} AND a.quote IS NOT NULL AND ({where}) ORDER BY c.held_at DESC""",      # noqa: S608
                         [p.can("contacts.read"), p.can("contacts.read"), *args, *params])
            markets = [r["market"] for r in qa(conn, "SELECT DISTINCT market FROM research_conversations WHERE market IS NOT NULL ORDER BY 1")]
            total = q1(conn, f"SELECT count(*) AS n, count(DISTINCT c.interviewer) AS people FROM research_conversations c WHERE {cond}", args)     # noqa: S608
        n = {(r["script_id"], r["audience_group"]): r["n"] for r in counts}
        grid = [{"script": s, "groups": {g: n.get((s["id"], g), 0) for g in GROUPS}, "total": sum(n.get((s["id"], g), 0) for g in GROUPS)} for s in scripts]
        by_group = {g: sum(n.get((s["id"], g), 0) for s in scripts) for g in GROUPS}
        heard: dict[str, dict[str, Any]] = {t: {"tag": t, "answers": 0, "themes": []} for t in TAGS}
        for r in tags:
            h = heard[r["tag"]]
            h["answers"] += r["n"]
            h["themes"].append({"theme": r["theme"] or None, "answers": r["n"], "conversations": r["conversations"], "quotes": []})
        for qrow in quotes:
            th = next((x for x in heard[qrow["tag"]]["themes"] if (x["theme"] or "") == qrow["theme"]), None)
            if th is not None and len(th["quotes"]) < 5:
                th["quotes"].append({k: qrow[k] for k in ("quote", "conversation_id", "held_at", "audience_group", "company", "person", "title")})
        for h in heard.values():
            h["themes"].sort(key=lambda x: (x["theme"] is None, -x["answers"], x["theme"] or ""))
        return {"target": TARGET, "groups": list(GROUPS), "grid": grid, "by_group": by_group, "held": total["n"], "interviewers": total["people"],
                "heard": [heard[t] for t in TAGS], "markets": markets, "scripts": [{"id": s["id"], "title": s["title"]} for s in scripts],
                "filters": {"group": group, "script": script, "market": market, "since": since, "until": until}}
