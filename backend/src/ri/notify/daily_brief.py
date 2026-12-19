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
MAX_SEND_ATTEMPTS = 3        # a failed send is tried again on the next ticks, at most this many times a day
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
    """Active users whose address is on the list, and active users who switched the brief on themselves (My alerts). Anyone else on the list
    is ignored (and said so in the step's result). Each person once."""
    return qa(conn, "SELECT * FROM users WHERE active AND (lower(email) = ANY(%s) OR id IN (SELECT user_id FROM daily_brief_subscriptions)) ORDER BY email",
              (list(cfg.to),))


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
        "intel": _intel(conn, now, user["email"], local.date(), monday),
        # since the last working morning: Friday's for a Monday email
        "deals": _guarded(conn, "deal recap", lambda: _deals(conn, settings, user, now, now - timedelta(days=3 if monday else 1))),
        "baskets": _guarded(conn, "signal baskets", lambda: _baskets(conn, now)) or [],
        "market": _guarded(conn, "competitors and market", lambda: _market(conn, p, now)),
        "deal_news": _guarded(conn, "news at your deals", lambda: _deal_news(conn, settings, user, now, 3 if monday else 1)) or [],
        "changing": _guarded(conn, "what is changing", lambda: _changing(conn, p, now)),
    }


def _deal_news(conn: Conn, settings: Any, user: dict[str, Any], now: datetime, days: int) -> list[dict[str, Any]]:
    from .deals_recap import deal_news
    return deal_news(conn, settings, user.get("pipedrive_user_id"), now, days)


def _changing(conn: Conn, p: Any, now: datetime) -> dict[str, Any] | None:
    """The top patterns of "the market right now" (ri.market_now), or, before trends have a baseline, its current picture."""
    from ..market_now import build
    r = build(conn, p, now)
    if r["patterns"]:
        return {"kind": "patterns", "items": r["patterns"][:3]}
    return {"kind": "picture", "items": r["picture"][:2]} if r["picture"] else None


def bluf(d: dict[str, Any]) -> list[str]:
    """Today in 30 seconds: the few lines to read if nothing else, built from the sections below (nothing new is claimed here)."""
    out = []
    if d["plan"]:
        out.append(f"Do first: {d['plan'][0]['what']}.")
    r = d.get("deals") or {}
    won = [m for m in r.get("moves") or [] if m["what"] == "won"]
    if won:
        out.append(f"Won: {won[0]['title']}" + (f" and {len(won) - 1} more" if len(won) > 1 else "") + ".")
    if r.get("no_next_total"):
        out.append(f"{r['no_next_total']} of your open deals have no next step booked." if r["no_next_total"] != 1 else "1 of your open deals has no next step booked.")
    if d.get("deal_news"):
        n = d["deal_news"][0]
        out.append(f"News at your deals: {n['company']}, {n['signal'][:1].lower() + n['signal'][1:]}.")
    if d["deadlines"]:
        k = len(d["deadlines"])
        out.append(f"{k} tender{'s close' if k != 1 else ' closes'} this week.")
    ch = d.get("changing")
    if ch and ch["kind"] == "patterns":
        out.append("Market: " + _fill(ch["items"][0]["title"]) + ".")
    elif (d.get("market") or {}).get("active"):
        a = d["market"]["active"][0]
        out.append(f"Most active rival this month: {a['firm']} ({a['moves']} moves).")
    return out[:5]


def _fill(t: dict[str, Any]) -> str:
    """A ri.market_now text template with its values, in English."""
    text = t["t"]
    for v in t["a"]:
        text = text.replace("{}", str(v), 1)
    return text


def _deals(conn: Conn, settings: Any, user: dict[str, Any], now: datetime, since: datetime) -> dict[str, Any] | None:
    from .deals_recap import deal_recap
    return deal_recap(conn, settings, user.get("pipedrive_user_id"), now, since)


def _market(conn: Conn, p: Any, now: datetime) -> dict[str, Any] | None:
    from .market_review import review
    return review(conn, p, now)


def _baskets(conn: Conn, now: datetime) -> list[dict[str, Any]]:
    from .deals_recap import basket_week
    return basket_week(conn, now)


