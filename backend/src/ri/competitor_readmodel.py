"""Competitor read model: a small precomputed row per firm and one overview (migration 0123; docs/implementation/competitive-intelligence-v3-plan.md, M1.6).

Why: GET /api/competitors builds every profile, move, case summary, score and history on each request (about 450 KB for 84 firms, and it
grows with every firm). The overview and the paginated list read these rows instead, so a person's click never rebuilds the market.

How it stays current without work on the read path:
* ``watermark`` is one cheap query over what the rows are built from (firms, moves, check bookkeeping, case studies, snapshots, certificate
  checks). The scheduler compares it with the stored one every tick and queues ``competitor_readmodel`` when it differs (idempotent per
  watermark), so a burst of edits makes one rebuild, not many.
* ``rebuild`` reuses the tracker's own logic (tiers, overlap, scorecard), so the page and the new endpoints can never disagree, and rewrites
  only the rows whose content changed. Formula changes bump FORMULA_VERSION, which forces a full rebuild.
* Readers get the last built copy with ``dataAsOf`` and ``stale`` (inputs changed since; a rebuild is queued). Nothing is built on a read.

Security: built with an empty account scope (``FALSE``), so nothing that depends on which accounts or deals a person may see is stored here;
one copy serves every reader with competitors.read. Account-level views stay on their existing scoped endpoints.
"""
from __future__ import annotations

import base64
import hashlib
import json
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from . import competitor_sourceplan as sp
from .db import Conn, canonical_json, jb, q1, qa

KIND = "competitor_readmodel"
FORMULA_VERSION = 6          # 6: score axes per firm (competitor_axes)
RECENT_MOVES = 10                  # moves in the overview
FOR_US = 3                         # moves that change something for us, with what they mean, on the Competitors home
MATTERS = 2                        # a move of medium or high impact changes something for us (as on the page)
LIST_DEFAULT, LIST_MAX = 50, 200
WATERMARK_SQL = """
SELECT
  (SELECT concat_ws('|', count(*), max(updated_at), count(*) FILTER (WHERE retired_at IS NOT NULL),
                         md5(string_agg(key || ':' || link_status, ',' ORDER BY key))) FROM competitors) AS firms,
  (SELECT concat_ws('|', count(*), max(created_at), max(reviewed_at), count(*) FILTER (WHERE status='confirmed'),
                         count(*) FILTER (WHERE status='candidate')) FROM competitor_moves) AS moves,
  (SELECT concat_ws('|', count(*), max(last_attempt_at), max(last_run_at), max(last_success_at), sum(consecutive_failures),
                         count(*) FILTER (WHERE completeness='failed'), count(*) FILTER (WHERE completeness='partial')) FROM competitor_watch) AS watch,
  (SELECT concat_ws('|', count(*), max(read_at)) FROM competitor_cases) AS cases,
  (SELECT concat_ws('|', count(*), max(taken_at)) FROM competitor_snapshots) AS snaps,
  (SELECT concat_ws('|', count(*), max(checked_on)) FROM competitor_cert_checks) AS certs,
  (SELECT concat_ws('|', count(*), max(updated_at)) FROM competitor_market) AS market,
  (SELECT concat_ws('|', count(*), max(set_at)) FROM competitor_source_overrides) AS sources
"""


def watermark(conn: Conn) -> str:
    """A hash of everything the read model is built from; the day is part of it, since "late" and "last 30 days" move with the clock."""
    r = q1(conn, WATERMARK_SQL) or {}
    day = datetime.now(timezone.utc).date().isoformat()
    return hashlib.sha256(canonical_json({**r, "day": day, "v": FORMULA_VERSION}).encode()).hexdigest()[:32]


def _iso(t: Any) -> str | None:
    return t.isoformat() if hasattr(t, "isoformat") else t


