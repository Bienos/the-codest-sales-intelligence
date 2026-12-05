"""Deterministic event emission for structured sources: procurement notices, job postings and officer appointments (spec 02 §7)."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from ..db import Conn, q1
from .classify import engineering_relevant, services_relevant
from .store import add_claim, store_event
from ..sources.jobs_market import location_tier

_EVENT_FOR_STATUS = {"open": "procurement_published", "amended": "procurement_amended", "awarded": "procurement_awarded"}


def emit_procurement_events(conn: Conn, notice_id: str, change: str, *, replay: bool = False) -> str | None:
    n = q1(conn, "SELECT id, source_id, notice_id, buyer_name, buyer_org_id, title, scope, service_codes, country, status, deadline_at, deadline_tz, "
                 "official_url, document_id, published_at, amended_at, last_status_check_at FROM procurement_notices WHERE id=%s", (notice_id,))
    if not n:
        return None
    status = n["status"]
    etype = _EVENT_FOR_STATUS.get(status)
    if status in {"expired", "cancelled", "planning", "unknown"}:
        etype = "procurement_published" if status in {"expired", "planning"} else "negative_cancellation"
    if etype is None:
        return None
    if change.startswith("amended") and status in {"open", "amended"}:
        etype, status = "procurement_amended", "amended"      # a changed deadline/scope is an amendment of the SAME notice
    relevant = services_relevant(n["title"], n["scope"], list(n["service_codes"] or []))
    doc = str(n["document_id"]) if n["document_id"] else None
    claim_ids = [
        add_claim(conn, subject=n["buyer_name"] or n["notice_id"], predicate="has_official_notice",
                  obj={"notice_id": n["notice_id"], "title": n["title"], "status": status,
                       "submission_deadline": n["deadline_at"].isoformat() if n["deadline_at"] else None, "deadline_tz": n["deadline_tz"],
                       "service_codes": list(n["service_codes"] or []), "official_url": n["official_url"]},
                  doc_id=doc, anchor=f"{n['notice_id']}: {n['title']}", kind="structured")]
    attrs: dict[str, Any] = {
        "notice_id": n["notice_id"], "notice_status": status, "buyer_entity": n["buyer_name"], "scope": n["title"],
        "authoritative_url": n["official_url"], "submission_deadline": n["deadline_at"].isoformat() if n["deadline_at"] else None,
        "deadline_tz": n["deadline_tz"], "relevant_services": relevant, "service_codes": list(n["service_codes"] or []),
        "country": n["country"], "source_tier": "S1", "last_status_check": n["last_status_check_at"].isoformat() if n["last_status_check_at"] else None}
    # amendment events are keyed on the new deadline/status so a re-delivered identical amendment never duplicates
    key = (n["notice_id"], etype, n["deadline_at"].isoformat() if n["deadline_at"] else "", status)
    lifecycle = "expired" if status in {"expired", "awarded", "cancelled"} and etype != "procurement_awarded" else "active"
    eid, created = store_event(conn, event_type=etype, subject_name=n["buyer_name"], subject_org_id=str(n["buyer_org_id"]) if n["buyer_org_id"] else None,
                               summary=f"{n['buyer_name'] or 'Buyer'}: {n['title']} ({status})", attrs=attrs, key_parts=key,
                               event_at=n["amended_at"] or n["published_at"], pub_at=n["published_at"], claim_ids=claim_ids,
                               document_ids=[doc] if doc else [], origin_group=f"official:{n['source_id']}:{n['notice_id']}",
                               replay=replay, lifecycle=lifecycle)
    return eid if created else None


_BANKISH = re.compile(r"\b(bank|banken|sparbank|sparkasse|volksbank|raiffeisen|banco|banque|bankas|pankki|sparebank)\b", re.I)
_FINTECHISH = re.compile(r"\b(pay|payments?|fintech|betal\w*|finans\w*|financial|kredit|capital|insur\w*|försäkring\w*|forsikring|versicherung\w*)\b", re.I)


def employer_role(name: str | None) -> str | None:
    """A hint from the employer's NAME only (never from the advert), used so a financial employer can be offered as a candidate account. Unknown stays unknown."""
    n = name or ""
    if _BANKISH.search(n):
        return "bank"
    if _FINTECHISH.search(n):
        return "fintech"
    return None


