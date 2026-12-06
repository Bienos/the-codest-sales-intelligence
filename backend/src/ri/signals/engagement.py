"""Engagement signals from data we already hold (build 10 of docs/plans/playbooks-into-the-platform-2026-12-05.md; AI 6, GP 14).

Three rules of the original tracker ("They already know us") could never fire because nothing produced their events. This makes one
``first_party_engagement`` event per engagement and lets the rules judge it:

  * REL-07, "they asked us": a Pipedrive deal entering a stage that means someone wrote to us (by default "Webform MQL"; the stage names
    are a setting, RI_ASKED_US_STAGES). Read from the stage log (``deal_stage_transitions``) and, for a deal the log has not seen move,
    from the deal itself. Window 7 days, as the tracker says.
  * REL-02, "replied or engaged": a reply to our lemlist campaigns labelled interested (by the reply sorter or a person), or lemlist's own
    interested flag when nobody labelled the reply otherwise. Replies and human actions only: opens and clicks never count (security
    scanners fake them). Window 14 days.
  * REL-01, "downloaded or attended": a Pipedrive deal whose lead source is one of the values in RI_DOWNLOAD_LEAD_SOURCES (for example the
    AI Banking Report form). Where those leads land is still an open question (plan, section 8, question 4), so it is off until the
    values are set. Window 30 days.

Only people and companies we already hold are read; there is no person-level website tracking. Erased people are never looked at. A person
who asked not to be contacted still gets the event (it is a fact), and the rules exclude it (``contact_suppressed``); REL-01 also excludes
an intern or student title. One event per engagement (the deal and stage, or the person and reply), so a re-run adds nothing. The lane
``engagement_signals`` runs it hourly."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any

from ..db import Conn, q1, qa
from .moves import NO_INFLUENCE

EVENT_TYPE = "first_party_engagement"
WINDOW = {"asked_us": 7, "replied_interested": 14, "downloaded": 30}           # days, the tracker's own windows
RULE = {"asked_us": "REL-07", "replied_interested": "REL-02", "downloaded": "REL-01"}
DEFAULT_STAGES = ("Webform MQL",)
INTERESTED = ("interested", "emailsInterested", "linkedinInterested", "manualInterested", "apiInterested", "meetingBooked")
REPLIED = ("emailsReplied", "linkedinReplied")
TAKES_AWAY = ("no", "wrong_person", "out_of_office", "not_now", "unsure")    # a label on the person's reply that is not "interested"
LIMIT = 200


def _list(env: str, default: tuple[str, ...] = ()) -> tuple[str, ...]:
    raw = os.environ.get(env)
    if raw is None:
        return default
    return tuple(x.strip() for x in raw.split(",") if x.strip())


def asked_us_stages() -> tuple[str, ...]:
    return _list("RI_ASKED_US_STAGES", DEFAULT_STAGES)


def download_sources() -> tuple[str, ...]:
    return _list("RI_DOWNLOAD_LEAD_SOURCES")


_PERSON_ORG = """LEFT JOIN crm_persons cp ON cp.crm_id = d.person_crm_id
        LEFT JOIN people pe ON pe.id = cp.person_id AND pe.erased_at IS NULL
        LEFT JOIN LATERAL (SELECT e.title FROM employment e WHERE e.person_id = pe.id ORDER BY (e.valid_to IS NULL) DESC, e.observed_at DESC NULLS LAST LIMIT 1) emp ON true"""


def asked_us(conn: Conn, now: datetime, stages: tuple[str, ...]) -> list[dict[str, Any]]:
    """Deals that entered one of `stages` in the window: from the stage log, else from the deal (added in that stage, or moved into it)."""
    if not stages:
        return []
    since = now - timedelta(days=WINDOW["asked_us"])
    names = [s.strip().lower() for s in stages]
    return qa(conn, f"""
        SELECT DISTINCT ON (d.crm_id) d.crm_id AS deal_id, d.title AS deal_title, d.owner_id, x.stage_name, x.at, co.organization_id AS org_id,
               pe.id AS person_id, pe.full_name, coalesce(pe.suppressed, false) AS suppressed, emp.title, d.lead_source_raw
        FROM (SELECT t.crm_deal_id, s.name AS stage_name, t.at FROM deal_stage_transitions t JOIN crm_stages s ON s.crm_id = t.to_stage_id
              WHERE lower(btrim(s.name)) = ANY(%(names)s) AND t.at > %(since)s AND t.at <= %(now)s
              UNION ALL
              SELECT d2.crm_id, d2.stage_name, coalesce(d2.stage_change_time, d2.add_time) FROM crm_deals d2
              WHERE lower(btrim(d2.stage_name)) = ANY(%(names)s) AND coalesce(d2.stage_change_time, d2.add_time) > %(since)s
                AND coalesce(d2.stage_change_time, d2.add_time) <= %(now)s) x
        JOIN crm_deals d ON d.crm_id = x.crm_deal_id
        JOIN crm_organizations co ON co.crm_id = d.crm_org_id AND co.organization_id IS NOT NULL
        {_PERSON_ORG}
        ORDER BY d.crm_id, x.at LIMIT %(limit)s""", {"names": names, "since": since, "now": now, "limit": LIMIT})      # noqa: S608 - fixed fragments


def downloaded(conn: Conn, now: datetime, sources: tuple[str, ...]) -> list[dict[str, Any]]:
    """Deals whose lead source is one of `sources` (a report download, a webinar, a site form), added in the window. Off when none is set."""
    if not sources:
        return []
    since = now - timedelta(days=WINDOW["downloaded"])
    return qa(conn, f"""
        SELECT d.crm_id AS deal_id, d.title AS deal_title, d.owner_id, d.stage_name, d.add_time AS at, co.organization_id AS org_id,
               pe.id AS person_id, pe.full_name, coalesce(pe.suppressed, false) AS suppressed, emp.title, d.lead_source_raw
        FROM crm_deals d JOIN crm_organizations co ON co.crm_id = d.crm_org_id AND co.organization_id IS NOT NULL
        {_PERSON_ORG}
        WHERE lower(btrim(d.lead_source_raw)) = ANY(%(src)s) AND d.add_time > %(since)s AND d.add_time <= %(now)s
        ORDER BY d.add_time DESC LIMIT %(limit)s""", {"src": [s.strip().lower() for s in sources], "since": since, "now": now, "limit": LIMIT})   # noqa: S608


def replied_interested(conn: Conn, now: datetime) -> list[dict[str, Any]]:
    """Interested replies in the window, the first one per person and company: a reply labelled interested, or lemlist's interested flag
    when no label on that person's replies says otherwise."""
    since = now - timedelta(days=WINDOW["replied_interested"])
    return qa(conn, """
        SELECT DISTINCT ON (pe.id, emp.organization_id) a.id AS activity_id, a.happened_at AS at, a.campaign_name, a.type,
               pe.id AS person_id, pe.full_name, pe.suppressed, emp.title, emp.organization_id AS org_id, rl.source AS label_source
        FROM lemlist_activities a
        JOIN people pe ON pe.id = a.person_id AND pe.erased_at IS NULL
        JOIN LATERAL (SELECT e.organization_id, e.title FROM employment e WHERE e.person_id = pe.id
                      ORDER BY (e.valid_to IS NULL) DESC, e.observed_at DESC NULLS LAST LIMIT 1) emp ON true
        LEFT JOIN reply_labels rl ON rl.activity_id = a.id
        WHERE a.happened_at > %(since)s AND a.happened_at <= %(now)s
          AND ((a.type = ANY(%(replied)s) AND rl.label = 'interested')
               OR (a.type = ANY(%(flag)s) AND NOT EXISTS (
                    SELECT 1 FROM reply_labels r2 JOIN lemlist_activities a2 ON a2.id = r2.activity_id
                    WHERE a2.person_id = pe.id AND a2.happened_at > %(since)s AND r2.label = ANY(%(away)s))))
        ORDER BY pe.id, emp.organization_id, a.happened_at
        LIMIT %(limit)s""", {"since": since, "now": now, "replied": list(REPLIED), "flag": list(INTERESTED), "away": list(TAKES_AWAY), "limit": LIMIT})