def _fact(f: Any) -> dict[str, Any] | None:
    """A profile fact reduced to what a list shows: the value, its grade and date, and the number and trend when the source gave them.
    Unknown stays None, never zero."""
    if not isinstance(f, dict) or f.get("value") in (None, ""):
        return None
    out = {"value": f.get("value"), "grade": f.get("grade"), "asOf": f.get("asOf")}
    out.update({k: f[k] for k in ("n", "trend") if f.get(k) not in (None, "")})
    return out


def _clutch(c: Any) -> dict[str, Any] | None:
    """Clutch's rating, review count, hourly rate and smallest project, as Clutch states them (strings stay strings)."""
    out = {k: c[k] for k in ("rating", "reviews", "rate", "min") if isinstance(c, dict) and c.get(k) not in (None, "")}
    return out or None


def _move_brief(m: dict[str, Any] | None) -> dict[str, Any] | None:
    return {k: m.get(k) for k in ("date", "type", "headline", "grade", "impact")} if m else None


def _item(c: dict[str, Any], fresh: dict[str, Any], cases: dict[str, Any], now: datetime) -> dict[str, Any]:
    cut30 = (now - timedelta(days=30)).date().isoformat()
    moves = c.get("moves") or []
    score = c.get("score") or {}
    f = fresh or {}
    checks = f.get("checks") or {}
    hq = c.get("hq")
    matter = [m for m in moves if (m.get("impact") or 0) >= MATTERS]          # newest first, as the tracker orders them
    return {
        "key": c["key"], "name": c["name"], "origin": c.get("origin"), "tier": c.get("tier"), "reference": bool(c.get("reference")),
        "url": c.get("url"), "archetype": c.get("archetype"), "oneLiner": c.get("oneLiner") or None,
        "hq": (hq.get("value") if isinstance(hq, dict) else hq) or None,       # a place name on the profile, not a dated fact
        "overlap": (c.get("overlap") or {}).get("total"), "overlapParts": {k: v for k, v in (c.get("overlap") or {}).items() if k != "total"},
        "headcount": _fact(c.get("headcount")), "revenue": _fact(c.get("revenue")), "clutch": _clutch(c.get("clutch")),
        "score": {k: score.get(k) for k in ("headcount", "reviews", "rating", "fs", "ai", "markets", "proof", "regulatory", "cloud", "roles", "airoles")},
        "moves": {"confirmed": len(moves), "last30d": sum(1 for m in moves if str(m.get("date") or "") >= cut30),
                  "latest": _move_brief(moves[0] if moves else None), "matter": len(matter), "latestMatter": _move_brief(matter[0] if matter else None)},
        "cases": {"read": int(cases.get("n") or 0), "named": int(cases.get("named") or 0), "finance": int(cases.get("finance") or 0)},
        "freshness": {"checkedAt": f.get("checkedAt"), "lastAttemptAt": max((x.get("attemptedAt") or "" for x in checks.values()), default="") or None,
                      "late": sorted(f.get("late") or []), "failing": sorted(k for k, x in checks.items() if x.get("completeness") == "failed" and k not in (f.get("switchedOff") or [])),
                      "partial": sorted(k for k, x in checks.items() if x.get("completeness") == "partial" and k not in (f.get("switchedOff") or [])),
                      "switchedOff": list(f.get("switchedOff") or []),
                      "checks": len(checks)},
        "mover": c.get("mover"),
    }


