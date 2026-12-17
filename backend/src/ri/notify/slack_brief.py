"""The team brief in Slack: one post each working morning to the channel behind SLACK_WEBHOOK_URL with the open tenders worth a look, what
rivals did, and (Mondays) the market in a few numbers. It complements the per-person daily brief email; it never replaces it.

* Public facts and counts only: a tender is a public notice and a competitor move is a public fact. No account, deal, contact or CRM note is
  ever read, so the channel can be as wide as the company. The brief is built for a read-all principal because it holds nothing private.
* Evidence and inference stay apart: confirmed moves are listed as facts; moves nobody has reviewed yet are listed separately and labelled
  "not yet reviewed". The tender fit line is the AI summary's reason, marked as an assessment.
* Opt-in: it posts only when RI_SLACK_BRIEF_ENABLED is true and the webhook and the app's public address are set. From RI_SLACK_BRIEF_AT
  (default 08:00) in RI_SLACK_BRIEF_TZ (default Europe/Warsaw), Monday to Friday, once a day (notifications_sent, kind 'slack_brief').
  A day with nothing to say posts nothing. Monday looks back over the weekend (3 days), other days over the last day.
* Preview: `python -m ri.cli slack-brief` prints it; add `--send` to post it now (not recorded)."""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from ..access import Principal
from ..db import Conn, jb, q1, qa

log = logging.getLogger("ri.notify.slack_brief")

KIND = "slack_brief"
NEW_SHOWN = 5
CLOSING_SHOWN = 3
CLOSING_DAYS = 7
FACTS_SHOWN = 4
WAITING_SHOWN = 3
FIT_RANK = {"strong": 0, "possible": 1}
READER = Principal("slack-brief", "", "research_analyst", "", None, frozenset())      # sees every public notice; the brief reads no account data


@dataclass(frozen=True)
class Config:
    enabled: bool
    at: time
    tz: ZoneInfo
    days: frozenset[int]


def config(env: dict[str, str] | None = None) -> Config:
    env = os.environ if env is None else env
    try:
        hh, mm = (env.get("RI_SLACK_BRIEF_AT") or "08:00").split(":")
        at = time(int(hh), int(mm))
    except ValueError:
        at = time(8, 0)
    try:
        tz = ZoneInfo(env.get("RI_SLACK_BRIEF_TZ") or "Europe/Warsaw")
    except Exception:  # noqa: BLE001 - an unknown zone falls back to Warsaw
        tz = ZoneInfo("Europe/Warsaw")
    return Config((env.get("RI_SLACK_BRIEF_ENABLED") or "").lower() in ("1", "true", "yes"), at, tz, frozenset(range(5)))


def _fit(i: dict[str, Any]) -> dict[str, Any]:
    f = (i.get("summary") or {}).get("fit")
    return f if isinstance(f, dict) else {}


def _tender(i: dict[str, Any]) -> dict[str, Any]:
    f = _fit(i)
    s = i.get("summary") or {}
    return {"title": s.get("title_en") or i["title"], "buyer": i["buyer"], "country": i["country"], "days_left": i["days_left"],
            "deadline": i["deadline"], "value_eur": i["value_eur"], "fit": f.get("level"), "reason": f.get("reason"), "url": i["url"], "id": i["id"]}


def tenders(conn: Conn, now: datetime, days: int) -> dict[str, Any]:
    """Open tenders in our markets whose AI fit check says possible or strong: those published in the last `days` days, and the ones closing soon."""
    from ..tenders import open_tenders
    pool = open_tenders(conn, READER, region="core", fit="possible", min_days=3, limit=200, sort="fit")["items"]
    since = now - timedelta(days=days)
    fresh = [i for i in pool if i["published"] and i["published"] >= since]
    rank = lambda i: (FIT_RANK.get(_fit(i).get("level"), 2), -(i["value_eur"] if i["value_eur"] is not None else -1), i["days_left"])    # noqa: E731
    fresh.sort(key=rank)
    ids = {i["id"] for i in fresh[:NEW_SHOWN]}
    closing = sorted((i for i in pool if i["days_left"] <= CLOSING_DAYS and i["id"] not in ids), key=lambda i: (i["days_left"], rank(i)))
    return {"new": [_tender(i) for i in fresh[:NEW_SHOWN]], "new_total": len(fresh), "closing": [_tender(i) for i in closing[:CLOSING_SHOWN]],
            "closing_total": len(closing)}


