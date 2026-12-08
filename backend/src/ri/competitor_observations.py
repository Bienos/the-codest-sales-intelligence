"""Competitor observations (CI v3 Phase 2.2, migration 0125): the append-only history behind each profile fact.

Every fact a collector, a person or the seed puts on a competitor profile is also appended here as typed rows (one per predicate), with the
date precision the source gave (``as_of``: YYYY, YYYY-MM or YYYY-MM-DD; NULL when unknown, never guessed), when it was read (``observed_at``;
NULL when that is unknown), its source, grade and whether the read was complete. Numbers are kept only where the source gave a number (a
revenue sentence stays words). Recording the same fact twice is a no-op (``fingerprint``); a correction is a new row. Our own firm's row is
never recorded here: internal figures are restricted. The profile JSON stays the current projection that the pages read.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from decimal import Decimal
from typing import Any

from .db import Conn, qa

GRADES = ("official", "reported", "estimate")
_DATE = re.compile(r"^\d{4}(-\d{2}(-\d{2})?)?$")
# field on the profile -> rows: (predicate, numeric field, text field, unit). A numeric field must hold a number to be kept.
FIELDS: dict[str, list[tuple[str, str | None, str | None, str | None]]] = {
    "headcount": [("headcount", "n", "value", "people")],
    "revenue": [("revenue", None, "value", None)],
    "ownership": [("ownership", None, "value", None)],
    "hero": [("hero", None, "value", None)],
    "jobs": [("jobs.open", "n", "value", "offers")],
    "clutch": [("clutch.rating", "rating", None, "stars"), ("clutch.reviews", "reviews", None, "reviews"),
               ("clutch.rate", None, "rate", None), ("clutch.min", None, "min", None)],
    "roleMix": [("roles.total", "total", "value", "roles"), ("roles.ai", "ai", None, "roles"), ("roles.sales", "sales", None, "roles"),
                ("roles.fs", "fs", None, "roles")],
    "aws": [("aws.tier", None, "tier", None), ("aws.certifications", "certifications", None, "certifications"),
            ("aws.competencies", "competencies", None, "competencies"), ("aws.case_studies", "caseStudies", None, "case studies")],
}
HISTORY_MAX = 200
RESEARCH_ONLY = ("clutch.rate", "clutch.min")       # from earlier research: the Clutch widget the collector reads does not give them
# "Not found", "Not found (private)", "Unknown": a note that nothing was found is not a value of the fact. A note that goes on ("Not found for
# the group; the Ukrainian entity fell about 10%") is kept.
_ABSENT = re.compile(r"^\s*(not found|unknown|n/?a)\b[^;]*$", re.I)


def as_of(v: Any) -> str | None:
    s = str(v or "").strip()
    if _DATE.match(s):
        return s
    if re.match(r"^\d{4}-\d{2}-\d{2}T", s):
        return s[:10]
    return None                                     # '' or anything else: unknown, not invented


def research_as_of(fact: dict[str, Any]) -> str | None:
    """The date of Clutch's rate and minimum. The collector keeps it in ``rateAsOf`` when it re-dates the fact after a widget read. Without
    that key, a day-precise ``asOf`` was written by a widget read (the seed dates Clutch facts by month) and says nothing about them."""
    if "rateAsOf" in fact:
        return as_of(fact.get("rateAsOf"))
    d = as_of(fact.get("asOf"))
    return None if d and len(d) == 10 else d


def _num(v: Any) -> Decimal | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return Decimal(str(v))


def rows(field: str, fact: dict[str, Any], *, only: tuple[str, ...] | None = None) -> list[dict[str, Any]]:
    """The typed rows one profile fact stands for. ``only``: the predicates this read actually produced (the Clutch widget gives rating and
    reviews; the rate and minimum on the profile came from earlier research and are not re-observed)."""
    if not isinstance(fact, dict) or field not in FIELDS:
        return []
    src = str(fact.get("source") or "")[:2000] or None
    grade = fact.get("grade") if fact.get("grade") in GRADES else None
    out = []
    for pred, nf, tf, unit in FIELDS[field]:
        if only is not None and pred not in only:
            continue
        num = _num(fact.get(nf)) if nf else None
        text = str(fact.get(tf)).strip()[:2000] if tf and fact.get(tf) not in (None, "") else None
        if num is None and (not text or _ABSENT.match(text)):
            continue
        dated = research_as_of(fact) if pred in RESEARCH_ONLY else as_of(fact.get("asOf"))
        out.append({"predicate": pred, "value_num": num, "value_text": text, "unit": unit, "as_of": dated, "source_url": src, "grade": grade})
    return out


def _ident(r: dict[str, Any]) -> list[Any]:
    return [r["predicate"], r["as_of"], r["source_url"], None if r["value_num"] is None else str(Decimal(r["value_num"]).normalize()), r["value_text"], r["unit"]]


def _fingerprint(key: str, r: dict[str, Any], prev: str | None) -> str:
    """The fact and the row before it for the same predicate: reading the same value again is one row, and a value that changes back
    (A, B, A) is a new row after B. Two writers recording the same change at once collide here and one row is kept."""
    return hashlib.sha256(json.dumps([key, *_ident(r), prev], ensure_ascii=False).encode()).hexdigest()[:40]


def record(conn: Conn, key: str, field: str, fact: dict[str, Any], *, extractor: str, observed_at: datetime | None,
           completeness: str = "complete", only: tuple[str, ...] | None = None, excerpt: str | None = None) -> int:
    """Append the rows for one fact (no-op for facts already recorded, for unknown fields, and for our own firm). Returns rows added."""
    if completeness not in ("complete", "partial"):
        raise ValueError(f"unknown completeness {completeness!r}")
    added = 0
    for r in rows(field, fact, only=only):
        last = conn.execute("SELECT fingerprint, predicate, as_of, source_url, value_num, value_text, unit FROM competitor_observations "
                            "WHERE competitor_key=%s AND predicate=%s ORDER BY id DESC LIMIT 1", (key, r["predicate"])).fetchone()
        if last and _ident(last) == _ident(r):            # the latest row already says this
            continue
        got = conn.execute(
            "INSERT INTO competitor_observations(competitor_key, predicate, value_num, value_text, unit, as_of, observed_at, source_url, grade, excerpt, "
            "extractor, completeness, fingerprint) SELECT %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s WHERE EXISTS (SELECT 1 FROM competitors WHERE key=%s AND NOT is_us) "
            "ON CONFLICT (fingerprint) DO NOTHING RETURNING id",
            (key, r["predicate"], r["value_num"], r["value_text"], r["unit"], r["as_of"], observed_at, r["source_url"], r["grade"],
             (excerpt or "")[:1000] or None, extractor[:80], completeness, _fingerprint(key, r, last["fingerprint"] if last else None), key)).fetchone()
        added += 1 if got else 0
    return added


def backfill(conn: Conn) -> int:
    """Facts already on profiles (from the seed, earlier collection or people), recorded once with an unknown read time. Idempotent."""
    added = 0
    for c in qa(conn, "SELECT key, profile FROM competitors WHERE NOT is_us"):
        for field in FIELDS:
            if isinstance((c["profile"] or {}).get(field), dict):
                added += record(conn, c["key"], field, c["profile"][field], extractor="profile", observed_at=None)
    return added


def history(conn: Conn, key: str, *, predicate: str | None = None, limit: int = 100, before: int | None = None) -> dict[str, Any]:
    """Newest first, keyset-paginated on id (``nextBefore``)."""
    limit = max(1, min(int(limit), HISTORY_MAX))
    where, args = ["competitor_key=%s"], [key]
    if predicate:
        where.append("predicate=%s")
        args.append(predicate)
    if before:
        where.append("id < %s")
        args.append(int(before))
    items = qa(conn, "SELECT id, predicate, value_num, value_text, unit, as_of, observed_at, source_url, grade, excerpt, extractor, completeness, recorded_at "
                     f"FROM competitor_observations WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT %s", (*args, limit + 1))    # noqa: S608 - fixed fragments
    more = len(items) > limit
    items = items[:limit]
    out = [{"id": i["id"], "predicate": i["predicate"], "value": float(i["value_num"]) if i["value_num"] is not None else None, "text": i["value_text"],
            "unit": i["unit"], "asOf": i["as_of"], "observedAt": i["observed_at"].isoformat() if i["observed_at"] else None, "source": i["source_url"],
            "grade": i["grade"], "excerpt": i["excerpt"], "extractor": i["extractor"], "completeness": i["completeness"],
            "recordedAt": i["recorded_at"].isoformat()} for i in items]
    return {"items": out, "nextBefore": out[-1]["id"] if more and out else None}
