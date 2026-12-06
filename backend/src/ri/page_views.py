"""Which pages people open (docs/reviews/usability-review-2026-12-05.md, 3.6 "Measure before cutting").

The app records a ``page_viewed`` product event each time a signed-in person opens a page (POST /api/telemetry/page-viewed, sent by the
browser's router). After two to four weeks, ``page_use`` shows each page's views and the people who opened it, so a page nobody uses can be
folded into another or removed on evidence rather than on a guess.

Addresses are stored as routes, not as typed: ids (a company, a conversation, a deal) become ``:id``, so "/accounts/:id" is one row however
many companies were opened. Query strings are dropped, except the ``view`` that picks a page inside a page (Campaign results is
"/campaigns?view=results").
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

from .db import Conn, jb, qa

USE_DAYS = 28                                  # the window page_use looks at by default: four weeks
_ID = re.compile(r"^(?:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|\d+|[A-Za-z0-9_-]{20,})$", re.I)
_SEGMENT = re.compile(r"^[A-Za-z0-9_.:-]{1,60}$")
_VIEW = re.compile(r"^[a-z][a-z0-9_-]{0,30}$")


def route_of(path: str, view: str | None = None) -> str | None:
    """The route of an address: ids replaced by ``:id``, and the ``view`` kept; None for anything that is not an app page."""
    p = (path or "").split("?", 1)[0].split("#", 1)[0]
    if not p.startswith("/") or len(p) > 300 or p.startswith(("/api/", "/webhooks/")):
        return None
    parts = [s for s in p.split("/") if s]
    if len(parts) > 6 or not all(_SEGMENT.match(s) for s in parts):
        return None
    route = "/" + "/".join(":id" if _ID.match(s) else s.lower() for s in parts)
    if view and _VIEW.match(view):
        route += f"?view={view}"
    return route


def record(conn: Conn, user_id: Any, path: str, view: str | None = None) -> str | None:
    route = route_of(path, view)
    if route:
        conn.execute("INSERT INTO product_events(user_id, event, detail) VALUES (%s,'page_viewed',%s)", (user_id, jb({"route": route})))
    return route


def page_use(conn: Conn, *, days: int = USE_DAYS, now: datetime | None = None) -> dict[str, Any]:
    """Each route opened in the last `days`: views, the people who opened it, views per person per week and the last time; most used first."""
    now = now or datetime.now(timezone.utc)
    rows = qa(conn, """
        SELECT e.detail->>'route' AS route, count(*) AS views, count(DISTINCT e.user_id) AS people, max(e.at) AS last
        FROM product_events e WHERE e.event = 'page_viewed' AND e.at > %s AND e.detail ? 'route'
        GROUP BY 1 ORDER BY count(DISTINCT e.user_id) DESC, count(*) DESC, 1""", (now - timedelta(days=days),))
    first = qa(conn, "SELECT min(at) AS at FROM product_events WHERE event = 'page_viewed'")
    since = first[0]["at"] if first and first[0]["at"] else None
    weeks = max(1.0, min(days, (now - since).total_seconds() / 86400 if since else days) / 7)
    people = qa(conn, "SELECT count(DISTINCT user_id) AS n FROM product_events WHERE event = 'page_viewed' AND at > %s", (now - timedelta(days=days),))
    return {"days": days, "since": since, "people": int(people[0]["n"]) if people else 0,
            "pages": [{"route": r["route"], "views": int(r["views"]), "people": int(r["people"]),
                       "per_person_week": round(int(r["views"]) / max(int(r["people"]), 1) / weeks, 1), "last": r["last"]} for r in rows]}
