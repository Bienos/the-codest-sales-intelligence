"""The Calendar page's month view: what falls on each day of a range of days, in layers a person can switch on and off.

* ``regulatory``: the EU deadlines of the regulatory calendar (ri.regulatory_calendar), each with how many of the person's target accounts it
  applies to. A deadline whose day the law does not fix yet (``approximate``) is never put on a day: it is listed under ``undated`` for
  every range that touches its year, so the page can say "about 2028" without pretending to know the day.
* ``tenders``: the submission deadlines of open official tenders from buyers in our ICP sectors (ri.tenders.open_tenders with sector="icp",
  exactly as Today reads them), on the day the notice gives in its own time zone. Only open tenders: once a deadline passes, the tender
  leaves the calendar.

* ``meetings``: meetings in Pipedrive (activities of type meeting, on the day they are due or were held) and meetings from connected
  calendars (contact_interactions, channel meeting).
* ``closes``: the expected close date of open Pipedrive deals.
* ``contracts``: the contract end of client organisations in Pipedrive (the "Contract end" field).
  These three are our own work: a person sees their own (their Pipedrive user, or their own connected calendar); those who read the
  forecast (managers, administrators) see everyone's. Days are counted in Warsaw time.

Row scope is the one of the page each layer comes from: a deadline's account counts and names follow ``org_scope_sql`` (as on
GET /api/regulatory-calendar), and a tender linked to an account the person may not see is left out (open_tenders applies the tenders
page's rule). Each layer also needs the permission of its page: ``accounts.read`` for deadlines, ``today.read`` or ``explorer.read`` for
tenders. A layer the person may not see is dropped and named in ``unavailable``.

Each day carries at most ``per_day`` items (deadlines first, then tenders: banks first, then insurers, payments, lenders, markets and the
other ICP sectors; best fit first, then the biggest value) and says how many more there are. ``per_day=0`` returns the counts only (the
page's year strip uses it to show which months have something)."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import regulatory_calendar as rc
from .access import Principal, org_scope_sql
from .db import Conn

LAYERS = ("regulatory", "meetings", "closes", "contracts", "tenders")
OWN_LAYERS = ("meetings", "closes", "contracts")
LOCAL = ZoneInfo("Europe/Warsaw")
PER_DAY = 4                # items per day in a month (the rest are counted: "+5 more")
MAX_PER_DAY = 50           # one day opened in full
MAX_SPAN_DAYS = 400        # a month grid is 42 days; a year strip asks for one year of counts
FIT_RANK = {"strong": 0, "possible": 1, "weak": 2, "none": 3}
_OFFSET = re.compile(r"^(?:UTC|GMT)?\s*([+-])(\d{1,2}):?(\d{2})?$", re.I)


def allowed(p: Principal, layer: str) -> bool:
    """The permission of the page a layer comes from."""
    if layer in ("regulatory", *OWN_LAYERS):
        return p.can("accounts.read")
    return p.can("today.read") or p.can("explorer.read")


def _mine(p: Principal, col: str) -> tuple[str, list[Any]]:
    """Our own work: everyone's for those who read the forecast, else the person's own Pipedrive records (none without a Pipedrive user)."""
    if p.can("forecast.read"):
        return "TRUE", []
    if p.pipedrive_user_id is None:
        return "FALSE", []
    return f"{col} = %s", [p.pipedrive_user_id]


def _local_day(t: datetime) -> date:
    return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).astimezone(LOCAL).date()


def _own(conn: Conn, p: Principal, start: date, end: date, layers: list[str]) -> list[dict[str, Any]]:
    """Meetings, deal close dates and client contract ends in the range, as small calendar items of one shape."""
    lo = datetime(start.year, start.month, start.day, tzinfo=LOCAL)
    hi = datetime(end.year, end.month, end.day, tzinfo=LOCAL) + timedelta(days=1)
    out: list[dict[str, Any]] = []
    if "meetings" in layers:
        w, a = _mine(p, "a.owner_id")
        for r in conn.execute(f"""
                SELECT a.crm_id, a.subject, a.done, coalesce(a.due_at, a.done_at) AS at, u.name AS owner, d.crm_id AS deal_id, d.title AS deal,
                       coalesce(c.name, dc.name) AS org, coalesce(c.organization_id, dc.organization_id) AS account_id
                FROM crm_activities a LEFT JOIN crm_deals d ON d.crm_id = a.crm_deal_id
                LEFT JOIN crm_organizations c ON c.crm_id = a.crm_org_id LEFT JOIN crm_organizations dc ON dc.crm_id = d.crm_org_id
                LEFT JOIN crm_users u ON u.crm_id = a.owner_id
                WHERE a.type = 'meeting' AND coalesce(a.due_at, a.done_at) >= %s AND coalesce(a.due_at, a.done_at) < %s AND {w}
                ORDER BY 4""", (lo, hi, *a)).fetchall():
            out.append({"layer": "meetings", "id": f"pd-{r['crm_id']}", "date": _local_day(r["at"]).isoformat(), "at": r["at"].isoformat(),
                        "title": r["subject"] or "Meeting", "who": r["org"], "account": {"id": str(r["account_id"]), "name": r["org"]} if r["account_id"] else None,
                        "owner": r["owner"], "detail": r["deal"], "deal_id": r["deal_id"], "done": bool(r["done"])})
        cw, ca = ("TRUE", []) if p.can("forecast.read") else ("ci.user_id = %s", [p.user_id])
        for r in conn.execute(f"""
                SELECT ci.id, ci.title, ci.occurred_at AS at, o.id AS account_id, o.display_name AS org
                FROM contact_interactions ci LEFT JOIN organizations o ON o.id = ci.organization_id
                WHERE ci.channel = 'meeting' AND ci.occurred_at >= %s AND ci.occurred_at < %s AND {cw}""", (lo, hi, *ca)).fetchall():
            out.append({"layer": "meetings", "id": f"cal-{r['id']}", "date": _local_day(r["at"]).isoformat(), "at": r["at"].isoformat(),
                        "title": r["title"] or "Meeting", "who": r["org"], "account": {"id": str(r["account_id"]), "name": r["org"]} if r["account_id"] else None,
                        "owner": None, "detail": None, "deal_id": None, "done": r["at"] < datetime.now(timezone.utc)})
    if "closes" in layers:
        w, a = _mine(p, "d.owner_id")
        for r in conn.execute(f"""
                SELECT d.crm_id, d.title, d.expected_close_date AS day, d.stage_name, d.value, d.currency, u.name AS owner, c.name AS org, c.organization_id AS account_id
                FROM crm_deals d LEFT JOIN crm_organizations c ON c.crm_id = d.crm_org_id LEFT JOIN crm_users u ON u.crm_id = d.owner_id
                WHERE d.status = 'open' AND d.expected_close_date BETWEEN %s AND %s AND {w}
                ORDER BY d.value DESC NULLS LAST""", (start, end, *a)).fetchall():
            out.append({"layer": "closes", "id": f"deal-{r['crm_id']}", "date": r["day"].isoformat(), "at": None, "title": r["title"], "who": r["org"],
                        "account": {"id": str(r["account_id"]), "name": r["org"]} if r["account_id"] else None, "owner": r["owner"],
                        "detail": r["stage_name"], "deal_id": r["crm_id"], "value": float(r["value"]) if r["value"] else None, "currency": r["currency"]})
    if "contracts" in layers:
        w, a = _mine(p, "c.owner_id")
        for r in conn.execute(f"""
                SELECT c.crm_id, c.name, c.contract_end AS day, c.owner_name, c.organization_id AS account_id
                FROM crm_organizations c WHERE c.contract_end BETWEEN %s AND %s AND {w}""", (start, end, *a)).fetchall():
            out.append({"layer": "contracts", "id": f"org-{r['crm_id']}", "date": r["day"].isoformat(), "at": None, "title": r["name"], "who": r["name"],
                        "account": {"id": str(r["account_id"]), "name": r["name"]} if r["account_id"] else None, "owner": r["owner_name"],
                        "detail": None, "deal_id": None, "org_crm_id": r["crm_id"]})
    return out


def notice_day(deadline: datetime, tz: str | None) -> date:
    """The day a tender closes, as the notice states it: in its own time zone (an offset such as "+01:00", or a zone name such as "CET"),
    else in UTC. TED gives a closing date as midnight local time, so "2026-12-03+01:00" is stored as 23:00 UTC on 2 December and is a
    3 December deadline."""
    raw = (tz or "").strip()
    zone: Any = timezone.utc
    m = _OFFSET.match(raw)
    if m:
        sign = -1 if m.group(1) == "-" else 1
        zone = timezone(sign * timedelta(hours=int(m.group(2)), minutes=int(m.group(3) or 0)))
    elif raw:
        try:
            zone = ZoneInfo(raw)
        except (ZoneInfoNotFoundError, ValueError):
            zone = timezone.utc
    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=timezone.utc)
    return deadline.astimezone(zone).date()


def _regulatory(conn: Conn, p: Principal, start: date, end: date, now: datetime, cal: rc.Calendar | None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The deadlines on a day in the range, and the ones of the range's years whose day is not fixed yet."""
    where, args = org_scope_sql(p, "o.id")
    data = rc.calendar(conn, where, args, now=now, cal=cal)
    dated, undated = [], []
    for d in data["items"]:
        item = {**d, "layer": "regulatory"}
        if d["approximate"]:
            if start.year <= d["year"] <= end.year:
                undated.append(item)
        elif start.isoformat() <= d["date"] <= end.isoformat():
            dated.append(item)
    return dated, undated


