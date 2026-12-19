"""Saved searches with alerts (migration 0141). A person saves the filters of Tenders or Buying signals, follows a competitor, or switches on
a built-in alert; the scheduler lane ``saved_search_alerts`` then tells them, by email or Slack, about what is NEW for it.

* What a saved search holds: ``filters``, the page's own address (URL) state, so opening it is navigating to the page with it; and ``query``,
  the request the page sends with those filters. Matching runs that request through the page's own code (``tender_sector.icp_matches`` /
  ``tenders.open_tenders`` for Tenders, ``api.buying_signals.buying_signals`` for Buying signals, ``competitors.confirmed_moves`` for a
  followed rival, ``renewals.ending_soon`` for contracts ending), as that person, with their own access. No filter logic is repeated here.
* New: what was already there at the first check is recorded as the starting point ('baseline') and never alerted. After that, an item is
  alerted at most once per saved search (``saved_search_alerts``, primary key per search and item).
* Cadence: instant (the next scheduler tick, every few minutes), daily or weekly. Channel: email, Slack (a direct message from the app's bot)
  or none (saved only). Alerts go to the person who saved the search, never to anyone else, and only when they chose a channel.
* Sending: one message per person and channel with everything new. Rows are claimed ('sending') and committed BEFORE the message leaves, and no
  transaction is open during the network call (``competitor_watch.guarded``). A send that provably never left is tried again on later ticks
  (at most MAX_ATTEMPTS); any other failure is recorded and the items are not tried again, so nothing is ever sent twice.
* Evidence and inference stay apart in the message: a rival move a rule published without review says so, an assumed contract end says it is
  assumed, a signal from the person's own workbooks says the platform has not checked it, a tender's fit is the AI summary's assessment.
* No external call on a read: the API only stores and lists. Only the lane sends."""
from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Callable
from urllib.parse import urlencode

import httpx

from .access import Principal, org_scope_sql, principal_from_row
from .db import Conn, jb, q1, qa

log = logging.getLogger("ri.saved_searches")

LANE_KEY = "saved_search_alerts"
KINDS = ("tenders", "signals", "competitor", "renewals")
CHANNELS = ("email", "slack", "none")
CADENCES = ("instant", "daily", "weekly")
CADENCE_S = {"instant": 0, "daily": 86400, "weekly": 7 * 86400}
SLACK_S = 60                       # a check that falls due just after a tick still counts as due at that tick
MAX_PER_USER = 50
CHECKS_PER_TICK = 60               # the lane checks at most this many saved searches per tick; the rest wait for the next
ITEMS_SHOWN = 10                   # per saved search in one message; the rest are counted, with a link to the page
MAX_ATTEMPTS = 3
PENDING_DAYS = 7                   # an alert that could not be sent for a week (no sender, channel switched off) is dropped
SENDING_STALE = timedelta(hours=1)  # a claim older than this means the worker stopped mid-send: it may have gone, so it is never sent again
PAGE = {"tenders": "/tenders", "signals": "/signals", "renewals": "/renewals"}


class NotAllowed(Exception):
    """The person may not read this kind of list (their role changed since they saved it)."""


class InvalidSearch(ValueError):
    pass


# ------------------------------------------------------------------ the built-in alerts (off until a person switches one on)
BUILTINS: dict[str, dict[str, Any]] = {
    "wrote_to_us": {
        "kind": "signals", "name": "A company wrote to us", "cadence": "instant",
        "what": "A company on our lists wrote to us: a Pipedrive deal entered the stage that means they asked (signal REL-07).",
        "filters": {"rule": "REL-07", "days": "30", "evidence": "all"}, "query": {"rule": "REL-07", "days": "30", "research": "false"}},
    "icp_tender": {
        "kind": "tenders", "name": "New tender in our sectors", "cadence": "daily",
        "what": "A new open tender for software work from a buyer in our ICP sectors (banks, insurers, payments, lenders, markets), in our markets.",
        "filters": {"who": "icp", "fit": "any"}, "query": {"group": "icp", "region": "core", "min_days": "3", "sort": "newest"}},
    "competitor_trouble": {
        "kind": "signals", "name": "A competitor in trouble at one of our accounts", "cadence": "daily",
        "what": "A competitor that supplies one of our accounts is in trouble (signal SRC-09). Background for timing only: never name the rival to the client.",
        "filters": {"rule": "SRC-09", "days": "30", "evidence": "all"}, "query": {"rule": "SRC-09", "days": "30", "research": "false"}},
    "contract_ending": {
        "kind": "renewals", "name": "A public contract ending within 12 months at an account", "cadence": "weekly",
        "what": "A public IT contract at one of our accounts probably ends within 12 months (official award notices; the end date is worked out, "
                "and assumed at 36 months when the notice states no term).",
        "filters": {}, "query": {"months": "12"}},
}


