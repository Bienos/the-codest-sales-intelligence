"""How the intelligence digest looks: dense, scannable cards, not a newsletter.

Reading techniques used on purpose:
* inverted pyramid: each item opens with who and what in bold, then the one-line "why it matters", then detail;
* one score per item (0 to 10) with the four parts that make it (S service, B buyer, A access, T timing), so a glance says how good
  and a second glance says why;
* fixed labels in the same place every day (What they want / Why it matches / Watch out / Do next), so the eye learns where to look;
* colour carries meaning only: pink for "act now", navy for facts, purple for our view, orange for warnings;
* numbers as digits, dates as "Tue 30 Dec (12 days)", no codes in the text (codes stay behind the link).
Inline styles and tables only, as email clients need. Every value is escaped."""
from __future__ import annotations

from typing import Any

from . import daily_brief as b
from .intel import count_items

e, P, SMALL, LABEL, SANS, MONO = b._e, b.P, b.SMALL, b.LABEL, b.SANS, b.MONO
NAVY, PINK, PINK_SOLID, PURPLE, ORANGE = b.NAVY, b.PINK, b.PINK_SOLID, b.PURPLE, b.ORANGE
BODY, MUTED, LINE, TINT1, TINT2, TINT3 = b.BODY, b.MUTED, b.LINE, b.TINT1, b.TINT2, b.TINT3
GREEN, AMBER = "#0B6B3A", "#8A5A00"


def _score_colour(n: float | None) -> tuple[str, str]:
    if n is None:
        return NAVY, TINT1
    return ("#FFFFFF", PINK_SOLID) if n >= 8 else ("#FFFFFF", NAVY) if n >= 6 else (NAVY, TINT1)


def _score(n: int) -> str:
    fg, bg = _score_colour(n)
    return (f'<td width="58" valign="top" align="center"><div style="background:{bg};padding:9px 4px 7px">'
            f'<div style="font:700 22px/1 {SANS};color:{fg}">{n}</div><div style="font:600 9px/1.3 {MONO};color:{fg};letter-spacing:.08em">/ 10</div></div></td>')


def _parts(p: dict[str, Any]) -> str:
    bits = [("S", p["service"], 3, p["why"]["service"]), ("B", p["buyer"], 3, p["why"]["buyer"]), ("A", p["access"], 2, p["why"]["access"]),
            ("T", p["timing"], 2, p["why"]["timing"])]
    return " ".join(f'<span title="{e(w)}" style="display:inline-block;font:600 11px/1 {MONO};color:{NAVY};background:{TINT1};padding:3px 5px;'
                     f'margin:0 3px 3px 0">{k} {v}/{m}</span>' for k, v, m, w in bits)


def _labelled(label: str, text: str, colour: str = NAVY, bg: str | None = None, rule: str | None = None) -> str:
    box = f"background:{bg};border-left:3px solid {rule};padding:6px 10px;" if bg else ""
    return (f'<p style="font:13px/1.5 {SANS};color:{BODY};margin:6px 0 0;{box}">'
            f'<b style="font:600 10px/1 {MONO};letter-spacing:.1em;text-transform:uppercase;color:{colour}">{e(label)}</b>&nbsp; {text}</p>')


def _when(t: dict[str, Any]) -> str:
    if not t.get("deadline"):
        return "no deadline stated"
    d = t["deadline"]
    return f'{d:%a %d %b} ({t["days_left"]} day{"s" if t["days_left"] != 1 else ""})'


def _money(v: Any, cur: str | None = "EUR") -> str:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return ""
    s = f"{x / 1_000_000:.1f} m" if x >= 1_000_000 else f"{x / 1000:.0f} k" if x >= 1000 else f"{x:.0f}"
    return f"{s} {cur or ''}".strip()