def _tenders(conn: Conn, p: Principal, start: date, end: date) -> list[dict[str, Any]]:
    """Open tenders from ICP buyers whose deadline falls in the range, as small calendar items."""
    from .tender_sector import GROUP_RANK, group_of
    from .tenders import hydrate, open_tenders
    out = open_tenders(conn, p, sector="icp", min_days=0, limit=100_000, sort="deadline", hydrated=False)
    in_range = [t for t in out["items"] if start <= notice_day(t["deadline"], t["deadline_tz"]) <= end]
    items = []
    for t in hydrate(conn, in_range):                # summaries are read only for the tenders in this range
        day = notice_day(t["deadline"], t["deadline_tz"])
        s = t.get("summary") or {}
        level = (s.get("fit") or {}).get("level")
        group = group_of(t.get("sector"), t.get("sector_kind"))
        items.append({
            "layer": "tenders", "id": t["id"], "date": day.isoformat(), "deadline": t["deadline"], "deadline_tz": t["deadline_tz"],
            "days_left": t["days_left"], "title": s.get("title_en") or t["title"], "title_pl": s.get("title_pl"), "title_original": t["title"],
            "buyer": t["buyer"], "account": t["account"], "country": t["country"], "url": t["url"], "source": t["source"],
            "value_eur": t["value_eur"], "sector": t["sector"], "kind": t["sector_kind"], "group": group, "fit": level,
            "_rank": (GROUP_RANK.get(group, 9), FIT_RANK.get(level or "", 4), -(t["value_eur"] or 0), t["deadline"], t["id"]),
        })
    items.sort(key=lambda i: i["_rank"])
    for i in items:
        del i["_rank"]
    return items


