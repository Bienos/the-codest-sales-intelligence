"""Past champions and where they work now (build 5: champion moved).

Who is a past champion:
  * the contact person on a won deal, or on a deal in a won stage ("Active Delivery");
  * someone met (a done Pipedrive activity) on such a deal;
  * someone the seller named as the champion in the deal's qualification ("Qualification: champion"), matched by full name to a person
    who has worked at the client;
  * a person in a ``buyer_roles`` row with the role champion;
  * anyone a seller marks. A seller can also say someone is not a champion, which wins over all of the above.
The client is the company of that deal (or the one the seller named); the colleague who knew them is the deal's owner.

The monthly re-check looks up each past champion's current employer, once a month at most, oldest check first. It ships switched off
(``RI_CHAMPION_RECHECK_ENABLED``), runs inside its own monthly credit cap (``RI_CHAMPION_RECHECK_MONTHLY_CAP``, 100) and is recorded in
Usage. Suppressed and erased people are never looked up. When the employer changed to a company we hold, a new employment row is written
with its evidence and the existing move detector (``signals/moves.py``, REL-03) does the rest. No LinkedIn scraping."""
from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any

from .db import Conn, q1, qa
from .target_market import target_sql

PROVIDER, KIND = "apollo", "champion_recheck"
RECHECK_DAYS = 30
BATCH = 100
WON_STAGES = ("Active Delivery",)
REASONS = {"deal_contact": "Contact on a won deal", "met_on_won_deal": "Met on a won deal", "qualification": "Named champion on a deal",
           "buyer_role": "Champion on an opportunity", "marked": "Marked by a seller"}

_WON = "(d.status = 'won' OR d.stage_name = ANY(%(won)s))"

POOL_SQL = f"""
    SELECT cp.person_id, co.organization_id AS client_id, 'deal_contact' AS reason, d.owner_id, coalesce(d.won_time, d.update_time) AS at
    FROM crm_deals d JOIN crm_persons cp ON cp.crm_id = d.person_crm_id JOIN crm_organizations co ON co.crm_id = d.crm_org_id
    WHERE {_WON} AND cp.person_id IS NOT NULL AND co.organization_id IS NOT NULL
    UNION ALL
    SELECT cp.person_id, co.organization_id, 'met_on_won_deal', d.owner_id, coalesce(a.done_at, a.due_at)
    FROM crm_activities a JOIN crm_deals d ON d.crm_id = a.crm_deal_id JOIN crm_persons cp ON cp.crm_id = a.crm_person_id
    JOIN crm_organizations co ON co.crm_id = d.crm_org_id
    WHERE {_WON} AND a.done AND cp.person_id IS NOT NULL AND co.organization_id IS NOT NULL
    UNION ALL
    SELECT pe.id, co.organization_id, 'qualification', d.owner_id, coalesce(d.won_time, d.update_time)
    FROM crm_deals d JOIN crm_organizations co ON co.crm_id = d.crm_org_id
    JOIN employment e ON e.organization_id = co.organization_id JOIN people pe ON pe.id = e.person_id
    WHERE {_WON} AND length(pe.full_name) >= 5 AND coalesce(d.qualification->>'champion', '') <> ''
      AND position(lower(pe.full_name) IN lower(d.qualification->>'champion')) > 0
    UNION ALL
    SELECT br.person_id, h.organization_id, 'buyer_role', NULL::bigint, br.current_role_verified_at
    FROM buyer_roles br JOIN opportunity_hypotheses h ON h.id = br.hypothesis_id
    WHERE br.role = 'champion' AND br.person_id IS NOT NULL
    UNION ALL
    SELECT pe.id, pe.champion_org_id, 'marked', NULL::bigint, pe.champion_set_at FROM people pe WHERE pe.champion_mark
"""


