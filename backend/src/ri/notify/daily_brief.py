"""The daily brief: one email each working morning with the plan for the day, today's meetings, tenders, what changed on the person's
accounts, the market in a few lines, and how fresh the data is. Design: docs/plans/daily-brief-email-2026-12-06.md.

* Who gets it: ONLY the addresses in RI_DAILY_BRIEF_TO (comma-separated), and only when each is an active user of the app: the brief is
  worked out as that person, with their own access, so nobody sees more by email than in the app. Empty means nobody.
* When: from RI_DAILY_BRIEF_AT (default 07:30) local time in RI_DAILY_BRIEF_TZ (default Europe/Warsaw), Monday to Friday, once a day
  (notifications_sent, kind 'daily_brief'). A day with nothing to do and nothing new is recorded as 'skipped' and sends nothing.
* What: the Today page's own list (api/today.brief, read without counting as a visit), so the email and the app agree; meetings from the
  person's Google Calendar (connections/gcal_api, read live, never stored) and their Pipedrive activities due today; confirmed competitor
  moves; and the feeds that are late. English only.
* Privacy: account names, what happened and who to ask for, as on the Today page. Never an email address, a phone number, a CRM note or
  the text of a reply. Links lead into the app, which asks for sign-in.
* How: by email through RI_SMTP_* (competitor_digest.SmtpSink, plain text and HTML). Without a sender the brief can still be previewed
  (`python -m ri.cli daily-brief --preview <email>`, or "Preview" on the Connections page)."""
from __future__ import annotations

import html
import logging
import os
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from ..access import principal_from_row
from ..db import Conn, jb, q1, qa

log = logging.getLogger("ri.notify.daily_brief")

KIND = "daily_brief"
MINUTES = {"tender": 30, "reply": 10, "follow_up": 10, "signal": 15, "rival": 15}    # rough time per item in the plan
DEFAULT_MINUTES = 15
PLAN_SHOWN = 7
NEWS_SHOWN = 6
MOVES_SHOWN = 4
FREE_MAIL = {"gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "yahoo.com", "icloud.com", "wp.pl", "o2.pl", "onet.pl",
             "interia.pl", "proton.me", "protonmail.com"}
OWN_DOMAIN = "thecodest.co"
VERB = {"tender": "Bid or no bid", "reply": "Reply to", "follow_up": "Follow up with", "signal": "Reach out to", "rival": "Rival contract ending at"}


# ------------------------------------------------------------------ settings
@dataclass(frozen=True)
class Config:
    to: tuple[str, ...]
    at: time
    tz: ZoneInfo
    days: frozenset[int]          # Python weekdays, Monday = 0


def config(env: dict[str, str] | None = None) -> Config:
    env = os.environ if env is None else env
    to = tuple(dict.fromkeys(a.strip().lower() for a in (env.get("RI_DAILY_BRIEF_TO") or "").split(",") if "@" in a))
    try:
        hh, mm = (env.get("RI_DAILY_BRIEF_AT") or "07:30").split(":")
        at = time(int(hh), int(mm))
    except ValueError:
        at = time(7, 30)
    try:
        tz = ZoneInfo(env.get("RI_DAILY_BRIEF_TZ") or "Europe/Warsaw")
    except Exception:  # noqa: BLE001 - an unknown zone falls back to Warsaw
        tz = ZoneInfo("Europe/Warsaw")
    days = frozenset(range(5)) if (env.get("RI_DAILY_BRIEF_WEEKENDS") or "").lower() not in ("1", "true", "yes") else frozenset(range(7))
    return Config(to, at, tz, days)


def recipients(conn: Conn, cfg: Config) -> list[dict[str, Any]]:
    """Active users whose address is on the list. Anyone else on the list is ignored (and said so in the step's result)."""
    if not cfg.to:
        return []
    return qa(conn, "SELECT * FROM users WHERE active AND lower(email) = ANY(%s) ORDER BY email", (list(cfg.to),))


# ------------------------------------------------------------------ the parts
def _domain(addr: str) -> str:
    return addr.rsplit("@", 1)[-1].lower()


