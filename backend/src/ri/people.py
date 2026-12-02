"""One people database across the sheets, Apollo, Pipedrive and Lemlist.

`people` stays the canonical record. Each system that knows a person leaves a row in `person_sources`, so a seller can see at a glance that
a contact came from the sheets, was found in Apollo, sits in Pipedrive with an owner and has replied in Lemlist. Linking is conservative:
the same email address, or a Pipedrive/Lemlist person whose company is already linked. Email addresses are stored but never returned by the API.
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

from .db import Conn, jb, q1, qa

SYSTEM_LABEL = {"sheets": "Sheets", "apollo": "Apollo", "pipedrive": "Pipedrive", "lemlist": "Lemlist", "manual": "Added by hand", "exa": "Found with Exa",
                "apollo_search": "Found with Apollo search"}
ENGAGEMENT_ORDER = ["unsubscribed", "bounced", "interested", "replied", "not_interested", "clicked", "opened", "sent", "pushed"]
ACTIVITY_STATUS = {"emailsSent": "sent", "emailsOpened": "opened", "emailsClicked": "clicked", "emailsReplied": "replied", "emailsBounced": "bounced",
                   "emailsUnsubscribed": "unsubscribed", "emailsInterested": "interested", "emailsNotInterested": "not_interested", "interested": "interested",
                   "notInterested": "not_interested"}
FREE_MAIL = {"gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "yahoo.com", "icloud.com", "me.com", "proton.me", "protonmail.com",
             "gmx.de", "gmx.net", "web.de", "wp.pl", "onet.pl", "o2.pl", "interia.pl"}


def current_person_sql(alias: str = "pe") -> str:
    """WHERE fragment that leaves out contacts only the retired spreadsheet tabs still knew about. When the lead workbook moved to one
    MASTER CONTACTS tab, the old tabs (BUYER CONTACTS, Contacts, research queues) went to ARCHIVE, but the people read from them stayed:
    about a thousand names with no email, in no current list, Pipedrive, Lemlist or Exa result, and never contacted. They are kept in the
    database (nothing is deleted) and come back the moment any current source or any outreach mentions them again."""
    a = alias
    return (f"(NOT EXISTS (SELECT 1 FROM person_sources ps WHERE ps.person_id={a}.id) "
            f"OR EXISTS (SELECT 1 FROM person_sources ps WHERE ps.person_id={a}.id AND (ps.system<>'sheets' OR ps.detail<>'{{}}'::jsonb)) "
            f"OR EXISTS (SELECT 1 FROM contact_candidates cc WHERE cc.person_id={a}.id) "
            f"OR EXISTS (SELECT 1 FROM crm_persons cp WHERE cp.person_id={a}.id) "
            f"OR EXISTS (SELECT 1 FROM outbound_enrolments oe WHERE oe.person_id={a}.id) "
            f"OR EXISTS (SELECT 1 FROM lemlist_activities la WHERE la.person_id={a}.id) "
            f"OR EXISTS (SELECT 1 FROM lemlist_campaign_leads lcl WHERE lcl.person_id={a}.id) "
            f"OR EXISTS (SELECT 1 FROM signal_campaign_members m WHERE m.person_id={a}.id) "
            f"OR {a}.email_consent_at IS NOT NULL)")


def record_source(conn: Conn, person_id: str, system: str, external_id: str = "", detail: dict[str, Any] | None = None) -> None:
    conn.execute("INSERT INTO person_sources(person_id, system, external_id, detail) VALUES (%s,%s,%s,%s) "
                 "ON CONFLICT (person_id, system, external_id) DO UPDATE SET last_seen_at=now(), detail=person_sources.detail || EXCLUDED.detail",
                 (person_id, system, external_id or "", jb(detail or {})))


_LINKEDIN_PROFILE = re.compile(r"^\s*(https?://)?([a-z0-9-]+\.)*linkedin\.com(/in/[^/?#\s]+)", re.I)


def linkedin_key(url: str | None) -> str | None:
    """The identity of a LinkedIn profile ('/in/<handle>', lower case), or None when the address is not a personal profile. Python twin of
    the SQL ri_linkedin_key() (migration 0095), which people_linkedin_key_uq indexes: one person record per profile."""
    m = _LINKEDIN_PROFILE.match(url or "")
    return m.group(3).lower() if m else None


def person_by_linkedin(conn: Conn, url: str | None) -> str | None:
    """The person (not erased) whose LinkedIn profile this is, or None."""
    key = linkedin_key(url)
    if not key:
        return None
    row = q1(conn, "SELECT id FROM people WHERE erased_at IS NULL AND ri_linkedin_key(linkedin_url) = %s ORDER BY created_at LIMIT 1", (key,))
    return str(row["id"]) if row else None


def new_person(conn: Conn, *, full_name: str, linkedin_url: str | None = None, work_email: str | None = None,
               email_verification_status: str | None = None, suppressed: bool = False, suppression_reason: str | None = None) -> tuple[str, bool]:
    """Create a person, unless one with the same LinkedIn profile is already on file: then that person is returned instead (a profile is
    one human). Returns (person id, created). The unique index people_linkedin_key_uq makes this hold under concurrent writers too: a
    second writer's insert does nothing and it reads back the first writer's person."""
    existing = person_by_linkedin(conn, linkedin_url)
    if existing:
        return existing, False
    row = q1(conn, "INSERT INTO people(full_name, linkedin_url, work_email, email_verification_status, suppressed, suppression_reason) "
                   "VALUES (%s,%s,%s,coalesce(%s,'unknown'),%s,%s) ON CONFLICT DO NOTHING RETURNING id",
             (full_name, linkedin_url, work_email, email_verification_status, suppressed, suppression_reason))
    if row:
        return str(row["id"]), True
    raced = person_by_linkedin(conn, linkedin_url)
    if not raced:
        raise RuntimeError("person insert was skipped but no person with that LinkedIn profile exists")
    return raced, False


def email_domain(email: str | None) -> str | None:
    e = (email or "").strip().lower()
    if "@" not in e:
        return None
    d = e.rsplit("@", 1)[1].removeprefix("www.")
    return None if d in FREE_MAIL else d


def org_for_email(conn: Conn, email: str | None) -> str | None:
    """The account whose website matches the address's domain (exact or parent domain), only when exactly one account matches."""
    d = email_domain(email)
    if not d:
        return None
    parts = d.split(".")
    candidates = [".".join(parts[i:]) for i in range(len(parts) - 1)]
    rows = qa(conn, "SELECT id FROM organizations WHERE canonical_domain = ANY(%s) LIMIT 2", (candidates,))
    return str(rows[0]["id"]) if len(rows) == 1 else None


