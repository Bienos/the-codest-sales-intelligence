"""Pilot board (build 4): register a pilot before it starts, read its weekly rows and gate, record the verdict, and label replies.

Anyone who runs campaigns (draft.create) registers and edits pilots; a change after the start date needs a reason and is kept with the
pilot and in the audit log. Only a manager (forecast.manage) records the verdict. Counts are team-wide; the names of pool people and of
people who replied are shown only for accounts the reader may see."""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from pydantic import BaseModel, Field

from .. import approvals as appr, pilots as P
from ..access import Principal, org_scope_sql
from ..audit import audit
from ..buyer.plays import catalogue
from ..campaign_results import INTERESTED, REPLIED
from ..db import q1, qa
from .auth import require
from .profiles import _uuid, _visible_org, _visible_person

REGISTRATION = ("name", "hypothesis", "play_id", "channel", "lemlist_campaign_ids", "pool_org_ids", "pool_note", "gate_type", "gate",
                "stop_rule", "starts_on")


class PilotIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    hypothesis: str = Field(min_length=1, max_length=2000)
    play_id: str | None = Field(default=None, max_length=12)
    channel: Literal["email", "linkedin", "phone", "mixed"] = "email"
    lemlist_campaign_ids: list[str] = Field(default_factory=list, max_length=20)
    pool_org_ids: list[str] = Field(default_factory=list, max_length=500)
    person_ids: list[str] = Field(default_factory=list, max_length=500)
    pool_note: str | None = Field(default=None, max_length=1000)
    gate_type: Literal["rates", "meetings"] = "rates"
    gate: dict[str, Any] = Field(default_factory=dict)
    stop_rule: str | None = Field(default=None, max_length=1000)
    starts_on: date
    reason: str | None = Field(default=None, max_length=500)       # required for a change after the start


class VerdictIn(BaseModel):
    verdict: Literal["graduate", "rewrite", "drop"] | None
    note: str | None = Field(default=None, max_length=2000)


class ReplyNoteIn(BaseModel):
    justification: str = Field(min_length=1, max_length=500)


class SpamIn(BaseModel):
    count: int = Field(ge=0, le=1000)


class LabelIn(BaseModel):
    label: Literal["interested", "not_now", "no", "wrong_person", "out_of_office", "unsure"] | None
    revive_on: date | None = None


def _status(p: dict[str, Any], today: date) -> str:
    return "decided" if p["verdict"] else "planned" if p["starts_on"] > today else "running"


def _clean(conn, p: Principal, body: PilotIn) -> dict[str, Any]:
    if body.play_id and body.play_id not in {x["id"] for x in catalogue()}:
        raise HTTPException(422, "Unknown play.")
    orgs = sorted({str(_visible_org(conn, p, o)["id"]) for o in body.pool_org_ids})
    people = sorted({str(_visible_person(conn, p, x)["id"]) for x in body.person_ids})
    camps = sorted({c.strip() for c in body.lemlist_campaign_ids if c.strip()})
    if not (camps or orgs or people):
        raise HTTPException(422, "Name the pool: a lemlist campaign, accounts or people.")
    try:
        gate = P.gate_of(body.gate_type, body.gate)
    except (TypeError, ValueError):
        raise HTTPException(422, "A gate threshold is not a number.") from None
    return {"name": body.name.strip(), "hypothesis": body.hypothesis.strip(), "play_id": body.play_id, "channel": body.channel,
            "lemlist_campaign_ids": camps, "pool_org_ids": orgs, "person_ids": people, "pool_note": (body.pool_note or "").strip() or None,
            "gate_type": body.gate_type, "gate": gate, "stop_rule": (body.stop_rule or "").strip() or None, "starts_on": body.starts_on}


def _registration(conn, pid: str) -> dict[str, Any]:
    r = q1(conn, "SELECT * FROM pilots WHERE id=%s", (pid,))
    if not r:
        raise HTTPException(404, "not found")
    out = {k: r[k] for k in REGISTRATION}
    out["starts_on"] = r["starts_on"].isoformat()
    out["pool_org_ids"] = [str(x) for x in r["pool_org_ids"]]
    out["person_ids"] = sorted(x["person_id"] for x in qa(conn, "SELECT person_id::text FROM pilot_people WHERE pilot_id=%s", (pid,)))
    return out