TRUST_NOTE = ("Every figure is counted from data Sales OS collected or synced, not estimated, and each section names its source. "
              "Items link to their source, or to the Sales OS page that holds it. Competitor moves are counted only once a person confirmed them; unreviewed ones are marked. "
              "A quiet section can mean missing data, not a quiet market: the collection line shows what was read.")


def _guarded(conn: Conn, what: str, fn: Any) -> Any:
    """A section of the email that must never stop it: read in a savepoint, left out (with a log line) when it fails."""
    try:
        with conn.transaction():
            return fn()
    except Exception as exc:  # noqa: BLE001
        log.warning("daily brief: %s left out (%s: %s)", what, type(exc).__name__, str(exc)[:160])
        return None


def _intel(conn: Conn, now: datetime, email: str, day: date, monday: bool) -> dict[str, Any] | None:
    """The intelligence digest (notify/intel.py). Its failure must never stop the brief: the email then goes without it."""
    from .intel import build
    try:
        with conn.transaction():
            return build(conn, now, email, day, monday)
    except Exception as exc:  # noqa: BLE001
        log.warning("daily brief: intelligence digest left out (%s: %s)", type(exc).__name__, str(exc)[:160])
        return None


def is_quiet(d: dict[str, Any]) -> bool:
    """Nothing to do and nothing new: no email (Monday always goes, it opens the week)."""
    from .intel import has_news
    moved = bool((d.get("deals") or {}).get("moves")) or bool(d.get("deal_news"))
    return not (d["monday"] or d["plan"] or d["calendar"]["events"] or d["pipedrive"] or d["deadlines"] or d["new_tenders"] or d["news"] or d["moves"]
                or has_news(d.get("intel")) or moved)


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
    from .intel import count_items
    found = count_items(d.get("intel"))
    if found:
        bits.append(f"{found} new finding{'s' if found != 1 else ''}")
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
    if bluf(d):
        out += ["TODAY IN 30 SECONDS"] + [f" - {x}" for x in bluf(d)] + [""]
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
    if d.get("deals"):
        from .deals_recap import text_deals
        from .deals_recap import deals_source
        out += text_deals(d["deals"]) + [f" Source: {deals_source(d['deals'])}", f" Forecast: {base}/forecast", ""]
    if d.get("deal_news"):
        from .deals_recap import text_news
        out += text_news(d["deal_news"]) + [""]
    if d.get("changing"):
        out.append("WHAT IS CHANGING IN THE MARKET" if d["changing"]["kind"] == "patterns" else "THE MARKET NOW")
        out += [f"  {_fill(x['title'])} (Source: {_fill(x['source'])})" for x in d["changing"]["items"]] + [""]
    if d.get("baskets"):
        from .deals_recap import text_baskets
        from .deals_recap import BASKETS_SOURCE
        out += text_baskets(d["baskets"]) + [f" Source: {BASKETS_SOURCE}", f" Buying signals: {base}/signals", ""]
    if d.get("market"):
        from .market_review import text as market_text
        out += market_text(d["market"]) + [f" Market trends: {base}/market", ""]
    intel = d.get("intel")
    if intel:
        from .intel_render import text_sections
        out += text_sections(intel, base)
    new_tenders = [] if intel else d["new_tenders"]
    if d["deadlines"] or new_tenders:
        out.append("TENDERS")
        for t in d["deadlines"]:
            out.append(f" Closes {t['date']:%a %d %b}: {t['name']}" + (f" - {t['title']}" if t.get("title") else ""))
        for t in new_tenders:
            out.append(f" New: {t['name']}" + (f" - {t['text']}" if t.get("text") else ""))
        out += [f" All tenders: {base}/tenders", ""]
    if d["news"]:
        out.append("YOUR ACCOUNTS: WHAT CHANGED")
        out += [f" - {n['name']}: {n['text'] or ''}".rstrip(": ") for n in d["news"]]
        out.append("")
    if d["moves"] and not intel:
        out.append("MARKET" + (" THIS WEEK" if d["monday"] else ""))
        for m in d["moves"]:
            out.append(f" - {m['name']}: {m['headline']}" + (f" So what: {m['so_what']}" if m.get("so_what") else ""))
        out += [f" Competitors: {base}/competitors/moves", ""]
    if d["notes"]:
        out += ["Data note: " + "; ".join(d["notes"]) + ". A quiet list may mean missing data, not a quiet market.", ""]
    out += [f"How to read this email: {TRUST_NOTE}", ""]
    out.append(f"Open Today: {base}/today")
    return "\n".join(out).rstrip() + "\n"


