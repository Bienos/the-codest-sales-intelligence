"""Workbooks C (THE CODEST / GLOBAL LEAD DATABASE) and D (Tier 1 research): how their rows become accounts, research rows,
contacts and buying signals. Called by ``reconcile.reconcile_staged_row`` for every staged row of these two workbooks.

Never writes to the sheets. The same lineage as workbooks A and B: every row keeps its source link, a row already linked keeps its
company, ambiguous names go to the identity review queue, and nothing is created twice.

Matching a company
  * C's LEADS and BUYING SIGNALS name their account by C's own Account ID: the row of C's ACCOUNTS tab with that ID gives the company.
    Workbook C's IDs look like workbook A's ("A00001") but are not the same list, so they are only ever looked up inside workbook C and
    never written to ``organizations.list_account_id``. A lead whose account is waiting in the review queue waits too (no review of its
    own) and follows the account once a person links it. Without a known Account ID the company name is matched instead.
  * Everything else goes through the identity resolver (exact name or alias, compatible country; never a fuzzy auto-link), and when it
    finds nothing certain, through the listed-account matcher (``identity.account_match``), so "Aviva plc" links to "Aviva" and "Lloyds"
    to "Lloyds Banking Group". Several candidates, a domain clash or a look-alike that another C account already uses: a review.

What is written
  * C ACCOUNTS -> research kind ``master_account`` under the column names the app reads (Industry, Website, Account Priority,
    Eligibility, Next Action, Last Researched...), and the list's own priority (P1-P3), eligibility and region on the company.
  * C LEADS, D Buying committee, D Tier 1 decision makers -> people, matched by work email, then LinkedIn profile, then name at the
    company. An outreach permission that says not to contact marks the person suppressed (never undone here).
  * C BUYING SIGNALS, D Deep buying signals, and the signal columns of D's account tabs -> research kind ``buying_signal_log`` under the
    Today page's column names. A signal already imported for the company (same Signal ID with the same source or fact, or the same
    source and fact) is skipped as a duplicate. Each source URL becomes a page the app can check (``api.intel.org_urls``) and gives the
    account row its source when it has none, exactly as workbook A's signal rows do.
  * D Tier 1 accounts -> research kind ``master_account`` flagged "Tier 1", and list priority P1 when the company has no priority yet.
  * D Research Archive -> research kind ``new_account_research`` (older research: it must not replace a current account row).
"""
from __future__ import annotations

import re
from typing import Any, Callable

from ..audit import audit
from ..db import Conn, jb, q1, qa
from ..identity.resolver import Decision, resolve
from . import contracts as C
from .parsers import (first_url, looks_like_name, normalize_domain, normalize_linkedin, parse_country, parse_employees, parse_period,
                      split_person)
from .reconcile import Counters, _create_org, _enrich_org, _has_open_review, _open_review, _row_dict, _upsert_link

LEAD_DB_NAME = C.WORKBOOK_NAMES["C"]
TIER1_NAME = C.WORKBOOK_NAMES["D"]
C_DEPENDENT_TABS = ("LEADS", "BUYING SIGNALS")       # both hold the Account ID in their second column

# the column the app reads  <-  workbook C ACCOUNTS column
C_ACCOUNT_KEYS = {
    "Industry": "Sector", "Segment": "Sector", "Website": "Website / domain", "Account Priority": "Priority", "Signal Priority": "Priority",
    "Eligibility": "Eligibility (auto)", "Next Action": "Next action", "Last Researched": "Last researched", "Research Notes": "Research notes",
    "Region": "Region (auto)",
}
# the column the Today page and the account page read  <-  workbook C BUYING SIGNALS column
C_SIGNAL_KEYS = {
    "Verified event": "Observed fact", "Verified Event": "Observed fact", "Signal Category": "Signal type", "Signal Strength": "Confidence",
    "Evidence confidence": "Confidence", "Evidence Confidence": "Confidence", "Commercial Implication": "Hypothesis / potential need",
    "Potential engineering relevance": "Hypothesis / potential need", "Relevant Buyer Persona": "Relevant persona",
    "Recommended Action": "Next action", "Last Verified": "Last researched", "Research date": "Last researched",
}
# what a signal row gives the account row (kept when the account row is imported again, since the account tab has no such columns)
SIGNAL_ON_ACCOUNT = ("Primary Source URL", "Strongest Buying Signal", "Verified Buying Signal", "Signal Date", "Signal Type", "Evidence Confidence")
# a resolver review that the listed-account matcher must not overrule
HARD_REVIEW = {"contradictory_ids", "ambiguous_match", "domain_conflict"}