def emit_job_event(conn: Conn, job_row_id: str, change: str, *, now: datetime | None = None, replay: bool = False) -> str | None:
    j = q1(conn, "SELECT * FROM job_postings WHERE id=%s", (job_row_id,))
    if not j:
        return None
    now = now or datetime.now(timezone.utc)
    if change == "closed":
        etype = "job_closed"
    elif not engineering_relevant(j["title"]):
        return None
    elif change in {"new", "reopened"}:
        etype = "contractor_job_opened" if j["employment_type"] in {"contract", "interim", "freelance"} else "engineering_job_opened"
    else:
        return None
    age = (now - j["posted_at"]).days if j["posted_at"] else None
    attrs = {"provider": j["provider"], "board": j["board"], "job_id": j["job_id"], "title": j["title"], "team": j["team"], "location": j["location"],
             "job_market": location_tier(j["location"]),       # the job rules leave out roles based only outside our markets ('other')
             "employment_type": j["employment_type"], "tech_keywords": list(j["tech_keywords"] or []), "posting_age_days": age,
             "job_url": j["url"], "open_status": j["open_status"], "source_tier": "S2", "agency_eligibility": "unknown"}   # role != supplier eligibility
    role = employer_role(j["employer_name"])
    if role:
        attrs["role_of_subject"] = role
    claim = add_claim(conn, subject=j["employer_name"] or j["board"], predicate="advertises_role",
                      obj={"title": j["title"], "employment_type": j["employment_type"], "url": j["url"]}, doc_id=None, anchor=j["title"])
    eid, created = store_event(conn, event_type=etype, subject_name=j["employer_name"], subject_org_id=str(j["organization_id"]) if j["organization_id"] else None,
                               summary=f"{j['employer_name'] or j['board']}: {j['title']} ({j['employment_type']})", attrs=attrs,
                               key_parts=(j["provider"], j["board"], j["job_id"], etype), event_at=j["posted_at"] if etype != "job_closed" else j["closed_at"],
                               pub_at=j["posted_at"], claim_ids=[claim], document_ids=[], origin_group=f"official:{j['provider']}:{j['board']}:{j['job_id']}",
                               replay=replay)
    return eid if created else None


