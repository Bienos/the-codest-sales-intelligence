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
    # exceptions first: open deals with nothing booked next in Pipedrive (no activity due from yesterday on that is not done)
    ids = [d["crm_id"] for d in open_]
    booked = {r["crm_deal_id"] for r in qa(conn, "SELECT DISTINCT crm_deal_id FROM crm_activities WHERE crm_deal_id = ANY(%s) AND NOT coalesce(done, false) "
                                                 "AND due_at >= %s", (ids, now - timedelta(days=1)))} if ids else set()
    no_next = sorted(({"title": d["title"], "stage": stage_names.get(d["stage_id"], ""),
                       "days": (now - (d["stage_change_time"] or d["add_time"])).days if (d["stage_change_time"] or d["add_time"]) else None}
                      for d in open_ if d["crm_id"] not in booked and stage_names.get(d["stage_id"], "").lower() not in park_names),
                     key=lambda x: -(x["days"] or 0))
    linked = {r["crm_id"] for r in qa(conn, "SELECT d.crm_id FROM crm_deals d JOIN crm_organizations c ON c.crm_id=d.crm_org_id AND c.link_status='linked' "
                                            "WHERE d.crm_id = ANY(%s)", (ids,))} if ids else set()
    return {"pipeline_id": pipeline_id, "currency": currency, "scope": "yours" if owner_id else "team", "stages": rows, "synced_at": synced,
            "open": len(open_), "valued": sum(1 for d in open_ if d["value"] and float(d["value"]) > 0), "value": sum(r["value"] for r in rows), "weighted": sum(r["weighted"] for r in rows), "no_rate": no_rate,
            "moves": moves[:MOVES_SHOWN], "more_moves": max(0, len(moves) - MOVES_SHOWN), "stuck": stuck[:STUCK_SHOWN],
            "more_stuck": max(0, len(stuck) - STUCK_SHOWN), "stuck_days": STUCK_DAYS,
            "no_next_step": no_next[:STUCK_SHOWN], "more_no_next_step": max(0, len(no_next) - STUCK_SHOWN), "no_next_total": len(no_next),
            "unlinked": len([i for i in ids if i not in linked])}


NEWS_SHOWN = 5


def deal_news(conn: Conn, settings: Any, owner_id: int | None, now: datetime, days: int) -> list[dict[str, Any]]:
    """Checked buying signals of the last `days` at the companies of open deals in the forecast pipeline (the seller's own, or all): the
    finding, why it matters, how many independent sources back it, its date and where to read more. Newest first, one per company."""
    from ..forecast.service import default_pipeline_id, load_settings
    from ..outbound.signal_campaigns import ANGLES, DEFAULT_ANGLE, basket_of
    pipeline_id = default_pipeline_id(load_settings(conn), settings)
    mine = "AND d.owner_id=%s" if owner_id else ""
    rows = qa(conn, f"""
        SELECT DISTINCT ON (o.id) o.id::text AS org_id, o.display_name AS company, d.title AS deal, s.rule_id, l.signal AS rule_name,
               e.summary, coalesce(e.event_at, e.pub_at, s.created_at) AS happened, s.created_at,
               cardinality(s.independent_origin_groups) AS sources, src.source_tier AS tier, sd.canonical_url AS url
        FROM crm_deals d
        JOIN crm_organizations c ON c.crm_id = d.crm_org_id AND c.link_status = 'linked'
        JOIN organizations o ON o.id = c.organization_id
        JOIN signals s ON s.organization_id = o.id
        JOIN events e ON e.id = s.event_id
        LEFT JOIN legacy_signals l ON l.id = s.rule_id
        LEFT JOIN source_documents sd ON sd.id = e.origin_document_id
        LEFT JOIN sources src ON src.source_id = sd.source_id
        WHERE d.pipeline_id = %s AND d.status = 'open' {mine} AND s.created_at > %s AND s.verification_status = 'verified'
          AND s.status IN ('active', 'expired') AND s.rule_id NOT LIKE 'NEG-%%'
        ORDER BY o.id, s.created_at DESC""", [pipeline_id, *([owner_id] if owner_id else []), now - timedelta(days=days)])   # noqa: S608
    out = [{"org_id": r["org_id"], "company": r["company"], "deal": r["deal"], "rule_id": r["rule_id"], "signal": r["rule_name"] or r["rule_id"],
            "basket": basket_of(r["rule_id"]), "summary": r["summary"], "date": r["happened"], "seen": r["created_at"],
            "sources": int(r["sources"] or 0), "tier": r["tier"], "url": r["url"], "why": ANGLES.get(r["rule_id"], DEFAULT_ANGLE),
            "path": f"/accounts/{r['org_id']}"} for r in rows]
    out.sort(key=lambda x: x["seen"], reverse=True)
    return out[:NEWS_SHOWN]


TIER_WORDS = {"S1": "Official source (registry, regulator or public notice)", "S2": "The company's own site", "S3": "A vendor's or partner's site",
              "S4": "Reported in the press"}


