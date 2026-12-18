"""The morning email's "Competitors and market" section: who among the rivals is most active, what they are moving on, where demand for
engineering help is rising in our markets, and the Polish IT job market. Read from what collection already stored, with the same
helpers as the Market trends page (ri.market_pulse), so the email and the page agree. No web or model call at send time.

Evidence only: confirmed competitor moves (candidates waiting on review are not counted), our own buying signals, the job board's weekly
count. A figure with too little behind it says so (None), never zero.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from ..access import Principal
from ..db import Conn

WINDOW_DAYS = 30
SOURCE = ("Competitor moves from the competitor tracker, confirmed by review only (rivals' own sites, press, company registers), each "
          "with its source on the Competitors screen; demand from our checked buying signals; job offers from justjoin.it's public count.")
ACTIVE_SHOWN = 5


def _date(v: Any) -> str:
    return v.isoformat()[:10] if hasattr(v, "isoformat") else str(v or "")[:10]


def review(conn: Conn, p: Principal, now: datetime) -> dict[str, Any] | None:
    from ..market_pulse import FOCUS, demand, job_market, recent_moves
    out: dict[str, Any] = {"window_days": WINDOW_DAYS}
    if p.can("competitors.read"):
        moves = recent_moves(conn, now)
        cut, prev_cut = _date(now - timedelta(days=WINDOW_DAYS)), _date(now - timedelta(days=2 * WINDOW_DAYS))
        recent = [m for m in moves if _date(m["happened_on"]) >= cut]
        before = [m for m in moves if prev_cut <= _date(m["happened_on"]) < cut]
        by_firm: dict[str, list[dict[str, Any]]] = {}
        for m in recent:                                     # newest first already
            by_firm.setdefault(m["name"], []).append(m)
        active = sorted(by_firm.items(), key=lambda kv: (-len(kv[1]), -max(int(x["impact"] or 0) for x in kv[1]), kv[0]))[:ACTIVE_SHOWN]
        out["active"] = [{"firm": firm, "moves": len(ms), "latest": ms[0]["headline"], "type": ms[0]["move_type"], "date": _date(ms[0]["happened_on"]),
                          "url": ms[0]["source_url"]} for firm, ms in active]
        out["moves_now"], out["moves_before"] = len(recent), len(before)
        themes = []
        for key, label, kinds in FOCUS:
            n, was = sum(1 for m in recent if m["move_type"] in kinds), sum(1 for m in before if m["move_type"] in kinds)
            if n or was:
                themes.append({"key": key, "label": label, "now": n, "before": was,
                               "firms": len({m["competitor_key"] for m in recent if m["move_type"] in kinds}),
                               "examples": [{"firm": m["name"], "headline": m["headline"], "url": m["source_url"]}
                                            for m in recent if m["move_type"] in kinds][:3]})
        out["themes"] = sorted(themes, key=lambda t: (-t["now"], -t["before"], t["label"]))
    if p.can("accounts.read"):
        d = demand(conn, p, now)
        out["demand"] = [r for r in d["regions"] if r["now"] or r["before"]]
        out["demand_days"] = d["days"]
    out["jobs"] = job_market(conn, now)
    has = out.get("active") or out.get("themes") or out.get("demand") or out.get("jobs")
    return out if has else None


def html(r: dict[str, Any], base: str, style: dict[str, Any]) -> list[str]:
    from .deals_recap import _bar
    e, NAVY, MUTED, SANS, MONO = style["e"], style["NAVY"], style["MUTED"], style["SANS"], style["MONO"]
    head = lambda t: f'<p style="font:600 13px/1.5 {SANS};color:{NAVY};margin:0 0 6px">{t}</p>'      # noqa: E731
    rows: list[str] = []
    if r.get("active"):
        items = "".join(f'<li style="margin:0 0 6px"><b style="color:{NAVY}">{e(a["firm"])}</b> '
                        f'<span style="color:{MUTED}">{a["moves"]} move{"s" if a["moves"] != 1 else ""}</span><br>'
                        f'<span style="font-size:13px">{e(a["latest"])}</span>'
                        + (f' <a href="{e(a["url"])}" style="color:{MUTED};font-size:12px">source</a>' if a.get("url") else "") + "</li>" for a in r["active"])
        rows.append(head(f'Most active rivals, last {r["window_days"]} days') +
                    f'<ul style="font:14px/1.45 {SANS};color:{style["BODY"]};margin:0;padding-left:18px">{items}</ul>'
                    f'<p {style["SMALL"]}>{r["moves_now"]} confirmed moves in {r["window_days"]} days, {r["moves_before"]} in the {r["window_days"]} before.</p>')
    if r.get("themes"):
        top = max(t["now"] for t in r["themes"]) or 1
        cells = "".join(
            f'<tr><td width="170" style="font:13px/1.4 {SANS};color:{NAVY};padding:3px 8px 3px 0">{e(t["label"])}</td>'
            f'<td style="padding:3px 0">{_bar(t["now"] / top, style["PURPLE"], style["TINT1"])}</td>'
            f'<td width="30" align="right" style="font:600 13px/1.4 {MONO};color:{NAVY};padding:3px 0 3px 8px">{t["now"]}</td>'
            f'<td width="40" align="right" style="font:12px/1.4 {MONO};color:{_delta_colour(t["now"] - t["before"], style)};padding:3px 0 3px 8px">'
            f'{_delta(t["now"] - t["before"])}</td></tr>' for t in r["themes"])
        rows.append(head("What rivals are moving on") + f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{cells}</table>'
                    f'<p {style["SMALL"]}>Confirmed moves by theme; the last column compares with the {r["window_days"]} days before.</p>')
    if r.get("demand"):
        cells = "".join(
            f'<tr><td style="font:13px/1.4 {SANS};color:{NAVY};padding:3px 8px 3px 0">{e(x["label"])}</td>'
            f'<td width="50" align="right" style="font:600 13px/1.4 {MONO};color:{NAVY};padding:3px 0">{x["now"]}</td>'
            f'<td width="60" align="right" style="font:12px/1.4 {MONO};color:{_delta_colour(x["pct"] or 0, style)};padding:3px 0 3px 8px">'
            f'{(("+" if x["pct"] > 0 else "") + str(x["pct"]) + "%") if x["pct"] is not None else "&ndash;"}</td></tr>' for x in r["demand"])
        rows.append(head("Demand in our markets") + f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{cells}</table>'
                    f'<p {style["SMALL"]}>Companies with a buying signal in the last {r["demand_days"]} days, against the {r["demand_days"]} before '
                    f'(a change shows once there are enough companies behind it).</p>')
    j = r.get("jobs")
    if j:
        week = j.get("week")
        ch = j.get("change_4w")
        trend = f', {"+" if ch > 0 else ""}{ch}% in 4 weeks' if isinstance(ch, (int, float)) else ""
        rows.append(head("IT job market in Poland") + f'<p {style["P"]}>{j["offers"]:,} active offers{trend}.</p>'
                    f'<p {style["SMALL"]}>Weekly count on justjoin.it' + (f' (week of {e(str(week))})' if week else '') + ': fewer offers usually means easier hiring for clients, more means engineers are scarce.</p>')
    from .deals_recap import source_line
    rows.append(source_line(SOURCE, style))
    return rows


def _delta(n: int | float) -> str:
    return f"+{n}" if n > 0 else (str(n) if n < 0 else "=")


def _delta_colour(n: int | float, style: dict[str, Any]) -> str:
    return "#0E7C4A" if n > 0 else (style["PINK"] if n < 0 else style["MUTED"])


def text(r: dict[str, Any]) -> list[str]:
    out = ["COMPETITORS AND MARKET"]
    for a in r.get("active") or []:
        out.append(f"  {a['firm']} ({a['moves']} moves): {a['latest']}")
    for t in r.get("themes") or []:
        out.append(f"  Theme - {t['label']}: {t['now']} ({_delta(t['now'] - t['before'])})")
    for x in r.get("demand") or []:
        out.append(f"  Demand - {x['label']}: {x['now']}" + (f" ({x['pct']:+d}%)" if x["pct"] is not None else ""))
    if r.get("jobs"):
        out.append(f"  IT job offers in Poland: {r['jobs']['offers']}")
    out.append(f"  Source: {SOURCE}")
    return out