# ------------------------------------------------------------------ checking what a page sent
_TENDER_RULES: dict[str, Any] = {
    "group": r"^(|icp|all|banks|insurers|payments|lending|markets|software|commerce|specialist|other)$",
    "region": r"^(|core|uk|dach|nordics|poland|europe|international)$", "country": r"^(|[A-Z]{2})$", "fit": r"^(|strong|possible)$",
    "work_type": r"^(|software_development|maintenance_support|consulting|licences_products|infrastructure_hardware|data_ai|testing_qa|other)$",
    "status": r"^(|new|changed)$", "sort": r"^(deadline|fit|value|newest)$", "buyer": r"^(|finance|public)$",
    "sector": r"^(|icp|finance|banking|financial_services|other_icp|not_icp)$", "q": 120,
    "min_days": (int, 0, 60), "max_days": (int, 0, 365), "min_value": (float, 0, 1e12),
}


def _signal_rules() -> dict[str, Any]:
    from .api.buying_signals import ALL_FAMILIES, DISCOVERED_DAYS, SORTS
    return {"days": (int, 7, 365), "region": r"^(|uk|dach|nordics|poland|europe|international)$", "q": 120, "rule": r"^(|[A-Z]{3}-\d{2})$",
            "family": f"^(|{'|'.join(ALL_FAMILIES)})$", "sort": f"^({'|'.join(SORTS)})$", "verdict": r"^(|core)$",
            "sector": r"^(|banks|insurers|payments|lending|markets|software|commerce|specialist|other)$",
            "discovered": (int, 0, DISCOVERED_DAYS), "research": r"^(true|false)$"}


def _checked(query: dict[str, Any], rules: dict[str, Any]) -> dict[str, Any]:
    """The query's known parameters, each checked like the page's API checks it. Unknown ones (page, limit, view) are dropped."""
    out: dict[str, Any] = {}
    for k, v in (query or {}).items():
        rule = rules.get(k)
        if rule is None or v is None:
            continue
        v = str(v).strip()
        if isinstance(rule, int):
            if len(v) > rule:
                raise InvalidSearch(f"{k} is too long")
            out[k] = v
        elif isinstance(rule, tuple):
            typ, lo, hi = rule
            try:
                n = typ(v)
            except ValueError:
                raise InvalidSearch(f"{k} is not a number")
            if not lo <= n <= hi:
                raise InvalidSearch(f"{k} is out of range")
            out[k] = n
        else:
            if not re.match(rule, v):
                raise InvalidSearch(f"{k} has a value the page does not use")
            out[k] = v
    return out


def clean_filters(filters: Any) -> dict[str, str]:
    """The page's address state: short plain keys and values, used only to build the link back to the page."""
    if not isinstance(filters, dict) or len(filters) > 30:
        raise InvalidSearch("filters must be the page's address parameters")
    out = {}
    for k, v in filters.items():
        if not re.match(r"^[a-z_]{1,40}$", str(k)) or v is None or len(str(v)) > 200:
            raise InvalidSearch("filters must be the page's address parameters")
        out[str(k)] = str(v)
    return out


def clean_query(conn: Conn, kind: str, query: Any) -> dict[str, Any]:
    if kind not in KINDS:
        raise InvalidSearch("unknown kind")
    if not isinstance(query, dict):
        raise InvalidSearch("query must be an object")
    if kind == "tenders":
        return _checked(query, _TENDER_RULES)
    if kind == "signals":
        return _checked(query, _signal_rules())
    if kind == "renewals":
        return _checked(query, {"months": (int, 1, 36)})
    firm = str(query.get("firm") or "")
    if not re.match(r"^[a-z0-9][a-z0-9-]{1,59}$", firm) or not q1(conn, "SELECT 1 FROM competitors WHERE key=%s AND NOT is_us AND retired_at IS NULL", (firm,)):
        raise InvalidSearch("no such competitor")
    return {"firm": firm}