# "Outreach permission" (and an opt-out in "Outreach status") that says this person must not be contacted
_DNC = re.compile(
    r"\bdo\s*n[o']?t\b|\bdon'?t\b|\bno\s+(?:contact|outreach|e-?mails?|calls?|approach)\b|\bnot\s+to\s+be\s+contacted\b|\bmust\s+not\b|"
    r"\bopt(?:ed)?[\s-]*out\b|\bunsubscrib|\bsuppress|\bblack-?list|\bblock(?:ed|list)\b|\bobject(?:ed|ion)\b|\bnot\s+permitted\b|"
    r"\bnot\s+allowed\b|\bpermission\s+(?:denied|refused|withdrawn)\b|\bwithdrawn\b|\bexclude[ds]?\b|"
    r"^\s*(?:no|none|denied|refused|blocked)\s*$|^\s*no\b\s*[-–—:,(]", re.I)
_OPT_OUT = re.compile(r"\bdo\s*n[o']?t\s+contact\b|\bopt(?:ed)?[\s-]*out\b|\bunsubscrib|\bsuppress|\bblack-?list|\bobject(?:ed|ion)\b", re.I)
# person_sources keys written even when the cell is empty, so clearing a cell in the sheet lifts what it said (outbound/crm_hold.py reads them)
ALWAYS_KEPT = ("email_confidence", "clay_status", "pipedrive_owner")
# Clay's verdict on an address in the lead database ("Email confidence: Do not send", "Clay status: Done: do not send"): never email it
_CLAY_DO_NOT_SEND = re.compile(r"\bdo\s+not\s+send\b", re.I)
_NO = re.compile(r"\s*(no|false|0|-|–|n/?a|none)?\s*", re.I)


def _clean(v: Any) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()


def do_not_contact(permission: str | None, status: str | None = None) -> str | None:
    """The cell that says not to contact this person, or None. 'Permission granted', 'Yes', 'Not contacted' are not a no."""
    p, s = _clean(permission), _clean(status)
    if p and _DNC.search(p):
        return p
    if s and _OPT_OUT.search(s):
        return s
    return None


_AUTO_VERIFIED = re.compile(r"^(clay verified|verified)\b", re.I)


def lead_email_status(row: dict[str, str]) -> str:
    """A LEADS row's email status: the sheet's own "Email status", made "Invalid" when Clay said not to send to the address. When "Email
    status" is empty, the sheet's "Email verification (auto)" summary gives it: "Clay verified by The Codest" or "Verified (no Clay record)"
    -> Verified, "Not verified" or "Clay: unknown, on hold" -> Unverified."""
    if any(_CLAY_DO_NOT_SEND.search(_clean(row.get(col))) for col in ("Email confidence", "Clay status", "Email verification (auto)")):
        return "Invalid"
    own = _clean(row.get("Email status"))
    if own:
        return own
    auto = _clean(row.get("Email verification (auto)"))
    if not auto:
        return ""
    return "Verified" if _AUTO_VERIFIED.search(auto) else "Unverified"


def _url_key(u: str | None) -> str:
    u = (u or "").strip().lower()
    u = re.sub(r"^https?://(www\.)?", "", u)
    return re.sub(r"#.*$", "", u).rstrip("/")


def _fact_key(t: str | None) -> str:
    return re.sub(r"[^\w]+", " ", (t or "").casefold()).strip()[:300]


def same_signal(a: dict[str, str], b: dict[str, str]) -> bool:
    """Same Signal ID with the same source or the same fact, or (no ID needed) the same source and the same fact."""
    ua, ub, fa, fb = _url_key(a.get("url")), _url_key(b.get("url")), _fact_key(a.get("fact")), _fact_key(b.get("fact"))
    sa, sb = _clean(a.get("sid")).casefold(), _clean(b.get("sid")).casefold()
    if sa and sa == sb and ((ua and ua == ub) or (fa and fa == fb)):
        return True
    return bool(fa and fa == fb and ua == ub)


def _period(raw: str | None) -> tuple[str, str]:
    """(ISO date of the period's start or the text as written, the text as written)."""
    raw = _clean(raw)
    d = parse_period(raw)
    return (d.isoformat() if d else raw), raw


def _merge_links(ct: C.SheetContract, row: dict[str, str], links: dict[str, str]) -> dict[str, str]:
    """A linked cell ('Signal source') stands for its link; the text is kept beside it."""
    for h in ct.hyperlink_cols:
        u = _clean((links or {}).get(h))
        if u and u != _clean(row.get(h)):
            if _clean(row.get(h)):
                row[f"{h} (text)"] = row[h]
            row[h] = u
    return row


# ------------------------------------------------------------------------------------------------ matching
def _index(conn: Conn, c: Counters):
    idx = c.__dict__.get("_account_index")
    if idx is None:
        from ..identity.account_match import build_index
        idx = c.__dict__["_account_index"] = build_index(conn)
    return idx


def _remember_new_org(c: Counters, oid: str, name: str, country: str | None, domain: str | None) -> None:
    idx = c.__dict__.get("_account_index")
    if idx is not None:
        from ..identity.account_match import Account
        idx.add(Account(oid, name, country, domain), [name])


