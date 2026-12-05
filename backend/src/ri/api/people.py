"""People database API: every contact from the sheets, Apollo, Pipedrive and Lemlist in one list, with the company's current buying signal,
who owns the account, and what has happened in outreach. Row scope follows the account; email addresses are never returned."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from pydantic import BaseModel, Field

from ..access import Principal, org_scope_sql
from ..audit import audit
from ..db import q1, qa
from ..jobs.queue import enqueue
from ..market import region_for
from ..outbound import email_rules
from ..lemlist_campaigns import attach as attach_lemlist, membership_statuses
from ..people import SYSTEM_LABEL, current_person_sql, email_state, engagement
from ..signals.seller import leading_signals
from .auth import require
from .profiles import LIST_KEYS, committee_fields, title_seniority
from .search import all_like, tokens
from .today import _fits as best_fits

ENGAGEMENT_LABEL = {"unsubscribed": "Unsubscribed", "bounced": "Bounced", "interested": "Interested", "replied": "Replied", "not_interested": "Not interested",
                    "clicked": "Clicked", "opened": "Opened", "sent": "Emailed", "pushed": "In a campaign", None: "Not contacted"}


# The person's current employment, as every list row reads it (the same row for the light read and the page read).
_CURRENT_JOB = "JOIN LATERAL (SELECT * FROM employment e WHERE e.person_id=pe.id ORDER BY (e.valid_to IS NULL) DESC, e.observed_at DESC NULLS LAST LIMIT 1) e ON TRUE"
_CRM_ORG = ("LEFT JOIN LATERAL (SELECT c.owner_id, c.open_deals_count FROM crm_organizations c WHERE c.organization_id=o.id AND c.link_status='linked' "
            "ORDER BY c.owner_id IS NULL, c.open_deals_count DESC NULLS LAST, c.synced_at DESC NULLS LAST LIMIT 1) c ON TRUE")


def people_rows(conn, p: Principal, q: str = "", *, light: bool = False) -> list[dict[str, Any]]:
    """Every person the caller may see who matches `q`, as list items. With `light=True` the items carry only what the filters, the sort and
    the counts use (about a third of each row); `hydrate_people` then fills in the rest for the one page that is shown. The list has
    thousands of people and shows fifty, so this keeps most of each row in the database."""
    where, params = org_scope_sql(p, "o.id")
    terms = tokens(q)
    match, margs = all_like("concat_ws(' ', pe.full_name, e.title, o.display_name, o.canonical_domain)", terms) if terms else ("TRUE", [])
    rows = qa(conn, f"""
        SELECT pe.id, pe.full_name, coalesce(pe.work_email, '') <> '' AS has_email, pe.email_verification_status, pe.suppressed,
               e.source_link_id IS NOT NULL AS from_sheets,
               o.id AS org_id, o.display_name AS org_name, o.country_code, s.score,
               c.owner_id AS crm_owner_id,
               (SELECT array_agg(DISTINCT ps.system) FROM person_sources ps WHERE ps.person_id=pe.id) AS systems,
               EXISTS (SELECT 1 FROM contact_candidates cc WHERE cc.person_id=pe.id) AS from_apollo,
               EXISTS (SELECT 1 FROM crm_persons cp WHERE cp.person_id=pe.id) AS in_pipedrive,
               (SELECT cp.owner_id FROM crm_persons cp WHERE cp.person_id=pe.id LIMIT 1) AS crm_person_owner,
               (SELECT array_agg(oe.status) FROM outbound_enrolments oe WHERE oe.person_id=pe.id) AS enrol_statuses,
               (SELECT array_agg(DISTINCT la.type) FROM lemlist_activities la WHERE la.person_id=pe.id) AS activity_types,
               (SELECT max(la.happened_at) FROM lemlist_activities la WHERE la.person_id=pe.id) AS last_activity_at,
               (SELECT jsonb_agg(jsonb_build_object('s', l.state, 'st', l.status, 'p', l.is_paused, 'cs', l.campaign_status))
                  FROM lemlist_campaign_leads l WHERE l.person_id=pe.id AND l.removed_at IS NULL) AS lemlist_rows
        FROM people pe
        {_CURRENT_JOB}
        JOIN organizations o ON o.id=e.organization_id
        LEFT JOIN account_scores s ON s.organization_id=o.id
        {_CRM_ORG}
        WHERE pe.erased_at IS NULL AND {current_person_sql("pe")} AND ({where}) AND ({match})""", [*params, *margs])        # noqa: S608
    from ..people import ACTIVITY_STATUS
    out = []
    for r in rows:
        systems = set(r["systems"] or [])
        systems |= {"sheets"} if r["from_sheets"] else set()
        systems |= {"apollo"} if r["from_apollo"] else set()
        systems |= {"pipedrive"} if r["in_pipedrive"] else set()
        if r["enrol_statuses"] or r["activity_types"] or r["lemlist_rows"]:
            systems.add("lemlist")
        eng = engagement([*(r["enrol_statuses"] or []), *(ACTIVITY_STATUS.get(t) for t in (r["activity_types"] or [])), *membership_statuses(r["lemlist_rows"])])
        owner = r["crm_owner_id"] or r["crm_person_owner"]
        out.append({"id": str(r["id"]), "name": r["full_name"], "title": None, "lane": None, "role_verified": False,
                    "email": email_state("x" if r["has_email"] else None, r["email_verification_status"]), "has_linkedin": False, "photo_url": None,
                    "suppressed": bool(r["suppressed"]), "suppression_reason": None,
                    "company": {"id": str(r["org_id"]), "name": r["org_name"], "country": r["country_code"], "region": region_for(r["country_code"]), "segment": None, "logo_url": None,
                                "band": "none", "score": float(r["score"]) if r["score"] is not None else None, "stopped": False},
                    "owner": {"crm_owner_id": owner, "open_deals": 0, "mine": bool(p.pipedrive_user_id and owner == p.pipedrive_user_id)},
                    "sources": sorted(systems, key=list(SYSTEM_LABEL).index), "engagement": eng, "engagement_label": ENGAGEMENT_LABEL.get(eng, eng),
                    "last_activity_at": r["last_activity_at"].isoformat() if r["last_activity_at"] else None, "campaigns": 0,
                    "in_lemlist": bool(r["lemlist_rows"] or r["activity_types"])})
    return out if light else hydrate_people(conn, out)


def hydrate_people(conn, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Fills in what a card shows beyond the filters (role, photo, company details, open deals, campaigns) for these items, in one read."""
    if not items:
        return items
    rows = {str(r["id"]): r for r in qa(conn, f"""
        SELECT pe.id, pe.suppression_reason, pe.linkedin_url IS NOT NULL AS has_linkedin, pe.photo_url,
               e.title, e.buyer_lane, e.verification_status AS role_status,
               o.segment, o.logo_url AS org_logo_url, s.band, s.stopped, c.open_deals_count,
               (SELECT count(*) FROM signal_campaign_members m WHERE m.person_id=pe.id AND m.included) AS campaigns
        FROM people pe
        {_CURRENT_JOB}
        JOIN organizations o ON o.id=e.organization_id
        LEFT JOIN account_scores s ON s.organization_id=o.id
        {_CRM_ORG}
        WHERE pe.id = ANY(%s::uuid[])""", ([i["id"] for i in items],))}       # noqa: S608
    for i in items:
        r = rows.get(i["id"])
        if not r:
            continue
        i.update({"title": r["title"], "lane": r["buyer_lane"], "role_verified": r["role_status"] == "verified", "has_linkedin": r["has_linkedin"],
                  "photo_url": r["photo_url"], "suppression_reason": r["suppression_reason"] if i["suppressed"] else None, "campaigns": r["campaigns"]})
        i["company"].update({"segment": r["segment"], "logo_url": r["org_logo_url"], "band": r["band"] or "none", "stopped": bool(r["stopped"])})
        i["owner"]["open_deals"] = r["open_deals_count"] or 0
    return items


