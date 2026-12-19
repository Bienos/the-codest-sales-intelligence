"""Today as the single to-do list: the competitor and market parts (phase 2).

Three short sections the Today brief adds (``ri.api.today.brief``, key ``hub``), each read from what the app already computed; nothing
here calls the network or works out anything new:

* ``rival_moves``: competitor moves people confirmed (``competitor_moves`` status 'confirmed') in the last ``MOVE_DAYS`` days by firms that
  are tied to this person's target accounts, the same ties as ``competitor_trouble.known_clients``: the account's supplier research names
  the firm (not as a past supplier), a supplier finding names it (``competitors.presence``), or the firm's own case study names the
  account. A move whose reviewer is ``auto:<rule>`` was published by a fixed rule, not checked by a person: it says so (``by_rule``).
  Seed moves (the research loaded at start) are not news and are left out, as in the daily brief. Needs competitors.read.
* ``market``: the top ``MARKET_SHOWN`` items of "the market right now" (``ri.market_now``), read from the same cache entry the Market trends
  page uses (``market_now.cache_key``). Today never works it out in the request when a pooled connection is at hand: with nothing kept it
  starts one background read and says ``pending``.
* ``review``: how many competitor moves wait for review, only for people who can review them (competitors.manage), and only when there
  are some.

Evidence and inference stay apart: every move carries its source, grade and date as stored; a market line carries its basis. An empty
section is empty, never a zero standing for "unknown".
"""
from __future__ import annotations

import hashlib
import threading
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from typing import Any

from .db import Conn, q1, qa

MOVE_DAYS = 14
MOVES_SHOWN = 6
ACCOUNTS_SHOWN = 3
MARKET_SHOWN = 2
CASE_MONTHS = 24          # a case study older than this no longer says who the client buys from (as competitor_trouble.known_clients)


def _moves(conn: Conn, now: datetime) -> list[dict[str, Any]]:
    return qa(conn, """SELECT m.id::text AS id, m.competitor_key, c.name AS firm, m.happened_on, m.move_type, m.headline, m.so_what, m.source_url, m.grade,
                              m.impact, m.reviewed_by, m.reviewed_at
                       FROM competitor_moves m JOIN competitors c ON c.key = m.competitor_key
                       WHERE m.status = 'confirmed' AND coalesce(m.reviewed_by, '') <> 'seed' AND m.reviewed_at >= %s AND NOT c.is_us AND c.retired_at IS NULL
                       ORDER BY m.impact DESC NULLS LAST, m.reviewed_at DESC""", (now - timedelta(days=MOVE_DAYS),))


def _ties(conn: Conn, keys: list[str], org_ids: list[str], now: datetime) -> dict[str, dict[str, str]]:
    """{firm key: {organization id: basis}} for these firms at these accounts (exact links only, never a fuzzy guess)."""
    from . import competitors as ct
    from .competitor_watch import tracked
    out: dict[str, dict[str, str]] = {k: {} for k in keys}
    if not org_ids:
        return out
    for r in qa(conn, "SELECT DISTINCT competitor_key, organization_id::text AS oid FROM competitor_cases WHERE competitor_key = ANY(%s) AND status='read' "
                      "AND organization_id = ANY(%s::uuid[]) AND confidence IN ('high','medium') "
                      "AND coalesce(published_on, make_date(coalesce(year, 1900), 7, 1)) >= %s",
                (keys, org_ids, (now - timedelta(days=CASE_MONTHS * 30)).date())):
        out[r["competitor_key"]][r["oid"]] = "case_study"
    comps = [c for c in tracked(conn, lean=True) if c["key"] in out]
    if comps:
        pres = ct.presence(conn, comps, "o.id = ANY(%s::uuid[])", [org_ids])
        for k, v in pres.items():
            for a in v["accounts"]:
                if a["via"] == "vendor_intel" and a.get("relationship") == "past":
                    continue
                out.setdefault(k, {}).setdefault(a["organization_id"], a["via"])
    return out