def _e(v: Any) -> str:
    return html.escape(str(v or ""), quote=True)


# ------------------------------------------------------------------ the HTML email, in The Codest's brand (frontend/design-system/tokens.css)
# Navy ground, pink as the only action colour, purple line work, square edges, a mono face for labels and Fira Sans for text. Email
# clients drop <style> and most web fonts, so: inline styles, tables for layout (Outlook), and font stacks that fall back cleanly.
NAVY, PINK, PINK_SOLID, PURPLE, ORANGE = "#0D124C", "#F2096E", "#CC085D", "#B87DFF", "#FF584D"
BODY, MUTED, LINE, TINT1, TINT2, TINT3, ON_NAVY = "#3E4070", "#5A5D85", "#DEE1F2", "#F6F7FF", "#F6F1FB", "#FFF2F1", "#D6D8F2"
SANS = "'Fira Sans',-apple-system,'Segoe UI',Roboto,Arial,sans-serif"
MONO = "Iosevka,'SFMono-Regular',Menlo,Consolas,'Liberation Mono',monospace"
P = f'style="font:15px/1.55 {SANS};color:{BODY};margin:0"'
SMALL = f'style="font:13px/1.5 {SANS};color:{MUTED};margin:4px 0 0"'
LABEL = f"font:600 11px/1.4 {MONO};letter-spacing:.14em;text-transform:uppercase"


def _a(href: str, text: str, color: str = NAVY, bold: bool = False) -> str:
    return (f'<a href="{_e(href)}" style="color:{color};text-decoration:none;{"font-weight:600;" if bold else ""}'
            f'border-bottom:1px solid {LINE}">{_e(text)}</a>')


def _card(label: str, rows: list[str], foot: str = "") -> str:
    """One section: a white square card, a mono label with a pink tick, rows split by hairlines."""
    body = "".join(f'<tr><td style="padding:14px 0;{"border-top:1px solid " + LINE + ";" if i else ""}">{r}</td></tr>' for i, r in enumerate(rows))
    return (f'<tr><td style="padding:0 0 16px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
            f'style="background:#FFFFFF;border:1px solid {LINE};border-collapse:separate">'
            f'<tr><td style="padding:20px 24px 4px"><span style="display:inline-block;width:8px;height:8px;background:{PINK};margin-right:8px"></span>'
            f'<span style="{LABEL};color:{NAVY}">{_e(label)}</span></td></tr>'
            f'<tr><td style="padding:0 24px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0">{body}</table></td></tr>'
            + (f'<tr><td style="padding:4px 24px 18px">{foot}</td></tr>' if foot else '<tr><td style="padding:0 0 6px"></td></tr>')
            + "</table></td></tr>")


def _more(href: str, text: str) -> str:
    return f'<a href="{_e(href)}" style="{LABEL};color:{PINK_SOLID};text-decoration:none">{_e(text)} &rarr;</a>'


def _chip(text: str, fg: str = NAVY, bg: str = TINT1) -> str:
    return f'<span style="display:inline-block;{LABEL};letter-spacing:.06em;font-size:11px;color:{fg};background:{bg};padding:3px 7px">{_e(text)}</span>'


def _found(d: dict[str, Any]) -> int:
    from .intel import count_items
    return count_items(d.get("intel"))


