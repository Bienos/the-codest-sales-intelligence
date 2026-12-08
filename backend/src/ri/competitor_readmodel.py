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
FORMULA_VERSION = 4
RECENT_MOVES = 10                  # moves in the overview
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
    """A profile fact reduced to what a list shows: the value, its grade and date. Unknown stays None, never zero."""
    if not isinstance(f, dict) or f.get("value") in (None, ""):
        return None
    return {"value": f.get("value"), "grade": f.get("grade"), "asOf": f.get("asOf")}


def _item(c: dict[str, Any], fresh: dict[str, Any], cases: dict[str, Any], now: datetime) -> dict[str, Any]:
    cut30 = (now - timedelta(days=30)).date().isoformat()
    moves = c.get("moves") or []
    score = c.get("score") or {}
    f = fresh or {}
    checks = f.get("checks") or {}
    return {
        "key": c["key"], "name": c["name"], "origin": c.get("origin"), "tier": c.get("tier"), "reference": bool(c.get("reference")),
        "url": c.get("url"), "archetype": c.get("archetype"), "hq": _fact(c.get("hq")),
        "overlap": (c.get("overlap") or {}).get("total"), "overlapParts": {k: v for k, v in (c.get("overlap") or {}).items() if k != "total"},
        "headcount": _fact(c.get("headcount")), "revenue": _fact(c.get("revenue")),
        "score": {k: score.get(k) for k in ("headcount", "reviews", "rating", "fs", "ai", "markets", "proof", "regulatory", "cloud", "roles", "airoles")},
        "moves": {"confirmed": len(moves), "last30d": sum(1 for m in moves if str(m.get("date") or "") >= cut30),
                  "latest": ({k: moves[0].get(k) for k in ("date", "type", "headline", "grade", "impact")} if moves else None)},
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
    return {
        "firms": len(items), "byTier": by("tier"), "byOrigin": by("origin"),
        "moves": {"last7d": sum(1 for m in moves if str(m.get("date") or "") >= cut7), "last30d": sum(1 for m in moves if str(m.get("date") or "") >= cut30),
                  "recent": [{k: m.get(k) for k in ("competitor", "competitorName", "date", "type", "headline", "grade", "impact", "source")}
                             for m in moves[:RECENT_MOVES]]},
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
    items = [{**_item(c, fresh["firms"].get(c["key"]) or {}, cases.get(c["key"]) or {}, now), "sources": _sources(plan.get(c["key"]) or {})}
             for c in d["competitors"]]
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
    conn.commit()
    return {"firms": len(items), "written": written, "removed": gone, "build_ms": ms, "watermark": wm}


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
    return {"status": "ready", "dataAsOf": _iso(st["computed_at"]), "stale": stale, "formulaVersion": st["formula_version"], "buildMs": st["build_ms"]}


def overview(conn: Conn, *, can_manage: bool) -> dict[str, Any]:
    st = _state(conn)
    out = {**_meta(conn, st), "overview": dict(st["overview"]) if st else None}
    if out["overview"] is not None and not can_manage:
        out["overview"].pop("review", None)                # the review queue size is for people who review (as on the tracker)
        out["overview"].pop("identity", None)              # how many rivals are also in our company graph: for people who manage the list
    return out


def _cursor(tier: int, name: str, key: str) -> str:
    return base64.urlsafe_b64encode(json.dumps([tier, name, key], ensure_ascii=False).encode()).decode().rstrip("=")


def _uncursor(c: str) -> tuple[int, str, str]:
    try:
        tier, name, key = json.loads(base64.urlsafe_b64decode(c + "=" * (-len(c) % 4)).decode())
        return int(tier), str(name), str(key)
    except Exception as exc:  # noqa: BLE001
        raise ValueError("invalid cursor") from exc


def firms(conn: Conn, *, cursor: str | None = None, limit: int = LIST_DEFAULT, tier: int | None = None, origin: str | None = None,
          q: str | None = None, late: bool | None = None) -> dict[str, Any]:
    """One page of the market universe in a stable order (tier, name, key), keyset-paginated: the cost of a page does not grow with the list."""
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
    if cursor:
        t, n, k = _uncursor(cursor)
        page_where += " AND (tier, name, competitor_key) > (%s, %s, %s)"
        page_args += [t, n, k]
    rows = qa(conn, f"SELECT tier, name, competitor_key, item FROM competitor_read_model WHERE {page_where} "        # noqa: S608  (fixed fragments)
                    "ORDER BY tier, name, competitor_key LIMIT %s", (*page_args, limit + 1))
    total = q1(conn, f"SELECT count(*) AS n FROM competitor_read_model WHERE {filtered}", args)      # noqa: S608  (at most a few thousand rows, indexed)
    more = len(rows) > limit
    rows = rows[:limit]
    st = _state(conn)
    return {**_meta(conn, st), "items": [r["item"] for r in rows], "total": int((total or {}).get("n") or 0),
            "nextCursor": _cursor(rows[-1]["tier"], rows[-1]["name"], rows[-1]["competitor_key"]) if more and rows else None, "limit": limit}