def _orgs_by_domain(conn: Conn, domains: set[str]) -> dict[str, dict[str, Any]]:
    if not domains:
        return {}
    rows = qa(conn, "SELECT id::text AS id, display_name AS name, lower(canonical_domain) AS d FROM organizations WHERE lower(canonical_domain) = ANY(%s)",
              (sorted(domains),))
    return {r["d"]: r for r in rows}


def calendar_today(conn: Conn, settings: Any, user: dict[str, Any], start: datetime, end: datetime) -> dict[str, Any]:
    """{"connected", "events", "error"}: the person's own Google Calendar for the day, read now. Each event names the companies in our
    database whose people are invited (by their email domain). A failure is said in the email, never hidden and never fatal."""
    from ..connections import store
    row = store.get(conn, str(user["id"]), "gcal")
    if not row or row["status"] == "disconnected" or not row.get("secret_enc"):
        return {"connected": False, "events": [], "error": None}
    if not (getattr(settings, "google_client_id", None) and getattr(settings, "google_client_secret", None)):
        return {"connected": True, "events": [], "error": "Google sign-in is not set up on the server."}
    from ..connections.gcal_api import CalendarClient
    from ..connections.gmail_api import GmailAuthError, GmailError
    try:
        token = store.secret(conn, settings.vault_key, str(user["id"]), "gcal")
        if not token:
            return {"connected": False, "events": [], "error": None}
        with CalendarClient(token, settings.google_client_id, settings.google_client_secret) as cal:
            events = cal.events(start, end)
    except GmailAuthError as exc:
        store.record_sync(conn, str(user["id"]), "gcal", datetime.now(timezone.utc), error=str(exc))
        return {"connected": True, "events": [], "error": "Google Calendar needs connecting again (Connections page)."}
    except (GmailError, Exception) as exc:  # noqa: BLE001 - the brief goes out without the calendar
        log.warning("daily brief: calendar not read (%s)", type(exc).__name__)
        return {"connected": True, "events": [], "error": "Google Calendar could not be read this morning."}
    store.record_sync(conn, str(user["id"]), "gcal", datetime.now(timezone.utc))
    doms = {_domain(a) for e in events for a in e.attendees} - FREE_MAIL - {OWN_DOMAIN}
    orgs = _orgs_by_domain(conn, doms)
    out = []
    for e in events:
        companies = list({orgs[_domain(a)]["id"]: orgs[_domain(a)] for a in e.attendees if _domain(a) in orgs}.values())
        external = sum(1 for a in e.attendees if _domain(a) not in (OWN_DOMAIN,))
        out.append({"title": e.title, "start": e.start, "end": e.end, "all_day": e.start is None, "companies": companies, "guests": len(e.attendees),
                    "external": external, "link": e.link, "video": e.video})
    return {"connected": True, "events": out, "error": None}


def pipedrive_today(conn: Conn, user: dict[str, Any], start: datetime, end: datetime) -> list[dict[str, Any]]:
    """The person's own Pipedrive activities due today and not done (calls, meetings, tasks), from the CRM mirror."""
    if not user.get("pipedrive_user_id"):
        return []
    rows = qa(conn, """SELECT a.type, a.subject, a.due_at, o.name AS crm_org, o.organization_id::text AS org_id
                       FROM crm_activities a LEFT JOIN crm_organizations o ON o.crm_id = a.crm_org_id
                       WHERE a.owner_id = %s AND NOT coalesce(a.done, false) AND a.due_at >= %s AND a.due_at < %s
                       ORDER BY a.due_at LIMIT 20""", (user["pipedrive_user_id"], start, end))
    return [{"type": r["type"] or "task", "subject": " ".join(str(r["subject"] or "").split())[:160] or "(no subject)", "due_at": r["due_at"],
             "company": r["crm_org"], "org_id": r["org_id"]} for r in rows]


