"""The morning email's layout (redesign of 18 Dec): one section per question a seller asks, in the order they ask it, each saying in one
line what it is and how to read it.

    Plan for today      what do I do first
    In your calendar    who do I meet
    Tenders             what do I bid on (one section: closing soon, new this week, other deadlines on my list)
    Your deals          where do my deals stand
    Companies showing buying signals   who should I call, and why that company, why now
    The market          what is changing around us (one section: patterns, signals by basket, demand by market, rivals)

Rules, from the first week's feedback:
* every change is shown with the number it is compared to and the period ("12 companies, 8 the week before"), never a bare "-1043";
* a comparison that the collection itself distorts (a bulk re-scan, a paused week) is not shown: the email says why instead;
* codes stay behind the link: a score is explained in words (what the work is, who the buyer is, what may block us, time left);
* an unknown is said, never shown as zero ("no deal has a value in Pipedrive", not "EUR 0");
* competitor moves count once a person confirmed them; candidates are counted and linked to the review queue.

Inline styles and tables only (email clients drop style sheets); every value is escaped. Builds on the brand helpers in daily_brief."""
from __future__ import annotations

import re
from typing import Any
from zoneinfo import ZoneInfo

from . import daily_brief as b

e, P, SMALL, LABEL, SANS, MONO = b._e, b.P, b.SMALL, b.LABEL, b.SANS, b.MONO
NAVY, PINK, PINK_SOLID, PURPLE, ORANGE = b.NAVY, b.PINK, b.PINK_SOLID, b.PURPLE, b.ORANGE
BODY, MUTED, LINE, TINT1, TINT2, TINT3, ON_NAVY = b.BODY, b.MUTED, b.LINE, b.TINT1, b.TINT2, b.TINT3, b.ON_NAVY
GREEN, AMBER = "#0B6B3A", "#8A5A00"
STYLE = {"e": e, "NAVY": NAVY, "PINK": PINK, "PURPLE": PURPLE, "LINE": LINE, "TINT1": TINT1, "MUTED": MUTED, "BODY": BODY,
         "P": P, "SMALL": SMALL, "SANS": SANS, "MONO": MONO}

INTRO = {
    "plan": "Ranked by Sales OS from your Today page: replies first, then tenders closing, then the hottest accounts. Minutes are a rough guide.",
    "calendar": "Your Google Calendar and your Pipedrive activities for today. Companies we track are named next to each meeting.",
    "tenders": ("Public tenders from banks, financial firms and other target buyers. The fit out of 10 is our own rule: is it software work "
                "we do, is the buyer a target in a market we sell to, can we bid (language, certificates), and is there time to prepare."),
    "deals": "Your open deals in the pipeline the Forecast reads, and what changed since the last email.",
    "companies": ("Companies with a new, checked buying signal since the last email (the quote was found on the page). Hot or warm is the "
                  "account score: every live signal at the company added up, stronger and newer ones counting more. Hot is 9 and above, warm 4 to 9."),
    "market": ("What is moving around us, from data Sales OS collected. Every change is shown with what it is compared to; where the "
               "collection itself makes a comparison unfair, the email says so instead of showing one."),
}
TED_PREFIX = re.compile(r"^[A-ZÄÖÜa-zäöüéèçñ .'-]+ – [^–]+ – ")       # "Poland – Software package and information systems – " on TED titles


# ------------------------------------------------------------------ small pieces
def card(label: str, intro: str | None, rows: list[str], foot: str = "") -> str:
    """b._card with a one-line "what this is" under the label."""
    if intro:
        rows = [f'<p style="font:13px/1.5 {SANS};color:{MUTED};margin:0">{e(intro)}</p>', *rows]
    return b._card(label, rows, foot)


def sub(text: str) -> str:
    return f'<p style="font:600 13px/1.4 {SANS};color:{NAVY};margin:0 0 2px">{e(text)}</p>'


def say(label: str, text: str, colour: str = NAVY, bg: str | None = None, rule: str | None = None) -> str:
    box = f"background:{bg};border-left:3px solid {rule};padding:7px 11px;" if bg else ""
    return (f'<p style="font:14px/1.5 {SANS};color:{BODY};margin:7px 0 0;{box}"><b style="color:{colour}">{e(label)}</b> {text}</p>')


def _day(v: Any) -> str:
    return f"{v:%a %d %b}" if hasattr(v, "strftime") else ""


def _date(v: Any) -> str:
    return f"{v:%d %b}" if hasattr(v, "strftime") else (str(v)[:10] if v else "")


def in_days(n: int | None) -> str:
    if n is None:
        return "no deadline stated"
    return "today" if n <= 0 else "tomorrow" if n == 1 else f"in {n} days"


def _money(v: Any, cur: str | None = "EUR") -> str:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return ""
    s = f"{x / 1_000_000:.1f}m" if x >= 1_000_000 else f"{x / 1000:.0f}k" if x >= 1000 else f"{x:.0f}"
    return f"{cur or ''} {s}".strip()


def change(now: int, before: int | None, comparable: bool = True) -> tuple[str, str]:
    """(text, colour) for a change between two counts that are both shown next to it."""
    if not comparable or before is None:
        return "&ndash;", MUTED
    d = now - before
    if d == 0:
        return "same", MUTED
    return (f"+{d}" if d > 0 else str(d)), (GREEN if d > 0 else ORANGE)


