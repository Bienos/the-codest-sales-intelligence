"""The company page, said once: the reasons to get in touch now (strongest first, at most three) and opportunities without repeats.

Why this exists (owner feedback, 25 Nov 2026: "opportunities are repeating ... two of the same kind"):
  * the opportunity engine keeps ONE hypothesis per route (direct, through the platform vendor, through the integrator), so one programme
    showed up as two or three cards with the same title;
  * a second event about the same kind of programme can open a second initiative with the same working title;
  * the lead list's buying-signal log often records one tender or announcement several times (same page, same date).
Everything here is pure (no database), so the rules are easy to test.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable

WORKING_TITLE = re.compile(r"\s*\((?:analyst )?working title\)\s*$", re.I)
TIER_SCORE = {"D1": 100, "D2": 85, "D3": 65, "D4": 45}
LIST_CONFIDENCE = {"high": 70, "medium": 55}
MAX_REASONS = 3
MAX_AGE_DAYS = 365
CLOSED = re.compile(r"\b(closed|past|rejected)\b", re.I)       # a lead-list status that says the signal is over


def plain_title(title: str | None) -> str:
    """An initiative title without the internal 'analyst working title' marker."""
    return WORKING_TITLE.sub("", title or "").strip()


def kind_key(title: str | None) -> str:
    return re.sub(r"[^\w]+", " ", plain_title(title).casefold()).strip()


def url_key(url: str | None) -> str:
    u = (url or "").strip().casefold()
    u = re.sub(r"^https?://(www\.)?", "", u).split("#")[0]
    return u.rstrip("/")


def group_opportunities(hyps: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """One group per programme: every route of one initiative, and initiatives of the same kind (same plain title), together.
    `hyps` come best first; each group keeps that order, so its first item leads the card."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for h in hyps:
        key = kind_key(h.get("initiative_title")) or f"initiative:{h['initiative_id']}"
        groups.setdefault(key, []).append(h)
    return list(groups.values())


def opportunity_cards(conn: Any, hyps: list[dict[str, Any]], now: datetime) -> list[dict[str, Any]]:
    """One card per programme (built from its best-scored hypothesis), listing every way in and how many records it brings together.
    Cards are built only for the group leaders, so a programme with three routes costs one card's queries, not three."""
    from ..readmodel import card
    out = []
    for g in group_opportunities(hyps):
        c = card(conn, g[0], now)
        c["initiative"]["plain_title"] = plain_title(c["initiative"]["title"])
        routes: dict[tuple[str, str], dict[str, Any]] = {}
        for h in g:
            routes.setdefault((h["route_type"], h["counterparty_name"]), {"hypothesis_id": str(h["id"]), "type": h["route_type"], "counterparty": h["counterparty_name"],
                                                                        "access_status": h["access_status"], "priority": h["priority"]})
        c["routes"] = list(routes.values())
        c["sources"] = len(g)
        c["programmes"] = len({str(h["initiative_id"]) for h in g})
        out.append(c)
    return out


def dedupe_list_signals(rows: list[dict[str, Any]], limit: int = 8) -> list[dict[str, Any]]:
    """The lead list's buying signals, one per story: the same page on the same date is one signal, however often it was logged.
    Rows come newest first; the first row of a story is kept and counts how often the list recorded it."""
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for r in rows:
        text = re.sub(r"\s+", " ", str(r.get("event") or r.get("category") or "")).strip().casefold()
        key = (url_key(r.get("source_url")) or text[:120], str(r.get("date") or "")[:10])
        if not key[0]:
            continue
        if key in out:
            out[key]["repeats"] += 1
        else:
            out[key] = {**r, "repeats": 1}
    return list(out.values())[:limit]


def _day(v: Any) -> str | None:
    """A date as YYYY-MM-DD, YYYY-MM or YYYY (research dates can be partial)."""
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.astimezone(timezone.utc).date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    m = re.match(r"\d{4}(-\d{2}(-\d{2})?)?", str(v).strip())
    return m.group(0) if m else None