def confidence(tier: str | None, sources: int) -> str:
    """How sure a finding is, in words: what kind of source it came from (only checked signals reach the email: the quote was found on
    that page), and how many independent sources back it when there is more than one."""
    kind = TIER_WORDS.get(tier or "", "Source checked")
    return f"{kind}; quote checked on the page" + (f"; {sources} independent sources" if sources >= 2 else "")


BASKET_EXPLAIN = {
    "Hiring capacity": "companies hiring engineers, or with engineering roles open for a long time",
    "Buying route": "a tender, supplier panel or job ad that names an outside engineering partner",
    "Business change": "funding, an acquisition, a new market, product or licence",
    "Programme": "a platform, cloud or core-system programme announced or started",
    "New leader": "a new CTO, CIO or head of engineering",
    "Relationship": "someone we know moved, replied or got in touch",
    "Deadline": "a regulatory date the company has to meet",
}
LUMP_SHARE = 0.5        # one day holding more than half of a week's signals: a bulk scan, not the market
QUIET_DAYS = 3          # three or more days with no checked signal at all in a week: collection was down


def _week_check(per_day: dict[Any, int], start: datetime, days: int = 7) -> str | None:
    """Why a week's count cannot be compared, in plain words, or None when it can. Reads the day-by-day count of new checked signals."""
    total = sum(per_day.values())
    if not total:
        return "nothing was collected"
    empty = sum(1 for i in range(days) if not per_day.get((start + timedelta(days=i)).date()))
    if empty >= QUIET_DAYS:
        return f"no new signals on {empty} of its {days} days (collection was paused)"
    day, top = max(per_day.items(), key=lambda kv: kv[1])
    if top / total > LUMP_SHARE:
        return f"{round(100 * top / total)}% of it came from one bulk scan on {day:%d %b}"
    return None


def basket_week(conn: Conn, now: datetime) -> dict[str, Any]:
    """New checked buying signals of the last 7 days, per basket, against the 7 days before, counted as COMPANIES (one company with
    thirty job ads is one company, not thirty signals). The change is given only when both weeks were collected evenly: a bulk re-scan
    or a paused week moves the count without the market moving, and then the email says so instead of showing a minus.

    {"rows": [{basket, explain, companies, companies_before, signals, signals_before}], "comparable": bool, "why_not": str|None,
     "window": (start, end), "before": (start, end)}; rows empty when there is nothing either week."""
    from ..outbound.signal_campaigns import basket_of
    week, prev = now - timedelta(days=7), now - timedelta(days=14)
    rows = qa(conn, """SELECT left(rule_id, 3) AS fam, (created_at >= %s) AS this_week, count(DISTINCT coalesce(organization_id::text, id::text)) AS orgs, count(*) AS n
                       FROM signals WHERE created_at >= %s AND verification_status='verified' AND rule_id NOT LIKE 'NEG-%%' GROUP BY 1, 2""",
              (week, prev))
    days = qa(conn, """SELECT (created_at AT TIME ZONE 'UTC')::date AS d, count(*) AS n FROM signals
                       WHERE created_at >= %s AND verification_status='verified' AND rule_id NOT LIKE 'NEG-%%' GROUP BY 1""", (prev,))
    this_days = {r["d"]: int(r["n"]) for r in days if r["d"] >= week.date()}
    prev_days = {r["d"]: int(r["n"]) for r in days if r["d"] < week.date()}
    agg: dict[str, dict[str, int]] = {}
    for r in rows:
        a = agg.setdefault(basket_of(r["fam"] + "-"), {"companies": 0, "companies_before": 0, "signals": 0, "signals_before": 0})
        sfx = "" if r["this_week"] else "_before"
        a["companies" + sfx] += int(r["orgs"])       # a company in two rule families of one basket is counted once per family: rare, said nowhere
        a["signals" + sfx] += int(r["n"])
    out = [{"basket": b, "explain": BASKET_EXPLAIN.get(b, ""), **v} for b, v in agg.items() if v["companies"] or v["companies_before"]]
    out.sort(key=lambda x: (-x["companies"], x["basket"]))
    why_this, why_prev = _week_check(this_days, week), _week_check(prev_days, prev)
    why = "; ".join(x for x in (f"this week: {why_this}" if why_this else "", f"the week before: {why_prev}" if why_prev else "") if x) or None
    return {"rows": out, "comparable": why is None, "why_not": why, "window": (week, now), "before": (prev, week)}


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
    plural = "s" if r["open"] != 1 else ""
    if r["open"] and not r.get("valued", r["open"]):        # unknown is not zero: no value entered is not "EUR 0"
        head = (f'<p {style["P"]}><b style="color:{style["NAVY"]}">{r["open"]} open deal{plural}.</b> None has a value in Pipedrive yet, '
                f'so what the pipeline is worth cannot be shown.</p>')
    else:
        unvalued = r["open"] - r.get("valued", r["open"])
        head = (f'<p {style["P"]}><b style="color:{style["NAVY"]}">{r["open"]} open deal{plural}</b> worth '
                f'{e(_money(r["value"], r["currency"]))}, <b style="color:{style["NAVY"]}">{e(_money(r["weighted"], r["currency"]))}</b> weighted by stage.</p>'
                + (f'<p {style["SMALL"]}>{unvalued} of them have no value in Pipedrive and are not in the total.</p>' if unvalued > 0 else ""))
    rows = [head + (f'<p {style["SMALL"]}>{r["no_rate"]} deal(s) in a currency without a rate on the Forecast page: counted, value left out.</p>' if r["no_rate"] else "")]
    if r.get("no_next_step"):        # exceptions first: what needs the seller today
        items = "".join(f'<li style="margin:0 0 4px"><b style="color:{style["NAVY"]}">{e(x["title"])}</b> '
                        f'<span style="color:{style["MUTED"]}">{e(x["stage"])}' + (f', {x["days"]} days in this stage' if x.get("days") is not None else "")
                        + '</span></li>' for x in r["no_next_step"])
        more = f'<li style="color:{style["MUTED"]}">and {r["more_no_next_step"]} more</li>' if r.get("more_no_next_step") else ""
        rows.insert(0, f'<p style="font:600 13px/1.5 {style["SANS"]};color:{style["PINK"]};margin:0 0 4px">'
                       f'{r["no_next_total"]} deal{"s" if r["no_next_total"] != 1 else ""} with no next step booked in Pipedrive</p>'
                       f'<ul style="font:14px/1.5 {style["SANS"]};color:{style["BODY"]};margin:0;padding-left:18px">{items}{more}</ul>'
                       f'<p {style["SMALL"]}>Book the next call or task so none of them goes quiet.</p>')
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
    if r.get("unlinked"):
        rows.append(f'<p {style["SMALL"]}>{r["unlinked"]} open deal{"s are" if r["unlinked"] != 1 else " is"} not linked to a company in Sales OS, '
                    f'so news about {"them" if r["unlinked"] != 1 else "it"} cannot be matched yet.</p>')
    return rows