def person_by_email(conn: Conn, emails: Iterable[str]) -> str | None:
    """The person an address belongs to: their work email, else another address recorded for them (`person_emails`, an alias they wrote from)."""
    em = [e.strip().lower() for e in emails if e and "@" in e]
    if not em:
        return None
    r = q1(conn, """SELECT id FROM (
                      SELECT id, created_at, 0 AS rank FROM people WHERE lower(work_email) = ANY(%s) AND erased_at IS NULL
                      UNION ALL
                      SELECT p.id, p.created_at, 1 FROM person_emails pm JOIN people p ON p.id = pm.person_id AND p.erased_at IS NULL WHERE lower(pm.email) = ANY(%s)
                    ) x ORDER BY rank, created_at LIMIT 1""", (em, em))
    return str(r["id"]) if r else None


# ------------------------------------------------------------------ names and addresses
ROLE_MAILBOXES = frozenset({"noreply", "no-reply", "donotreply", "do-not-reply", "mailer-daemon", "postmaster", "support", "help", "hi", "hey",
                            "accounts", "billing", "marketing", "press", "careers", "jobs", "reception", "service", "general", "webmaster"})
_LOCAL_SPLIT = re.compile(r"[._+\-\d]+")


def is_role_mailbox(email: str | None) -> bool:
    """info@, sales@, hello@, noreply@ and the like: a shared mailbox, not a person, so an activity from it never creates one."""
    from .outbound import email_rules
    local = (email or "").split("@", 1)[0].strip().casefold()
    return bool(local) and (local in ROLE_MAILBOXES or email_rules.is_generic(email))