def _safe_url(value: Any) -> str | None:
    u = str(value or "").strip()
    return u if re.match(r"^https?://[^\s]+$", u, re.I) else None


def page_extras(conn, items: list[dict[str, Any]]) -> None:
    """What the cards in the list need beyond the filters, added to ONE page of people (so it stays cheap whatever the size of the database):
    where each person sits in the buying committee (the same reading as the company and person pages), their LinkedIn address, and the
    company's best-fit service. Anything we cannot work out is simply left out; a card never shows a placeholder for it."""
    if not items:
        return
    ids = [i["id"] for i in items]
    rows = qa(conn, "SELECT id, linkedin_url, committee_role_override FROM people WHERE id = ANY(%s::uuid[])", (ids,))
    pages = {str(r["id"]): r["linkedin_url"] for r in rows}
    by_hand = {str(r["id"]): r["committee_role_override"] for r in rows}
    lead: dict[str, dict[str, str]] = {}
    exa: dict[str, dict[str, Any]] = {}
    for r in qa(conn, "SELECT person_id, system, detail FROM person_sources WHERE person_id = ANY(%s::uuid[]) AND system IN ('sheets','exa') ORDER BY first_seen_at", (ids,)):
        pid, detail = str(r["person_id"]), r["detail"] if isinstance(r["detail"], dict) else {}
        if r["system"] == "sheets":
            lead.setdefault(pid, {}).update({k: str(v).strip() for k, v in detail.items() if k in LIST_KEYS and str(v or "").strip() and str(v).strip() != "Unknown"})
        else:
            exa[pid] = detail
    fits = best_fits(conn, sorted({i["company"]["id"] for i in items}))
    for i in items:
        listed, found = lead.get(i["id"], {}), exa.get(i["id"], {})
        seniority = listed.get("seniority") or found.get("seniority") or title_seniority(i["title"])
        i["seniority"] = seniority
        i.update(committee_fields(i["title"], seniority, listed.get("persona") or found.get("persona"), listed.get("committee_role"), by_hand.get(i["id"])))
        i["linkedin_url"] = _safe_url(pages.get(i["id"]))
        i["fit"] = fits.get(i["company"]["id"])


