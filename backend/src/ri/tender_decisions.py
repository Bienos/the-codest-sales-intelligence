"""Tender bid/no-bid workflow: one team decision per public tender (migration 0142), its deadline reminders, and the tender's usual winner.

A decision says where the team stands on one procurement notice:

* ``stage``: considering, bidding, no_bid, submitted, won or lost (set by a person; nothing here is inferred);
* ``owner``: who drives it (by default the person who set it), and who gets the deadline reminders;
* ``reason``: why not, required for no_bid (a short fixed list, plus a free note); ``notes``: free text.

Every change is written to the append-only audit log (``ri.audit.audit``, record_type ``tender_decision``) with the state before and after,
which is also the history the tender card shows. A bid or no-bid answered on Today lands in the same record (``via`` 'today'); Today's
"undo" puts back what was there before, as long as nobody changed the decision since. Nothing is written to Pipedrive or any CRM, and no
message is sent.

Reminders (lane ``tender_reminders``, hourly): for every tender in stage considering or bidding whose deadline is ahead, one in-app reminder
for its owner when 14, 7 and 2 days are left. Only the nearest step that has been reached is made (a decision taken five days before the
deadline gets the 7-day reminder, not also the 14-day one), and each step once per deadline (a unique key; a moved deadline starts again).
They show on Today and as a badge on the tender. No email: the repository has no per-user notification path for this (the daily brief
email is a separate digest), so reminders stay in the app.

Usual winner: the suppliers that won this buyer's relevant contracts before (``awarded_contracts``), matched on the buyer's account when
both the tender and the award have one, else on the buyer's name (lower case, spaces collapsed). Ranked like ``renewals.incumbents``: most
awards first, then the latest. No award history is said as such: never a guess.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

from .access import Principal, org_scope_sql
from .audit import audit
from .db import Conn, q1, qa

STAGES = ("considering", "bidding", "no_bid", "submitted", "won", "lost")
OPEN_STAGES = ("considering", "bidding")          # still working towards the deadline: these get reminders
CLOSED_STAGES = ("no_bid", "submitted", "won", "lost")
# What the Tenders page offers for "why no bid"; the database also keeps Today's reasons as given (see migration 0142).
NO_BID_REASONS = ("not_our_work", "cannot_qualify", "no_capacity", "deadline_too_close", "incumbent_strong", "price_only", "value_too_low", "other")
TODAY_REASONS = ("not_our_work", "wrong_company", "out_of_date", "no_real_need", "already_talking", "other")
REMINDER_DAYS = (14, 7, 2)
HISTORY_SHOWN = 8
WINNERS_SHOWN = 3
_UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
TODAY_KEY = re.compile(r"^tender:([0-9a-fA-F-]{36})$")
NAME_KEY_SQL = "lower(btrim(regexp_replace({c}, '\\s+', ' ', 'g')))"


def name_key(name: Any) -> str:
    """The buyer name as the award match compares it (the same rule as ``NAME_KEY_SQL`` and the index of migration 0142)."""
    return re.sub(r"\s+", " ", str(name or "")).strip().lower()


def notice_id_of(key: str) -> str | None:
    """The procurement notice behind a Today item key (``tender:<notice id>``), or None for other items."""
    m = TODAY_KEY.match(key or "")
    return m.group(1).lower() if m and _UUID.match(m.group(1)) else None


# ------------------------------------------------------------------ reading

def visible_notice(conn: Conn, p: Principal, notice_id: str) -> dict[str, Any] | None:
    """The notice when this person may see it (its buyer is not an account, or an account in their scope). Superseded notices never."""
    if not _UUID.match(notice_id or ""):
        return None
    where, args = org_scope_sql(p, "o.id")
    return q1(conn, f"""SELECT n.id::text AS id, n.notice_id, n.title, n.buyer_name, n.buyer_org_id::text AS buyer_org_id, n.deadline_at, n.status,
                               n.official_url, n.summary->>'title_en' AS title_en
                        FROM procurement_notices n LEFT JOIN organizations o ON o.id = n.buyer_org_id
                        WHERE n.id = %s AND n.status <> 'superseded' AND (n.buyer_org_id IS NULL OR ({where}))""",      # noqa: S608
              [notice_id, *args])


def _out(r: dict[str, Any] | None) -> dict[str, Any] | None:
    if not r:
        return None
    return {"stage": r["stage"], "owner": {"id": r["owner_id"], "name": r["owner_name"]} if r["owner_id"] else None,
            "reason": r["reason"], "reason_note": r["reason_note"], "notes": r["notes"], "via": r["via"],
            "decided_by": r["decided_by"], "decided_at": r["decided_at"]}


_DECISION_SQL = """SELECT d.notice_id::text AS notice_id, d.stage, d.owner_id::text AS owner_id, coalesce(nullif(u.display_name, ''), u.email) AS owner_name,
                          d.reason, d.reason_note, d.notes, d.via, d.decided_by, d.decided_at
                   FROM tender_decisions d LEFT JOIN users u ON u.id = d.owner_id"""


def decisions(conn: Conn, notice_ids: list[str]) -> dict[str, dict[str, Any]]:
    """{notice id: decision} for these notices (those with none are left out)."""
    ids = [i for i in notice_ids if _UUID.match(i or "")]
    if not ids:
        return {}
    return {r["notice_id"]: _out(r) for r in qa(conn, _DECISION_SQL + " WHERE d.notice_id = ANY(%s::uuid[])", (ids,))}      # type: ignore[misc]


def history(conn: Conn, notice_id: str, limit: int = HISTORY_SHOWN) -> list[dict[str, Any]]:
    """The last changes, newest first, from the audit log (who, when, and the state after)."""
    rows = qa(conn, "SELECT actor, operation, at, detail FROM audit_events WHERE record_type='tender_decision' AND record_id=%s ORDER BY at DESC, id DESC LIMIT %s",
              (notice_id, limit))
    return [{"by": r["actor"], "at": r["at"], "what": r["operation"], "after": (r["detail"] or {}).get("after"), "via": (r["detail"] or {}).get("via")}
            for r in rows]


def reminders_for(conn: Conn, notice_ids: list[str]) -> dict[str, dict[str, Any]]:
    """{notice id: the nearest reminder made for its current deadline} (any owner), for the badge on the tender."""
    ids = [i for i in notice_ids if _UUID.match(i or "")]
    if not ids:
        return {}
    rows = qa(conn, """SELECT DISTINCT ON (r.notice_id) r.notice_id::text AS notice_id, r.days_before, r.created_at
                       FROM tender_reminders r JOIN procurement_notices n ON n.id = r.notice_id AND n.deadline_at = r.deadline_at
                       WHERE r.notice_id = ANY(%s::uuid[]) ORDER BY r.notice_id, r.days_before, r.created_at DESC""", (ids,))
    return {r["notice_id"]: {"days_before": int(r["days_before"]), "at": r["created_at"]} for r in rows}


def usual_winners(conn: Conn, notices: list[dict[str, Any]], *, limit: int = WINNERS_SHOWN) -> dict[str, dict[str, Any]]:
    """{notice id: {"basis": "account" | "name" | None, "winners": [...]}} for notices given as {"id", "buyer_org_id", "buyer"}.

    An award counts for a tender when both carry a buyer account and it is the same, or, when either has none, when the buyer names
    match (normalised). Each winner: how many of this buyer's relevant contracts it won, the latest award date and the latest stated or
    assumed end. ``winners`` empty means no award history for this buyer (never a guess)."""
    rows_in = [(n["id"], n.get("buyer_org_id"), name_key(n.get("buyer"))) for n in notices if _UUID.match(str(n.get("id") or ""))]
    if not rows_in:
        return {}
    key = NAME_KEY_SQL.format(c="a.buyer_name")
    rows = qa(conn, f"""
        WITH t(id, org, k) AS (SELECT * FROM unnest(%s::uuid[], %s::uuid[], %s::text[]))
        SELECT t.id::text AS id, w AS supplier, count(*) AS awards, max(a.awarded_on) AS latest, max(a.expected_end) AS ends,
               bool_or(t.org IS NOT NULL AND a.buyer_org_id = t.org) AS by_account
        FROM t JOIN awarded_contracts a ON a.relevant AND (
               (t.org IS NOT NULL AND a.buyer_org_id IS NOT NULL AND a.buyer_org_id = t.org)
            OR ((t.org IS NULL OR a.buyer_org_id IS NULL) AND t.k <> '' AND {key} = t.k))
        CROSS JOIN LATERAL unnest(a.winners) AS w
        WHERE btrim(w) <> ''
        GROUP BY t.id, w""",      # noqa: S608
              ([r[0] for r in rows_in], [r[1] for r in rows_in], [r[2] for r in rows_in]))
    out: dict[str, dict[str, Any]] = {r[0]: {"basis": None, "winners": []} for r in rows_in}
    by: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by.setdefault(r["id"], []).append(r)
    for nid, ws in by.items():
        ws.sort(key=lambda r: (-int(r["awards"]), -(r["latest"].toordinal() if r["latest"] else 0), r["supplier"]))
        out[nid] = {"basis": "account" if any(r["by_account"] for r in ws) else "name",
                    "winners": [{"name": r["supplier"], "awards": int(r["awards"]), "latest": r["latest"], "ends": r["ends"]} for r in ws[:limit]],
                    "more": max(0, len(ws) - limit)}
    return out


def annotate(conn: Conn, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Adds ``decision``, ``reminder`` and ``usual_winner`` to tender list items (in place). Three reads for the whole page."""
    ids = [str(i["id"]) for i in items if i.get("id")]
    if not ids:
        return items
    dec = decisions(conn, ids)
    rem = reminders_for(conn, ids)
    orgs = {r["id"]: r["org"] for r in qa(conn, "SELECT id::text AS id, buyer_org_id::text AS org FROM procurement_notices WHERE id = ANY(%s::uuid[])", (ids,))}
    wins = usual_winners(conn, [{"id": i["id"], "buyer_org_id": orgs.get(str(i["id"])), "buyer": i.get("buyer")} for i in items if i.get("id")])
    for i in items:
        i["decision"] = dec.get(str(i["id"]))
        i["reminder"] = rem.get(str(i["id"]))
        i["usual_winner"] = wins.get(str(i["id"]))
    return items