def tender_title(t: dict[str, Any]) -> tuple[str, bool]:
    """(what they are buying, translated?) — the summary's English title, or the notice's own title without TED's country and code prefix."""
    if t.get("explained") and t.get("title"):
        return t["title"], True
    raw = str(t.get("title") or "")
    return TED_PREFIX.sub("", raw) or raw, False


def checks(p: dict[str, Any]) -> list[tuple[bool, str]]:
    """The four parts of a tender's fit as plain ticks and warnings."""
    w = p["why"]
    return [(p["service"] >= 2, w["service"][:1].upper() + w["service"][1:]), (p["buyer"] >= 2, w["buyer"]),
            (p["access"] >= 2, "No language or certificate barrier found" if p["access"] >= 2 else w["access"][:1].upper() + w["access"][1:]),
            (p["timing"] >= 1, ("Closes today" if p["days_left"] is not None and p["days_left"] <= 0 else w["timing"][:1].upper() + w["timing"][1:])
             + ("" if p["timing"] >= 1 else ": tight to prepare a bid"))]


# ------------------------------------------------------------------ tenders
def tender_html(t: dict[str, Any]) -> str:
    score = t["score"]
    fg, bg = ("#FFFFFF", PINK_SOLID) if score >= 8 else ("#FFFFFF", NAVY) if score >= 6 else (NAVY, TINT1)
    badge = (f'<td width="72" valign="top" align="center"><div style="background:{bg};padding:9px 4px 8px">'
             f'<div style="font:700 22px/1 {SANS};color:{fg}">{score}<span style="font-size:12px">/10</span></div>'
             f'<div style="font:600 10px/1.3 {SANS};color:{fg};margin-top:4px">{e(t.get("fit") or "")}</div></div></td>')
    title, translated = tender_title(t)
    meta = " &middot; ".join(x for x in (f'<b style="color:{NAVY}">Closes {e(_day(t.get("deadline")))}, {e(in_days(t.get("days_left")))}</b>',
                                          e(_money(t.get("value"))) if t.get("value") else "", "framework agreement" if t.get("framework") else "",
                                          f'{t["months"]} months' if t.get("months") else "", e(t.get("country") or "")) if x)
    body = [f'<p style="font:600 15px/1.4 {SANS};color:{NAVY};margin:0">{e(t["buyer"])}</p>',
            f'<p style="font:15px/1.45 {SANS};color:{BODY};margin:2px 0 0">{e(title)}'
            + ("" if translated else f' <span style="color:{MUTED};font-size:12px">(original language)</span>') + "</p>",
            f'<p {SMALL}>{meta}</p>']
    if t.get("summary"):
        body.append(f'<p style="font:14px/1.55 {SANS};color:{BODY};margin:8px 0 0">{e(t["summary"])}</p>')
    else:
        body.append(f'<p style="font:13px/1.5 {SANS};color:{AMBER};margin:8px 0 0">Sales OS has not read this notice yet, so the fit is judged '
                    f'from its title and main code only. Open it before deciding.</p>')
    if t.get("wants"):
        body.append(say("What they want:", e("; ".join(t["wants"]))))
    if t.get("fit_reason"):
        body.append(say("Why it may fit us:", e(t["fit_reason"]), bg=TINT2, rule=PURPLE))
    ticks = "".join(f'<li style="margin:0 0 2px;color:{BODY}"><span style="color:{GREEN if ok else ORANGE};font-weight:700">{"&#10003;" if ok else "!"}</span>'
                    f'&nbsp; {e(txt)}</li>' for ok, txt in checks({**t["parts"], "days_left": t.get("days_left")}))
    body.append(f'<ul style="list-style:none;font:13px/1.5 {SANS};margin:8px 0 0;padding:0">{ticks}</ul>')
    warn = list(dict.fromkeys(t.get("requirements") or []))
    if warn:
        body.append(say("Watch out:", e("; ".join(warn)), colour=ORANGE, bg=TINT3, rule=ORANGE))
    if t.get("url"):
        body.append(f'<p style="font:14px/1.5 {SANS};margin:8px 0 0">{b._a(t["url"], "Read the notice →", color=PINK_SOLID, bold=True)}</p>')
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>{badge}'
            f'<td valign="top" style="padding-left:14px">{"".join(body)}</td></tr></table>')


def tender_text(t: dict[str, Any]) -> list[str]:
    title, translated = tender_title(t)
    lines = [f' {t["score"]}/10 {t.get("fit") or ""} - {t["buyer"]} ({t.get("country") or "?"}): {title}' + ("" if translated else " (original language)"),
             f'    Closes {_day(t.get("deadline"))}, {in_days(t.get("days_left"))}' + (f' · {_money(t.get("value"))}' if t.get("value") else "")]
    lines.append(f'    {t["summary"]}' if t.get("summary") else "    Not read by Sales OS yet: judged from its title and main code only.")
    if t.get("fit_reason"):
        lines.append(f'    Why it may fit us: {t["fit_reason"]}')
    lines += [f'    {"+" if ok else "!"} {txt}' for ok, txt in checks({**t["parts"], "days_left": t.get("days_left")})]
    if t.get("requirements"):
        lines.append("    Watch out: " + "; ".join(dict.fromkeys(t["requirements"])))
    if t.get("url"):
        lines.append(f'    {t["url"]}')
    return lines