def _signal_cells(conn, p: Principal, items: list[dict[str, Any]]) -> None:
    """The "Signals" cell of each person on the page (``ri.person_signals``): how many buying signals their company has, how many are
    relevant to them, and the strongest kind. One read of the page's companies, never a reason for the list to fail."""
    from ..person_signals import for_people
    if not items:
        return
    try:
        with conn.transaction():
            found = for_people(conn, p, [i["id"] for i in items])
    except Exception:  # noqa: BLE001  (the cell is a help; the list must still load)
        import logging
        logging.getLogger(__name__).exception("person signals failed; the people list is shown without them")
        return
    for i in items:
        i["signals"] = (found.get(i["id"]) or {}).get("summary")


def _filter(rows, *, source: str, email: str, eng: str, region: str, signal: str, rule: str, owner: str, suppressed: bool, lemlist: str = "") -> list[dict[str, Any]]:
    out = []
    for r in rows:
        if not suppressed and r["suppressed"]:
            continue
        if lemlist == "in" and not r["in_lemlist"] or lemlist == "out" and r["in_lemlist"]:
            continue
        if lemlist == "replied" and r["engagement"] not in ("replied", "interested"):
            continue
        if source and source not in r["sources"]:
            continue
        if email == "any" and r["email"] == "none":            # every address we hold is usable; "any" means "has an email"
            continue
        if email and email != "any" and r["email"] != email:
            continue
        if eng == "not_contacted" and r["engagement"]:
            continue
        if eng and eng != "not_contacted" and r["engagement"] != eng:
            continue
        if region and r["company"]["region"] != region:
            continue
        if signal == "yes" and not r.get("signal"):
            continue
        if signal == "no" and r.get("signal"):
            continue
        if rule and (r.get("signal") or {}).get("rule_id") != rule:
            continue
        if owner == "mine" and not r["owner"]["mine"]:
            continue
        if owner == "unowned" and r["owner"]["crm_owner_id"]:
            continue
        out.append(r)
    return out


class ConsentIn(BaseModel):
    note: str = Field(min_length=3, max_length=500)       # how and when the person agreed, in the seller's words


