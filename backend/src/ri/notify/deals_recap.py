"""Two sections of the morning email that read only the database: where the seller's deals stand in the pipeline the Forecast reads
(the New Business Pipeline in production, RI_FORECAST_PIPELINE_ID), and the week's new buying signals by basket.

Deals: open deals per stage (count and value, weighted by the stage's probability), what moved since the last email (stage changes,
deals added, won, lost) and deals that have sat in one stage for STUCK_DAYS or more. A seller with a Pipedrive user sees their own deals;
anyone else (a manager, an administrator) sees the whole pipeline. Values are converted with the Forecast page's rates; a deal in a
currency without a rate is counted but its value is left out (and said so), never guessed.

Baskets: verified buying signals first seen in the last seven days, per basket (the rule family), against the seven days before.

Rendered as bars made of table cells: they show in every email client, need no images and no script.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from ..db import Conn, qa

STUCK_DAYS = 30
MOVES_SHOWN = 6
STUCK_SHOWN = 5


def deal_recap(conn: Conn, settings: Any, owner_id: int | None, now: datetime, since: datetime) -> dict[str, Any] | None:
    """Where the deals stand, or None when the pipeline has no stages synced yet (nothing to say)."""
    from ..forecast.service import default_pipeline_id, load_settings, make_convert
    s = load_settings(conn)
    pipeline_id = default_pipeline_id(s, settings)
    stages = qa(conn, "SELECT crm_id, name, order_nr, deal_probability FROM crm_stages WHERE NOT is_deleted AND pipeline_id=%s ORDER BY order_nr NULLS LAST, crm_id",
                (pipeline_id,))
    if not stages:
        return None
    currency = (s.get("currency") or "EUR").upper()
    convert = make_convert(currency, {k.upper(): float(v) for k, v in (s.get("fx_to_eur") or {}).items()})
    won_names = {n.strip().lower() for n in s.get("won_stage_names") or []}
    park_names = {n.strip().lower() for n in s.get("parking_stage_names") or []}
    mine = "AND owner_id=%s" if owner_id else ""
    args: list[Any] = [pipeline_id, *([owner_id] if owner_id else [])]
    deals = qa(conn, f"SELECT crm_id, title, stage_id, status, value, currency, add_time, stage_change_time, won_time, lost_time, synced_at FROM crm_deals "
                     f"WHERE pipeline_id=%s {mine}", args)          # noqa: S608
    open_ = [d for d in deals if d["status"] == "open"]
    by_stage: dict[int, list[dict[str, Any]]] = {}
    for d in open_:
        by_stage.setdefault(d["stage_id"], []).append(d)
    no_rate = 0
    rows = []
    for st in stages:
        name = (st["name"] or "").strip()
        if name.lower() in won_names or name.lower() in park_names:
            continue                                     # Won and Lost (or parked stages) are not where open work sits
        ds = by_stage.get(st["crm_id"], [])
        value = 0.0
        for d in ds:
            v = convert(d["value"], d["currency"]) if d["value"] is not None else 0.0
            if v is None:
                no_rate += 1
            else:
                value += v
        prob = float(st["deal_probability"] or 0) / 100
        rows.append({"stage": name, "deals": len(ds), "value": round(value), "weighted": round(value * prob), "probability": int(st["deal_probability"] or 0)})
    stage_names = {st["crm_id"]: (st["name"] or "").strip() for st in stages}
    moves: list[dict[str, Any]] = []
    for d in deals:
        if d["status"] == "won" and d["won_time"] and d["won_time"] >= since:
            moves.append({"title": d["title"], "what": "won", "at": d["won_time"]})
        elif d["status"] == "lost" and d["lost_time"] and d["lost_time"] >= since:
            moves.append({"title": d["title"], "what": "lost", "at": d["lost_time"]})
        elif d["status"] == "open" and d["add_time"] and d["add_time"] >= since:
            moves.append({"title": d["title"], "what": f"new in {stage_names.get(d['stage_id'], 'the pipeline')}", "at": d["add_time"]})
        elif d["status"] == "open" and d["stage_change_time"] and d["stage_change_time"] >= since:
            moves.append({"title": d["title"], "what": f"moved to {stage_names.get(d['stage_id'], 'another stage')}", "at": d["stage_change_time"]})
    moves.sort(key=lambda m: m["at"], reverse=True)
    stuck = []
    for d in open_:
        last = d["stage_change_time"] or d["add_time"]
        if last and (now - last).days >= STUCK_DAYS and stage_names.get(d["stage_id"], "").lower() not in park_names:
            stuck.append({"title": d["title"], "stage": stage_names.get(d["stage_id"], ""), "days": (now - last).days})
    stuck.sort(key=lambda x: -x["days"])
    synced = max((d["synced_at"] for d in deals if d.get("synced_at")), default=None)
    return {"pipeline_id": pipeline_id, "currency": currency, "scope": "yours" if owner_id else "team", "stages": rows, "synced_at": synced,
            "open": len(open_), "value": sum(r["value"] for r in rows), "weighted": sum(r["weighted"] for r in rows), "no_rate": no_rate,
            "moves": moves[:MOVES_SHOWN], "more_moves": max(0, len(moves) - MOVES_SHOWN), "stuck": stuck[:STUCK_SHOWN],
            "more_stuck": max(0, len(stuck) - STUCK_SHOWN), "stuck_days": STUCK_DAYS}


def basket_week(conn: Conn, now: datetime) -> list[dict[str, Any]]:
    """Verified buying signals first seen in the last 7 days, per basket, with the 7 days before; largest first. Empty when there are none."""
    from ..outbound.signal_campaigns import basket_of
    week, prev = now - timedelta(days=7), now - timedelta(days=14)
    counts: dict[str, list[int]] = {}
    for r in qa(conn, "SELECT left(rule_id, 3) AS fam, count(*) FILTER (WHERE created_at >= %s) AS now_n, count(*) FILTER (WHERE created_at < %s) AS prev_n "
                      "FROM signals WHERE created_at >= %s AND verification_status='verified' AND rule_id NOT LIKE 'NEG-%%' GROUP BY 1", (week, week, prev)):
        c = counts.setdefault(basket_of(r["fam"] + "-"), [0, 0])
        c[0] += int(r["now_n"])
        c[1] += int(r["prev_n"])
    out = [{"basket": b, "count": n, "previous": p} for b, (n, p) in counts.items() if n or p]
    out.sort(key=lambda x: (-x["count"], x["basket"]))
    return out


# ------------------------------------------------------------------ rendering (inline styles: email clients ignore style sheets)
def _bar(share: float, colour: str, track: str) -> str:
    """A horizontal bar as two table cells; `share` 0..1. A sliver stays visible for any non-zero share."""
    pct = 0 if share <= 0 else max(2, min(100, round(share * 100)))
    if pct == 0:
        return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td height="10" style="background:{track};font-size:0;line-height:0">&nbsp;</td></tr></table>'
    rest = f'<td width="{100 - pct}%" style="background:{track};font-size:0;line-height:0">&nbsp;</td>' if pct < 100 else ""
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>'
            f'<td width="{pct}%" height="10" style="background:{colour};font-size:0;line-height:0">&nbsp;</td>{rest}</tr></table>')


def _money(v: float, cur: str) -> str:
    if v >= 1_000_000:
        return f"{cur} {v / 1_000_000:.1f}M"
    if v >= 1_000:
        return f"{cur} {v / 1_000:.0f}k"
    return f"{cur} {v:.0f}"


def html_deals(r: dict[str, Any], base: str, style: dict[str, str]) -> list[str]:
    """The card's rows. `style`: the brief's colours and type (NAVY, PINK, PURPLE, LINE, TINT1, MUTED, P, SMALL, SANS, MONO, e)."""
    e = style["e"]
    top = max([x["deals"] for x in r["stages"]] or [0]) or 1
    rows = [f'<p {style["P"]}><b style="color:{style["NAVY"]}">{r["open"]} open deal{"s" if r["open"] != 1 else ""}</b> worth '
            f'{e(_money(r["value"], r["currency"]))}, <b style="color:{style["NAVY"]}">{e(_money(r["weighted"], r["currency"]))}</b> weighted by stage.</p>'
            + (f'<p {style["SMALL"]}>{r["no_rate"]} deal(s) in a currency without a rate on the Forecast page: counted, value left out.</p>' if r["no_rate"] else "")]
    bars = []
    for x in r["stages"]:
        bars.append(f'<tr><td width="120" valign="middle" style="font:13px/1.4 {style["SANS"]};color:{style["NAVY"]};padding:3px 8px 3px 0">{e(x["stage"])}</td>'
                    f'<td valign="middle" style="padding:3px 0">{_bar(x["deals"] / top, style["PURPLE"], style["TINT1"])}</td>'
                    f'<td width="34" align="right" valign="middle" style="font:600 13px/1.4 {style["MONO"]};color:{style["NAVY"]};padding:3px 0 3px 8px">{x["deals"]}</td>'
                    f'<td width="70" align="right" valign="middle" style="font:12px/1.4 {style["MONO"]};color:{style["MUTED"]};padding:3px 0 3px 8px">'
                    f'{e(_money(x["value"], r["currency"])) if x["value"] else "&ndash;"}</td></tr>')
    rows.append(f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin-top:12px">{"".join(bars)}</table>')
    if r["moves"]:
        colour = {"won": "#0E7C4A", "lost": style["PINK"]}
        items = "".join(f'<li style="margin:0 0 4px"><b style="color:{style["NAVY"]}">{e(m["title"])}</b> '
                        f'<span style="color:{colour.get(m["what"], style["MUTED"])}">{e(m["what"])}</span></li>' for m in r["moves"])
        more = f'<li style="color:{style["MUTED"]}">and {r["more_moves"]} more</li>' if r["more_moves"] else ""
        rows.append(f'<p style="font:600 13px/1.5 {style["SANS"]};color:{style["NAVY"]};margin:14px 0 4px">What moved</p>'
                    f'<ul style="font:14px/1.5 {style["SANS"]};color:{style["BODY"]};margin:0;padding-left:18px">{items}{more}</ul>')
    if r["stuck"]:
        items = "".join(f'<li style="margin:0 0 4px"><b style="color:{style["NAVY"]}">{e(x["title"])}</b> '
                        f'<span style="color:{style["MUTED"]}">{x["days"]} days in {e(x["stage"])}</span></li>' for x in r["stuck"])
        more = f'<li style="color:{style["MUTED"]}">and {r["more_stuck"]} more</li>' if r["more_stuck"] else ""
        rows.append(f'<p style="font:600 13px/1.5 {style["SANS"]};color:{style["NAVY"]};margin:14px 0 4px">Not moved for {r["stuck_days"]}+ days</p>'
                    f'<ul style="font:14px/1.5 {style["SANS"]};color:{style["BODY"]};margin:0;padding-left:18px">{items}{more}</ul>')
    return rows


def source_line(text: str, style: dict[str, Any]) -> str:
    """The small "Source:" line under a section: where its figures come from, so a reader can judge them."""
    return (f'<p style="font:12px/1.5 {style["SANS"]};color:{style["MUTED"]};margin:0">'
            f'<b style="color:{style["NAVY"]}">Source:</b> {style["e"](text)}</p>')


def deals_source(r: dict[str, Any]) -> str:
    when = r.get("synced_at")
    return ("Pipedrive, the pipeline the Forecast reads" + (f", last synced {when:%d %b %H:%M} UTC" if when else "")
            + ". Weighted value uses each stage's probability in Pipedrive.")


BASKETS_SOURCE = ("Buying signals Sales OS found and checked on companies' own pages, job boards, news and public registers; "
                  "each signal links to its page on the Buying signals screen.")


def html_baskets(rows_in: list[dict[str, Any]], style: dict[str, str]) -> list[str]:
    e = style["e"]
    top = max([x["count"] for x in rows_in] or [0]) or 1
    out = []
    for x in rows_in:
        delta = x["count"] - x["previous"]
        sign = f'+{delta}' if delta > 0 else (str(delta) if delta < 0 else "=")
        colour = "#0E7C4A" if delta > 0 else (style["PINK"] if delta < 0 else style["MUTED"])
        out.append(f'<tr><td width="130" valign="middle" style="font:13px/1.4 {style["SANS"]};color:{style["NAVY"]};padding:3px 8px 3px 0">{e(x["basket"])}</td>'
                   f'<td valign="middle" style="padding:3px 0">{_bar(x["count"] / top, style["PINK"], style["TINT1"])}</td>'
                   f'<td width="34" align="right" valign="middle" style="font:600 13px/1.4 {style["MONO"]};color:{style["NAVY"]};padding:3px 0 3px 8px">{x["count"]}</td>'
                   f'<td width="44" align="right" valign="middle" style="font:12px/1.4 {style["MONO"]};color:{colour};padding:3px 0 3px 8px">{sign}</td></tr>')
    return [f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{"".join(out)}</table>',
            f'<p {style["SMALL"]}>New checked signals in the last 7 days; the last column compares with the 7 days before.</p>']


def text_deals(r: dict[str, Any]) -> list[str]:
    lines = [f"YOUR DEALS: {r['open']} open, {_money(r['value'], r['currency'])} ({_money(r['weighted'], r['currency'])} weighted)"]
    lines += [f"  {x['stage']}: {x['deals']}" for x in r["stages"] if x["deals"]]
    lines += [f"  * {m['title']}: {m['what']}" for m in r["moves"]]
    lines += [f"  ! {x['title']}: {x['days']} days in {x['stage']}" for x in r["stuck"]]
    return lines


def text_baskets(rows_in: list[dict[str, Any]]) -> list[str]:
    return ["NEW BUYING SIGNALS BY BASKET (7 days, change on the week before)"] + [
        f"  {x['basket']}: {x['count']} ({x['count'] - x['previous']:+d})" for x in rows_in]
