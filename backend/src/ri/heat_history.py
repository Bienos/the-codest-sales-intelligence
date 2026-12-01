"""Heat history for "Who is lighting up": a daily snapshot of each target company's heat, and what the page reads from it.

``snapshot`` is the scheduler lane ``heat_snapshot``. Once a day (the first tick after midnight UTC that finds no row for the day) it
works out every company's heat exactly as /api/buying-signals does, with the same functions (``_collect`` then ``_group``), over the
page's default 90 days, for every target company (all signals, the owner's own workbook signals included as on the page by default: the
"Core signals only" switch only hides companies, it never changes a heat), and stores score and parts in ``account_heat_history`` (migration 0083). It is one read of the rows the page already reads, and
writes nothing else. Rows older than ``KEEP_DAYS`` are pruned by the same run. A company with no row on a snapshot day was cold that day.

``changes`` gives the page the heat of 14 days ago: the latest snapshot day between ``CHANGE_DAYS`` and ``CHANGE_LATEST_DAYS`` days ago
(a missed day or two still counts; an older snapshot does not pass for "14 days ago"), and each listed company's score on that day.

``movers`` builds the side cards from the companies on the page, after its filters:

* ``rising``: the five whose heat went up most over 14 days;
* ``cooling``: "going cold", companies whose warm window ends within ``COLD_WITHIN_DAYS`` days (soonest first; ``reason`` is
  ``tender_closes`` for an open tender's deadline, else ``window_ends``), then those whose heat fell most (``heat_down``), five in all,
  each with the date it goes cold;
* ``recipes``: the most common combinations of two or more families of signal at the same company, four, with how many companies show
  each and the commonest kind of signal per family (for the campaign builder). A combination is left out when a larger one is seen at
  exactly the same companies, so "MAN + CAP" does not crowd out "MAN + CAP + COM" when they are the same three companies.
"""
from __future__ import annotations

import logging
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from itertools import combinations
from typing import Any

from .access import PERMS, Principal
from .db import Conn, jb, q1, qa

log = logging.getLogger(__name__)

KEEP_DAYS = 180
CHANGE_DAYS = 14
CHANGE_LATEST_DAYS = 28
COLD_WITHIN_DAYS = 21
MOVERS = 5
RECIPES = 4
RECIPE_MAX_FAMILIES = 4


def _system() -> Principal:
    """Who the snapshot reads as: every target company (the analysts' scope), no contact details."""
    return Principal("system:heat_snapshot", "system:heat_snapshot", "research_analyst", "", None, frozenset(PERMS["research_analyst"]))


def heat_now(conn: Conn, now: datetime | None = None) -> dict[str, dict[str, Any]]:
    """Every target company's heat right now, as the page works it out over its default window. {organization_id: heat}."""
    from .api.buying_signals import PULSE_DAYS, _collect, _group
    now = now or datetime.now(timezone.utc)
    raw, _held_back, _meta = _collect(conn, _system(), days=PULSE_DAYS, region="", q="")
    orgs = {oid: {"id": oid} for oid in {r["organization_id"] for r in raw}}
    return {c["organization"]["id"]: c["heat"] for c in _group(raw, orgs, now)}


def snapshot(conn: Conn, now: datetime | None = None, *, force: bool = False) -> dict[str, Any]:
    """Store today's heat for every company that has some, once a day, and prune rows older than KEEP_DAYS. Idempotent per day: a second
    run the same day does nothing (``force`` rewrites the day)."""
    now = now or datetime.now(timezone.utc)
    day = now.date()
    if not force and q1(conn, "SELECT 1 FROM account_heat_history WHERE day=%s LIMIT 1", (day,)):
        return {"day": day.isoformat(), "companies": 0, "pruned": 0, "skipped": "done today"}
    heats = heat_now(conn, now)
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO account_heat_history(organization_id, day, score, parts, families, news, taken_at) VALUES (%s,%s,%s,%s,%s,%s,%s) "
            "ON CONFLICT (organization_id, day) DO UPDATE SET score=EXCLUDED.score, parts=EXCLUDED.parts, families=EXCLUDED.families, "
            "news=EXCLUDED.news, taken_at=EXCLUDED.taken_at",
            [(oid, day, int(h["score"]), jb(h["parts"]), int(h["families"]), min(int(h["news"]), 32767), now) for oid, h in sorted(heats.items())])
    pruned = conn.execute("DELETE FROM account_heat_history WHERE day < %s", (day - timedelta(days=KEEP_DAYS),)).rowcount
    return {"day": day.isoformat(), "companies": len(heats), "pruned": pruned}


def changes(conn: Conn, ids: list[str], today: date) -> dict[str, Any]:
    """The snapshot the page compares with (``since``, None when there is none between 14 and 28 days old), each listed company's score
    on that day (``before``), and the span of the stored history (``first``, ``latest``). Never fails the page: without the table (or on
    any error) there is simply no history."""
    empty: dict[str, Any] = {"since": None, "before": {}, "first": None, "latest": None}
    try:
        with conn.transaction():
            span = q1(conn, "SELECT min(day) AS first, max(day) AS latest FROM account_heat_history") or {}
            since = (q1(conn, "SELECT max(day) AS day FROM account_heat_history WHERE day BETWEEN %s AND %s",
                        (today - timedelta(days=CHANGE_LATEST_DAYS), today - timedelta(days=CHANGE_DAYS))) or {}).get("day")
            before = {r["id"]: int(r["score"]) for r in qa(
                conn, "SELECT organization_id::text AS id, score FROM account_heat_history WHERE day=%s AND organization_id = ANY(%s::uuid[])",
                (since, ids))} if since and ids else {}
    except Exception:  # noqa: BLE001  (the history is a help; the list must still load)
        log.exception("heat history unreadable; the buying signals list is shown without changes in heat")
        return empty
    return {"since": since, "before": before, "first": span.get("first"), "latest": span.get("latest")}