def events(conn: Conn, p: Principal, start: date, end: date, layers: list[str] | tuple[str, ...] = LAYERS, *, per_day: int = PER_DAY,
           now: datetime | None = None, cal: rc.Calendar | None = None) -> dict[str, Any]:
    """Everything in the asked layers from ``start`` to ``end`` (both included), by day. See the module docstring."""
    if end < start:
        raise ValueError("the range ends before it starts")
    if (end - start).days + 1 > MAX_SPAN_DAYS:
        raise ValueError(f"at most {MAX_SPAN_DAYS} days at a time")
    unknown = [x for x in layers if x not in LAYERS]
    if unknown:
        raise ValueError(f"unknown layer {unknown[0]!r}")
    now = now or datetime.now(timezone.utc)
    per_day = max(0, min(int(per_day), MAX_PER_DAY))
    asked = [x for x in LAYERS if x in layers]
    shown = [x for x in asked if allowed(p, x)]
    found: list[dict[str, Any]] = []
    undated: list[dict[str, Any]] = []
    if "regulatory" in shown:
        dated, undated = _regulatory(conn, p, start, end, now, cal)
        found += dated
    own = [x for x in OWN_LAYERS if x in shown]
    if own:                                           # our own dates come before the many tenders of a day
        found += _own(conn, p, start, end, own)
    if "tenders" in shown:
        found += _tenders(conn, p, start, end)
    by_day: dict[str, list[dict[str, Any]]] = {}
    for i in found:                                   # deadlines first (they were added first), then tenders in their order
        by_day.setdefault(i["date"], []).append(i)
    days = []
    months: dict[str, dict[str, int]] = {}
    totals = {x: 0 for x in shown}
    for key in sorted(by_day):
        rows = by_day[key]
        counts = {x: sum(1 for r in rows if r["layer"] == x) for x in shown}
        month = months.setdefault(key[:7], {x: 0 for x in shown})
        for x, n in counts.items():
            month[x] += n
            totals[x] += n
        days.append({"date": key, "counts": counts, "total": len(rows), "items": rows[:per_day], "more": max(0, len(rows) - per_day)})
    return {"from": start.isoformat(), "to": end.isoformat(), "today": now.date().isoformat(), "layers": shown,
            "unavailable": [x for x in asked if x not in shown], "per_day": per_day, "days": days, "months": months, "totals": totals,
            "undated": undated}
