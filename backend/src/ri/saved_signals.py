"""Saved signals: the buying signals the team starred as important finds, kept in one shared list (migration 0134).

The page sends only the item's key (the one Today and Buying signals already use: ``signal:<company id>:<signal id>``, where the id is a
platform signal, an open tender's event or ``research:<row>`` for the owner's own workbook signal). Everything else is looked up here from
the key, never taken from the page: the company must be in the reader's scope, and what the item says (summary, source, dates, tender) is
read from the same functions the Buying signals page uses and kept as a snapshot, so a find stays readable after its window ends.

* one row per item, whoever saved it first; saving again changes nothing except the note when one is sent;
* anyone who may read the company may save, list, note and un-save its signals (a seller never sees a saved signal of an account
  outside their scope);
* the list can be taken out as CSV (UTF-8 with a byte-order mark, so Excel reads accents) or as an Excel workbook; text that would run as
  a formula in a spreadsheet is stored as text.
"""
from __future__ import annotations

import csv
import io
import json
import re
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from . import research_signals
from .access import Principal, org_scope_sql
from .audit import audit
from .db import Conn, jb, q1, qa

_UUID = r"[0-9a-fA-F-]{36}"
KEY = re.compile(rf"^signal:(?P<org>{_UUID}):(?P<id>{_UUID}|research:[\w.:-]{{1,80}})$")
LOOKUP_DAYS = 365         # the Buying signals page never reads further back, so anything a person could star is inside it
MAX_NOTE = 500
LIST_LIMIT = 2000         # rows on the page and in an export; the newest first


class SavedError(Exception):
    pass


def _in_scope(conn: Conn, p: Principal, org: str) -> bool:
    where, params = org_scope_sql(p, "o.id")
    return bool(q1(conn, f"SELECT 1 FROM organizations o WHERE o.id=%s AND ({where})", [org, *params]))     # noqa: S608


def _short(label: str | None) -> str | None:
    """"Funding round (Series B+ or growth equity) with a stated use..." -> "Funding round" (the same cut the campaign page makes)."""
    return (re.split(r"\s*[(:;,]", label, maxsplit=1)[0].strip() or label) if label else label


def _clean_note(note: str | None) -> str | None:
    return re.sub(r"\s+", " ", note or "").strip()[:MAX_NOTE] or None


def _find(conn: Conn, p: Principal, org: str, ident: str) -> tuple[str, dict[str, Any]]:
    """The item the page shows for this key, as the page builds it: (kind, item). Raises SavedError when it is not there any more."""
    from .api.buying_signals import (  # the page's own builders
        _signals,
        finish_tenders,
        platform_item,
        tender_item,
    )
    from .findings import findings

    now = datetime.now(UTC)
    if ident.startswith("research:"):
        for s in research_signals.for_targets(conn, p, days=LOOKUP_DAYS, now=now):
            if str(s["organization_id"]) == org and s["id"] == ident:
                return "research", research_signals.public(s)
        raise SavedError("unknown item")
    for r in _signals(conn, p, days=LOOKUP_DAYS, q="", org_ids=[org]):
        if r["signal_id"] == ident:
            return "signal", {**platform_item(r, now), "rule_name": r["rule_name"]}
    for t in findings(conn, p, scope="archive", days=LOOKUP_DAYS, limit=50, kind="tender", organization_id=UUID(org), qualification="target"):
        if str(t["id"]) == ident:
            item = tender_item(t)
            finish_tenders(conn, [item], now)
            return "tender", item
    raise SavedError("unknown item")


def _snapshot(conn: Conn, kind: str, item: dict[str, Any], org: dict[str, Any]) -> dict[str, Any]:
    ev = item.get("evidence") or {}
    tender = item.get("tender") or {}
    rule_id = item.get("rule_id")
    name = item.get("rule_name") or item.get("label")
    if not name and rule_id:
        row = q1(conn, "SELECT signal FROM legacy_signals WHERE id=%s", (rule_id,))
        name = row["signal"] if row else None
    name = _short(name)
    snap = {
        "company": org["name"], "country": org["country_code"], "domain": org["canonical_domain"],
        "rule_id": rule_id, "rule_name": name or ("Open tender" if kind == "tender" else rule_id), "strength": item.get("strength"),
        "summary": item.get("summary"), "summary_en": item.get("summary_en"), "summary_pl": item.get("summary_pl"),
        "why": item.get("why"), "happened": item.get("happened"),
        "evidence": {"quote": ev.get("quote"), "url": ev.get("url"), "source": ev.get("source"), "published_at": ev.get("published_at"),
                     "grade": ev.get("grade")},
        "tender": {k: tender.get(k) for k in ("title", "deadline", "url", "buyer", "value", "currency")} if tender else None,
        "origin": item.get("origin"), "workbook": item.get("workbook"), "next_step": item.get("next_step"),
    }
    return json.loads(json.dumps(snap, default=str))       # dates and numbers the way JSON keeps them