def html_news(items: list[dict[str, Any]], base: str, style: dict[str, Any]) -> list[str]:
    """News at your open deals: the finding, why it matters, how sure it is, and where to read more."""
    e = style["e"]
    out = []
    for n in items:
        when = n["date"].strftime("%d %b") if hasattr(n.get("date"), "strftime") else ""
        link = n.get("url") or (base + n["path"])
        out.append(f'<p style="margin:0 0 6px"><span style="display:inline-block;font:600 11px/1 {style["MONO"]};letter-spacing:.08em;text-transform:uppercase;'
                   f'color:{style["NAVY"]};background:{style["TINT1"]};padding:4px 6px">{e(n["basket"])}</span></p>'
                   f'<p {style["P"]}><b style="color:{style["NAVY"]}">{e(n["company"])}</b> &middot; {e(n["signal"])}</p>'
                   + (f'<p {style["SMALL"]}>{e(n["summary"])}</p>' if n.get("summary") else "")
                   + f'<p style="font:13px/1.5 {style["SANS"]};color:{style["BODY"]};background:{style["TINT1"]};border-left:3px solid {style["PURPLE"]};'
                     f'padding:8px 12px;margin:8px 0 0"><b style="color:{style["NAVY"]}">Why it matters:</b> {e(n["why"])}</p>'
                   + f'<p {style["SMALL"]}>Deal: {e(n["deal"])} &middot; {e(confidence(n.get("tier"), n.get("sources") or 0))}'
                   + (f' &middot; {e(when)}' if when else "") + f' &middot; <a href="{e(link)}" style="color:{style["MUTED"]}">read it</a></p>')
    return out


def text_news(items: list[dict[str, Any]]) -> list[str]:
    out = ["NEWS AT YOUR OPEN DEALS"]
    for n in items:
        out.append(f"  {n['company']} ({n['basket']}): {n['signal']}. Why it matters: {n['why']} [{confidence(n.get('tier'), n.get('sources') or 0)}]")
    return out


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
    if r["open"] and not r.get("valued", r["open"]):
        lines = [f"YOUR DEALS: {r['open']} open; none has a value in Pipedrive yet"]
    else:
        lines = [f"YOUR DEALS: {r['open']} open, {_money(r['value'], r['currency'])} ({_money(r['weighted'], r['currency'])} weighted)"]
    lines += [f"  {x['stage']}: {x['deals']}" for x in r["stages"] if x["deals"]]
    lines += [f"  * {m['title']}: {m['what']}" for m in r["moves"]]
    lines += [f"  ! {x['title']}: {x['days']} days in {x['stage']}" for x in r["stuck"]]
    if r.get("no_next_step"):
        lines.insert(1, f"  No next step booked: {r['no_next_total']} deal(s): " + "; ".join(x["title"] for x in r["no_next_step"]))
    return lines


def text_baskets(rows_in: list[dict[str, Any]]) -> list[str]:
    return ["NEW BUYING SIGNALS BY BASKET (7 days, change on the week before)"] + [
        f"  {x['basket']}: {x['count']} ({x['count'] - x['previous']:+d})" for x in rows_in]