def name_from_email(email: str | None) -> str:
    """A readable name from the part of an address before the @, for a person who has to be created from the address alone:
    hardeep.hans -> "Hardeep Hans", j_smith2 -> "J. Smith". Splits on . _ - + and digits; a single letter is an initial."""
    local = (email or "").split("@", 1)[0].strip()
    parts = [x for x in _LOCAL_SPLIT.split(local) if x]
    return " ".join(x.capitalize() if len(x) > 1 else x.upper() + "." for x in parts)


def looks_like_local_part(name: str | None, email: str | None) -> bool:
    """The recorded name is the address's local part, lower case, as ensure_person once stored it (only when it is that person's own address)."""
    n = (name or "").strip()
    return bool(n) and bool(re.fullmatch(r"[a-z0-9._+-]+", n)) and n == (email or "").split("@", 1)[0].strip().lower() and bool(name_from_email(email))


def record_alias(conn: Conn, person_id: str, email: str | None, source: str = "lemlist") -> bool:
    """Remember an address the person writes from, so later mail from it resolves straight to them. Never for a role mailbox, never for their
    own work email, never for an address that already belongs to someone (the first person keeps it). True when a row was added."""
    e = (email or "").strip().lower()
    if "@" not in e or is_role_mailbox(e):
        return False
    own = q1(conn, "SELECT 1 FROM people WHERE id=%s AND lower(work_email)=%s", (person_id, e))
    if own or q1(conn, "SELECT 1 FROM people WHERE lower(work_email)=%s AND erased_at IS NULL AND id<>%s", (e, person_id)):
        return False
    return bool(conn.execute("INSERT INTO person_emails(person_id, email, source) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING RETURNING 1", (person_id, e, source)).fetchone())


# ------------------------------------------------------------------ one human, one record
# The person we keep when two records are the same human: the one with most information (LinkedIn, a title, more sources), else the oldest.
PRIMARY_ORDER = ("(p.linkedin_url IS NOT NULL) DESC, "
                 "EXISTS (SELECT 1 FROM employment e WHERE e.person_id=p.id AND btrim(coalesce(e.title, '')) <> '') DESC, "
                 "(SELECT count(DISTINCT ps.system) FROM person_sources ps WHERE ps.person_id=p.id) DESC, p.created_at, p.id")


def ghost_sql(alias: str = "p") -> str:
    """WHERE fragment: a record only Lemlist ever knew about and nobody has worked on: no LinkedIn, photo, title, consent or suppression, a
    source of 'lemlist' only, and nothing a seller or an analysis attached (CRM link, buyer role, access route, outreach draft, contact candidate).
    Such a record can be folded into the real person without losing anything."""
    a = alias
    return (f"({a}.erased_at IS NULL AND NOT {a}.suppressed AND {a}.linkedin_url IS NULL AND {a}.photo_url IS NULL AND {a}.email_consent_at IS NULL "
            f"AND NOT EXISTS (SELECT 1 FROM person_sources ps WHERE ps.person_id={a}.id AND ps.system <> 'lemlist') "
            f"AND NOT EXISTS (SELECT 1 FROM employment e WHERE e.person_id={a}.id AND (btrim(coalesce(e.title, '')) <> '' OR e.source_link_id IS NOT NULL "
            f"OR e.evidence_url IS NOT NULL OR e.verification_status <> 'unverified')) "
            f"AND NOT EXISTS (SELECT 1 FROM crm_persons x WHERE x.person_id={a}.id) "
            f"AND NOT EXISTS (SELECT 1 FROM buyer_roles x WHERE x.person_id={a}.id) "
            f"AND NOT EXISTS (SELECT 1 FROM access_routes x WHERE x.person_id={a}.id) "
            f"AND NOT EXISTS (SELECT 1 FROM outreach_drafts x WHERE x.person_id={a}.id) "
            f"AND NOT EXISTS (SELECT 1 FROM contact_candidates x WHERE x.person_id={a}.id))")


def is_ghost(conn: Conn, person_id: str) -> bool:
    return bool(q1(conn, f"SELECT 1 FROM people p WHERE p.id=%s AND {ghost_sql('p')}", (person_id,)))        # noqa: S608