def other_deadlines(d: dict[str, Any]) -> list[dict[str, Any]]:
    """Deadlines on the person's own list that the scored sections and the plan do not already show."""
    intel = d.get("intel") or {}
    shown = {str(t.get("buyer") or "").lower() for t in [*intel.get("act", []), *intel.get("tenders", [])]}
    planned = " ".join(x["what"].lower() for x in d["plan"])
    return [t for t in d["deadlines"] if str(t.get("name") or "").lower() not in shown and str(t.get("name") or "").lower() not in planned]


def tenders_html(d: dict[str, Any], base: str) -> str | None:
    intel = d.get("intel") or {}
    act, new, rest = intel.get("act") or [], intel.get("tenders") or [], other_deadlines(d)
    if not (act or new or rest):
        return None
    rows = []
    if act:
        rows.append(sub(f"Decide soon: closing within 10 days ({len(act)})"))
        rows += [tender_html(t) for t in act]
    if new:
        rows.append(sub(f"New, worth a look ({len(new)})"))
        rows += [tender_html(t) for t in new]
    if rest:
        items = "".join(f'<li style="margin:0 0 4px"><b style="color:{NAVY}">{e(_day(t["date"]))}</b> &middot; '
                        + (b._a(t["url"], t["name"]) if t.get("url") else e(t["name"]))
                        + (f' <span style="color:{MUTED}">{e(t["title"])}</span>' if t.get("title") else "") + "</li>" for t in rest)
        rows.append(sub("Other deadlines on your list this week") + f'<ul style="font:14px/1.5 {SANS};color:{BODY};margin:4px 0 0;padding-left:18px">{items}</ul>')
    return card(f"Tenders · {len(act) + len(new) + len(rest)}", INTRO["tenders"], rows, b._more(base + "/tenders", "All tenders"))


def tenders_text(d: dict[str, Any], base: str) -> list[str]:
    intel = d.get("intel") or {}
    act, new, rest = intel.get("act") or [], intel.get("tenders") or [], other_deadlines(d)
    if not (act or new or rest):
        return []
    out = ["TENDERS", f" {INTRO['tenders']}"]
    if act:
        out.append(" DECIDE SOON: CLOSING WITHIN 10 DAYS")
        for t in act:
            out += tender_text(t)
    if new:
        out.append(" NEW, WORTH A LOOK")
        for t in new:
            out += tender_text(t)
    if rest:
        out.append(" OTHER DEADLINES ON YOUR LIST THIS WEEK")
        out += [f"  {_day(t['date'])}: {t['name']}" + (f" - {t['title']}" if t.get("title") else "") for t in rest]
    return out + [f" All tenders: {base}/tenders", ""]


# ------------------------------------------------------------------ companies showing buying signals
def heat_line(s: dict[str, Any]) -> str:
    n, kinds = s.get("signal_count") or 0, s.get("kinds") or []
    score = f"{s['score']:.1f}" if isinstance(s.get("score"), (int, float)) else "not scored"
    bits = f"{n} live signal{'s' if n != 1 else ''}" + (f" of {len(kinds)} kind{'s' if len(kinds) != 1 else ''} ({', '.join(kinds)})" if kinds else "")
    return f"Account score {score}: {bits}."


def company_html(s: dict[str, Any], base: str) -> str:
    from .deals_recap import confidence
    band = str(s.get("band") or "")
    chip = {"hot": b._chip("Hot", "#FFFFFF", PINK_SOLID), "warm": b._chip("Warm", "#FFFFFF", NAVY)}.get(band, b._chip(band.capitalize() or "New"))
    src = " &middot; ".join(x for x in (e(confidence(s.get("tier"), s.get("sources") or 0)), e(_date(s.get("date"))),
                                         b._a(s["url"], "read the source", color=MUTED) if s.get("url") else "") if x)
    return (f'<p style="margin:0 0 4px">{chip} {b._chip(s.get("basket") or "Signal")}</p>'
            f'<p style="font:600 16px/1.4 {SANS};color:{NAVY};margin:0">{b._a(base + "/accounts/" + s["org_id"], s["org"], bold=True)}'
            + (f' <span style="font-weight:400;font-size:13px;color:{MUTED}">{e(s.get("country") or "")}</span>' if s.get("country") else "") + "</p>"
            + say("What happened:", e(s.get("signal") or s["what"]) + (f'. <span style="color:{MUTED}">{e(s["summary"])}</span>' if s.get("summary") else ""))
            + say("Why it matters:", e(s.get("why") or ""), bg=TINT2, rule=PURPLE)
            + say(f"Why {band or 'listed'}:", e(heat_line(s)))
            + f'<p {SMALL}>{src}</p>')


def companies_html(d: dict[str, Any], base: str) -> str | None:
    items = (d.get("intel") or {}).get("signals") or []
    if not items:
        return None
    return card(f"Companies showing buying signals · {len(items)}", INTRO["companies"], [company_html(s, base) for s in items],
                b._more(base + "/signals", "All buying signals"))