def _tender(t: dict[str, Any], urgent: bool = False) -> str:
    head = f'{e(t["buyer"])}' + (f' <span style="font-weight:400;color:{MUTED}">&middot; {e(t["buyer_note"])}</span>' if t.get("buyer_note") else "")
    meta = " &middot; ".join(x for x in (e(t.get("country") or ""), f'closes {e(_when(t))}', e(_money(t.get("value"))),
                                          "framework" if t.get("framework") else "", f'{t["months"]} months' if t.get("months") else "") if x)
    badges = (b._chip("New", "#FFFFFF", PINK_SOLID) + " " if t.get("new") else "") + (b._chip("Closing soon", "#FFFFFF", ORANGE) if urgent else "")
    body = [f'<p style="margin:0 0 4px">{badges}</p>' if badges.strip() else "",
            f'<p style="font:600 15px/1.4 {SANS};color:{NAVY};margin:0">{head}</p>',
            f'<p {P}>{b._a(t["url"], t["title"]) if t.get("url") else e(t["title"])}</p>',
            f'<p {SMALL}>{meta}</p>']
    if t.get("summary"):
        body.append(f'<p style="font:14px/1.55 {SANS};color:{BODY};margin:8px 0 0">{e(t["summary"])}</p>')
    if t.get("wants"):
        body.append(_labelled("What they want", e("; ".join(t["wants"]))))
    why = t.get("fit_reason") or f'{t["parts"]["why"]["service"]}; {t["parts"]["why"]["buyer"]}'
    body.append(_labelled("Why it matches", e(why), colour=NAVY, bg=TINT2, rule=PURPLE))
    warn = [*t.get("requirements", [])]
    if t["parts"]["access"] < 2:
        warn.append(t["parts"]["why"]["access"])
    if warn:
        body.append(_labelled("Watch out", e("; ".join(dict.fromkeys(warn))), colour=ORANGE, bg=TINT3, rule=ORANGE))
    if not t.get("explained"):
        body.append(f'<p {SMALL}>Not explained yet: scored from the title and codes only.</p>')
    body.append(f'<p style="margin:8px 0 0">{_parts(t["parts"])}</p>')
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>{_score(t["score"])}'
            f'<td valign="top" style="padding-left:14px">{"".join(body)}</td></tr></table>')


def _signal(s: dict[str, Any], base: str) -> str:
    band = {"hot": ("Hot", "#FFFFFF", PINK_SOLID), "warm": ("Warm", "#FFFFFF", NAVY)}.get(str(s["band"]), (str(s["band"]).capitalize(), NAVY, TINT1))
    meta = " &middot; ".join(x for x in (e(s.get("country") or ""), e(s["what"]), f'rule {e(s["rule"])}' if s.get("rule") else "") if x)
    src = f' &middot; {b._a(s["url"], "source", color=MUTED)}' if s.get("url") else ""
    return (f'<p style="margin:0 0 4px">{b._chip(band[0], band[1], band[2])}</p>'
            f'<p style="font:600 15px/1.4 {SANS};color:{NAVY};margin:0">{b._a(base + "/accounts/" + s["org_id"], s["org"], bold=True)}</p>'
            f'<p {SMALL}>{meta}{src}</p>' + (f'<p style="font:14px/1.55 {SANS};color:{BODY};margin:6px 0 0">{e(s["summary"])}</p>' if s.get("summary") else ""))


def _move(m: dict[str, Any]) -> str:
    tag = b._chip(m["type"].capitalize()) + ("" if m["confirmed"] else " " + b._chip("Unreviewed", AMBER, TINT3))
    head = f'<b style="color:{NAVY}">{e(m["competitor"])}</b> {e(m["headline"])}'
    out = [f'<p style="margin:0 0 4px">{tag}</p>', f'<p {P}>{head}</p>']
    if m.get("detail"):
        out.append(f'<p {SMALL}>{e(m["detail"])}</p>')
    if m.get("so_what"):
        out.append(_labelled("So what for us", e(m["so_what"]), bg=TINT2, rule=PURPLE))
    if m.get("url"):
        out.append(f'<p {SMALL}>{b._a(m["url"], "Source", color=MUTED)}</p>')
    return "".join(out)