def _age_days(d: str | None, now: datetime) -> int | None:
    if not d:
        return None
    parts = [int(x) for x in d.split("-")] + [1, 1]
    try:
        return (now.date() - date(parts[0], parts[1], parts[2])).days
    except ValueError:
        return None


def _fresh(score: int, age: int | None) -> int:
    if age is None:
        return score - 10
    return score + (8 if age <= 30 else 4 if age <= 90 else 0 if age <= 180 else -15)


def _strength(score: int) -> int:
    return 3 if score >= 80 else 2 if score >= 55 else 1


def why_now(*, lead_signal: dict[str, Any] | None, signals: Iterable[dict[str, Any]], list_signals: Iterable[dict[str, Any]],
            recent: Iterable[dict[str, Any]], tenders: Iterable[dict[str, Any]], list_profile: dict[str, Any],
            opportunities: list[dict[str, Any]], now: datetime | None = None) -> dict[str, Any]:
    """At most three reasons to get in touch now, strongest first, each with a date and a link, and one suggested next step.

    Strength: an open tender or a signal that shows they want outside help comes first, then programmes and hiring we checked,
    then the lead list's own signals, then news the research found. Newer beats older; anything older than a year is not a reason
    to call *now*. The same page never gives two reasons."""
    now = now or datetime.now(timezone.utc)
    cands: list[dict[str, Any]] = []

    for t in tenders:
        deadline = _day(t.get("deadline_at"))
        if deadline and (_age_days(deadline, now) or 0) > 0:
            continue                                            # closed: not a reason to call
        cands.append({"kind": "tender", "text": t.get("title") or "Open tender", "detail": None, "date": _day(t.get("published_at")), "deadline": deadline,
                      "url": t.get("official_url"), "rule_id": "SRC-01", "score": 95})

    seen_story: set[str] = set()
    sigs = [s for s in signals if s.get("status") == "active"]
    if lead_signal:
        seen_story.add(str(lead_signal.get("event_id")))
        d = _day(lead_signal.get("happened_at") or lead_signal.get("published_at"))
        cands.append({"kind": "signal", "text": lead_signal.get("summary") or lead_signal.get("label"), "detail": lead_signal.get("meaning"), "date": d,
                      "url": lead_signal.get("source_url"), "rule_id": lead_signal.get("rule_id"), "demand_tier": lead_signal.get("demand_tier"),
                      "score": _fresh(TIER_SCORE.get(lead_signal.get("demand_tier") or "", 45), _age_days(d, now))})
        for s in sigs:
            if str(s.get("event_id")) == str(lead_signal.get("event_id")) and s.get("story_key"):
                seen_story.add(str(s["story_key"]))
    for s in sorted(sigs, key=lambda x: (x.get("demand_tier") or "D9")):
        story = str(s.get("story_key") or s.get("event_id"))
        if story in seen_story or str(s.get("event_id")) in seen_story:
            continue
        url = next((e.get("url") for e in (s.get("evidence") or []) if str(e.get("url") or "").startswith(("http://", "https://"))), None)
        if not url:
            continue                                            # a reason always carries its source
        seen_story.add(story)
        d = _day(s.get("event_at") or s.get("pub_at"))
        cands.append({"kind": "signal", "text": s.get("summary"), "detail": None, "date": d, "url": url, "rule_id": s.get("rule_id"),
                      "demand_tier": s.get("demand_tier"), "score": _fresh(TIER_SCORE.get(s.get("demand_tier") or "", 45), _age_days(d, now))})

    for x in list_signals:
        d = _day(x.get("date"))
        age = _age_days(d, now)
        if age is not None and age > MAX_AGE_DAYS:
            continue
        if CLOSED.search(str(x.get("status") or "")):
            continue                                            # the research itself says it is closed or past
        text = x.get("category") or x.get("event")
        if not text:
            continue
        cands.append({"kind": "lead_list", "text": text, "detail": x.get("event") if x.get("event") != text else None, "date": d, "url": x.get("source_url"),
                      "repeats": x.get("repeats", 1), "score": _fresh(LIST_CONFIDENCE.get(str(x.get("confidence") or "").strip().casefold(), 40), age),
                      **({"origin": x["origin"], "workbook": x.get("workbook")} if x.get("origin") else {})})

    for r in recent:
        d = _day(r.get("date"))
        age = _age_days(d, now)
        if not r.get("headline") or not r.get("source_url") or (age is not None and age > MAX_AGE_DAYS):
            continue
        cands.append({"kind": "news", "text": r["headline"], "detail": r.get("detail"), "date": d, "url": r["source_url"], "score": _fresh(50, age)})

    cands.sort(key=lambda c: (-c["score"], -(_ordinal(c.get("date")))))
    reasons: list[dict[str, Any]] = []
    urls: set[str] = set()
    for c in cands:
        k = url_key(c.get("url"))
        if k and k in urls:
            continue
        if k:
            urls.add(k)
        c["strength"] = _strength(c.pop("score"))
        reasons.append(c)
        if len(reasons) == MAX_REASONS:
            break

    return {"reasons": reasons, "next_step": _next_step(reasons, lead_signal, list_profile, opportunities)}