def companies_text(d: dict[str, Any], base: str) -> list[str]:
    items = (d.get("intel") or {}).get("signals") or []
    if not items:
        return []
    out = ["COMPANIES SHOWING BUYING SIGNALS", f" {INTRO['companies']}"]
    for s in items:
        out += [f" [{s.get('band')}] {s['org']} ({s.get('basket')}): {s.get('signal') or s['what']}",
                *([f"    {s['summary']}"] if s.get("summary") else []),
                f"    Why it matters: {s.get('why') or ''}", f"    Why {s.get('band')}: {heat_line(s)}", f"    {base}/accounts/{s['org_id']}"]
    return out + [""]


# ------------------------------------------------------------------ the market
def _fill(t: dict[str, Any]) -> str:
    return b._fill(t)


def _examples(x: dict[str, Any], market: dict[str, Any] | None) -> list[dict[str, Any]]:
    """For a rival-theme pattern: the firms and moves behind it, from the same confirmed moves."""
    if x.get("area") != "rivals" or not market:
        return []
    key = str(x.get("key") or "").split(":", 1)[-1]
    return next((t.get("examples") or [] for t in market.get("themes") or [] if t["key"] == key), [])


def baskets_html(bk: dict[str, Any]) -> str:
    w0, w1 = bk["window"]
    p0, _ = bk["before"]
    th = f'style="{LABEL};font-size:10px;letter-spacing:.08em;color:{MUTED};padding:0 6px 4px;white-space:nowrap"'
    head = (f'<tr><td style="{LABEL};font-size:10px;letter-spacing:.08em;color:{MUTED};padding:0 0 4px">Basket</td>'
            f'<td align="right" {th}>This week</td><td align="right" {th}>Week before</td><td align="right" {th}>Change</td></tr>')
    rows = []
    for r in bk["rows"]:
        ch, col = change(r["companies"], r["companies_before"], bk["comparable"])
        rows.append(f'<tr><td style="font:13px/1.4 {SANS};color:{NAVY};padding:6px 6px 6px 0;border-top:1px solid {LINE}"><b>{e(r["basket"])}</b>'
                    + (f'<br><span style="font-size:12px;color:{MUTED}">{e(r["explain"])}</span>' if r.get("explain") else "") + "</td>"
                    f'<td align="right" valign="top" style="font:600 14px/1.4 {MONO};color:{NAVY};padding:6px;border-top:1px solid {LINE}">{r["companies"]}</td>'
                    f'<td align="right" valign="top" style="font:13px/1.4 {MONO};color:{MUTED};padding:6px;border-top:1px solid {LINE}">{r["companies_before"]}</td>'
                    f'<td align="right" valign="top" style="font:600 13px/1.4 {MONO};color:{col};padding:6px 0;border-top:1px solid {LINE}">{ch}</td></tr>')
    note = ("Companies with a new checked signal in each week (one company with thirty job ads counts once)."
            + ("" if bk["comparable"] else f" No change is shown: {bk['why_not']}. Those counts follow when Sales OS scanned, not the market."))
    return (sub("Buying signals by basket: companies, this week against the week before")
            + f'<p style="font:12px/1.4 {SANS};color:{MUTED};margin:0">This week is {e(_date(w0))} to {e(_date(w1))}; the week before, {e(_date(p0))} to {e(_date(w0))}.</p>'
            + f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin-top:4px">{head}{"".join(rows)}</table>'
            + f'<p {SMALL}>{e(note)}</p>')