def moves(conn: Conn, now: datetime, days: int) -> dict[str, Any]:
    since = now - timedelta(days=days)
    confirmed = qa(conn, """SELECT c.name, m.move_type, m.headline, m.so_what, m.source_url FROM competitor_moves m JOIN competitors c ON c.key = m.competitor_key
                            WHERE m.status = 'confirmed' AND coalesce(m.reviewed_by, '') <> 'seed' AND m.reviewed_at >= %s AND NOT c.is_us
                            ORDER BY m.impact DESC, m.reviewed_at DESC""", (since,))
    new = qa(conn, """SELECT c.name, m.move_type, m.headline, m.source_url, m.impact FROM competitor_moves m JOIN competitors c ON c.key = m.competitor_key
                      WHERE m.status = 'candidate' AND m.created_at >= %s AND NOT c.is_us AND c.retired_at IS NULL
                      ORDER BY m.impact DESC, m.created_at DESC""", (since,))
    waiting = q1(conn, "SELECT count(*) AS n FROM competitor_moves WHERE status = 'candidate'") or {}
    return {"confirmed": confirmed[:FACTS_SHOWN], "confirmed_total": len(confirmed), "unreviewed": new[:WAITING_SHOWN], "unreviewed_new": len(new),
            "waiting": int(waiting.get("n") or 0)}


def market(conn: Conn, now: datetime) -> dict[str, Any]:
    """Monday only: open IT offers in Poland and buying-signal counts by market (companies, never their names)."""
    from ..market_pulse import demand, job_market
    return {"jobs": job_market(conn, now), "demand": [r for r in demand(conn, READER, now)["regions"] if r["now"] or r["before"]]}


def compose(conn: Conn, now: datetime | None = None, cfg: Config | None = None) -> dict[str, Any]:
    cfg = cfg or config()
    now = now or datetime.now(timezone.utc)
    local = now.astimezone(cfg.tz)
    monday = local.weekday() == 0
    days = 3 if monday else 1
    d = {"date": local.date(), "weekday": local.strftime("%A"), "monday": monday, "tenders": tenders(conn, now, days), "moves": moves(conn, now, days),
         "market": market(conn, now) if monday else None}
    d["quiet"] = not (d["tenders"]["new"] or d["tenders"]["closing"] or d["moves"]["confirmed"] or d["moves"]["unreviewed"] or d["market"])
    return d