def heat_change(score: int | None, oid: str, history: dict[str, Any]) -> dict[str, Any]:
    """{d14, since, before, new}: the change in heat since the snapshot of about 14 days ago. ``new`` when the company had no heat then
    (it lit up since; d14 is then its whole score). Nothing to compare (no snapshot that old, or no comparable score now): d14 is None."""
    since = history.get("since")
    if since is None or score is None:
        return {"d14": None, "since": since, "before": None, "new": False}
    before = history["before"].get(oid)
    return {"d14": int(score) - (before or 0), "since": since, "before": before, "new": before is None}


def _when(v: Any) -> datetime | None:
    from .api.buying_signals import _when as when
    return when(v)


def _brief(c: dict[str, Any]) -> dict[str, Any]:
    o = c["organization"]
    return {"organization_id": o["id"], "name": o["name"], "score": c["heat"]["score"], "d14": c["heat_change"]["d14"], "new": c["heat_change"]["new"],
            "since": c["heat_change"]["since"], "weeks": c.get("weeks") or [], "rule_id": c["signals"][0]["rule_id"] if c["signals"] else None}


def rising(companies: list[dict[str, Any]], n: int = MOVERS) -> list[dict[str, Any]]:
    up = [c for c in companies if (c.get("heat_change") or {}).get("d14") is not None and c["heat_change"]["d14"] > 0]
    up.sort(key=lambda c: (-c["heat_change"]["d14"], -c["heat"]["score"], c["organization"]["name"].lower()))
    return [_brief(c) for c in up[:n]]


def cooling(companies: list[dict[str, Any]], now: datetime, n: int = MOVERS) -> list[dict[str, Any]]:
    """Going cold: a warm window that ends within COLD_WITHIN_DAYS days (soonest first, the hotter first on the same day), then the
    largest falls in heat over 14 days."""
    soon, falling = [], []
    horizon = now + timedelta(days=COLD_WITHIN_DAYS)
    for c in companies:
        warm = c.get("warm") or {}
        until = _when(warm.get("until"))
        hc = c.get("heat_change") or {}
        d14 = hc.get("d14")
        item = _brief(c)
        item.update({"until": until, "left": warm.get("left"), "days_left": max(0, (until - now).days) if until else None})
        if until and now < until <= horizon:
            sig = next((s for s in c["signals"] if _when((s.get("warm") or {}).get("until")) == until), c["signals"][0] if c["signals"] else None)
            item.update({"reason": "tender_closes" if warm.get("closes") else "window_ends", "rule_id": sig["rule_id"] if sig else item["rule_id"]})
            soon.append(item)
        elif d14 is not None and d14 < 0 and not hc.get("new"):
            item["reason"] = "heat_down"
            falling.append(item)
    soon.sort(key=lambda i: (i["until"], -i["score"], i["name"].lower()))
    falling.sort(key=lambda i: (i["d14"], -i["score"], i["name"].lower()))
    return (soon + falling)[:n]


def recipes(companies: list[dict[str, Any]], families: tuple[str, ...], n: int = RECIPES) -> list[dict[str, Any]]:
    """The commonest combinations of two or more families of signal at one company (see the module notes)."""
    order = {f: i for i, f in enumerate(families)}
    members: dict[tuple[str, ...], list[dict[str, Any]]] = {}
    for c in companies:
        # "Other research" (a workbook signal that maps to no rule) is no ingredient: the campaign builder cannot select on it
        fams = sorted({s["rule_id"][:3] for s in c["signals"]} - {"RES"}, key=lambda f: (order.get(f, 99), f))
        for size in range(2, min(len(fams), RECIPE_MAX_FAMILIES) + 1):
            for combo in combinations(fams, size):
                members.setdefault(combo, []).append(c)
    counts = {k: len(v) for k, v in members.items()}
    closed = [k for k in counts if not any(len(t) > len(k) and counts[t] == counts[k] and set(k) < set(t) for t in counts)]
    closed.sort(key=lambda k: (-counts[k], -len(k), [order.get(f, 99) for f in k]))
    out = []
    for combo in closed[:n]:
        group = members[combo]
        rules = []
        for fam in combo:
            seen = Counter(s["rule_id"] for c in group for s in c["signals"] if s["rule_id"][:3] == fam)
            rules.append(min(seen.items(), key=lambda kv: (-kv[1], kv[0]))[0])
        group = sorted(group, key=lambda c: (-c["heat"]["score"], c["organization"]["name"].lower()))
        out.append({"families": list(combo), "companies": len(group), "rules": rules,
                    "examples": [{"organization_id": c["organization"]["id"], "name": c["organization"]["name"]} for c in group[:3]]})
    return out


def movers(companies: list[dict[str, Any]], history: dict[str, Any], now: datetime, families: tuple[str, ...]) -> dict[str, Any]:
    return {"rising": rising(companies), "cooling": cooling(companies, now), "recipes": recipes(companies, families),
            "history": {"since": history.get("since"), "first": history.get("first"), "latest": history.get("latest"),
                        "change_days": CHANGE_DAYS, "cold_within_days": COLD_WITHIN_DAYS}}
