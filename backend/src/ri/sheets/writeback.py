"""Lemlist outcomes written back to the Global lead database, the master list (owner's decision of 4 Dec 2026).

Off unless RI_SHEET_WRITES_ENABLED=true: until then the job only reports what it would write (a dry run). It needs GOOGLE_SERVICE_ACCOUNT_JSON
and the workbook shared with that service account as an Editor. The importers keep their read-only client (sheets/client.py); the only
writer is here.

Only the LEADS tab, only rows whose Contact ID an import linked to a person, and only five columns, each by a fixed rule:

* Outreach status moves forward only: Not contacted, Queued (in a campaign, nothing sent yet), Active campaign (emails going out), Replied,
  Bounced (a hard bounce), Opted out. Anything else in the cell (Positive reply, Meeting booked, Not interested, or a person's own words) is
  never touched. A lead paused in Lemlist on purpose (a Pipedrive clash, say) gets no new status.
* Campaign: the Lemlist campaign, when the cell is empty or the status moves.
* Last contacted: the day Lemlist last sent an email, when later than any reading of the cell (a cell that is not a date is left alone).
* Email status: Invalid after a hard bounce.
* Outreach permission: Do not contact after an unsubscribe, unless the cell already says not to contact.

Rows are found by Contact ID; a Contact ID on two rows is skipped. Just before writing, the Contact ID column is read again and a row that
moved is skipped. Text goes in as plain text (never a formula), the date as a date. At most MAX_CELLS cells a run; the rest next run.
"""
from __future__ import annotations

import re
import time
from collections import Counter
from datetime import date, datetime
from typing import Any

from ..audit import audit
from ..db import Conn, qa
from ..lemlist_campaigns import memberships
from . import contracts as C
from .client import API, ConnectorBlocked, GoogleSheetsClient, SheetsError, col_letter
from .importer import normalise_headers
from .lead_db import do_not_contact

WRITE_SCOPE = "https://www.googleapis.com/auth/spreadsheets"
WORKBOOK, TAB, KEY = "C", "LEADS", "Contact ID"
WRITTEN = ("Campaign", "Outreach status", "Last contacted", "Email status", "Outreach permission")
# the statuses this job may write, in the order a person moves through them; any other value is a person's own and stays as it is
FORWARD = {"": 0, "not contacted": 0, "queued": 1, "active campaign": 2, "replied": 3, "bounced": 4, "opted out": 5}
HARD_BOUNCE = {"emailsBounced", "bounced"}
MAX_CELLS = 2000

_ISO = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})")
_DMY = re.compile(r"^(\d{1,2})[./-](\d{1,2})[./-](\d{4})")


class GoogleSheetsWriter(GoogleSheetsClient):
    """The read client plus one write call (values:batchUpdate), signed in with the read-write Sheets scope. Used by this module only."""

    scope = WRITE_SCOPE

    def write_cells(self, workbook_id: str, data: list[dict[str, Any]], *, as_typed: bool = False) -> dict[str, Any]:
        """as_typed=False writes RAW: the text exactly as given (a leading '=' stays text). True writes USER_ENTERED, so a date is a date.
        Writing the same values again changes nothing, so a retry after a 429 or a 5xx is safe."""
        body = {"valueInputOption": "USER_ENTERED" if as_typed else "RAW", "data": data}
        for attempt in range(self._max_retries + 1):
            r = self._http.post(f"{API}/{workbook_id}/values:batchUpdate", json=body, headers={"Authorization": f"Bearer {self._bearer()}"})
            if r.status_code == 429 or r.status_code >= 500:
                if attempt == self._max_retries:
                    raise SheetsError(f"Sheets API {r.status_code} after retries", r.status_code)
                time.sleep(min(float(r.headers.get("Retry-After", 2 ** attempt)), 30))
                continue
            if r.status_code in (401, 403):
                raise ConnectorBlocked(f"Sheets API refused the write ({r.status_code}): share the workbook with the service account as an Editor")
            r.raise_for_status()
            return r.json()
        raise SheetsError("unreachable")  # pragma: no cover


def _clean(v: Any) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()