def rival_moves(conn: Conn, targets: dict[str, dict[str, Any]], now: datetime | None = None) -> list[dict[str, Any]]:
    """Confirmed moves of the last MOVE_DAYS days by firms tied to these target accounts (``targets``: Today's accounts, already scoped
    to the person), biggest impact first. Kept in ri.page_cache under the newest move and the accounts, so Today and the sidebar read
    the account ties once between them."""
    from .page_cache import cache
    now = now or datetime.now(timezone.utc)
    moves = _moves(conn, now)
    if not moves or not targets:
        return []
    ids = sorted(targets)
    fp = max(str(m["reviewed_at"]) for m in moves)
    key = ("today_rival_moves", hashlib.sha1(",".join(ids).encode()).hexdigest(), fp, now.date().isoformat())
    hit = cache.get(key)
    if hit is not None:
        return hit
    generation = cache.generation
    ties = _ties(conn, sorted({m["competitor_key"] for m in moves}), ids, now)
    out = []
    for m in moves:
        at = ties.get(m["competitor_key"]) or {}
        if not at:
            continue
        accounts = sorted(({"id": oid, "name": targets[oid]["name"], "logo_url": targets[oid].get("logo_url"), "basis": basis}
                           for oid, basis in at.items() if oid in targets), key=lambda a: a["name"].lower())
        if not accounts:
            continue
        reviewer = str(m["reviewed_by"] or "")
        out.append({"id": m["id"], "firm": m["firm"], "firm_key": m["competitor_key"], "date": m["happened_on"], "type": m["move_type"],
                    "headline": m["headline"], "so_what": m["so_what"], "source": m["source_url"], "grade": m["grade"], "impact": m["impact"],
                    "confirmed_at": m["reviewed_at"], "by_rule": reviewer.startswith("auto:"), "rule": reviewer[5:] or None if reviewer.startswith("auto:") else None,
                    "accounts": accounts[:ACCOUNTS_SHOWN], "more_accounts": max(0, len(accounts) - ACCOUNTS_SHOWN)})
        if len(out) >= MOVES_SHOWN:
            break
    cache.put(key, out, generation)
    return out


_market_loading: set[tuple] = set()
_market_lock = threading.Lock()


def _market_items(data: dict[str, Any]) -> dict[str, Any]:
    patterns = data.get("patterns") or []
    if patterns:
        items = [{k: x.get(k) for k in ("area", "key", "title", "meaning", "basis", "link", "direction", "pct", "source")} for x in patterns[:MARKET_SHOWN]]
        return {"kind": "patterns", "items": items, "more": max(0, len(patterns) - MARKET_SHOWN) + int(data.get("more") or 0), "as_of": data.get("as_of")}
    picture = data.get("picture") or []
    if picture:
        items = [{k: x.get(k) for k in ("area", "title", "basis", "link", "source")} for x in picture[:MARKET_SHOWN]]
        return {"kind": "picture", "items": items, "more": max(0, len(picture) - MARKET_SHOWN), "as_of": data.get("as_of"),
                "trends_from": (data.get("history") or {}).get("trends_from")}
    return {"kind": "none", "items": [], "more": 0, "as_of": data.get("as_of")}


def market_shift(conn: Conn, p: Any, db: Any = None) -> dict[str, Any]:
    """The top of "the market right now" from the Market trends page's cache entry. With a pooled ``db``: a kept answer (fresh or not
    too old) is used at once; with none, one background read starts and Today says ``pending``. Without one (tests, the email): read
    here when nothing is kept, as the page itself would."""
    from .market_now import build, cache_key
    from .page_cache import cache
    key = cache_key(conn, p)
    kept = cache.peek(key)
    if db is None:
        if kept is not None and kept[1]:
            return _market_items(kept[0])
        generation = cache.generation
        data = build(conn, p)
        cache.put(key, data, generation)
        return _market_items(data)
    if kept is None or not kept[1]:
        with _market_lock:
            start = key not in _market_loading
            _market_loading.add(key)
        if start:
            def load() -> dict[str, Any]:
                with db.tx() as c:
                    return build(c, p)

            def run() -> None:
                try:
                    cache.get_or_load(key, load)
                except Exception:  # noqa: BLE001  (logged by the cache; Today says pending again next time)
                    pass
                finally:
                    with _market_lock:
                        _market_loading.discard(key)
            threading.Thread(target=run, name="today-market-now", daemon=True).start()
    if kept is None:
        return {"kind": "pending", "items": [], "more": 0, "as_of": None}
    return _market_items(kept[0])


def review_waiting(conn: Conn, p: Any) -> dict[str, Any] | None:
    """How many competitor moves wait for review, for people who review them; None otherwise or when none wait."""
    if not p.can("competitors.manage"):
        return None
    r = q1(conn, "SELECT count(*) AS n FROM competitor_moves m JOIN competitors c ON c.key = m.competitor_key WHERE m.status='candidate' AND NOT c.is_us") or {}
    n = int(r.get("n") or 0)
    return {"waiting": n, "link": "/admin/competitor-moves"} if n > 0 else None


def hub(conn: Conn, p: Any, targets: dict[str, dict[str, Any]], *, now: datetime | None = None, db: Any = None) -> dict[str, Any]:
    """Today's competitor and market sections (see the module docstring). Each part fails on its own: a broken part is left out (None),
    the rest of Today still answers."""
    import logging
    now = now or datetime.now(timezone.utc)
    out: dict[str, Any] = {"rival_moves": None, "market": None, "review": None, "move_days": MOVE_DAYS}

    def part(name: str, fn: Any) -> None:
        try:
            with conn.transaction():
                out[name] = fn()
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).exception("Today: the %s part failed", name)

    if p.can("competitors.read"):
        part("rival_moves", lambda: rival_moves(conn, targets, now))
    if p.can("today.read"):
        part("market", lambda: market_shift(conn, p, db))
    part("review", lambda: review_waiting(conn, p))
    return out


__all__ = ["hub", "rival_moves", "market_shift", "review_waiting", "nullcontext"]
