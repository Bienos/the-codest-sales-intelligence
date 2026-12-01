"""Who is in which Lemlist campaign, and Lemlist history that arrived before its person.

Two gaps the activity feed (``people.sync_lemlist``) leaves:

* A lead that is in a campaign but has not been emailed yet, or sits in a paused or draft campaign, has no activity, so the app knew
  nothing about it. ``sync_campaign_leads`` reads every non-archived campaign's leads with their state (GET
  /v2/campaigns/{id}/export/leads?state=all&format=json; the body may come back as a JSON array or as CSV, both are read) into
  ``lemlist_campaign_leads``, at most every six hours, and links each lead to a person the way activities are linked.
* An activity that arrived before its person existed was stored with no person and never looked at again. ``relink_lemlist_activities``
  links those rows (and unlinked campaign leads) once the person exists (a sheet import, Pipedrive, a later campaign export), and puts
  the emails on the person's Conversations timeline. Replies then show on Today through the usual person join.

Read-only towards Lemlist: only GET requests. Every step is idempotent and safe to rerun.
"""
from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

from .db import Conn, q1, qa
from .people import ensure_person, is_role_mailbox, name_from_email, org_for_email, person_by_lemlist_ids, record_alias, record_source, resolve_person

REFRESH_EVERY = timedelta(hours=6)
SKIP_CAMPAIGN_STATUSES = {"archived"}
LEMLIST_EMAIL_STATUS = "Unverified (Lemlist)"

# Lemlist lead states (lastState / state) grouped into what a seller needs to know.
_UNSUB = {"emailsUnsubscribed", "unsubscribed"}
_BOUNCED = {"emailsBounced", "emailsFailed", "failed", "bounced"}
_INTERESTED = {"interested", "emailsInterested", "linkedinInterested", "manualInterested", "apiInterested", "aircallInterested", "meetingBooked"}
_NOT_INTERESTED = {"notInterested", "emailsNotInterested", "linkedinNotInterested", "manualNotInterested", "apiNotInterested", "aircallNotInterested"}
_REPLIED = {"emailsReplied", "linkedinReplied", "warmed"}
_CLICKED = {"emailsClicked", "attracted", "linkedinInviteAccepted"}
_OPENED = {"emailsOpened", "hooked", "linkedinOpened"}
_NOT_SENT = {"", "imported", "scanned", "skipped", "reviewed", "review", "enriched"}

# The order a person's several campaigns are summed up in: an answer first, then live sequences, then what has not started.
STATE_ORDER = ["replied", "interested", "not_interested", "bounced", "unsubscribed", "in_sequence", "paused", "not_sent", "campaign_paused",
               "campaign_draft", "done", "campaign_ended"]
ANSWERED = {"replied", "interested", "not_interested"}


