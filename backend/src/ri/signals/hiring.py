"""Hard-to-fill engineering roles (CAP-03 in the tracker: "same niche role reposted or open 30+ days"; the tracker said 60, a month is enough to show they still need people;
the tracker's own wording stays as it was, since the original 64 rules are kept unchanged).

Read from ``job_postings``, which the job board readers keep current; nothing is fetched here. An open ad at a known company counts when
it is still listed (the reader saw it in the last few days) and either
  * it has been open for ``OPEN_DAYS`` days or more, counted from the earlier of its posting date and the day we first saw it, but not
    more than ``EVERGREEN_DAYS`` (an ad left open for over a year is a standing ad, not a search that is failing), or
  * the same role was advertised before and that ad closed in the last ``REPOST_DAYS`` days (titles compared without gender tags,
    punctuation or case), which means the first search did not fill it.
Each ad gives at most one ``job_hard_to_fill`` event (keyed on the ad), and the CAP-03 rule then judges it like any other event, so
talent-pool and internship ads are left out by the rule's own exclusions. The daily lane ``hard_to_fill_roles`` runs this.

The event is dated when the role BECAME hard to fill (``became_hard_to_fill``): the day it passed ``OPEN_DAYS`` days open, or the day the
repost was first seen. Not the day this lane noticed it. Dating by the day of the check made every old ad in a newly read job board look
like fresh news (2,763 CAP-03 signals in the week of 30 Nov 2026, from ads open for months); the rule's 30-day freshness now lets those
lapse, and only roles that have just become hard to fill reach Today and the campaign lists.

Two more kinds of ad are left out (hand-check of 5 Dec 2026), here and by the rule: roles that are not engineering we could fill although
their titles say "engineer" (value, sales, solutions, implementation, professional-services and legal engineers; finance business partners),
and roles based only outside our markets (``location_tier`` 'other': not the UK, DACH, the Nordics or Poland, nor the rest of Europe or the US).
Early-career posts (internships, working students, apprenticeships, dual-study places) are never a hire we could fill either.

The lists below are the single source of the words: every job rule (CAP-01 to CAP-06 in rules/signal_rules.yaml) excludes ``EARLY_CAREER`` and
``NOT_ENGINEERING`` and roles whose ``job_market`` is 'other', and tests/test_r62_hiring_signals.py keeps the rules and the lists equal.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

from ..db import Conn, jb, qa
from ..events.classify import engineering_relevant
from ..events.store import add_claim, store_event
from ..sources.jobs_market import PLACES_VERSION, location_tier, market_attrs

OPEN_DAYS = 30
EVERGREEN_DAYS = 365
SEEN_WITHIN_DAYS = 3
REPOST_DAYS = 180
EVENT_TYPE = "job_hard_to_fill"
# Early-career posts: never a hire an engineer of ours could fill. Every job rule excludes these words.
EARLY_CAREER = ["intern", "internship", "working student", "werkstudent", "trainee", "traineeship", "praktikum", "praktikant", "praktikantin",
                "stagiaire", "apprentice", "apprenticeship", "ausbildung", "azubi", "dualer student", "duale studentin", "duales studium",
                "dual student", "dual study"]
# Ads that are always open by design: never "hard to fill" (CAP-03 excludes these words as well)
TALENT_POOL = ["talent pool", "talent community", "open application", "general application", "spontaneous application", "initiativbewerbung"]
# Titles with "engineer" in them that are customer-facing, sales, legal or finance work, not a hire an engineer of ours could fill.
# Every job rule excludes these words.
NOT_ENGINEERING = ["value engineer", "value engineering", "sales engineer", "solutions engineer", "solution engineer", "pre-sales", "presales",
                   "implementation engineer", "professional services", "customer engineer", "customer success", "technical account manager",
                   "business partner", "account executive", "gtm engineer", "go-to-market", "legal engineer", "legal engineering"]


def _words(words: list[str]) -> re.Pattern[str]:
    """The words as the rule engine reads ``contains_any``: case-insensitive, not inside a longer word."""
    return re.compile(r"(?<![a-z0-9])(" + "|".join(re.escape(t) for t in words) + r")(?![a-z0-9])", re.I)


_EVERGREEN = _words(TALENT_POOL + EARLY_CAREER)
_NOT_ENGINEERING = _words(NOT_ENGINEERING)
JOB_EVENT_TYPES = ("engineering_job_opened", "contractor_job_opened", EVENT_TYPE)
_GENDER = re.compile(r"\((?:[mwfdx]|div|all genders?)(?:\s*[/|,]\s*(?:[mwfdx]|div))*\)|\b(?:m/w/d|f/m/x|m/f/d|w/m/d|all genders)\b", re.I)


def norm_title(title: str | None) -> str:
    t = _GENDER.sub(" ", title or "").casefold()
    t = re.sub(r"[^\w]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _when(v: Any) -> datetime | None:
    if v is None:
        return None
    return v if v.tzinfo else v.replace(tzinfo=timezone.utc)


def became_hard_to_fill(posted_at: Any, first_seen_at: Any, reposted: bool) -> datetime:
    """When an ad became hard to fill: a repost from the day it was first seen; otherwise the day it passed OPEN_DAYS days open, counted from
    the earlier of its posting date and the day we first saw it."""
    seen = _when(first_seen_at)
    if reposted:
        return seen      # type: ignore[return-value]
    start = min(d for d in (_when(posted_at), seen) if d is not None)
    return start + timedelta(days=OPEN_DAYS)


def find(conn: Conn, now: datetime, limit: int = 200) -> list[dict[str, Any]]:
    """Open ads that qualify and have no event yet, oldest first."""
    rows = qa(conn, f"""
        SELECT j.* FROM job_postings j
        WHERE j.organization_id IS NOT NULL AND j.open_status='open' AND j.last_seen_at >= %s
          AND NOT EXISTS (SELECT 1 FROM events e WHERE e.event_type='{EVENT_TYPE}' AND e.attrs->>'provider'=j.provider
                          AND e.attrs->>'board'=j.board AND e.attrs->>'job_id'=j.job_id)
        ORDER BY least(coalesce(j.posted_at, j.first_seen_at), j.first_seen_at), j.id""", (now - timedelta(days=SEEN_WITHIN_DAYS),))   # noqa: S608
    if not rows:
        return []
    orgs = list({str(r["organization_id"]) for r in rows})
    closed: dict[tuple[str, str], list[datetime]] = {}
    for c in qa(conn, "SELECT organization_id, title, closed_at FROM job_postings WHERE organization_id = ANY(%s::uuid[]) AND closed_at IS NOT NULL "
                      "AND closed_at >= %s", (orgs, now - timedelta(days=REPOST_DAYS * 2))):
        closed.setdefault((str(c["organization_id"]), norm_title(c["title"])), []).append(_when(c["closed_at"]))
    out = []
    for r in rows:
        if not engineering_relevant(r["title"]) or _EVERGREEN.search(r["title"] or "") or _NOT_ENGINEERING.search(r["title"] or ""):
            continue
        if location_tier(r["location"]) == "other":
            continue
        start = min(d for d in (_when(r["posted_at"]), _when(r["first_seen_at"])) if d is not None)
        days_open = (now - start).days
        seen = _when(r["first_seen_at"])
        earlier = [d for d in closed.get((str(r["organization_id"]), norm_title(r["title"])), []) if d <= seen and d >= seen - timedelta(days=REPOST_DAYS)]
        reposted = bool(earlier)
        if OPEN_DAYS <= days_open <= EVERGREEN_DAYS or reposted:
            out.append({**r, "days_open": days_open, "reposted": reposted, "previous_closed_at": max(earlier) if earlier else None})
        if len(out) >= limit:
            break
    return out


def emit_hard_to_fill(conn: Conn, now: datetime | None = None, limit: int = 200) -> dict[str, int]:
    """The daily lane: one event per qualifying ad, then the normal path (verification, signal rules, programmes). Idempotent."""
    from ..ingest.process import finish_event
    now = now or datetime.now(timezone.utc)
    found = find(conn, now, limit)
    events = signals = 0
    for j in found:
        why = (f"posted again after an earlier ad for the same role closed on {j['previous_closed_at']:%d %b %Y}" if j["reposted"]
               else f"still open after {j['days_open']} days")
        why_pl = (f"ogłoszenie opublikowane ponownie po zamknięciu wcześniejszego ({j['previous_closed_at']:%d.%m.%Y})" if j["reposted"]
                  else f"ogłoszenie otwarte od {j['days_open']} dni")
        name = j["employer_name"] or j["board"]
        attrs = {"provider": j["provider"], "board": j["board"], "job_id": j["job_id"], "title": j["title"], "team": j["team"], "location": j["location"],
                 **market_attrs(j["location"]),
                 "employment_type": j["employment_type"], "tech_keywords": list(j["tech_keywords"] or []), "job_url": j["url"], "open_status": "open",
                 "days_open": j["days_open"], "reposted": j["reposted"],
                 "previous_closed_at": j["previous_closed_at"].isoformat() if j["previous_closed_at"] else None,
                 "posted_at": j["posted_at"].isoformat() if j["posted_at"] else None, "first_seen_at": j["first_seen_at"].isoformat(),
                 "last_seen_at": j["last_seen_at"].isoformat(), "source_tier": "S2", "agency_eligibility": "unknown",
                 # its own fit reason and Polish summary, so the AI fit job never spends on it (as with calendar deadlines)
                 "fit": {"level": "possible", "service": "team_extension", "basis": "hiring",
                         "reason": f"They have not filled this engineering role ({why}). An engineer from us could start while they keep looking."},
                 "summary_pl": f"{name}: {j['title']}, {why_pl}.", "summary_pl_checked": True}
        claim = add_claim(conn, subject=name, predicate="advertises_role",
                          obj={"title": j["title"], "url": j["url"], "days_open": j["days_open"], "reposted": j["reposted"]}, doc_id=None, anchor=j["title"])
        seen = _when(j["last_seen_at"])
        became = min(became_hard_to_fill(j["posted_at"], j["first_seen_at"], j["reposted"]), seen)      # type: ignore[type-var]
        eid, created = store_event(conn, event_type=EVENT_TYPE, subject_name=j["employer_name"], subject_org_id=str(j["organization_id"]),
                                   summary=f"{name}: {j['title']}, {why}.", attrs=attrs,
                                   key_parts=(j["provider"], j["board"], j["job_id"], EVENT_TYPE), event_at=became, pub_at=seen, claim_ids=[claim],
                                   document_ids=[], origin_group=f"official:{j['provider']}:{j['board']}:{j['job_id']}")
        if created:
            events += 1
            signals += len(finish_event(conn, eid, now=now)["signals"])
    return {"hard_to_fill_events": events, "hard_to_fill_signals": signals, "hard_to_fill_more": int(len(found) >= limit)}


def stamp_job_market(conn: Conn, limit: int = 5000) -> tuple[int, list[str]]:
    """Job events (new ads and hard-to-fill roles) whose ``job_market`` is missing, or was worked out by an older version of the place lists
    (``jobs_market.PLACES_VERSION``), get it from their location again, so the job rules judge them by today's lists
    (``ri.signals.persist.recheck_active``) and count them in clusters. Returns how many were stamped, and the ids of events that had a
    market and now have another: their live signals are judged again. Only events stamped by an older version are read, so after the
    first run this reads nothing. Events from news articles carry no location and read 'unknown', which no rule leaves out."""
    n, moved = 0, []
    for e in qa(conn, "SELECT id, attrs->>'location' AS location, attrs->>'job_market' AS market FROM events WHERE event_type = ANY(%s) "
                      "AND coalesce(attrs->>'job_market_v', '') <> %s ORDER BY first_observed_at DESC LIMIT %s", (list(JOB_EVENT_TYPES), PLACES_VERSION, limit)):
        stamp = market_attrs(e["location"])
        conn.execute("UPDATE events SET attrs = attrs || %s WHERE id=%s", (jb(stamp), e["id"]))
        if e["market"] is not None and e["market"] != stamp["job_market"]:
            moved.append(str(e["id"]))
        n += 1
    return n, moved
