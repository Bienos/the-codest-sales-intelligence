"""The market right now: what is changing, found by fixed rules in our own live data, and said in plain words.

The Market trends page opens with this. The rest of the page is published research, checked by hand each quarter; this part moves
with the data and is worked out again whenever new data arrives (``fingerprint``: the newest buying signal, competitor move, tender
and finding; ``api/market_trends_api.py`` keeps the answer under that fingerprint).

What it looks at (each against the period just before it, the same length):
  * demand: companies in the reader's accounts with a buying signal, per market (90 days, ``market_pulse.demand``);
  * signal baskets: new checked buying signals per basket (14 days);
  * news: findings per kind (14 days), e.g. engineering jobs opened, programmes announced;
  * rivals: confirmed competitor moves per theme, and the most active rival (30 days; needs competitors.read);
  * tenders: public tenders from buyers in our sectors (30 days);
  * talent: the weekly count of IT job offers in Poland (justjoin.it, 4 weeks).

Rules, so every sentence can be checked: a change is a pattern only when the larger side has at least ``MIN_EVIDENCE`` items and it moved
by ``MIN_MOVE`` or more (a rival theme: by at least ``MIN_DIFF`` moves). Nothing is estimated; no model is asked; a part with too little
data says so instead of showing zero.

Is a change real or our own collection? Two guards, because a fall in what we found can be a gap in what we read:
  * baseline: signals, findings, demand and tenders are dated by when we collected them, so a comparison counts only when the earlier
    period starts ``WARMUP_DAYS`` after collection began (the first weeks are the initial load and look busier than any normal week).
    Until then the page shows the current picture (what is most common now) and the date trends start (``history``). Rival moves carry
    the date they happened and are researched over the last 12 months, so they are compared from the start.
  * collection: when we read ``COLLECTION_DROP`` fewer pages in the later period, falls are not shown as market news (``collection``). Text is returned as templates with their values ({"t": "...{}...", "a": [...]}) so the page can
translate it.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any

from .access import Principal, org_scope_sql
from .db import Conn, q1, qa

MIN_EVIDENCE = 5
MIN_MOVE = 0.25
MIN_DIFF = 2
SHOWN = 8
WARMUP_DAYS = 14
COLLECTION_DROP = 0.25

# What a rise (or a fall) in each basket means for us, in one sentence.
BASKET_MEANING = {
    "Hiring capacity": ("Companies are short of engineers. Lead with team extension and a fast start.",
                        "Fewer companies are hiring engineers. Lead with delivery outcomes rather than extra people."),
    "Programme": ("More platform and migration programmes are starting. Offer the integration and delivery work around them.",
                  "Fewer new programmes. Focus on the programmes already running at your accounts."),
    "New leader": ("New technology leaders are setting their plans. Reach them in their first 90 days.",
                   "Fewer leadership changes. Keep in touch with leaders appointed in the last months."),
    "Business change": ("Funding and acquisitions bring dates to meet. Offer capacity tied to that date.",
                        "Fewer funding rounds and acquisitions. Expect slower decisions on new spend."),
    "Buying route": ("More formal buying routes are opening. Watch tenders and supplier panels closely.",
                     "Fewer formal buying routes. More work will be bought directly: reach buyers before they shortlist."),
    "Deadline": ("Regulatory deadlines are close. Offer delivery to the date.",
                 "Fewer deadline-driven signals right now."),
    "Relationship": ("More of our own contacts are moving or replying. Follow up in person.",
                     "Fewer relationship signals. Check the accounts where we already know people."),
}
REGION_MEANING = ("More companies there show a need for engineering help now. Put more outreach into {}.",
                  "Fewer signals from {} than before. Keep outreach on the companies there that still show one.")
THEME_MEANING = {
    "offer": "Expect buyers to compare offers. Show our delivered cases first.",
    "market": "More rivals are entering new markets. Expect more competition where you sell.",
    "people": "Rivals are changing leaders and hiring. Their clients may be unsettled: a good moment to talk.",
    "pricing": "Rivals are changing prices or delivery models. Be ready to explain our rates against fixed-price offers.",
    "growth": "The market is consolidating. Clients of merging firms may look for a steadier partner.",
    "partner": "Rivals are adding partners and certificates. Check where they now hold an edge over us.",
    "wins": "Rivals are publishing client wins. Check whether any are at your accounts.",
}
NEWS_MEANING = {
    "engineering_job_opened": "Engineering hiring is picking up across the market: capacity offers land better.",
    "contractor_job_opened": "More contractor roles: companies want people now, not a long hire.",
    "job_hard_to_fill": "More roles stay open for long: the work behind them is waiting.",
    "programme_announced": "More programmes announced: there is new work to deliver around them.",
    "vendor_selected": "More platform vendors chosen: integration work usually follows.",
    "implementation_launched": "More implementations starting: delivery teams will be needed.",
    "funding_announced": "More funding rounds: new money usually goes into product and engineering.",
    "acquisition_announced": "More acquisitions: integration work has hard dates.",
    "technology_leader_appointed": "More new technology leaders: their first months decide the plan.",
    "product_launch": "More product launches: teams are stretched after a launch.",
}

# The basket each kind of finding feeds (a news point is not shown when its basket already moved the same way).
NEWS_BASKET = {"engineering_job_opened": "Hiring capacity", "contractor_job_opened": "Hiring capacity", "job_hard_to_fill": "Hiring capacity",
               "programme_announced": "Programme", "vendor_selected": "Programme", "implementation_launched": "Programme",
               "funding_announced": "Business change", "acquisition_announced": "Business change", "product_launch": "Business change",
               "technology_leader_appointed": "New leader"}

# Where each kind of point comes from, shown under it ("Source: ..."), so a reader can judge it.
AREA_SOURCE = {
    "demand": "Our checked buying signals, counted per company and market.",
    "signals": "Buying signals Sales OS found and checked on companies' own pages, job boards, news and public registers.",
    "news": "Findings Sales OS read and checked from news, company pages and job boards.",
    "rivals": "The competitor tracker: moves confirmed by review, from rivals' own sites, press and company registers.",
    "tenders": "Public tender notices from TED, e-Zamówienia (Poland), Find a Tender and Contracts Finder (UK) and the German federal notice service, counted when first seen.",
    "talent": "justjoin.it's public weekly count of active IT offers in Poland.",
}


def _change(now: int, before: int) -> float | None:
    return None if before == 0 else (now - before) / before


def _score(now: int, before: int) -> float:
    ch = _change(now, before)
    size = abs(ch) if ch is not None else 1.0
    return round(min(size, 3.0) * math.log2(max(now, before) + 1), 3)


def _moved(now: int, before: int) -> bool:
    if max(now, before) < MIN_EVIDENCE:
        return False
    ch = _change(now, before)
    return ch is None or abs(ch) >= MIN_MOVE


def _pct(now: int, before: int) -> int | None:
    ch = _change(now, before)
    return None if ch is None else round(ch * 100)


def _t(text: str, *args: Any) -> dict[str, Any]:
    return {"t": text, "a": list(args)}


def fingerprint(conn: Conn) -> str:
    """Changes whenever anything this page reads changes: the newest signal, competitor move, tender, finding and job-market reading."""
    r = q1(conn, """SELECT (SELECT max(created_at) FROM signals) AS s, (SELECT max(greatest(created_at, coalesce(reviewed_at, created_at))) FROM competitor_moves) AS m,
                           (SELECT max(first_seen_at) FROM procurement_notices) AS n, (SELECT max(first_observed_at) FROM events) AS e,
                           (SELECT max(taken_at) FROM market_metrics) AS j""") or {}
    return "|".join(str(r.get(k) or "") for k in ("s", "m", "n", "e", "j"))


def cache_key(conn: Conn, p: Any) -> tuple:
    """The page-cache key of one person's "market right now": their account scope and permissions, and the fingerprint of the newest data
    (so it is worked out again as soon as a signal, move, tender or finding arrives). The Market trends page and Today share it."""
    from .access import org_scope_sql
    scope, args = org_scope_sql(p, "o.id")
    return ("market_now", scope, tuple(str(a) for a in args), p.can("accounts.read"), p.can("competitors.read"), fingerprint(conn))


def history(conn: Conn) -> datetime | None:
    """When collection began: the first page we read."""
    r = q1(conn, "SELECT min(fetched_at) AS t FROM source_documents")
    return r["t"] if r and r["t"] else None


def comparable(start: datetime | None, days: int, now: datetime) -> bool:
    """Whether "the last `days` against the `days` before" has a real baseline: the earlier period starts WARMUP_DAYS after collection began."""
    return start is not None and now - timedelta(days=2 * days) >= start + timedelta(days=WARMUP_DAYS)


def collection(conn: Conn, days: int, now: datetime) -> dict[str, Any]:
    r = q1(conn, "SELECT count(*) FILTER (WHERE fetched_at > %s) AS a, count(*) FILTER (WHERE fetched_at <= %s) AS b FROM source_documents WHERE fetched_at > %s",
           (now - timedelta(days=days), now - timedelta(days=days), now - timedelta(days=2 * days))) or {}
    a, b = int(r.get("a") or 0), int(r.get("b") or 0)
    return {"days": days, "now": a, "before": b, "dropped": b > 0 and (b - a) / b >= COLLECTION_DROP}


def build(conn: Conn, p: Principal, now: datetime | None = None) -> dict[str, Any]:
    from .market_pulse import demand, job_market
    from .notify.intel import EVENT_LABEL, ICP_SECTORS
    from .outbound.signal_campaigns import basket_of
    now = now or datetime.now(timezone.utc)
    patterns: list[dict[str, Any]] = []
    steady: list[dict[str, Any]] = []
    thin: list[str] = []
    picture: list[dict[str, Any]] = []            # what is most common now, when a comparison has no baseline yet
    start = history(conn)
    coll = {14: collection(conn, 14, now), 30: collection(conn, 30, now)}
    hidden_falls = 0

    def add(area: str, key: str, now_n: int, before_n: int, title: dict, meaning: dict, basis: dict, link: str | None, days: int, label: str) -> None:
        nonlocal hidden_falls
        item = {"area": area, "key": key, "now": now_n, "before": before_n, "pct": _pct(now_n, before_n),
                "direction": "up" if now_n > before_n else "down", "title": title, "meaning": meaning, "basis": basis, "link": link,
                "score": _score(now_n, before_n), "label": label}
        if not _moved(now_n, before_n):
            steady.append(item)
        elif item["direction"] == "down" and coll.get(days, {}).get("dropped"):
            hidden_falls += 1                                    # we read less: a fall here may be our gap, not the market
        else:
            patterns.append(item)

    # demand per market
    if p.can("accounts.read"):
        d = demand(conn, p, now)
        if not comparable(start, d["days"], now):
            regs = sorted((r for r in d["regions"] if r["now"]), key=lambda r: -r["now"])
            if regs:
                picture.append({"area": "demand", "title": _t("Most companies with a buying signal are in {}", regs[0]["label"]),
                                "items": [{"label": r["label"], "n": r["now"]} for r in regs[:5]],
                                "basis": _t("Companies with a buying signal in the last {} days, per market.", d["days"]), "link": "/signals?days=90"})
        for r in (d["regions"] if comparable(start, d["days"], now) else []):
            if max(r["now"], r["before"]) < MIN_EVIDENCE:
                if r["now"] or r["before"]:
                    thin.append(r["label"])
                continue
            up = r["now"] > r["before"]
            add("demand", f"demand:{r['key']}", r["now"], r["before"],
                _t("Demand is rising in {}" if up else "Demand is falling in {}", r["label"]),
                _t(REGION_MEANING[0] if up else REGION_MEANING[1], r["label"]),
                _t("{} companies with a buying signal in the last {} days, {} in the {} days before.", r["now"], d["days"], r["before"], d["days"]),
                "/signals?days=90", d["days"], r["label"])
        # signal baskets, 14 days against 14
        where, args = org_scope_sql(p, "s.organization_id")
        counts: dict[str, list[int]] = {}
        for r in qa(conn, f"""SELECT left(s.rule_id, 3) AS fam, count(*) FILTER (WHERE s.created_at > %s) AS a, count(*) FILTER (WHERE s.created_at <= %s) AS b
                              FROM signals s WHERE s.created_at > %s AND s.verification_status='verified' AND s.rule_id NOT LIKE 'NEG-%%'
                              AND s.organization_id IS NOT NULL AND ({where}) GROUP BY 1""",
                        [now - timedelta(days=14), now - timedelta(days=14), now - timedelta(days=28), *args]):      # noqa: S608
            c = counts.setdefault(basket_of(r["fam"] + "-"), [0, 0])
            c[0] += int(r["a"])
            c[1] += int(r["b"])
        if not comparable(start, 14, now):
            ranked = sorted(((k, v[0]) for k, v in counts.items() if v[0]), key=lambda kv: -kv[1])
            total = sum(n for _, n in ranked)
            if ranked:
                picture.append({"area": "signals", "title": _t("{} is the most common buying signal", ranked[0][0]),
                                "items": [{"label": k, "n": n, "share": round(100 * n / total) if total else None} for k, n in ranked[:6]],
                                "basis": _t("New checked buying signals in the last 14 days, per basket ({} in all).", total), "link": "/signals"})
            counts = {}
        for basket, (a, b) in counts.items():
            up = a > b
            meaning = BASKET_MEANING.get(basket, ("More signals of this kind.", "Fewer signals of this kind."))
            add("signals", f"basket:{basket}", a, b,
                _t("More {} signals" if up else "Fewer {} signals", basket.lower()),
                _t(meaning[0] if up else meaning[1]),
                _t("{} new checked buying signals in the last 14 days, {} in the 14 days before.", a, b),
                "/signals", 14, basket)
    # news: findings per kind, 14 days against 14
    news_rows = qa(conn, """SELECT event_type, count(*) FILTER (WHERE first_observed_at > %s) AS a, count(*) FILTER (WHERE first_observed_at <= %s) AS b
                         FROM events WHERE proven AND NOT is_historical_replay AND first_observed_at > %s AND event_type = ANY(%s) GROUP BY 1""",
                    (now - timedelta(days=14), now - timedelta(days=14), now - timedelta(days=28), list(NEWS_MEANING)))
    if not comparable(start, 14, now):
        ranked = sorted((r for r in news_rows if int(r["a"])), key=lambda r: -int(r["a"]))
        if ranked:
            picture.append({"area": "news", "title": _t("Most of the news is about: {}", EVENT_LABEL.get(ranked[0]["event_type"], ranked[0]["event_type"]).lower()),
                            "items": [{"label": EVENT_LABEL.get(r["event_type"], r["event_type"]), "n": int(r["a"])} for r in ranked[:6]],
                            "basis": _t("Checked findings in the last 14 days, per kind."), "link": None})
        news_rows = []
    # a basket already shown moving the same way says the same thing (each buying signal comes from one of these findings)
    shown_baskets = {(x["key"].split(":", 1)[1], x["direction"]) for x in patterns if x["area"] == "signals"}
    for r in news_rows:
        a, b = int(r["a"]), int(r["b"])
        up = a > b
        if (NEWS_BASKET.get(r["event_type"]), "up" if up else "down") in shown_baskets:
            continue
        label = EVENT_LABEL.get(r["event_type"], r["event_type"])
        add("news", f"news:{r['event_type']}", a, b,
            _t("{}: picking up" if up else "{}: slowing down", label),
            _t(NEWS_MEANING[r["event_type"]] if up else "Fewer of these in the news than two weeks ago."),
            _t("{} checked findings in the last 14 days, {} in the 14 days before.", a, b), None, 14, label)
    # rivals
    rivals = None
    if p.can("competitors.read"):
        rivals = _rivals(conn, now)
        for t in rivals["themes"]:
            diff = t["now"] - t["before"]
            if max(t["now"], t["before"]) >= MIN_EVIDENCE - 1 and abs(diff) >= MIN_DIFF:
                up = diff > 0
                patterns.append({"area": "rivals", "key": f"theme:{t['key']}", "now": t["now"], "before": t["before"], "pct": _pct(t["now"], t["before"]),
                                 "direction": "up" if up else "down",
                                 "title": _t("Rivals are moving on: {}" if up else "Rivals are quieter on: {}", t["label"].lower()),
                                 "meaning": _t(THEME_MEANING.get(t["key"], "") if up else "Fewer moves of this kind than a month ago."),
                                 "basis": _t("{} confirmed competitor moves in the last 30 days by {} firms, {} in the 30 days before.", t["now"], t["firms"], t["before"]),
                                 "link": "/competitors/changed", "score": _score(t["now"], t["before"])})
        top = rivals["active"][0] if rivals["active"] else None
        if top and top["moves"] >= 3:
            patterns.append({"area": "rivals", "key": f"active:{top['firm']}", "now": top["moves"], "before": None, "pct": None, "direction": "up",
                             "title": _t("{} is the most active rival", top["firm"]),
                             "meaning": _t("Their latest move: {}", top["latest"]),
                             "basis": _t("{} confirmed moves in the last 30 days.", top["moves"]), "link": "/competitors/changed",
                             "score": _score(top["moves"], 0) / 2})
    # public tenders in our sectors, 30 days against 30
    t = q1(conn, """SELECT count(*) FILTER (WHERE first_seen_at > %s) AS a, count(*) FILTER (WHERE first_seen_at <= %s) AS b
                    FROM procurement_notices WHERE first_seen_at > %s AND buyer_sector = ANY(%s) AND status <> 'superseded'""",
           (now - timedelta(days=30), now - timedelta(days=30), now - timedelta(days=60), list(ICP_SECTORS))) or {}
    a, b = int(t.get("a") or 0), int(t.get("b") or 0)
    up = a > b
    if not comparable(start, 30, now):
        if a:
            picture.append({"area": "tenders", "title": _t("{} public tenders from buyers in our sectors in 30 days", a), "items": [],
                            "basis": _t("Banks, financial services and other ICP buyers."), "link": "/tenders"})
        a = b = 0
    if a or b:
        add("tenders", "tenders:icp", a, b,
            _t("More public tenders in our sectors" if up else "Fewer public tenders in our sectors"),
            _t("Check the tender list weekly: there is more to bid on." if up else "Fewer tenders to bid on: direct outreach matters more this month."),
            _t("{} tenders from banks, financial services and other ICP buyers in the last 30 days, {} in the 30 days before.", a, b), "/tenders", 30,
            "Public tenders in our sectors")
    # talent: IT job offers in Poland
    j = job_market(conn, now)
    if j and isinstance(j.get("change_4w"), (int, float)) and abs(j["change_4w"]) >= 3:
        up = j["change_4w"] > 0
        patterns.append({"area": "talent", "key": "jobs:pl", "now": j["offers"], "before": None, "pct": round(j["change_4w"]), "direction": "up" if up else "down",
                         "title": _t("More IT job offers in Poland" if up else "Fewer IT job offers in Poland"),
                         "meaning": _t("Engineers are getting harder to hire: capacity offers land better." if up
                                       else "Clients find engineers more easily: lead with expertise and speed, not only capacity."),
                         "basis": _t("{} active offers on justjoin.it, {}% in 4 weeks.", j["offers"], round(j["change_4w"], 1)), "link": None,
                         "score": abs(j["change_4w"]) / 10})
    for x in (*patterns, *picture):
        x["source"] = _t(AREA_SOURCE[x["area"]])
    patterns.sort(key=lambda x: -x["score"])
    steady.sort(key=lambda x: -max(x["now"], x["before"]))
    trends_from = (start + timedelta(days=WARMUP_DAYS + 28)).date().isoformat() if start else None
    return {"as_of": now.isoformat(), "patterns": patterns[:SHOWN], "more": max(0, len(patterns) - SHOWN), "picture": picture,
            "history": {"since": start.date().isoformat() if start else None, "trends_from": trends_from,
                        "comparable": comparable(start, 14, now)},
            "collection": {"pages_14d": coll[14]["now"], "pages_before": coll[14]["before"], "dropped": coll[14]["dropped"] or coll[30]["dropped"],
                           "hidden_falls": hidden_falls},
            "steady": [{"area": s["area"], "label": s["label"], "now": s["now"], "before": s["before"]} for s in steady[:6]],
            "thin": thin, "rivals": rivals, "rules": {"min_evidence": MIN_EVIDENCE, "min_move_pct": round(MIN_MOVE * 100)}}


def _rivals(conn: Conn, now: datetime) -> dict[str, Any]:
    from .market_pulse import FOCUS, recent_moves
    moves = recent_moves(conn, now)
    day = lambda v: v.isoformat()[:10] if hasattr(v, "isoformat") else str(v or "")[:10]      # noqa: E731
    cut, prev = day(now - timedelta(days=30)), day(now - timedelta(days=60))
    recent = [m for m in moves if day(m["happened_on"]) >= cut]
    before = [m for m in moves if prev <= day(m["happened_on"]) < cut]
    by_firm: dict[str, list[dict[str, Any]]] = {}
    for m in recent:
        by_firm.setdefault(m["name"], []).append(m)
    active = sorted(by_firm.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:5]
    themes = [{"key": k, "label": label, "now": sum(1 for m in recent if m["move_type"] in kinds), "before": sum(1 for m in before if m["move_type"] in kinds),
               "firms": len({m["competitor_key"] for m in recent if m["move_type"] in kinds})} for k, label, kinds in FOCUS]
    return {"moves_now": len(recent), "moves_before": len(before),
            "active": [{"firm": f, "moves": len(ms), "latest": ms[0]["headline"], "url": ms[0]["source_url"]} for f, ms in active],
            "themes": [t for t in themes if t["now"] or t["before"]]}