def market_html(d: dict[str, Any], base: str) -> str | None:
    ch, bk, mk, intel = d.get("changing"), d.get("baskets"), d.get("market") or {}, d.get("intel") or {}
    rows: list[str] = []
    if ch and ch["kind"] == "patterns":
        items = []
        for x in ch["items"]:
            ex = _examples(x, mk)
            exl = (f'<br><span style="font-size:13px;color:{MUTED}">For example: '
                   + "; ".join(f'{e(m["firm"])}: {e(m["headline"])}' for m in ex[:3]) + "</span>") if ex else ""
            items.append(f'<li style="margin:0 0 10px"><b style="color:{NAVY}">{e(_fill(x["title"]))}</b><br>'
                         f'<span style="font-size:13px;color:{BODY}">{e(_fill(x["basis"]))}</span>'
                         + (f'<br><span style="font-size:13px;color:{BODY}"><b style="color:{PURPLE}">For us:</b> {e(_fill(x["meaning"]))}</span>'
                            if _fill(x["meaning"]) else "") + exl + "</li>")
        rows.append(sub("What is changing") + f'<ul style="font:14px/1.45 {SANS};color:{BODY};margin:4px 0 0;padding-left:18px">{"".join(items)}</ul>')
    elif ch:
        pic = "".join(f'<p {P}>{e(_fill(x["title"]))}</p><p {SMALL}>{e(", ".join(str(i["label"]) + " " + str(i["n"]) for i in x["items"][:4]))}</p>'
                      for x in ch["items"])
        rows.append(sub("The market now") + pic + f'<p {SMALL}>Trends start once there are enough weeks of data to compare.</p>')
    if bk and bk.get("rows"):
        rows.append(baskets_html(bk))
    if mk.get("demand"):
        days = mk.get("demand_days")
        cells = "".join(
            f'<tr><td style="font:13px/1.4 {SANS};color:{NAVY};padding:4px 6px 4px 0;border-top:1px solid {LINE}">{e(x["label"])}</td>'
            f'<td align="right" style="font:600 13px/1.4 {MONO};color:{NAVY};padding:4px 6px;border-top:1px solid {LINE}">{x["now"]}</td>'
            f'<td align="right" style="font:13px/1.4 {MONO};color:{MUTED};padding:4px 6px;border-top:1px solid {LINE}">{x["before"]}</td>'
            f'<td align="right" style="font:600 13px/1.4 {MONO};color:{change(x["now"], x["before"], x["pct"] is not None)[1]};padding:4px 0;border-top:1px solid {LINE}">'
            f'{change(x["now"], x["before"], x["pct"] is not None)[0]}</td></tr>' for x in mk["demand"])
        head = (f'<tr><td style="{LABEL};font-size:10px;color:{MUTED}">Market</td><td align="right" style="{LABEL};font-size:10px;color:{MUTED};padding:0 6px">'
                f'Last {days} days</td><td align="right" style="{LABEL};font-size:10px;color:{MUTED};padding:0 6px">{days} days before</td>'
                f'<td align="right" style="{LABEL};font-size:10px;color:{MUTED}">Change</td></tr>')
        rows.append(sub("Where the demand is: companies with a buying signal, by market")
                    + f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin-top:4px">{head}{cells}</table>'
                    + f'<p {SMALL}>A change is shown once there are enough companies behind the earlier figure.</p>')
    moves, waiting = intel.get("moves") or [], int(intel.get("moves_waiting") or 0)
    if moves or mk.get("active") or waiting:
        parts = []
        if moves:
            parts += [f'<li style="margin:0 0 8px"><b style="color:{NAVY}">{e(m["competitor"])}</b> '
                      f'<span style="color:{MUTED}">&middot; {e(m["type"])}</span><br>{e(m["headline"])}'
                      + (f'<br><span style="font-size:13px"><b style="color:{PURPLE}">For us:</b> {e(m["so_what"])}</span>' if m.get("so_what") else "")
                      + (f' {b._a(m["url"], "source", color=MUTED)}' if m.get("url") else "") + "</li>" for m in moves]
        if mk.get("active"):
            act = ", ".join(f'{a["firm"]} ({a["moves"]})' for a in mk["active"])
            parts.append(f'<li style="margin:0 0 8px;color:{BODY}">Most active in the last {mk.get("window_days", 30)} days, by confirmed moves: {e(act)}. '
                         f'{mk.get("moves_now", 0)} confirmed moves in all, {mk.get("moves_before", 0)} in the {mk.get("window_days", 30)} days before.</li>')
        rows.append(sub("Rivals: confirmed moves this week") + f'<ul style="font:14px/1.45 {SANS};color:{BODY};margin:4px 0 0;padding-left:18px">{"".join(parts)}</ul>'
                    + (f'<p {SMALL}>{waiting} more possible move{"s" if waiting != 1 else ""} found this week {"are" if waiting != 1 else "is"} waiting for a person to confirm '
                       f'or reject {"them" if waiting != 1 else "it"}; {"they are" if waiting != 1 else "it is"} not counted until then. '
                       f'{b._a(base + "/admin/competitor-moves", "Review them", color=PINK_SOLID)}</p>' if waiting else ""))
    j = mk.get("jobs")
    if j:
        c4 = j.get("change_4w")
        trend = f', {"+" if c4 > 0 else ""}{c4}% against 4 weeks earlier' if isinstance(c4, (int, float)) else ""
        rows.append(sub("Hiring market in Poland") + f'<p {P}>{j["offers"]:,} active IT job offers on justjoin.it{e(trend)}.</p>'
                    f'<p {SMALL}>More offers means engineers are scarce, so team extension lands better; fewer means clients hire more easily.</p>')
    if not rows:
        return None
    from .deals_recap import source_line
    from .market_review import SOURCE
    rows.append(source_line(SOURCE, STYLE))
    return card("The market", INTRO["market"], rows, b._more(base + "/market", "Open market trends"))