def _other_c_account_uses(conn: Conn, org_id: str, wb_id: str, row_identity: str) -> bool:
    return bool(q1(conn, "SELECT 1 FROM account_source_links WHERE organization_id=%s AND source_system=%s AND source_file_id=%s "
                         "AND sheet_title='ACCOUNTS' AND row_identity<>%s LIMIT 1", (org_id, C.SOURCE_SYSTEM, wb_id, row_identity)))


def decide(conn: Conn, ct: C.SheetContract, c: Counters, name: str, country: str | None, domain: str | None, st: dict[str, Any]) -> Decision:
    d = resolve(conn, name=name, country=country, domain=domain, allow_create=ct.creates_orgs)
    if d.action == "auto_link" or (d.action == "review" and d.reason in HARD_REVIEW):
        return d
    from ..identity import account_match as am
    idx = _index(conn, c)
    m = am.match(name, idx, country=country, domain=domain)
    feats = {**d.features, "account_match": {"action": m.action, "rule": m.rule, "reason": m.reason}}
    if m.action == "link" and m.org_id:
        if m.org_id in (d.features.get("country_excluded") or []):
            return d                             # the same name in another country is another legal entity (the resolver's rule)
        acc = idx.accounts.get(m.org_id)
        if ct.creates_orgs and m.rule != "exact" and country and acc and acc.country and acc.country != country:
            # an account row of its own in another country ("Nordea Bank Sweden" next to "Nordea", Finland): a person decides
            return Decision("review", None, [m.org_id], "listed_account_in_another_country", feats)
        if ct.kind == "lead_db_account" and m.rule != "exact" and _other_c_account_uses(conn, m.org_id, st["workbook_id"], st["row_identity"]):
            # "Nordea Life" next to "Nordea" in the lead database: two list accounts, so a person decides
            return Decision("review", None, [m.org_id], "listed_account_used_by_another_account_id", feats)
        return Decision("auto_link", m.org_id, [m.org_id], f"listed_account_{m.rule}", feats)
    if m.action == "review" and m.candidates:
        return Decision("review", None, list(m.candidates), "several_listed_accounts", feats)
    return d


def _c_account_link(conn: Conn, c: Counters, wb_id: str, account_id: str) -> tuple[bool, str | None]:
    """(is this Account ID a row of C's ACCOUNTS tab, its company or None while it waits for a review)."""
    cache = c.__dict__.setdefault("_c_account_sheets", {})
    if wb_id not in cache:
        cache[wb_id] = [r["sheet_id"] for r in qa(conn, "SELECT DISTINCT sheet_id FROM account_source_links WHERE source_system=%s AND "
                                                        "source_file_id=%s AND sheet_title='ACCOUNTS'", (C.SOURCE_SYSTEM, wb_id))]
    if not cache[wb_id]:
        return False, None
    r = q1(conn, "SELECT organization_id FROM account_source_links WHERE source_system=%s AND source_file_id=%s AND sheet_id = ANY(%s) "
                 "AND row_identity=%s ORDER BY (organization_id IS NULL), observed_at DESC LIMIT 1",
           (C.SOURCE_SYSTEM, wb_id, cache[wb_id], account_id.strip().casefold()))
    if not r:
        return False, None
    return True, (str(r["organization_id"]) if r["organization_id"] else None)


def _waiting_rows(conn: Conn, c: Counters, wb_id: str) -> dict[str, list[dict[str, Any]]]:
    """C's leads and signals waiting for their account (it was in the review queue), by Account ID. Read once per run."""
    cache = c.__dict__.setdefault("_c_waiting", {})
    if wb_id in cache:
        return cache[wb_id]
    out: dict[str, list[dict[str, Any]]] = {}
    for link in qa(conn, "SELECT id, sheet_id, sheet_title, row_identity FROM account_source_links WHERE organization_id IS NULL AND "
                         "source_system=%s AND source_file_id=%s AND sheet_title = ANY(%s)", (C.SOURCE_SYSTEM, wb_id, list(C_DEPENDENT_TABS))):
        st = q1(conn, "SELECT * FROM staging_sheet_rows WHERE workbook_id=%s AND sheet_id=%s AND row_identity=%s ORDER BY id DESC LIMIT 1",
                (wb_id, link["sheet_id"], link["row_identity"]))
        raw = (st or {}).get("raw_values") or []
        acct = _clean(raw[1] if len(raw) > 1 else "").casefold()
        if acct:
            out.setdefault(acct, []).append({"link_id": str(link["id"]), "title": link["sheet_title"], "st": st})
    cache[wb_id] = out
    return out


def _follow_account(conn: Conn, c: Counters, wb_id: str, account_id: str, oid: str) -> None:
    """The account now has its company: its waiting leads and signals join it and are applied."""
    rows = _waiting_rows(conn, c, wb_id).pop(account_id.strip().casefold(), [])
    cts = {ct.title: ct for ct in C.contracts_for("C")}
    for w in rows:
        ct = cts.get(w["title"])
        if ct is None:
            continue
        conn.execute("UPDATE account_source_links SET organization_id=%s, imported_hash='' WHERE id=%s AND organization_id IS NULL", (oid, w["link_id"]))
        reconcile_row(conn, ct, w["st"], list(ct.headers), c)