def _named(conn, p: Principal, person_ids: list[str]) -> list[dict[str, Any]]:
    """People the reader may see, with their company (others are counted, not named)."""
    if not person_ids:
        return []
    where, params = org_scope_sql(p, "e.organization_id")
    return qa(conn, f"""
        SELECT DISTINCT ON (pe.id) pe.id::text AS id, pe.full_name AS name, e.title, o.id::text AS org_id, o.display_name AS company
        FROM people pe JOIN employment e ON e.person_id = pe.id AND e.valid_to IS NULL JOIN organizations o ON o.id = e.organization_id
        WHERE pe.id = ANY(%s::uuid[]) AND pe.erased_at IS NULL AND ({where}) ORDER BY pe.id, e.observed_at DESC NULLS LAST""",   # noqa: S608
              [person_ids, *params])


def _hidden(conn, p: Principal, reg: dict[str, Any]) -> tuple[set[str], set[str]]:
    """Pool accounts and people already on the pilot that this reader may not see."""
    where, params = org_scope_sql(p, "o.id")
    seen = {x["id"] for x in qa(conn, f"SELECT o.id::text AS id FROM organizations o WHERE o.id = ANY(%s::uuid[]) AND ({where})",   # noqa: S608
                                 [reg["pool_org_ids"], *params])}
    seen_people = {x["id"] for x in _named(conn, p, reg["person_ids"])}
    return set(reg["pool_org_ids"]) - seen, set(reg["person_ids"]) - seen_people


def _summary(conn, r: dict[str, Any], now: datetime) -> dict[str, Any]:
    f = P.figures(conn, r, now)
    g = P.check(r, f, now)
    f.pop("contacted_at", None)
    return {"id": str(r["id"]), "name": r["name"], "play_id": r["play_id"], "channel": r["channel"], "gate_type": r["gate_type"],
            "starts_on": r["starts_on"].isoformat(), "status": _status(r, now.date()), "verdict": r["verdict"], "figures": f, "gate": g}