def market_moves(conn: Conn, now: datetime, days: int) -> list[dict[str, Any]]:
    """Competitor moves people confirmed in the last `days` days (never unreviewed candidates), biggest impact first."""
    return qa(conn, """SELECT c.name, m.move_type, m.headline, m.so_what, m.source_url
                       FROM competitor_moves m JOIN competitors c ON c.key = m.competitor_key
                       WHERE m.status = 'confirmed' AND coalesce(m.reviewed_by, '') <> 'seed' AND m.reviewed_at >= %s AND NOT c.is_us
                       ORDER BY m.impact DESC NULLS LAST, m.reviewed_at DESC LIMIT %s""", (now - timedelta(days=days), MOVES_SHOWN))


def data_notes(conn: Conn, now: datetime) -> list[str]:
    """Feeds a seller relies on that are late or failing, in plain words. Empty when everything is on time."""
    try:
        from ..freshness import evaluate, from_settings
        _, configured = from_settings()
        rows = evaluate(conn, now, configured)
    except Exception:  # noqa: BLE001 - the note is a courtesy; its absence must not stop the brief
        return []
    out = []
    for r in rows:
        if r["state"] in ("late", "failing") and r.get("sellers"):
            hours = round((r["age_s"] or 0) / 3600)
            out.append(f"{r['label']} last updated {hours} h ago" if r["age_s"] is not None else f"{r['label']} has not updated")
    return out


def _name(item: dict[str, Any]) -> str:
    org = item.get("organization") or {}
    return org.get("name") or item.get("buyer") or (item.get("person") or {}).get("name") or "an account"


def plan_line(a: dict[str, Any]) -> dict[str, Any]:
    """One item of the plan: what to do, about whom, why, who to ask for, and roughly how long."""
    kind = a.get("kind") or "signal"
    person = (a.get("person") or {}).get("name")
    who = _name(a)
    if kind == "reply" and person:
        what = f"Reply to {person} ({who})" if who != person else f"Reply to {person}"
    elif kind == "follow_up" and person:
        what = f"Follow up with {person} ({who})" if who != person else f"Follow up with {person}"
    elif kind == "tender":
        when = f", closes in {a['days_left']} day{'s' if a['days_left'] != 1 else ''}" if isinstance(a.get("days_left"), int) else ""
        what = f"{'Bid or no bid' if a.get('decide') else 'Tender'}: {who}{when}"
    else:
        what = f"{VERB.get(kind, 'Look at')} {who}"
    why = a.get("text") or a.get("title") or ""
    contacts = a.get("contacts") or []
    ask = None
    if contacts and kind not in ("reply", "follow_up"):
        c = contacts[0]
        ask = f"{c.get('name')}" + (f", {c['title']}" if c.get("title") else "")
    fit = (a.get("fit") or {}).get("name")
    org_id = (a.get("organization") or {}).get("id")
    return {"what": what, "why": " ".join(str(why).split())[:240], "ask": ask, "fit": fit, "minutes": MINUTES.get(kind, DEFAULT_MINUTES),
            "kind": kind, "path": f"/accounts/{org_id}" if org_id else "/today", "source": (a.get("source") or {}).get("url")}