# ------------------------------------------------------------------------------------------------ one row
def reconcile_row(conn: Conn, ct: C.SheetContract, st: dict[str, Any], headers: list[str], c: Counters) -> None:
    c.rows += 1
    row = _merge_links(ct, _row_dict(headers, st["raw_values"]), st.get("links") or {})
    wb_id = st["workbook_id"]
    raw_name = _clean(row.get(ct.company))
    account_id = _clean(row.get("Account ID")) if ct.workbook == "C" else ""
    if not raw_name and not account_id:
        c.blank += 1
        return
    country = parse_country(row.get(ct.country)) if ct.country else None
    domain = normalize_domain(first_url(row.get(ct.website)) or row.get(ct.website)) if ct.website else None
    segment = _clean(row.get(ct.segment)) if ct.segment else None
    emp = parse_employees(row.get(ct.employees)) if ct.employees else parse_employees(None)
    emp_t = (emp.value, emp.basis, emp.uncertain)

    known = q1(conn, "SELECT id, organization_id FROM account_source_links WHERE source_system=%s AND source_file_id=%s AND sheet_id=%s "
                     "AND row_identity=%s", (C.SOURCE_SYSTEM, wb_id, st["sheet_id"], st["row_identity"]))
    oid: str | None = str(known["organization_id"]) if known and known["organization_id"] else None
    waiting = False
    if oid is None and ct.workbook == "C" and not ct.creates_orgs and account_id:
        listed, oid = _c_account_link(conn, c, wb_id, account_id)
        waiting = listed and oid is None
    decision: Decision | None = None
    if oid is None and not waiting and raw_name and not (known and _has_open_review(conn, str(known["id"]))):
        decision = decide(conn, ct, c, raw_name, country, domain, st)
        if decision.action == "auto_link":
            oid = decision.org_id
        elif decision.action == "create_new":
            oid = _create_org(conn, raw_name, country, domain, segment, emp_t)
            _remember_new_org(c, oid, raw_name, country, domain)
            c.linked_new_org += 1
    link_id, unchanged, _ = _upsert_link(conn, ct, st, oid, raw_name or account_id)
    if oid is None:
        if decision is not None:
            _open_review(conn, link_id, raw_name, decision, c)
        elif waiting:
            c.waiting_for_account += 1
        return
    if unchanged and known:
        c.unchanged += 1
        return
    if decision is None or decision.action != "create_new":
        c.linked_existing += 1
    if ct.creates_orgs:
        _enrich_org(conn, oid, link_id, country, domain, segment, emp_t, raw_name, c)
    HANDLERS[ct.kind](conn, ct, row, oid, link_id, st, c)
    audit(conn, actor="system:sheet-reconcile", operation="reconcile_row", record_type="account_source_link", record_id=link_id,
          after={"org": oid, "hash": st["row_hash"]})
    if ct.kind == "lead_db_account" and account_id:
        _follow_account(conn, c, wb_id, account_id, oid)


# ------------------------------------------------------------------------------------------------ writing
def _put_research(conn: Conn, oid: str, link_id: str, kind: str, original: dict[str, Any], observed_at: Any, keep: tuple[str, ...] = ()) -> bool:
    """Upsert the row's research record. `keep`: columns a later step adds (a signal's source) that survive a re-import while the
    sheet itself has nothing in them. Returns True when the record is new."""
    keep_sql = ""
    if keep:
        keep_sql = " || jsonb_strip_nulls(jsonb_build_object(" + ", ".join(
            f"'{k}', CASE WHEN coalesce(EXCLUDED.original->>'{k}', '') = '' THEN legacy_account_research.original->'{k}' END" for k in keep) + "))"
    existed = q1(conn, "SELECT 1 FROM legacy_account_research WHERE source_link_id=%s AND kind=%s", (link_id, kind))
    conn.execute(
        "INSERT INTO legacy_account_research(organization_id, source_link_id, kind, original, observed_at) VALUES (%s,%s,%s,%s,%s) "
        f"ON CONFLICT (source_link_id, kind) DO UPDATE SET original=EXCLUDED.original{keep_sql}, observed_at=EXCLUDED.observed_at, "   # noqa: S608
        "organization_id=EXCLUDED.organization_id", (oid, link_id, kind, jb(original), observed_at))
    return not existed