def _pulse(rows: list[dict[str, Any]]) -> str:
    cells = []
    for r in rows:
        if r["change"] is None:
            ch, col = ("new" if r["this_week"] else "&ndash;"), NAVY
        else:
            pct = round(r["change"] * 100)
            ch, col = (f"&#9650; {pct}%" if pct > 0 else f"&#9660; {abs(pct)}%" if pct < 0 else "0%"), (GREEN if pct > 0 else ORANGE if pct < 0 else NAVY)
        weight = "700" if r["moving"] else "400"
        cells.append(f'<tr><td style="font:{weight} 13px/1.5 {SANS};color:{NAVY};padding:5px 0;border-top:1px solid {LINE}">{e(r["label"])}</td>'
                     f'<td align="right" style="font:600 13px/1.5 {MONO};color:{NAVY};padding:5px 8px;border-top:1px solid {LINE}">{r["this_week"]}</td>'
                     f'<td align="right" style="font:13px/1.5 {MONO};color:{MUTED};padding:5px 8px;border-top:1px solid {LINE}">{r["last_week"]}</td>'
                     f'<td align="right" style="font:600 13px/1.5 {MONO};color:{col};padding:5px 0;border-top:1px solid {LINE}">{ch}</td></tr>')
    head = (f'<tr><td style="{LABEL};font-size:10px;color:{MUTED}">Kind</td><td align="right" style="{LABEL};font-size:10px;color:{MUTED};padding:0 8px">This wk</td>'
            f'<td align="right" style="{LABEL};font-size:10px;color:{MUTED};padding:0 8px">Last wk</td><td align="right" style="{LABEL};font-size:10px;color:{MUTED}">Change</td></tr>')
    return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{head}{"".join(cells)}</table>'


def html_banner(intel: dict[str, Any]) -> str:
    """Red flags, shown right under the header so a broken feed is seen before anything else."""
    red = intel["health"]["red"]
    return ("" if not red else f'<tr><td style="padding:0 0 16px"><p style="font:13px/1.5 {SANS};color:{BODY};background:{TINT3};border-left:3px solid {ORANGE};'
            f'padding:12px 16px;margin:0"><b style="color:{NAVY}">Needs attention:</b> {e("; ".join(red))}.</p></td></tr>')


def html_sections(intel: dict[str, Any], base: str, part: str = "all") -> list[str]:
    """The card rows to put into the brief's HTML. ``part``: "action" (tenders to act on, new tenders, accounts lighting up), "context"
    (competitor moves, market pulse, deals gone quiet, the collection line) or "all" (both, in that order)."""
    if part == "all":
        return html_sections(intel, base, "action") + html_sections(intel, base, "context")
    out: list[str] = []
    h = intel["health"]
    if part == "context":
        return _context_sections(intel, base, h)
    if intel["act"]:
        out.append(b._card("Act today: tenders closing soon", [_tender(t, urgent=True) for t in intel["act"]]))
    if intel["tenders"]:
        out.append(b._card(f"New tenders worth a look · {len(intel['tenders'])}", [_tender(t) for t in intel["tenders"]],
                           b._more(base + "/tenders", "All tenders")))
    if intel["signals"]:
        out.append(b._card("Accounts lighting up", [_signal(s, base) for s in intel["signals"]], b._more(base + "/today", "Open Today")))
    return out


def _context_sections(intel: dict[str, Any], base: str, h: dict[str, Any]) -> list[str]:
    out: list[str] = []
    if intel["moves"]:
        out.append(b._card("Competitor moves", [_move(m) for m in intel["moves"]], b._more(base + "/competitors/changed?period=all", "All competitor moves")))
    if intel["pulse"]:
        out.append(b._card("Market pulse: this week against last", [_pulse(intel["pulse"])],
                           f'<p {SMALL}>Bold rows moved by 30% or more on at least {5} events. Counted from what we collected, not searched.</p>'))
    if intel["pipeline"]:
        rows = [f'<p {P}><b style="color:{NAVY}">{e(d["title"])}</b></p><p {SMALL}>{e(d["stage"] or "")} &middot; quiet {d["days_quiet"]} days'
                + (f' &middot; {e(_money(d["value"], d["currency"]))}' if d.get("value") else "") + "</p>" for d in intel["pipeline"]]
        out.append(b._card("Pipeline: deals gone quiet", rows))
    spend = ", ".join(f'{s["provider"]} ${s["usd"]:.2f}' for s in h["spend_month"]) or "no paid calls"
    out.append(f'<tr><td style="padding:0 0 16px"><p style="font:12px/1.6 {SANS};color:{MUTED};margin:0">'
               f'<b style="color:{NAVY}">Collection, last 24 h:</b> {h["docs_24h"]} pages read, {h["events_24h"]} findings, {h["notices_24h"]} tenders '
               f'({h["icp_notices_24h"]} in our sectors) from {h["sources_active"]} active sources'
               + (f', {h["sources_failed"]} failing' if h["sources_failed"] else "")
               + f'. <b style="color:{NAVY}">AI and search spend:</b> ${h["spend_24h"]:.2f} in 24 h; this month {e(spend)}.</p></td></tr>')
    return out