def emit_officer_event(conn: Conn, document_id: str, *, replay: bool = False) -> str | None:
    """A new technology leader filed at Companies House (``sources/companies_house.py``) becomes a ``technology_leader_appointed`` event of
    tier S1 with the fields MAN-01 reads: ``leader_role`` in the rule's own words and ``leader_start_date`` (the appointment date). The exact
    title, the person's name as filed and the company number stay beside them. One event per appointment, ever (keyed on the officer and date)."""
    d = q1(conn, "SELECT id, canonical_url, raw_meta FROM source_documents WHERE id=%s", (document_id,))
    o = ((d or {}).get("raw_meta") or {}).get("officer")
    if not o or not o.get("leader_role") or not o.get("appointed_on"):
        return None
    start = datetime.fromisoformat(o["appointed_on"]).replace(tzinfo=timezone.utc)
    company, page = o.get("account_name") or o["company_name"], d["canonical_url"]  # type: ignore[index]
    when, when_pl = f"{start:%d %b %Y}", f"{start:%d.%m.%Y}"
    attrs = {"leader_role": o["leader_role"], "leader_start_date": o["appointed_on"], "leader_title": o["occupation"], "leader_name": o["name"],
             "officer_role": o.get("officer_role"), "officer_id": o.get("officer_id"), "company_number": o["company_number"],
             "registered_name": o["company_name"], "registry": "companies_house", "authoritative_url": page, "source_tier": "S1",
             # its own fit reason and Polish summary, so the AI fit job never spends on it (as with hard-to-fill roles)
             "fit": {"level": "possible", "service": "team_extension", "basis": "new_leader",
                     "reason": "A new technology leader was registered at Companies House. New leaders often review plans and suppliers in their first "
                               "months; the filing does not say what they plan."},
             "summary_pl": f"{company}: {o['name']} powołany(-a) na stanowisko {o['occupation']} (wpis w Companies House z {when_pl}).",
             "summary_pl_checked": True}
    claim = add_claim(conn, subject=o["company_name"], predicate="appointed_officer",
                      obj={"name": o["name"], "occupation": o["occupation"], "officer_role": o.get("officer_role"), "appointed_on": o["appointed_on"],
                           "company_number": o["company_number"], "official_url": page},
                      doc_id=str(d["id"]), anchor=f"{o['name']}, {o['occupation']}, appointed on {when}", kind="structured")  # type: ignore[index]
    eid, created = store_event(conn, event_type="technology_leader_appointed", subject_name=company, subject_org_id=o.get("organization_id"),
                               summary=f"{company}: {o['name']} appointed as {o['occupation']} on {when} (Companies House).", attrs=attrs,
                               key_parts=("companies_house", o["company_number"], o.get("officer_id") or o["name"], o["appointed_on"]),
                               event_at=start, pub_at=start, claim_ids=[claim], document_ids=[str(d["id"])],  # type: ignore[index]
                               origin_group=f"official:companies_house:{o['company_number']}:{o.get('officer_id')}", replay=replay)
    return eid if created else None


def backfill_procurement_events(conn: Conn, limit: int = 300) -> int:
    """Notices stored by a run that stopped before its events were made (rate limit, outage): make them now. Idempotent: events are keyed on the notice.
    events.notice_id is attrs->>'notice_id' stored (migration 0099): the anti-join is answered from its index without reading each event."""
    from ..ingest.process import finish_event
    n = 0
    for r in conn.execute("SELECT n.id FROM procurement_notices n WHERE n.status IN ('open','amended','awarded') AND NOT EXISTS "
                          "(SELECT 1 FROM events e WHERE e.notice_id = n.notice_id) ORDER BY n.published_at DESC NULLS LAST LIMIT %s", (limit,)).fetchall():
        eid = emit_procurement_events(conn, str(r["id"]), "new")
        if eid:
            finish_event(conn, eid)
            n += 1
    return n


RELEVANCE_V = "v4"


def recheck_procurement_relevance(conn: Conn, limit: int = 2000) -> dict[str, int]:
    """Tender events judged under the older, looser software test are judged again once. Those that are really goods or a product licence lose their tender signal."""
    checked = dropped = 0
    rows = conn.execute("SELECT id, attrs FROM events WHERE (event_type LIKE 'procurement%%' OR event_type = 'negative_cancellation') AND attrs ? 'notice_id' "
                        "AND coalesce(attrs->>'relevance_v', '') <> %s LIMIT %s", (RELEVANCE_V, limit)).fetchall()
    for r in rows:
        a = r["attrs"] or {}
        rel = services_relevant(a.get("scope"), None, list(a.get("service_codes") or []))
        conn.execute("UPDATE events SET attrs = attrs || jsonb_build_object('relevant_services', %s::boolean, 'relevance_v', %s::text) WHERE id=%s", (rel, RELEVANCE_V, r["id"]))
        checked += 1
        if not rel and a.get("relevant_services"):
            dropped += conn.execute("UPDATE signals SET status='superseded' WHERE event_id=%s AND rule_id IN ('SRC-01','SRC-06') AND status='active'", (r["id"],)).rowcount
    return {"tenders_rechecked": checked, "tender_signals_dropped": dropped}