def _days(cell: Any) -> list[date] | None:
    """Every day the cell could mean ([] when it is empty), or None when it is not a date this reads (then it is left alone)."""
    s = _clean(cell)
    if not s:
        return []
    if m := _ISO.match(s):
        y, mo, d = map(int, m.groups())
        guesses = [(y, mo, d)]
    elif m := _DMY.match(s):
        a, b, y = map(int, m.groups())
        guesses = [(y, b, a), (y, a, b)]       # day first or month first: the sheet's locale decides how a date shows
    else:
        return None
    out = []
    for y, mo, d in guesses:
        try:
            out.append(date(y, mo, d))
        except ValueError:
            pass
    return out or None


def status_for(m: dict[str, Any]) -> str | None:
    """The Outreach status a person's most telling Lemlist campaign (lemlist_campaigns.memberships, first item) stands for, or None."""
    k = m["state"]
    if k == "unsubscribed":
        return "Opted out"
    if k == "bounced":
        return "Bounced" if m.get("lemlist_state") in HARD_BOUNCE else None     # a send that failed on our side says nothing about the address
    if k in ("replied", "interested", "not_interested"):
        return "Replied"          # the seller grades the answer in the sheet: Positive reply, Meeting booked, Not interested
    if k == "paused":
        return None               # held back on purpose
    if m.get("step") or k in ("in_sequence", "done"):
        return "Active campaign"
    if k in ("not_sent", "campaign_draft", "campaign_paused"):
        return "Queued"
    return None


def row_changes(cur: dict[str, str], m: dict[str, Any] | None, last_sent: datetime | None) -> dict[str, str]:
    """What to write in one LEADS row (column -> value): empty when the sheet already says it, or holds what only a person may change."""
    out: dict[str, str] = {}
    if m:
        new = status_for(m)
        now = _clean(cur.get("Outreach status")).casefold()
        if new and now in FORWARD and FORWARD[new.casefold()] > FORWARD[now]:
            out["Outreach status"] = new
        camp, had = _clean(m.get("campaign")), _clean(cur.get("Campaign"))
        if camp and camp != had and (not had or "Outreach status" in out):
            out["Campaign"] = camp
        if m["state"] == "bounced" and m.get("lemlist_state") in HARD_BOUNCE and _clean(cur.get("Email status")).casefold() != "invalid":
            out["Email status"] = "Invalid"
        if m["state"] == "unsubscribed" and not do_not_contact(cur.get("Outreach permission")):
            out["Outreach permission"] = "Do not contact"
    if last_sent is not None:
        day, seen = last_sent.date(), _days(cur.get("Last contacted"))
        if seen is not None and all(day > d for d in seen):
            out["Last contacted"] = day.isoformat()
    return out


def _last_sent(conn: Conn, pids: list[str]) -> dict[str, datetime]:
    return {r["pid"]: r["at"] for r in qa(conn, """
        SELECT pid, max(at) AS at FROM (
          SELECT l.person_id::text AS pid, a.happened_at AS at
          FROM lemlist_campaign_leads l
          JOIN lemlist_activities a ON a.campaign_id = l.campaign_id AND lower(a.email) = lower(l.email) AND a.type = 'emailsSent'
          WHERE l.person_id = ANY(%s::uuid[])
          UNION ALL
          SELECT a.person_id::text, a.happened_at FROM lemlist_activities a WHERE a.type = 'emailsSent' AND a.person_id = ANY(%s::uuid[])) x
        WHERE at IS NOT NULL GROUP BY pid""", (pids, pids))}


