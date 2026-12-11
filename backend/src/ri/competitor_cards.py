"""Intelligence cards (Phase 6.3): a confirmed competitor move turned into one reviewable recommendation.

A card is built from facts already held, deterministically and without any model or network call:
  * what changed: the move's headline and type;
  * evidence: the move's source link, grade and date, as precise as the source gives it;
  * why it matters: the reviewer's own "So what" on the move (never generated; missing is listed as unknown);
  * unknowns and counterevidence: codes the page labels, e.g. the source is only reported, the date is a month, the client relationship
    may have ended, no buyer-side signal was seen;
  * one recommended next action from a fixed list (ACTIONS), chosen by the move type, and the account the move names when it matches one
    of ours exactly;
  * review state, owner and expiry.

Cards never send outreach and never write to the CRM. A person accepts (becomes owner), closes with an outcome, or dismisses. Feedback
(useful / incorrect / duplicate / irrelevant / action taken) is one vote per person per card in the shared feedback table.

Which moves get a card: confirmed moves of medium or high impact, and confirmed client moves that name one of our accounts. A move that
is dismissed after it was confirmed takes its still-proposed card with it.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from .db import Conn, q1, qa

RULE_VERSION = "cards-1"
ACTIONS = ("investigate", "monitor", "create_proof_asset", "update_battlecard", "test_positioning", "evaluate_offer", "account_research",
           "explore_partner")
STATES = ("proposed", "accepted", "done", "dismissed")
VERDICTS = ("useful", "incorrect", "duplicate", "irrelevant", "action_taken")
TTL_DAYS = 60                      # a proposed card nobody acted on stops showing after this
BACKFILL_DAYS = 90                 # confirmed moves this recent get a card when they have none
HAPPENED_DAYS = 180                # ...and happened this recently (by month; a move dated only by year is left to a person)
SIGNAL_DAYS = 90                   # how far back a buyer-side signal on the named account counts

# The action a move of each type suggests. Client moves are handled apart (they depend on whether the client is one of our accounts).
ACTION_FOR = {
    "positioning": "test_positioning", "offer": "evaluate_offer", "pricing": "update_battlecard", "results": "update_battlecard",
    "vertical": "investigate", "market": "investigate", "ma_buy": "investigate", "ma_sold": "investigate",
    "capital": "monitor", "leadership": "monitor", "hiring": "monitor", "content": "monitor",
    "partner": "explore_partner", "award": "create_proof_asset", "client": "monitor",
}


class CardError(Exception):
    pass


def _account(conn: Conn, m: dict[str, Any]) -> str | None:
    """The account a client move names, through the case study it came from, when that case matched one of our accounts exactly."""
    cid = (m.get("payload") or {}).get("case_id")
    if m["move_type"] != "client" or not cid:
        return None
    r = q1(conn, "SELECT organization_id FROM competitor_cases WHERE id::text=%s", (str(cid),))
    return str(r["organization_id"]) if r and r["organization_id"] else None


def has_signal(conn: Conn, org: str, now: datetime) -> bool:
    """An independent buyer-side signal of the account's own (not the rival's claim) in the last SIGNAL_DAYS."""
    return q1(conn, "SELECT 1 FROM signals WHERE organization_id=%s AND status='active' AND effective_from >= %s LIMIT 1",
              (org, now - timedelta(days=SIGNAL_DAYS))) is not None


def plan(conn: Conn, m: dict[str, Any], now: datetime) -> dict[str, Any]:
    """The action, unknowns and account for one move. Pure apart from two small lookups (the case's account, the account's signals)."""
    payload = m.get("payload") or {}
    org = _account(conn, m)
    action = ACTION_FOR.get(m["move_type"], "investigate")
    unknowns: list[str] = []
    if m["grade"] != "official":
        unknowns.append("source_reported" if m["grade"] == "reported" else "source_estimate")
    if len(m["happened_on"] or "") < 10:
        unknowns.append("date_imprecise")
    if not (m.get("so_what") or "").strip():
        unknowns.append("no_so_what")
    if m["move_type"] == "client":
        if payload.get("delisted"):
            unknowns.append("work_may_continue")             # a case study taken down says nothing certain about the work itself
        else:
            unknowns.append("relationship_unconfirmed")       # the rival's own claim; it may be old or over
        if org:
            if has_signal(conn, org, now):
                action = "monitor" if payload.get("delisted") else "account_research"
            else:
                unknowns.append("no_buyer_signal")            # no independent sign the client is buying: research waits for one
        else:
            unknowns.append("not_our_account")
    return {"action_type": action, "unknowns": unknowns, "organization_id": org}


def wanted(conn: Conn, m: dict[str, Any]) -> bool:
    return m["status"] == "confirmed" and (int(m["impact"]) >= 2 or _account(conn, m) is not None)


def from_move(conn: Conn, move_id: str, *, now: datetime | None = None) -> str | None:
    """Make the card for a confirmed move when it deserves one and has none. Returns the new card's id, or None."""
    now = now or datetime.now(timezone.utc)
    m = q1(conn, "SELECT * FROM competitor_moves WHERE id::text=%s", (str(move_id),))
    if not m or not wanted(conn, m):
        return None
    p = plan(conn, m, now)
    r = conn.execute("INSERT INTO competitor_cards(move_id, competitor_key, action_type, unknowns, organization_id, rule_version, created_at, expires_at) "
                     "VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (move_id) DO NOTHING RETURNING id",
                     (m["id"], m["competitor_key"], p["action_type"], p["unknowns"], p["organization_id"], RULE_VERSION, now,
                      now + timedelta(days=TTL_DAYS))).fetchone()
    return str(r["id"]) if r else None