def pool(conn: Conn, person_ids: list[str] | None = None) -> dict[str, dict[str, Any]]:
    """Past champions, one entry per person: the client (the most recent), why they count, and the deal owner who knew them."""
    rows = qa(conn, f"""
        SELECT x.person_id::text AS person_id, x.client_id::text AS client_id, x.reason, x.owner_id, x.at
        FROM ({POOL_SQL}) x JOIN people pe ON pe.id = x.person_id
        WHERE pe.erased_at IS NULL AND pe.champion_mark IS DISTINCT FROM false AND (%(ids)s::uuid[] IS NULL OR x.person_id = ANY(%(ids)s::uuid[]))
        ORDER BY x.at DESC NULLS LAST""", {"won": list(WON_STAGES), "ids": person_ids})          # noqa: S608 - fixed SQL
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        c = out.setdefault(r["person_id"], {"person_id": r["person_id"], "client_id": r["client_id"], "reasons": [], "owner_id": r["owner_id"], "since": r["at"]})
        if r["reason"] not in c["reasons"]:
            c["reasons"].append(r["reason"])
        if c["owner_id"] is None and r["owner_id"] is not None and r["client_id"] == c["client_id"]:
            c["owner_id"] = r["owner_id"]
    for c in out.values():               # a seller's mark names the client they meant
        if "marked" in c["reasons"]:
            m = q1(conn, "SELECT champion_org_id::text AS org FROM people WHERE id=%s", (c["person_id"],))
            if m and m["org"]:
                c["client_id"] = m["org"]
    return out


def champion_of(conn: Conn, person_id: str) -> dict[str, Any] | None:
    """The client and the colleague who knew them, when the person is a past champion."""
    c = pool(conn, [person_id]).get(str(person_id))
    if not c:
        return None
    client = q1(conn, "SELECT display_name FROM organizations WHERE id=%s", (c["client_id"],)) if c["client_id"] else None
    owner = q1(conn, "SELECT display_name, email FROM users WHERE pipedrive_user_id=%s", (c["owner_id"],)) if c["owner_id"] else None
    if owner is None:                            # no deal owner: the seller who marked them
        owner = q1(conn, "SELECT u.display_name, u.email FROM people pe JOIN users u ON u.email = pe.champion_set_by WHERE pe.id=%s", (person_id,))
    return {"client_id": c["client_id"], "client": client["display_name"] if client else None, "reasons": c["reasons"],
            "owner": owner["display_name"] if owner else None, "owner_email": owner["email"] if owner else None}


def listing(conn: Conn, scope_sql: tuple[str, list[Any]] | None = None) -> list[dict[str, Any]]:
    """Every past champion with the client, where they work now, the last check and the colleague who knew them. ``scope_sql`` limits
    the names shown to people whose client or current company the reader may see (the others are left out)."""
    champs = pool(conn)
    if not champs:
        return []
    ids = list(champs)
    now_at = {r["person_id"]: r for r in qa(conn, f"""
        SELECT DISTINCT ON (pe.id) pe.id::text AS person_id, pe.full_name, pe.suppressed, pe.champion_checked_at, e.title, pe.champion_set_by,
               o.id::text AS org_id, o.display_name AS org_name, {target_sql('o')} AS is_target
        FROM people pe LEFT JOIN employment e ON e.person_id = pe.id AND e.valid_to IS NULL LEFT JOIN organizations o ON o.id = e.organization_id
        WHERE pe.id = ANY(%s::uuid[]) ORDER BY pe.id, e.observed_at DESC NULLS LAST""", (ids,))}     # noqa: S608
    last = {r["person_id"]: r for r in qa(conn, """
        SELECT DISTINCT ON (person_id) person_id::text AS person_id, checked_at, outcome, company_name, title FROM champion_checks
        WHERE person_id = ANY(%s::uuid[]) ORDER BY person_id, checked_at DESC""", (ids,))}
    clients = {r["id"]: r["name"] for r in qa(conn, "SELECT id::text AS id, display_name AS name FROM organizations WHERE id = ANY(%s::uuid[])",
                                               ([c["client_id"] for c in champs.values() if c["client_id"]],))}
    owners = {r["pid"]: r["name"] for r in qa(conn, "SELECT pipedrive_user_id AS pid, display_name AS name FROM users WHERE pipedrive_user_id = ANY(%s)",
                                               ([c["owner_id"] for c in champs.values() if c["owner_id"]],))}
    markers = {r["email"]: r["name"] for r in qa(conn, "SELECT email, display_name AS name FROM users WHERE email = ANY(%s)",
                                                 ([r["champion_set_by"] for r in now_at.values() if r.get("champion_set_by")],))}
    visible: set[str] | None = None
    if scope_sql is not None:
        where, params = scope_sql
        orgs = {c["client_id"] for c in champs.values() if c["client_id"]} | {r["org_id"] for r in now_at.values() if r["org_id"]}
        visible = {r["id"] for r in qa(conn, f"SELECT o.id::text AS id FROM organizations o WHERE o.id = ANY(%s::uuid[]) AND ({where})",   # noqa: S608
                                          [list(orgs), *params])}
    out = []
    for pid, c in champs.items():
        n = now_at.get(pid) or {}
        if visible is not None and c["client_id"] not in visible and n.get("org_id") not in visible:
            continue
        moved = bool(n.get("org_id") and c["client_id"] and n["org_id"] != c["client_id"])
        lc = last.get(pid)
        out.append({"person_id": pid, "name": n.get("full_name"), "suppressed": bool(n.get("suppressed")), "reasons": c["reasons"],
                    "client": {"id": c["client_id"], "name": clients.get(c["client_id"] or "")} if c["client_id"] else None,
                    "now": {"org_id": n.get("org_id"), "org": n.get("org_name"), "title": n.get("title"), "is_target": bool(n.get("is_target"))} if n.get("org_id") else None,
                    "status": "moved" if moved else "at_client" if n.get("org_id") else "unknown",
                    "checked_at": n.get("champion_checked_at"), "last_check": {k: lc[k] for k in ("checked_at", "outcome", "company_name", "title")} if lc else None,
                    # who knew them: the deal owner, else the seller who marked them
                    "owner": (owners.get(c["owner_id"]) if c["owner_id"] else None) or markers.get(n.get("champion_set_by") or ""), "since": c["since"]})
    out.sort(key=lambda x: ({"moved": 0, "unknown": 1, "at_client": 2}[x["status"]], not (x["now"] or {}).get("is_target"), (x["name"] or "").lower()))
    return out


