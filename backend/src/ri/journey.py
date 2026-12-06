"""Journey stage per account, with the next move (build 11 of docs/plans/playbooks-into-the-platform-2026-12-05.md; LG 4, LG 6, LG 16, AI 3).

Five stages, each worked out from data we already hold, never stored:
  * Advocacy  - a client, or a past client, that a seller marked as speaking for us (a reference, an introduction or a case study);
  * Growth    - a client: marked as one, a deal in a won stage ("Active Delivery"), or a deal won in the last year;
  * Decision  - an open Pipedrive deal past the inbound stage (Webform MQL is still Interest), or marked "in talks";
  * Interest  - someone there engaged in the last year: replied to our outreach, wrote to us, met us (a calendar meeting or a Pipedrive
                meeting or call marked done), took our report or came to our event, or a deal in the inbound stage. Opens and clicks never count;
  * Awareness - a target account (in our ICP) with none of the above.
A company outside the ICP with none of the above has no stage. The first that holds wins, in the order above.

Each stage names the decks' next move: TOFU content and LinkedIn; MOFU nurture, counted toward 10 to 14 touches (v2 6.3; one-to-many counts:
a report download or a webinar); BOFU the offer email; then expansion and the ask for an introduction. A touch is a day on which we reached
someone there in the last 180 days: an email or LinkedIn step from lemlist, an email or meeting from a connected mailbox or calendar, a
Pipedrive email, call or meeting marked done, or a download or webinar of ours. An account on hold ("do not pursue") keeps its stage, and its
next move says so. The texts are fixed English strings; the page translates them."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

from .champions import WON_STAGES
from .db import Conn, qa
from .signals.engagement import asked_us_stages
from .target_market import target_sql

STAGES = ("awareness", "interest", "decision", "growth", "advocacy")
LABEL = {"awareness": "Awareness", "interest": "Interest", "decision": "Decision", "growth": "Growth", "advocacy": "Advocacy"}
FUNNEL = {"awareness": "TOFU", "interest": "MOFU", "decision": "BOFU", "growth": "Expansion", "advocacy": "Advocacy"}
NEXT = {
    "awareness": "Share something useful, such as the report or a post, and connect on LinkedIn. No offer yet.",
    "interest": "Keep nurturing: useful notes, LinkedIn and invitations. It usually takes 10 to 14 touches. Suggest a call when they reply.",
    "decision": "Send the offer email: the play's offer and its first paid step, in their words.",
    "growth": "Ask about the next piece of work, and who else in the group needs a team.",
    "advocacy": "Thank them, keep them close, and ask whom they would introduce us to. Check with them before naming them anywhere.",
}
ON_HOLD = "On hold: do not pursue."
ADVOCACY = {"reference": "Gives a reference", "intro": "Introduced us to someone", "case_study": "Agreed to a case study"}
TOUCHES = (10, 14)
TOUCH_DAYS = 180
ENGAGED_DAYS = 365
CLIENT_WON_DAYS = 365
REPLY_TYPES = ("emailsReplied", "linkedinReplied", "emailsInterested", "linkedinInterested", "interested")
SENT_TYPES = ("emailsSent", "linkedinSent", "linkedinInviteDone")
CRM_TOUCH = ("email", "call", "meeting")
CRM_MET = ("meeting", "call", "lunch")
_PARKING = re.compile(r"hold|passive|nurtur|park", re.I)          # parked deals are not a decision (as in committee.late_deals)


def _ids(org_ids: Iterable[str]) -> list[str]:
    return [str(i) for i in org_ids if i]


def facts(conn: Conn, org_ids: Iterable[str], now: datetime | None = None) -> dict[str, dict[str, Any]]:
    """What the stage is decided from, for each account: a few queries for the whole list."""
    ids = _ids(org_ids)
    if not ids:
        return {}
    now = now or datetime.now(timezone.utc)
    inbound = [s.strip().lower() for s in asked_us_stages()]
    base = {r["id"]: {**r, "won_stage": False, "won_recent": False, "open_deal": None, "inbound_deal": False, "engaged": set(), "touch_days": set()}
            for r in qa(conn, f"""SELECT o.id::text AS id, o.relationship, o.advocacy, o.advocacy_note, o.advocacy_set_by, o.advocacy_set_at, o.pursue_hold,
                                       {target_sql()} AS target FROM organizations o WHERE o.id = ANY(%s::uuid[])""", (ids,))}      # noqa: S608
    for d in qa(conn, """SELECT c.organization_id::text AS id, d.status, d.stage_name, d.won_time, d.title
                         FROM crm_deals d JOIN crm_organizations c ON c.crm_id = d.crm_org_id AND c.link_status = 'linked'
                         WHERE c.organization_id = ANY(%s::uuid[])""", (ids,)):
        b = base.get(d["id"])
        if not b:
            continue
        stage = (d["stage_name"] or "").strip()
        if d["status"] == "won" and d["won_time"] and d["won_time"] > now - timedelta(days=CLIENT_WON_DAYS):
            b["won_recent"] = True
        if d["status"] == "open" and stage in WON_STAGES:
            b["won_stage"] = True
        elif d["status"] == "open" and stage.lower() in inbound:
            b["inbound_deal"] = True
        elif d["status"] == "open" and not _PARKING.search(stage) and b["open_deal"] is None:
            b["open_deal"] = stage or None
    since = now - timedelta(days=ENGAGED_DAYS)
    people = """SELECT DISTINCT e.person_id, e.organization_id FROM employment e JOIN people p ON p.id = e.person_id AND p.erased_at IS NULL
                WHERE e.organization_id = ANY(%(ids)s::uuid[]) AND e.valid_to IS NULL"""
    engaged = qa(conn, f"""
        WITH ppl AS ({people})
        SELECT ppl.organization_id::text AS id, 'replied' AS how FROM lemlist_activities la JOIN ppl ON ppl.person_id = la.person_id
          WHERE la.type = ANY(%(reply)s) AND la.happened_at > %(since)s
        UNION SELECT coalesce(ci.organization_id, ppl.organization_id)::text, CASE WHEN ci.channel = 'meeting' THEN 'met' WHEN ci.channel = 'lemlist' THEN 'replied'
                                                                               ELSE 'wrote' END
          FROM contact_interactions ci LEFT JOIN ppl ON ppl.person_id = ci.person_id
          WHERE (ci.organization_id = ANY(%(ids)s::uuid[]) OR ppl.person_id IS NOT NULL) AND ci.occurred_at > %(since)s
            AND (ci.channel = 'meeting' OR ci.direction IN ('in', 'both'))
        UNION SELECT c.organization_id::text, 'met' FROM crm_activities a JOIN crm_organizations c ON c.crm_id = a.crm_org_id
          WHERE c.organization_id = ANY(%(ids)s::uuid[]) AND a.done AND a.type = ANY(%(met)s) AND coalesce(a.done_at, a.due_at) > %(since)s
        UNION SELECT s.organization_id::text, CASE s.rule_id WHEN 'REL-07' THEN 'wrote' WHEN 'REL-02' THEN 'replied' ELSE 'downloaded' END
          FROM signals s WHERE s.organization_id = ANY(%(ids)s::uuid[]) AND s.rule_id IN ('REL-01', 'REL-02', 'REL-07') AND s.status = 'active'""",   # noqa: S608
        {"ids": ids, "since": since, "reply": list(REPLY_TYPES), "met": list(CRM_MET)})
    for r in engaged:
        if r["id"] in base:
            base[r["id"]]["engaged"].add(r["how"])
    tsince = now - timedelta(days=TOUCH_DAYS)
    touches = qa(conn, f"""
        WITH ppl AS ({people})
        SELECT ppl.organization_id::text AS id, la.happened_at::date AS day FROM lemlist_activities la JOIN ppl ON ppl.person_id = la.person_id
          WHERE la.type = ANY(%(sent)s) AND la.happened_at > %(since)s AND la.happened_at <= %(now)s
        UNION SELECT coalesce(ci.organization_id, ppl.organization_id)::text, ci.occurred_at::date FROM contact_interactions ci LEFT JOIN ppl ON ppl.person_id = ci.person_id
          WHERE (ci.organization_id = ANY(%(ids)s::uuid[]) OR ppl.person_id IS NOT NULL) AND ci.occurred_at > %(since)s AND ci.occurred_at <= %(now)s
            AND (ci.direction IN ('out', 'both') OR ci.channel = 'meeting')
        UNION SELECT c.organization_id::text, coalesce(a.done_at, a.due_at)::date FROM crm_activities a JOIN crm_organizations c ON c.crm_id = a.crm_org_id
          WHERE c.organization_id = ANY(%(ids)s::uuid[]) AND a.done AND a.type = ANY(%(crm)s) AND coalesce(a.done_at, a.due_at) > %(since)s
            AND coalesce(a.done_at, a.due_at) <= %(now)s
        UNION SELECT e.subject_org_id::text, e.event_at::date FROM events e
          WHERE e.subject_org_id = ANY(%(ids)s::uuid[]) AND e.event_type = 'first_party_engagement' AND e.attrs->>'engagement' = 'downloaded'
            AND e.event_at > %(since)s AND e.event_at <= %(now)s""",          # noqa: S608
        {"ids": ids, "since": tsince, "now": now, "sent": list(SENT_TYPES), "crm": list(CRM_TOUCH)})
    for r in touches:
        if r["id"] in base and r["day"]:
            base[r["id"]]["touch_days"].add(r["day"])
    return base


def decide(f: dict[str, Any]) -> dict[str, Any]:
    """The stage and its reasons from one account's facts. Reasons are codes the page turns into sentences."""
    rel = f.get("relationship")
    client = rel == "client" or f["won_stage"] or f["won_recent"]
    reasons: list[dict[str, Any]] = []
    if f.get("advocacy") and (client or rel == "past_client"):
        stage = "advocacy"
        reasons.append({"code": f"advocacy_{f['advocacy']}"})
    elif client:
        stage = "growth"
        reasons.append({"code": "client_marked" if rel == "client" else "won_stage" if f["won_stage"] else "won_recent"})
    elif f["open_deal"] is not None or rel == "in_talks":
        stage = "decision"
        reasons.append({"code": "open_deal", "stage": f["open_deal"]} if f["open_deal"] is not None else {"code": "in_talks"})
    elif f["engaged"] or f["inbound_deal"]:
        stage = "interest"
        how = sorted(f["engaged"] | ({"wrote"} if f["inbound_deal"] else set()))
        reasons.append({"code": "engaged", "how": how})
    elif f.get("target"):
        stage = "awareness"
        reasons.append({"code": "in_icp_quiet"})
    else:
        return {"stage": None, "label": None, "reasons": [{"code": "outside_icp"}], "next": None, "touches": None, "advocacy": None}
    n = len(f["touch_days"])
    return {"stage": stage, "label": LABEL[stage], "funnel": FUNNEL[stage], "reasons": reasons,
            "next": ON_HOLD if f.get("pursue_hold") else NEXT[stage],
            "touches": {"count": n, "goal": list(TOUCHES), "days": TOUCH_DAYS} if stage in ("awareness", "interest") else None,
            "advocacy": {"kind": f["advocacy"], "label": ADVOCACY.get(f["advocacy"]), "note": f.get("advocacy_note"), "set_by": f.get("advocacy_set_by"),
                         "set_at": f.get("advocacy_set_at")} if f.get("advocacy") else None,
            "can_advocate": bool(client or rel == "past_client")}


def journey_for(conn: Conn, org_ids: Iterable[str], now: datetime | None = None) -> dict[str, dict[str, Any]]:
    """The journey of each account (lists call this with every row's id)."""
    return {oid: decide(f) for oid, f in facts(conn, org_ids, now).items()}