def allowed(p: Principal, kind: str) -> bool:
    """The same permissions as the pages."""
    return {"tenders": p.can("today.read") or p.can("explorer.read"), "signals": p.can("accounts.read"),
            "competitor": p.can("competitors.read"), "renewals": p.can("accounts.read")}.get(kind, False)


def link(kind: str, filters: dict[str, Any], query: dict[str, Any]) -> str:
    """The app page a saved search opens: its page with the saved address state."""
    if kind == "competitor":
        return f"/competitors/rival/{query.get('firm', '')}?tab=moves"
    qs = urlencode({k: v for k, v in (filters or {}).items() if v not in (None, "")})
    return PAGE[kind] + (f"?{qs}" if qs else "")


# ------------------------------------------------------------------ what a saved search matches now (the pages' own code)
def _short(v: Any, n: int = 200) -> str:
    return " ".join(str(v or "").split())[:n]


def _tender_items(conn: Conn, p: Principal, q: dict[str, Any]) -> list[dict[str, Any]]:
    from .tender_sector import icp_matches
    from .tenders import open_tenders
    common = {k: q[k] for k in ("region", "min_days", "max_days", "min_value", "fit", "work_type") if k in q}
    if q.get("group"):
        rows = icp_matches(conn, p, q=q.get("q", ""), view=q["group"], country=q.get("country", ""), status=q.get("status", ""),
                           sort=q.get("sort", "fit"), **{"region": "", **common})
    else:
        rows = open_tenders(conn, p, q=q.get("q", ""), buyer=q.get("buyer", ""), sector=q.get("sector", ""), sort=q.get("sort", "deadline"),
                            limit=100_000, offset=0, hydrated=False, **common)["items"]
    out = []
    for i in rows:
        where = " · ".join(x for x in (i.get("buyer"), i.get("country"), f"closes in {i['days_left']} days" if i.get("days_left") is not None else None) if x)
        out.append({"id": str(i["id"]), "title": _short(i.get("title") or "Untitled notice"), "line": where, "url": i.get("url"),
                    "link": f"/accounts/{i['account']['id']}" if i.get("account") else None, "note": None})
    return out


def _signal_items(conn: Conn, p: Principal, q: dict[str, Any]) -> list[dict[str, Any]]:
    from .api.buying_signals import buying_signals
    from .research_signals import ORIGIN
    args = {k: q[k] for k in ("days", "region", "q", "rule", "family", "sort", "verdict", "sector", "discovered") if k in q}
    page = buying_signals(conn, p, pulse=False, research=q.get("research", "true") != "false", **args)
    names = {k["rule_id"]: k["name"] for k in page.get("kinds", [])}
    rule, family = q.get("rule") or "", q.get("family") or ""
    out = []
    for c in page["companies"]:
        org = c["organization"]
        for s in c["signals"]:
            if (rule and s["rule_id"] != rule) or (family and s["rule_id"][:3] != family):
                continue          # the page puts the picked kind first and shows the company's other signals after it: those are not this search's news
            ev = s.get("evidence") or {}
            out.append({"id": str(s["id"]), "title": _short(f"{org.get('name') or 'A company'}: {names.get(s['rule_id'], s['rule_id'])}"),
                        "line": _short(s.get("summary_en") or s.get("summary"), 280), "url": ev.get("url"), "link": f"/accounts/{org['id']}",
                        "note": "From your own research workbooks; the platform has not checked it." if s.get("origin") == ORIGIN else None})
    return out


def _competitor_items(conn: Conn, p: Principal, q: dict[str, Any]) -> list[dict[str, Any]]:
    from .competitors import confirmed_moves
    name = (q1(conn, "SELECT name FROM competitors WHERE key=%s", (q["firm"],)) or {}).get("name") or q["firm"]
    out = []
    for m in confirmed_moves(conn, q["firm"]):
        notes = []
        if m["auto"]:
            notes.append("Published by a rule; no person has reviewed it yet.")
        if m.get("sowhat"):
            notes.append(f"For us (our assessment): {_short(m['sowhat'], 240)}")
        out.append({"id": m["id"], "title": _short(f"{name}: {m['headline']}"), "line": f"{m['date']} · {str(m['type']).replace('_', ' ')} · {m['grade']}",
                    "url": m.get("source"), "link": f"/competitors/rival/{q['firm']}?tab=moves", "note": " ".join(notes) or None})
    return out


