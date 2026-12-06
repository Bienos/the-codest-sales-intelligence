"""The buying committee of one account: who we know in each of the five parts of the decision, who of them has actually engaged, what is
missing, and whether a seller has put the account on hold (build 2 of docs/plans/playbooks-into-the-platform-2026-12-05.md).

Lanes: C champion (owns the problem), E economic buyer (holds the budget), G gatekeeper (procurement, legal, vendor risk), V validator
(security, compliance, risk), I influencer (engineers, architects, team leads). Each person's letter is the one every page uses
(api/profiles.committee_letter): set by hand on the person's page, else the lead list's committee role, else the job title. People who asked
not to be contacted are counted but not placed.

Engaged means the person answered: a reply or an "interested" in lemlist or an account sequence, an email they wrote to us or a meeting
from a connected mailbox or calendar (contact_interactions), or a meeting or call logged as done against them in Pipedrive. Opens and
clicks are not engagement.

Warnings, each with a one-line reason:
  * Do not pursue: a seller's hold (a subsidiary that cannot buy on its own, or a conflict with a client). It also makes the account tier 4.
  * No champion yet: nobody we know owns the problem.
  * Procurement is the only contact: everyone we are talking to (or, before anyone has answered, everyone we know) is a gatekeeper.
  * Single-threaded: exactly one person has engaged.
  * Fewer than 3 engaged contacts while an open deal is at Proposal or later (from Pipedrive's stage order; parking stages do not count).
"""
from __future__ import annotations

import re
from typing import Any

from .db import Conn, q1, qa
from .icp import COMMITTEE, LETTERS
from .tiers import HOLD_TEXT as HOLDS

LANE_HINT = {
    "C": "Owns the problem and brings us in",
    "E": "Holds the budget and signs",
    "G": "Runs the supplier route: procurement, legal, vendor risk",
    "V": "Checks us: security, compliance, risk",
    "I": "Engineers, architects and team leads who shape the choice",
}
MIN_ENGAGED_LATE = 3
_LATE_NAME = re.compile(r"proposal|shortlist|commercial|\bnda\b|negotiat|contract", re.I)
_PARKING = re.compile(r"hold|passive|nurtur|park", re.I)
REPLY_TYPES = ("emailsReplied", "linkedinReplied", "emailsInterested", "interested")
CRM_MET_TYPES = ("meeting", "call", "lunch")


def engagement(conn: Conn, person_ids: list[str]) -> dict[str, list[str]]:
    """For each person, how they engaged: replied, wrote, met, met_in_pipedrive (empty when they have not)."""
    if not person_ids:
        return {}
    rows = qa(conn, """
        SELECT p.id::text AS id,
               (EXISTS (SELECT 1 FROM lemlist_activities la WHERE la.person_id=p.id AND la.type = ANY(%(reply)s))
                OR EXISTS (SELECT 1 FROM outbound_enrolments oe WHERE oe.person_id=p.id AND oe.status IN ('replied','interested'))
                OR EXISTS (SELECT 1 FROM contact_interactions ci WHERE ci.person_id=p.id AND ci.channel='lemlist' AND ci.direction IN ('in','both'))) AS replied,
               EXISTS (SELECT 1 FROM contact_interactions ci WHERE ci.person_id=p.id AND ci.channel='email' AND ci.direction IN ('in','both')) AS wrote,
               EXISTS (SELECT 1 FROM contact_interactions ci WHERE ci.person_id=p.id AND ci.channel='meeting') AS met,
               EXISTS (SELECT 1 FROM crm_persons cp JOIN crm_activities a ON a.crm_person_id=cp.crm_id
                       WHERE cp.person_id=p.id AND a.done AND a.type = ANY(%(crm)s)) AS met_in_pipedrive
        FROM people p WHERE p.id = ANY(%(ids)s::uuid[])""", {"ids": person_ids, "reply": list(REPLY_TYPES), "crm": list(CRM_MET_TYPES)})
    return {r["id"]: [k for k in ("replied", "wrote", "met", "met_in_pipedrive") if r[k]] for r in rows}


def late_deals(conn: Conn, oid: str) -> list[dict[str, Any]]:
    """Open Pipedrive deals of the account at Proposal or later: by the pipeline's stage order where the pipeline has a proposal stage,
    else by the stage's name. Parking stages (on hold, passive, nurturing) are not late."""
    rows = qa(conn, """
        SELECT d.crm_id, d.title, d.stage_name, s.order_nr,
               (SELECT min(s2.order_nr) FROM crm_stages s2 WHERE s2.pipeline_id = d.pipeline_id AND s2.name ~* 'proposal|shortlist') AS proposal_order
        FROM crm_deals d JOIN crm_organizations c ON c.crm_id = d.crm_org_id LEFT JOIN crm_stages s ON s.crm_id = d.stage_id
        WHERE c.organization_id = %s AND d.status = 'open'""", (oid,))
    out = []
    for r in rows:
        name = r["stage_name"] or ""
        if _PARKING.search(name):
            continue
        late = (r["order_nr"] >= r["proposal_order"]) if (r["order_nr"] is not None and r["proposal_order"] is not None) else bool(_LATE_NAME.search(name))
        if late:
            out.append({"crm_id": r["crm_id"], "title": r["title"], "stage": name})
    return out