def compose(conn: Conn, settings: Any, user: dict[str, Any], now: datetime | None = None, cfg: Config | None = None) -> dict[str, Any]:
    """Everything the email says, as plain data. Reads only; records nothing (not even a Today visit)."""
    from ..api.today import brief
    cfg = cfg or config()
    now = now or datetime.now(timezone.utc)
    local = now.astimezone(cfg.tz)
    start = datetime.combine(local.date(), time(0), cfg.tz)
    end = start + timedelta(days=1)
    p = principal_from_row(user)
    with conn.transaction():          # a savepoint: brief() writes nothing with record_visit=False, but its optional reads may fail
        b = brief(conn, p, now=now, settings=None, conversations=False, record_visit=False)
    plan = [plan_line(a) for a in b["actions"][:PLAN_SHOWN]]
    monday = local.weekday() == 0
    news = [n for n in b["new"] if n["kind"] == "signal" and not n.get("in_list")][:NEWS_SHOWN]
    new_tenders = [n for n in b["new"] if n["kind"] == "tender" and not n.get("in_list")][:NEWS_SHOWN]
    shown = " ".join(str(user.get("display_name") or "").split())         # as the Today page: no greeting by an address or its first part
    first = shown.split(" ")[0] if shown and "@" not in shown and shown.lower() != user["email"].split("@")[0].lower() else None
    return {
        "date": local.date(), "weekday": local.strftime("%A"), "name": first, "monday": monday,
        "plan": plan, "plan_minutes": sum(x["minutes"] for x in plan), "more_actions": int(b.get("more_actions") or 0) + max(0, len(b["actions"]) - PLAN_SHOWN),
        "calendar": calendar_today(conn, settings, user, start, end),
        "pipedrive": pipedrive_today(conn, user, start, end),
        "deadlines": [d for d in b["week"]["deadlines"] if d["days_left"] <= (7 if monday else 5)],
        "new_tenders": [{"name": _name(n), "text": n.get("text")} for n in new_tenders],
        "news": [{"name": _name(n), "text": n.get("text"), "path": f"/accounts/{(n.get('organization') or {}).get('id')}" if (n.get("organization") or {}).get("id") else "/today"}
                 for n in news],
        "replies_waiting": sum(1 for x in plan if x["kind"] == "reply"),
        "moves": market_moves(conn, now, 7 if monday else 1),
        "glance": b.get("glance") or {},
        "notes": data_notes(conn, now),
    }


def is_quiet(d: dict[str, Any]) -> bool:
    """Nothing to do and nothing new: no email (Monday always goes, it opens the week)."""
    return not (d["monday"] or d["plan"] or d["calendar"]["events"] or d["pipedrive"] or d["deadlines"] or d["new_tenders"] or d["news"] or d["moves"])


# ------------------------------------------------------------------ rendering
def _hm(t: datetime | None, tz: ZoneInfo) -> str:
    return t.astimezone(tz).strftime("%H:%M") if t else "all day"


def _dur(minutes: int) -> str:
    h, m = divmod(minutes, 60)
    return f"{h} h {m} min" if h and m else (f"{h} h" if h else f"{m} min")


def subject(d: dict[str, Any]) -> str:
    bits = [f"{len(d['plan'])} action{'s' if len(d['plan']) != 1 else ''}"]
    meetings = len(d["calendar"]["events"]) + len(d["pipedrive"])
    if meetings:
        bits.append(f"{meetings} in your calendar")
    if d["deadlines"]:
        bits.append(f"{len(d['deadlines'])} tender{'s' if len(d['deadlines']) != 1 else ''} closing")
    return f"Your day, {d['weekday'][:3]} {d['date'].day} {d['date'].strftime('%b')}: " + ", ".join(bits)


def _meetings(d: dict[str, Any], tz: ZoneInfo) -> list[dict[str, Any]]:
    """Calendar events and Pipedrive activities as one list in time order."""
    rows = [{"at": e["start"], "time": _hm(e["start"], tz), "title": e["title"], "with": ", ".join(c["name"] for c in e["companies"]),
             "link": e["video"] or e["link"], "from": "calendar"} for e in d["calendar"]["events"]]
    rows += [{"at": a["due_at"], "time": _hm(a["due_at"], tz) if a["due_at"] and (a["due_at"].hour or a["due_at"].minute) else "today",
              "title": f"{a['type'].replace('_', ' ').capitalize()}: {a['subject']}", "with": a["company"] or "", "link": None, "from": "pipedrive"} for a in d["pipedrive"]]
    far = datetime.max.replace(tzinfo=timezone.utc)
    return sorted(rows, key=lambda r: r["at"] or far)