def _renewal_items(conn: Conn, p: Principal, q: dict[str, Any]) -> list[dict[str, Any]]:
    from .renewals import ending_soon
    rows = [r for r in ending_soon(conn, months=int(q.get("months", 12)), limit=1000) if r["buyer_org_id"] and r["on_lists"]]
    if not rows:
        return []
    where, args = org_scope_sql(p, "o.id")
    mine = {str(r["id"]) for r in qa(conn, f"SELECT o.id FROM organizations o WHERE o.id = ANY(%s::uuid[]) AND ({where})",      # noqa: S608
                                     [sorted({r["buyer_org_id"] for r in rows}), *args])}
    out = []
    for r in rows:
        if r["buyer_org_id"] not in mine:
            continue
        basis = "end date from the stated term" if r["end_basis"] == "stated" else "end date assumed: the notice states no term, 36 months used"
        won = f" · won by {', '.join(r['winners'][:3])}" if r.get("winners") else ""
        out.append({"id": str(r["notice_id"]), "title": _short(f"{r['buyer_name'] or 'A buyer'}: {r['title'] or 'IT contract'}"),
                    "line": f"ends about {r['expected_end']} ({basis}){won}", "url": r.get("official_url"), "link": f"/accounts/{r['buyer_org_id']}",
                    "note": None})
    return out


MATCHERS: dict[str, Callable[[Conn, Principal, dict[str, Any]], list[dict[str, Any]]]] = {
    "tenders": _tender_items, "signals": _signal_items, "competitor": _competitor_items, "renewals": _renewal_items}


def matches(conn: Conn, user: dict[str, Any], search: dict[str, Any]) -> list[dict[str, Any]]:
    """Everything the saved search lists now, as its owner sees it."""
    p = principal_from_row(user)
    if not allowed(p, search["kind"]):
        raise NotAllowed(search["kind"])
    return MATCHERS[search["kind"]](conn, p, dict(search["query"] or {}))


# ------------------------------------------------------------------ the lane: find what is new (no network)
def due(conn: Conn, now: datetime, limit: int = CHECKS_PER_TICK) -> list[dict[str, Any]]:
    return qa(conn, """
        SELECT s.* FROM saved_searches s JOIN users u ON u.id = s.user_id AND u.active
        WHERE s.enabled AND s.channel <> 'none'
          AND (s.last_checked_at IS NULL OR s.last_checked_at <= %s - make_interval(secs => CASE s.cadence WHEN 'instant' THEN 0
               WHEN 'daily' THEN %s ELSE %s END) + make_interval(secs => %s))
        ORDER BY s.last_checked_at NULLS FIRST, s.created_at LIMIT %s""", (now, CADENCE_S["daily"], CADENCE_S["weekly"], SLACK_S, limit))


def check(conn: Conn, search: dict[str, Any], now: datetime) -> int:
    """Record what is new for one saved search (in the caller's transaction). The first check takes what is there as the starting point.
    Returns how many items are new."""
    user = q1(conn, "SELECT * FROM users WHERE id=%s", (search["user_id"],))
    items = matches(conn, user, search)
    first = search["last_checked_at"] is None
    new = 0
    for it in items:
        row = conn.execute(
            "INSERT INTO saved_search_alerts(saved_search_id, item_id, status, item, found_at) VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING 1",
            (search["id"], it["id"], "baseline" if first else "pending", None if first else jb({k: it.get(k) for k in ("title", "line", "url", "link", "note")}), now)).fetchone()
        new += bool(row) and not first
    conn.execute("UPDATE saved_searches SET last_checked_at=%s, last_error=NULL WHERE id=%s", (now, search["id"]))
    return new


def find_new(conn: Conn, now: datetime) -> dict[str, int]:
    """Check every saved search that is due, each in its own committed transaction."""
    out = {"checked": 0, "new": 0, "check_failed": 0}
    searches = due(conn, now)
    conn.commit()
    for s in searches:
        try:
            with conn.transaction():
                out["new"] += check(conn, s, now)
            out["checked"] += 1
        except Exception as exc:  # noqa: BLE001 - one saved search must not stop the others
            out["check_failed"] += 1
            err = "Your access no longer covers this list." if isinstance(exc, NotAllowed) else f"{type(exc).__name__}: {exc}"[:200]
            log.warning("saved search %s: check failed (%s)", s["id"], type(exc).__name__)
            with conn.transaction():
                conn.execute("UPDATE saved_searches SET last_checked_at=%s, last_error=%s WHERE id=%s", (now, err, s["id"]))
        conn.commit()
    return out