def _ordinal(d: str | None) -> int:
    if not d:
        return 0
    parts = [int(x) for x in d.split("-")] + [1, 1]
    try:
        return date(parts[0], parts[1], parts[2]).toordinal()
    except ValueError:
        return 0


# internal review steps (an analyst's or the delivery team's) are not a seller's next step
NOT_FOR_SELLERS = {"disqualify_review", "delivery_feasibility_check", "monitor"}


def _next_step(reasons: list[dict[str, Any]], lead_signal: dict[str, Any] | None, list_profile: dict[str, Any], opportunities: list[dict[str, Any]]) -> dict[str, Any] | None:
    tender = next((r for r in reasons if r["kind"] == "tender"), None)
    if tender:
        return {"kind": "tender", "date": tender.get("deadline"), "url": tender.get("url"), "text": None}
    action = str(list_profile.get("Next Action") or "").strip()
    if action:
        return {"kind": "lead_list", "text": action}
    q = (lead_signal or {}).get("commercial_questions") or []
    if q and str(q[0]).strip():
        return {"kind": "ask", "text": str(q[0]).strip()}
    for o in opportunities:
        a = o.get("next_action") or {}
        if a.get("action_type") and a["action_type"] not in NOT_FOR_SELLERS:
            return {"kind": "opportunity", "action_type": a["action_type"], "text": a.get("objective"), "counterparty": (o.get("route") or {}).get("counterparty"),
                    "hypothesis_id": o.get("hypothesis_id")}
    return None


# ------------------------------------------------------------------ the signal story
STORY_DAYS = 365          # the story covers the last 12 months
STORY_AHEAD_DAYS = 120    # how far past today the axis may run, to show where the warm window ends
MAX_STORY = 24            # the newest stories, when there are more
MAX_STORY_CONTACTS = 3


def _when(v: Any) -> datetime | None:
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
    if isinstance(v, date):
        return datetime(v.year, v.month, v.day, tzinfo=timezone.utc)
    if isinstance(v, str) and v:
        try:
            d = datetime.fromisoformat(v.replace("Z", "+00:00"))
        except ValueError:
            return None
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    return None


def _source(evidence: Iterable[dict[str, Any]], domain: str | None) -> dict[str, Any] | None:
    """The best source behind a signal: an official one first (their own site, a filing or a notice), then any page with a link."""
    from .buying_signals import _grade
    best = None
    for e in evidence or []:
        url = str(e.get("url") or "")
        if not url.startswith(("http://", "https://")):
            continue
        grade = _grade(e.get("authority"), None, url, domain)
        item = {"url": url, "name": e.get("source"), "grade": grade, "quote": e.get("claim"), "published_at": e.get("published_at")}
        if grade == "official":
            return item
        best = best or item
    return best


def _lead_key(n: dict[str, Any]) -> tuple:
    """Strongest first: a core kind of signal, then outside demand (a tender, D1 or D2), then strength, then the newest."""
    return (n["verdict"] != "core", n["demand_tier"] not in ("D1", "D2"), -n["strength"], -n["at"].timestamp())


