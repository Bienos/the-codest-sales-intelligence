"""Competitor hiring (CI v3 Phase 3, migration 0127): a competitor's own job board as an advert-by-advert history.

Reuses the account scan's job readers (``sources/ats.py``, ``sources/ats_more.py``: native job ids, posted dates, a complete-listing flag) and
its job table (``job_postings`` through ``ingest.pipeline.upsert_job`` and ``close_unseen_jobs``):

- One row per advert, with first seen, last seen and closed dates, tagged with ``competitor_key``. A rival's row gets no organization_id of
  its own, so the account hiring signals (``organization_id IS NOT NULL``) never fire on a rival's board.
- An advert closes only after ``CLOSE_AFTER`` complete listings in a row without it. A failed read, or a listing the reader says it could
  not finish, closes nothing.
- Job systems without a shared reader (Traffit, BambooHR, Breezy, a Teamtailor feed on the firm's own domain) keep the count-only reader
  in ``competitor_sources.ats_jobs``: counts, no per-advert history.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Callable

from .db import Conn, qa

CLOSE_AFTER = 2          # complete listings in a row an advert must be missing from before it is closed
LIMIT = 500              # adverts asked for in one read (the readers that page stop there and say the listing is incomplete)


def readers() -> dict[str, type]:
    from .sources.factory import ats_connectors
    return ats_connectors()


def board(c: dict[str, Any]) -> tuple[str, str] | None:
    """(provider, board) when the firm's job system has a shared reader and the profile records a plain board name; otherwise None."""
    ats = (c.get("track") or {}).get("ats") or {}
    kind, slug = ats.get("kind"), str(ats.get("slug") or "").strip()
    if not kind or kind not in readers() or not slug or "/" in slug or ":" in slug:
        return None
    return kind, slug


def client() -> Any:
    """The public-address-only client the account scan uses (every redirect re-checked)."""
    from .sources.safe import SafeClient
    return SafeClient(timeout=30)


def scan(conn: Conn, c: dict[str, Any], *, http: Any, now: datetime, checkpoint: Callable[[], None] | None = None) -> dict[str, Any]:
    """Read one firm's board once and bring its adverts up to date. Raises when the board cannot be read (nothing is closed then).
    ``checkpoint`` runs just before the network read: the caller commits there and extends its job lease, so no transaction stays open
    while the board answers."""
    from .ingest.pipeline import _run, close_unseen_jobs, upsert_job
    from .sources.account_scan import ats_source, board_url
    from .sources.webwatch import RobotsCache
    b = board(c)
    if b is None:
        raise ValueError(f"{c['key']}: no board a shared reader can read")
    prov, name = b
    cls = readers()[prov]
    kw: dict[str, Any] = {}
    if getattr(cls, "USES_ROBOTS", False):
        kw["robots"] = RobotsCache()
    if getattr(cls, "USES_KNOWN", False):          # big boards: stored adverts are not asked for again (see WorkdayConnector)
        kw["known"] = {r["job_id"]: r for r in qa(conn, "SELECT job_id, url, location, employment_type, tech_keywords, posted_at FROM job_postings "
                                                        "WHERE provider=%s AND board=%s AND open_status='open'", (prov, name))}
    con = cls(http, name, employer_name=c["name"], source_id=ats_source(prov), **kw)
    had = bool(conn.execute("SELECT 1 FROM job_postings WHERE provider=%s AND board=%s LIMIT 1", (prov, name)).fetchone())
    conn.commit()
    if checkpoint is not None:
        checkpoint()
    batch = _run(con.fetch(None, LIMIT))
    seen: set[str] = set()
    opened = 0
    with conn.transaction():
        for item in batch.items:
            rec = con.canonicalize(item).structured
            jid, change = upsert_job(conn, rec, None, now)
            conn.execute("UPDATE job_postings SET competitor_key=%s WHERE id=%s AND competitor_key IS DISTINCT FROM %s", (c["key"], jid, c["key"]))
            seen.add(rec["job_id"])
            if had and change in ("new", "reopened"):          # the board's first read is the baseline, not news
                opened += 1
        closed = close_unseen_jobs(conn, prov, name, seen, now, close_after=CLOSE_AFTER) if batch.complete_listing else []
    rows = qa(conn, "SELECT title, location, missed_scans FROM job_postings WHERE provider=%s AND board=%s AND open_status='open'", (prov, name))
    return {"provider": prov, "board": name, "url": board_url(prov, name), "complete": bool(batch.complete_listing), "listed": len(seen),
            "jobs": [{"title": r["title"], "location": r["location"] or ""} for r in rows], "opened": opened, "closed": len(closed),
            "pending": sum(1 for r in rows if r["missed_scans"]), "firstScan": not had, "warnings": list(batch.warnings)}


def history(conn: Conn, key: str, *, status: str | None = None, limit: int = 100) -> dict[str, Any]:
    """A firm's adverts from its own board, newest first: open ones (and those missing from the last listing) and closed ones."""
    limit = max(1, min(int(limit), 200))
    where, args = "competitor_key=%s", [key]
    if status in ("open", "closed"):
        where += " AND open_status=%s"
        args.append(status)
    rows = qa(conn, f"SELECT provider, board, job_id, title, location, employment_type, posted_at, first_seen_at, last_seen_at, open_status, closed_at, "  # noqa: S608
                    f"missed_scans, url FROM job_postings WHERE {where} ORDER BY coalesce(posted_at, first_seen_at) DESC, id DESC LIMIT %s", (*args, limit))
    counts = conn.execute("SELECT count(*) FILTER (WHERE open_status='open') AS open, count(*) FILTER (WHERE open_status='closed') AS closed, "
                          "count(*) FILTER (WHERE open_status='open' AND missed_scans > 0) AS pending FROM job_postings WHERE competitor_key=%s", (key,)).fetchone()

    def iso(v: Any) -> str | None:
        return v.isoformat() if v else None
    return {"counts": dict(counts) if counts else {"open": 0, "closed": 0, "pending": 0},
            "items": [{"provider": r["provider"], "board": r["board"], "jobId": r["job_id"], "title": r["title"], "location": r["location"],
                       "employment": r["employment_type"], "postedAt": iso(r["posted_at"]), "firstSeenAt": iso(r["first_seen_at"]),
                       "lastSeenAt": iso(r["last_seen_at"]), "status": r["open_status"], "closedAt": iso(r["closed_at"]),
                       "missingFromLastListing": bool(r["missed_scans"]) and r["open_status"] == "open", "url": r["url"]} for r in rows]}