# ------------------------------------------------------------------ Slack direct messages from the app's bot
SLACK_API = "https://slack.com/api/"
TRANSPORT: httpx.BaseTransport | None = None        # tests put a fake Slack here


class SlackNotDelivered(RuntimeError):
    """Slack refused before anything was posted (unknown person, bad token): safe to try again later."""


class SlackDmSink:
    """A direct message to the person, from the Slack bot (SLACK_BOT_TOKEN, scopes chat:write and users:read.email). Finds the person by
    their app email address; nothing is posted to a channel."""
    channel = "slack"

    def __init__(self, token: str, transport: httpx.BaseTransport | None = None):
        self.token, self.transport = token, transport

    def _call(self, c: httpx.Client, method: str, **payload: Any) -> dict[str, Any]:
        r = c.post(SLACK_API + method, data=payload if method == "users.lookupByEmail" else None, json=None if method == "users.lookupByEmail" else payload,
                   headers={"Authorization": f"Bearer {self.token}"})
        data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        if not data.get("ok"):
            raise (SlackNotDelivered if method == "users.lookupByEmail" else RuntimeError)(f"slack {method}: {data.get('error') or r.status_code}")
        return data

    def send_message(self, recipient: str, subject: str, text: str, html: str | None = None) -> None:
        with httpx.Client(timeout=15, transport=self.transport or TRANSPORT) as c:
            user = self._call(c, "users.lookupByEmail", email=recipient)["user"]["id"]
            self._call(c, "chat.postMessage", channel=user, text=f"*{slack_escape(subject)}*\n{slack_escape(text)}", unfurl_links=False)


def slack_escape(t: str) -> str:
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ------------------------------------------------------------------ the message
def compose(groups: list[dict[str, Any]], base: str) -> dict[str, str]:
    """One message for one person: each saved search with its new items (ITEMS_SHOWN at most, then a count and the page)."""
    base = (base or "").rstrip("/")
    total = sum(len(g["items"]) for g in groups)
    subject = (f"{groups[0]['name']}: {total} new" if len(groups) == 1 else f"{total} new in your saved searches")
    lines: list[str] = []
    for g in groups:
        lines.append(f"{g['name']} ({len(g['items'])} new)")
        for it in g["items"][:ITEMS_SHOWN]:
            lines.append(f"  - {it.get('title') or 'Untitled'}")
            if it.get("line"):
                lines.append(f"    {it['line']}")
            if it.get("note"):
                lines.append(f"    {it['note']}")
            src = it.get("url") if str(it.get("url") or "").startswith(("https://", "http://")) else None
            if src:
                lines.append(f"    Source: {src}")
            elif it.get("link") and base:
                lines.append(f"    {base}{it['link']}")
        rest = len(g["items"]) - ITEMS_SHOWN
        lines.append(f"  {'And ' + str(rest) + ' more. ' if rest > 0 else ''}Open the list: {base}{g['link']}" if base else
                     (f"  And {rest} more on the page." if rest > 0 else ""))
        lines.append("")
    lines.append("You get this because you saved these searches with alerts on. Change or stop them under My connections, My alerts"
                 + (f": {base}/connections#alerts" if base else "."))
    return {"subject": f"Sales OS: {subject}", "text": "\n".join(x for x in lines if x is not None)}


# ------------------------------------------------------------------ the lane: send (claim, commit, send outside any transaction, record)
def _not_delivered(exc: Exception) -> bool:
    from .notify.daily_brief import not_delivered
    return isinstance(exc, SlackNotDelivered) or not_delivered(f"{type(exc).__name__}: {exc}")


def expire(conn: Conn, now: datetime) -> int:
    n = conn.execute("UPDATE saved_search_alerts SET status='failed', item=NULL, error='not sent within a week (no sender or alerts switched off)' "
                     "WHERE status='pending' AND found_at < %s", (now - timedelta(days=PENDING_DAYS),)).rowcount
    n += conn.execute("UPDATE saved_search_alerts SET status='failed', item=NULL, error='the send was interrupted; it may have gone, so it is not repeated' "
                      "WHERE status='sending' AND found_at < %s AND coalesce(sent_at, found_at) < %s", (now - SENDING_STALE, now - SENDING_STALE)).rowcount
    return n