def lemlist_ids(a: dict[str, Any]) -> tuple[str | None, str | None]:
    """Lemlist's contact id and lead id on an activity (the same reading `outbound.replies.remember` stores them with)."""
    from .outbound.replies import _id
    return _id(a.get("contactId")), _id(a.get("leadId"))


def person_by_lemlist_ids(conn: Conn, contact_id: str | None, lead_id: str | None) -> str | None:
    """The person Lemlist's contact (or lead) is already linked to, through an earlier activity or a campaign lead: the same contact is the same
    human whatever address they write from. When several records are linked (a ghost and the real person) the one with most information."""
    if not contact_id and not lead_id:
        return None
    r = q1(conn, f"""SELECT p.id FROM people p WHERE p.erased_at IS NULL AND p.id IN (
                       SELECT person_id FROM lemlist_activities WHERE person_id IS NOT NULL AND (lemlist_contact_id = %(c)s OR lemlist_lead_id = %(l)s)
                       UNION SELECT person_id FROM lemlist_campaign_leads WHERE person_id IS NOT NULL AND (lemlist_contact_id = %(c)s OR lemlist_lead_id = %(l)s))
                     ORDER BY {PRIMARY_ORDER} LIMIT 1""", {"c": contact_id, "l": lead_id})        # noqa: S608
    return str(r["id"]) if r else None


def resolve_person(conn: Conn, email: str, contact_id: str | None = None, lead_id: str | None = None) -> tuple[str | None, bool]:
    """(person id, found by Lemlist id): the person an address and Lemlist's contact/lead ids belong to, or None. The ids settle it when the
    address is new (a reply from an alias) or only belongs to a ghost record; an address that is another real person's own stays theirs."""
    by_email = person_by_email(conn, [email])
    by_id = person_by_lemlist_ids(conn, contact_id, lead_id)
    if by_id and (not by_email or (by_email != by_id and is_ghost(conn, by_email))):
        return by_id, True
    return by_email, False


def ensure_person(conn: Conn, *, name: str, email: str | None, org_id: str | None, title: str | None, email_status: str, system: str,
                  external_id: str, detail: dict[str, Any] | None = None) -> str | None:
    """Find the person by email, then by name at the same account (a workbook often has the person without an address, and
    Lemlist or Pipedrive bring the address later), else create them when they can be placed at an account. Never overwrites a
    verified address, and never joins two people whose addresses differ."""
    pid = person_by_email(conn, [email] if email else [])
    if not pid and org_id and name.strip():
        same = q1(conn, "SELECT p.id FROM people p JOIN employment e ON e.person_id=p.id WHERE e.organization_id=%s AND p.erased_at IS NULL "
                        "AND lower(regexp_replace(p.full_name, '\\s+', ' ', 'g')) = lower(regexp_replace(%s, '\\s+', ' ', 'g')) "
                        "AND (p.work_email IS NULL OR lower(p.work_email) = lower(%s)) ORDER BY p.created_at LIMIT 1", (org_id, name.strip(), email or ""))
        pid = str(same["id"]) if same else None
    if not pid and not org_id:
        return None
    if not pid:
        pid = str(conn.execute("INSERT INTO people(full_name, work_email, email_verification_status) VALUES (%s,%s,%s) RETURNING id",
                               (name or name_from_email(email) or "Unknown", email, email_status if email else "unknown")).fetchone()["id"])     # type: ignore[index]
    elif email:
        conn.execute("UPDATE people SET work_email=%s, email_verification_status=%s WHERE id=%s AND work_email IS NULL", (email, email_status, pid))
    if org_id and not q1(conn, "SELECT 1 FROM employment WHERE person_id=%s AND organization_id=%s", (pid, org_id)):
        conn.execute("INSERT INTO employment(person_id, organization_id, title, verification_status) VALUES (%s,%s,%s,'unverified') ON CONFLICT DO NOTHING",
                     (pid, org_id, title))
    record_source(conn, pid, system, external_id, detail)
    return pid