def left_clients(conn: Conn, client_ids: list[str]) -> dict[str, list[dict[str, Any]]]:
    """Per client: past champions there who now work somewhere else (a risk on that client)."""
    want = set(client_ids)
    out: dict[str, list[dict[str, Any]]] = {}
    for c in listing(conn):
        cid = (c["client"] or {}).get("id")
        if cid in want and c["status"] == "moved":
            out.setdefault(cid, []).append({"person_id": c["person_id"], "name": c["name"], "now_at": (c["now"] or {}).get("org"), "title": (c["now"] or {}).get("title")})
    return out


# ------------------------------------------------------------------ the monthly re-check
Lookup = Callable[[dict[str, Any]], "dict[str, Any] | None"]


def apollo_lookup(api_key: str, *, timeout: float = 20.0) -> Lookup:
    """Apollo's people match: the person's current employer and title. 1 credit when it finds the person, 0 when it does not."""
    import httpx

    def look(p: dict[str, Any]) -> dict[str, Any] | None:
        body = {"name": p["full_name"], "reveal_personal_emails": False, "reveal_phone_number": False}
        if p.get("linkedin_url"):
            body["linkedin_url"] = p["linkedin_url"]
        if p.get("work_email"):
            body["email"] = p["work_email"]
        if p.get("domain"):
            body["domain"] = p["domain"]
        r = httpx.post("https://api.apollo.io/api/v1/people/match", json=body, headers={"x-api-key": api_key}, timeout=timeout)
        r.raise_for_status()
        person = (r.json() or {}).get("person") or None
        if not person:
            return None
        org = person.get("organization") or {}
        return {"company_name": org.get("name"), "company_domain": (org.get("primary_domain") or org.get("website_url") or "") or None,
                "title": person.get("title"), "linkedin_url": person.get("linkedin_url")}
    return look


def _domain(v: str | None) -> str | None:
    if not v:
        return None
    d = v.lower().strip().removeprefix("https://").removeprefix("http://").removeprefix("www.").split("/")[0]
    return d or None


def due(conn: Conn, now: datetime, limit: int = BATCH) -> list[dict[str, Any]]:
    """Past champions to look up now: not suppressed, not erased, not checked in the last RECHECK_DAYS, never checked first, then oldest."""
    ids = list(pool(conn))
    if not ids:
        return []
    rows = qa(conn, """
        SELECT DISTINCT ON (pe.id) pe.id::text AS id, pe.full_name, pe.linkedin_url, pe.work_email, pe.champion_checked_at,
               e.organization_id::text AS org_id, o.canonical_domain AS domain
        FROM people pe LEFT JOIN employment e ON e.person_id = pe.id AND e.valid_to IS NULL LEFT JOIN organizations o ON o.id = e.organization_id
        WHERE pe.id = ANY(%s::uuid[]) AND pe.erased_at IS NULL AND NOT pe.suppressed
          AND (pe.champion_checked_at IS NULL OR pe.champion_checked_at < %s)
        ORDER BY pe.id, e.observed_at DESC NULLS LAST""", (ids, now - timedelta(days=RECHECK_DAYS)))
    rows.sort(key=lambda r: (r["champion_checked_at"] is not None, r["champion_checked_at"] or now))
    return rows[:limit]