def render_html(d: dict[str, Any], base: str, tz: ZoneInfo) -> str:
    """The brief as a branded, inline-styled email (tables for layout, as email clients need); every value is escaped."""
    meet = _meetings(d, tz)
    hello = f"Good morning{', ' + _e(d['name']) if d['name'] else ''}."
    when = f"{d['weekday']} {d['date'].day} {d['date'].strftime('%b')}"
    lead = (f"Your plan takes about {_dur(d['plan_minutes'])}." if d["plan"] else "No actions waiting: a good day to prospect.")
    logo = (f'<img src="{_e(base + "/brand/mark.png")}" width="28" height="28" alt="The Codest" '
            f'style="display:inline-block;vertical-align:middle;border:0;margin-right:10px">' if base else "")
    out = [f'<tr><td style="background:{NAVY};border-top:4px solid {PINK};padding:28px 32px 30px">'
           f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td>{logo}'
           f'<span style="{LABEL};color:{ON_NAVY};vertical-align:middle;white-space:nowrap">Sales OS &middot; Daily brief</span></td></tr></table>'
           f'<p style="{LABEL};color:{PURPLE};margin:26px 0 0">{_e(when)}</p>'
           f'<h1 style="font:600 30px/1.15 {SANS};color:#FFFFFF;margin:8px 0 8px;letter-spacing:-.01em">{hello}</h1>'
           f'<p style="font:16px/1.5 {SANS};color:{ON_NAVY};margin:0">Here is your {_e(d["weekday"])}. {_e(lead)}</p></td></tr>']
    # the day in numbers
    stats = [(len(d["plan"]), "Actions"), (len(meet), "Meetings"), (len(d["deadlines"]), "Tenders closing"), (len(d["news"]) + len(d["moves"]) + _found(d), "New findings")]
    cells = "".join(f'<td width="25%" valign="top" style="padding:16px 8px 16px 20px;{"border-left:1px solid " + LINE + ";" if i else ""}">'
                    f'<div style="font:600 28px/1 {SANS};color:{PINK if n and i == 0 else NAVY}">{n}</div>'
                    f'<div style="{LABEL};font-size:10px;color:{MUTED};margin-top:6px">{_e(lab)}</div></td>' for i, (n, lab) in enumerate(stats))
    out.append(f'<tr><td style="padding:0 0 16px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
               f'style="background:#FFFFFF;border:1px solid {LINE};border-top:0"><tr>{cells}</tr></table></td></tr>')
    lines = bluf(d)
    if lines:
        items = "".join(f'<li style="margin:0 0 6px">{_e(x)}</li>' for x in lines)
        out.append(f'<tr><td style="padding:0 0 16px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{NAVY}">'
                   f'<tr><td style="padding:18px 24px"><p style="{LABEL};color:{PURPLE};margin:0 0 8px">Today in 30 seconds</p>'
                   f'<ul style="font:15px/1.5 {SANS};color:#FFFFFF;margin:0;padding-left:18px">{items}</ul></td></tr></table></td></tr>')
    if d.get("intel"):
        from .intel_render import html_banner
        out.append(html_banner(d["intel"]))
    if d["plan"]:
        rows = []
        for i, x in enumerate(d["plan"], 1):
            extra = " &middot; ".join(s for s in (f"<b style='color:{NAVY}'>Ask for</b> {_e(x['ask'])}" if x["ask"] else "",
                                                   f"<b style='color:{NAVY}'>Offer</b> {_e(x['fit'])}" if x["fit"] else "") if s)
            rows.append(f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>'
                        f'<td width="40" valign="top" style="font:600 13px/1.6 {MONO};color:{PINK}">{i:02d}</td><td valign="top">'
                        f'<p {P}>{_a(base + x["path"], x["what"], bold=True)}</p>'
                        + (f'<p {SMALL}>{_e(x["why"])}</p>' if x["why"] else "") + (f'<p {SMALL}>{extra}</p>' if extra else "")
                        + f'</td><td width="70" align="right" valign="top">{_chip("~" + str(x["minutes"]) + " min")}</td></tr></table>')
        foot = _more(base + "/today", f"{d['more_actions']} more on Today") if d["more_actions"] else ""
        out.append(_card(f"Plan for today · {_dur(d['plan_minutes'])}", rows, foot))
    if meet or d["calendar"]["error"] or not d["calendar"]["connected"]:
        rows = [f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>'
                f'<td width="72" valign="top" style="font:600 13px/1.6 {MONO};color:{NAVY}">{_e(m["time"])}</td><td valign="top">'
                f'<p {P}>{_a(m["link"], m["title"]) if m["link"] else _e(m["title"])}</p>'
                + (f'<p {SMALL}>with {_e(m["with"])}</p>' if m["with"] else "") + "</td></tr></table>" for m in meet]
        if not meet and d["calendar"]["connected"] and not d["calendar"]["error"]:
            rows.append(f'<p {P}>Nothing booked today. Time to open new conversations.</p>')
        if d["calendar"]["error"]:
            rows.append(f'<p {SMALL}>{_e(d["calendar"]["error"])}</p>')
        foot = "" if d["calendar"]["connected"] else _more(base + "/connections", "Connect Google Calendar to see your meetings")
        out.append(_card("In your calendar", rows, foot))
    style = {"e": _e, "NAVY": NAVY, "PINK": PINK, "PURPLE": PURPLE, "LINE": LINE, "TINT1": TINT1, "MUTED": MUTED, "BODY": BODY,
             "P": P, "SMALL": SMALL, "SANS": SANS, "MONO": MONO}
    if d.get("deals"):
        from .deals_recap import html_deals
        r = d["deals"]
        title = "Your deals" if r["scope"] == "yours" else "The pipeline"
        from .deals_recap import deals_source, source_line
        out.append(_card(title, [*html_deals(r, base, style), source_line(deals_source(r), style)], _more(base + "/forecast", "Open the forecast")))
    if d.get("deal_news"):
        from .deals_recap import html_news, source_line
        out.append(_card("News at your open deals", [*html_news(d["deal_news"], base, style),
                         source_line("Checked buying signals at the companies of your open deals; each says what kind of source it came from.", style)],
                         _more(base + "/signals", "All buying signals")))
    if d.get("intel"):                     # the digest's action cards (tenders to act on, accounts lighting up) with the other actions
        from .intel_render import html_sections
        out += html_sections(d["intel"], base, "action")
    # tenders closing are something to act on: with the actions, before the market context
    new_tenders = [] if d.get("intel") else d["new_tenders"]
    if d["deadlines"] or new_tenders:
        rows = []
        for t in d["deadlines"]:
            label = f"{t['name']}" + (f" - {t['title']}" if t.get("title") else "")
            rows.append(f'<p style="margin:0 0 6px">{_chip("Closes " + t["date"].strftime("%a %d %b"), "#FFFFFF", PINK_SOLID)}</p>'
                        f'<p {P}>{_a(t["url"], label, bold=True) if t.get("url") else "<b style=" + chr(39) + "color:" + NAVY + chr(39) + ">" + _e(label) + "</b>"}</p>')
        for t in new_tenders:
            rows.append(f'<p style="margin:0 0 6px">{_chip("New")}</p><p {P}><b style="color:{NAVY}">{_e(t["name"])}</b></p>'
                        + (f'<p {SMALL}>{_e(t["text"])}</p>' if t.get("text") else ""))
        out.append(_card("Tenders", rows, _more(base + "/tenders", "All tenders")))
    if d.get("baskets"):
        from .deals_recap import html_baskets
        from .deals_recap import BASKETS_SOURCE, source_line
        out.append(_card("Buying signals this week, by basket", [*html_baskets(d["baskets"], style), source_line(BASKETS_SOURCE, style)],
                         _more(base + "/signals", "All buying signals")))
    if d.get("changing"):
        from .deals_recap import source_line
        ch = d["changing"]
        rows = []
        for x in ch["items"]:
            head = _fill(x["title"])
            if ch["kind"] == "patterns":
                arrow = "&#9650;" if x["direction"] == "up" else "&#9660;"
                pct = f' {x["pct"]:+d}%' if x.get("pct") is not None else ""
                rows.append(f'<p {P}><b style="color:{NAVY}">{arrow} {_e(head)}</b><span style="color:{MUTED}">{_e(pct)}</span></p>'
                            f'<p {SMALL}>{_e(_fill(x["meaning"]))}</p><p {SMALL}>{_e(_fill(x["basis"]))}</p>'
                            + source_line(_fill(x["source"]), style))
            else:
                bits = ", ".join(f'{i["label"]} {i["n"]}' for i in x["items"][:4])
                rows.append(f'<p {P}><b style="color:{NAVY}">{_e(head)}</b></p><p {SMALL}>{_e(bits)}</p>' + source_line(_fill(x["source"]), style))
        title = "What is changing in the market" if ch["kind"] == "patterns" else "The market now (trends start once there are enough weeks to compare)"
        out.append(_card(title, rows, _more(base + "/market", "Open market trends")))
    if d.get("market"):
        from .market_review import html as market_html
        out.append(_card("Competitors and market", market_html(d["market"], base, style), _more(base + "/market", "Open market trends")))
    intel = d.get("intel")
    if intel:                              # the digest's context cards (competitor moves, market pulse, collection) after the market
        from .intel_render import html_sections
        out += html_sections({**intel, "pipeline": []} if d.get("deals") else intel, base, "context")    # Your deals already covers quiet deals
    if d["news"]:
        rows = [f'<p {P}>{_a(base + n["path"], n["name"], bold=True)}</p>' + (f'<p {SMALL}>{_e(n["text"])}</p>' if n.get("text") else "") for n in d["news"]]
        out.append(_card("Your accounts: what changed", rows))
    if d["moves"] and not intel:
        rows = [f'<p {P}><b style="color:{NAVY}">{_e(m["name"])}</b> {_e(m["headline"])}</p>'
                + (f'<p style="font:13px/1.5 {SANS};color:{BODY};background:{TINT2};border-left:3px solid {PURPLE};padding:8px 12px;margin:8px 0 0">'
                   f'<b style="color:{NAVY}">So what:</b> {_e(m["so_what"])}</p>' if m.get("so_what") else "") for m in d["moves"]]
        out.append(_card("Market this week" if d["monday"] else "Market", rows, _more(base + "/competitors/moves", "All competitor moves")))
    if d["notes"]:
        out.append(f'<tr><td style="padding:0 0 16px"><p style="font:13px/1.5 {SANS};color:{BODY};background:{TINT3};border-left:3px solid {ORANGE};'
                   f'padding:12px 16px;margin:0"><b style="color:{NAVY}">Data note:</b> {_e("; ".join(d["notes"]))}. '
                   f'A quiet list may mean missing data, not a quiet market.</p></td></tr>')
    # how to read it: where the figures come from (each section names its own source)
    out.append(f'<tr><td style="padding:0 0 16px"><p style="font:12px/1.6 {SANS};color:{MUTED};margin:0;padding:12px 16px;border:1px solid {LINE};background:#FFFFFF">'
               f'<b style="color:{NAVY}">How to read this email:</b> {_e(TRUST_NOTE)}</p></td></tr>')
    # one action: open Today (pink, square, with the brand's offset outline)
    out.append(f'<tr><td align="center" style="padding:12px 0 28px"><table role="presentation" cellpadding="0" cellspacing="0"><tr>'
               f'<td style="background:{PINK_SOLID};border:2px solid {NAVY};box-shadow:4px 4px 0 {PURPLE}">'
               f'<a href="{_e(base + "/today")}" style="display:inline-block;padding:14px 28px;font:600 14px/1 {SANS};color:#FFFFFF;'
               f'text-decoration:none;letter-spacing:.02em">Open Today &rarr;</a></td></tr></table></td></tr>')
    out.append(f'<tr><td align="center" style="padding:0 0 8px;{LABEL};font-size:10px;color:{MUTED}">The Codest &middot; In code we trust</td></tr>'
               f'<tr><td align="center" style="font:12px/1.5 {SANS};color:{MUTED};padding:0 0 4px">Sent by the Sales OS each working morning. '
               f'{_a(base + "/connections", "Settings", color=MUTED)}</td></tr>')
    pre = _e(subject(d))
    return ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta name="color-scheme" content="light"><title>Your day</title>'
            '<link href="https://fonts.googleapis.com/css2?family=Fira+Sans:wght@400;600&display=swap" rel="stylesheet"></head>'
            f'<body style="margin:0;padding:0;background:{TINT2}">'
            f'<div style="display:none;max-height:0;overflow:hidden;opacity:0;color:{TINT2}">{pre}</div>'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{TINT2}"><tr><td align="center" style="padding:24px 12px">'
            '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:640px">'
            + "".join(out) + "</table></td></tr></table></body></html>")