# ------------------------------------------------------------------ Pipedrive
def _emails(p: dict[str, Any]) -> list[str]:
    raw = p.get("emails") if p.get("emails") is not None else p.get("email")
    out = []
    for e in raw if isinstance(raw, list) else [raw]:
        v = e.get("value") if isinstance(e, dict) else e
        if isinstance(v, str) and "@" in v:
            out.append(v.strip().lower())
    return out


def link_crm_person(conn: Conn, p: dict[str, Any]) -> str | None:
    """Tie a mirrored Pipedrive person to the people database: by email, else create them at the linked (or same-domain) account."""
    if p.get("is_deleted"):
        return None
    emails = _emails(p)
    org_raw = p.get("org_id")
    crm_org = org_raw.get("value") if isinstance(org_raw, dict) else org_raw
    org = q1(conn, "SELECT organization_id FROM crm_organizations WHERE crm_id=%s AND organization_id IS NOT NULL", (crm_org,)) if crm_org else None
    org_id = str(org["organization_id"]) if org else (org_for_email(conn, emails[0]) if emails else None)
    existing = q1(conn, "SELECT person_id FROM crm_persons WHERE crm_id=%s AND person_id IS NOT NULL", (p["id"],))
    pid = str(existing["person_id"]) if existing else None
    if pid:
        record_source(conn, pid, "pipedrive", str(p["id"]))
    else:
        pid = ensure_person(conn, name=p.get("name") or "", email=emails[0] if emails else None, org_id=org_id, title=p.get("job_title"),
                            email_status="Unverified (CRM)", system="pipedrive", external_id=str(p["id"]))
    if pid:
        conn.execute("UPDATE crm_persons SET person_id=%s WHERE crm_id=%s", (pid, p["id"]))
    return pid


# ------------------------------------------------------------------ Lemlist
def activity_email(a: dict[str, Any]) -> str:
    """The other person's address on a Lemlist activity. Campaign events carry it as `leadEmail`; an email sent by hand from the Lemlist
    inbox (a reply to someone who answered) has no lead, only the recipients in `to`, and an answer may carry only `from`."""
    found = a.get("leadEmail") or a.get("email")
    if not found:
        people = a.get("to") if str(a.get("type") or "") == "emailsSent" else [a.get("from")]
        for x in people if isinstance(people, list) else []:
            addr = x.get("address") if isinstance(x, dict) else x
            if isinstance(addr, str) and "@" in addr:
                found = addr
                break
    return str(found or "").strip().lower()


def apply_lemlist_activity(conn: Conn, a: dict[str, Any]) -> dict[str, Any]:
    """Store one Lemlist activity, link it to a person, and pass reply/bounce/unsubscribe events to the enrolment tracker (which suppresses)."""
    from .outbound.enrol import TRACKED, record_event
    typ = str(a.get("type") or "")
    email = activity_email(a)
    if typ in TRACKED and typ not in ACTIVITY_STATUS:
        return {"stored": False, **record_event(conn, a)}          # e.g. a failed send: tracked on the enrolment only
    if typ not in ACTIVITY_STATUS or "@" not in email:
        return {"stored": False}
    aid = str(a.get("_id") or a.get("id") or hashlib.sha256(f"{typ}|{a.get('campaignId')}|{email}|{a.get('createdAt')}".encode()).hexdigest())
    when = a.get("createdAt") or a.get("date")
    happened = None
    if isinstance(when, str):
        try:
            happened = datetime.fromisoformat(when.replace("Z", "+00:00"))
        except ValueError:
            happened = None
    contact_id, lead_id = lemlist_ids(a)           # the same Lemlist contact is the same human, whatever address the reply came from
    pid, by_id = resolve_person(conn, email, contact_id, lead_id)
    if not pid:
        org_id = org_for_email(conn, email)
        name = " ".join(x for x in (a.get("leadFirstName"), a.get("leadLastName")) if x) or name_from_email(email)
        pid = ensure_person(conn, name=name, email=email, org_id=org_id, title=a.get("leadJobTitle") or a.get("jobTitle"), email_status="Unverified (Lemlist)",
                            system="lemlist", external_id=str(a.get("campaignId") or ""), detail={"campaign": a.get("campaignName")}) \
            if org_id and not is_role_mailbox(email) else None
    else:
        if by_id:
            record_alias(conn, pid, email)
        if a.get("campaignId"):
            record_source(conn, pid, "lemlist", str(a.get("campaignId")), {"campaign": a.get("campaignName")})
    from .outbound.replies import step_fields
    step, step_id = step_fields(a)                   # which email of the sequence an open or click belongs to (Lemlist counts steps from 0)
    row = conn.execute("INSERT INTO lemlist_activities(id, type, email, campaign_id, campaign_name, person_id, happened_at, sequence_step, step_id, "
                       "lemlist_contact_id, lemlist_lead_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (id) DO NOTHING RETURNING id",
                       (aid, typ, email, a.get("campaignId"), a.get("campaignName"), pid, happened or datetime.now(timezone.utc), step, step_id,
                        contact_id, lead_id)).fetchone()
    if typ in ("emailsSent", "emailsReplied"):
        from .outbound.replies import remember
        remember(conn, aid, a, "activity")           # the words (when Lemlist sends them) and the ids needed to answer in the same thread
    tracked: dict[str, Any] = {}
    if row and typ in TRACKED:
        tracked = record_event(conn, {"type": typ, "leadEmail": email, "campaignId": a.get("campaignId"), "_id": aid})
    if row and typ in ("emailsUnsubscribed", "emailsBounced") and pid:
        conn.execute("UPDATE people SET suppressed=true, suppression_reason=coalesce(suppression_reason, %s) WHERE id=%s",
                     ("unsubscribed in Lemlist" if typ == "emailsUnsubscribed" else "email bounced in Lemlist", pid))
    return {**tracked, "stored": bool(row), "person_id": pid}