def render_text(d: dict[str, Any], base: str, tz: ZoneInfo) -> str:
    out = [f"Good morning{' ' + d['name'] if d['name'] else ''}. Here is your {d['weekday']}.", ""]
    if d["plan"]:
        out.append(f"PLAN FOR TODAY (about {_dur(d['plan_minutes'])})")
        for i, x in enumerate(d["plan"], 1):
            out.append(f" {i}. {x['what']}  (~{x['minutes']} min)")
            if x["why"]:
                out.append(f"    Why: {x['why']}")
            extra = " · ".join(s for s in (f"Ask for: {x['ask']}" if x["ask"] else "", f"Offer: {x['fit']}" if x["fit"] else "") if s)
            if extra:
                out.append(f"    {extra}")
            out.append(f"    {base}{x['path']}")
        if d["more_actions"]:
            out.append(f" + {d['more_actions']} more on Today: {base}/today")
        out.append("")
    meet = _meetings(d, tz)
    if meet or d["calendar"]["error"] or not d["calendar"]["connected"]:
        out.append("IN YOUR CALENDAR")
        for m in meet:
            out.append(f" {m['time']}  {m['title']}" + (f"  ({m['with']})" if m["with"] else ""))
        if not meet and d["calendar"]["connected"] and not d["calendar"]["error"]:
            out.append(" Nothing booked today.")
        if d["calendar"]["error"]:
            out.append(f" Note: {d['calendar']['error']}")
        if not d["calendar"]["connected"]:
            out.append(f" Connect Google Calendar to see your meetings here: {base}/connections")
        out.append("")
    if d["deadlines"] or d["new_tenders"]:
        out.append("TENDERS")
        for t in d["deadlines"]:
            out.append(f" Closes {t['date']:%a %d %b}: {t['name']}" + (f" - {t['title']}" if t.get("title") else ""))
        for t in d["new_tenders"]:
            out.append(f" New: {t['name']}" + (f" - {t['text']}" if t.get("text") else ""))
        out += [f" All tenders: {base}/tenders", ""]
    if d["news"]:
        out.append("YOUR ACCOUNTS: WHAT CHANGED")
        out += [f" - {n['name']}: {n['text'] or ''}".rstrip(": ") for n in d["news"]]
        out.append("")
    if d["moves"]:
        out.append("MARKET" + (" THIS WEEK" if d["monday"] else ""))
        for m in d["moves"]:
            out.append(f" - {m['name']}: {m['headline']}" + (f" So what: {m['so_what']}" if m.get("so_what") else ""))
        out += [f" Competitors: {base}/competitors/moves", ""]
    if d["notes"]:
        out += ["Data note: " + "; ".join(d["notes"]) + ". A quiet list may mean missing data, not a quiet market.", ""]
    out.append(f"Open Today: {base}/today")
    return "\n".join(out).rstrip() + "\n"


def _e(v: Any) -> str:
    return html.escape(str(v or ""), quote=True)


def _a(href: str, text: str) -> str:
    return f'<a href="{_e(href)}" style="color:#1f4fd8;text-decoration:none">{_e(text)}</a>'


H2 = 'style="font:600 13px/1.4 Arial,sans-serif;letter-spacing:.06em;text-transform:uppercase;color:#6b7280;margin:24px 0 8px"'
P = 'style="font:15px/1.5 Arial,sans-serif;color:#111827;margin:0 0 6px"'
SMALL = 'style="font:13px/1.5 Arial,sans-serif;color:#4b5563;margin:2px 0 0"'