def _merge(had: dict[str, Any], node: dict[str, Any]) -> dict[str, Any]:
    """The same piece of news under two kinds of signal: one node, led by the stronger kind, live while either is, with the better source."""
    lead, other = (node, had) if _lead_key(node) < _lead_key(had) else (had, node)
    lead["rules"] = had["rules"] + [r for r in node["rules"] if r not in had["rules"]]
    lead["live"] = had["live"] or node["live"]
    if any(n["live"] and n["until"] is None for n in (had, node)):
        lead["until"] = None
    else:
        lead["until"] = max(filter(None, (had["until"], node["until"])), default=None)
    if lead["source"]["grade"] != "official" and other["source"]["grade"] == "official":
        lead["source"] = other["source"]
    return lead


def _research_node(r: dict[str, Any], now: datetime) -> dict[str, Any]:
    """A workbook signal ("your research", ``ri.research_signals``) as a node: live while its warm window lasts, its source as the workbook gave it."""
    ev = r.get("evidence") or {}
    until = _when((r.get("warm") or {}).get("until"))
    return {"id": str(r["id"]), "rule_id": r["rule_id"], "family": r["rule_id"][:3], "rule_name": r.get("label"), "rules": [r["rule_id"]], "at": r["happened"],
            "summary": r.get("summary"), "strength": int(r.get("strength") or 1), "demand_tier": r.get("demand_tier"), "verdict": r.get("verdict") or "test",
            "evidence_grade": r.get("evidence_grade"), "who_to_contact": r.get("persona"), "live": until is None or until > now, "until": until,
            "source": {"url": ev.get("url"), "name": ev.get("source"), "grade": ev.get("grade") or "reported", "quote": None, "published_at": ev.get("published_at")},
            "origin": r.get("origin"), "workbook": r.get("workbook"), "label": r.get("label"), "why": r.get("why"), "next_step": r.get("next_step")}


def _twin(node: dict[str, Any], nodes: Iterable[dict[str, Any]]) -> dict[str, Any] | None:
    """The platform node telling the same story as a research node: the same page, or the same date and very similar words."""
    from ..research_signals import SAME_DAY_SLACK, similar
    key = url_key((node.get("source") or {}).get("url"))
    for n in nodes:
        if key and key == url_key((n.get("source") or {}).get("url")):
            return n
        if abs((n["at"].date() - node["at"].date()).days) <= SAME_DAY_SLACK and similar(n.get("summary"), node.get("summary")):
            return n
    return None