def market_text(d: dict[str, Any], base: str) -> list[str]:
    ch, bk, mk, intel = d.get("changing"), d.get("baskets"), d.get("market") or {}, d.get("intel") or {}
    out: list[str] = []
    if ch and ch["kind"] == "patterns":
        out.append(" WHAT IS CHANGING")
        for x in ch["items"]:
            out += [f"  - {_fill(x['title'])}: {_fill(x['basis'])}"] + ([f"    For us: {_fill(x['meaning'])}"] if _fill(x["meaning"]) else [])
            ex = _examples(x, mk)
            if ex:
                out.append("    For example: " + "; ".join(f"{m['firm']}: {m['headline']}" for m in ex[:3]))
    if bk and bk.get("rows"):
        w0, w1 = bk["window"]
        p0, _ = bk["before"]
        out.append(f" BUYING SIGNALS BY BASKET (companies, {_date(w0)}-{_date(w1)} against {_date(p0)}-{_date(w0)})")
        for r in bk["rows"]:
            c, _col = change(r["companies"], r["companies_before"], bk["comparable"])
            out.append(f"  {r['basket']}: {r['companies']} (week before {r['companies_before']}" + (f", {c})" if bk["comparable"] else ")"))
        if not bk["comparable"]:
            out.append(f"  No change shown: {bk['why_not']}.")
    for x in mk.get("demand") or []:
        out.append(f"  Demand - {x['label']}: {x['now']} companies (before: {x['before']})")
    for m in intel.get("moves") or []:
        out.append(f"  Rival - {m['competitor']} ({m['type']}): {m['headline']}" + (f" For us: {m['so_what']}" if m.get("so_what") else ""))
    if intel.get("moves_waiting"):
        out.append(f"  {intel['moves_waiting']} possible rival moves are waiting for review: {base}/admin/competitor-moves")
    if mk.get("jobs"):
        out.append(f"  IT job offers in Poland: {mk['jobs']['offers']:,}")
    return (["THE MARKET", f" {INTRO['market']}", *out, f" Market trends: {base}/market", ""]) if out else []


# ------------------------------------------------------------------ deals
def deals_html(d: dict[str, Any], base: str) -> str | None:
    r = d.get("deals")
    if not r:
        return None
    from .deals_recap import deals_source, html_deals, source_line
    rows = html_deals(r, base, STYLE)
    title = "Your deals" if r["scope"] == "yours" else "The pipeline"
    return card(title, INTRO["deals"], [*rows, source_line(deals_source(r), STYLE)], b._more(base + "/forecast", "Open the forecast"))


# ------------------------------------------------------------------ the whole email
def summary_line(d: dict[str, Any]) -> str:
    intel = d.get("intel") or {}
    bits = []
    if d["plan"]:
        bits.append(f"{len(d['plan'])} thing{'s' if len(d['plan']) != 1 else ''} to do (about {b._dur(d['plan_minutes'])})")
    t = len(intel.get("act") or [])
    if t:
        bits.append(f"{t} tender{'s' if t != 1 else ''} to decide on")
    c = len(intel.get("signals") or [])
    if c:
        bits.append(f"{c} compan{'ies' if c != 1 else 'y'} showing new buying signals")
    return ("Today: " + ", ".join(bits) + ".") if bits else "No actions waiting: a good day to prospect."


def stats(d: dict[str, Any], meet: list[dict[str, Any]]) -> list[tuple[int, str]]:
    intel = d.get("intel") or {}
    return [(len(d["plan"]), "To do"), (len(meet), "Meetings"), (len(intel.get("act") or []) or len(d["deadlines"]), "Tenders to decide"),
            (len(intel.get("signals") or []) or len(d["news"]), "Companies with signals")]


def attention(d: dict[str, Any]) -> list[str]:
    """What is broken and changes what the email can say, in words a seller can act on."""
    out = list(((d.get("intel") or {}).get("health") or {}).get("red") or [])
    err = (d.get("calendar") or {}).get("error")
    if err:
        out.append(err.rstrip("."))
    return out