def run(conn: Conn, client: Any, *, write: bool, actor: str = "system:sheet-writeback", max_cells: int = MAX_CELLS) -> dict[str, Any]:
    """Read the LEADS tab, work out the changes, and write them when `write` (else report them). Returns the report."""
    wb = C.WORKBOOK_IDS[WORKBOOK]
    tab = next((t for t in client.get_tabs(wb) if t.title == TAB), None)
    if tab is None:
        return {"status": "paused", "reason": f"the lead database has no {TAB} tab"}
    head = normalise_headers((client.get_values(wb, TAB, 1, 1, max(tab.column_count, 1)) or [[]])[0])
    need = (KEY, *WRITTEN)
    missing, twice = [h for h in need if h not in head], [h for h in need if f"{h}#2" in head]
    if missing or twice:
        return {"status": "paused_schema_drift", "missing": missing, "duplicated": twice}
    col = {h: head.index(h) for h in need}

    def cell(v: list[str], h: str) -> str:
        return v[col[h]] if len(v) > col[h] else ""

    values = client.get_values(wb, TAB, 2, max(tab.row_count, 2), max(col.values()) + 1) if tab.row_count >= 2 else []
    at: dict[str, int] = {}
    dup: set[str] = set()
    cur: dict[int, dict[str, str]] = {}
    for i, v in enumerate(values):
        cid = _clean(cell(v, KEY))
        if not cid:
            continue
        if cid in at:
            dup.add(cid)
        at.setdefault(cid, i + 2)
        cur[i + 2] = {h: cell(v, h) for h in WRITTEN}
    for cid in dup:
        at.pop(cid)

    owners: dict[str, set[str]] = {}
    for r in qa(conn, "SELECT external_id, person_id::text AS pid FROM person_sources WHERE system='sheets' AND external_id = ANY(%s)",
                ([f"C:{cid}" for cid in at],)):
        owners.setdefault(r["external_id"][2:], set()).add(r["pid"])
    pid_of = {cid: next(iter(p)) for cid, p in owners.items() if len(p) == 1}       # a Contact ID on two people is not guessed
    pids = sorted(set(pid_of.values()))
    mem, sent = memberships(conn, pids), _last_sent(conn, pids)

    plan = []
    for cid, row in sorted(at.items(), key=lambda x: x[1]):
        pid = pid_of.get(cid)
        if pid and (ch := row_changes(cur[row], (mem.get(pid) or [None])[0], sent.get(pid))):
            plan.append((cid, row, ch))
    take, cells = [], 0
    for p in plan:
        if cells + len(p[2]) > max_cells:
            break
        take.append(p)
        cells += len(p[2])

    moved: list[str] = []
    if write and take:      # rows sorted or inserted since the read: write only where the Contact ID is still on the same row
        again = client.get_values(wb, TAB, 2, max(tab.row_count, 2), col[KEY] + 1)
        now_at = {i + 2: _clean(cell(v, KEY)) for i, v in enumerate(again)}
        moved = [cid for cid, row, _ in take if now_at.get(row) != cid]
        take = [p for p in take if p[0] not in set(moved)]

    def ranges(dates: bool) -> list[dict[str, Any]]:
        return [{"range": f"'{TAB}'!{col_letter(col[h] + 1)}{row}", "values": [[v]]}
                for _, row, ch in take for h, v in ch.items() if (h == "Last contacted") == dates]

    report = {"status": "completed", "mode": "written" if write else "dry_run", "rows_read": len(values), "rows_linked": len(pid_of),
              "rows_to_change": len(plan), "rows_changed" if write else "rows_that_would_change": len(take),
              "cells": sum(len(ch) for _, _, ch in take), "by_column": dict(Counter(h for _, _, ch in take for h in ch)),
              "by_status": dict(Counter(ch["Outreach status"] for _, _, ch in take if "Outreach status" in ch)),
              "left_for_next_run": len(plan) - len(take) - len(moved), "skipped_moved_rows": len(moved), "duplicate_contact_ids": len(dup),
              "examples": [{"contact_id": cid, "row": row, **{h: f"{_clean(cur[row][h]) or '(empty)'} -> {v}" for h, v in ch.items()}}
                           for cid, row, ch in take[:20]]}
    if write and take:
        if text := ranges(False):
            client.write_cells(wb, text)
        if days := ranges(True):
            client.write_cells(wb, days, as_typed=True)
    if write:
        audit(conn, actor=actor, operation="sheet_writeback", record_type="workbook", record_id=wb,
              detail={k: report[k] for k in ("rows_changed", "cells", "by_column", "by_status", "skipped_moved_rows", "left_for_next_run")})
    return report