def _attach_signal(conn: Conn, oid: str, wb_id: str, fact: str, url: str, day: str, sig_type: str, confidence: str) -> None:
    """The account row of this workbook takes the signal's source when it has none (its own signal text must be empty or the same)."""
    conn.execute(
        "UPDATE legacy_account_research SET original = original || jsonb_strip_nulls(jsonb_build_object("
        "'Primary Source URL', %(url)s::text, "
        "'Strongest Buying Signal', CASE WHEN coalesce(original->>'Strongest Buying Signal', '') = '' THEN %(fact)s::text END, "
        "'Verified Buying Signal', CASE WHEN coalesce(original->>'Verified Buying Signal', '') = '' THEN %(fact)s::text END, "
        "'Signal Date', CASE WHEN coalesce(original->>'Signal Date', '') = '' THEN %(day)s::text END, "
        "'Signal Type', CASE WHEN coalesce(original->>'Signal Type', '') = '' THEN %(type)s::text END, "
        "'Evidence Confidence', CASE WHEN coalesce(original->>'Evidence Confidence', '') = '' THEN %(conf)s::text END)) "
        "WHERE organization_id=%(oid)s AND kind='master_account' AND coalesce(original->>'Primary Source URL', '') = '' "
        "AND (coalesce(original->>'Strongest Buying Signal', '') = '' OR lower(original->>'Strongest Buying Signal') = lower(%(fact)s::text)) "
        "AND EXISTS (SELECT 1 FROM account_source_links l WHERE l.id=legacy_account_research.source_link_id AND l.source_system=%(sys)s "
        "AND l.source_file_id=%(wb)s)",
        {"url": url, "fact": fact or None, "day": day or None, "type": sig_type or None, "conf": confidence or None, "oid": oid,
         "sys": C.SOURCE_SYSTEM, "wb": wb_id})


def add_signal(conn: Conn, c: Counters, oid: str, link_id: str, original: dict[str, Any], observed_at: Any, wb_id: str) -> None:
    """One buying_signal_log record, unless the company already has the same signal from another row (then it is skipped)."""
    fact = _clean(original.get("Verified event"))
    written = _clean(original.get("Source URL"))
    url = first_url(written)
    if not fact and not url:
        return
    if url != written:
        original = {**original, "Source URL": url or "", **({"Source URL (as written)": written} if written else {})}
    sid = _clean(original.get("Signal ID"))
    others = qa(conn, "SELECT original->>'Signal ID' AS sid, original->>'Source URL' AS url, "
                      "coalesce(original->>'Verified event', original->>'Verified Event') AS fact FROM legacy_account_research "
                      "WHERE organization_id=%s AND kind='buying_signal_log' AND source_link_id<>%s", (oid, link_id))
    if any(same_signal({"sid": sid, "url": url, "fact": fact}, o) for o in others):
        c.signals_duplicate += 1
        return
    url_known = bool(url) and bool(
        q1(conn, "SELECT 1 FROM legacy_account_research WHERE organization_id=%s AND source_link_id<>%s AND "
                 "(original->>'Source URL'=%s OR original->>'Primary Source URL'=%s) LIMIT 1", (oid, link_id, url, url))
        or q1(conn, "SELECT 1 FROM verification_requests WHERE organization_id=%s AND url=%s LIMIT 1", (oid, url)))
    if _put_research(conn, oid, link_id, "buying_signal_log", original, observed_at):
        c.signals_added += 1
        if url and not url_known:
            c.urls_queued += 1          # a page the app's own page check can now read (api.intel.org_urls), as for workbook A's signals
    else:
        c.signals_updated += 1
    if url:
        _attach_signal(conn, oid, wb_id, fact, url, _clean(original.get("Event date")), _clean(original.get("Signal type")),
                       _clean(original.get("Signal Strength")))


def _find_person(conn: Conn, oid: str, name: str, email: str, linkedin_key: str | None) -> dict[str, Any] | None:
    cols = "p.id, p.work_email, p.email_verification_status, p.linkedin_url, p.suppressed"
    if email:
        p = q1(conn, f"SELECT {cols} FROM people p WHERE p.erased_at IS NULL AND lower(p.work_email)=lower(%s) LIMIT 1", (email,))   # noqa: S608
        if p:
            return p
    if linkedin_key:
        path = linkedin_key.removeprefix("linkedin.com")
        p = q1(conn, f"SELECT {cols} FROM people p WHERE p.erased_at IS NULL AND p.linkedin_url ~* %s ORDER BY p.created_at LIMIT 1",   # noqa: S608
               (r"^(https?://)?([a-z0-9-]+\.)*linkedin\.com" + re.escape(path) + r"/*([?#].*)?$",))
        if p:
            return p
    p = q1(conn, f"SELECT {cols} FROM people p JOIN employment e ON e.person_id=p.id WHERE e.organization_id=%s AND "   # noqa: S608
                 "lower(p.full_name)=lower(%s) AND p.erased_at IS NULL ORDER BY p.created_at LIMIT 1", (oid, name))
    if p and email and p["work_email"] and p["work_email"].lower() != email.lower():
        return None            # same name, another address on file: another person
    return p