def render_html(d: dict[str, Any], base: str, tz: ZoneInfo) -> str:
    """Inline-styled, table-free HTML (email clients drop <style>); every value is escaped."""
    parts = [f'<p {P}>Good morning{" " + _e(d["name"]) if d["name"] else ""}. Here is your {_e(d["weekday"])}.</p>']
    if d["plan"]:
        parts.append(f'<h2 {H2}>Plan for today · about {_e(_dur(d["plan_minutes"]))}</h2><ol style="padding-left:20px;margin:0">')
        for x in d["plan"]:
            extra = " · ".join(s for s in (f"Ask for: {_e(x['ask'])}" if x["ask"] else "", f"Offer: {_e(x['fit'])}" if x["fit"] else "") if s)
            parts.append(f'<li style="margin:0 0 12px"><p {P}><b>{_a(base + x["path"], x["what"])}</b> <span style="color:#6b7280">~{x["minutes"]} min</span></p>'
                         + (f'<p {SMALL}>{_e(x["why"])}</p>' if x["why"] else "") + (f'<p {SMALL}>{extra}</p>' if extra else "") + "</li>")
        parts.append("</ol>")
        if d["more_actions"]:
            parts.append(f'<p {SMALL}>+ {d["more_actions"]} more on {_a(base + "/today", "Today")}</p>')
    meet = _meetings(d, tz)
    if meet or d["calendar"]["error"] or not d["calendar"]["connected"]:
        parts.append(f'<h2 {H2}>In your calendar</h2>')
        for m in meet:
            title = _a(m["link"], m["title"]) if m["link"] else _e(m["title"])
            parts.append(f'<p {P}><span style="display:inline-block;width:64px;color:#6b7280">{_e(m["time"])}</span>{title}'
                         + (f' <span style="color:#6b7280">· {_e(m["with"])}</span>' if m["with"] else "") + "</p>")
        if not meet and d["calendar"]["connected"] and not d["calendar"]["error"]:
            parts.append(f'<p {SMALL}>Nothing booked today.</p>')
        if d["calendar"]["error"]:
            parts.append(f'<p {SMALL}>{_e(d["calendar"]["error"])}</p>')
        if not d["calendar"]["connected"]:
            parts.append(f'<p {SMALL}>{_a(base + "/connections", "Connect Google Calendar")} to see your meetings here.</p>')
    if d["deadlines"] or d["new_tenders"]:
        parts.append(f'<h2 {H2}>Tenders</h2>')
        for t in d["deadlines"]:
            label = f"{t['name']}" + (f" - {t['title']}" if t.get("title") else "")
            parts.append(f'<p {P}><b>Closes {_e(t["date"].strftime("%a %d %b"))}</b> · {_a(t["url"], label) if t.get("url") else _e(label)}</p>')
        for t in d["new_tenders"]:
            parts.append(f'<p {P}>New: <b>{_e(t["name"])}</b></p>' + (f'<p {SMALL}>{_e(t["text"])}</p>' if t.get("text") else ""))
        parts.append(f'<p {SMALL}>{_a(base + "/tenders", "All tenders")}</p>')
    if d["news"]:
        parts.append(f'<h2 {H2}>Your accounts: what changed</h2>')
        for n in d["news"]:
            parts.append(f'<p {P}><b>{_a(base + n["path"], n["name"])}</b>' + (f' · {_e(n["text"])}' if n.get("text") else "") + "</p>")
    if d["moves"]:
        parts.append(f'<h2 {H2}>Market{" this week" if d["monday"] else ""}</h2>')
        for m in d["moves"]:
            parts.append(f'<p {P}><b>{_e(m["name"])}</b>: {_e(m["headline"])}</p>' + (f'<p {SMALL}>So what: {_e(m["so_what"])}</p>' if m.get("so_what") else ""))
        parts.append(f'<p {SMALL}>{_a(base + "/competitors/moves", "All competitor moves")}</p>')
    if d["notes"]:
        parts.append(f'<p style="font:13px/1.5 Arial,sans-serif;color:#92400e;background:#fffbeb;padding:8px 12px;margin:24px 0 0">Data note: '
                     f'{_e("; ".join(d["notes"]))}. A quiet list may mean missing data, not a quiet market.</p>')
    parts.append(f'<p style="font:13px/1.5 Arial,sans-serif;color:#6b7280;margin:24px 0 0">{_a(base + "/today", "Open Today")} · Sent by the Sales OS each working morning.</p>')
    return ('<!DOCTYPE html><html><body style="margin:0;padding:24px;background:#ffffff"><div style="max-width:640px;margin:0 auto">'
            + "".join(parts) + "</div></body></html>")


def render(d: dict[str, Any], base: str, cfg: Config | None = None) -> dict[str, str]:
    tz = (cfg or config()).tz
    base = (base or "").rstrip("/")
    return {"subject": subject(d), "text": render_text(d, base, tz), "html": render_html(d, base, tz)}