def signal_story(signals: Iterable[dict[str, Any]], *, domain: str | None = None, now: datetime | None = None,
                 research: Iterable[dict[str, Any]] = ()) -> dict[str, Any]:
    """A company's verified signals over the last 12 months as one story, oldest first, for the timeline on the company page.

    One node per piece of news (the same story under two kinds of signal is one node, led by its strongest kind), each with its family,
    date, what happened, verdict (``rules/signal_verdicts.yaml``), source and whether it is official or reported, and until when it stays
    useful. Only checked signals count: the signal and its event verified, not a stop signal, with a source that links out.
    ``window`` is the warm window of the live signals (from the first of them to when the last goes cold; ``until`` is None when one never
    expires). ``lead`` is the strongest live signal (else the strongest at all) with why it matters, what to check first and who to look
    for: the "why now". ``contacts`` is filled by the caller for people who may read contacts (``story_contacts``).

    ``research`` adds the owner's own workbook signals (``ri.research_signals``, already shaped): each is a node marked ``origin:
    "your_research"`` with its workbook, unless it repeats a checked node (the same page, or the same date and very similar words), which
    then says ``also_in_research``. A research node can lead the "why now" like any other; its "why" is the workbook's commercial implication."""
    from .. import signal_verdicts
    from .buying_signals import DEFAULT_WHY, FAMILY_WHY, RULE_WHY, _check_first

    now = now or datetime.now(timezone.utc)
    start = now - timedelta(days=STORY_DAYS)
    stories: dict[str, dict[str, Any]] = {}
    for s in signals:
        rule = str(s.get("rule_id") or "")
        if not rule or rule.startswith("NEG-") or s.get("verification_status") != "verified" or s.get("event_verification_status") != "verified" \
                or s.get("is_historical_replay"):
            continue
        at = _when(s.get("event_at") or s.get("pub_at") or s.get("effective_from"))
        if at is None or not (start < at <= now):
            continue
        src = _source(s.get("evidence") or [], domain)
        if not src:
            continue                                            # a node always carries its source
        v = signal_verdicts.of(rule)
        until = _when(s.get("expires_at"))
        node = {"id": str(s.get("event_id")), "rule_id": rule, "family": rule[:3], "rule_name": s.get("rule_name"), "rules": [rule], "at": at,
                "summary": s.get("summary"), "strength": int(s.get("strength") or 1), "demand_tier": s.get("demand_tier"),
                "verdict": v["verdict"], "evidence_grade": v["evidence"], "who_to_contact": s.get("who_to_contact"),
                "live": s.get("status") == "active" and (until is None or until > now), "until": until, "source": src}
        key = str(s.get("story_key") or s.get("event_id"))
        stories[key] = _merge(stories[key], node) if key in stories else node
    checked = list(stories.values())
    for r in research:
        at = _when(r.get("happened"))
        if at is None or not (start < at <= now):
            continue
        node = _research_node({**r, "happened": at}, now)
        twin = _twin(node, checked)
        if twin is not None:
            twin.setdefault("also_in_research", node["workbook"])
            continue
        stories[node["id"]] = node
    nodes = sorted(stories.values(), key=lambda n: n["at"])[-MAX_STORY:]

    live = [n for n in nodes if n["live"]]
    window = None
    if live:
        open_ended = any(n["until"] is None for n in live)
        window = {"start": min(n["at"] for n in live), "until": None if open_ended else max(n["until"] for n in live)}
    pick = min(live or nodes, key=_lead_key) if nodes else None
    lead = None
    if pick:
        mine = pick.get("origin") == "your_research"
        lead = {"id": pick["id"], "rule_id": pick["rule_id"], "rule_name": pick["rule_name"], "family": pick["family"], "summary": pick["summary"],
                "date": pick["at"], "verdict": pick["verdict"], "live": pick["live"],
                "why": (pick.get("why") if mine else None) or RULE_WHY.get(pick["rule_id"]) or FAMILY_WHY.get(pick["family"]) or DEFAULT_WHY,
                "check_first": _check_first(pick["rule_id"]), "who_to_contact": pick["who_to_contact"], "source": pick["source"],
                **({"origin": pick["origin"], "workbook": pick.get("workbook"), "next_step": pick.get("next_step")} if mine else {})}
    end = now + timedelta(days=30)
    if window and window["until"]:
        end = max(end, min(window["until"], now + timedelta(days=STORY_AHEAD_DAYS)))
    elif window:
        end = now + timedelta(days=60)                          # open-ended: the band runs off the edge
    out = [{**{k: v for k, v in n.items() if k not in ("at", "why", "next_step")}, "date": n["at"]} for n in nodes]
    return {"days": STORY_DAYS, "axis": {"start": start, "end": end, "today": now}, "nodes": out, "window": window, "lead": lead,
            "kinds": len({n["family"] for n in live}), "live": len(live), "contacts": []}


def story_contacts(buyers: Iterable[dict[str, Any]], rule_id: str | None, limit: int = MAX_STORY_CONTACTS) -> list[dict[str, Any]]:
    """Who to contact about the lead signal: people at the company (not opted out), the best title for that kind of signal first."""
    from ..outbound.signal_campaigns import _rank as title_rank
    people = [b for b in buyers if not b.get("suppressed") and b.get("name")]
    people.sort(key=lambda b: (title_rank(b.get("title"), rule_id or ""), not b.get("title"), str(b["name"]).lower()))
    return [{"id": b["id"], "name": b["name"], "title": b.get("title")} for b in people[:limit]]