def render_html(d: dict[str, Any], base: str, tz: ZoneInfo) -> str:
    meet = b._meetings(d, tz)
    hello = f"Good morning{', ' + e(d['name']) if d['name'] else ''}."
    when = f"{d['weekday']} {d['date'].day} {d['date'].strftime('%b')}"
    logo = (f'<img src="{e(base + "/brand/mark.png")}" width="28" height="28" alt="The Codest" '
            f'style="display:inline-block;vertical-align:middle;border:0;margin-right:10px">' if base else "")
    out = [f'<tr><td style="background:{NAVY};border-top:4px solid {PINK};padding:28px 32px 30px">'
           f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td>{logo}'
           f'<span style="{LABEL};color:{ON_NAVY};vertical-align:middle;white-space:nowrap">Sales OS &middot; Daily brief</span></td></tr></table>'
           f'<p style="{LABEL};color:{PURPLE};margin:26px 0 0">{e(when)}</p>'
           f'<h1 style="font:600 30px/1.15 {SANS};color:#FFFFFF;margin:8px 0 8px;letter-spacing:-.01em">{hello}</h1>'
           f'<p style="font:16px/1.5 {SANS};color:{ON_NAVY};margin:0">{e(summary_line(d))}</p></td></tr>']
    cells = "".join(f'<td width="25%" valign="top" style="padding:16px 8px 16px 20px;{"border-left:1px solid " + LINE + ";" if i else ""}">'
                    f'<div style="font:600 28px/1 {SANS};color:{PINK if n and i == 0 else NAVY}">{n}</div>'
                    f'<div style="{LABEL};font-size:10px;color:{MUTED};margin-top:6px">{e(lab)}</div></td>' for i, (n, lab) in enumerate(stats(d, meet)))
    out.append(f'<tr><td style="padding:0 0 16px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
               f'style="background:#FFFFFF;border:1px solid {LINE};border-top:0"><tr>{cells}</tr></table></td></tr>')
    lines = b.bluf(d)
    if lines:
        items = "".join(f'<li style="margin:0 0 6px">{e(x)}</li>' for x in lines)
        out.append(f'<tr><td style="padding:0 0 16px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{NAVY}">'
                   f'<tr><td style="padding:18px 24px"><p style="{LABEL};color:{PURPLE};margin:0 0 8px">Today in 30 seconds</p>'
                   f'<ul style="font:15px/1.5 {SANS};color:#FFFFFF;margin:0;padding-left:18px">{items}</ul></td></tr></table></td></tr>')
    red = attention(d)
    if red:
        items = "".join(f'<li style="margin:0 0 4px">{e(x)}.</li>' for x in red)
        out.append(f'<tr><td style="padding:0 0 16px"><div style="font:13px/1.5 {SANS};color:{BODY};background:{TINT3};border-left:3px solid {ORANGE};'
                   f'padding:12px 16px"><b style="color:{NAVY}">Needs attention</b><ul style="margin:4px 0 0;padding-left:18px">{items}</ul></div></td></tr>')
    # 1. plan
    if d["plan"]:
        rows = []
        for i, x in enumerate(d["plan"], 1):
            extra = " &middot; ".join(s for s in (f"<b style='color:{NAVY}'>Ask for</b> {e(x['ask'])}" if x["ask"] else "",
                                                   f"<b style='color:{NAVY}'>Offer</b> {e(x['fit'])}" if x["fit"] else "") if s)
            rows.append(f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>'
                        f'<td width="40" valign="top" style="font:600 13px/1.6 {MONO};color:{PINK}">{i:02d}</td><td valign="top">'
                        f'<p {P}>{b._a(base + x["path"], x["what"], bold=True)}</p>'
                        + (f'<p {SMALL}>{e(x["why"])}</p>' if x["why"] else "") + (f'<p {SMALL}>{extra}</p>' if extra else "")
                        + f'</td><td width="70" align="right" valign="top">{b._chip("~" + str(x["minutes"]) + " min")}</td></tr></table>')
        foot = b._more(base + "/today", f"{d['more_actions']} more on Today") if d["more_actions"] else ""
        out.append(card(f"Plan for today · {b._dur(d['plan_minutes'])}", INTRO["plan"], rows, foot))
    # 2. calendar
    cal = d["calendar"]
    rows = [f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>'
            f'<td width="72" valign="top" style="font:600 13px/1.6 {MONO};color:{NAVY}">{e(m["time"])}</td><td valign="top">'
            f'<p {P}>{b._a(m["link"], m["title"]) if m["link"] else e(m["title"])}</p>'
            + (f'<p {SMALL}>with {e(m["with"])}</p>' if m["with"] else "") + "</td></tr></table>" for m in meet]
    if not meet and cal["connected"] and not cal["error"]:
        rows.append(f'<p {P}>Nothing booked today. Time to open new conversations.</p>')
    if cal["error"]:
        rows.append(f'<p style="font:13px/1.5 {SANS};color:{ORANGE};margin:0">{e(cal["error"])}</p>')
    foot = b._more(base + "/connections", "Connect Google Calendar" if not cal["connected"] else "Check the connection") if (not cal["connected"] or cal["error"]) else ""
    if not cal["connected"]:
        rows.append(f'<p {P}>Your Google Calendar is not connected, so only Pipedrive activities show here.</p>')
    out.append(card("In your calendar", INTRO["calendar"], rows, foot))
    # 3. tenders
    t = tenders_html(d, base)
    if t:
        out.append(t)
    # 4. deals
    dl = deals_html(d, base)
    if dl:
        out.append(dl)
    if d.get("deal_news"):
        from .deals_recap import html_news, source_line
        out.append(card("News at your open deals", None, [*html_news(d["deal_news"], base, STYLE),
                        source_line("Checked buying signals at the companies of your open deals; each says what kind of source it came from.", STYLE)],
                        b._more(base + "/signals", "All buying signals")))
    # 5. companies
    c = companies_html(d, base)
    if c:
        out.append(c)
    elif d["news"]:
        rows = [f'<p {P}>{b._a(base + n["path"], n["name"], bold=True)}</p>' + (f'<p {SMALL}>{e(n["text"])}</p>' if n.get("text") else "") for n in d["news"]]
        out.append(card("Your accounts: what changed", None, rows))
    # 6. market
    m = market_html(d, base)
    if m:
        out.append(m)
    elif d["moves"]:
        rows = [f'<p {P}><b style="color:{NAVY}">{e(x["name"])}</b> {e(x["headline"])}</p>'
                + (say("For us:", e(x["so_what"]), bg=TINT2, rule=PURPLE) if x.get("so_what") else "") for x in d["moves"]]
        out.append(card("Rivals", None, rows, b._more(base + "/competitors/changed", "All competitor moves")))
    if d["notes"]:
        out.append(f'<tr><td style="padding:0 0 16px"><p style="font:13px/1.5 {SANS};color:{BODY};background:{TINT3};border-left:3px solid {ORANGE};'
                   f'padding:12px 16px;margin:0"><b style="color:{NAVY}">Data note:</b> {e("; ".join(d["notes"]))}. '
                   f'A quiet list may mean missing data, not a quiet market.</p></td></tr>')
    # behind this email: what was read, what it cost, how to read it
    h = (d.get("intel") or {}).get("health")
    behind = ""
    if h:
        spend = ", ".join(f'{s["provider"]} ${s["usd"]:.2f}' for s in h["spend_month"]) or "no paid calls"
        behind = (f' <b style="color:{NAVY}">Collected in the last 24 h:</b> {h["docs_24h"]:,} pages read, {h["events_24h"]:,} findings, {h["notices_24h"]} tenders '
                  f'({h["icp_notices_24h"]} in our sectors) from {h["sources_active"]} sources' + (f', {h["sources_failed"]} failing' if h["sources_failed"] else "")
                  + f'. AI and search spend ${h["spend_24h"]:.2f} in 24 h; this month {e(spend)}.')
    out.append(f'<tr><td style="padding:0 0 16px"><p style="font:12px/1.6 {SANS};color:{MUTED};margin:0;padding:12px 16px;border:1px solid {LINE};background:#FFFFFF">'
               f'<b style="color:{NAVY}">How to read this email:</b> {e(b.TRUST_NOTE)}{behind}</p></td></tr>')
    out.append(f'<tr><td align="center" style="padding:12px 0 28px"><table role="presentation" cellpadding="0" cellspacing="0"><tr>'
               f'<td style="background:{PINK_SOLID};border:2px solid {NAVY};box-shadow:4px 4px 0 {PURPLE}">'
               f'<a href="{e(base + "/today")}" style="display:inline-block;padding:14px 28px;font:600 14px/1 {SANS};color:#FFFFFF;'
               f'text-decoration:none;letter-spacing:.02em">Open Today &rarr;</a></td></tr></table></td></tr>')
    out.append(f'<tr><td align="center" style="padding:0 0 8px;{LABEL};font-size:10px;color:{MUTED}">The Codest &middot; In code we trust</td></tr>'
               f'<tr><td align="center" style="font:12px/1.5 {SANS};color:{MUTED};padding:0 0 4px">Sent by the Sales OS each working morning. '
               f'{b._a(base + "/connections", "Settings", color=MUTED)}</td></tr>')
    pre = e(b.subject(d))
    return ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta name="color-scheme" content="light"><title>Your day</title>'
            '<link href="https://fonts.googleapis.com/css2?family=Fira+Sans:wght@400;600&display=swap" rel="stylesheet"></head>'
            f'<body style="margin:0;padding:0;background:{TINT2}">'
            f'<div style="display:none;max-height:0;overflow:hidden;opacity:0;color:{TINT2}">{pre}</div>'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{TINT2}"><tr><td align="center" style="padding:24px 12px">'
            '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:640px">'
            + "".join(out) + "</table></td></tr></table></body></html>")