def hold_of(conn: Conn, oid: str) -> dict[str, Any] | None:
    o = q1(conn, "SELECT o.pursue_hold, o.pursue_hold_reason, o.pursue_hold_set_by, o.pursue_hold_set_at, o.pursue_hold_parent_id::text AS parent_id, "
                 "p.display_name AS parent_name FROM organizations o LEFT JOIN organizations p ON p.id = o.pursue_hold_parent_id WHERE o.id = %s", (oid,))
    if not o or not o["pursue_hold"]:
        return None
    return {"kind": o["pursue_hold"], "label": HOLDS.get(o["pursue_hold"], o["pursue_hold"]), "reason": o["pursue_hold_reason"],
            "parent": {"id": o["parent_id"], "name": o["parent_name"]} if o["parent_id"] else None, "set_by": o["pursue_hold_set_by"], "set_at": o["pursue_hold_set_at"]}


def build(conn: Conn, oid: str, people: list[dict[str, Any]]) -> dict[str, Any]:
    """Lanes and warnings from the account's people (api/profiles.account_people, which carries each person's letter)."""
    live = [p for p in people if not p.get("suppressed")]
    how = engagement(conn, [p["id"] for p in live])
    lanes: dict[str, list[dict[str, Any]]] = {k: [] for k in LETTERS}
    unplaced: list[dict[str, Any]] = []
    everyone = []
    for p in live:
        x = {"id": p["id"], "name": p["name"], "title": p.get("title"), "photo_url": p.get("photo_url"), "has_email": p.get("has_email"),
             "role": p.get("icp_role"), "role_source": p.get("role_source"), "committee": p.get("committee"),
             "engaged": bool(how.get(p["id"])), "engaged_how": how.get(p["id"], [])}
        everyone.append(x)
        (lanes[x["role"]] if x["role"] in lanes else unplaced).append(x)
    for xs in (*lanes.values(), unplaced):
        xs.sort(key=lambda x: (not x["engaged"], (x["name"] or "").casefold()))
    engaged = [x for x in everyone if x["engaged"]]
    hold = hold_of(conn, oid)
    late = late_deals(conn, oid)
    warnings: list[dict[str, Any]] = []

    def warn(key: str, level: str, title: list[Any], *why: list[Any]) -> None:
        """Each text is sent twice: in English, and as [template, values...] parts the page translates (a value may be a name)."""
        warnings.append({"key": key, "level": level, "title": title[0].format(*title[1:]), "why": " ".join(w[0].format(*w[1:]) for w in why),
                         "t": title, "w": list(why)})

    if hold:
        reason = (hold["reason"] or "").strip()
        parts: list[list[Any]] = [["{}", reason if reason.endswith(".") else f"{reason}."]]
        if hold.get("parent") and hold["parent"].get("name"):
            parts.append(["{} is the company that can buy.", hold["parent"]["name"]])
        warn("do_not_pursue", "stop", ["Do not pursue: {}", hold["label"]], *parts)
    if not lanes["C"]:
        warn("no_champion", "warn", ["No champion yet"],
             ["Nobody we know here owns the problem. Find the person who does before going higher."] if live
             else ["We know nobody here yet. Start with the person who owns the problem."])
    talking = engaged or everyone
    if talking and all(x["role"] == "G" for x in talking):
        warn("procurement_only", "warn", ["Procurement is the only contact"],
             ["Procurement runs the route but does not choose the supplier. Find the problem owner first."])
    if len(engaged) == 1:
        warn("single_threaded", "warn", ["Single-threaded"],
             ["Only {} has answered us. If they move or go quiet, we lose the account.", engaged[0]["name"]])
    if late and len(engaged) < MIN_ENGAGED_LATE:
        d = late[0]
        warn("few_engaged", "warn", ["Fewer than {} engaged contacts", MIN_ENGAGED_LATE],
             ["“{}” is at {} with {} engaged. A deal this far needs three or more people with us.", d["title"], d["stage"], len(engaged)])
    return {"lanes": [{"key": k, "label": COMMITTEE[k], "hint": LANE_HINT[k], "people": lanes[k]} for k in LETTERS],
            "unplaced": unplaced, "known": len(live), "engaged": len(engaged), "not_to_contact": len(people) - len(live),
            "warnings": warnings, "hold": hold, "late_deals": late, "holds": HOLDS}