def _summary(kind: str, r: dict[str, Any], org_name: str | None) -> str:
    who = r.get("full_name") or "Someone"
    if kind == "asked_us":
        return f"{who} at {org_name} wrote to us: the deal \"{r['deal_title']}\" entered {str(r['stage_name']).strip()} in Pipedrive."[:600]
    if kind == "downloaded":
        return f"{who} at {org_name} came in through {r['lead_source_raw']} (Pipedrive deal \"{r['deal_title']}\")."[:600]
    where = f" to {r['campaign_name']}" if r.get("campaign_name") else ""
    return f"{who} at {org_name} replied with interest{where}."[:600]


def emit_engagement(conn: Conn, now: datetime | None = None, *, stages: tuple[str, ...] | None = None,
                    sources: tuple[str, ...] | None = None) -> dict[str, int]:
    """Record one first_party_engagement event per engagement and judge it by the rules (REL-07, REL-02, REL-01)."""
    from ..events.store import add_claim, sha, store_event
    from ..ingest.process import finish_event
    now = now or datetime.now(timezone.utc)
    stages = asked_us_stages() if stages is None else stages
    sources = download_sources() if sources is None else sources
    out = {"seen": 0, "recorded": 0, "signals": 0}
    found = [("asked_us", r) for r in asked_us(conn, now, stages)] + [("downloaded", r) for r in downloaded(conn, now, sources)] + \
            [("replied_interested", r) for r in replied_interested(conn, now)]
    for kind, r in found:
        out["seen"] += 1
        org = str(r["org_id"])
        pid = str(r["person_id"]) if r.get("person_id") else None
        ref = str(r["deal_id"]) if kind != "replied_interested" else str(r["activity_id"])
        if q1(conn, "SELECT 1 FROM events WHERE event_key=%s", (sha("evt", EVENT_TYPE, org, kind, ref, org),)):
            continue                                        # recorded on an earlier run
        if kind == "replied_interested" and q1(conn, """SELECT 1 FROM events WHERE event_type=%s AND subject_org_id=%s AND attrs->>'engagement'=%s
                                                       AND attrs->>'person_id'=%s AND event_at > %s""",
                                              (EVENT_TYPE, org, kind, pid, now - timedelta(days=WINDOW[kind]))):
            continue                                        # one interested reply per person and company while the signal lasts
        name = (q1(conn, "SELECT display_name FROM organizations WHERE id=%s", (org,)) or {}).get("display_name")
        summary = _summary(kind, r, name)
        title = (r.get("title") or "").strip() or None
        attrs = {"engagement": kind, "person_id": pid, "contact_suppressed": bool(r.get("suppressed")),
                 "person_no_influence": bool(title and NO_INFLUENCE.search(title)), "person_title": title, "source_tier": "internal",
                 **({"deal_id": int(r["deal_id"]), "deal_title": r["deal_title"], "deal_owner_id": r["owner_id"], "stage": r["stage_name"],
                     "lead_source": r["lead_source_raw"]} if kind != "replied_interested" else
                    {"activity_id": r["activity_id"], "campaign_name": r["campaign_name"], "lemlist_type": r["type"],
                     "labelled_by": r["label_source"] or "lemlist"})}
        claim = add_claim(conn, subject=name or org, predicate="engaged_with_us", obj={"engagement": kind, "ref": ref, "person_id": pid},
                          doc_id=None, anchor=summary, valid_from=r["at"])
        eid, created = store_event(conn, event_type=EVENT_TYPE, subject_name=name, subject_org_id=org, summary=summary, attrs=attrs,
                                   key_parts=(kind, ref, org), event_at=r["at"], pub_at=r["at"], claim_ids=[claim], document_ids=[],
                                   origin_group=f"engagement:{kind}:{ref}")
        if not created:
            continue
        out["recorded"] += 1
        out["signals"] += len(finish_event(conn, eid, now=now)["signals"])
    return out