def render_text(d: dict[str, Any], base: str, tz: ZoneInfo) -> str:
    out = [f"Good morning{' ' + d['name'] if d['name'] else ''}. Here is your {d['weekday']}.", summary_line(d), ""]
    if b.bluf(d):
        out += ["TODAY IN 30 SECONDS"] + [f" - {x}" for x in b.bluf(d)] + [""]
    red = attention(d)
    if red:
        out += ["NEEDS ATTENTION: " + "; ".join(red), ""]
    if d["plan"]:
        out.append(f"PLAN FOR TODAY (about {b._dur(d['plan_minutes'])})")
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
    meet = b._meetings(d, tz)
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
    out += tenders_text(d, base)
    if d.get("deals"):
        from .deals_recap import deals_source, text_deals
        out += text_deals(d["deals"]) + [f" Source: {deals_source(d['deals'])}", f" Forecast: {base}/forecast", ""]
    if d.get("deal_news"):
        from .deals_recap import text_news
        out += text_news(d["deal_news"]) + [""]
    comp = companies_text(d, base)
    if comp:
        out += comp
    elif d["news"]:
        out.append("YOUR ACCOUNTS: WHAT CHANGED")
        out += [f" - {n['name']}: {n['text'] or ''}".rstrip(": ") for n in d["news"]] + [""]
    mk = market_text(d, base)
    if mk:
        out += mk
    elif d["moves"]:
        out.append("RIVALS")
        out += [f" - {m['name']}: {m['headline']}" + (f" For us: {m['so_what']}" if m.get("so_what") else "") for m in d["moves"]] + [""]
    if d["notes"]:
        out += ["Data note: " + "; ".join(d["notes"]) + ". A quiet list may mean missing data, not a quiet market.", ""]
    h = (d.get("intel") or {}).get("health")
    if h:
        spend = ", ".join(f'{s["provider"]} ${s["usd"]:.2f}' for s in h["spend_month"]) or "no paid calls"
        out += [f'Collected in 24 h: {h["docs_24h"]} pages, {h["events_24h"]} findings, {h["notices_24h"]} tenders ({h["icp_notices_24h"]} in our sectors), '
                f'{h["sources_active"]} sources. Spend: ${h["spend_24h"]:.2f} in 24 h; month {spend}.', ""]
    out += [f"How to read this email: {b.TRUST_NOTE}", "", f"Open Today: {base}/today"]
    return "\n".join(out).rstrip() + "\n"