def register(app: FastAPI) -> None:
    def tx(request: Request):
        return request.app.state.db.tx()

    @app.get("/api/pilots")
    def list_pilots(request: Request, p: Principal = Depends(require("draft.create"))):
        now = datetime.now(timezone.utc)
        with tx(request) as conn:
            rows = qa(conn, "SELECT * FROM pilots ORDER BY (verdict IS NOT NULL), starts_on DESC, created_at DESC LIMIT 100")
            return {"items": [_summary(conn, r, now) for r in rows], "can_decide": p.can("forecast.manage")}

    @app.get("/api/pilots/options")
    def pilot_options(request: Request, p: Principal = Depends(require("draft.create"))):
        with tx(request) as conn:
            camps = qa(conn, """
                SELECT campaign_id AS id, max(coalesce(campaign_name, campaign_id)) AS name, max(happened_at) AS last_activity,
                       count(DISTINCT lower(email)) FILTER (WHERE type='emailsSent') AS leads
                FROM lemlist_activities WHERE campaign_id IS NOT NULL AND happened_at > now() - interval '365 days'
                GROUP BY campaign_id ORDER BY max(happened_at) DESC LIMIT 200""")
        return {"plays": [{"id": x["id"], "name": x["name"]} for x in catalogue()], "campaigns": camps, "gate_defaults": P.DEFAULT_GATE,
                "channels": list(P.CHANNELS)}

    @app.get("/api/pilots/pool-search")
    def pool_search(request: Request, q: str = Query("", max_length=80), p: Principal = Depends(require("draft.create"))):
        term = q.strip()
        if len(term) < 2:
            return {"accounts": [], "people": []}
        like = f"%{term}%"
        with tx(request) as conn:
            where, params = org_scope_sql(p, "o.id")
            accounts = qa(conn, f"SELECT o.id::text AS id, o.display_name AS name, o.country_code AS country FROM organizations o "   # noqa: S608
                                f"WHERE o.display_name ILIKE %s AND ({where}) ORDER BY o.in_master_list DESC, o.display_name LIMIT 10", [like, *params])
            if not p.can("contacts.read"):
                return {"accounts": accounts, "people": []}
            where2, params2 = org_scope_sql(p, "e.organization_id")
            people = qa(conn, f"""
                SELECT DISTINCT ON (pe.id) pe.id::text AS id, pe.full_name AS name, e.title, o.display_name AS company
                FROM people pe JOIN employment e ON e.person_id = pe.id AND e.valid_to IS NULL JOIN organizations o ON o.id = e.organization_id
                WHERE pe.erased_at IS NULL AND NOT pe.suppressed AND pe.full_name ILIKE %s AND ({where2})
                ORDER BY pe.id LIMIT 10""", [like, *params2])       # noqa: S608
        return {"accounts": accounts, "people": people}

    @app.post("/api/pilots")
    def create_pilot(body: PilotIn, request: Request, p: Principal = Depends(require("draft.create"))):
        with tx(request) as conn:
            v = _clean(conn, p, body)
            r = q1(conn, """
                INSERT INTO pilots(name, hypothesis, play_id, channel, lemlist_campaign_ids, pool_org_ids, pool_note, gate_type, gate, stop_rule,
                                   starts_on, created_by)
                VALUES (%(name)s, %(hypothesis)s, %(play_id)s, %(channel)s, %(lemlist_campaign_ids)s, %(pool_org_ids)s::uuid[], %(pool_note)s,
                        %(gate_type)s, %(gate)s::jsonb, %(stop_rule)s, %(starts_on)s, %(by)s) RETURNING id""",
                   {**v, "gate": json.dumps(v["gate"]), "by": p.email})
            for x in v["person_ids"]:
                conn.execute("INSERT INTO pilot_people(pilot_id, person_id, added_by) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING", (r["id"], x, p.email))
            audit(conn, actor=p.email, operation="pilot_registered", record_type="pilot", record_id=str(r["id"]),
                  detail={"name": v["name"], "starts_on": v["starts_on"].isoformat(), "gate_type": v["gate_type"]})
            return {"id": str(r["id"])}

    @app.get("/api/pilots/{pid}")
    def get_pilot(pid: str, request: Request, p: Principal = Depends(require("draft.create"))):
        pid = _uuid(pid)
        now = datetime.now(timezone.utc)
        with tx(request) as conn:
            r = q1(conn, "SELECT * FROM pilots WHERE id=%s", (pid,))
            if not r:
                raise HTTPException(404, "not found")
            live = P.figures(conn, r, now)
            gate = P.check(r, live, now)
            live.pop("contacted_at", None)
            weeks = qa(conn, "SELECT week_of, figures, gate, taken_at FROM pilot_weeks WHERE pilot_id=%s ORDER BY week_of", (pid,))
            people = [x["person_id"] for x in qa(conn, "SELECT person_id::text FROM pilot_people WHERE pilot_id=%s", (pid,))]
            named = _named(conn, p, people)
            where, params = org_scope_sql(p, "o.id")
            orgs = qa(conn, f"SELECT o.id::text AS id, o.display_name AS name FROM organizations o WHERE o.id = ANY(%s::uuid[]) AND ({where}) "   # noqa: S608
                            "ORDER BY o.display_name", [list(r["pool_org_ids"]), *params])
            replies = _replies(conn, p, r, now) if p.can("contacts.read") else []
            changes = qa(conn, "SELECT changed_by, changed_at, reason, before, after FROM pilot_changes WHERE pilot_id=%s ORDER BY changed_at", (pid,))
            play = next((x for x in catalogue() if x["id"] == r["play_id"]), None)
            pool_size = len(P.pool_people(conn, r))
            named_camps = {x["id"]: x["name"] for x in qa(conn, """
                SELECT campaign_id AS id, max(coalesce(campaign_name, campaign_id)) AS name FROM lemlist_activities
                WHERE campaign_id = ANY(%s) GROUP BY campaign_id""", (list(r["lemlist_campaign_ids"]),))}
            registration = _registration(conn, pid)
        today = now.date()
        return {"id": str(r["id"]), "name": r["name"], "hypothesis": r["hypothesis"], "play": {"id": play["id"], "name": play["name"]} if play else None,
                "channel": r["channel"], "lemlist_campaign_ids": list(r["lemlist_campaign_ids"]), "pool_note": r["pool_note"],
                "campaigns": [{"id": c, "name": named_camps.get(c, c)} for c in r["lemlist_campaign_ids"]],
                "pool": {"accounts": orgs, "accounts_total": len(r["pool_org_ids"]), "people": named, "people_total": len(people), "size": pool_size},
                "gate_type": r["gate_type"], "stop_rule": r["stop_rule"], "starts_on": r["starts_on"].isoformat(), "status": _status(r, today),
                "locked": r["starts_on"] <= today, "spam_complaints": r["spam_complaints"],
                "verdict": {"value": r["verdict"], "label": P.VERDICTS.get(r["verdict"] or ""), "note": r["verdict_note"], "by": r["verdict_by"],
                            "at": r["verdict_at"]} if r["verdict"] else None,
                "created_by": r["created_by"], "created_at": r["created_at"], "live": live, "gate": gate,
                "weeks": [{"week_of": w["week_of"].isoformat(), "figures": w["figures"], "gate": w["gate"], "taken_at": w["taken_at"]} for w in weeks],
                "replies": replies, "changes": changes, "registration": registration,
                "can": {"edit": True, "decide": p.can("forecast.manage")}}

    @app.put("/api/pilots/{pid}")
    def edit_pilot(pid: str, body: PilotIn, request: Request, p: Principal = Depends(require("draft.create"))):
        pid = _uuid(pid)
        with tx(request) as conn:
            r = q1(conn, "SELECT * FROM pilots WHERE id=%s FOR UPDATE", (pid,))
            if not r:
                raise HTTPException(404, "not found")
            if r["verdict"]:
                raise HTTPException(409, "A decided pilot is not changed. Register a new round instead.")
            before = _registration(conn, pid)
            v = _clean(conn, p, body)
            hid_orgs, hid_people = _hidden(conn, p, before)      # what the editor cannot see stays in the pool: they could not have removed it
            v["pool_org_ids"] = sorted(set(v["pool_org_ids"]) | hid_orgs)
            v["person_ids"] = sorted(set(v["person_ids"]) | hid_people)
            locked = r["starts_on"] <= datetime.now(timezone.utc).date()
            if locked and not (body.reason or "").strip():
                raise HTTPException(422, "The pilot has started: say why it changes. The change is kept with the pilot.")
            conn.execute("""
                UPDATE pilots SET name=%(name)s, hypothesis=%(hypothesis)s, play_id=%(play_id)s, channel=%(channel)s,
                       lemlist_campaign_ids=%(lemlist_campaign_ids)s, pool_org_ids=%(pool_org_ids)s::uuid[], pool_note=%(pool_note)s,
                       gate_type=%(gate_type)s, gate=%(gate)s::jsonb, stop_rule=%(stop_rule)s, starts_on=%(starts_on)s, updated_at=now()
                WHERE id=%(id)s""", {**v, "gate": json.dumps(v["gate"]), "id": pid})
            conn.execute("DELETE FROM pilot_people WHERE pilot_id=%s AND NOT (person_id = ANY(%s::uuid[]))", (pid, v["person_ids"]))
            for x in v["person_ids"]:
                conn.execute("INSERT INTO pilot_people(pilot_id, person_id, added_by) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING", (pid, x, p.email))
            after = _registration(conn, pid)
            changed = {k: {"from": before[k], "to": after[k]} for k in after if before.get(k) != after[k]}
            if changed and locked:
                conn.execute("INSERT INTO pilot_changes(pilot_id, changed_by, reason, before, after) VALUES (%s,%s,%s,%s::jsonb,%s::jsonb)",
                             (pid, p.email, body.reason.strip(), json.dumps({k: c["from"] for k, c in changed.items()}, default=str),
                              json.dumps({k: c["to"] for k, c in changed.items()}, default=str)))
            if changed:
                audit(conn, actor=p.email, operation="pilot_changed_after_start" if locked else "pilot_changed", record_type="pilot", record_id=pid,
                      detail={"fields": sorted(changed), **({"reason": body.reason.strip()} if locked else {})})
            return {"changed": sorted(changed), "locked": locked}

    @app.put("/api/pilots/{pid}/verdict")
    def set_verdict(pid: str, body: VerdictIn, request: Request, p: Principal = Depends(require("forecast.manage"))):
        pid = _uuid(pid)
        with tx(request) as conn:
            r = q1(conn, "SELECT starts_on, verdict FROM pilots WHERE id=%s FOR UPDATE", (pid,))
            if not r:
                raise HTTPException(404, "not found")
            if body.verdict and r["starts_on"] > datetime.now(timezone.utc).date():
                raise HTTPException(409, "The pilot has not started yet.")
            if body.verdict and not (body.note or "").strip():
                raise HTTPException(422, "Say what the verdict rests on.")
            conn.execute("UPDATE pilots SET verdict=%s, verdict_note=%s, verdict_by=%s, verdict_at=%s, updated_at=now() WHERE id=%s",
                         (body.verdict, (body.note or "").strip() or None if body.verdict else None, p.email if body.verdict else None,
                          datetime.now(timezone.utc) if body.verdict else None, pid))
            audit(conn, actor=p.email, operation="pilot_verdict", record_type="pilot", record_id=pid,
                  detail={"from": r["verdict"], "to": body.verdict, "note": (body.note or "")[:400]})
            return {"verdict": body.verdict}

    @app.put("/api/pilots/{pid}/spam")
    def set_spam(pid: str, body: SpamIn, request: Request, p: Principal = Depends(require("draft.create"))):
        pid = _uuid(pid)
        with tx(request) as conn:
            r = q1(conn, "SELECT spam_complaints FROM pilots WHERE id=%s FOR UPDATE", (pid,))
            if not r:
                raise HTTPException(404, "not found")
            conn.execute("UPDATE pilots SET spam_complaints=%s, updated_at=now() WHERE id=%s", (body.count, pid))
            audit(conn, actor=p.email, operation="pilot_spam_recorded", record_type="pilot", record_id=pid, detail={"from": r["spam_complaints"], "to": body.count})
            return {"spam_complaints": body.count}

    @app.put("/api/replies/{activity_id}/label")
    def label_reply(activity_id: str, body: LabelIn, request: Request, p: Principal = Depends(require("draft.create"))):
        if not p.can("contacts.read"):
            raise HTTPException(403, "forbidden")
        with tx(request) as conn:
            a = q1(conn, "SELECT id, person_id::text AS pid, type, body_text FROM lemlist_activities WHERE id=%s", (activity_id[:200],))
            if not a:
                raise HTTPException(404, "not found")
            if a["pid"]:
                _visible_person(conn, p, a["pid"])
            before = q1(conn, "SELECT label, source FROM reply_labels WHERE activity_id=%s", (a["id"],))
            revive = None
            if body.label == "not_now":       # the date given, else the one the reply names, else 90 days on (build 8)
                from ..reply_sorter import revive_date
                revive = body.revive_on or revive_date(a["body_text"] or "", datetime.now(timezone.utc).date())
            if body.label is None:
                conn.execute("DELETE FROM reply_labels WHERE activity_id=%s", (a["id"],))
            else:
                conn.execute("""
                    INSERT INTO reply_labels(activity_id, person_id, label, source, set_by, set_at, revive_on, note) VALUES (%s,%s,%s,'person',%s,now(),%s,NULL)
                    ON CONFLICT (activity_id) DO UPDATE SET label=excluded.label, source='person', set_by=excluded.set_by, set_at=now(),
                        revive_on=excluded.revive_on, note=NULL""", (a["id"], a["pid"], body.label, p.email, revive))
            audit(conn, actor=p.email, operation="reply_labelled", record_type="lemlist_activity", record_id=a["id"],
                  detail={"from": (before or {}).get("label"), "to": body.label, "from_source": (before or {}).get("source")})
            return {"label": body.label, "revive_on": revive}

    @app.post("/api/replies/{activity_id}/pipedrive-note")
    def reply_note(activity_id: str, body: ReplyNoteIn, request: Request, p: Principal = Depends(require("crm.propose"))):
        """A note on the company in Pipedrive with the reply, its label and its words: proposed, and written only once approved (Decision 10)."""
        from ..outbound.replies import _ACT_COLS, words
        from ..reply_sorter import TYPES, labels_for, note_text
        if not p.can("contacts.read"):
            raise HTTPException(403, "forbidden")
        settings = request.app.state.settings
        with tx(request) as conn:
            a = q1(conn, f"SELECT {_ACT_COLS}, pe.full_name FROM lemlist_activities la JOIN people pe ON pe.id = la.person_id "     # noqa: S608
                         "WHERE la.id = %s AND la.type = ANY(%s)", (activity_id[:200], list(TYPES)))
            if not a:
                raise HTTPException(404, "not found")
            v = _visible_person(conn, p, str(a["person_id"]))
            crm = q1(conn, "SELECT crm_id, owner_id FROM crm_organizations WHERE organization_id=%s AND link_status='linked'", (v["organization_id"],))
            if not crm:
                raise HTTPException(409, "This company is not linked to Pipedrive. Link it first.")
            if crm["owner_id"] and p.pipedrive_user_id != crm["owner_id"] and p.role != "sales_manager":
                raise HTTPException(403, "This account is owned by another seller: route it to the owner.")
            payload: dict[str, Any] = {"content": note_text({**a, "text": words(a)}, labels_for(conn, [a["id"]]).get(a["id"]), person=a["full_name"])}
            cp = q1(conn, "SELECT crm_id FROM crm_persons WHERE person_id=%s AND NOT suppressed ORDER BY synced_at DESC LIMIT 1", (a["person_id"],))
            if cp:
                payload["person_id"] = cp["crm_id"]
            try:
                r = appr.request(conn, kind="crm_write", target_system="pipedrive", target_id=str(crm["crm_id"]), operation="add_note", payload=payload,
                                 requested_by=p.email, justification=body.justification.strip(),
                                 idempotency_key=f"reply-note:{a['id']}:{appr.payload_hash(payload)[:16]}", ttl_hours=settings.approval_ttl_hours)
            except appr.ApprovalError as exc:
                raise HTTPException(409, str(exc)) from None
            return {"approval_id": str(r["id"]), "status": r["status"],
                    "diff": {"target": f"Pipedrive organisation {crm['crm_id']}", "operation": "add_note", "payload": payload}}