def upsert_person(conn: Conn, c: Counters, *, oid: str, link_id: str, name: str, email: str | None, email_status: str | None,
                  linkedin: str | None, title: str | None, lane: str | None, evidence: str | None, dnc: str | None, source_id: str,
                  detail: dict[str, Any]) -> str | None:
    """Add or update one contact at the company. Matched by work email, then LinkedIn profile, then name at the company. An address or
    profile already on file is never replaced, but the sheet may mark that same address Verified or Invalid; a do-not-contact note marks
    the person suppressed (never lifted here)."""
    from ..people import record_source

    name = _clean(name)
    if not name:
        return None
    email = _clean(email)
    email = email if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) else ""
    status = _clean(email_status) or ("Unverified" if email else "Missing")
    li = first_url(linkedin)
    li_key = normalize_linkedin(li)
    li = li if li_key else None
    reason = f"Do not contact ({dnc})"[:300] if dnc else None
    person = _find_person(conn, oid, name, email, li_key)
    changed = False
    if person:
        pid = str(person["id"])
        current = (person["work_email"] or "").lower()
        if email and not current:
            conn.execute("UPDATE people SET work_email=%s, email_verification_status=%s WHERE id=%s", (email, status, pid))
            changed = True
        elif email and current == email.lower() and status.casefold() == "verified" and person["email_verification_status"] != "Verified":
            conn.execute("UPDATE people SET email_verification_status='Verified' WHERE id=%s", (pid,))
            changed = True
        elif email and current == email.lower() and status.casefold() == "invalid" and person["email_verification_status"] != "Invalid":
            # the master list says this address is bad (bounced, or Clay said do not send): it stops being usable, whatever we held
            conn.execute("UPDATE people SET email_verification_status='Invalid' WHERE id=%s", (pid,))
            changed = True
        if li and not person["linkedin_url"]:
            from ..people_merge import attach_linkedin
            pid = attach_linkedin(conn, pid, li)            # the profile may sit on another record of the same human: they are folded
            changed = True
        if reason and not person["suppressed"]:
            conn.execute("UPDATE people SET suppressed=true, suppression_reason=%s WHERE id=%s", (reason, pid))
            c.contacts_suppressed += 1
            changed = True
    else:
        from ..people import new_person
        pid, created = new_person(conn, full_name=name, work_email=email or None, email_verification_status=status, linkedin_url=li,
                                  suppressed=bool(reason), suppression_reason=reason)
        if not created:      # the profile was on file under another address or name: fill what it lacks, never replace
            conn.execute("UPDATE people SET work_email=coalesce(work_email, %s), email_verification_status=CASE WHEN work_email IS NULL AND %s::text IS NOT NULL "
                         "THEN %s ELSE email_verification_status END WHERE id=%s", (email or None, email or None, status, pid))
            if reason:
                conn.execute("UPDATE people SET suppressed=true, suppression_reason=coalesce(suppression_reason, %s) WHERE id=%s AND NOT suppressed", (reason, pid))
        c.contacts += 1 if created else 0
        if reason:
            c.contacts_suppressed += 1
    job = q1(conn, "SELECT id, title FROM employment WHERE person_id=%s AND organization_id=%s ORDER BY (title IS NULL) LIMIT 1", (pid, oid))
    if not job:
        conn.execute("INSERT INTO employment(person_id, organization_id, title, buyer_lane, evidence_url, source_link_id) VALUES (%s,%s,%s,%s,%s,%s) "
                     "ON CONFLICT DO NOTHING", (pid, oid, title or None, lane or None, first_url(evidence), link_id))
        changed = True
    elif title and not job["title"]:
        conn.execute("UPDATE employment SET title=%s, buyer_lane=coalesce(buyer_lane, %s) WHERE id=%s", (title, lane or None, job["id"]))
        changed = True
    if person and changed:
        c.contacts_updated += 1
    record_source(conn, pid, "sheets", source_id[:200], {k: _clean(v) if k in ALWAYS_KEPT else v for k, v in detail.items() if _clean(v) or k in ALWAYS_KEPT})
    return pid


# ------------------------------------------------------------------------------------------------ per tab
Handler = Callable[[Conn, C.SheetContract, dict[str, str], str, str, dict[str, Any], Counters], None]


def _c_account(conn: Conn, ct: C.SheetContract, row: dict[str, str], oid: str, link_id: str, st: dict[str, Any], c: Counters) -> None:
    prio = re.match(r"\s*(p[1-3])\b", row.get("Priority", ""), re.I)
    elig = _clean(row.get("Eligibility (auto)")) or None
    hold = _clean(row.get("Manual eligibility hold"))
    if hold and not _NO.fullmatch(hold) and elig and elig.casefold() == "eligible":
        elig = "Review"                      # a person put the account on hold: it waits for review instead of counting as eligible
    # the lead list owns its priority and eligibility: the latest import wins, but an empty cell never clears what is there
    conn.execute("UPDATE organizations SET list_priority=coalesce(%s, list_priority), list_eligibility=coalesce(%s, list_eligibility), "
                 "list_region=coalesce(%s, list_region), updated_at=now() WHERE id=%s",
                 (prio.group(1).upper() if prio else None, elig, _clean(row.get("Region (auto)")) or None, oid))
    original = {**{k: row.get(v, "") for k, v in C_ACCOUNT_KEYS.items()}, **row, "Lead database": LEAD_DB_NAME}
    if elig and elig != _clean(row.get("Eligibility (auto)")):
        original["Eligibility"] = elig
    _put_research(conn, oid, link_id, "master_account", original, st["observed_at"], keep=SIGNAL_ON_ACCOUNT)