def register_people(app: FastAPI) -> None:
    def tx(request: Request):
        return request.app.state.db.tx()

    @app.get("/api/people")
    def people(request: Request, q: str = Query("", max_length=120), source: str = Query("", pattern="^(|sheets|apollo|pipedrive|lemlist|manual|exa)$"),
               email: str = Query("", pattern="^(|any|verified|unverified|none)$"),
               engagement_: str = Query("", alias="engagement", pattern="^(|not_contacted|pushed|sent|opened|clicked|replied|interested|not_interested|bounced|unsubscribed)$"),
               region: str = Query("", pattern="^(|uk|dach|nordics|poland|europe|us|other|unknown)$"), signal: str = Query("", pattern="^(|yes|no)$"),
               rule: str = Query("", max_length=8), owner: str = Query("", pattern="^(|mine|unowned)$"), suppressed: bool = False,
               lemlist: str = Query("", pattern="^(|in|out|replied)$"),
               sort: str = Query("signal", pattern="^(signal|name|company|activity)$"), page: int = Query(1, ge=1), size: int = Query(50, ge=10, le=200),
               p: Principal = Depends(require("contacts.read"))):
        with tx(request) as conn:
            # Light rows and each company's signal rule and tier are enough to filter, sort and count the whole list; the people on the page
            # are then read in full, with their company's full signal.
            rows = people_rows(conn, p, q, light=True)
            sig = leading_signals(conn, sorted({r["company"]["id"] for r in rows}), light=True)
            for r in rows:
                s = sig.get(r["company"]["id"])
                r["signal"] = {"rule_id": s["rule_id"], "tier": s["demand_tier"]} if s else None
            filtered = _filter(rows, source=source, email=email, eng=engagement_, region=region, signal=signal, rule=rule, owner=owner, suppressed=suppressed, lemlist=lemlist)
            tier = {"D1": 0, "D2": 1, "D3": 2, "D4": 3}
            keys = {"signal": lambda r: (r["signal"] is None, tier.get((r["signal"] or {}).get("tier"), 9), -(r["company"]["score"] or 0), r["company"]["name"].lower(), r["name"].lower()),
                    "name": lambda r: r["name"].lower(), "company": lambda r: (r["company"]["name"].lower(), r["name"].lower()),
                    "activity": lambda r: (r["last_activity_at"] is None, -(datetime.fromisoformat(r["last_activity_at"]).timestamp() if r["last_activity_at"] else 0))}
            filtered.sort(key=keys[sort])
            total = len(filtered)
            items = hydrate_people(conn, filtered[(page - 1) * size: page * size])
            full = leading_signals(conn, sorted({i["company"]["id"] for i in items if i["signal"]}))
            for i in items:
                s = full.get(i["company"]["id"]) if i["signal"] else None
                i["signal"] = {"rule_id": s["rule_id"], "name": s["label"], "summary": s["summary"], "date": (s["happened_at"] or s["published_at"]), "tier": s["demand_tier"],
                               "source_url": s["source_url"], "source_name": s["source_name"]} if s else None
            page_extras(conn, items)
            _signal_cells(conn, p, items)
            attach_lemlist(conn, items)
            counts = {"total": len(rows), "with_signal": sum(1 for r in rows if r["signal"] and not r["suppressed"]),
                      "verified_email": sum(1 for r in rows if r["email"] == "verified" and not r["suppressed"]),
                      "with_email": sum(1 for r in rows if r["email"] != "none" and not r["suppressed"]),
                      "by_source": {k: sum(1 for r in rows if k in r["sources"]) for k in SYSTEM_LABEL},
                      "engaged": sum(1 for r in rows if r["engagement"] in ("replied", "interested")), "suppressed": sum(1 for r in rows if r["suppressed"]),
                      "in_lemlist": sum(1 for r in rows if r["in_lemlist"] and not r["suppressed"])}
            audit(conn, actor=p.email, operation="pii_read", record_type="people_list", record_id=None, detail={"count": len(items), "q": q[:60]})
            return {"items": items, "total": total, "page": page, "size": size, "counts": counts, "sources": SYSTEM_LABEL, "engagement_labels": {k or "not_contacted": v for k, v in ENGAGEMENT_LABEL.items()}}

    @app.get("/api/people/sync-status")
    def sync_status(request: Request, p: Principal = Depends(require("contacts.read"))):
        s = request.app.state.settings
        with tx(request) as conn:
            st = {f"{r['system']}:{r['entity']}": r["watermark"] for r in qa(conn, "SELECT system, entity, watermark FROM sync_state")}
            last_job = {r["kind"]: {"status": r["status"], "at": r["updated_at"], "error": r["last_error"]} for r in qa(conn,
                        "SELECT DISTINCT ON (kind) kind, status, updated_at, last_error FROM jobs WHERE kind IN ('crm_sync','lemlist_sync') ORDER BY kind, created_at DESC")}
        return {"pipedrive": {"configured": bool(s.pipedrive_api_token and s.pipedrive_domain), "last_change_seen": st.get("pipedrive:persons"), "last_run": last_job.get("crm_sync"),
                              "how": "Set PIPEDRIVE_API_TOKEN and PIPEDRIVE_DOMAIN. Organisations, people and deals sync every hour; people are matched by email."},
                "lemlist": {"configured": bool(s.lemlist_api_key), "last_sync": st.get("lemlist:activities"), "last_run": last_job.get("lemlist_sync"),
                            "how": "Set LEMLIST_API_KEY. Opens, replies, bounces and unsubscribes are read back every hour; bounces and unsubscribes suppress the person everywhere."},
                "apollo": {"configured": bool(s.apollo_api_key), "how": "Set APOLLO_API_KEY. Use Find decision makers on an account; revealing an email needs an approval."},
                "sheets": {"configured": True, "how": "Upload the workbooks in Administration, Imports."},
                "can_sync": p.can("admin.jobs") or p.role == "sales_manager"}

    @app.post("/api/people/sync/{system}")
    def sync_now(system: str, request: Request, p: Principal = Depends(require("contacts.read"))):
        if not (p.can("admin.jobs") or p.role == "sales_manager"):
            raise HTTPException(403, "A manager or an administrator starts a sync.")
        s = request.app.state.settings
        kind = {"pipedrive": "crm_sync", "lemlist": "lemlist_sync"}.get(system)
        if not kind:
            raise HTTPException(404, "unknown system")
        if kind == "crm_sync" and not (s.pipedrive_api_token and s.pipedrive_domain):
            raise HTTPException(409, "Pipedrive is not connected yet. Set PIPEDRIVE_API_TOKEN and PIPEDRIVE_DOMAIN.")
        if kind == "lemlist_sync" and not s.lemlist_api_key:
            raise HTTPException(409, "Lemlist is not connected yet. Set LEMLIST_API_KEY.")
        with tx(request) as conn:
            jid, created = enqueue(conn, kind, {"by": p.email}, idempotency_key=f"{kind}:manual:{datetime.now(timezone.utc):%Y%m%d%H%M}", max_attempts=2)
            audit(conn, actor=p.email, operation=f"{kind}_requested", record_type="job", record_id=jid, detail={})
            return {"job_id": jid, "queued": created}

    @app.get("/api/people/{pid}/signals")
    def person_signals(pid: str, request: Request, days: int = Query(180, ge=30, le=365), p: Principal = Depends(require("contacts.read"))):
        """The buying signals of the person's company, the ones relevant to them first and why (``ri.person_signals``), with what the
        workbooks say about them (committee role, signal alignment). Row scope follows the account: 404 outside it."""
        from ..person_signals import for_people, public_facts
        from .profiles import _visible_person
        with tx(request) as conn:
            v = _visible_person(conn, p, pid)
            pid = str(v["id"])
            found = for_people(conn, p, [pid], days=days).get(pid) or {"facts": {}, "signals": [], "total": 0, "summary": {"count": 0, "relevant": 0, "top": None}}
            f = found["facts"]
            co = q1(conn, "SELECT id::text AS id, display_name AS name FROM organizations WHERE id=%s", (f.get("org_id"),)) if f.get("org_id") else None
            audit(conn, actor=p.email, operation="pii_read", record_type="person", record_id=pid, detail={"view": "signals"})
            return {"person": {"id": pid, "name": f.get("name"), "title": f.get("title")}, "company": co, "lead_list": public_facts(f),
                    "signals": found["signals"], "total": found["total"], "summary": found["summary"], "days": days}

    @app.get("/api/people/{pid}")
    def person(pid: str, request: Request, p: Principal = Depends(require("contacts.read"))):
        with tx(request) as conn:
            where, params = org_scope_sql(p, "e.organization_id")
            r = q1(conn, f"SELECT pe.id FROM people pe JOIN employment e ON e.person_id=pe.id WHERE pe.id::text=%s AND pe.erased_at IS NULL AND ({where}) LIMIT 1", [pid, *params])   # noqa: S608
            if not r:
                raise HTTPException(404, "not found")
            sources = qa(conn, "SELECT system, external_id, first_seen_at, last_seen_at, detail FROM person_sources WHERE person_id=%s ORDER BY first_seen_at", (pid,))
            activity = qa(conn, "SELECT type, campaign_name, happened_at FROM lemlist_activities WHERE person_id=%s ORDER BY happened_at DESC NULLS LAST LIMIT 30", (pid,))
            enrol = qa(conn, "SELECT oe.status, oe.created_at, oe.last_event_at, coalesce(sc.name, 'Account sequence') AS campaign FROM outbound_enrolments oe "
                             "LEFT JOIN signal_campaigns sc ON sc.id=oe.signal_campaign_id WHERE oe.person_id=%s ORDER BY oe.created_at DESC", (pid,))
            audit(conn, actor=p.email, operation="pii_read", record_type="person", record_id=pid, detail={})
            return {"sources": [{**s, "label": SYSTEM_LABEL.get(s["system"], s["system"])} for s in sources], "activity": activity, "enrolments": enrol}

    def _consent_target(conn, p: Principal, pid: str) -> dict[str, Any]:
        """The person and their company's country, when the person is in the caller's scope (404 otherwise, never a hint that they exist)."""
        where, params = org_scope_sql(p, "e.organization_id")
        r = q1(conn, f"""SELECT pe.id, pe.work_email, pe.email_consent_at, pe.email_consent_by, pe.email_consent_note, o.country_code
                         FROM people pe JOIN employment e ON e.person_id=pe.id JOIN organizations o ON o.id=e.organization_id
                         WHERE pe.id::text=%s AND pe.erased_at IS NULL AND ({where}) ORDER BY o.in_master_list DESC LIMIT 1""", [pid, *params])   # noqa: S608
        if not r:
            raise HTTPException(404, "not found")
        return r

    def _rule_view(r: dict[str, Any]) -> dict[str, Any]:
        ok, why = email_rules.check(r["country_code"], r["work_email"], r["email_consent_at"])
        consent = {"at": r["email_consent_at"], "by": r["email_consent_by"], "note": r["email_consent_note"]} if r["email_consent_at"] else None
        return {"rule": email_rules.rule_for(r["country_code"]), "may_email": ok, "reason": why, "consent": consent,
                "generic_address": email_rules.is_generic(r["work_email"]), "personal_address": email_rules.is_personal(r["work_email"])}

    @app.get("/api/people/{pid}/email-rule")
    def email_rule(pid: str, request: Request, p: Principal = Depends(require("contacts.read"))):
        """May we cold email this person: the country rule for their company, and any consent recorded. The address itself is never returned."""
        with tx(request) as conn:
            return _rule_view(_consent_target(conn, p, pid))

    @app.post("/api/people/{pid}/email-consent")
    def record_consent(pid: str, body: ConsentIn, request: Request, p: Principal = Depends(require("draft.create"))):
        with tx(request) as conn:
            _consent_target(conn, p, pid)
            conn.execute("UPDATE people SET email_consent_at=now(), email_consent_by=%s, email_consent_note=%s WHERE id=%s", (p.email, body.note.strip(), pid))
            audit(conn, actor=p.email, operation="email_consent_recorded", record_type="person", record_id=pid, detail={"note": body.note.strip()[:500]})
            return _rule_view(_consent_target(conn, p, pid))

    @app.delete("/api/people/{pid}/email-consent")
    def withdraw_consent(pid: str, request: Request, p: Principal = Depends(require("draft.create"))):
        with tx(request) as conn:
            r = _consent_target(conn, p, pid)
            if r["email_consent_at"]:
                conn.execute("UPDATE people SET email_consent_at=NULL, email_consent_by=%s, email_consent_note=%s WHERE id=%s",
                             (p.email, f"Withdrawn on {datetime.now(timezone.utc):%Y-%m-%d}.", pid))
                audit(conn, actor=p.email, operation="email_consent_withdrawn", record_type="person", record_id=pid, detail={})
            return _rule_view(_consent_target(conn, p, pid))
