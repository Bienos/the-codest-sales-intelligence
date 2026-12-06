"""Growth board for clients (build 13 of docs/plans/playbooks-into-the-platform-2026-12-05.md; AI 12, v2 A6).

The 3x3 matrix: what to Protect, where to Expand and who could Advocate for us, each seen from the Market (our signals at the client), the
Client (Pipedrive: end dates, contact, champions who left, open roles, how long we have worked together, the advocate mark of build 11)
and Internal (a short note per row that only the account owner can write: a delivery gap, tech debt, a happy sponsor).

The clients are the client book's (``ri.clients.book``): running work in the Delivery Clients pipeline or a sales deal won in three years,
so the two pages agree. No money is shown here. Each item is a fact and a suggestion for the account owner; nothing here goes into
outreach, a campaign or a sequence (v2 A6). The texts are fixed English sentences with {} for the values; the page translates them.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from .db import Conn, qa

ROWS = ("protect", "expand", "advocacy")
COLS = ("market", "client", "internal")
ROW_LABEL = {"protect": "Protect", "expand": "Expand", "advocacy": "Advocacy"}
COL_LABEL = {"market": "Market", "client": "Client", "internal": "Internal"}
ROW_LIST = [{"key": r, "label": ROW_LABEL[r]} for r in ROWS]
COL_LIST = [{"key": k, "label": COL_LABEL[k]} for k in COLS]

# signals at a client and the row they belong to: a change that puts our place at risk, a need we could fill, or news worth celebrating
PROTECT_RULES = {"COM-02": "An acquisition: ask how the integration changes their suppliers.",
                 "COM-08": "A cost programme: show where we already save them money before suppliers are cut.",
                 "MAN-01": "A new technology leader: meet them before they review their suppliers.",
                 "SRC-03": "An incumbent supplier is leaving: make sure the work is not put out to tender without us."}
ADVOCACY_RULES = {"COM-03": "A market launch: congratulate them, and ask whether we may tell the story with them.",
                  "COM-04": "A new licence: congratulate them, and ask whether we may tell the story with them.",
                  "COM-06": "A new product line: congratulate them, and ask whether we may tell the story with them."}
EXPAND_DEFAULT = "Ask whether we can help with it."
LONG_CLIENT_MONTHS = 12
NOTE_MAX = 600


def _months(start: str | None, today: date) -> int | None:
    if not start:
        return None
    try:
        d = date.fromisoformat(start[:10])
    except ValueError:
        return None
    return max(0, (today.year - d.year) * 12 + today.month - d.month)


def _rule_names() -> dict[str, str]:
    from .proof_library import signal_rules
    return signal_rules()


def cells(c: dict[str, Any], *, negatives: list[dict[str, Any]], note: dict[str, Any] | None, advocacy: str | None, today: date) -> dict[str, dict[str, list]]:
    """The nine cells for one client of the client book."""
    out: dict[str, dict[str, list]] = {r: {k: [] for k in COLS} for r in ROWS}
    names = _rule_names()
    for rid in (c.get("signals") or {}).get("rules") or []:
        if rid.startswith("REL-"):
            continue                                                       # people who know us: the relationship, not the market
        item = {"code": "signal", "rule_id": rid, "reason_code": names.get(rid, "")}
        if rid in PROTECT_RULES:
            out["protect"]["market"].append({**item, "next": PROTECT_RULES[rid]})
        elif rid in ADVOCACY_RULES:
            out["advocacy"]["market"].append({**item, "next": ADVOCACY_RULES[rid]})
        else:
            out["expand"]["market"].append({**item, "next": EXPAND_DEFAULT})
    for n in negatives:
        out["protect"]["market"].append({"code": "negative", "rule_id": n["rule_id"], "effect": n["effect"],
                                         "next": "A reason to stop or wait was found: check what changed before you suggest more work."})
    if c.get("hiring"):
        out["expand"]["market"].append({"code": "hiring", "n": c["hiring"]["n"], "titles": c["hiring"]["titles"],
                                        "next": "They are hiring engineers: offer people from us before they hire."})
    flags = set(c.get("flags") or [])
    if "ending_soon" in flags:
        out["protect"]["client"].append({"code": "ending", "date": c.get("ends_on"), "days": c.get("days_left"), "next": "Talk about what comes next now."})
    if "no_contact" in flags:
        out["protect"]["client"].append({"code": "no_contact", "days": c.get("days_since_contact"), "next": "Get in touch with the sponsor."})
    for ch in c.get("champions_left") or []:
        out["protect"]["client"].append({"code": "champion_left", "name": ch.get("name"), "now_at": ch.get("now_at"),
                                         "next": "Find who now owns the work and meet them; ask the former champion about their new company."})
    if c.get("on_hold"):
        out["protect"]["client"].append({"code": "on_hold", "n": len(c["on_hold"]), "next": "Ask what it would take to restart the work."})
    if c.get("open_roles"):
        out["expand"]["client"].append({"code": "open_roles", "n": len(c["open_roles"]), "next": "Fill the open roles in the delivery pipeline."})
    months = max([m for m in (_months(w.get("start"), today) for w in c.get("work") or []) if m is not None], default=None)
    if advocacy:
        out["advocacy"]["client"].append({"code": "advocate", "kind": advocacy, "next": "Thank them, and ask whom they would introduce us to."})
    elif months is not None and months >= LONG_CLIENT_MONTHS and not (flags & {"ending_soon", "no_contact", "on_hold"}) and not c.get("champions_left"):
        out["advocacy"]["client"].append({"code": "long_client", "months": months, "next": "Ask for a reference or a case study."})
    for r in ROWS:
        if note and note.get(r):
            out[r]["internal"].append({"code": "note", "text": note[r], "by": note["updated_by"], "at": note["updated_at"].isoformat()})
    return out


def board(conn: Conn, app_settings: Any, now: datetime | None = None, *, account_id: str | None = None) -> dict[str, Any]:
    """Every client's nine cells (or one client's, by its account id), with who owns it, and the totals per cell."""
    from .clients import book
    now = now or datetime.now(timezone.utc)
    b = book(conn, app_settings, now)
    clients = [c for c in b["clients"] if account_id is None or c.get("account_id") == account_id]
    ids = sorted({c["account_id"] for c in clients if c.get("account_id")})
    notes = {str(r["organization_id"]): r for r in qa(conn, "SELECT * FROM client_growth_notes WHERE organization_id = ANY(%s::uuid[])", (ids,))} if ids else {}
    adv = {str(r["id"]): r["advocacy"] for r in qa(conn, "SELECT id, advocacy FROM organizations WHERE id = ANY(%s::uuid[]) AND advocacy IS NOT NULL", (ids,))} if ids else {}
    neg: dict[str, list[dict[str, Any]]] = {}
    for r in qa(conn, "SELECT scope_id, rule_id, effect FROM negative_findings WHERE scope_type='account' AND status='active' AND scope_id = ANY(%s) "
                      "AND (expires_at IS NULL OR expires_at > %s)", (ids, now)) if ids else []:
        neg.setdefault(r["scope_id"], []).append(r)
    items = []
    for c in clients:
        aid = c.get("account_id")
        cl = cells(c, negatives=neg.get(aid or "", []), note=notes.get(aid or ""), advocacy=adv.get(aid or ""), today=now.date())
        items.append({"name": c["name"], "account_id": aid, "crm_org_id": c.get("crm_org_id"), "owner": c.get("owner"), "owner_id": c.get("owner_id"),
                      "ends_on": c.get("ends_on"), "cells": cl, "count": sum(len(v) for row in cl.values() for v in row.values())})
    totals = {r: {k: sum(1 for x in items if x["cells"][r][k]) for k in COLS} for r in ROWS}
    return {"as_of": now.isoformat(), "clients": items, "totals": totals, "rows": ROW_LIST, "cols": COL_LIST, "activities_synced": b["activities_synced"]}


def has_deals(conn: Conn, account_id: str) -> bool:
    """Whether any Pipedrive deal belongs to the account: a client always has one, so without one the client book need not be built."""
    return bool(qa(conn, "SELECT 1 FROM crm_deals d JOIN crm_organizations c ON c.crm_id = d.crm_org_id WHERE c.organization_id = %s LIMIT 1", (account_id,)))


def can_edit(conn: Conn, p: Any, account_id: str) -> bool:
    """The account's Pipedrive owner, or a manager who reads the forecast."""
    if p.can("forecast.read"):
        return True
    if p.pipedrive_user_id is None:
        return False
    return bool(qa(conn, "SELECT 1 FROM crm_organizations WHERE organization_id=%s AND link_status='linked' AND owner_id=%s LIMIT 1", (account_id, p.pipedrive_user_id)))