def move_dismissed(conn: Conn, move_id: str, actor: str) -> int:
    """A confirmed move later dismissed: its card, if still only proposed, is dismissed with it. Accepted or closed cards are kept."""
    return conn.execute("UPDATE competitor_cards SET state='dismissed', decided_by=%s, decided_at=now(), outcome='The move behind it was dismissed' "
                        "WHERE move_id::text=%s AND state='proposed'", (actor, str(move_id))).rowcount


def backfill(conn: Conn, *, now: datetime | None = None) -> int:
    """Cards for recent confirmed moves that have none (moves confirmed before cards existed, or by a path that did not make one). DB only."""
    now = now or datetime.now(timezone.utc)
    made = 0
    for m in qa(conn, "SELECT m.id FROM competitor_moves m LEFT JOIN competitor_cards k ON k.move_id=m.id "
                      "WHERE m.status='confirmed' AND k.id IS NULL AND coalesce(m.reviewed_at, m.created_at) >= %s AND m.happened_on >= %s "
                      "ORDER BY coalesce(m.reviewed_at, m.created_at) DESC LIMIT 500",
                      (now - timedelta(days=BACKFILL_DAYS), (now - timedelta(days=HAPPENED_DAYS)).strftime("%Y-%m"))):
        if from_move(conn, str(m["id"]), now=now):
            made += 1
    return made


def _out(r: dict[str, Any], now: datetime, mine: dict[str, str], votes: dict[str, dict[str, int]]) -> dict[str, Any]:
    cid = str(r["id"])
    expired = r["state"] == "proposed" and r["expires_at"] <= now
    return {
        "id": cid, "competitor": r["competitor_key"], "name": r["name"], "state": "expired" if expired else r["state"],
        "changed": {"headline": r["headline"], "type": r["move_type"], "detail": r["detail"]},
        "evidence": [{"url": r["source_url"], "grade": r["grade"], "date": r["happened_on"]}],
        "why": r["so_what"], "impact": r["impact"], "unknowns": list(r["unknowns"] or []), "action": r["action_type"],
        "account": {"id": str(r["organization_id"]), "name": r["org_name"]} if r.get("org_visible") and r["organization_id"] else None,
        "owner": r["owner"], "outcome": r["outcome"], "decidedBy": r["decided_by"],
        "decidedAt": r["decided_at"].isoformat() if r["decided_at"] else None,
        "createdAt": r["created_at"].isoformat(), "expiresAt": r["expires_at"].isoformat(),
        "myVote": mine.get(cid), "votes": votes.get(cid, {}), "ruleVersion": r["rule_version"],
    }