SYNC_OVERLAP = timedelta(days=7)


def sync_lemlist(conn: Conn, client: Any, *, max_pages: int = 30, page_size: int = 100) -> dict[str, int]:
    """Read Lemlist activity newest-first back to a week before the last sync (the first sync reads until a page brings nothing new).
    A page with nothing new is not the end: the newest events are often ones we do not keep (a skipped step, a LinkedIn task), and
    stopping there left every email sent after them unread. Commits per page; safe to rerun."""
    out = {"pages": 0, "activities": 0, "new": 0, "linked": 0}
    mark = q1(conn, "SELECT watermark FROM sync_state WHERE system='lemlist' AND entity='activities'")
    since = None
    if mark and mark.get("watermark"):
        try:
            since = datetime.fromisoformat(str(mark["watermark"]).replace("Z", "+00:00")) - SYNC_OVERLAP
        except ValueError:
            since = None
    started = datetime.now(timezone.utc).isoformat()
    for page in range(max_pages):
        batch = client.activities(offset=page * page_size, limit=page_size)
        out["pages"] += 1
        if not batch:
            break
        new_here, oldest = 0, None
        for a in batch:
            if not isinstance(a, dict):
                continue
            out["activities"] += 1
            when = a.get("createdAt") or a.get("date")
            if isinstance(when, str):
                try:
                    at = datetime.fromisoformat(when.replace("Z", "+00:00"))
                    oldest = at if oldest is None or at < oldest else oldest
                except ValueError:
                    pass
            r = apply_lemlist_activity(conn, a)
            if r.get("stored"):
                new_here += 1
                out["linked"] += 1 if r.get("person_id") else 0
        out["new"] += new_here
        conn.commit()
        if len(batch) < page_size:
            break
        if since is not None:
            if oldest is not None and oldest < since:
                break
        elif new_here == 0:
            break
    conn.execute("INSERT INTO sync_state(system, entity, watermark) VALUES ('lemlist','activities',%s) ON CONFLICT (system, entity) DO UPDATE SET watermark=EXCLUDED.watermark",
                 (started,))
    conn.commit()
    return out


# ------------------------------------------------------------------ read model
def engagement(statuses: Iterable[str | None]) -> str | None:
    seen = {s for s in statuses if s}
    return next((s for s in ENGAGEMENT_ORDER if s in seen), None)


def email_state(email: str | None, status: str | None) -> str:
    if not email:
        return "none"
    return "verified" if status == "Verified" else "unverified"