def recheck(conn: Conn, *, enabled: bool, cap: float, lookup: Lookup | None, now: datetime | None = None, limit: int = BATCH) -> dict[str, Any]:
    """Look up the past champions that are due, within the month's credit cap. Each look-up reserves one credit first and settles what it
    cost (0 when the person was not found); a denied reservation stops the run. Returns what happened."""
    from . import budget, usage
    from .audit import audit
    now = now or datetime.now(timezone.utc)
    if not enabled:
        return {"champion_recheck": "switched off"}
    if lookup is None:
        return {"champion_recheck": "no provider key"}
    period = usage.period_now()
    budget.set_cap(conn, PROVIDER, KIND, period, cap, "credits")
    out = {"checked": 0, "moved": 0, "same": 0, "not_found": 0, "failed": 0, "stopped_by_cap": False}
    for p in due(conn, now, limit):
        key = f"champion:{p['id']}:{now.date().isoformat()}"
        try:
            if not budget.reserve(conn, PROVIDER, KIND, period, 1, key=key, ref_type="person", ref_id=p["id"], purpose="past champion re-check"):
                continue                                         # already looked up today
        except budget.BudgetExceeded:
            out["stopped_by_cap"] = True
            break
        try:
            found = lookup(p)
        except Exception as exc:  # noqa: BLE001  (one failed look-up must not stop the others; nothing was charged)
            budget.release(conn, PROVIDER, KIND, period, 1, key=key)
            _record(conn, p, now, "failed", None, 0, {"error": type(exc).__name__})
            usage.record(conn, provider=PROVIDER, operation="champion_recheck", units=0, unit="credits", status="failed", detail={"error": type(exc).__name__})
            out["failed"] += 1
            continue
        credits = 1 if found else 0
        budget.settle(conn, PROVIDER, KIND, period, 1, credits, key=key)
        usage.record(conn, provider=PROVIDER, operation="champion_recheck", units=credits, unit="credits", cost_basis="estimated",
                     detail={"found": bool(found)})
        out["checked"] += 1
        if not found:
            _record(conn, p, now, "not_found", None, 0, {})
            out["not_found"] += 1
            continue
        dom = _domain(found.get("company_domain"))
        org = q1(conn, "SELECT id::text AS id FROM organizations WHERE canonical_domain=%s ORDER BY in_master_list DESC LIMIT 1", (dom,)) if dom else None
        if org and org["id"] == p["org_id"]:
            _record(conn, p, now, "same", found, credits, {}, org["id"])
            out["same"] += 1
            continue
        if not org:
            same_name = q1(conn, "SELECT 1 FROM organizations WHERE id=%s AND lower(display_name)=lower(%s)", (p["org_id"], found.get("company_name") or "")) if p["org_id"] else None
            _record(conn, p, now, "same" if same_name else "moved_elsewhere", found, credits, {})
            out["same" if same_name else "moved"] += 1
            continue
        # a new employer we hold: close the current record and write the new one with its evidence; the move detector does the rest
        conn.execute("UPDATE employment SET valid_to=%s WHERE person_id=%s AND valid_to IS NULL", (now.date(), p["id"]))
        conn.execute("INSERT INTO employment(person_id, organization_id, title, valid_from, verification_status, evidence_url, observed_at) "
                     "VALUES (%s,%s,%s,%s,'provider_reported',%s,%s)", (p["id"], org["id"], (found.get("title") or "")[:200] or None, now.date(),
                                                                       found.get("linkedin_url") or "https://www.apollo.io/", now))
        _record(conn, p, now, "moved", found, credits, {}, org["id"])
        audit(conn, actor="system:champion_recheck", operation="employment_from_champion_check", record_type="person", record_id=p["id"],
              detail={"from": p["org_id"], "to": org["id"]})
        out["moved"] += 1
    return out


def _record(conn: Conn, p: dict[str, Any], now: datetime, outcome: str, found: dict[str, Any] | None, credits: float, detail: dict[str, Any],
            org_id: str | None = None) -> None:
    import json
    f = found or {}
    conn.execute("INSERT INTO champion_checks(person_id, checked_at, provider, outcome, company_name, company_domain, title, organization_id, credits, detail) "
                 "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)", (p["id"], now, PROVIDER, outcome, (f.get("company_name") or "")[:200] or None,
                                                                   _domain(f.get("company_domain")), (f.get("title") or "")[:200] or None, org_id, credits, json.dumps(detail)))
    conn.execute("UPDATE people SET champion_checked_at=%s WHERE id=%s", (now, p["id"]))