def render(d: dict[str, Any], base: str, cfg: Config | None = None) -> dict[str, str]:
    tz = (cfg or config()).tz
    base = (base or "").rstrip("/")
    return {"subject": subject(d), "text": render_text(d, base, tz), "html": render_html(d, base, tz)}


# ------------------------------------------------------------------ sending
def _key(day: date, email: str) -> str:
    return f"{KIND}|{day.isoformat()}|email|{email.lower()}"


def _record(conn: Conn, key: str, email: str, status: str, d: dict[str, Any] | None, err: str | None = None) -> None:
    summary = {"plan": len(d["plan"]), "meetings": len(d["calendar"]["events"]) + len(d["pipedrive"]), "deadlines": len(d["deadlines"])} if d else {}
    # A failed send is retried on later ticks (MAX_SEND_ATTEMPTS); each try overwrites the failed row and counts the attempt.
    conn.execute("INSERT INTO notifications_sent(dedup_key, recipient, kind, channel, payload_summary, status, error) VALUES (%s,%s,%s,'email',%s,%s,%s) "
                 "ON CONFLICT (dedup_key) DO UPDATE SET status=EXCLUDED.status, error=EXCLUDED.error, payload_summary=EXCLUDED.payload_summary "
                 "|| jsonb_build_object('attempts', coalesce((notifications_sent.payload_summary->>'attempts')::int, 1) + 1) "
                 "WHERE notifications_sent.status='failed'", (key, email, KIND, jb(summary), status, (err or "")[:200] or None))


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
        if status == "sent" and d.get("intel"):
            from .intel import record_shown
            try:
                with conn.transaction():
                    record_shown(conn, user["email"], d["date"], d["intel"])
            except Exception as exc:  # noqa: BLE001 - tomorrow may repeat an item; the email itself went
                log.warning("daily brief: shown items not recorded (%s)", type(exc).__name__)
    return status