def _s(v: Any) -> str:
    """Slack control characters escaped, so a title cannot make a link or a mention."""
    return str(v or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").strip()


def _link(url: str | None, text: str) -> str:
    return f"<{url}|{_s(text)}>" if url and url.startswith("https://") else _s(text)


def _money(v: float | None) -> str:
    return "" if v is None else f" · ~€{v / 1e6:.1f}M" if v >= 1e6 else f" · ~€{round(v / 1e3):,}k"


def _tender_line(t: dict[str, Any]) -> str:
    when = "closes today" if t["days_left"] == 0 else f"closes in {t['days_left']} d"
    head = f"• {_link(t['url'], t['title'])}\n   {_s(t['buyer'])} · {_s(t['country'])} · {when}{_money(t['value_eur'])}"
    return head + (f"\n   _{'Strong' if t['fit'] == 'strong' else 'Possible'} fit (AI assessment):_ {_s(t['reason'])}" if t["reason"] else "")


def render(d: dict[str, Any], base: str) -> str:
    base = (base or "").rstrip("/")
    t, m = d["tenders"], d["moves"]
    out = [f"*Sales OS · {d['weekday']} {d['date'].strftime('%-d %b')}*"]
    if t["new"]:
        extra = f" (top {len(t['new'])} of {t['new_total']})" if t["new_total"] > len(t["new"]) else ""
        out += ["", f"*New tenders worth a look{extra}*", *[_tender_line(x) for x in t["new"]]]
    if t["closing"]:
        out += ["", "*Closing this week*", *[_tender_line(x) for x in t["closing"]]]
    if t["new"] or t["closing"]:
        out.append(f"<{base}/tenders|All tenders>")
    if m["confirmed"]:
        out += ["", f"*Competitor moves, confirmed{' (' + str(m['confirmed_total']) + ')' if m['confirmed_total'] > len(m['confirmed']) else ''}*"]
        for x in m["confirmed"]:
            out.append(f"• *{_s(x['name'])}*: {_link(x['source_url'], x['headline'])}" + (f"\n   So what: {_s(x['so_what'])}" if x["so_what"] else ""))
    if m["unreviewed"]:
        out += ["", f"*Competitor signals, not yet reviewed* ({m['unreviewed_new']} new, {m['waiting']} waiting in all)"]
        out += [f"• *{_s(x['name'])}*: {_link(x['source_url'], x['headline'])}" for x in m["unreviewed"]]
        out.append(f"<{base}/competitors/review|Review them>")
    elif m["confirmed"]:
        out.append(f"<{base}/competitors/moves|All moves>")
    mk = d["market"]
    if mk:
        out += ["", "*Market, this week*"]
        j = mk["jobs"]
        if j:
            ch = f", {j['change_4w']:+.0f}% in 4 weeks" if j.get("change_4w") is not None else ""
            out.append(f"• Open IT offers in Poland: {j['offers']:,}{ch}")
        if mk["demand"]:
            out.append("• Companies with a buying signal, last 90 days (vs the 90 before): " + ", ".join(f"{r['label']} {r['now']} ({r['before']})" for r in mk["demand"]))
        out.append(f"<{base}/market-trends|Market trends>")
    return "\n".join(out)


def _key(day: date) -> str:
    return f"{KIND}|{day.isoformat()}|slack"


def _record(conn: Conn, day: date, status: str, d: dict[str, Any], err: str | None = None) -> None:
    summary = {"new_tenders": len(d["tenders"]["new"]), "closing": len(d["tenders"]["closing"]), "confirmed": len(d["moves"]["confirmed"]),
               "unreviewed": len(d["moves"]["unreviewed"])}
    conn.execute("INSERT INTO notifications_sent(dedup_key, recipient, kind, channel, payload_summary, status, error) VALUES (%s,'#team',%s,'slack',%s,%s,%s) "
                 "ON CONFLICT (dedup_key) DO NOTHING", (_key(day), KIND, jb(summary), status, (err or "")[:200] or None))


def step(conn: Conn, sink: Any, base_url: str | None, now: datetime | None = None, cfg: Config | None = None) -> dict[str, Any]:
    """Called on every scheduler tick: posts once a working day from the send time, only when switched on."""
    cfg = cfg or config()
    now = now or datetime.now(timezone.utc)
    local = now.astimezone(cfg.tz)
    if not (cfg.enabled and sink and base_url) or local.weekday() not in cfg.days or local.time() < cfg.at:
        return {}
    if q1(conn, "SELECT 1 FROM notifications_sent WHERE dedup_key=%s", (_key(local.date()),)):
        return {}
    d = compose(conn, now, cfg)
    if d["quiet"]:
        _record(conn, local.date(), "skipped", d)
        return {"slack_brief": "skipped"}
    try:
        sink.send("#team", render(d, base_url))
        status, err = "sent", None
    except Exception as exc:  # noqa: BLE001 - recorded; tomorrow is a new day, and the scheduler goes on
        from ..sheets.client import ConnectorBlocked
        status, err = ("blocked" if isinstance(exc, ConnectorBlocked) else "failed"), f"{type(exc).__name__}: {exc}"
        log.warning("slack brief: not posted (%s)", type(exc).__name__)
    _record(conn, local.date(), status, d, err)
    return {"slack_brief": status}