def send_pending(conn: Conn, settings: Any, *, email: Any = None, slack: Any = None, now: datetime) -> dict[str, Any]:
    from .competitor_watch import guarded
    out: dict[str, Any] = {"sent": 0, "items_sent": 0, "send_failed": 0, "no_sender": 0}
    errors: list[str] = []
    with conn.transaction():
        out["expired"] = expire(conn, now)
    rows = qa(conn, """
        SELECT a.saved_search_id::text AS sid, a.item_id, s.user_id::text AS user_id, s.channel
        FROM saved_search_alerts a JOIN saved_searches s ON s.id = a.saved_search_id JOIN users u ON u.id = s.user_id AND u.active
        WHERE a.status = 'pending' AND s.enabled AND s.channel IN ('email', 'slack')
        ORDER BY s.user_id, s.channel""")
    conn.commit()
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in rows:
        groups.setdefault((r["user_id"], r["channel"]), []).append(r)
    for (user_id, channel), keys in groups.items():
        user = q1(conn, "SELECT * FROM users WHERE id=%s", (user_id,))
        if channel == "email":
            from .connections import gmail_send
            sink = gmail_send.sink_for(conn, settings, user) or email
        else:
            sink = slack
        if sink is None:
            out["no_sender"] += 1
            conn.commit()
            continue                       # they wait (at most PENDING_DAYS) for a sender to be set up
        # claim: only this tick may send these rows; committed before the message leaves
        with conn.transaction():
            claimed = qa(conn, """
                UPDATE saved_search_alerts a SET status='sending', attempts=a.attempts+1, sent_at=%s
                FROM saved_searches s WHERE s.id = a.saved_search_id AND a.status='pending'
                  AND (a.saved_search_id::text, a.item_id) IN (SELECT * FROM unnest(%s::text[], %s::text[]))
                RETURNING a.saved_search_id::text AS sid, a.item_id, a.item, a.attempts, s.name, s.kind, s.filters, s.query, s.created_at""",
                         (now, [k["sid"] for k in keys], [k["item_id"] for k in keys]))
        conn.commit()
        if not claimed:
            continue
        by_search: dict[str, dict[str, Any]] = {}
        for c in sorted(claimed, key=lambda c: (c["created_at"], c["sid"])):
            g = by_search.setdefault(c["sid"], {"name": c["name"], "link": link(c["kind"], c["filters"], c["query"]), "items": []})
            g["items"].append(c["item"] or {})
        msg = compose(list(by_search.values()), getattr(settings, "public_url", None) or "")
        sids, iids = [c["sid"] for c in claimed], [c["item_id"] for c in claimed]
        try:
            guarded(conn, sink.send_message)(user["email"], msg["subject"], msg["text"], None)
        except Exception as exc:  # noqa: BLE001 - recorded on the rows, the search and the lane
            err = f"{type(exc).__name__}: {exc}"[:200]
            retry = _not_delivered(exc)
            log.warning("saved search alerts: %s message not sent (%s)", channel, type(exc).__name__)
            with conn.transaction():
                conn.execute("""UPDATE saved_search_alerts SET status = CASE WHEN %s AND attempts < %s THEN 'pending' ELSE 'failed' END,
                                    item = CASE WHEN %s AND attempts < %s THEN item END, error=%s
                                WHERE status='sending' AND (saved_search_id::text, item_id) IN (SELECT * FROM unnest(%s::text[], %s::text[]))""",
                             (retry, MAX_ATTEMPTS, retry, MAX_ATTEMPTS, err, sids, iids))
                conn.execute("UPDATE saved_searches SET last_error=%s WHERE id = ANY(%s::uuid[])", (f"Alert not sent by {channel}: {err}"[:200], sorted(set(sids))))
            conn.commit()
            out["send_failed"] += 1
            errors.append(f"{channel}: {err}")
            continue
        with conn.transaction():
            conn.execute("""UPDATE saved_search_alerts SET status='sent', sent_at=%s, item=NULL, error=NULL
                            WHERE status='sending' AND (saved_search_id::text, item_id) IN (SELECT * FROM unnest(%s::text[], %s::text[]))""", (now, sids, iids))
            conn.execute("UPDATE saved_searches SET last_sent_at=%s, last_error=NULL WHERE id = ANY(%s::uuid[])", (now, sorted(set(sids))))
        conn.commit()
        out["sent"] += 1
        out["items_sent"] += len(claimed)
    out["errors"] = errors
    return out