def _replies(conn, p: Principal, r: dict[str, Any], now: datetime) -> list[dict[str, Any]]:
    """Replies in the pilot (linked campaigns since the start), newest first, with any label, for people the reader may see."""
    camps = list(r["lemlist_campaign_ids"] or [])
    if not camps:
        return []
    where, params = org_scope_sql(p, "e.organization_id")
    return qa(conn, f"""
        SELECT * FROM (SELECT DISTINCT ON (a.id) a.id, a.type, a.happened_at, left(coalesce(a.body_text, ''), 280) AS text, pe.id::text AS person_id, pe.full_name AS name,
               o.display_name AS company, rl.label, rl.source AS label_source, rl.set_by AS label_by
        FROM lemlist_activities a JOIN people pe ON pe.id = a.person_id
        JOIN employment e ON e.person_id = pe.id AND e.valid_to IS NULL JOIN organizations o ON o.id = e.organization_id
        LEFT JOIN reply_labels rl ON rl.activity_id = a.id
        WHERE a.campaign_id = ANY(%s) AND a.type = ANY(%s) AND a.happened_at >= %s AND ({where})
        ORDER BY a.id) x ORDER BY happened_at DESC LIMIT 60""",            # noqa: S608
              [camps, list(REPLIED) + list(INTERESTED), datetime.combine(r["starts_on"], datetime.min.time(), tzinfo=timezone.utc), *params])