def _sources(row: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """A firm's source plan in a list row: how many checks have a source, which are missing, which are switched off or do not apply."""
    return {"active": sum(1 for x in row.values() if x["status"] == "active"),
            "missing": sorted(k for k, x in row.items() if x["status"] == "missing"),
            "off": sorted(k for k, x in row.items() if x["status"] in ("blocked", "unsupported") or x["origin"] == "override")}


def _overview(d: dict[str, Any], items: list[dict[str, Any]], fresh: dict[str, Any], now: datetime) -> dict[str, Any]:
    cut7, cut30 = (now - timedelta(days=7)).date().isoformat(), (now - timedelta(days=30)).date().isoformat()
    moves = sorted(({**m, "competitor": c["key"], "competitorName": c["name"]} for c in d["competitors"] for m in c.get("moves") or []),
                   key=lambda m: (str(m.get("date") or ""), str(m.get("headline") or "")), reverse=True)
    by = lambda k: {str(v): sum(1 for i in items if i[k] == v) for v in sorted({i[k] for i in items}, key=str)}     # noqa: E731
    late = [i for i in items if i["freshness"]["late"]]
    # The moves that change something for us and say what: newest first, firms in the tracker's order for the same date (as the page sorts).
    for_us = sorted(({**m, "competitor": c["key"], "competitorName": c["name"]} for c in d["competitors"] for m in c.get("moves") or []
                     if (m.get("impact") or 0) >= MATTERS and (m.get("sowhat") or "").strip()), key=lambda m: str(m.get("date") or ""), reverse=True)
    us_clutch = _clutch((d.get("us") or {}).get("clutch")) or {}
    return {
        "firms": len(items), "byTier": by("tier"), "byOrigin": by("origin"),
        "moves": {"last7d": sum(1 for m in moves if str(m.get("date") or "") >= cut7), "last30d": sum(1 for m in moves if str(m.get("date") or "") >= cut30),
                  "total": len(moves), "matter": sum(1 for m in moves if (m.get("impact") or 0) >= MATTERS),
                  "recent": [{k: m.get(k) for k in ("competitor", "competitorName", "date", "type", "headline", "grade", "impact", "source")}
                             for m in moves[:RECENT_MOVES]]},
        "forUs": [{k: m.get(k) for k in ("id", "competitor", "competitorName", "date", "type", "headline", "sowhat", "impact", "source", "grade")}
                  for m in for_us[:FOR_US]],
        "moveTypes": {k: {"label": (v or {}).get("label") or k} for k, v in (d.get("moveTypes") or {}).items()},
        # Clutch's smallest project and hourly rate of the closest firms and ours (public Clutch figures, as on the tracker's price check).
        "price": {"us": {k: us_clutch[k] for k in ("min", "rate") if k in us_clutch},
                  "firms": [{"key": i["key"], "name": i["name"], "tier": i["tier"], **{k: (i["clutch"] or {})[k] for k in ("min", "rate") if k in (i["clutch"] or {})}}
                            for i in items if i["tier"] in (1, 2)]},
        "coverage": {"checked": sum(1 for i in items if i["freshness"]["checkedAt"]), "neverChecked": sum(1 for i in items if not i["freshness"]["checkedAt"]),
                     "withLateChecks": len(late), "withFailingChecks": sum(1 for i in items if i["freshness"]["failing"]),
                     "checks": [{k: c.get(k) for k in ("key", "label", "firms", "covered", "late", "failing", "partial", "errors", "newest", "oldest", "switchedOff")}
                                for c in fresh.get("checks") or []],
                     "shared": [{k: s.get(k) for k in ("key", "label", "at", "late", "completeness")} for s in fresh.get("shared") or []]},
        "review": {"waiting": (fresh.get("review") or {}).get("waiting"), "oldest": (fresh.get("review") or {}).get("oldest")},
        "movers": [{"key": i["key"], "name": i["name"], **(i["mover"] or {})} for i in items if i.get("mover")][:20],
        "seedAsOf": d.get("seedAsOf"), "asOf": d.get("asOf"),
    }


def rebuild(conn: Conn, *, force: bool = False, now: datetime | None = None) -> dict[str, Any]:
    """Rebuild when the inputs changed (or ``force``). Rewrites only rows whose content changed; removes retired firms. Commits."""
    from . import competitors as ct
    from .competitor_cases import summaries as case_summaries
    from .competitor_freshness import freshness
    now = now or datetime.now(timezone.utc)
    t0 = time.monotonic()
    wm = watermark(conn)
    state = q1(conn, "SELECT watermark, formula_version FROM competitor_read_model_state")
    if not force and state and state["watermark"] == wm and state["formula_version"] == FORMULA_VERSION:
        conn.commit()
        return {"skipped": True, "watermark": wm}
    d = ct.tracker(conn, "FALSE", [], lang="en")           # empty account scope: nothing account- or deal-specific is built in
    if d.get("empty"):
        conn.execute("DELETE FROM competitor_read_model")
        conn.execute("DELETE FROM competitor_read_model_state")
        conn.commit()
        return {"firms": 0, "watermark": wm}
    fresh = freshness(conn, can_refresh=False)
    cases = case_summaries(conn, "FALSE", [])
    links = {r["link_status"]: int(r["n"]) for r in qa(conn, "SELECT link_status, count(*) AS n FROM competitors WHERE NOT is_us AND retired_at IS NULL GROUP BY 1")}
    from .competitor_sources import GDELT_ON
    plan = sp.plan(conn, d["competitors"], gdelt_on=GDELT_ON())
    from .competitor_axes import axes
    items = []
    for c in d["competitors"]:
        f, cs, src = fresh["firms"].get(c["key"]) or {}, cases.get(c["key"]) or {}, _sources(plan.get(c["key"]) or {})
        items.append({**_item(c, f, cs, now), "sources": src, "axes": axes(c, f, cs, src, now)})
    have = {r["competitor_key"]: r["item_hash"] for r in qa(conn, "SELECT competitor_key, item_hash FROM competitor_read_model")}
    written = 0
    for i in items:
        h = hashlib.sha256(canonical_json(i).encode()).hexdigest()[:24]
        if have.get(i["key"]) == h and state and state["formula_version"] == FORMULA_VERSION:
            continue
        conn.execute("INSERT INTO competitor_read_model(competitor_key, name, origin, tier, reference, overlap, item, item_hash, formula_version, computed_at) "
                     "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (competitor_key) DO UPDATE SET name=EXCLUDED.name, origin=EXCLUDED.origin, "
                     "tier=EXCLUDED.tier, reference=EXCLUDED.reference, overlap=EXCLUDED.overlap, item=EXCLUDED.item, item_hash=EXCLUDED.item_hash, "
                     "formula_version=EXCLUDED.formula_version, computed_at=EXCLUDED.computed_at",
                     (i["key"], i["name"], i["origin"], i["tier"], i["reference"], i["overlap"], jb(i), h, FORMULA_VERSION, now))
        written += 1
    gone = conn.execute("DELETE FROM competitor_read_model WHERE NOT (competitor_key = ANY(%s))", ([i["key"] for i in items],)).rowcount
    ms = int((time.monotonic() - t0) * 1000)
    conn.execute("INSERT INTO competitor_read_model_state(id, watermark, formula_version, overview, firms, build_ms, computed_at) VALUES (true,%s,%s,%s,%s,%s,%s) "
                 "ON CONFLICT (id) DO UPDATE SET watermark=EXCLUDED.watermark, formula_version=EXCLUDED.formula_version, overview=EXCLUDED.overview, "
                 "firms=EXCLUDED.firms, build_ms=EXCLUDED.build_ms, computed_at=EXCLUDED.computed_at",
                 (wm, FORMULA_VERSION, jb({**_overview(d, items, fresh, now), "identity": {k: links.get(k, 0) for k in ("linked", "review", "unlinked", "rejected")},
                                           "sources": sp.counts(plan)}),
                  len(items), ms, now))
    from .competitor_cards import backfill
    made = backfill(conn, now=now)
    conn.commit()
    return {"firms": len(items), "cards": made, "written": written, "removed": gone, "build_ms": ms, "watermark": wm}


def schedule(conn: Conn, now: datetime) -> int:
    """Scheduler lane: queue a rebuild when the inputs moved since the last build (one job per watermark)."""
    from .jobs.queue import enqueue
    wm = watermark(conn)
    state = q1(conn, "SELECT watermark, formula_version FROM competitor_read_model_state")
    if state and state["watermark"] == wm and state["formula_version"] == FORMULA_VERSION:
        return 0
    if not q1(conn, "SELECT 1 FROM competitors LIMIT 1"):
        return 0
    _, created = enqueue(conn, KIND, {"watermark": wm}, idempotency_key=f"{KIND}:{wm}", max_attempts=3, correlation_id="sched-competitor-readmodel")
    return int(created)


def job(conn: Conn, job_row: dict[str, Any]) -> dict[str, Any]:
    """Worker job ``competitor_readmodel``: DB only, no network, short."""
    return rebuild(conn)


job.own_transactions = True  # type: ignore[attr-defined]      # commits once, at the end of the rebuild


# ------------------------------------------------------------------ reading (no building, no network)
def _state(conn: Conn) -> dict[str, Any] | None:
    return q1(conn, "SELECT watermark, formula_version, overview, firms, build_ms, computed_at FROM competitor_read_model_state")


def _meta(conn: Conn, st: dict[str, Any] | None) -> dict[str, Any]:
    if not st:
        return {"status": "building", "dataAsOf": None, "stale": True, "formulaVersion": FORMULA_VERSION}
    stale = st["formula_version"] != FORMULA_VERSION or st["watermark"] != watermark(conn)
    # "outdated": built by an earlier formula, so its fields may differ from what readers expect; served as it is while the rebuild the
    # scheduler queues runs (one tick after a deploy). Readers that need the current fields wait for "ready".
    status = "ready" if st["formula_version"] == FORMULA_VERSION else "outdated"
    return {"status": status, "dataAsOf": _iso(st["computed_at"]), "stale": stale, "formulaVersion": st["formula_version"], "buildMs": st["build_ms"]}


def _pl(x: Any) -> Any:
    from .competitors import translate
    return translate(x, "pl")


def _item_lang(i: dict[str, Any], lang: str) -> dict[str, Any]:
    """The stored copy is in English; Polish is looked up on the read (a dictionary lookup per text field, as the tracker does). Only the
    text fields: keys, check names, grades and dates stay as they are."""
    if lang != "pl":
        return i
    i = {**i, **{k: _pl(i.get(k)) for k in ("oneLiner", "archetype", "hq")}}
    for k in ("headcount", "revenue"):
        if isinstance(i.get(k), dict):
            i[k] = {**i[k], "value": _pl(i[k].get("value"))}
    mv = dict(i.get("moves") or {})
    for k in ("latest", "latestMatter"):
        if isinstance(mv.get(k), dict):
            mv[k] = {**mv[k], "headline": _pl(mv[k].get("headline"))}
    return {**i, "moves": mv}


def _overview_lang(o: dict[str, Any], lang: str) -> dict[str, Any]:
    if lang != "pl":
        return o
    mv = dict(o.get("moves") or {})
    mv["recent"] = [{**m, "headline": _pl(m.get("headline"))} for m in mv.get("recent") or []]
    return {**o, "moves": mv, "forUs": [{**m, "headline": _pl(m.get("headline")), "sowhat": _pl(m.get("sowhat"))} for m in o.get("forUs") or []],
            "moveTypes": {k: {**v, "label": _pl(v.get("label"))} for k, v in (o.get("moveTypes") or {}).items()}}


def overview(conn: Conn, *, can_manage: bool, lang: str = "en") -> dict[str, Any]:
    st = _state(conn)
    out = {**_meta(conn, st), "overview": _overview_lang(dict(st["overview"]), lang) if st else None}
    if out["overview"] is not None and not can_manage:
        out["overview"].pop("review", None)                # the review queue size is for people who review (as on the tracker)
        out["overview"].pop("identity", None)              # how many rivals are also in our company graph: for people who manage the list
    return out


SORTS = ("name", "overlap")
# The order of a page, and the row value it continues from: by tier then name, or by tier then overlap (highest first) then name. Names
# compare in lower case, so "Itexus" comes before "ITMAGINATION", and byte by byte (COLLATE "C"), so the database orders names exactly as the
# cursor and the page compare them, whatever the database's own collation (en_US would skip spaces and punctuation).
_N, _K = 'lower(name) COLLATE "C"', 'competitor_key COLLATE "C"'
_ORDER = {"name": (f"tier, {_N}, {_K}", f"(tier, {_N}, {_K})"),
          "overlap": (f"tier, coalesce(overlap, 0) DESC, {_N}, {_K}", f"(tier, -coalesce(overlap, 0), {_N}, {_K})")}


def _cursor(sort: str, row: dict[str, Any]) -> str:
    name = row["name"].lower()
    v = [row["tier"], name, row["competitor_key"]] if sort == "name" else [row["tier"], -int(row["overlap"] or 0), name, row["competitor_key"]]
    return base64.urlsafe_b64encode(json.dumps(v, ensure_ascii=False).encode()).decode().rstrip("=")


def _uncursor(sort: str, c: str) -> list[Any]:
    try:
        v = json.loads(base64.urlsafe_b64decode(c + "=" * (-len(c) % 4)).decode())
        if not isinstance(v, list) or len(v) != (3 if sort == "name" else 4):     # a cursor from the other order is refused, not misread
            raise ValueError
        return [int(v[0]), str(v[1]), str(v[2])] if sort == "name" else [int(v[0]), int(v[1]), str(v[2]), str(v[3])]
    except Exception as exc:  # noqa: BLE001
        raise ValueError("invalid cursor") from exc


def _compact(i: dict[str, Any]) -> dict[str, Any]:
    """A list row carries the values of the axes that have one (a missing axis is unknown); the version, inputs, weights and unknowns
    are read per firm (``axes_of``)."""
    a = i.get("axes")
    if not isinstance(a, dict):
        return i
    return {**i, "axes": {k: v["value"] for k, v in a.items() if isinstance(v, dict) and v.get("value") is not None}}


def axes_of(conn: Conn, key: str) -> dict[str, Any] | None:
    """One firm's score axes in full (value, version, weights, inputs, unknown inputs), as last built."""
    r = q1(conn, "SELECT item->'axes' AS axes, computed_at FROM competitor_read_model WHERE competitor_key=%s", (key,))
    if not r or not r["axes"]:
        return None
    return {**r["axes"], "computedAt": _iso(r["computed_at"])}


def firms(conn: Conn, *, cursor: str | None = None, limit: int = LIST_DEFAULT, tier: int | None = None, origin: str | None = None,
          q: str | None = None, late: bool | None = None, sort: str = "name", lang: str = "en") -> dict[str, Any]:
    """One page of the market universe in a stable order (tier, then name or overlap, then key), keyset-paginated: the cost of a page does
    not grow with the list."""
    if sort not in SORTS:
        raise ValueError(f"unknown sort {sort!r}")
    limit = max(1, min(int(limit or LIST_DEFAULT), LIST_MAX))
    where, args = ["TRUE"], []
    if tier is not None:
        where.append("tier = %s")
        args.append(tier)
    if origin:
        where.append("origin = %s")
        args.append(origin)
    if q:
        where.append("(name ILIKE %s OR competitor_key ILIKE %s)")
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        args += [like, like]
    if late is not None:
        where.append(("" if late else "NOT ") + "(jsonb_array_length(item->'freshness'->'late') > 0)")
    filtered = " AND ".join(where)
    page_where = filtered
    page_args = list(args)
    order, row = _ORDER[sort]
    if cursor:
        after = _uncursor(sort, cursor)
        page_where += f" AND {row} > ({', '.join(['%s'] * len(after))})"
        page_args += after
    rows = qa(conn, f"SELECT tier, name, competitor_key, overlap, item FROM competitor_read_model WHERE {page_where} "     # noqa: S608  (fixed fragments)
                    f"ORDER BY {order} LIMIT %s", (*page_args, limit + 1))
    total = q1(conn, f"SELECT count(*) AS n FROM competitor_read_model WHERE {filtered}", args)      # noqa: S608  (at most a few thousand rows, indexed)
    more = len(rows) > limit
    rows = rows[:limit]
    st = _state(conn)
    return {**_meta(conn, st), "items": [_compact(_item_lang(r["item"], lang)) for r in rows], "total": int((total or {}).get("n") or 0),
            "nextCursor": _cursor(sort, rows[-1]) if more and rows else None, "limit": limit, "sort": sort}
