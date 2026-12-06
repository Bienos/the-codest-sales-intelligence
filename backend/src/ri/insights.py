"""Insights: one page that says how the four parts of the sales OS are doing (docs/usability-review-2026-12-05.md, "Insights").

Four panels (signals, campaigns, tenders, competitors). Each has three numbers, one chart and one action, and nothing more: a number that
does not lead to an action does not belong here, and every number links (`to`) to the list behind it. Everything is read from what the app already holds; nothing is written. Signals and the
companies they name are limited to the reader's own accounts (org_scope_sql); tenders and public contracts are public records.

Every chart is one series (a count or a rate per bar), so it needs no legend: the panel's title names it. `labels` says what the bar labels
are: `week` (a Monday's date), `text` (words to translate) or `name` (a campaign or company name, shown as is).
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


def _note(template: str, *args: Any) -> dict[str, Any]:
    """A note with numbers in it: the filled text for the assistant, and the template and values so the page can translate it."""
    return {"note": template.format(*args), "note_tpl": template, "note_args": list(args)}


def _signals(conn: Conn, p: Principal, now: datetime) -> dict[str, Any]:
    from .signal_verdicts import is_core
    where, args = org_scope_sql(p, "s.organization_id")
    rows = qa(conn, f"""
        SELECT s.rule_id, s.organization_id::text AS oid, s.created_at
        FROM signals s
        WHERE s.status = 'active' AND s.organization_id IS NOT NULL AND s.rule_id NOT LIKE 'NEG-%%'
          AND s.created_at > %s AND ({where})""", [now - timedelta(weeks=WEEKS), *args])      # noqa: S608
    core = [r for r in rows if is_core(r["rule_id"])]
    fresh = [r for r in core if r["created_at"] > now - timedelta(days=SIGNAL_DAYS)]
    companies = {r["oid"] for r in fresh}
    families: dict[str, set[str]] = {}
    for r in rows:
        if r["created_at"] > now - timedelta(days=SIGNAL_DAYS):
            families.setdefault(r["oid"], set()).add(r["rule_id"][:3])
    with_deal = 0
    if companies:
        with_deal = int((q1(conn, """
            SELECT count(DISTINCT c.organization_id) AS n FROM crm_deals d JOIN crm_organizations c ON c.crm_id = d.crm_org_id
            WHERE d.status = 'open' AND c.organization_id = ANY(%s::uuid[])""", (list(companies),)) or {}).get("n") or 0)
    start = (now - timedelta(weeks=WEEKS)).date()
    weeks = []
    for i in range(WEEKS):
        a = start + timedelta(weeks=i)
        b = a + timedelta(weeks=1)
        weeks.append({"label": a.isoformat(), "value": sum(1 for r in core if a <= r["created_at"].date() < b)})
    return {
        "numbers": [
            {"key": "companies", "label": "Companies with fresh core signals", "value": len(companies), "note": f"last {SIGNAL_DAYS} days", "to": "/signals?days=30"},
            {"key": "with_deal", "label": "Of them with an open deal", "value": with_deal, "note": "news to move a deal", "to": "/today"},
            {"key": "several", "label": "Companies with signals of two or more kinds", "value": sum(1 for f in families.values() if len(f) > 1),
             "note": "the strongest reason to write", "to": "/signals?days=30&sort=strength"},
        ],
        "chart": {"kind": "columns", "title": "Core signals found each week", "unit": "signals", "labels": "week", "bars": weeks},
        "action": {"label": "Start a campaign from the strongest signals", "to": "/campaigns/new", "count": len(companies)},
    }


def _campaigns(conn: Conn, now: datetime) -> dict[str, Any]:
    from .campaign_results import BOUNCE_BAD, BOUNCE_WARN, results
    r = results(conn, days=CAMPAIGN_DAYS, now=now)
    total = r["total"]
    bars = [{"label": c["name"], "value": round(100 * c["reply_rate"], 1) if c["reply_rate"] is not None else 0.0,
             "detail": f"{c['replied']} of {c['leads']} replied", "replied": c["replied"], "leads": c["leads"],
             "id": c["campaign_id"]}
            for c in r["campaigns"] if c["leads"] >= 20][:TOP]
    drafts = int((q1(conn, "SELECT count(*) AS n FROM signal_campaigns WHERE status = 'draft'") or {}).get("n") or 0)
    waiting = int((q1(conn, "SELECT count(*) AS n FROM signal_campaigns WHERE status = 'pending_approval'") or {}).get("n") or 0)
    bounce = total["bounce_rate"]
    return {
        "numbers": [
            {"key": "reached", "label": "People reached", "value": total["leads"], "note": f"last {CAMPAIGN_DAYS} days", "to": "/campaigns?view=results"},
            {"key": "reply_rate", "label": "Replied", "value": round(100 * total["reply_rate"], 1) if total["reply_rate"] is not None else None, "unit": "%",
             **_note("{} people, {} interested", total["replied"], total["interested"]), "to": "/campaigns?view=results"},
            {"key": "bounce_rate", "label": "Bounced", "value": round(100 * bounce, 1) if bounce is not None else None, "unit": "%",
             "state": total["bounce"], "note": f"keep under {int(BOUNCE_WARN * 100)}%; {int(BOUNCE_BAD * 100)}% hurts every campaign", "to": "/campaigns?view=results"},
        ],
        "chart": {"kind": "bars", "title": "Reply rate by campaign", "unit": "%", "labels": "name", "bars": bars},
        "action": ({"label": "Send drafts for approval", "to": "/campaigns", "count": drafts} if drafts
                   else {"label": "Review campaigns waiting for approval", "to": "/campaigns", "count": waiting} if waiting
                   else {"label": "Start a campaign from the strongest signals", "to": "/campaigns/new", "count": 0}),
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
    return {
        "numbers": [
            {"key": "open", "label": "Open software tenders in our markets", "value": len(shown), "note": "more than 3 days left", "to": "/tenders?list=all"},
            {"key": "strong", "label": "Strong fit", "value": levels["strong"], **_note("{} bid, {} no bid in 30 days", int(decided.get("bid") or 0),
                                                                                         int(decided.get("no_bid") or 0)), "to": "/tenders"},
            {"key": "planned", "label": "Planned tenders from our ICP", "value": plan["icp"], "note": "talk to them before the notice", "to": "/tenders#planned"},
        ],
        "chart": {"kind": "bars", "title": "Open tenders in our markets by fit", "unit": "tenders", "labels": "text",
                  "bars": [{"label": names[k], "value": v, "key": k or "waiting"} for k, v in levels.items()]},
        "action": {"label": "Decide on the strong-fit tenders", "to": "/tenders", "count": levels["strong"]},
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
    bars = sorted(({"label": names[k], "value": n, "key": k} for k, n in won.items()), key=lambda b: (-b["value"], b["label"]))[:TOP]
    return {
        "numbers": [
            {"key": "ending", "label": "Rival contracts ending at our accounts", "value": len(ending), "note": f"stated end in the next {RIVAL_DAYS // 30} months",
             "to": "/today"},
            {"key": "trouble", "label": "Accounts whose supplier is in trouble", "value": trouble, "note": "a rival's sale, cuts or investigation", "to": "/signals?rule=SRC-09"},
            {"key": "deals", "label": "Open deals that name a rival", "value": named, "note": "record who you meet in each deal", "to": "/competitors/briefing"},
        ],
        "chart": {"kind": "bars", "title": f"Public IT contracts won in {RIVAL_YEARS} years", "unit": "contracts", "labels": "name", "bars": bars},
        "action": {"label": "See the openings on Today", "to": "/today", "count": len(ending)},
    }


def insights(conn: Conn, p: Principal, *, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    return {"as_of": now, "signals": _signals(conn, p, now), "campaigns": _campaigns(conn, now), "tenders": _tenders(conn, p),
            "competitors": _competitors(conn, p, now)}