# ------------------------------------------------------------------ sending
def _key(day: date, email: str) -> str:
    return f"{KIND}|{day.isoformat()}|email|{email.lower()}"


def _record(conn: Conn, key: str, email: str, status: str, d: dict[str, Any] | None, err: str | None = None) -> None:
    summary = {"plan": len(d["plan"]), "meetings": len(d["calendar"]["events"]) + len(d["pipedrive"]), "deadlines": len(d["deadlines"])} if d else {}
    conn.execute("INSERT INTO notifications_sent(dedup_key, recipient, kind, channel, payload_summary, status, error) VALUES (%s,%s,%s,'email',%s,%s,%s) "
                 "ON CONFLICT (dedup_key) DO NOTHING", (key, email, KIND, jb(summary), status, (err or "")[:200] or None))


def deliver(conn: Conn, settings: Any, user: dict[str, Any], sink: Any, *, now: datetime | None = None, cfg: Config | None = None,
            force: bool = False) -> str:
    """Work out and send one person's brief. 'sent', 'skipped' (quiet day), 'failed' or 'blocked'. `force` sends even a quiet day
    and is not recorded (a test send from the page or the command line)."""
    cfg = cfg or config()
    now = now or datetime.now(timezone.utc)
    d = compose(conn, settings, user, now, cfg)
    key = _key(d["date"], user["email"])
    if is_quiet(d) and not force:
        _record(conn, key, user["email"], "skipped", d)
        return "skipped"
    msg = render(d, getattr(settings, "public_url", None) or "", cfg)
    try:
        sink.send_message(user["email"], msg["subject"], msg["text"], msg["html"])
        status, err = "sent", None
    except Exception as exc:  # noqa: BLE001 - recorded; tomorrow is a new day
        from ..sheets.client import ConnectorBlocked
        status, err = ("blocked" if isinstance(exc, ConnectorBlocked) else "failed"), f"{type(exc).__name__}: {exc}"
        log.warning("daily brief: not sent (%s)", type(exc).__name__)
    if not force:
        _record(conn, key, user["email"], status, d, err)
    return status


def due(cfg: Config, now: datetime) -> bool:
    local = now.astimezone(cfg.tz)
    return local.weekday() in cfg.days and local.time() >= cfg.at


def step(conn: Conn, settings: Any, sink: Any, now: datetime | None = None, cfg: Config | None = None) -> dict[str, Any]:
    """Called on every scheduler tick. Sends each listed person's brief once, from the send time on, on working days."""
    cfg = cfg or config()
    now = now or datetime.now(timezone.utc)
    if not cfg.to or not due(cfg, now):
        return {}
    from ..connections import gmail_send
    day = now.astimezone(cfg.tz).date()
    out: dict[str, Any] = {}
    users = recipients(conn, cfg)
    if len(users) < len(cfg.to):
        out["daily_brief_not_users"] = len(cfg.to) - len(users)
    for u in users:
        if q1(conn, "SELECT 1 FROM notifications_sent WHERE dedup_key=%s", (_key(day, u["email"]),)):
            continue
        own = gmail_send.sink_for(conn, settings, u)      # their own Gmail (API over HTTPS) first; the server's SMTP otherwise
        if (own or sink) is None:
            out["daily_brief_no_sender"] = out.get("daily_brief_no_sender", 0) + 1
            continue
        try:
            status = deliver(conn, settings, u, own or sink, now=now, cfg=cfg)
        except Exception as exc:  # noqa: BLE001 - one person's brief must not stop the others or the scheduler
            conn.rollback()
            log.warning("daily brief: could not be put together (%s)", type(exc).__name__)
            _record(conn, _key(day, u["email"]), u["email"], "failed", None, f"{type(exc).__name__}: {exc}")
            status = "failed"
        conn.commit()
        out[f"daily_brief_{status}"] = out.get(f"daily_brief_{status}", 0) + 1
    return out