# Failures that prove the message never left: only these are tried again, so a brief never goes out twice (a 5xx after the request
# was sent may still have delivered it).
_NOT_DELIVERED = ("SMTPServerDisconnected", "SMTPConnectError", "ConnectError", "ConnectTimeout", "ConnectionRefusedError",
                  "EmailSendError: email API answered 4")


def not_delivered(error: str | None) -> bool:
    return bool(error) and str(error).startswith(_NOT_DELIVERED)


def due(cfg: Config, now: datetime) -> bool:
    local = now.astimezone(cfg.tz)
    return local.weekday() in cfg.days and local.time() >= cfg.at


def step(conn: Conn, settings: Any, sink: Any, now: datetime | None = None, cfg: Config | None = None) -> dict[str, Any]:
    """Called on every scheduler tick. Sends each listed person's brief once, from the send time on, on working days."""
    cfg = cfg or config()
    now = now or datetime.now(timezone.utc)
    if not due(cfg, now):
        return {}
    from ..connections import gmail_send
    day = now.astimezone(cfg.tz).date()
    out: dict[str, Any] = {}
    users = recipients(conn, cfg)
    listed = {u["email"].lower() for u in users}
    if len([a for a in cfg.to if a in listed]) < len(cfg.to):
        out["daily_brief_not_users"] = len([a for a in cfg.to if a not in listed])
    for u in users:
        prev = q1(conn, "SELECT status, error, coalesce((payload_summary->>'attempts')::int, 1) AS attempts FROM notifications_sent WHERE dedup_key=%s",
                  (_key(day, u["email"]),))
        if prev and not (prev["status"] == "failed" and int(prev["attempts"]) < MAX_SEND_ATTEMPTS and not_delivered(prev["error"])):
            continue                                       # sent, skipped, blocked, may have gone out, or failed MAX_SEND_ATTEMPTS times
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
    if out.get("daily_brief_sent") and os.environ.get("RI_DIGEST_HEARTBEAT_URL"):
        from .email_api import ping_heartbeat
        out["daily_brief_heartbeat"] = ping_heartbeat()     # only after a sender accepted it: a silent morning alerts from outside the worker
    return out