def _exists(conn: Conn, table: str, ident: str | None) -> str | None:
    if not ident or not re.fullmatch(_UUID, ident):
        return None
    return ident if q1(conn, f"SELECT 1 FROM {table} WHERE id=%s", (ident,)) else None      # noqa: S608 - fixed names


def save(conn: Conn, p: Principal, key: str, *, note: str | None = None, set_note: bool = False) -> dict[str, Any]:
    """Star an item. Saved already: nothing changes, except the note when ``set_note`` (a note of None or "" clears it)."""
    m = KEY.match(key or "")
    if not m:
        raise SavedError("unknown item")
    org_id = m["org"]
    note = _clean_note(note)
    have = q1(conn, "SELECT organization_id::text AS org FROM saved_signals WHERE item_key=%s", (key,))
    if have:
        if not _in_scope(conn, p, have["org"]):
            raise SavedError("unknown item")
        if set_note:
            conn.execute("UPDATE saved_signals SET note=%s, updated_at=now() WHERE item_key=%s", (note, key))
        return get(conn, p, key) or {}
    if not _in_scope(conn, p, org_id):
        raise SavedError("unknown item")
    kind, item = _find(conn, p, org_id, m["id"])
    org = q1(conn, "SELECT id::text AS id, display_name AS name, country_code, canonical_domain FROM organizations WHERE id=%s", (org_id,))
    if not org:
        raise SavedError("unknown item")
    snap = _snapshot(conn, kind, item, org)
    conn.execute("""
        INSERT INTO saved_signals(item_key, organization_id, kind, signal_id, event_id, rule_id, snapshot, note, saved_by)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (item_key) DO NOTHING""",
                 (key, org_id, kind, _exists(conn, "signals", item.get("id")) if kind == "signal" else None,
                  _exists(conn, "events", item.get("event_id")) if kind != "research" else None,
                  item.get("rule_id"), jb(snap), note, p.user_id))
    conn.execute("INSERT INTO product_events(user_id, event, organization_id, detail) VALUES (%s,'signal_saved',%s,%s)",
                 (p.user_id, org_id, jb({"key": key, "rule_id": item.get("rule_id"), "kind": kind})))
    return get(conn, p, key) or {}


def remove(conn: Conn, p: Principal, key: str) -> bool:
    row = q1(conn, "SELECT organization_id::text AS org FROM saved_signals WHERE item_key=%s", (key,))
    if not row or not _in_scope(conn, p, row["org"]):
        return False
    conn.execute("DELETE FROM saved_signals WHERE item_key=%s", (key,))
    conn.execute("INSERT INTO product_events(user_id, event, organization_id, detail) VALUES (%s,'signal_unsaved',%s,%s)",
                 (p.user_id, row["org"], jb({"key": key})))
    return True


def _rows(conn: Conn, p: Principal, key: str | None = None, limit: int = LIST_LIMIT) -> list[dict[str, Any]]:
    where, params = org_scope_sql(p, "o.id")
    one, one_args = ("AND s.item_key=%s", [key]) if key else ("", [])
    return qa(conn, f"""
        SELECT s.item_key, s.kind, s.rule_id, s.snapshot, s.note, s.created_at, s.updated_at, s.organization_id::text AS organization_id,
               o.display_name AS company, o.country_code, o.canonical_domain, coalesce(u.display_name, u.email) AS saved_by
        FROM saved_signals s JOIN organizations o ON o.id=s.organization_id LEFT JOIN users u ON u.id=s.saved_by
        WHERE ({where}) {one} ORDER BY s.created_at DESC, s.id LIMIT %s""", [*params, *one_args, limit])      # noqa: S608