def text_sections(intel: dict[str, Any], base: str) -> list[str]:
    out: list[str] = []
    h = intel["health"]
    if h["red"]:
        out += ["NEEDS ATTENTION: " + "; ".join(h["red"]), ""]

    def tender_lines(t: dict[str, Any]) -> list[str]:
        p = t["parts"]
        lines = [f' [{t["score"]}/10] {t["buyer"]} ({t.get("country") or "?"}): {t["title"]}',
                 f'    Closes {_when(t)}' + (f' · {_money(t.get("value"))}' if t.get("value") else "") + f' · S{p["service"]} B{p["buyer"]} A{p["access"]} T{p["timing"]}']
        if t.get("summary"):
            lines.append(f'    {t["summary"]}')
        lines.append(f'    Why it matches: {t.get("fit_reason") or p["why"]["service"]}')
        if t.get("requirements") or p["access"] < 2:
            lines.append("    Watch out: " + "; ".join(dict.fromkeys([*t.get("requirements", []), *([p["why"]["access"]] if p["access"] < 2 else [])])))
        if t.get("url"):
            lines.append(f'    {t["url"]}')
        return lines
    if intel["act"]:
        out.append("ACT TODAY: TENDERS CLOSING SOON")
        for t in intel["act"]:
            out += tender_lines(t)
        out.append("")
    if intel["tenders"]:
        out.append("NEW TENDERS WORTH A LOOK")
        for t in intel["tenders"]:
            out += tender_lines(t)
        out += [f" All tenders: {base}/tenders", ""]
    if intel["signals"]:
        out.append("ACCOUNTS LIGHTING UP")
        for s in intel["signals"]:
            out.append(f' [{s["band"]}] {s["org"]}: {s["what"]}' + (f' - {s["summary"]}' if s.get("summary") else ""))
        out.append("")
    if intel["moves"]:
        out.append("COMPETITOR MOVES")
        for m in intel["moves"]:
            out.append(f' - {m["competitor"]} ({m["type"]}{"" if m["confirmed"] else ", unreviewed"}): {m["headline"]}'
                       + (f' So what: {m["so_what"]}' if m.get("so_what") else ""))
        out.append("")
    if intel["pulse"]:
        out.append("MARKET PULSE (this week / last week)")
        for r in intel["pulse"]:
            ch = "new" if r["change"] is None else f'{round(r["change"] * 100):+d}%'
            out.append(f' {"*" if r["moving"] else " "} {r["label"]}: {r["this_week"]} / {r["last_week"]} ({ch})')
        out.append("")
    if intel["pipeline"]:
        out.append("PIPELINE: DEALS GONE QUIET")
        out += [f' - {d["title"]} ({d["stage"]}), quiet {d["days_quiet"]} days' for d in intel["pipeline"]]
        out.append("")
    spend = ", ".join(f'{s["provider"]} ${s["usd"]:.2f}' for s in h["spend_month"]) or "no paid calls"
    out += [f'Collection, 24 h: {h["docs_24h"]} pages, {h["events_24h"]} findings, {h["notices_24h"]} tenders ({h["icp_notices_24h"]} ICP), '
            f'{h["sources_active"]} active sources. Spend: ${h["spend_24h"]:.2f} in 24 h; month {spend}.', ""]
    return out


__all__ = ["html_banner", "html_sections", "text_sections", "count_items"]
