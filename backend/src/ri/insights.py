"""Insights: one page that says how the four parts of the sales OS are doing (docs/reviews/usability-review-2026-12-05.md, "Insights").

Four panels (signals, campaigns, tenders, competitors). Each has three numbers, one chart and one action, and nothing more: a number that
does not lead to an action does not belong here, and every number links (`to`) to the list behind it. Everything is read from what the app already holds; nothing is written. Signals and the
companies they name are limited to the reader's own accounts (org_scope_sql); tenders and public contracts are public records.

Every chart is one series (a count or a rate per bar), so it needs no legend: the panel's title names it. `labels` says what the bar labels
are: `week` (the first day of a seven-day bucket), `text` (words to translate) or `name` (a campaign or company name, shown as is). A chart
may carry a reference line (`ref`): the average week, or the rate across all campaigns.

A number may also carry what puts it in context:
- `change`: how it moved against the period before (a percent change for counts, percentage points for rates) and whether that is good;
- `spark`: a short series behind it (`spark_kind` "line" for weeks gone by, "columns" for weeks or months ahead), named by `spark_label`;
- `of`: the whole it is a part of (shown as a meter), or `limits`: the warning and the bad level of a rate (shown as a gauge).

`highlights` are the few sentences worth reading first, ranked by how much they matter (at most four), each linking to its list.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from .access import Principal, org_scope_sql
from .db import Conn, q1, qa

SIGNAL_DAYS = 30          # "fresh" for the signal numbers, as on Buying signals
WEEKS = 8                 # the signal chart's span
CAMPAIGN_DAYS = 90        # the campaign window, as on Campaign results
TOP = 6                   # bars per horizontal chart
RIVAL_DAYS = 180          # rival contracts ending: the same window as Today's openings
RIVAL_YEARS = 3           # public contracts won: the competitor chart's span
CAMPAIGN_WEEKS = 13       # the weekly series behind the campaign numbers (90 days)
SOON_DAYS = 14            # a strong-fit tender closing within this many days is worth a highlight
HIGHLIGHTS = 4
FOUND = ("active", "expired")   # signals that were found and stood: superseded ones were replaced by a newer version, blocked ones never stood


def _note(template: str, *args: Any) -> dict[str, Any]:
    """A note with numbers in it: the filled text for the assistant, and the template and values so the page can translate it."""
    return {"note": template.format(*args), "note_tpl": template, "note_args": list(args)}


def _line(template: str, *args: Any) -> dict[str, Any]:
    return {"text": template.format(*args), "tpl": template, "args": list(args)}


def _change(cur: float | None, prev: float | None, *, vs: str, unit: str = "%", good: str = "up") -> dict[str, Any] | None:
    """How a number moved against the period before: a percent change for counts (none when the period before had nothing), percentage
    points ("pt") for rates. `good` says which way is good news; `better` is None when nothing moved."""
    if cur is None or prev is None or (unit == "%" and not prev):
        return None
    d = round(cur - prev, 1) if unit == "pt" else round(100 * (cur - prev) / prev)
    return {"value": d, "unit": unit, "vs": vs, "prev": prev, "better": None if d == 0 else (d > 0) == (good == "up")}


def _average_since_first(series: list[int]) -> float | None:
    """The average of a weekly series from its first week with anything in it: weeks before the app found anything are not quiet weeks."""
    first = next((i for i, n in enumerate(series) if n), None)
    return None if first is None else round(sum(series[first:]) / len(series[first:]), 1)


def _signals(conn: Conn, p: Principal, now: datetime) -> dict[str, Any]:
    from .signal_verdicts import is_core
    where, args = org_scope_sql(p, "s.organization_id")
    # Signals found in the window, still active or since expired: counting only the active ones would make every week gone by look
    # smaller than this one, because signals lapse.
    rows = qa(conn, f"""
        SELECT s.rule_id, s.status, s.organization_id::text AS oid, s.created_at
        FROM signals s
        WHERE s.status = ANY(%s) AND s.organization_id IS NOT NULL AND s.rule_id NOT LIKE 'NEG-%%'
          AND s.created_at > %s AND ({where})""", [list(FOUND), now - timedelta(days=max(2 * SIGNAL_DAYS, 7 * WEEKS)), *args])      # noqa: S608
    recent, before = now - timedelta(days=SIGNAL_DAYS), now - timedelta(days=2 * SIGNAL_DAYS)
    core = [r for r in rows if is_core(r["rule_id"])]
    fresh = [r for r in core if r["status"] == "active" and r["created_at"] > recent]
    companies = {r["oid"] for r in fresh}
    found_now = {r["oid"] for r in core if r["created_at"] > recent}
    found_before = {r["oid"] for r in core if before < r["created_at"] <= recent}
    families: dict[str, set[str]] = {}
    for r in rows:
        if r["status"] == "active" and r["created_at"] > recent:
            families.setdefault(r["oid"], set()).add(r["rule_id"][:3])
    with_deal = 0
    if companies:
        with_deal = int((q1(conn, """
            SELECT count(DISTINCT c.organization_id) AS n FROM crm_deals d JOIN crm_organizations c ON c.crm_id = d.crm_org_id
            WHERE d.status = 'open' AND c.organization_id = ANY(%s::uuid[])""", (list(companies),)) or {}).get("n") or 0)
    start = (now - timedelta(weeks=WEEKS)).date()
    found: list[int] = [0] * WEEKS
    firms: list[set[str]] = [set() for _ in range(WEEKS)]
    for r in core:
        i = (r["created_at"].date() - start).days // 7
        if i >= 0:
            i = min(i, WEEKS - 1)                     # today belongs to the last week
            found[i] += 1
            firms[i].add(r["oid"])
    weeks = [{"label": (start + timedelta(weeks=i)).isoformat(), "value": n} for i, n in enumerate(found)]
    several = sum(1 for f in families.values() if len(f) > 1)
    return {
        "numbers": [
            {"key": "companies", "label": "Companies with fresh core signals", "value": len(companies), "note": f"last {SIGNAL_DAYS} days", "to": "/signals?days=30",
             "change": _change(len(found_now), len(found_before), vs="the 30 days before"),
             "spark": [len(f) for f in firms], "spark_kind": "line", "spark_label": "companies with core signals each week"},
            {"key": "with_deal", "label": "Of them with an open deal", "value": with_deal, "note": "news to move a deal", "to": "/today", "of": len(companies)},
            {"key": "several", "label": "Companies with signals of two or more kinds", "value": several,
             "note": "the strongest reason to write", "to": "/signals?days=30&sort=strength", "of": len(families)},
        ],
        "chart": {"kind": "columns", "title": "Core signals found each week", "unit": "signals", "labels": "week", "bars": weeks,
                  "ref": {"value": _average_since_first(found), "label": "average week"}},
        "action": {"label": "Start a campaign from the strongest signals", "to": "/campaigns/new", "count": len(companies)},
        "_facts": {"companies": len(companies), "with_deal": with_deal, "several": several,
                   "change": _change(len(found_now), len(found_before), vs="the 30 days before")},
    }


def _campaigns(conn: Conn, now: datetime) -> dict[str, Any]:
    from .campaign_results import BOUNCE_BAD, BOUNCE_WARN, REPLIED, results
    r = results(conn, days=CAMPAIGN_DAYS, now=now)
    total = r["total"]
    since = now - timedelta(days=CAMPAIGN_DAYS)
    win = {"s": since, "b": now - timedelta(days=2 * CAMPAIGN_DAYS), "rep": list(REPLIED)}
    prev = q1(conn, """
        SELECT count(DISTINCT lower(email)) FILTER (WHERE type = 'emailsSent') AS leads,
               count(DISTINCT lower(email)) FILTER (WHERE type = ANY(%(rep)s)) AS replied,
               count(DISTINCT lower(email)) FILTER (WHERE type = 'emailsBounced') AS bounced
        FROM lemlist_activities WHERE happened_at >= %(b)s AND happened_at < %(s)s""", win) or {}
    p_leads = int(prev.get("leads") or 0)
    p_reply = round(100 * int(prev.get("replied") or 0) / p_leads, 1) if p_leads else None
    p_bounce = round(100 * int(prev.get("bounced") or 0) / p_leads, 1) if p_leads else None
    sent, replied = [0] * CAMPAIGN_WEEKS, [0] * CAMPAIGN_WEEKS
    for w in qa(conn, """
        SELECT floor(extract(epoch FROM (happened_at - %(s)s)) / 604800)::int AS w,
               count(DISTINCT lower(email)) FILTER (WHERE type = 'emailsSent') AS sent,
               count(DISTINCT lower(email)) FILTER (WHERE type = ANY(%(rep)s)) AS replied
        FROM lemlist_activities WHERE happened_at >= %(s)s GROUP BY 1""", win):
        i = min(max(int(w["w"]), 0), CAMPAIGN_WEEKS - 1)
        sent[i] += int(w["sent"] or 0)
        replied[i] += int(w["replied"] or 0)
    bars = [{"label": c["name"], "value": round(100 * c["reply_rate"], 1) if c["reply_rate"] is not None else 0.0,
             "detail": f"{c['replied']} of {c['leads']} replied", "replied": c["replied"], "leads": c["leads"],
             "id": c["campaign_id"]}
            for c in r["campaigns"] if c["leads"] >= 20][:TOP]
    drafts = int((q1(conn, "SELECT count(*) AS n FROM signal_campaigns WHERE status = 'draft'") or {}).get("n") or 0)
    waiting = int((q1(conn, "SELECT count(*) AS n FROM signal_campaigns WHERE status = 'pending_approval'") or {}).get("n") or 0)
    bounce = round(100 * total["bounce_rate"], 1) if total["bounce_rate"] is not None else None
    reply = round(100 * total["reply_rate"], 1) if total["reply_rate"] is not None else None
    vs = "the 90 days before"
    return {
        "numbers": [
            {"key": "reached", "label": "People reached", "value": total["leads"], "note": f"last {CAMPAIGN_DAYS} days", "to": "/campaigns?view=results",
             "change": _change(total["leads"], p_leads, vs=vs), "spark": sent, "spark_kind": "line", "spark_label": "people emailed each week"},
            {"key": "reply_rate", "label": "Replied", "value": reply, "unit": "%",
             **_note("{} people, {} interested", total["replied"], total["interested"]), "to": "/campaigns?view=results",
             "change": _change(reply, p_reply, vs=vs, unit="pt"), "spark": replied, "spark_kind": "line", "spark_label": "replies each week"},
            {"key": "bounce_rate", "label": "Bounced", "value": bounce, "unit": "%",
             "state": total["bounce"], "note": f"keep under {int(BOUNCE_WARN * 100)}%; {int(BOUNCE_BAD * 100)}% hurts every campaign", "to": "/campaigns?view=results",
             "change": _change(bounce, p_bounce, vs=vs, unit="pt", good="down"), "limits": [BOUNCE_WARN * 100, BOUNCE_BAD * 100]},
        ],
        "chart": {"kind": "bars", "title": "Reply rate by campaign", "unit": "%", "labels": "name", "bars": bars,
                  "ref": {"value": reply, "label": "all campaigns"} if reply is not None and bars else None},
        "action": ({"label": "Send drafts for approval", "to": "/campaigns", "count": drafts} if drafts
                   else {"label": "Review campaigns waiting for approval", "to": "/campaigns", "count": waiting} if waiting
                   else {"label": "Start a campaign from the strongest signals", "to": "/campaigns/new", "count": 0}),
        "_facts": {"bounce": bounce, "bounce_state": total["bounce"], "warn": int(BOUNCE_WARN * 100), "reply": reply,
                   "reply_change": _change(reply, p_reply, vs=vs, unit="pt"), "best": max(bars, key=lambda b: b["value"]) if bars else None},
    }


def _tenders(conn: Conn, p: Principal) -> dict[str, Any]:
    from .tender_sector import arrange
    from .tenders import fit_level, open_tenders, planned
    items = list(open_tenders(conn, p, min_days=0, limit=100_000, region="", sector="", hydrated=False).get("items") or [])
    shown, _, _ = arrange(items, view="all", region="core", min_days=3)
    levels = {"strong": 0, "possible": 0, "weak": 0, "none": 0, "": 0}
    for i in shown:
        levels[fit_level(i) or ""] = levels.get(fit_level(i) or "", 0) + 1
    plan = planned(conn, p, limit=1)["counts"]
    decided = q1(conn, """
        SELECT count(*) FILTER (WHERE detail->>'outcome' = 'bid') AS bid, count(*) FILTER (WHERE detail->>'outcome' = 'no_bid') AS no_bid
        FROM product_events WHERE event = 'today_item' AND detail->>'key' LIKE 'tender:%%' AND at > now() - interval '30 days'""") or {}
    names = {"strong": "Strong fit", "possible": "Possible fit", "weak": "Weak fit", "none": "No fit", "": "Not checked yet"}
    closing = [0] * WEEKS                                   # deadlines in each of the next eight weeks
    for i in shown:
        if i["days_left"] < 7 * WEEKS:
            closing[i["days_left"] // 7] += 1
    soon = sorted(i["days_left"] for i in shown if fit_level(i) == "strong" and i["days_left"] <= SOON_DAYS)
    return {
        "numbers": [
            {"key": "open", "label": "Open software tenders in our markets", "value": len(shown), "note": "more than 3 days left", "to": "/tenders?list=all",
             "spark": closing, "spark_kind": "columns", "spark_label": "closing each week, next 8 weeks"},
            {"key": "strong", "label": "Strong fit", "value": levels["strong"], **_note("{} bid, {} no bid in 30 days", int(decided.get("bid") or 0),
                                                                                         int(decided.get("no_bid") or 0)), "to": "/tenders", "of": len(shown)},
            {"key": "planned", "label": "Planned tenders from our ICP", "value": plan["icp"], "note": "talk to them before the notice", "to": "/tenders#planned",
             "of": plan["total"]},
        ],
        "chart": {"kind": "bars", "title": "Open tenders in our markets by fit", "unit": "tenders", "labels": "text",
                  "bars": [{"label": names[k], "value": v, "key": k or "waiting"} for k, v in levels.items()]},
        "action": {"label": "Decide on the strong-fit tenders", "to": "/tenders", "count": levels["strong"]},
        "_facts": {"soon": len(soon), "planned": plan["icp"]},
    }


def _competitors(conn: Conn, p: Principal, now: datetime) -> dict[str, Any]:
    from .competitors import _matcher, winner_keys
    from .openings import rival_endings
    comps = [{"key": r["key"], "name": r["name"], **(r["profile"] or {})}
             for r in qa(conn, "SELECT key, name, profile FROM competitors WHERE NOT is_us AND retired_at IS NULL")]
    match = _matcher(comps)
    hits = {w: match[k] for w, k in winner_keys(conn).items() if k in match} if comps else {}
    won: dict[str, int] = {}
    if hits:
        for r in qa(conn, "SELECT winners FROM awarded_contracts WHERE relevant AND awarded_on >= %s AND winners && %s::text[]",
                    ((now - timedelta(days=365 * RIVAL_YEARS)).date(), list(hits))):
            for k in {hits[w] for w in r["winners"] if w in hits}:
                won[k] = won.get(k, 0) + 1
    names = {c["key"]: c["name"] for c in comps}
    where, args = org_scope_sql(p, "o.id")
    targets = [r["id"] for r in qa(conn, f"SELECT o.id::text AS id FROM organizations o WHERE ({where})", args)]     # noqa: S608
    ending = rival_endings(conn, targets, today=now.date(), days=RIVAL_DAYS, limit=500)
    trouble = int((q1(conn, f"""
        SELECT count(DISTINCT s.organization_id) AS n FROM signals s JOIN organizations o ON o.id = s.organization_id
        WHERE s.rule_id = 'SRC-09' AND s.status = 'active' AND (s.expires_at IS NULL OR s.expires_at > now()) AND ({where})""", args) or {}).get("n") or 0)  # noqa: S608
    named = int((q1(conn, "SELECT count(DISTINCT dc.crm_deal_id) AS n FROM deal_competitors dc JOIN crm_deals d ON d.crm_id = dc.crm_deal_id "
                          "WHERE d.status = 'open'") or {}).get("n") or 0)
    open_deals = int((q1(conn, "SELECT count(*) AS n FROM crm_deals WHERE status = 'open'") or {}).get("n") or 0)
    months = [0] * (RIVAL_DAYS // 30)                        # contracts ending in each of the next six months
    for e in ending:
        months[min(e["days_left"] // 30, len(months) - 1)] += 1
    bars = sorted(({"label": names[k], "value": n, "key": k} for k, n in won.items()), key=lambda b: (-b["value"], b["label"]))[:TOP]
    return {
        "numbers": [
            {"key": "ending", "label": "Rival contracts ending at our accounts", "value": len(ending), "note": f"stated end in the next {RIVAL_DAYS // 30} months",
             "to": "/today", "spark": months, "spark_kind": "columns", "spark_label": "ending each month, next 6 months"},
            {"key": "trouble", "label": "Accounts whose supplier is in trouble", "value": trouble, "note": "a rival's sale, cuts or investigation", "to": "/signals?rule=SRC-09"},
            {"key": "deals", "label": "Open deals that name a rival", "value": named, "note": "record who you meet in each deal", "to": "/competitors/deal",
             "of": open_deals},
        ],
        "chart": {"kind": "bars", "title": f"Public IT contracts won in {RIVAL_YEARS} years", "unit": "contracts", "labels": "name", "bars": bars},
        "action": {"label": "See the openings on Today", "to": "/today", "count": len(ending)},
        "_facts": {"first": ending[0] if ending else None, "trouble": trouble},
    }


def _highlights(s: dict[str, Any], c: dict[str, Any], t: dict[str, Any], k: dict[str, Any]) -> list[dict[str, Any]]:
    """The few things worth reading first, most important first. `tone`: warn (act on it), up (good news), down (getting worse), info."""
    out: list[tuple[int, dict[str, Any]]] = []

    def add(rank: int, key: str, tone: str, to: str, line: dict[str, Any]) -> None:
        out.append((rank, {"key": key, "tone": tone, "to": to, **line}))

    if c["bounce_state"] in ("warn", "bad") and c["bounce"] is not None:
        add(100 if c["bounce_state"] == "bad" else 90, "bounce", "warn", "/campaigns?view=results",
            _line("Bounce rate is {}%, above the {}% limit: clean the lists before the next send.", c["bounce"], c["warn"]))
    if t["soon"]:
        add(85, "tenders_soon", "warn", "/tenders",
            _line("1 strong-fit tender closes within {} days: decide bid or no bid.", SOON_DAYS) if t["soon"] == 1
            else _line("{} strong-fit tenders close within {} days: decide bid or no bid.", t["soon"], SOON_DAYS))
    if s["with_deal"]:
        add(80, "signal_deals", "info", "/today",
            _line("1 company with fresh signals has an open deal: use the news to move it.") if s["with_deal"] == 1
            else _line("{} companies with fresh signals have an open deal: use the news to move them.", s["with_deal"]))
    if k["first"]:
        f = k["first"]
        add(75, "rival_ending", "info", "/today", _line("A rival's contract at {} ends in {} days: the buyer may look for a new supplier.", f["buyer"], f["days_left"]))
    ch = s["change"]
    if ch and abs(ch["value"]) >= 10:
        add(70, "signal_trend", "up" if ch["value"] > 0 else "down", "/signals?days=30",
            _line("{} companies show fresh signals, {}% more than the 30 days before.", s["companies"], ch["value"]) if ch["value"] > 0
            else _line("{} companies show fresh signals, {}% fewer than the 30 days before.", s["companies"], -ch["value"]))
    if k["trouble"]:
        add(65, "trouble", "info", "/signals?rule=SRC-09",
            _line("1 of our accounts has a supplier in trouble: a reason to call.") if k["trouble"] == 1
            else _line("{} of our accounts have a supplier in trouble: a reason to call.", k["trouble"]))
    rc = c["reply_change"]
    if rc and abs(rc["value"]) >= 0.5:
        add(60, "reply_trend", "up" if rc["value"] > 0 else "down", "/campaigns?view=results",
            _line("Reply rate is {}%, up {} points on the 90 days before.", c["reply"], rc["value"]) if rc["value"] > 0
            else _line("Reply rate is {}%, down {} points on the 90 days before.", c["reply"], -rc["value"]))
    if t["planned"]:
        add(55, "planned", "info", "/tenders#planned", _line("{} tenders from our ICP are being prepared: talk to the buyers before the notice.", t["planned"]))
    if c["best"] and c["best"]["value"] > 0:
        add(50, "best_campaign", "up", "/campaigns?view=results", _line("Best reply rate: {} at {}%.", c["best"]["label"], c["best"]["value"]))
    return [h for _, h in sorted(out, key=lambda x: -x[0])[:HIGHLIGHTS]]


def insights(conn: Conn, p: Principal, *, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    panels = {"signals": _signals(conn, p, now), "campaigns": _campaigns(conn, now), "tenders": _tenders(conn, p),
              "competitors": _competitors(conn, p, now)}
    facts = {k: v.pop("_facts") for k, v in panels.items()}
    return {"as_of": now, **panels, "highlights": _highlights(facts["signals"], facts["campaigns"], facts["tenders"], facts["competitors"])}