def _shape(r: dict[str, Any]) -> dict[str, Any]:
    s = r["snapshot"] or {}
    return {"key": r["item_key"], "kind": r["kind"], "organization_id": r["organization_id"], "company": r["company"], "country": r["country_code"],
            "domain": r["canonical_domain"], "rule_id": r["rule_id"], "rule_name": s.get("rule_name"), "strength": s.get("strength"),
            "summary": s.get("summary"), "summary_en": s.get("summary_en"), "summary_pl": s.get("summary_pl"), "why": s.get("why"),
            "happened": s.get("happened"), "evidence": s.get("evidence") or {}, "tender": s.get("tender"), "origin": s.get("origin"),
            "workbook": s.get("workbook"), "next_step": s.get("next_step"), "note": r["note"], "saved_at": r["created_at"], "saved_by": r["saved_by"]}


def get(conn: Conn, p: Principal, key: str) -> dict[str, Any] | None:
    rows = _rows(conn, p, key, 1)
    return _shape(rows[0]) if rows else None


def items(conn: Conn, p: Principal, limit: int = LIST_LIMIT) -> list[dict[str, Any]]:
    return [_shape(r) for r in _rows(conn, p, None, limit)]


def keys(conn: Conn, p: Principal) -> list[str]:
    """Every saved key the reader may see, for the stars on the Buying signals page."""
    where, params = org_scope_sql(p, "o.id")
    return [r["item_key"] for r in qa(conn, f"SELECT s.item_key FROM saved_signals s JOIN organizations o ON o.id=s.organization_id "     # noqa: S608
                                             f"WHERE ({where}) ORDER BY s.created_at DESC LIMIT 5000", params)]


# ---------------------------------------------------------------- export

HEADER = ["Saved on", "Saved by", "Company", "Country", "Website", "Signal", "Strength (of 3)", "What happened", "In English", "Happened on", "Source",
          "Source link", "Tender deadline", "Why it matters", "Note", "Link in the app"]


def _day(v: Any) -> str:
    if isinstance(v, datetime):
        return v.date().isoformat()
    return str(v)[:10] if v else ""


def export_rows(conn: Conn, p: Principal, base_url: str = "") -> list[list[Any]]:
    out: list[list[Any]] = []
    for i in items(conn, p):
        ev, tender = i["evidence"] or {}, i["tender"] or {}
        out.append([_day(i["saved_at"]), i["saved_by"] or "", i["company"], i["country"] or "", i["domain"] or "", i["rule_name"] or i["rule_id"] or "",
                    i["strength"] if i["strength"] is not None else "", i["summary"] or "", i["summary_en"] or "", _day(i["happened"]),
                    ev.get("source") or "", ev.get("url") or tender.get("url") or "", _day(tender.get("deadline")), i["why"] or "", i["note"] or "",
                    f"{base_url}/accounts/{i['organization_id']}" if base_url else ""])
    return out


def _safe(v: Any) -> Any:
    """Text a spreadsheet would run as a formula (or a command) is kept as text."""
    return ("'" + v) if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def to_csv(rows: list[list[Any]]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(HEADER)
    for r in rows:
        w.writerow([_safe(x) for x in r])
    return ("﻿" + buf.getvalue()).encode("utf-8")


def to_xlsx(rows: list[list[Any]]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.styles import Alignment, Font

    wb = Workbook()
    ws = wb.active
    ws.title = "Saved signals"
    ws.append(HEADER)
    for c in ws[1]:
        c.font = Font(bold=True)
    for r in rows:
        ws.append([ILLEGAL_CHARACTERS_RE.sub("", x) if isinstance(x, str) else x for x in r])
    for row in ws.iter_rows(min_row=2):
        for c in row:
            if isinstance(c.value, str):
                c.data_type = "s"            # text stays text: a leading "=" is never a formula
                c.alignment = Alignment(wrap_text=True, vertical="top")
    for col, width in zip("ABCDEFGHIJKLMNOP", (11, 18, 28, 8, 24, 30, 10, 60, 60, 12, 22, 40, 13, 40, 40, 40), strict=True):
        ws.column_dimensions[col].width = width
    ws.freeze_panes = "A2"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def audit_export(conn: Conn, p: Principal, fmt: str, rows: int) -> None:
    audit(conn, actor=p.email, operation="saved_signals_exported", record_type="saved_signals", record_id="export", detail={"rows": rows, "format": fmt})