def _c_lead(conn: Conn, ct: C.SheetContract, row: dict[str, str], oid: str, link_id: str, st: dict[str, Any], c: Counters) -> None:
    name = " ".join(x for x in (_clean(row.get("First name")), _clean(row.get("Last name"))) if x)
    contact_id = _clean(row.get("Contact ID")) or st["row_identity"]
    upsert_person(conn, c, oid=oid, link_id=link_id, name=name, email=row.get("Work email"), email_status=lead_email_status(row),
                  linkedin=row.get("LinkedIn URL"), title=_clean(row.get("Job title")) or None, lane=_clean(row.get("Persona")) or None,
                  evidence=row.get("Source URL"), dnc=do_not_contact(row.get("Outreach permission"), row.get("Outreach status")),
                  source_id=f"C:{contact_id}", detail={
                      "workbook": LEAD_DB_NAME, "persona": row.get("Persona"), "seniority": row.get("Seniority"),
                      "committee_role": row.get("Buying role"), "research_status": row.get("Research status"),
                      "outreach_permission": row.get("Outreach permission"), "outreach_status": row.get("Outreach status"),
                      "campaign": row.get("Campaign"), "owner": row.get("Owner"), "last_contacted": row.get("Last contacted"),
                      "last_verified": row.get("Last verified"), "crm_person_id": row.get("CRM person ID"), "contact_country": row.get("Contact country"),
                      "responsibility_region": row.get("Primary responsibility region"), "readiness": row.get("Readiness (auto)"),
                      "notes": row.get("Research notes"), "email_confidence": row.get("Email confidence"), "clay_status": row.get("Clay status"),
                      "sent_to_clay_at": row.get("Sent to Clay at"), "pipedrive_owner": row.get("Pipedrive owner")})


def _c_signal(conn: Conn, ct: C.SheetContract, row: dict[str, str], oid: str, link_id: str, st: dict[str, Any], c: Counters) -> None:
    day, written = _period(row.get("Publication date"))
    original = {**{k: row.get(v, "") for k, v in C_SIGNAL_KEYS.items()}, **row, "Event date": day, "Lead database": LEAD_DB_NAME}
    if written and written != day:
        original["Event date (as written)"] = written
    add_signal(conn, c, oid, link_id, original, st["observed_at"], st["workbook_id"])


def _tier1_account(conn: Conn, ct: C.SheetContract, row: dict[str, str], oid: str, link_id: str, st: dict[str, Any], c: Counters) -> None:
    name, title = split_person(row.get("Target decision maker"))
    day, written = _period(row.get("Signal date"))
    source = first_url(row.get("Buying signal source")) or ""
    signal = _clean(row.get("Recent buying signals"))
    original = {**row, "Tier": "Tier 1", "Workbook": TIER1_NAME, "Segment": row.get("Industry", ""), "Signal Priority": "P1",
                "Strongest Buying Signal": signal, "Verified Buying Signal": signal, "Signal Date": day, "Primary Source URL": source,
                "Potential Opportunity": row.get("Potential needs (inferred)", ""), "Potential Engineering Need": row.get("Potential needs (inferred)", ""),
                "The Codest Service Fit": row.get("The Codest proposal", ""), "Next Action": row.get("Actionable next step (1 Dec pass)", ""),
                "Procurement / Vendor Route": row.get("Engineering evidence", ""), "Procurement Route": row.get("Engineering evidence", ""),
                "Named Decision-Maker": name or "", "Target Buyer Role": title or "",
                "Opportunity Timing": row.get("30–90 day priority (1 Dec pass; provisional)", "")}
    if written and written != day:
        original["Signal date (as written)"] = written
    _put_research(conn, oid, link_id, "master_account", original, st["observed_at"], keep=SIGNAL_ON_ACCOUNT)
    # Tier 1 = the owner's priority accounts: P1 on the list when the company has no priority yet (a priority already set is the list's own)
    conn.execute("UPDATE organizations SET list_priority='P1', updated_at=now() WHERE id=%s AND list_priority IS NULL", (oid,))
    add_signal(conn, c, oid, link_id, {
        "Company": row.get("Company", ""), "Verified event": signal, "Event date": day, **({"Event date (as written)": written} if written != day else {}),
        "Source URL": source, "Commercial Implication": row.get("Potential needs (inferred)", ""),
        "Potential engineering relevance": row.get("Potential needs (inferred)", ""), "Relevant Buyer Persona": title or _clean(row.get("Target decision maker")),
        "Recommended Action": row.get("Actionable next step (1 Dec pass)", ""), "Service Fit": row.get("The Codest proposal", ""),
        "Decision maker": name or "", "Source Notes": f"{TIER1_NAME}, {ct.title}", "Workbook": TIER1_NAME}, st["observed_at"], st["workbook_id"])
    if name:
        upsert_person(conn, c, oid=oid, link_id=link_id, name=name, email=row.get("Work email"), email_status=row.get("Email verification status"),
                      linkedin=row.get("LinkedIn profile"), title=title, lane=None, evidence=row.get("Decision maker source"), dnc=None,
                      source_id=f"D:{_clean(row.get('Company')).casefold()}|{name.casefold()}",
                      detail={"workbook": TIER1_NAME, "decision_maker": "Tier 1 target decision maker", "source": row.get("Decision maker source")})