def step(conn: Conn, settings: Any, *, email: Any = None, slack: Any = None, now: datetime | None = None) -> dict[str, Any]:
    """The scheduler lane: runs when due (every tick unless paused in Administration), outside run_maintenance's transaction because it sends.
    Records its figures, and any failure, on the lane."""
    from .scheduler import LANE, lane_due, lane_rows, record_lane
    now = now or datetime.now(timezone.utc)
    row = lane_rows(conn).get(LANE_KEY)
    conn.commit()
    if not lane_due(LANE[LANE_KEY], row, now):
        return {}
    found: dict[str, Any] = {}
    sent: dict[str, Any] = {"errors": []}
    error = None
    try:
        found = find_new(conn, now)
        sent = send_pending(conn, settings, email=email, slack=slack, now=now)
    except Exception as exc:  # noqa: BLE001 - the lane records it; scheduling goes on
        conn.rollback()
        error = f"{type(exc).__name__}: {exc}"[:200]
    errs = sent.pop("errors", [])
    figures = {**found, **sent}
    if error is None and (errs or found.get("check_failed")):
        error = "; ".join([*([f"{found['check_failed']} saved search check(s) failed"] if found.get("check_failed") else []), *errs])[:200]
    record_lane(conn, LANE_KEY, now, figures, error)
    conn.commit()
    out = {f"{LANE_KEY}_{k}": v for k, v in figures.items() if v}
    if error:
        out[f"{LANE_KEY}_error"] = error
    return out


# ------------------------------------------------------------------ for the API (database only)
def public(row: dict[str, Any], alerted: int = 0) -> dict[str, Any]:
    return {"id": str(row["id"]), "kind": row["kind"], "name": row["name"], "filters": row["filters"], "query": row["query"], "channel": row["channel"],
            "cadence": row["cadence"], "enabled": row["enabled"], "builtin": row["builtin"], "link": link(row["kind"], row["filters"], row["query"]),
            "created_at": row["created_at"], "last_checked_at": row["last_checked_at"], "last_sent_at": row["last_sent_at"],
            "last_error": row["last_error"], "alerted": alerted}


def mine(conn: Conn, user_id: str, kind: str | None = None) -> list[dict[str, Any]]:
    rows = qa(conn, """SELECT s.*, (SELECT count(*) FROM saved_search_alerts a WHERE a.saved_search_id=s.id AND a.status='sent') AS alerted
                       FROM saved_searches s WHERE s.user_id=%s AND (%s::text IS NULL OR s.kind=%s) ORDER BY s.created_at""", (user_id, kind, kind))
    return [public(r, int(r["alerted"])) for r in rows]