def _utc(v: Any) -> datetime | None:
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
    if isinstance(v, str) and v.strip():
        try:
            d = datetime.fromisoformat(v.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    return None


def _bool(v: Any) -> bool:
    return v is True or str(v).strip().lower() in ("true", "1", "yes")


# ------------------------------------------------------------------ reading the export
def parse_export(body: Any) -> list[dict[str, Any]]:
    """The leads of one export, whatever shape it came in: a JSON array, a JSON object wrapping one (``leads``/``data``), or CSV with a
    header row. Rows without an email address are dropped; the address is lower-cased. Unknown columns are ignored."""
    rows: list[Any]
    if isinstance(body, (bytes, bytearray)):
        body = body.decode("utf-8-sig", errors="replace")
    if isinstance(body, list):
        rows = body
    elif isinstance(body, dict):
        rows = next((body[k] for k in ("leads", "data", "items") if isinstance(body.get(k), list)), [])
    elif isinstance(body, str):
        text = body.lstrip("﻿").strip()
        if not text:
            return []
        if text[0] in "[{":
            try:
                return parse_export(json.loads(text))
            except ValueError:
                pass
        rows = list(csv.DictReader(io.StringIO(text)))
    else:
        return []
    out = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        var = r.get("variables") if isinstance(r.get("variables"), dict) else {}
        email = str(r.get("email") or r.get("leadEmail") or var.get("email") or "").strip().lower()
        if "@" not in email:
            continue
        def pick(*keys: str, r: dict[str, Any] = r, var: dict[str, Any] = var) -> str | None:
            return next((str(src[k]).strip() for src in (r, var) for k in keys if src.get(k) not in (None, "")), None)
        out.append({"email": email, "lead_id": pick("_id", "id", "leadId"), "contact_id": pick("contactId"),
                    "state": pick("lastState", "state"), "status": pick("status"), "is_paused": _bool(r.get("isPaused")),
                    "first_name": pick("firstName"), "last_name": pick("lastName"), "job_title": pick("jobTitle"),
                    "company_name": pick("companyName"), "added_at": _utc(r.get("createdAt") or r.get("addedAt"))})
    return out


# ------------------------------------------------------------------ what a membership means
def lead_state(state: str | None, status: str | None, is_paused: bool, campaign_status: str | None, sent: bool = False) -> str:
    """One key for a lead in one campaign: an answer or a stop (whatever the campaign does), else where the campaign or the lead stands."""
    s, st, cs = state or "", (status or "").strip().lower(), (campaign_status or "").strip().lower()
    if s in _UNSUB or st == "unsubscribed":
        return "unsubscribed"
    if s in _BOUNCED:
        return "bounced"
    if s in _INTERESTED or st == "interested":
        return "interested"
    if s in _NOT_INTERESTED or st in ("notinterested", "not_interested"):
        return "not_interested"
    if s in _REPLIED:
        return "replied"
    if cs == "draft":
        return "campaign_draft"
    if cs == "paused":
        return "campaign_paused"
    if cs == "ended":
        return "campaign_ended"
    if is_paused or st == "paused":
        return "paused"
    if s in _NOT_SENT and not sent:
        return "not_sent"
    if st == "done":
        return "done"
    return "in_sequence"


def engagement_status(state: str | None, status: str | None, is_paused: bool, campaign_status: str | None) -> str:
    """The membership as one of ``people.ENGAGEMENT_ORDER``, so it combines with the activity feed: being in a campaign is 'pushed'."""
    key = lead_state(state, status, is_paused, campaign_status)
    if key in ("unsubscribed", "bounced", "interested", "not_interested", "replied"):
        return key
    s = state or ""
    if s in _CLICKED:
        return "clicked"
    if s in _OPENED:
        return "opened"
    if s.startswith(("emails", "linkedin")) or s == "contacted":
        return "sent"
    return "pushed"


def membership_statuses(rows: Iterable[dict[str, Any]] | None) -> list[str]:
    """Engagement statuses of a person's campaign rows as the light list read returns them (jsonb objects with s, st, p, cs)."""
    return [engagement_status(r.get("s"), r.get("st"), bool(r.get("p")), r.get("cs")) for r in rows or [] if isinstance(r, dict)]


# ------------------------------------------------------------------ linking
def _link(conn: Conn, email: str, *, name: str | None, title: str | None, campaign_id: str | None, campaign_name: str | None,
          contact_id: str | None = None, lead_id: str | None = None) -> str | None:
    """The person for an address: the one Lemlist's contact/lead is already linked to (or the address's own person), else created at the one
    account whose domain matches. None when neither works, and for a shared mailbox (info@, noreply@) nobody is created."""
    pid, by_id = resolve_person(conn, email, contact_id, lead_id)
    if pid:
        if by_id:
            record_alias(conn, pid, email)
        if campaign_id:
            record_source(conn, pid, "lemlist", campaign_id, {"campaign": campaign_name} if campaign_name else None)
        return pid
    org_id = org_for_email(conn, email)
    if not org_id or is_role_mailbox(email):
        return None
    return ensure_person(conn, name=name or name_from_email(email), email=email, org_id=org_id, title=title, email_status=LEMLIST_EMAIL_STATUS,
                         system="lemlist", external_id=campaign_id or "", detail={"campaign": campaign_name} if campaign_name else None)


def _suppress(conn: Conn, pid: str, kind: str) -> None:
    conn.execute("UPDATE people SET suppressed=true, suppression_reason=coalesce(suppression_reason, %s) WHERE id=%s",
                 ("unsubscribed in Lemlist" if kind == "unsubscribed" else "email bounced in Lemlist", pid))


def relink_lemlist_activities(conn: Conn, *, limit: int = 2000, timeline: bool = True) -> dict[str, int]:
    """Link Lemlist activities (and campaign leads) stored without a person, now that the person may exist: first every row whose address
    is a person's work email, then, address by address, the ones whose domain names exactly one account (the person is created there,
    as the activity sync would have). Bounces and unsubscribes suppress the person, as they do when they arrive. The newly linked emails
    go on the Conversations timeline. Commits; cheap when nothing is unlinked (a partial index holds only the unlinked rows)."""
    out = {"activities": 0, "campaign_leads": 0, "by_domain": 0, "by_id": 0, "timeline": 0}
    linked = qa(conn, """
        WITH m AS (
          SELECT la.id, p.id AS pid FROM lemlist_activities la
          JOIN LATERAL (SELECT id FROM people WHERE work_email IS NOT NULL AND lower(work_email) = lower(la.email) AND erased_at IS NULL
                        ORDER BY created_at LIMIT 1) p ON TRUE
          WHERE la.person_id IS NULL LIMIT %s)
        UPDATE lemlist_activities la SET person_id = m.pid FROM m WHERE la.id = m.id
        RETURNING la.id, la.type, la.person_id, la.campaign_id, la.campaign_name""", (limit,))
    leads = qa(conn, """
        WITH m AS (
          SELECT l.id, p.id AS pid FROM lemlist_campaign_leads l
          JOIN LATERAL (SELECT id FROM people WHERE work_email IS NOT NULL AND lower(work_email) = lower(l.email) AND erased_at IS NULL
                        ORDER BY created_at LIMIT 1) p ON TRUE
          WHERE l.person_id IS NULL LIMIT %s)
        UPDATE lemlist_campaign_leads l SET person_id = m.pid, updated_at = now() FROM m WHERE l.id = m.id
        RETURNING l.person_id, l.campaign_id, l.campaign_name""", (limit,))
    # what is still unlinked: Lemlist's contact/lead id says whose it is (a reply from another address of someone already linked)
    for table, cols in (("lemlist_activities", "id, type, person_id, campaign_id, campaign_name, email"),
                        ("lemlist_campaign_leads", "person_id, campaign_id, campaign_name, email")):
        for ids in qa(conn, f"SELECT DISTINCT lemlist_contact_id, lemlist_lead_id FROM {table} WHERE person_id IS NULL "
                            "AND (lemlist_contact_id IS NOT NULL OR lemlist_lead_id IS NOT NULL) LIMIT %s", (limit,)):          # noqa: S608
            pid = person_by_lemlist_ids(conn, ids["lemlist_contact_id"], ids["lemlist_lead_id"])
            if not pid:
                continue
            touch = ", updated_at = now()" if table == "lemlist_campaign_leads" else ""
            got = qa(conn, f"UPDATE {table} SET person_id=%s{touch} WHERE person_id IS NULL AND lemlist_contact_id IS NOT DISTINCT FROM %s "
                           f"AND lemlist_lead_id IS NOT DISTINCT FROM %s RETURNING {cols}",
                     (pid, ids["lemlist_contact_id"], ids["lemlist_lead_id"]))                                                 # noqa: S608
            for r in got:
                record_alias(conn, pid, r["email"])
            (linked if table == "lemlist_activities" else leads).extend(got)
            out["by_id"] += len(got)
    # what is still unlinked: try the address's domain, once per address
    rest = qa(conn, """
        SELECT lower(x.email) AS email, max(l.first_name) AS first_name, max(l.last_name) AS last_name, max(l.job_title) AS job_title,
               max(x.campaign_id) AS campaign_id, max(x.campaign_name) AS campaign_name
        FROM (SELECT email, campaign_id, campaign_name FROM lemlist_activities WHERE person_id IS NULL
              UNION ALL SELECT email, campaign_id, campaign_name FROM lemlist_campaign_leads WHERE person_id IS NULL) x
        LEFT JOIN lemlist_campaign_leads l ON lower(l.email) = lower(x.email)
        GROUP BY lower(x.email) LIMIT %s""", (limit,))
    for r in rest:
        if "@" not in (r["email"] or ""):
            continue
        name = " ".join(x for x in (r["first_name"], r["last_name"]) if x) or None
        pid = _link(conn, r["email"], name=name, title=r["job_title"], campaign_id=r["campaign_id"], campaign_name=r["campaign_name"])
        if not pid:
            continue
        out["by_domain"] += 1
        linked += qa(conn, "UPDATE lemlist_activities SET person_id=%s WHERE person_id IS NULL AND lower(email)=%s "
                           "RETURNING id, type, person_id, campaign_id, campaign_name", (pid, r["email"]))
        leads += qa(conn, "UPDATE lemlist_campaign_leads SET person_id=%s, updated_at=now() WHERE person_id IS NULL AND lower(email)=%s "
                          "RETURNING person_id, campaign_id, campaign_name", (pid, r["email"]))
    seen: set[tuple[str, str]] = set()
    for r in [*linked, *leads]:
        key = (str(r["person_id"]), str(r["campaign_id"] or ""))
        if r["campaign_id"] and key not in seen:
            seen.add(key)
            record_source(conn, key[0], "lemlist", key[1], {"campaign": r["campaign_name"]} if r["campaign_name"] else None)
    for r in linked:
        if r["type"] in ("emailsUnsubscribed", "emailsBounced"):
            _suppress(conn, str(r["person_id"]), "unsubscribed" if r["type"] == "emailsUnsubscribed" else "bounced")
    out["activities"], out["campaign_leads"] = len(linked), len(leads)
    conn.commit()
    pids = sorted({str(r["person_id"]) for r in linked if r["type"] in ("emailsSent", "emailsReplied")})
    if timeline and pids:
        from .outbound.email_timeline import record_timeline
        res = record_timeline(conn, person_ids=pids, limit=max(300, len(linked)))
        out["timeline"] = res.get("new", 0) + res.get("updated", 0)
    return out


# ------------------------------------------------------------------ campaign membership sync
def _due(conn: Conn, now: datetime, every: timedelta) -> bool:
    mark = q1(conn, "SELECT watermark FROM sync_state WHERE system='lemlist' AND entity='campaign_leads'")
    last = _utc(mark["watermark"]) if mark else None
    return last is None or now - last >= every


def _added_dates(client: Any, campaign_id: str, *, page: int = 500, max_pages: int = 20) -> dict[str, dict[str, Any]]:
    """Lead id -> when it was added to the campaign (and whether it is paused), from GET /campaigns/{id}/leads/. Best effort: an error
    leaves the dates empty, the membership itself still comes from the export."""
    from .outbound.lemlist import LemlistError
    out: dict[str, dict[str, Any]] = {}
    if not hasattr(client, "campaign_leads"):
        return out
    try:
        for n in range(max_pages):
            rows = client.campaign_leads(campaign_id, offset=n * page, limit=page)
            for r in rows:
                lid = str(r.get("_id") or r.get("id") or "")
                if lid:
                    out[lid] = {"added_at": _utc(r.get("createdAt")), "is_paused": r.get("isPaused"), "contact_id": r.get("contactId")}
            if len(rows) < page:
                break
    except LemlistError:
        pass
    return out


def _upsert(conn: Conn, c: dict[str, Any], lead: dict[str, Any], pid: str | None, seen_at: datetime) -> dict[str, Any] | None:
    return q1(conn, """
        INSERT INTO lemlist_campaign_leads(campaign_id, campaign_name, campaign_status, email, person_id, lemlist_lead_id, lemlist_contact_id, state, status,
                                           is_paused, first_name, last_name, job_title, company_name, added_at, last_seen_at, removed_at)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NULL)
        ON CONFLICT (campaign_id, lower(email)) DO UPDATE SET
          updated_at = CASE WHEN (lemlist_campaign_leads.state, lemlist_campaign_leads.status, lemlist_campaign_leads.is_paused, lemlist_campaign_leads.campaign_status,
                                  lemlist_campaign_leads.removed_at IS NULL)
                                 IS DISTINCT FROM (EXCLUDED.state, EXCLUDED.status, EXCLUDED.is_paused, EXCLUDED.campaign_status, true)
                            THEN now() ELSE lemlist_campaign_leads.updated_at END,
          campaign_name = EXCLUDED.campaign_name, campaign_status = EXCLUDED.campaign_status,
          person_id = coalesce(lemlist_campaign_leads.person_id, EXCLUDED.person_id),
          lemlist_lead_id = coalesce(EXCLUDED.lemlist_lead_id, lemlist_campaign_leads.lemlist_lead_id),
          lemlist_contact_id = coalesce(EXCLUDED.lemlist_contact_id, lemlist_campaign_leads.lemlist_contact_id),
          state = EXCLUDED.state, status = EXCLUDED.status, is_paused = EXCLUDED.is_paused,
          first_name = coalesce(EXCLUDED.first_name, lemlist_campaign_leads.first_name), last_name = coalesce(EXCLUDED.last_name, lemlist_campaign_leads.last_name),
          job_title = coalesce(EXCLUDED.job_title, lemlist_campaign_leads.job_title), company_name = coalesce(EXCLUDED.company_name, lemlist_campaign_leads.company_name),
          added_at = coalesce(EXCLUDED.added_at, lemlist_campaign_leads.added_at), last_seen_at = EXCLUDED.last_seen_at, removed_at = NULL
        RETURNING (xmax = 0) AS inserted, person_id, updated_at = now() AS changed""",
              (c["id"], c["name"], c["status"], lead["email"], pid, lead["lead_id"], lead["contact_id"], lead["state"], lead["status"], lead["is_paused"],
               lead["first_name"], lead["last_name"], lead["job_title"], lead["company_name"], lead["added_at"], seen_at))


def sync_campaign_leads(conn: Conn, client: Any, *, now: datetime | None = None, force: bool = False, every: timedelta = REFRESH_EVERY) -> dict[str, Any]:
    """Refresh every non-archived campaign's leads, at most every `every` (the hourly job calls this each time; it returns at once while
    the last refresh is fresh). Per campaign: one export call and, for the dates leads were added, one call per 500 leads. A lead no
    longer in a campaign gets `removed_at`; so do the leads of a campaign that was archived or deleted. Commits per campaign. GET only."""
    from .outbound.lemlist import LemlistError
    now = now or datetime.now(timezone.utc)
    if not force and not _due(conn, now, every):
        return {"skipped": "fresh"}
    out: dict[str, Any] = {"campaigns": 0, "skipped_campaigns": 0, "leads": 0, "new": 0, "changed": 0, "linked": 0, "removed": 0, "errors": 0}
    if not hasattr(client, "export_campaign_leads"):
        return {"skipped": "client cannot list campaign leads"}
    campaigns = client.all_campaigns() if hasattr(client, "all_campaigns") else client.campaigns()
    listed: set[str] = set()
    ok = 0
    for raw in campaigns:
        cid = str(raw.get("_id") or raw.get("id") or "")
        if not cid:
            continue
        listed.add(cid)
        status = str(raw.get("status") or "").strip().lower() or ("archived" if raw.get("archived") else "")
        if status in SKIP_CAMPAIGN_STATUSES or raw.get("archived") is True:
            out["skipped_campaigns"] += 1
            out["removed"] += conn.execute("UPDATE lemlist_campaign_leads SET removed_at=%s, updated_at=now() WHERE campaign_id=%s AND removed_at IS NULL",
                                           (now, cid)).rowcount
            conn.commit()
            continue
        c = {"id": cid, "name": raw.get("name"), "status": status or None}
        try:
            leads = parse_export(client.export_campaign_leads(cid))
        except LemlistError:
            out["errors"] += 1
            continue
        extra = _added_dates(client, cid)
        known = {r["e"]: str(r["person_id"]) for r in qa(conn, "SELECT lower(email) AS e, person_id FROM lemlist_campaign_leads WHERE campaign_id=%s "
                                                                "AND person_id IS NOT NULL", (cid,))}
        for lead in leads:
            more = extra.get(lead["lead_id"] or "") or {}
            lead["added_at"] = lead["added_at"] or more.get("added_at")
            lead["contact_id"] = lead["contact_id"] or more.get("contact_id")
            lead["is_paused"] = lead["is_paused"] or bool(more.get("is_paused"))
            pid = known.get(lead["email"])
            if not pid:
                name = " ".join(x for x in (lead["first_name"], lead["last_name"]) if x) or None
                pid = _link(conn, lead["email"], name=name, title=lead["job_title"], campaign_id=cid, campaign_name=c["name"],
                            contact_id=lead["contact_id"], lead_id=lead["lead_id"])
                out["linked"] += 1 if pid else 0
            row = _upsert(conn, c, lead, pid, now)
            out["leads"] += 1
            if row and row["inserted"]:
                out["new"] += 1
            elif row and row["changed"]:
                out["changed"] += 1
            kind = lead_state(lead["state"], lead["status"], lead["is_paused"], c["status"])
            if row and (row["inserted"] or row["changed"]) and row["person_id"] and kind in ("unsubscribed", "bounced"):
                _suppress(conn, str(row["person_id"]), kind)
        out["removed"] += conn.execute("UPDATE lemlist_campaign_leads SET removed_at=%s, updated_at=now() WHERE campaign_id=%s AND removed_at IS NULL "
                                       "AND last_seen_at < %s", (now, cid, now)).rowcount
        out["campaigns"] += 1
        ok += 1
        conn.commit()
    if listed:                                  # a campaign deleted in Lemlist: its leads are no longer in it
        out["removed"] += conn.execute("UPDATE lemlist_campaign_leads SET removed_at=%s, updated_at=now() WHERE removed_at IS NULL AND NOT (campaign_id = ANY(%s))",
                                       (now, sorted(listed))).rowcount
    if ok or not out["errors"]:
        conn.execute("INSERT INTO sync_state(system, entity, watermark) VALUES ('lemlist','campaign_leads',%s) "
                     "ON CONFLICT (system, entity) DO UPDATE SET watermark=EXCLUDED.watermark", (now.isoformat(),))
    conn.commit()
    return out


# ------------------------------------------------------------------ read model
def memberships(conn: Conn, person_ids: list[str]) -> dict[str, list[dict[str, Any]]]:
    """Every current campaign of these people, with its state, the last step sent (from the activity feed) and the last activity."""
    if not person_ids:
        return {}
    rows = qa(conn, """
        SELECT l.person_id::text AS person_id, l.campaign_id, l.campaign_name, l.campaign_status, l.state, l.status, l.is_paused, l.added_at, l.updated_at,
               a.last_step, a.sent, a.last_at
        FROM lemlist_campaign_leads l
        LEFT JOIN LATERAL (SELECT max(la.sequence_step) FILTER (WHERE la.type='emailsSent') AS last_step, count(*) FILTER (WHERE la.type='emailsSent') AS sent,
                                  max(la.happened_at) AS last_at
                           FROM lemlist_activities la WHERE la.campaign_id = l.campaign_id AND lower(la.email) = lower(l.email)) a ON TRUE
        WHERE l.person_id = ANY(%s::uuid[]) AND l.removed_at IS NULL""", (list(person_ids),))
    out: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        sent = bool(r["sent"])
        key = lead_state(r["state"], r["status"], bool(r["is_paused"]), r["campaign_status"], sent)
        step = int(r["last_step"]) + 1 if r["last_step"] is not None else None
        out.setdefault(r["person_id"], []).append({"campaign_id": r["campaign_id"], "campaign": r["campaign_name"], "campaign_status": r["campaign_status"],
                                                   "state": key, "lemlist_state": r["state"], "step": step,
                                                   "engagement": engagement_status(r["state"], r["status"], bool(r["is_paused"]), r["campaign_status"]), "added_at": r["added_at"], "last_at": r["last_at"]})
    for items in out.values():
        items.sort(key=lambda m: (STATE_ORDER.index(m["state"]) if m["state"] in STATE_ORDER else 99,
                                  -(m["last_at"].timestamp() if m["last_at"] else 0), -(m["added_at"].timestamp() if m["added_at"] else 0)))
    return out


def summary(items: list[dict[str, Any]] | None) -> dict[str, Any] | None:
    """A person's Lemlist status in one line: the campaign that matters most and its state, the other campaigns, and the last activity."""
    if not items:
        return None
    top = items[0]
    lasts = [m["last_at"] for m in items if m["last_at"]]
    return {"state": top["state"], "campaign": top["campaign"], "campaign_status": top["campaign_status"], "step": top["step"],
            "last_at": max(lasts) if lasts else None, "count": len(items),
            "campaigns": [{k: m[k] for k in ("campaign_id", "campaign", "campaign_status", "state", "step", "added_at", "last_at")} for m in items]}


def attach(conn: Conn, items: list[dict[str, Any]]) -> None:
    """Adds `lemlist` (the summary, or None) to each person item (keyed by `id`)."""
    found = memberships(conn, [i["id"] for i in items])
    for i in items:
        i["lemlist"] = summary(found.get(i["id"]))


def account_counts(conn: Conn, org_id: str) -> dict[str, Any]:
    """How many of the account's people are in Lemlist campaigns now, how many have answered there, and in how many campaigns."""
    rows = qa(conn, """
        SELECT DISTINCT l.person_id, l.campaign_id, l.state, l.status, l.is_paused, l.campaign_status
        FROM lemlist_campaign_leads l JOIN employment e ON e.person_id = l.person_id JOIN people pe ON pe.id = l.person_id AND pe.erased_at IS NULL
        WHERE e.organization_id = %s AND l.removed_at IS NULL""", (org_id,))
    people = {str(r["person_id"]) for r in rows}
    live = {str(r["person_id"]) for r in rows if lead_state(r["state"], r["status"], bool(r["is_paused"]), r["campaign_status"]) in ("in_sequence", "paused", "not_sent")
            and (r["campaign_status"] or "") not in ("draft", "paused", "ended")}
    answered = {str(r["person_id"]) for r in rows if lead_state(r["state"], r["status"], bool(r["is_paused"]), r["campaign_status"]) in ANSWERED}
    return {"people": len(people), "running": len(live), "answered": len(answered), "campaigns": len({r["campaign_id"] for r in rows})}