def _tier1_archive(conn: Conn, ct: C.SheetContract, row: dict[str, str], oid: str, link_id: str, st: dict[str, Any], c: Counters) -> None:
    day, written = _period(row.get("Signal date"))
    source = first_url(row.get("Signal source 1")) or ""
    signal = _clean(row.get("Recent buying signals"))
    original = {**row, "Workbook": TIER1_NAME, "Market / HQ": row.get("Country", ""), "Employee count (estimate)": row.get("Employees", ""),
                "2026 buying/technology signal": signal, "Signal date": day, "Evidence URL": source,
                "Supplier / vendor route": row.get("Engineering vendor evidence", ""), "The Codest service fit": row.get("The Codest service", ""),
                "Qualification caveat": row.get("Qualification notes", ""), "Research priority": row.get("Tier", "")}
    if written and written != day:
        original["Signal date (as written)"] = written
    _put_research(conn, oid, link_id, "new_account_research", original, st["observed_at"])
    second = first_url(row.get("Signal source 2"))
    add_signal(conn, c, oid, link_id, {
        "Company": row.get("Company", ""), "Verified event": signal, "Event date": day, **({"Event date (as written)": written} if written != day else {}),
        "Source URL": source, "Commercial Implication": row.get("Potential engineering needs (inferred)", ""),
        "Potential engineering relevance": row.get("Potential engineering needs (inferred)", ""),
        "Relevant Buyer Persona": row.get("Target decision-maker", ""), "Service Fit": row.get("The Codest service", ""),
        "Source Notes": " · ".join(x for x in (f"{TIER1_NAME}, {ct.title}", f"Second source: {second}" if second else "") if x),
        "Workbook": TIER1_NAME}, st["observed_at"], st["workbook_id"])


def _tier1_committee(conn: Conn, ct: C.SheetContract, row: dict[str, str], oid: str, link_id: str, st: dict[str, Any], c: Counters) -> None:
    name, title = split_person(row.get("Contact"))
    if not name and looks_like_name(_clean(row.get("Contact"))):
        name = _clean(row.get("Contact"))
    if not name:
        return                                   # a role without a name is not a person
    upsert_person(conn, c, oid=oid, link_id=link_id, name=name, email=row.get("Work email"), email_status=row.get("Email verification status"), linkedin=row.get("LinkedIn"),
                  title=_clean(row.get("Current role")) or title, lane=None, evidence=first_url(row.get("Verification note")), dnc=None,
                  source_id=f"D:{_clean(row.get('Company')).casefold()}|{name.casefold()}",
                  detail={"workbook": TIER1_NAME, "committee_role": row.get("Likely buying role (inferred)"),
                          "signal_alignment": row.get("Signal alignment"), "verification_note": row.get("Verification note")})


def _tier1_deep_signal(conn: Conn, ct: C.SheetContract, row: dict[str, str], oid: str, link_id: str, st: dict[str, Any], c: Counters) -> None:
    day, written = _period(row.get("Date / period"))
    notes = " · ".join(x for x in (_clean(row.get("Caveat")), f"Next step: {_clean(row.get('Next step'))}" if _clean(row.get("Next step")) else "") if x)
    original = {**row, "Workbook": TIER1_NAME, "Verified event": row.get("New verified evidence", ""), "Event date": day,
                "Signal Strength": row.get("Signal strength", ""), "Commercial Implication": row.get("Commercial hypothesis", ""),
                "Potential engineering relevance": row.get("Commercial hypothesis", ""),
                "Recommended Action": row.get("Conversation starter", ""),          # a question: the Today page uses it as the opening line
                "Relevant Buyer Persona": row.get("Decision maker", ""), "Source Notes": notes, "Status": row.get("Research status", "")}
    if written and written != day:
        original["Event date (as written)"] = written
    add_signal(conn, c, oid, link_id, original, st["observed_at"], st["workbook_id"])


HANDLERS: dict[str, Handler] = {
    "lead_db_account": _c_account, "lead_db_contact": _c_lead, "lead_db_signal": _c_signal,
    "tier1_account": _tier1_account, "tier1_archive": _tier1_archive, "tier1_committee": _tier1_committee, "tier1_deep_signal": _tier1_deep_signal,
}