def cards(conn: Conn, scope_sql: str, scope_args: list[Any], *, reviewer: str, state: str | None = None, key: str | None = None,
          limit: int = 50, now: datetime | None = None) -> dict[str, Any]:
    """Cards newest first. ``scope_sql`` is org_scope_sql(p, "k.organization_id"). The named account is shown only to people whose account scope includes it; the card itself is not account
    data (it is the rival's public move) so it is shown either way. ``state`` 'open' means proposed and not expired, or accepted."""
    now = now or datetime.now(timezone.utc)
    where, args = ["TRUE"], []
    if key:
        where.append("k.competitor_key=%s")
        args.append(key)
    if state == "open":
        where.append("((k.state='proposed' AND k.expires_at > %s) OR k.state='accepted')")
        args.append(now)
    elif state == "expired":
        where.append("k.state='proposed' AND k.expires_at <= %s")
        args.append(now)
    elif state in STATES:
        where.append("k.state=%s" + (" AND k.expires_at > %s" if state == "proposed" else ""))
        args += [state] + ([now] if state == "proposed" else [])
    rows = qa(conn, f"SELECT k.*, m.headline, m.move_type, m.detail, m.so_what, m.source_url, m.grade, m.happened_on, m.impact, c.name, "
                    f"o.display_name AS org_name, (k.organization_id IS NOT NULL AND ({scope_sql})) AS org_visible "
                    f"FROM competitor_cards k JOIN competitor_moves m ON m.id=k.move_id JOIN competitors c ON c.key=k.competitor_key "
                    f"LEFT JOIN organizations o ON o.id=k.organization_id WHERE {' AND '.join(where)} "
                    f"ORDER BY (k.state='accepted') DESC, m.impact DESC, k.created_at DESC LIMIT %s",
              [*scope_args, *args, limit])
    ids = [str(r["id"]) for r in rows]
    mine, votes = {}, {}
    if ids:
        for v in qa(conn, "SELECT target_id, judgement, reviewer FROM feedback WHERE target_type='competitor_card' AND target_id = ANY(%s)", (ids,)):
            votes.setdefault(v["target_id"], {}).setdefault(v["judgement"], 0)
            votes[v["target_id"]][v["judgement"]] += 1
            if v["reviewer"] == reviewer:
                mine[v["target_id"]] = v["judgement"]
    counts = {r["state"]: int(r["n"]) for r in qa(conn, "SELECT CASE WHEN state='proposed' AND expires_at <= %s THEN 'expired' ELSE state END AS state, "
                                                        "count(*) AS n FROM competitor_cards GROUP BY 1", (now,))}
    return {"items": [_out(r, now, mine, votes) for r in rows], "counts": counts, "ruleVersion": RULE_VERSION,
            "note": "Cards come only from confirmed, sourced moves. They never contact anyone or change the CRM; an owner decides."}


def decide(conn: Conn, card_id: str, *, state: str, actor: str, outcome: str | None = None) -> dict[str, Any]:
    """Accept (the actor becomes owner), close as done (an outcome is required) or dismiss. Closed and dismissed cards stay closed."""
    if state not in ("accepted", "done", "dismissed"):
        raise CardError("unknown state")
    k = q1(conn, "SELECT * FROM competitor_cards WHERE id::text=%s FOR UPDATE", (card_id,))
    if not k:
        raise KeyError(card_id)
    if k["state"] in ("done", "dismissed"):
        raise CardError("this card is already closed")
    if state == "done" and not (outcome or "").strip():
        raise CardError("say what was done before closing the card")
    owner = k["owner"] or (actor if state in ("accepted", "done") else None)
    conn.execute("UPDATE competitor_cards SET state=%s, owner=%s, outcome=%s, decided_by=%s, decided_at=now() WHERE id=%s",
                 (state, owner, (outcome or "").strip()[:500] or k["outcome"], actor, k["id"]))
    return {"before": {"state": k["state"], "owner": k["owner"]}, "after": {"state": state, "owner": owner}}


def vote(conn: Conn, card_id: str, *, verdict: str, reviewer: str, note: str | None = None) -> None:
    """One vote per person per card: a new vote replaces the person's earlier one. Changes nothing on the card itself."""
    if verdict not in VERDICTS:
        raise CardError("unknown verdict")
    k = q1(conn, "SELECT id, rule_version FROM competitor_cards WHERE id::text=%s", (card_id,))
    if not k:
        raise KeyError(card_id)
    conn.execute("DELETE FROM feedback WHERE target_type='competitor_card' AND target_id=%s AND reviewer=%s", (str(k["id"]), reviewer))
    conn.execute("INSERT INTO feedback(target_type, target_id, reviewer, judgement, note, rule_id, rule_version) VALUES ('competitor_card',%s,%s,%s,%s,%s,%s)",
                 (str(k["id"]), reviewer, verdict, (note or "").strip()[:300] or None, "competitor_card", k["rule_version"]))


def quality(conn: Conn) -> dict[str, Any]:
    """How cards are received, per action type: votes by verdict and how many were accepted, done or dismissed. For tuning ACTION_FOR."""
    by: dict[str, dict[str, int]] = {}
    for r in qa(conn, "SELECT k.action_type, f.judgement, count(*) AS n FROM feedback f JOIN competitor_cards k ON k.id::text=f.target_id "
                      "WHERE f.target_type='competitor_card' GROUP BY 1, 2"):
        by.setdefault(r["action_type"], {})[r["judgement"]] = int(r["n"])
    for r in qa(conn, "SELECT action_type, state, count(*) AS n FROM competitor_cards GROUP BY 1, 2"):
        by.setdefault(r["action_type"], {})[r["state"]] = int(r["n"])
    return {"byAction": by, "ruleVersion": RULE_VERSION}
