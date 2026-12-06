"""Openings for Today that come from what we already hold, not from a new source (docs/usability-review-2026-12-05.md, "Today as one inbox"):

* ``open_deals``: the open Pipedrive deal at each company, so a fresh signal at a company we are already talking to (or that went quiet in
  a passive stage) reads as a reason to move that deal, and ranks above news from a company we have never spoken to.
* ``rival_endings``: public IT contracts a tracked competitor won (``awarded_contracts``, the renewal radar) that probably end soon. The buyer
  re-tenders or extends; either way a second supplier gets a hearing in the months before. Only stated end dates within ``RIVAL_DAYS``, and
  only buyers that are our target accounts or sit in our core markets: an assumed 36-month term is too loose to act on.

Both read only; nothing here writes.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from .db import Conn, qa

RIVAL_DAYS = 180          # a contract ending within six months: time to be known before the re-tender
CORE_ISO3 = ("GBR", "DEU", "AUT", "CHE", "SWE", "DNK", "NOR", "FIN", "POL", "ISL")


def open_deals(conn: Conn, org_ids: list[str]) -> dict[str, dict[str, Any]]:
    """The most recently updated open deal at each of these companies: title, stage, value, owner and Pipedrive id."""
    if not org_ids:
        return {}
    rows = qa(conn, """
        SELECT DISTINCT ON (c.organization_id) c.organization_id::text AS oid, d.crm_id, d.title, coalesce(s.name, d.stage_name) AS stage,
               d.value, d.currency, d.update_time, d.owner_id
        FROM crm_deals d JOIN crm_organizations c ON c.crm_id = d.crm_org_id LEFT JOIN crm_stages s ON s.crm_id = d.stage_id
        WHERE d.status = 'open' AND c.organization_id = ANY(%s::uuid[])
        ORDER BY c.organization_id, d.update_time DESC NULLS LAST, d.crm_id DESC""", (org_ids,))
    return {r["oid"]: {"crm_id": int(r["crm_id"]), "title": r["title"], "stage": r["stage"], "value": float(r["value"]) if r["value"] is not None else None,
                       "currency": r["currency"], "updated": r["update_time"], "owner_id": r["owner_id"]} for r in rows}


def _rivals(conn: Conn) -> list[dict[str, Any]]:
    return [{"key": r["key"], "name": r["name"], **(r["profile"] or {})}
            for r in qa(conn, "SELECT key, name, profile FROM competitors WHERE NOT is_us AND retired_at IS NULL")]


def rival_endings(conn: Conn, target_ids: list[str], *, today: date | None = None, days: int = RIVAL_DAYS, limit: int = 20) -> list[dict[str, Any]]:
    """Relevant public IT contracts won by a tracked competitor whose stated end falls within `days`, at one of these target accounts or a
    buyer in our core markets; soonest end first, target accounts before other buyers."""
    from .competitors import _matcher, winner_keys
    t = today or datetime.now(timezone.utc).date()
    comps = _rivals(conn)
    if not comps:
        return []
    match = _matcher(comps)
    hits = {w: match[k] for w, k in winner_keys(conn).items() if k in match}
    if not hits:
        return []
    names = {c["key"]: c["name"] for c in comps}
    rows = qa(conn, """
        SELECT a.notice_id, a.buyer_name, a.buyer_country, a.buyer_org_id::text AS oid, a.title, a.winners, a.awarded_on, a.expected_end,
               a.official_url
        FROM awarded_contracts a
        WHERE a.relevant AND a.end_basis = 'stated' AND a.expected_end BETWEEN %s AND %s AND a.winners && %s::text[]
          AND (a.buyer_org_id = ANY(%s::uuid[]) OR upper(coalesce(a.buyer_country, '')) = ANY(%s))
        ORDER BY (a.buyer_org_id = ANY(%s::uuid[])) DESC, a.expected_end, a.notice_id
        LIMIT %s""", (t, t + timedelta(days=days), list(hits), target_ids, list(CORE_ISO3), target_ids, limit))
    out = []
    for r in rows:
        rivals = sorted({names[hits[w]] for w in r["winners"] if w in hits})
        out.append({"notice_id": r["notice_id"], "buyer": r["buyer_name"], "country": r["buyer_country"], "organization_id": r["oid"],
                    "title": r["title"], "rivals": rivals, "rival_keys": sorted({hits[w] for w in r["winners"] if w in hits}),
                    "awarded_on": r["awarded_on"], "ends": r["expected_end"], "days_left": (r["expected_end"] - t).days, "url": r["official_url"]})
    return out