def owners(conn: Conn) -> list[dict[str, Any]]:
    """People who can own a tender: active users whose role works with tenders (Today)."""
    from .access import PERMS
    roles = sorted(r for r, perms in PERMS.items() if "today.read" in perms)
    return [{"id": r["id"], "name": r["name"], "email": r["email"]} for r in qa(
        conn, "SELECT id::text AS id, coalesce(nullif(display_name, ''), email) AS name, email FROM users WHERE active AND role = ANY(%s) ORDER BY 2",
        (roles,))]


def mine(conn: Conn, p: Principal, now: datetime | None = None) -> dict[str, Any]:
    """The tenders this person owns, open deadlines first (soonest first), then the closed or decided ones (latest change first)."""
    now = now or datetime.now(timezone.utc)
    where, args = org_scope_sql(p, "o.id")
    rows = qa(conn, f"""
        SELECT d.notice_id::text AS notice_id, d.stage, d.owner_id::text AS owner_id, coalesce(nullif(u.display_name, ''), u.email) AS owner_name,
               d.reason, d.reason_note, d.notes, d.via, d.decided_by, d.decided_at,
               n.notice_id AS official_id, n.buyer_name, n.title, n.summary->>'title_en' AS title_en, n.deadline_at, n.status, n.official_url,
               n.buyer_org_id::text AS buyer_org_id, o.display_name AS org_name
        FROM tender_decisions d
        LEFT JOIN users u ON u.id = d.owner_id
        JOIN procurement_notices n ON n.id = d.notice_id
        LEFT JOIN organizations o ON o.id = n.buyer_org_id
        WHERE d.owner_id = %s AND n.status <> 'superseded' AND (n.buyer_org_id IS NULL OR ({where}))
        ORDER BY d.decided_at DESC LIMIT 200""",      # noqa: S608
              [p.user_id, *args])
    ids = [r["notice_id"] for r in rows]
    rem = reminders_for(conn, ids)
    wins = usual_winners(conn, [{"id": r["notice_id"], "buyer_org_id": r["buyer_org_id"], "buyer": r["buyer_name"]} for r in rows])
    items = []
    for r in rows:
        dl = r["deadline_at"]
        live = r["status"] in ("open", "amended") and dl is not None and dl > now
        items.append({"id": r["notice_id"], "notice_id": r["official_id"], "title": r["title_en"] or r["title"], "buyer": r["buyer_name"],
                      "account": {"id": r["buyer_org_id"], "name": r["org_name"]} if r["buyer_org_id"] else None,
                      "deadline": dl, "days_left": max(0, int((dl - now).total_seconds() // 86400)) if live else None, "open": live,
                      "status": r["status"], "url": r["official_url"], "decision": _out(r), "reminder": rem.get(r["notice_id"]),
                      "usual_winner": wins.get(r["notice_id"])})
    items.sort(key=lambda i: (not i["open"], i["deadline"].timestamp() if i["open"] and i["deadline"] else 0,
                              -(i["decision"]["decided_at"].timestamp() if i["decision"] and i["decision"]["decided_at"] else 0)))
    return {"items": items, "counts": {"open": sum(1 for i in items if i["open"]), "total": len(items),
                                       "by_stage": {s: sum(1 for i in items if (i["decision"] or {}).get("stage") == s) for s in STAGES}}}


# ------------------------------------------------------------------ changing

class DecisionError(ValueError):
    pass


def _state(r: dict[str, Any] | None) -> dict[str, Any] | None:
    if not r:
        return None
    return {"stage": r["stage"], "owner_id": r["owner_id"], "reason": r["reason"], "reason_note": r["reason_note"], "notes": r["notes"]}


def _owner_ok(conn: Conn, owner_id: str) -> bool:
    from .access import PERMS
    roles = [r for r, perms in PERMS.items() if "today.read" in perms]
    return bool(_UUID.match(owner_id or "")) and q1(conn, "SELECT 1 FROM users WHERE id=%s AND active AND role = ANY(%s)", (owner_id, roles)) is not None


def set_decision(conn: Conn, p: Principal, notice_id: str, *, stage: str, owner_id: str | None = None, reason: str | None = None,
                 reason_note: str | None = None, notes: str | None = None, via: str = "tenders", keep_notes: bool = False) -> dict[str, Any]:
    """Create or change the decision on one notice (the caller has checked the person may see it). The owner defaults to the current one,
    else to the person deciding. A reason is required for no_bid and kept only for no_bid and lost. ``keep_notes``: leave the notes as they
    are (Today has no notes field). Audited with the state before and after."""
    if stage not in STAGES:
        raise DecisionError("unknown stage")
    allowed = NO_BID_REASONS if via == "tenders" else (*NO_BID_REASONS, *TODAY_REASONS, "not_stated")
    if reason is not None and reason not in allowed:
        raise DecisionError("unknown reason")
    if stage == "no_bid" and not reason:
        raise DecisionError("a no-bid needs a reason")
    if stage not in ("no_bid", "lost"):
        reason, reason_note = None, None
    before_row = q1(conn, "SELECT stage, owner_id::text AS owner_id, reason, reason_note, notes FROM tender_decisions WHERE notice_id=%s FOR UPDATE", (notice_id,))
    if owner_id is not None and owner_id != (before_row or {}).get("owner_id") and not _owner_ok(conn, owner_id):
        raise DecisionError("unknown owner")
    owner = owner_id or (before_row or {}).get("owner_id") or p.user_id
    note = (reason_note or "").strip()[:500] or None
    text = (before_row or {}).get("notes") if keep_notes else ((notes or "").strip()[:4000] or None)
    after = {"stage": stage, "owner_id": owner, "reason": reason, "reason_note": note, "notes": text}
    before = _state(before_row)
    if before == after:
        return {"changed": False, "decision": decisions(conn, [notice_id]).get(notice_id)}
    conn.execute("""INSERT INTO tender_decisions (notice_id, stage, owner_id, reason, reason_note, notes, via, decided_by, decided_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,now())
                    ON CONFLICT (notice_id) DO UPDATE SET stage=EXCLUDED.stage, owner_id=EXCLUDED.owner_id, reason=EXCLUDED.reason,
                      reason_note=EXCLUDED.reason_note, notes=EXCLUDED.notes, via=EXCLUDED.via, decided_by=EXCLUDED.decided_by, decided_at=now()""",
                 (notice_id, stage, owner, reason, note, text, via, p.email))
    audit(conn, actor=p.email, operation="tender_decision_set", record_type="tender_decision", record_id=notice_id, before=before, after=after,
          detail={"before": before, "after": after, "via": via})
    return {"changed": True, "decision": decisions(conn, [notice_id]).get(notice_id)}


def undo_today(conn: Conn, p: Principal, notice_id: str) -> bool:
    """Today's "undo" of a bid or no-bid: put back the state before this person's last Today answer, unless the decision changed since
    (then the later change stands). The reason given right after a no-bid ("today_reason") is part of that answer, not a step of its own.
    Audited. Returns whether anything was put back."""
    rows = qa(conn, "SELECT actor, detail FROM audit_events WHERE record_type='tender_decision' AND record_id=%s ORDER BY at DESC, id DESC LIMIT 2", (notice_id,))
    if not rows:
        return False
    latest = rows[0]
    answer = latest
    if (latest["detail"] or {}).get("via") == "today_reason" and len(rows) > 1:
        answer = rows[1]
    d, now_state = (answer["detail"] or {}), (latest["detail"] or {}).get("after")
    if d.get("via") != "today" or answer["actor"] != p.email or latest["actor"] != p.email:
        return False
    current = _state(q1(conn, "SELECT stage, owner_id::text AS owner_id, reason, reason_note, notes FROM tender_decisions WHERE notice_id=%s FOR UPDATE",
                        (notice_id,)))
    if current != now_state:
        return False
    prev = d.get("before")
    if prev is None:
        conn.execute("DELETE FROM tender_decisions WHERE notice_id=%s", (notice_id,))
    else:
        conn.execute("UPDATE tender_decisions SET stage=%s, owner_id=%s, reason=%s, reason_note=%s, notes=%s, via='today', decided_by=%s, decided_at=now() "
                     "WHERE notice_id=%s", (prev["stage"], prev["owner_id"], prev["reason"], prev["reason_note"], prev["notes"], p.email, notice_id))
    audit(conn, actor=p.email, operation="tender_decision_undone", record_type="tender_decision", record_id=notice_id, before=current, after=prev,
          detail={"before": current, "after": prev, "via": "today_undo"})
    return True


def from_today(conn: Conn, p: Principal, key: str, outcome: str, reason: str | None = None) -> bool:
    """A Today answer on an official tender: bid -> bidding, no_bid -> no_bid (with the reason given there, else 'not_stated'), undo -> put
    back. Other items and other answers are not tender decisions. Returns whether a decision was written."""
    nid = notice_id_of(key)
    if not nid or outcome not in ("bid", "no_bid", "undo"):
        return False
    if not q1(conn, "SELECT 1 FROM procurement_notices WHERE id=%s AND status <> 'superseded'", (nid,)):
        return False
    if outcome == "undo":
        return undo_today(conn, p, nid)
    if outcome == "bid":
        return set_decision(conn, p, nid, stage="bidding", via="today", keep_notes=True)["changed"]
    why = reason if reason in TODAY_REASONS else "not_stated"
    return set_decision(conn, p, nid, stage="no_bid", reason=why, via="today", keep_notes=True)["changed"]


def reason_from_feedback(conn: Conn, p: Principal, key: str, reason: str | None) -> bool:
    """The "why" a person gave on Today for a tender they did not want is kept on their own no-bid decision, when that decision has no reason
    yet ('not_stated'). A ghost-job answer is filed under 'other'. A later change by anyone else, or another stage, is left alone. Audited as
    part of the Today answer (via 'today_reason'), so undoing the answer undoes it too."""
    nid = notice_id_of(key)
    why = "other" if reason == "ghost_job" else reason
    if not nid or why not in TODAY_REASONS:
        return False
    row = q1(conn, "SELECT stage, owner_id::text AS owner_id, reason, reason_note, notes, decided_by FROM tender_decisions WHERE notice_id=%s FOR UPDATE", (nid,))
    if not row or row["stage"] != "no_bid" or row["reason"] != "not_stated" or row["decided_by"] != p.email:
        return False
    before = _state(row)
    after = {**before, "reason": why}
    conn.execute("UPDATE tender_decisions SET reason=%s WHERE notice_id=%s", (why, nid))
    audit(conn, actor=p.email, operation="tender_decision_set", record_type="tender_decision", record_id=nid, before=before, after=after,
          detail={"before": before, "after": after, "via": "today_reason"})
    return True


# ------------------------------------------------------------------ reminders

def due_step(deadline: datetime, now: datetime) -> int | None:
    """The nearest reminder step (14, 7 or 2 days before) the deadline has reached, or None (too far, or already passed)."""
    left = deadline - now
    if left <= timedelta(0):
        return None
    reached = [d for d in REMINDER_DAYS if left <= timedelta(days=d)]
    return min(reached) if reached else None


def make_reminders(conn: Conn, now: datetime | None = None) -> dict[str, int]:
    """The lane: one reminder per open decision whose deadline reached a step (see the module docstring). Database only; idempotent."""
    now = now or datetime.now(timezone.utc)
    rows = qa(conn, """SELECT d.notice_id::text AS notice_id, d.owner_id::text AS owner_id, n.deadline_at
                       FROM tender_decisions d JOIN procurement_notices n ON n.id = d.notice_id
                       JOIN users u ON u.id = d.owner_id AND u.active
                       WHERE d.stage = ANY(%s) AND n.status IN ('open', 'amended') AND n.deadline_at > %s AND n.deadline_at <= %s""",
                  (list(OPEN_STAGES), now, now + timedelta(days=max(REMINDER_DAYS))))
    made = 0
    for r in rows:
        step = due_step(r["deadline_at"], now)
        if step is None:
            continue
        made += conn.execute("INSERT INTO tender_reminders (notice_id, user_id, days_before, deadline_at) VALUES (%s,%s,%s,%s) "
                             "ON CONFLICT (notice_id, user_id, days_before, deadline_at) DO NOTHING",
                             (r["notice_id"], r["owner_id"], step, r["deadline_at"])).rowcount
    return {"checked": len(rows), "made": made}


def schedule(conn: Conn, now: datetime) -> dict[str, int]:
    return make_reminders(conn, now)


def my_reminders(conn: Conn, p: Principal, now: datetime | None = None, limit: int = 10) -> list[dict[str, Any]]:
    """Today's "your tender deadlines": this person's reminders for tenders still in considering or bidding, still open, and still at the
    deadline the reminder was made for; the nearest step per tender, soonest deadline first."""
    now = now or datetime.now(timezone.utc)
    where, args = org_scope_sql(p, "o.id")
    rows = qa(conn, f"""
        SELECT DISTINCT ON (r.notice_id) r.notice_id::text AS id, r.days_before, r.created_at, n.notice_id, n.title, n.summary->>'title_en' AS title_en,
               n.buyer_name, n.deadline_at, n.official_url, d.stage, o.id::text AS org_id, o.display_name AS org_name, o.logo_url
        FROM tender_reminders r
        JOIN tender_decisions d ON d.notice_id = r.notice_id AND d.owner_id = r.user_id AND d.stage = ANY(%s)
        JOIN procurement_notices n ON n.id = r.notice_id AND n.deadline_at = r.deadline_at AND n.status IN ('open', 'amended') AND n.deadline_at > %s
        LEFT JOIN organizations o ON o.id = n.buyer_org_id
        WHERE r.user_id = %s AND (n.buyer_org_id IS NULL OR ({where}))
        ORDER BY r.notice_id, r.days_before""",      # noqa: S608
                  [list(OPEN_STAGES), now, p.user_id, *args])
    rows.sort(key=lambda r: r["deadline_at"])
    return [{"id": r["id"], "notice_id": r["notice_id"], "title": r["title_en"] or r["title"], "buyer": r["buyer_name"],
             "organization": {"id": r["org_id"], "name": r["org_name"], "logo_url": r["logo_url"]} if r["org_id"] else None,
             "deadline": r["deadline_at"], "days_left": max(0, int((r["deadline_at"] - now).total_seconds() // 86400)),
             "step": int(r["days_before"]), "stage": r["stage"], "url": r["official_url"], "reminded_at": r["created_at"]} for r in rows[:limit]]
