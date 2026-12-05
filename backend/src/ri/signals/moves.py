"""A person we know who now works at a target account: a ``relationship_changed`` event, which rule REL-03 turns into a signal.

Why: REL-03 ("a known contact in a new role") was active but could never fire: it needs a ``relationship_changed`` event with
``contact_known_in_crm`` and ``new_org_in_icp``, and nothing produced one. A former champion who moves to a company we want to sell to is
one of the warmest openings there is.

Who counts as known: a person in the people database who is in Pipedrive (``crm_persons``) or with whom someone here has had an exchange
(``contact_interactions``: emails, Lemlist conversations, meetings). Erased people are never looked at.

What counts as a move, seen in the last ``LOOKBACK_DAYS``:
  * the person's newest employment record (``employment``, written by Pipedrive, the workbooks, Apollo or an Exa people search) is at a
    target account and an older record is at another company; or
  * an Exa people search found someone at a target account whose LinkedIn address is that of a known person whose newest employment is
    at another company (``people_candidates``).
The new company must be a target account (``target_market.target_sql``). One event per person and new company (the event key), so a
re-run adds nothing. The claim is structured: it names the record that showed the move and, where there is one, its page.

Exclusions the rule reads: ``contact_suppressed`` (the person asked not to be contacted) and ``new_role_no_delivery_influence`` (an
intern, assistant or student title). The lane ``contact_moves`` runs it hourly.

A past champion (``ri.champions``) is marked ``former_champion`` with the client they championed us at and the colleague who knew them;
Today puts that signal first in its tier and suggests a personal note from that colleague.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

from ..db import Conn, q1, qa
from ..target_market import target_sql

EVENT_TYPE = "relationship_changed"
LOOKBACK_DAYS = 90
LIMIT = 200
NO_INFLUENCE = re.compile(r"\b(intern|internship|trainee|apprentice|student|working student|werkstudent|praktikant\w*|assistant to)\b", re.I)

_KNOWN = """(EXISTS (SELECT 1 FROM crm_persons cp WHERE cp.person_id=p.id)
             OR EXISTS (SELECT 1 FROM contact_interactions ci WHERE ci.person_id=p.id))"""


def moves(conn: Conn, now: datetime, limit: int = LIMIT) -> list[dict[str, Any]]:
    """Known people seen at a new target account in the last LOOKBACK_DAYS, newest first, with where they were before."""
    since = now - timedelta(days=LOOKBACK_DAYS)
    from_records = qa(conn, f"""
        SELECT p.id AS person_id, p.full_name, p.suppressed, e.organization_id AS new_org, e.title, e.observed_at, e.evidence_url,
               prev.organization_id AS old_org, 'employment' AS basis
        FROM employment e JOIN people p ON p.id=e.person_id AND p.erased_at IS NULL
        JOIN organizations o ON o.id=e.organization_id
        JOIN LATERAL (SELECT e2.organization_id FROM employment e2 WHERE e2.person_id=e.person_id AND e2.organization_id<>e.organization_id
                      AND e2.observed_at < e.observed_at ORDER BY e2.observed_at DESC LIMIT 1) prev ON true
        WHERE e.observed_at > %(since)s AND e.valid_to IS NULL AND {_KNOWN} AND {target_sql('o')}
          AND NOT EXISTS (SELECT 1 FROM employment e3 WHERE e3.person_id=e.person_id AND e3.observed_at > e.observed_at)
        ORDER BY e.observed_at DESC LIMIT %(limit)s""", {"since": since, "limit": limit})      # noqa: S608 - fixed SQL fragments
    from_search = qa(conn, f"""
        SELECT p.id AS person_id, p.full_name, p.suppressed, pc.organization_id AS new_org, pc.title, pc.created_at AS observed_at,
               coalesce(pc.evidence_url, pc.linkedin_url) AS evidence_url, cur.organization_id AS old_org, 'people_search' AS basis
        FROM people_candidates pc
        JOIN people p ON lower(p.linkedin_url)=lower(pc.linkedin_url) AND p.erased_at IS NULL
        JOIN organizations o ON o.id=pc.organization_id
        JOIN LATERAL (SELECT e.organization_id FROM employment e WHERE e.person_id=p.id ORDER BY e.observed_at DESC LIMIT 1) cur ON true
        WHERE pc.linkedin_url IS NOT NULL AND pc.created_at > %(since)s AND cur.organization_id <> pc.organization_id
          AND {_KNOWN} AND {target_sql('o')}
        ORDER BY pc.created_at DESC LIMIT %(limit)s""", {"since": since, "limit": limit})      # noqa: S608
    seen: set[tuple[str, str]] = set()
    out = []
    for r in [*from_records, *from_search]:
        k = (str(r["person_id"]), str(r["new_org"]))
        if k not in seen:
            seen.add(k)
            out.append(r)
    return out


def _known_via(conn: Conn, person_id: str) -> list[str]:
    r = q1(conn, "SELECT EXISTS (SELECT 1 FROM crm_persons WHERE person_id=%s) AS crm, EXISTS (SELECT 1 FROM contact_interactions WHERE person_id=%s) AS talk",
           (person_id, person_id)) or {}
    return [x for x, ok in (("pipedrive", r.get("crm")), ("conversation", r.get("talk"))) if ok]


def emit_contact_moves(conn: Conn, now: datetime | None = None) -> dict[str, int]:
    """Record one relationship_changed event per move and judge it by the rules (REL-03). Returns how many moves were seen, new events made
    and signals made."""
    from ..champions import champion_of
    from ..events.store import add_claim, store_event
    from ..ingest.process import finish_event
    now = now or datetime.now(timezone.utc)
    out = {"moves_seen": 0, "moves_recorded": 0, "move_signals": 0}
    for m in moves(conn, now):
        out["moves_seen"] += 1
        pid, new_org, old_org = str(m["person_id"]), str(m["new_org"]), str(m["old_org"])
        if q1(conn, "SELECT 1 FROM events WHERE event_type=%s AND subject_org_id=%s AND attrs->>'person_id'=%s", (EVENT_TYPE, new_org, pid)):
            continue                                     # recorded on an earlier run
        names = {str(r["id"]): r["display_name"] for r in qa(conn, "SELECT id, display_name FROM organizations WHERE id = ANY(%s::uuid[])", ([new_org, old_org],))}
        title = (m["title"] or "").strip() or None
        where = f" as {title}" if title else ""
        champ = champion_of(conn, pid)               # a past champion (build 5): the client they championed us at, and who knew them
        if champ and champ["client"]:
            summary = f"{m['full_name']}, who championed our work at {champ['client']}, now works at {names.get(new_org)}{where}."
        else:
            summary = f"{m['full_name']}, known to us from {names.get(old_org) or 'another company'}, now works at {names.get(new_org)}{where}."
        attrs = {"change": "contact_new_role", "contact_known_in_crm": True, "new_org_in_icp": True, "contact_suppressed": bool(m["suppressed"]),
                 "new_role_no_delivery_influence": bool(title and NO_INFLUENCE.search(title)), "person_id": pid, "previous_org_id": old_org,
                 "new_title": title, "known_via": _known_via(conn, pid), "basis": m["basis"], "evidence_url": m["evidence_url"], "source_tier": "internal",
                 "former_champion": bool(champ), **({"champion_client": champ["client"], "champion_client_id": champ["client_id"],
                                                      "champion_owner": champ["owner"], "champion_owner_email": champ["owner_email"]} if champ else {})}
        claim = add_claim(conn, subject=m["full_name"], predicate="works_at", obj={"organization_id": new_org, "title": title, "previous_organization_id": old_org,
                                                                                   "basis": m["basis"], "evidence_url": m["evidence_url"]},
                          doc_id=None, anchor=summary[:600], valid_from=m["observed_at"])
        eid, created = store_event(conn, event_type=EVENT_TYPE, subject_name=names.get(new_org), subject_org_id=new_org, summary=summary, attrs=attrs,
                                   key_parts=(pid, new_org, "contact_new_role"), event_at=m["observed_at"], pub_at=m["observed_at"], claim_ids=[claim],
                                   document_ids=[], origin_group=f"contact_move:{pid}:{new_org}",
                                   other_entities=[{"name": names.get(old_org), "role": "previous_employer", "org_id": old_org}])
        if not created:
            continue
        out["moves_recorded"] += 1
        out["move_signals"] += len(finish_event(conn, eid, now=now)["signals"])
    return out