def create(conn: Conn, p: Principal, *, kind: str, name: str, filters: Any, query: Any, channel: str, cadence: str,
           builtin: str | None = None) -> dict[str, Any]:
    if kind not in KINDS:
        raise InvalidSearch("unknown kind")
    if not allowed(p, kind):
        raise NotAllowed(kind)
    if channel not in CHANNELS or cadence not in CADENCES:
        raise InvalidSearch("unknown channel or cadence")
    name = " ".join(str(name or "").split())[:120]
    if not name:
        raise InvalidSearch("a saved search needs a name")
    f, qy = clean_filters(filters or {}), clean_query(conn, kind, query or {})
    if (q1(conn, "SELECT count(*) AS n FROM saved_searches WHERE user_id=%s AND builtin IS NULL", (p.user_id,)) or {"n": 0})["n"] >= MAX_PER_USER and not builtin:
        raise InvalidSearch(f"You can keep up to {MAX_PER_USER} saved searches. Delete one first.")
    row = q1(conn, """INSERT INTO saved_searches(user_id, kind, name, filters, query, channel, cadence, builtin) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
             (p.user_id, kind, name, jb(f), jb(qy), channel, cadence, builtin))
    return public(row)


def get(conn: Conn, user_id: str, sid: str) -> dict[str, Any] | None:
    try:
        return q1(conn, "SELECT * FROM saved_searches WHERE id=%s AND user_id=%s", (sid, user_id))
    except Exception:  # noqa: BLE001  (a malformed id is simply not found)
        conn.rollback()
        return None


def update(conn: Conn, p: Principal, sid: str, *, name: str | None = None, channel: str | None = None, cadence: str | None = None,
           enabled: bool | None = None) -> dict[str, Any] | None:
    """Rename, or change channel, cadence or on/off, of one of the person's own saved searches. None when it is not theirs."""
    row = get(conn, p.user_id, sid)
    if not row:
        return None
    if channel is not None and channel not in CHANNELS or cadence is not None and cadence not in CADENCES:
        raise InvalidSearch("unknown channel or cadence")
    new_name = " ".join(str(name).split())[:120] if name is not None else row["name"]
    if not new_name:
        raise InvalidSearch("a saved search needs a name")
    # a changed channel or cadence keeps what was already seen: nothing old is alerted because of a setting
    out = q1(conn, """UPDATE saved_searches SET name=%s, channel=%s, cadence=%s, enabled=%s, updated_at=now() WHERE id=%s RETURNING *""",
             (new_name, channel or row["channel"], cadence or row["cadence"], row["enabled"] if enabled is None else enabled, sid))
    return public(out)


def delete(conn: Conn, user_id: str, sid: str) -> bool:
    row = get(conn, user_id, sid)
    if not row:
        return False
    conn.execute("DELETE FROM saved_searches WHERE id=%s", (sid,))
    return True


def builtin_catalogue(conn: Conn, p: Principal) -> list[dict[str, Any]]:
    """The built-in alerts this person may use, each with their own state (off until they switch it on)."""
    have = {r["builtin"]: r for r in qa(conn, "SELECT * FROM saved_searches WHERE user_id=%s AND builtin IS NOT NULL", (p.user_id,))}
    out = []
    for key, b in BUILTINS.items():
        if not allowed(p, b["kind"]):
            continue
        r = have.get(key)
        out.append({"key": key, "name": b["name"], "what": b["what"], "kind": b["kind"], "on": bool(r and r["enabled"]),
                    "channel": (r or {}).get("channel", "email"), "cadence": (r or {}).get("cadence", b["cadence"]),
                    "id": str(r["id"]) if r else None, "last_sent_at": (r or {}).get("last_sent_at"), "last_error": (r or {}).get("last_error")})
    return out


def switch_builtin(conn: Conn, p: Principal, key: str, *, on: bool, channel: str = "email", cadence: str | None = None) -> dict[str, Any]:
    """Switch one built-in alert on or off for this person. Switching it on records what is there now as the starting point (the first
    check does), so only what comes after is alerted; switching it off keeps its history, so switching it on again does not repeat items."""
    b = BUILTINS.get(key)
    if b is None:
        raise InvalidSearch("unknown alert")
    if not allowed(p, b["kind"]):
        raise NotAllowed(b["kind"])
    if channel not in CHANNELS or (cadence is not None and cadence not in CADENCES):
        raise InvalidSearch("unknown channel or cadence")
    row = q1(conn, "SELECT id FROM saved_searches WHERE user_id=%s AND builtin=%s", (p.user_id, key))
    if row:
        conn.execute("UPDATE saved_searches SET enabled=%s, channel=%s, cadence=%s, updated_at=now() WHERE id=%s",
                     (on, channel, cadence or b["cadence"], row["id"]))
    elif on:
        create(conn, p, kind=b["kind"], name=b["name"], filters=b["filters"], query=b["query"], channel=channel, cadence=cadence or b["cadence"], builtin=key)
    return next(x for x in builtin_catalogue(conn, p) if x["key"] == key)


def is_subscribed(conn: Conn, user_id: str) -> bool:
    return q1(conn, "SELECT 1 FROM daily_brief_subscriptions WHERE user_id=%s", (user_id,)) is not None


def set_subscribed(conn: Conn, user_id: str, on: bool) -> bool:
    """A person switches their own daily brief email on or off, on top of the addresses in RI_DAILY_BRIEF_TO."""
    if on:
        conn.execute("INSERT INTO daily_brief_subscriptions(user_id) VALUES (%s) ON CONFLICT DO NOTHING", (user_id,))
    else:
        conn.execute("DELETE FROM daily_brief_subscriptions WHERE user_id=%s", (user_id,))
    return on
