"""Today: who to contact today, and why.

``GET /api/today/brief`` answers one question for the person who opens the app in the morning: which companies to contact today, why
now, and what to do about each. It only reads data the platform already holds (no paid calls):

* replies in the last few days: to our campaigns (Lemlist activity and campaign enrolments), and emails contacts at target accounts
  wrote straight to the person's own connected Gmail (``"via": "gmail"``, with the subject, Gmail's snippet and a link to the thread):
  answer them first. One reply per person: the newer one, naming both channels when they wrote in both;
* tenders that close soon: official notices from buyers in our ICP sectors, and open notices the lead list's own research found at
  target companies (the deadline is read from the research text);
* fresh buying signals at target companies: the platform's checked signals, and the lead list's own research log (its "Verified
  event", with the opening question the research suggests);
* follow-ups: people who clicked a link in our email, or opened it more than once, in the last week and have not answered.

The answer:

* ``actions``: today's list, most urgent first, one per company: ``DO_LIMIT`` items less the ones already dealt with today, so the
  list does not refill while the person works through it. Each says what happened (with date and source), who to contact (the people
  we know there, best match first, with photo), a suggested opening line, and the best-fit service when the fit engine is available.
  Items the person marked done (30 days) or "not now" (3 days) are left out.
* ``done_today``: what the person marked done or "not now" today (the page's progress: "2 of 7 done").
* ``queue``: the next items in the same order, for "up next".
* ``week``: tender deadlines in the next ``WEEK_DAYS`` days (for a timeline) and how many new signals, tenders, replies and campaigns
  came in since the last visit.
* ``new``: what appeared since the person's last visit before today (or in the last 7 days on a first visit), newest first; an item
  that is also on the list says so (``in_list``).
* ``glance``: a few numbers about the pipeline.
* ``next_up``: when little is left, the lead list's top-priority companies and the list's own next step for each.
* ``conversations``: the last week of email with contacts (the person's own Gmail and Lemlist), one line per person, newest first, with
  who wrote last and whether it waits for an answer: what moved, even when nothing is left to answer.

Each call records a ``today_viewed`` product event; that is how "since your last visit" is known. ``POST /api/today/brief/items``
records "done", "not now", "undo" or "opened" (the person followed the item's link) for one item (product event ``today_item``), which is
also the tracking of what was acted on.

A reply leaves the list by itself once someone has written back to that person since: from a connected Gmail, from this app, or from
Lemlist's inbox. Answered today, it shows in ``done_today`` as "answered", with how and by whom; an "undo" ("Still waiting") after the
answer puts it back. ``sync`` says when Lemlist and the person's Gmail were last read; ``POST /api/today/sync`` ("Sync now") reads both
now instead of at the next hourly run, at most once every two minutes per person (product event ``today_sync``).
"""
from __future__ import annotations

import hashlib
import importlib
import logging
import re
import threading
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from ..offers import for_rules
from ..access import Principal, org_scope_sql
from ..audit import audit
from ..connections.store import IN_FLIGHT
from ..db import Conn, jb, q1, qa
from ..target_market import target_region, target_sql
from .auth import require

log = logging.getLogger(__name__)

DO_LIMIT = 7            # items in "Do today"
TENDER_CAP = 3          # at most this many tenders in "Do today", so fresh signals still show
FOLLOW_CAP = 2          # at most this many follow-ups in "Do today"
DEADLINE_CAP = 2        # at most this many regulatory deadlines a day, on the list and in "up next" together (hundreds of accounts share each one)
DEADLINE_TODAY_CAP = 1  # and at most this many of them in "Do today"
QUEUE_LIMIT = 14        # further items, in the same order, for "show more"
NEW_LIMIT = 60          # lines in "New since your last visit" (the page shows the first few)
FRESH_DAYS = 21         # a signal older than this is no longer a reason to write today
TENDER_DAYS = 30        # tenders closing within this many days (prequalification needs time)
REPLY_DAYS = 7          # replies from the last week
FOLLOW_DAYS = 7         # opens and clicks from the last week
WEEK_DAYS = 14          # the deadline timeline
CONTACTS_SHOWN = 3      # people shown per company
NEWS_DAYS = 30          # "accounts with news this month"
FIRST_VISIT_DAYS = 7
MAX_SINCE_DAYS = 14
DONE_DAYS = {"done": 30, "later": 3, "dismissed": 90, "bid": 120, "no_bid": 120}   # how long each answer keeps an item off the list
SHOWN_DONE = ("done", "later", "bid", "no_bid")        # what "Done today" lists ("not relevant" lets the next item take the place)
DECIDE_DAYS = 60       # a strong-fit ICP tender this many days from its deadline already asks for a bid or no-bid
REPLY_TYPES = ("emailsReplied", "emailsInterested", "interested", "linkedinReplied")
FOLLOW_TYPES = ("emailsOpened", "emailsClicked")
# someone who answered, bounced or asked to stop is not a follow-up
STOP_TYPES = (*REPLY_TYPES, "emailsBounced", "emailsUnsubscribed", "emailsNotInterested", "notInterested")
KINDS = ("reply", "tender", "signal", "follow_up", "rival")
RIVAL_CAP = 2          # at most this many rival contracts ending in "Do today"
SYNC_COOLDOWN_S = 120   # "Sync now" at most once in this many seconds per person: the syncs the last press started are still on their way
SYNC_RUNNING_FOR = timedelta(minutes=30)   # a sync job older than this that never finished no longer counts as running (it would block the button)
_PRIORITY = {"P1": 0, "P2": 1, "P3": 2}
_WB_STRENGTH = {"high": 3, "medium": 2}
_MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), start=1)}
_MON = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_DAY_MONTH = re.compile(r"(?<!\d)(\d{1,2})(?:st|nd|rd|th)?\s+" + _MON + r"(?:,?\s+(20\d\d))?", re.I)
_MONTH_DAY = re.compile(r"\b" + _MON + r"\s*(\d{1,2})(?:st|nd|rd|th)?(?!\d)(?:,?\s+(20\d\d))?", re.I)
_ISO = re.compile(r"\b(20\d\d)-(\d\d)-(\d\d)\b")
_DEADLINE_WORDS = re.compile(r"deadline|clos(e|es|ing)\b|\bdue\b|cut-?off|submission|submit|participation|prequalification|\bbids?\b|applications?", re.I)
# a clause about another notice, an older date or the questions round is not the deadline to show
_NOT_THIS_DEADLINE = re.compile(r"question|clarification|separate|original|superseded|previous|prior|older|earlier", re.I)
_TENDER_WORDS = re.compile(r"\b(tenders?|rfx|rfi|rfp|rfq|procurements?|prequalification|framework|supplier pool|bids?|notice)\b", re.I)
KEY_PATTERN = r"^[a-z_]+:[A-Za-z0-9:._-]{1,200}$"
REPLY_SAME_EMAIL = timedelta(minutes=30)     # a Lemlist reply and a Gmail email from the same person this close together are the same email
CONVERSATION_DAYS = 7                        # "Recent conversations": the last week of email with contacts
CONVERSATIONS_SHOWN = 12                     # people listed (the rest is a count)
CONVERSATION_EVENTS = 3                      # emails shown per person
_THREAD_ID = re.compile(r"^[A-Za-z0-9]{6,40}$")
# words that say nothing about which person to ask for ("Head of ...", "... / Manager")
_ROLE_STOP = {"and", "the", "of", "for", "or", "to", "in", "at", "an", "head", "lead", "manager", "director", "senior", "team", "owner", "group",
              "chief", "officer", "vp", "programme", "program", "relevant", "buyer", "persona"}
_SENIORITY = ((re.compile(r"\b(chief|c[etiodfsx]o|ciso|founder|president|managing director|board|vorstand|prezes)\b", re.I), 0),
              (re.compile(r"\b(vp|vice[- ]president|svp|evp)\b", re.I), 1),
              (re.compile(r"\b(head|director|dyrektor|leiter)\b", re.I), 2),
              (re.compile(r"\b(manager|lead|kierownik)\b", re.I), 3))


# ------------------------------------------------------------------ small helpers

def _iso_date(value: Any) -> date | None:
    m = re.match(r"^\s*(\d{4})-(\d{2})-(\d{2})", str(value or ""))
    if not m:
        return None
    try:
        return date(int(m[1]), int(m[2]), int(m[3]))
    except ValueError:
        return None


def _safe_url(value: Any) -> str | None:
    u = str(value or "").strip()
    return u if re.match(r"^https?://[^\s]+$", u, re.I) else None


def _host(url: str | None) -> str | None:
    if not url:
        return None
    host = (urlsplit(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host or None


def _clean(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _make(day: int, month: int, year: int | None, today: date) -> date | None:
    try:
        d = date(year or today.year, month, day)
    except ValueError:
        return None
    if year is None and d < today - timedelta(days=180):
        d = d.replace(year=d.year + 1)
    return d


def deadline_in(text: str, today: date) -> date | None:
    """The earliest date on or after today that the text gives as a deadline ("closes 30 Nov 2026 12:00", "deadline 1 Dec 2026",
    "participation requests due 21 Dec"). Only clauses that talk about a deadline are read, not those about the questions round, an
    older or superseded date or a separate notice; past dates are ignored."""
    found: list[date] = []
    for sentence in re.split(r"(?<=[.;,])\s+|\s+(?:while|but|whereas)\s+", text or ""):
        if not _DEADLINE_WORDS.search(sentence) or _NOT_THIS_DEADLINE.search(sentence):
            continue
        for m in _DAY_MONTH.finditer(sentence):
            d = _make(int(m[1]), _MONTHS[m[2].lower()[:3]], int(m[3]) if m[3] else None, today)
            if d:
                found.append(d)
        for m in _MONTH_DAY.finditer(sentence):
            d = _make(int(m[2]), _MONTHS[m[1].lower()[:3]], int(m[3]) if m[3] else None, today)
            if d:
                found.append(d)
        for m in _ISO.finditer(sentence):
            try:
                found.append(date(int(m[1]), int(m[2]), int(m[3])))
            except ValueError:
                pass
    upcoming = [d for d in found if d >= today]
    return min(upcoming) if upcoming else None


def _org(o: dict[str, Any] | None, contacts: bool) -> dict[str, Any] | None:
    if not o:
        return None
    return {"id": o["id"], "name": o["name"], "country": o["country"], "region": target_region(o["country"]), "logo_url": o.get("logo_url"),
            "priority": o["list_priority"] if o["list_priority"] in _PRIORITY else None, "relationship": o["relationship"], "tier": o.get("tier"),
            "people": int(o["people"]) if contacts else None, "people_with_email": int(o["people_with_email"]) if contacts else None}


# ------------------------------------------------------------------ reading

def _targets(conn: Conn, p: Principal) -> dict[str, dict[str, Any]]:
    """Target companies the person may see, with how many people we know there and how many we could email."""
    where, args = org_scope_sql(p, "o.id")
    rows = qa(conn, f"""
        SELECT o.id::text AS id, o.display_name AS name, o.country_code AS country, o.logo_url, o.list_priority, o.list_score, o.relationship,
               coalesce(pc.people, 0) AS people, coalesce(pc.with_email, 0) AS people_with_email
        FROM organizations o
        LEFT JOIN (SELECT em.organization_id, count(DISTINCT em.person_id) AS people,
                          count(DISTINCT em.person_id) FILTER (WHERE pe.work_email IS NOT NULL AND NOT pe.suppressed) AS with_email
                   FROM employment em JOIN people pe ON pe.id=em.person_id AND pe.erased_at IS NULL GROUP BY em.organization_id) pc
          ON pc.organization_id=o.id
        WHERE ({where}) AND {target_sql()}""", args)      # noqa: S608
    out = {r["id"]: {**r, "list_score": float(r["list_score"]) if r["list_score"] is not None else None} for r in rows}
    from ..tiers import tiers_for
    for oid, t in tiers_for(conn, list(out)).items():
        out[oid]["tier"] = t                                  # the one account tier, the same on every page
    return out


# The columns of the research log this page reads. Only these leave the database (about half of each row: the log also keeps engineering
# relevance, commercial implication, evidence type, service fit, sources and scores the page does not show).
_LOG_KEYS = ("Status", "Verified event", "Verified Event", "Source Notes", "Recommended Action", "Signal type", "Signal Category", "Event date",
             "Event Date", "Last Verified", "Research date", "Signal Strength", "Relevant Buyer Persona", "Source URL", "Signal ID")
_LOG_FIELDS = "jsonb_strip_nulls(jsonb_build_object(" + ", ".join(f"'{k}', original->'{k}'" for k in _LOG_KEYS) + "))"


def _list_signals(conn: Conn, targets: dict[str, dict[str, Any]], today: date) -> list[dict[str, Any]]:
    """The lead list's research log ("BUYING SIGNAL LOG") at target companies, minus what it marks as past or closed."""
    if not targets:
        return []
    out = []
    for r in qa(conn, f"SELECT organization_id::text AS oid, {_LOG_FIELDS} AS original FROM legacy_account_research "
                      "WHERE kind='buying_signal_log' AND organization_id = ANY(%s::uuid[])", (list(targets),)):
        x = r["original"] or {}
        status = _clean(x.get("Status"))
        if status.lower().startswith(("past", "closed")):
            continue
        text = _clean(x.get("Verified event") or x.get("Verified Event"))
        if not text:
            continue
        notes = " ".join(_clean(x.get(k)) for k in ("Verified event", "Source Notes", "Recommended Action"))
        deadline = deadline_in(notes, today)
        is_tender = bool(deadline) and (status.lower().startswith("open notice") or bool(_TENDER_WORDS.search(text))
                                        or "procure" in _clean(x.get("Signal type")).lower())
        url = _safe_url(x.get("Source URL"))
        sid = re.sub(r"[^A-Za-z0-9._-]", "", str(x.get("Signal ID") or ""))[:40] or hashlib.sha1(text.encode(), usedforsecurity=False).hexdigest()[:12]
        out.append({"oid": r["oid"], "sid": sid, "text": text, "happened": _iso_date(x.get("Event date") or x.get("Event Date")),
                    "checked": _iso_date(x.get("Last Verified") or x.get("Research date")),
                    "category": _clean(x.get("Signal type") or x.get("Signal Category")) or None,
                    "strength": _WB_STRENGTH.get(_clean(x.get("Signal Strength")).lower(), 1),
                    "who": _clean(x.get("Relevant Buyer Persona")) or None, "opener": _clean(x.get("Recommended Action")) or None,
                    "url": url, "deadline": deadline if is_tender else None})
    # The log often holds the same notice twice: an older row and a newer one with a revised deadline. Of the tender rows about the
    # same company and the same day, only the most recently checked ones count as tenders.
    newest: dict[tuple[str, date | None], date] = {}
    for s in out:
        if s["deadline"] and s["checked"]:
            k = (s["oid"], s["happened"])
            newest[k] = max(newest.get(k, s["checked"]), s["checked"])
    for s in out:
        if s["deadline"] and s["checked"] and s["checked"] < newest[(s["oid"], s["happened"])]:
            s["deadline"] = None
            s["superseded"] = True
    return [s for s in out if not s.get("superseded")]


def _checked_signals(conn: Conn, p: Principal, db: Any = None) -> dict[str, Any]:
    """The platform's checked signals only: the lead list's own log is read by ``_list_signals`` with its own rules (tender deadlines, the
    opening question), so the Buying signals page's "your research" (and its dedupe against these signals) stays out of Today."""
    from contextlib import nullcontext

    from .buying_signals import cached_buying_signals
    # The expensive read is kept in ri.page_cache (two minutes, cleared by any change), so Today and the sidebar's counts, which both
    # build this brief, read it once between them instead of once each.
    # With the connection pool (``db``), an older read is answered at once and read again in the background, and the Today page and the
    # sidebar's background read share one read of it (ri.page_cache.get_or_load).
    if db is not None:
        out, _ = cached_buying_signals(db.tx, p, days=NEWS_DAYS, research=False, pooled=True)
        return out
    out, _ = cached_buying_signals(lambda: nullcontext(conn), p, days=NEWS_DAYS, research=False)
    return out


def _tenders(conn: Conn, p: Principal) -> tuple[list[dict[str, Any]], int]:
    """Open official tenders from buyers in our ICP sectors (banks, other financial services, other ICP sectors), and how many there are."""
    from ..tenders import LIGHT_KEYS, open_tenders
    out = open_tenders(conn, p, sector="icp", min_days=0, limit=100, sort="deadline", hydrated=False)
    items = list(out.get("items") or [])
    # Today shows a tender's English title, summary and fit, nothing else of the summary or the official extra fields (about 3 KB a tender,
    # for up to 100 tenders, on every Today and sidebar load): only those three are read, for the tenders that have a summary.
    ids = [i["id"] for i in items if i.get("_has_summary")]
    short = {str(r["id"]): r for r in qa(conn, "SELECT id, summary->>'title_en' AS title_en, summary->>'summary_en' AS summary_en, "
                                               "summary->'fit'->'level' AS level FROM procurement_notices WHERE id = ANY(%s::uuid[])", (ids,))} if ids else {}
    for i in items:
        s = short.get(i["id"])
        i["summary"] = {"title_en": s["title_en"], "summary_en": s["summary_en"], "fit": {"level": s["level"]}} if s else None
        for k in LIGHT_KEYS:
            i.pop(k, None)
    return items, int((out.get("counts") or {}).get("total") or len(items))


def _replies(conn: Conn, p: Principal, since: datetime) -> list[dict[str, Any]]:
    """People who answered our outreach since `since`, newest first, one line per person."""
    where, args = org_scope_sql(p, "em.organization_id")
    rows = qa(conn, f"""
        SELECT * FROM (
          SELECT pe.id::text AS person_id, pe.full_name, la.campaign_name, la.happened_at AS at, em.organization_id::text AS oid, em.title
          FROM lemlist_activities la JOIN people pe ON pe.id=la.person_id AND pe.erased_at IS NULL
          JOIN LATERAL (SELECT e.organization_id, e.title FROM employment e WHERE e.person_id=pe.id ORDER BY e.organization_id LIMIT 1) em ON TRUE
          WHERE la.type = ANY(%s) AND la.happened_at >= %s AND ({where})
          UNION ALL
          SELECT pe.id::text, pe.full_name, sc.name, oe.last_event_at, oe.organization_id::text, em.title
          FROM outbound_enrolments oe JOIN people pe ON pe.id=oe.person_id AND pe.erased_at IS NULL
          LEFT JOIN signal_campaigns sc ON sc.id=oe.signal_campaign_id
          LEFT JOIN LATERAL (SELECT e.organization_id, e.title FROM employment e WHERE e.person_id=pe.id AND e.organization_id=oe.organization_id LIMIT 1) em ON TRUE
          WHERE oe.status IN ('replied','interested') AND oe.last_event_at >= %s AND ({where.replace('em.organization_id', 'oe.organization_id')})
        ) x ORDER BY at DESC""", [list(REPLY_TYPES), since, *args, since, *args])      # noqa: S608
    seen: set[str] = set()
    out = []
    for r in rows:
        if r["person_id"] in seen:
            continue
        seen.add(r["person_id"])
        out.append(r)
    return out


def _answers(conn: Conn, p: Principal, replies: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """For each person whose reply is on Today: the latest email we sent them after that reply, wherever the platform can see it. That
    is an email a colleague wrote to them from their connected Gmail (not one they were only copied on), an answer sent from this app,
    or an email sent in Lemlist outside any campaign (an answer from Lemlist's inbox; the app's own answers come back that way too).
    A reply answered this way no longer waits on anyone's list. Colleagues learn only that someone answered, who and when, never the
    words: the rule every contact_interactions row follows."""
    if not replies:
        return {}
    rows = qa(conn, """
        WITH r(person_id, at) AS (SELECT * FROM unnest(%s::uuid[], %s::timestamptz[]))
        SELECT DISTINCT ON (r.person_id) r.person_id::text AS person_id, x.at, x.via,
               coalesce(u.id, ue.id)::text AS user_id, coalesce(u.display_name, ue.display_name) AS name
        FROM r CROSS JOIN LATERAL (
            SELECT ci.occurred_at AS at, 'gmail' AS via, ci.user_id, NULL::text AS email FROM contact_interactions ci
             WHERE ci.person_id = r.person_id AND ci.channel = 'email' AND ci.direction = 'out' AND ci.occurred_at > r.at
            UNION ALL
            SELECT coalesce(lr.sent_at, lr.created_at), 'app', NULL, lr.created_by FROM lemlist_replies lr
             WHERE lr.person_id = r.person_id AND lr.status = 'sent' AND coalesce(lr.sent_at, lr.created_at) > r.at
            UNION ALL
            SELECT la.happened_at, 'lemlist', NULL, la.send_user_email FROM lemlist_activities la
             WHERE la.person_id = r.person_id AND la.type = 'emailsSent' AND la.campaign_id IS NULL AND la.happened_at > r.at
        ) x
        LEFT JOIN users u ON u.id = x.user_id
        LEFT JOIN users ue ON x.user_id IS NULL AND lower(ue.email) = lower(x.email)
        ORDER BY r.person_id, x.at DESC""", ([r["person_id"] for r in replies], [r["at"] for r in replies]))
    out = {}
    for r in rows:
        mine = r["user_id"] == p.user_id
        out[r["person_id"]] = {"at": r["at"], "via": r["via"], "by_you": mine, "by": None if mine else (_clean(r["name"]) or None)}
    return out


def gmail_link(thread: Any) -> str | None:
    """The Gmail web address of a stored thread (the first signed-in account), or None when the stored id does not look like one."""
    t = str(thread or "")
    return f"https://mail.google.com/mail/u/0/#all/{t}" if _THREAD_ID.match(t) else None


def _gmail_replies(conn: Conn, p: Principal, since: datetime) -> list[dict[str, Any]]:
    """Emails our contacts wrote straight to this person's own Gmail since `since` (stored by the Gmail sync as direction 'in'), newest first,
    one per contact: the subject and Gmail's short snippet (their own mail, so they may read it) and the thread to open. Only the person's own
    mailbox: a colleague's mail is never shown here."""
    rows = qa(conn, """
        SELECT DISTINCT ON (ci.person_id) ci.person_id::text AS person_id, pe.full_name, ci.title AS subject, ci.gist AS snippet, ci.occurred_at AS at,
               ci.meta->>'thread' AS thread, coalesce(ci.organization_id, em.organization_id)::text AS oid, em.title
        FROM contact_interactions ci JOIN people pe ON pe.id=ci.person_id AND pe.erased_at IS NULL AND NOT pe.suppressed
        LEFT JOIN LATERAL (SELECT e.organization_id, e.title FROM employment e WHERE e.person_id=pe.id
                           ORDER BY (e.organization_id = ci.organization_id) DESC NULLS LAST, e.organization_id LIMIT 1) em ON TRUE
        WHERE ci.user_id=%s AND ci.channel='email' AND ci.direction='in' AND ci.occurred_at >= %s
        ORDER BY ci.person_id, ci.occurred_at DESC""", (p.user_id, since))
    return [{**r, "via": "gmail", "campaign_name": None} for r in rows]


def _merge_replies(lemlist: list[dict[str, Any]], gmail: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One reply per person from both channels, newest first. When a person answered in both, the newer one is kept and both channels are
    named; a Lemlist reply and its copy in Gmail (Lemlist sends from the seller's mailbox, so the answer lands there too) are one reply,
    kept as the Lemlist one, which can be answered from here."""
    by_person: dict[str, dict[str, Any]] = {}
    for r in lemlist:
        by_person[r["person_id"]] = {**r, "via": "lemlist", "channels": ["lemlist"]}
    for g in gmail:
        lem = by_person.get(g["person_id"])
        if not lem:
            by_person[g["person_id"]] = {**g, "channels": ["gmail"]}
        elif g["at"] > lem["at"] + REPLY_SAME_EMAIL:
            by_person[g["person_id"]] = {**g, "channels": ["gmail", "lemlist"]}
        else:
            lem["channels"] = ["lemlist", "gmail"]
    return sorted(by_person.values(), key=lambda r: r["at"], reverse=True)


def _conversations(conn: Conn, p: Principal, now: datetime) -> dict[str, Any]:
    """"Recent conversations": the last CONVERSATION_DAYS days of email with contacts, one line per person, newest first, so the seller sees
    what moved even when nothing is left to answer. A person is listed when someone wrote: they wrote to this person's Gmail or answered a
    campaign (Lemlist), this person wrote to them from Gmail, or an email went to them from Lemlist's inbox; the campaign's own steps to
    the people listed are shown beside it. Only this person's OWN Gmail is read here (its subjects are theirs to see) and Lemlist, which the
    whole team sees; a colleague's Gmail counts only for "answered" (who and when, never the words). The status: waiting for you (they
    wrote last and nobody has answered), answered, or you are waiting for them (only our side wrote)."""
    start = now - timedelta(days=CONVERSATION_DAYS)
    rows = qa(conn, """
        SELECT * FROM (
          SELECT ci.person_id::text AS person_id, ci.occurred_at AS at, CASE WHEN ci.direction IN ('in', 'out') THEN ci.direction ELSE 'both' END AS way,
                 'gmail' AS via, ci.title AS subject, NULL::text AS campaign, NULL::int AS step, NULL::text AS by_email, ci.organization_id::text AS oid
          FROM contact_interactions ci
          WHERE ci.user_id = %s AND ci.channel = 'email' AND ci.occurred_at >= %s AND ci.occurred_at <= %s AND ci.person_id IS NOT NULL
          UNION ALL
          SELECT la.person_id::text, la.happened_at, CASE WHEN la.type = 'emailsReplied' THEN 'in' ELSE 'out' END, 'lemlist', la.subject, la.campaign_name,
                 NULL::int, CASE WHEN la.type = 'emailsSent' THEN la.send_user_email END, NULL::text
          FROM lemlist_activities la
          WHERE la.person_id IS NOT NULL AND la.happened_at >= %s AND la.happened_at <= %s
            AND (la.type = 'emailsReplied' OR (la.type = 'emailsSent' AND la.campaign_id IS NULL))
        ) x ORDER BY at DESC LIMIT 400""", (p.user_id, start, now, start, now))
    pids = list(dict.fromkeys(r["person_id"] for r in rows))
    if not pids:
        return {"days": CONVERSATION_DAYS, "items": [], "total": 0, "more": 0}
    # the campaign's own steps to these people, as context (a step alone never lists anybody: there would be hundreds a week)
    rows += qa(conn, """
        SELECT la.person_id::text AS person_id, la.happened_at AS at, 'step' AS way, 'lemlist' AS via, la.subject, la.campaign_name AS campaign,
               la.sequence_step AS step, la.send_user_email AS by_email, NULL::text AS oid
        FROM lemlist_activities la WHERE la.person_id = ANY(%s::uuid[]) AND la.type = 'emailsSent' AND la.campaign_id IS NOT NULL
          AND la.happened_at >= %s AND la.happened_at <= %s ORDER BY la.happened_at DESC LIMIT 400""", (pids, start, now))
    people = {r["id"]: r for r in qa(conn, """
        SELECT pe.id::text AS id, pe.full_name AS name, em.organization_id::text AS oid, em.title
        FROM people pe LEFT JOIN LATERAL (SELECT e.organization_id, e.title FROM employment e WHERE e.person_id = pe.id
                                          ORDER BY (e.valid_to IS NULL) DESC, e.observed_at DESC NULLS LAST, e.organization_id LIMIT 1) em ON TRUE
        WHERE pe.id = ANY(%s::uuid[]) AND pe.erased_at IS NULL AND NOT pe.suppressed""", (pids,))}
    org_of = {pid: next((r["oid"] for r in rows if r["person_id"] == pid and r["oid"]), None) or (people[pid]["oid"] if pid in people else None) for pid in pids}
    where, args = org_scope_sql(p, "o.id")
    oids = list({o for o in org_of.values() if o})
    orgs = {r["id"]: r for r in qa(conn, f"SELECT o.id::text AS id, o.display_name AS name, o.logo_url, ({where}) AS visible FROM organizations o "
                                         "WHERE o.id = ANY(%s::uuid[])", [*args, oids])} if oids else {}        # noqa: S608
    names = {str(r["email"]).lower(): _clean(r["display_name"]) or None for r in qa(conn, "SELECT email, display_name FROM users WHERE lower(email) = ANY(%s)",
                                                                                   (list({str(r["by_email"]).lower() for r in rows if r["by_email"]}),))}

    def allowed(pid: str) -> bool:
        if pid not in people:
            return False                                       # erased or asked not to be contacted
        o = org_of.get(pid)
        if o:
            return bool(orgs.get(o, {}).get("visible"))
        return any(r["person_id"] == pid and r["via"] == "gmail" for r in rows)       # nobody's account: only from the person's own mailbox

    def by(r: dict[str, Any]) -> str | None:
        if r["via"] == "gmail":
            return "you" if r["way"] == "out" else None
        e = str(r["by_email"] or "").lower()
        return None if not e else "you" if e == p.email.lower() else names.get(e) or None

    # one email seen twice (a Lemlist email is also in the seller's Gmail) is one line, named with both channels
    events: dict[str, list[dict[str, Any]]] = {}
    for r in sorted(rows, key=lambda r: r["at"]):
        pid = r["person_id"]
        if not allowed(pid):
            continue
        side = "in" if r["way"] == "in" else "both" if r["way"] == "both" else "out"
        ev = {"at": r["at"], "way": r["way"], "via": r["via"], "channels": [r["via"]], "subject": _clean(r["subject"]) or None,
              "campaign": _clean(r["campaign"]) or None, "step": int(r["step"]) + 1 if r["step"] is not None else None, "by": by(r), "side": side}
        twin = next((e for e in events.get(pid, []) if e["side"] == side and r["via"] not in e["channels"] and abs(e["at"] - r["at"]) <= REPLY_SAME_EMAIL), None)
        if twin:
            twin["channels"].append(r["via"])
            if r["via"] == "lemlist":                         # Lemlist knows the campaign and the step
                twin.update({k: ev[k] or twin[k] for k in ("way", "campaign", "step", "subject", "by")})
            continue
        events.setdefault(pid, []).append(ev)
    if not events:
        return {"days": CONVERSATION_DAYS, "items": [], "total": 0, "more": 0}
    last_in = {pid: max(e["at"] for e in evs if e["side"] == "in") for pid, evs in events.items() if any(e["side"] == "in" for e in evs)}
    answers = _answers(conn, p, [{"person_id": pid, "at": at} for pid, at in last_in.items()])
    items = []
    for pid, evs in events.items():
        newest = sorted(evs, key=lambda e: e["at"], reverse=True)
        ans = answers.get(pid)
        status = ("answered" if ans else "waiting_you") if pid in last_in else "waiting_them" if any(e["side"] == "out" for e in evs) else None
        o = orgs.get(org_of.get(pid) or "")
        person = people[pid]
        items.append({"person": {"id": pid, "name": person["name"], "title": person["title"]},
                      "organization": {"id": o["id"], "name": o["name"], "logo_url": o["logo_url"]} if o else None,
                      "status": status, "answer": {"at": ans["at"], "via": ans["via"], "by_you": ans["by_you"], "by": ans["by"]} if ans and status == "answered" else None,
                      "last_at": newest[0]["at"], "emails": len(evs),
                      "events": [{k: v for k, v in e.items() if k != "side"} for e in newest[:CONVERSATION_EVENTS]]})
    items.sort(key=lambda i: i["last_at"], reverse=True)
    shown = items[:CONVERSATIONS_SHOWN]
    audit(conn, actor=p.email, operation="pii_read", record_type="today_conversations", record_id=None, detail={"count": len(shown)})
    return {"days": CONVERSATION_DAYS, "items": shown, "total": len(items), "more": max(0, len(items) - len(shown))}


def _reopened(conn: Conn, p: Principal, keys: list[str]) -> dict[str, datetime]:
    """When the person last put each of these items back on the list ("Still waiting" on a reply the platform took as answered)."""
    if not keys:
        return {}
    rows = qa(conn, "SELECT detail->>'key' AS key, max(at) AS at FROM product_events WHERE user_id=%s AND event='today_item' "
                    "AND detail->>'outcome'='undo' AND detail->>'key' = ANY(%s) GROUP BY 1", (p.user_id, keys))
    return {r["key"]: r["at"] for r in rows}


def _follow_ups(conn: Conn, p: Principal, now: datetime) -> list[dict[str, Any]]:
    """People who clicked a link in our email, or opened it at least twice, in the last week, and never answered, bounced or asked to
    stop: worth a short personal follow-up. Newest first, one line per person."""
    where, args = org_scope_sql(p, "em.organization_id")
    return qa(conn, f"""
        SELECT pe.id::text AS person_id, pe.full_name, em.organization_id::text AS oid, em.title, max(la.happened_at) AS at,
               (array_agg(la.campaign_name ORDER BY la.happened_at DESC))[1] AS campaign_name,
               count(*) FILTER (WHERE la.type='emailsOpened') AS opens, count(*) FILTER (WHERE la.type='emailsClicked') AS clicks
        FROM lemlist_activities la JOIN people pe ON pe.id=la.person_id AND pe.erased_at IS NULL AND NOT pe.suppressed
        JOIN LATERAL (SELECT e.organization_id, e.title FROM employment e WHERE e.person_id=pe.id ORDER BY e.organization_id LIMIT 1) em ON TRUE
        WHERE la.type = ANY(%s) AND la.happened_at >= %s AND ({where})
          AND NOT EXISTS (SELECT 1 FROM lemlist_activities x WHERE x.person_id=pe.id AND x.type = ANY(%s))
          AND NOT EXISTS (SELECT 1 FROM outbound_enrolments oe WHERE oe.person_id=pe.id AND oe.status <> 'pushed')
        GROUP BY pe.id, pe.full_name, em.organization_id, em.title
        HAVING count(*) FILTER (WHERE la.type='emailsClicked') > 0 OR count(*) FILTER (WHERE la.type='emailsOpened') >= 2
        ORDER BY max(la.happened_at) DESC LIMIT 20""", [list(FOLLOW_TYPES), now - timedelta(days=FOLLOW_DAYS), *args, list(STOP_TYPES)])  # noqa: S608


# where a sorted reply goes on the list (build 8): interested, unsure and not yet sorted stay first; out of office and "not now" leave it
# ("not now" comes back on its revive date, below)
REPLY_RANK = {"wrong_person": 2.5, "no": 4.8}
REVIVE_DAYS = 14         # a "not now" reply stays on the list this long after its revive date, unless done or answered


def _revivals(conn: Conn, p: Principal, now: datetime) -> list[dict[str, Any]]:
    """Replies labelled "not now" whose revive date has come (build 8), for people who have not written again and to whom nobody has
    written since that date. One per person, newest revive date first."""
    where, args = org_scope_sql(p, "em.organization_id")
    today = now.date()
    return qa(conn, f"""
        SELECT * FROM (
          SELECT DISTINCT ON (pe.id) pe.id::text AS person_id, pe.full_name, la.campaign_name, la.happened_at AS at, rl.revive_on,
                 em.organization_id::text AS oid, em.title, left(la.body_text, 300) AS said
          FROM reply_labels rl JOIN lemlist_activities la ON la.id = rl.activity_id
          JOIN people pe ON pe.id = la.person_id AND pe.erased_at IS NULL AND NOT pe.suppressed
          JOIN LATERAL (SELECT e.organization_id, e.title FROM employment e WHERE e.person_id = pe.id
                        ORDER BY (e.valid_to IS NULL) DESC, e.organization_id LIMIT 1) em ON TRUE
          WHERE rl.label = 'not_now' AND rl.revive_on <= %s AND rl.revive_on > %s AND ({where})
            AND NOT EXISTS (SELECT 1 FROM lemlist_activities x WHERE x.person_id = pe.id AND x.type = ANY(%s) AND x.happened_at > la.happened_at)
            AND NOT EXISTS (SELECT 1 FROM contact_interactions ci WHERE ci.person_id = pe.id AND ci.channel = 'email' AND ci.direction = 'out'
                            AND ci.occurred_at >= rl.revive_on)
          ORDER BY pe.id, rl.revive_on DESC
        ) x ORDER BY revive_on DESC LIMIT 20""", [today, today - timedelta(days=REVIVE_DAYS), *args, list(STOP_TYPES)])   # noqa: S608


ASKED_RANK = 0.5        # they wrote to us (REL-07, build 10): right behind replies, before close deadlines
ASKED_STEP = "Answer what they asked today, then suggest a short call. A fast answer matters most here."


def _asked_us(conn: Conn, p: Principal, targets: dict[str, dict[str, Any]], now: datetime) -> list[dict[str, Any]]:
    """Active REL-07 signals (a Pipedrive deal entering Webform MQL): for the deal's Pipedrive owner, and for anyone whose target account it is.
    Never a person who asked not to be contacted, and only companies the reader may see."""
    where, params = org_scope_sql(p, "s.organization_id")
    return qa(conn, f"""
        SELECT s.id::text AS sid, s.organization_id::text AS oid, s.strength, e.summary, e.attrs, pe.full_name,
               (CASE WHEN e.event_at > now() THEN s.effective_from ELSE coalesce(e.event_at, e.pub_at, s.effective_from) END) AS happened
        FROM signals s JOIN events e ON e.id = s.event_id AND e.subject_org_id = s.organization_id
        LEFT JOIN people pe ON pe.id = (e.attrs->>'person_id')::uuid AND pe.erased_at IS NULL
        WHERE s.rule_id = 'REL-07' AND s.status = 'active' AND (s.expires_at IS NULL OR s.expires_at > now()) AND e.lifecycle_status = 'active'
          AND NOT coalesce(pe.suppressed, false) AND ({where})
          AND (s.organization_id = ANY(%s::uuid[]) OR ((e.attrs->>'deal_owner_id') IS NOT NULL AND (e.attrs->>'deal_owner_id')::bigint = %s))
        ORDER BY (CASE WHEN e.event_at > now() THEN s.effective_from ELSE coalesce(e.event_at, e.pub_at, s.effective_from) END) DESC LIMIT 30""",          # noqa: S608
              [*params, list(targets), p.pipedrive_user_id or -1])


def _engaged_offers(conn: Conn, items: list[dict[str, Any]]) -> None:
    """SP-12, Engaged and triggered (build 10): where someone at the company engaged with us lately (REL-01, 02 or 07), a core signal's offer
    becomes SP-12's, keeping the core play's offer and first step and allowing the offer email. Not for a tender or a prime route."""
    from ..buyer.plays import ENGAGEMENT_RULES, engaged_offer
    oids = list({a["organization"]["id"] for a in items if a.get("organization") and (a.get("offer") or {}).get("play_id")})
    if not oids:
        return
    engaged = {r["oid"] for r in qa(conn, "SELECT DISTINCT organization_id::text AS oid FROM signals WHERE organization_id = ANY(%s::uuid[]) "
                                          "AND rule_id = ANY(%s) AND status='active' AND (expires_at IS NULL OR expires_at > now())",
                                    (oids, list(ENGAGEMENT_RULES)))}
    for a in items:
        o = a.get("offer") or {}
        if a.get("organization") and a["organization"]["id"] in engaged and o.get("play_id") not in (None, "SP-08", "SP-09", "SP-12"):
            sp12 = engaged_offer(o["play_id"])
            if sp12 and sp12.get("live"):
                a["offer"] = sp12


def _champion_moves(conn: Conn, org_ids: list[str], now: datetime) -> list[dict[str, Any]]:
    """Fresh REL-03 signals for a past champion (build 5) at the given target accounts; never a person who asked not to be contacted."""
    if not org_ids:
        return []
    return qa(conn, """
        SELECT s.id::text AS sid, s.organization_id::text AS oid, s.strength, e.summary, e.attrs, pe.full_name,
               (CASE WHEN e.event_at > now() THEN s.effective_from ELSE coalesce(e.event_at, e.pub_at, s.effective_from) END) AS happened
        FROM signals s JOIN events e ON e.id = s.event_id AND e.subject_org_id = s.organization_id
        JOIN people pe ON pe.id = (e.attrs->>'person_id')::uuid AND pe.erased_at IS NULL AND NOT pe.suppressed
        WHERE s.rule_id = 'REL-03' AND s.status = 'active' AND (s.expires_at IS NULL OR s.expires_at > now())
          AND e.lifecycle_status = 'active' AND (e.attrs->>'former_champion')::boolean
          AND s.organization_id = ANY(%s::uuid[]) AND (CASE WHEN e.event_at > now() THEN s.effective_from ELSE coalesce(e.event_at, e.pub_at, s.effective_from) END) BETWEEN %s AND %s
        ORDER BY (CASE WHEN e.event_at > now() THEN s.effective_from ELSE coalesce(e.event_at, e.pub_at, s.effective_from) END) DESC LIMIT 50""", (org_ids, now - timedelta(days=FRESH_DAYS), now))


def _words(text: Any) -> set[str]:
    return {w for w in re.findall(r"[a-zà-ž]{2,}", str(text or "").lower()) if w not in _ROLE_STOP}


def _seniority(title: str | None, listed: str | None) -> int:
    for rx, rank in _SENIORITY:
        if rx.search(listed or "") or rx.search(title or ""):
            return rank
    return 5


def _committee(title: str | None, seniority: str | None, persona: str | None, role: str | None, by_hand: str | None = None) -> str | None:
    try:
        from .profiles import committee_group
    except ImportError:     # pragma: no cover - the company page module is optional here
        return None
    return committee_group(title, seniority, persona, role, by_hand)


def _contacts(conn: Conn, p: Principal, ask_for: dict[str, str | None]) -> dict[str, dict[str, Any]]:
    """The people we know at each company (organisation id -> who to ask for), best match first: the person whose job title matches
    the role the research suggests, then the lead list's priority, then seniority, then whether we hold an email address. People who
    asked not to be contacted are left out. Only for people allowed to see contacts; the read is audited."""
    if not ask_for or not p.can("contacts.read"):
        return {}
    rows = qa(conn, """
        SELECT DISTINCT ON (e.organization_id, pe.id) e.organization_id::text AS oid, pe.id::text AS id, pe.full_name AS name, e.title,
               pe.photo_url, pe.work_email IS NOT NULL AS has_email, pe.committee_role_override,
               (SELECT ps.detail FROM person_sources ps WHERE ps.person_id=pe.id AND ps.system='sheets' ORDER BY ps.first_seen_at DESC LIMIT 1) AS lead
        FROM employment e JOIN people pe ON pe.id=e.person_id AND pe.erased_at IS NULL AND NOT pe.suppressed
        WHERE e.organization_id = ANY(%s::uuid[])
        ORDER BY e.organization_id, pe.id, (e.valid_to IS NULL) DESC, e.observed_at DESC NULLS LAST""", (list(ask_for),))
    by_org: dict[str, list[tuple[tuple[Any, ...], dict[str, Any]]]] = {}
    for r in rows:
        lead = r["lead"] if isinstance(r["lead"], dict) else {}
        listed = {k: _clean(lead.get(k)) for k in ("seniority", "persona", "committee_role", "priority") if _clean(lead.get(k)) not in ("", "Unknown")}
        match = len(_words(ask_for.get(r["oid"])) & _words(f"{r['title'] or ''} {listed.get('persona', '')}"))
        rank = (-match, _PRIORITY.get(listed.get("priority", ""), 5), _seniority(r["title"], listed.get("seniority")), 0 if r["has_email"] else 1,
                (r["name"] or "").casefold())
        by_org.setdefault(r["oid"], []).append((rank, {
            "id": r["id"], "name": r["name"], "title": r["title"], "photo_url": _safe_url(r["photo_url"]), "has_email": bool(r["has_email"]),
            "matches": match > 0,
            "committee": _committee(r["title"], listed.get("seniority"), listed.get("persona"), listed.get("committee_role"), r["committee_role_override"])}))
    out = {oid: {"people": [x for _, x in sorted(people, key=lambda t: t[0])[:CONTACTS_SHOWN]], "total": len(people)}
           for oid, people in by_org.items()}
    shown = sum(len(v["people"]) for v in out.values())
    if shown:
        audit(conn, actor=p.email, operation="pii_read", record_type="today_brief", record_id=None, detail={"count": shown})
    return out


def _fits(conn: Conn, oids: list[str]) -> dict[str, dict[str, Any]]:
    """The best-fit service for each company, from the fit engine (``ri.solutions.best_fit_many``: {org id: {service, label, level,
    why}}) when it is installed. Anything it cannot answer is simply left out: the page works without it."""
    if not oids:
        return {}
    try:
        best_fit_many = importlib.import_module("ri.solutions").best_fit_many
    except (ImportError, AttributeError):
        return {}
    try:
        with conn.transaction():        # a savepoint: a failure here must not spoil the rest of the brief
            raw = best_fit_many(conn, oids)
    except Exception:       # noqa: BLE001 - optional enrichment of the page
        log.warning("today: best-fit services unavailable", exc_info=True)
        return {}
    out: dict[str, dict[str, Any]] = {}
    for oid, fit in (raw or {}).items() if isinstance(raw, dict) else ():
        if not isinstance(fit, dict):
            continue
        name = _clean(fit.get("label") or fit.get("name"))
        if name and fit.get("level") != "weak":
            out[str(oid)] = {"service": fit.get("service"), "name": name, "level": fit.get("level"), "why": _clean(fit.get("why")) or None}
    return out


def _done_today(conn: Conn, p: Principal, now: datetime) -> list[dict[str, Any]]:
    """What the person marked done or "not now" since the start of today (an "undo" takes it back): the page's progress."""
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    rows = qa(conn, """
        SELECT DISTINCT ON (pe.detail->>'key') pe.detail->>'key' AS key, pe.detail->>'outcome' AS outcome, pe.detail->>'label' AS label,
               pe.detail->>'kind' AS kind, pe.detail->>'slot' AS slot, pe.organization_id::text AS oid, o.display_name AS org_name, o.logo_url, pe.at
        FROM product_events pe LEFT JOIN organizations o ON o.id=pe.organization_id
        WHERE pe.user_id=%s AND pe.event='today_item' AND pe.at >= %s AND pe.detail->>'outcome' <> 'opened'
        ORDER BY pe.detail->>'key', pe.at DESC""", (p.user_id, start))
    out = []
    for r in sorted(rows, key=lambda r: r["at"]):
        if r["outcome"] not in SHOWN_DONE:
            continue
        kind = r["kind"] if r["kind"] in KINDS else {"reply": "reply", "tender": "tender", "follow": "follow_up"}.get(r["key"].split(":")[0], "signal")
        out.append({"key": r["key"], "outcome": r["outcome"], "kind": kind, "slot": "next" if r["slot"] == "next" else "today",
                    "organization_id": r["oid"], "logo_url": r["logo_url"], "label": r["org_name"] or _clean(r["label"]) or None, "at": r["at"]})
    return out


def _campaigns(conn: Conn, p: Principal, since: datetime) -> list[dict[str, Any]]:
    mine = p.role in {"sales_manager", "admin"}
    return qa(conn, """
        SELECT c.id::text AS id, c.name, c.pushed_at AS at,
               (SELECT count(*) FROM signal_campaign_members m WHERE m.campaign_id=c.id AND m.included) AS people
        FROM signal_campaigns c
        WHERE c.pushed_at >= %s AND c.status <> 'archived' AND (c.created_by=%s OR %s)
        ORDER BY c.pushed_at DESC LIMIT 10""", (since, p.email, mine))


def _live_campaigns(conn: Conn, p: Principal) -> int:
    mine = p.role in {"sales_manager", "admin"}
    row = q1(conn, "SELECT count(*) AS n FROM signal_campaigns WHERE pushed_at IS NOT NULL AND status NOT IN ('archived') "
                   "AND (created_by=%s OR %s)", (p.email, mine))
    return int(row["n"]) if row else 0


def _hidden(conn: Conn, p: Principal, now: datetime) -> set[str]:
    """Items this person marked done (hidden 30 days) or "not now" (3 days); an "undo" after either brings the item back."""
    rows = qa(conn, """
        SELECT DISTINCT ON (detail->>'key') detail->>'key' AS key, detail->>'outcome' AS outcome, at
        FROM product_events WHERE user_id=%s AND event='today_item' AND at > %s AND detail->>'outcome' <> 'opened'
        ORDER BY detail->>'key', at DESC""", (p.user_id, now - timedelta(days=max(DONE_DAYS.values()))))
    return {r["key"] for r in rows if r["outcome"] in DONE_DAYS and r["at"] > now - timedelta(days=DONE_DAYS[r["outcome"]])}


def _visit(conn: Conn, p: Principal, now: datetime, record: bool = True) -> tuple[datetime, datetime | None]:
    """Where "new" starts: the person's last visit before today (at most 14 days back, at least a day), or a week on a first visit.
    Records this visit, unless `record` is False (the daily brief email reads the same list without counting as a visit)."""
    start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    row = q1(conn, "SELECT max(at) AS at FROM product_events WHERE user_id=%s AND event='today_viewed' AND at < %s", (p.user_id, start_of_day))
    last = row["at"] if row else None
    if record:
        conn.execute("INSERT INTO product_events(user_id, event, detail) VALUES (%s,'today_viewed',%s)", (p.user_id, jb({"where": "today"})))
    if last is None:
        return now - timedelta(days=FIRST_VISIT_DAYS), None
    return max(min(last, now - timedelta(days=1)), now - timedelta(days=MAX_SINCE_DAYS)), last


def _next_up(conn: Conn, targets: dict[str, dict[str, Any]], skip: set[str], contacts: bool) -> list[dict[str, Any]]:
    """The lead list's top-priority companies and the list's own next step: where to look when nothing is urgent."""
    ranked = sorted((o for o in targets.values() if o["id"] not in skip and o["list_priority"] in _PRIORITY),
                    key=lambda o: (_PRIORITY[o["list_priority"]], -(o["list_score"] or 0), o["name"].lower()))[:3]
    if not ranked:
        return []
    notes = {r["oid"]: r["original"] or {} for r in qa(conn, """
        SELECT DISTINCT ON (organization_id) organization_id::text AS oid, original FROM legacy_account_research
        WHERE kind='master_account' AND organization_id = ANY(%s::uuid[]) ORDER BY organization_id, observed_at DESC""",
        ([o["id"] for o in ranked],))}
    return [{"organization": _org(o, contacts), "next_step": _clean(notes.get(o["id"], {}).get("Next Action")) or None,
             "signal": _clean(notes.get(o["id"], {}).get("Latest Linked Event") or notes.get(o["id"], {}).get("Strongest Buying Signal")) or None}
            for o in ranked]


# ------------------------------------------------------------------ the brief

def brief(conn: Conn, p: Principal, *, now: datetime | None = None, settings: Any = None, conversations: bool = True, record_visit: bool = True,
          db: Any = None) -> dict[str, Any]:
    from ..outbound.signal_campaigns import ANGLES, DEFAULT_ANGLE

    now = now or datetime.now(timezone.utc)
    today = now.date()
    contacts = p.can("contacts.read")
    since, last_visit = _visit(conn, p, now, record_visit)
    hidden = _hidden(conn, p, now)
    done_today = _done_today(conn, p, now)
    # a company whose news was marked done or "not now" stays quiet for that while: its other news does not take the empty place
    quiet = {k.split(":")[1] for k in hidden if k.startswith(("signal:", "list:"))}
    targets = _targets(conn, p)

    candidates: list[dict[str, Any]] = []       # every possible "Do today" item; `rank` decides the order
    news: list[dict[str, Any]] = []             # every "new since" line (filtered against the chosen actions at the end)
    with_news: set[str] = set()

    # 1. replies: the person is waiting for an answer
    if contacts:
        from ..outbound.replies import latest_replies
        reply_since = now - timedelta(days=max(REPLY_DAYS, (now - since).days + 1))
        # replies to our campaigns (Lemlist) and emails contacts at target accounts wrote straight to this person's Gmail: one per person
        replies = _merge_replies(_replies(conn, p, reply_since), [g for g in _gmail_replies(conn, p, reply_since) if g["oid"] in targets])
        said = latest_replies(conn, [r["person_id"] for r in replies if r["via"] == "lemlist"])     # what they wrote, and whether it can be answered from here
        from ..reply_sorter import labels_for
        sorted_as = labels_for(conn, [v["activity_id"] for v in said.values()])                  # what each reply asks for (build 8)
        for v in said.values():
            v["label"] = sorted_as.get(v["activity_id"])
        handled = _answers(conn, p, replies)                                # answered since, in Gmail, from here or in Lemlist
        reopened = _reopened(conn, p, [f"reply:{r['person_id']}:{r['at']:%Y%m%d}" for r in replies])
        marked = {d["key"] for d in done_today}
        start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
        for r in replies:
            o = targets.get(r["oid"]) or (q1(conn, "SELECT id::text AS id, display_name AS name, country_code AS country, logo_url, list_priority, list_score, "
                                                   "relationship, 0 AS people, 0 AS people_with_email FROM organizations WHERE id=%s", (r["oid"],)) if r["oid"] else None)
            key = f"reply:{r['person_id']}:{r['at']:%Y%m%d}"
            gm = r["via"] == "gmail"
            item = {"key": key, "kind": "reply", "via": r["via"], "channels": r["channels"], "organization": _org(o, contacts),
                    "title": (_clean(r["subject"]) or None) if gm else r["campaign_name"], "text": None,
                    "happened": r["at"], "person": {"id": r["person_id"], "name": r["full_name"], "title": r["title"]}, "strength": 3,
                    "reply": None if gm else said.get(r["person_id"]),
                    # an email to the seller's own Gmail: what they wrote is Gmail's snippet, answered in Gmail (this app answers Lemlist replies only)
                    "gmail": {"subject": _clean(r["subject"]) or None, "snippet": _clean(r["snippet"]) or None, "url": gmail_link(r["thread"])} if gm else None}
            ans = handled.get(r["person_id"])
            if ans and not (key in reopened and reopened[key] > ans["at"]):
                # answered since: off the list without anyone pressing Done. Answered today, it counts as done today, so the progress
                # says so and the list does not refill. "Still waiting" (an undo) after the answer puts it back.
                if ans["at"] >= start_of_day and key not in marked and key not in hidden:
                    org = item["organization"] or {}
                    done_today.append({"key": key, "outcome": "answered", "kind": "reply", "slot": "today", "organization_id": org.get("id"),
                                       "logo_url": org.get("logo_url"), "label": org.get("name") or r["full_name"], "at": ans["at"],
                                       "answer": {**ans, "person": r["full_name"]}})
            elif r["at"] >= now - timedelta(days=REPLY_DAYS):
                lab = ((item["reply"] or {}).get("label") or {}).get("label")
                if lab not in ("out_of_office", "not_now"):        # away, or back on the list on its revive date
                    candidates.append({**item, "rank": (REPLY_RANK.get(lab, 0), -r["at"].timestamp())})
            if r["at"] >= since:
                news.append({"key": key, "kind": "reply", "at": r["at"], "organization": item["organization"], "person": item["person"],
                             "text": item["title"], "via": r["via"]})
        done_today.sort(key=lambda d: d["at"])
        # people who clicked or kept opening our email and have not answered: a short personal follow-up
        for r in _follow_ups(conn, p, now):
            o = targets.get(r["oid"]) if r["oid"] else None
            candidates.append({"key": f"follow:{r['person_id']}:{r['at']:%Y%m%d}", "kind": "follow_up", "organization": _org(o, contacts),
                               "title": r["campaign_name"], "text": None, "happened": r["at"], "strength": 2,
                               "person": {"id": r["person_id"], "name": r["full_name"], "title": r["title"]},
                               "engagement": {"opens": int(r["opens"]), "clicks": int(r["clicks"])},
                               "rank": (3.5, -r["at"].timestamp())})
        # people who said "not now" and named a time that has come: try again (build 8)
        for r in _revivals(conn, p, now):
            o = targets.get(r["oid"]) if r["oid"] else None
            candidates.append({"key": f"revive:{r['person_id']}:{r['revive_on']:%Y%m%d}", "kind": "follow_up", "organization": _org(o, contacts),
                               "title": r["campaign_name"], "text": None, "happened": r["at"], "strength": 2,
                               "person": {"id": r["person_id"], "name": r["full_name"], "title": r["title"]},
                               "revive": {"said_at": r["at"], "revive_on": r["revive_on"], "said": _clean(r["said"]) or None},
                               # they asked us to come back today: warmer than news, behind replies and close deadlines
                               "rank": (2.4, -r["at"].timestamp())})

    # 2. official tenders from ICP buyers
    tenders, tender_count = _tenders(conn, p)
    for t in tenders:
        acc = (t.get("account") or {}) if isinstance(t.get("account"), dict) else {}
        o = targets.get(str(acc.get("id"))) if acc.get("id") else None
        summary = t.get("summary") if isinstance(t.get("summary"), dict) else {}
        deadline = datetime.fromisoformat(t["deadline"]) if isinstance(t.get("deadline"), str) else t.get("deadline")
        days_left = t.get("days_left")
        url = _safe_url(t.get("url"))
        key = f"tender:{t['id']}"
        title = _clean(summary.get("title_en") or t.get("title"))
        item = {"key": key, "kind": "tender", "organization": _org(o, contacts), "buyer": _clean(t.get("buyer")) or None,
                "title": title, "text": _clean(summary.get("summary_en")) or None, "happened": t.get("published"),
                "deadline": deadline, "days_left": days_left, "source": {"name": t.get("source"), "url": url}, "strength": 3,
                "fit": ((summary.get("fit") or {}).get("level")) if isinstance(summary.get("fit"), dict) else None,
                "value_eur": t.get("value_eur"), "tender_id": t.get("notice_id"), "offer": for_rules(["SRC-01"])}      # a public tender: the supplier-entry play
        item["decide"] = item["fit"] in ("strong", "possible")          # bid or no bid: the answer is the action (ItemIn outcome bid / no_bid)
        if days_left is not None and days_left <= TENDER_DAYS:
            candidates.append({**item, "rank": (1 if days_left <= 7 else 2, days_left)})
        elif days_left is not None and item["fit"] == "strong" and days_left <= DECIDE_DAYS:
            candidates.append({**item, "rank": (2.6, days_left)})      # a strong fit: decide while there is time to prepare
        published = datetime.fromisoformat(t["published"]) if isinstance(t.get("published"), str) else t.get("published")
        if published and published >= since:
            news.append({"key": key, "kind": "tender", "at": published, "organization": item["organization"], "buyer": item["buyer"],
                         "text": title, "deadline": deadline, "url": url})

    # 3. buying signals the platform checked (and tenders it found at target companies)
    checked = _checked_signals(conn, p, db)
    who_by_rule = {k["rule_id"]: k.get("who_to_contact") for k in checked.get("kinds", [])}
    for c in checked.get("companies", []):
        org = c["organization"]
        o = targets.get(org["id"])
        if not o:
            continue
        with_news.add(org["id"])
        if c.get("verdict") != "core" and int(c["strength"]) < 2:
            continue      # only weak test signals (a role left open on its own): on Buying signals, not on today's list
        s = c["signals"][0]
        happened = s.get("happened")
        age = s.get("age_days")
        tender = s.get("tender") or None
        deadline = datetime.fromisoformat(tender["deadline"]) if tender and isinstance(tender.get("deadline"), str) else (tender or {}).get("deadline")
        days_left = max(0, (deadline - now).days) if isinstance(deadline, datetime) else None
        key = f"signal:{org['id']}:{s['id']}"
        ev = s.get("evidence") or {}
        url = _safe_url(ev.get("url") or (tender or {}).get("url"))
        item = {"key": key, "kind": "tender" if tender else "signal", "organization": _org(o, contacts),
                "title": (tender or {}).get("title") or None, "text": _clean(s.get("summary_en") or s.get("summary")),
                "happened": happened, "deadline": deadline, "days_left": days_left, "strength": int(c["strength"]),
                "source": {"name": _host(url) or ev.get("source"), "url": url}, "who": who_by_rule.get(s["rule_id"]),
                "opener": ANGLES.get(s["rule_id"], DEFAULT_ANGLE), "opener_kind": "line", "rule_id": s["rule_id"], "more": max(0, len(c["signals"]) - 1),
                "offer": for_rules([s["rule_id"]])}
        if tender and days_left is not None and days_left <= TENDER_DAYS:
            candidates.append({**item, "rank": (1 if days_left <= 7 else 2, days_left)})
        elif age is not None and age <= FRESH_DAYS:
            candidates.append({**item, "rank": (3 if c["strength"] >= 3 and age <= 7 else 4, -int(c["strength"]),
                                                _PRIORITY.get(o["list_priority"] or "", 9), age, -(o["list_score"] or 0))})
        if isinstance(happened, datetime) and happened >= since:
            news.append({"key": key, "kind": item["kind"], "at": happened, "organization": item["organization"], "text": item["text"], "url": url})

    # 3b. a past champion seen at a target account (REL-03 marked former_champion, build 5). The move comes from our own records (Pipedrive,
    # a provider's people match), not a public page, so it is read here rather than with the checked signals. First in its tier, with the
    # person and who on our side knew them; a company's other item (a tender closing) keeps the line too.
    champions: dict[str, dict[str, Any]] = {}
    for r in _champion_moves(conn, list(targets), now):
        o = targets[r["oid"]]
        a = r["attrs"] or {}
        champions.setdefault(r["oid"], {"client": a.get("champion_client"), "from": a.get("champion_owner")})
        url = _safe_url(a.get("evidence_url"))
        age = (now - r["happened"]).days if isinstance(r["happened"], datetime) else None
        item = {"key": f"signal:{r['oid']}:{r['sid']}", "kind": "signal", "organization": _org(o, contacts), "title": None, "text": _clean(r["summary"]),
                "happened": r["happened"], "deadline": None, "days_left": None, "strength": int(r["strength"] or 3),
                "source": {"name": _host(url) or "Pipedrive", "url": url}, "who": None, "opener": ANGLES.get("REL-03", DEFAULT_ANGLE), "opener_kind": "line",
                "rule_id": "REL-03", "more": 0, "offer": for_rules(["REL-03"]), "champion": champions[r["oid"]],
                "person": {"id": a.get("person_id"), "name": r["full_name"], "title": a.get("new_title")} if contacts else None}
        with_news.add(r["oid"])
        candidates.append({**item, "rank": (3, -99, _PRIORITY.get(o["list_priority"] or "", 9), age or 0, -(o["list_score"] or 0))})
        if isinstance(r["happened"], datetime) and r["happened"] >= since:
            news.append({"key": item["key"], "kind": "signal", "at": r["happened"], "organization": item["organization"], "text": item["text"], "url": url})

    # 3c. they wrote to us (REL-07, build 10): a Pipedrive deal entered Webform MQL. Our own record, so read here like 3b; right behind replies.
    domain = getattr(settings, "pipedrive_domain", None)
    for r in _asked_us(conn, p, targets, now):
        o = targets.get(r["oid"]) or q1(conn, "SELECT id::text AS id, display_name AS name, country_code AS country, logo_url, list_priority, list_score, "
                                              "relationship, 0 AS people, 0 AS people_with_email FROM organizations WHERE id=%s", (r["oid"],))
        a = r["attrs"] or {}
        url = f"https://{domain}.pipedrive.com/deal/{int(a['deal_id'])}" if domain and a.get("deal_id") else None
        item = {"key": f"signal:{r['oid']}:{r['sid']}", "kind": "signal", "organization": _org(o, contacts), "title": a.get("deal_title"),
                "text": _clean(r["summary"]), "happened": r["happened"], "deadline": None, "days_left": None, "strength": int(r["strength"] or 3),
                "source": {"name": "Pipedrive", "url": url}, "who": None, "opener": ASKED_STEP, "opener_kind": "step", "rule_id": "REL-07", "more": 0,
                "asked": {"stage": a.get("stage"), "deal": a.get("deal_title")},
                "person": {"id": a.get("person_id"), "name": r["full_name"], "title": a.get("person_title")} if contacts and r["full_name"] else None}
        with_news.add(r["oid"])
        happened = r["happened"].timestamp() if isinstance(r["happened"], datetime) else 0
        candidates.append({**item, "rank": (ASKED_RANK, -happened)})
        if isinstance(r["happened"], datetime) and r["happened"] >= since:
            news.append({"key": item["key"], "kind": "signal", "at": r["happened"], "organization": item["organization"], "text": item["text"], "url": url})

    # 4. the lead list's own research log
    since_day = since.date()
    for s in _list_signals(conn, targets, today):
        o = targets[s["oid"]]
        age = (today - s["happened"]).days if s["happened"] else None
        if age is not None and 0 <= age <= NEWS_DAYS:
            with_news.add(s["oid"])
        key = f"list:{s['oid']}:{s['sid']}"
        days_left = (s["deadline"] - today).days if s["deadline"] else None
        item = {"key": key, "kind": "tender" if s["deadline"] else "signal", "organization": _org(o, contacts), "title": s["category"],
                "text": s["text"], "happened": s["happened"], "deadline": s["deadline"], "days_left": days_left, "strength": s["strength"],
                "source": {"name": _host(s["url"]), "url": s["url"]} if s["url"] else None, "who": s["who"], "opener": s["opener"],
                # the list's research suggests either an opening question for the buyer or a step for us ("verify the documents")
                "opener_kind": "line" if s["opener"] and "?" in s["opener"] else "step"}
        if days_left is not None and days_left <= TENDER_DAYS:
            candidates.append({**item, "rank": (1 if days_left <= 7 else 2, days_left)})
        elif age is not None and 0 <= age <= FRESH_DAYS and s["strength"] >= 2:
            candidates.append({**item, "rank": (3 if s["strength"] >= 3 and age <= 7 else 4, -s["strength"],
                                                _PRIORITY.get(o["list_priority"] or "", 9), age, -(o["list_score"] or 0))})
        if s["happened"] and since_day <= s["happened"] <= today:
            news.append({"key": key, "kind": item["kind"], "at": s["happened"], "organization": item["organization"], "text": s["text"],
                         "url": s["url"]})

    # 5. regulatory deadlines pinned to target accounts (ri.regulatory_calendar): a law gives the company a fixed date for IT work. A deadline
    # alone is context, not a buying signal, and hundreds of accounts share each one, so at most DEADLINE_CAP a day (those marked done or
    # "not now" today count), only at companies with nothing else on the list: the soonest deadline first, then the lead list's priority.
    # They rank after replies, close tenders, strong fresh news and follow-ups but before ordinary fresh news, and at most
    # DEADLINE_TODAY_CAP of them is in "Do today" (the other waits at the top of "up next"). A company whose deadline was put aside stays
    # quiet for that while.
    room = DEADLINE_CAP - sum(1 for d in done_today if d["key"].startswith("deadline:"))
    if room > 0:
        from ..regulatory_calendar import day_en, today_events
        taken = {(c.get("organization") or {}).get("id") for c in candidates}
        put_aside = {k.split(":")[2] for k in hidden if k.startswith("deadline:") and k.count(":") >= 2}
        picks = [e for e in today_events(conn, [oid for oid in targets if oid not in taken and oid not in put_aside], now) if e["event_key"] not in hidden]
        picks.sort(key=lambda e: (e["event_at"], _PRIORITY.get(targets[e["oid"]]["list_priority"] or "", 9), -(targets[e["oid"]]["list_score"] or 0)))
        for ev in picks[:room]:
            at = ev["attrs"] or {}
            url = _safe_url(at.get("source_url"))
            days_left = max(0, (ev["event_at"].date() - now.date()).days)
            when = day_en(ev["event_at"].date())
            candidates.append({"key": ev["event_key"], "kind": "signal", "regulation": True, "organization": _org(targets[ev["oid"]], contacts),
                               "title": _clean(at.get("deadline_title")) or None, "text": _clean(ev["summary"]), "happened": ev["first_observed_at"],
                               "deadline": ev["event_at"], "days_left": days_left, "strength": 2, "source": {"name": _host(url), "url": url} if url else None,
                               "who": _clean(at.get("ask_for")) or None, "opener_kind": "line", "rule_id": None, "more": max(0, int(ev["n"]) - 1),
                               "opener": f"You have until {when} to {at.get('must') or 'meet the new EU rule'}, under the {at.get('regulation') or 'new EU rules'}. "
                                         "Is that work covered, or would an extra team help?",
                               "rank": (3.6, days_left, _PRIORITY.get(targets[ev["oid"]]["list_priority"] or "", 9))})

    # 6. a tracked rival's public contract that ends within six months at one of our target accounts (ri.openings.rival_endings). The buyer
    # re-tenders or extends; a second supplier is heard in the months before. After fresh news, before ordinary news.
    from ..openings import open_deals, rival_endings
    for r in rival_endings(conn, list(targets), today=today):
        o = targets.get(r["organization_id"]) if r["organization_id"] else None
        url = _safe_url(r["url"])
        rivals = ", ".join(r["rivals"])
        key = f"rival:{r['notice_id']}"
        candidates.append({"key": key, "kind": "rival", "organization": _org(o, contacts), "buyer": _clean(r["buyer"]) or None,
                           "title": _clean(r["title"]) or None, "rivals": r["rivals"],
                           "text": f"{rivals} won this contract on {r['awarded_on']:%d %b %Y}; it is due to end on {r['ends']:%d %b %Y}. "
                                   "The buyer will re-tender or extend it: a second supplier gets a hearing in the months before." if r["awarded_on"]
                                   else f"{rivals} holds this contract; it is due to end on {r['ends']:%d %b %Y}.",
                           "happened": None, "deadline": datetime.combine(r["ends"], datetime.min.time(), tzinfo=timezone.utc),
                           "days_left": r["days_left"], "strength": 2, "source": {"name": _host(url), "url": url} if url else None,
                           "opener": "Your contract for this work comes up for renewal soon. Before you decide how to buy it again, would a second "
                                     "view of the work help: what it costs, how it could be split, and who could run it?",
                           "opener_kind": "line", "rule_id": None, "more": 0,
                           "rank": (3.5 if o else 3.7, r["days_left"])})

    # a company we already have an open deal with: the news is a reason to move that deal, ahead of news from companies we never spoke to
    deals = open_deals(conn, list({oid for c in candidates if (oid := (c.get("organization") or {}).get("id"))}))
    for c in candidates:
        d = deals.get((c.get("organization") or {}).get("id") or "")
        if not d or c["kind"] == "reply":
            continue
        c["deal"] = {"title": d["title"], "stage": d["stage"], "url": f"https://{domain}/deal/{d['crm_id']}" if domain else None}
        if c["kind"] == "signal" and c["rank"][0] >= 3:
            c["rank"] = (2.5, *c["rank"][1:])

    # choose: most urgent first, one item per company, nothing the person put aside; at most TENDER_CAP tenders and FOLLOW_CAP
    # follow-ups in today's list, so fresh signals still show. Today's list holds DO_LIMIT items less those already dealt with today,
    # so it does not refill while the person works through it. What does not fit waits in `queue` in the same order.
    for c in candidates:                        # a company with a past champion keeps the line on whichever item leads it
        oid = (c.get("organization") or {}).get("id")
        if oid in champions and not c.get("champion"):
            c["champion"] = champions[oid]
    candidates.sort(key=lambda c: c["rank"])
    eligible: list[dict[str, Any]] = []
    companies: set[str] = set()
    for c in candidates:
        oid = (c.get("organization") or {}).get("id")
        if c["key"] in hidden or (c["kind"] == "signal" and oid in quiet) or (oid and oid in companies):
            continue
        if oid:
            companies.add(oid)
        eligible.append({k: v for k, v in c.items() if k != "rank"})
    done_kinds = [d["kind"] for d in done_today if d["slot"] == "today"]
    limit = max(0, DO_LIMIT - len(done_kinds))
    caps = {"tender": TENDER_CAP, "follow_up": FOLLOW_CAP, "rival": RIVAL_CAP}
    deadlines_done = sum(1 for d in done_today if d["slot"] == "today" and d["key"].startswith("deadline:"))
    actions: list[dict[str, Any]] = []
    rest: list[dict[str, Any]] = []
    for c in eligible:
        # what was dealt with today still counts towards the caps, so the rest of the list stays as it was this morning
        used = sum(a["kind"] == c["kind"] for a in actions) + done_kinds.count(c["kind"])
        capped = c["kind"] in caps and used >= caps[c["kind"]]
        if c.get("regulation"):
            capped = sum(1 for a in actions if a.get("regulation")) + deadlines_done >= DEADLINE_TODAY_CAP
        if len(actions) < limit and not capped:
            actions.append(c)
        else:
            rest.append(c)
    queue = rest[:QUEUE_LIMIT]

    # who to contact and the best-fit service, for the companies on the page
    listed = actions + queue
    ask_for = {a["organization"]["id"]: a.get("who") for a in listed if a.get("organization")}
    people = _contacts(conn, p, ask_for)
    fits = _fits(conn, list(ask_for))
    for a in listed:
        oid = (a.get("organization") or {}).get("id")
        a["contacts"] = people.get(oid, {}).get("people", []) if oid else []
        a["fit"] = fits.get(oid) if oid else None
    _engaged_offers(conn, listed)

    where = {**{a["key"]: "next" for a in queue}, **{a["key"]: "today" for a in actions}}
    campaigns = [{"key": f"campaign:{c['id']}", "kind": "campaign", "at": c["at"], "campaign": {"id": c["id"], "name": c["name"], "people": int(c["people"])}}
                 for c in _campaigns(conn, p, since)]
    fresh = sorted([{**n, "in_list": where.get(n["key"])} for n in news] + campaigns, key=lambda n: _ts(n["at"]), reverse=True)
    counts = {k: sum(n["kind"] == k for n in fresh) for k in ("signal", "tender", "reply", "campaign")}

    # the deadline timeline: tenders that close in the next WEEK_DAYS days, one per company or buyer, soonest first
    deadlines: list[dict[str, Any]] = []
    seen: set[str] = set()
    for c in sorted((c for c in candidates if c["kind"] == "tender" and c.get("days_left") is not None and 0 <= c["days_left"] < WEEK_DAYS
                     and c["key"] not in hidden), key=lambda c: c["days_left"]):
        org = c.get("organization") or {}
        who = org.get("id") or (c.get("buyer") or "").casefold()
        if not who or who in seen:
            continue
        seen.add(who)
        d = c["deadline"].date() if isinstance(c["deadline"], datetime) else c["deadline"]
        if not isinstance(d, date):
            continue
        deadlines.append({"key": c["key"], "name": org.get("name") or c.get("buyer"), "organization_id": org.get("id"), "logo_url": org.get("logo_url"),
                          "date": d, "days_left": c["days_left"], "title": c.get("title"),
                          "url": (c.get("source") or {}).get("url"), "in_list": where.get(c["key"])})
    week = {"start": today, "days": WEEK_DAYS, "deadlines": deadlines, "new": counts}

    glance = {"targets": len(targets), "with_news": len(with_news),
              "people_with_email": sum(int(o["people_with_email"]) for o in targets.values()) if contacts else None,
              "accounts_with_email": sum(1 for o in targets.values() if o["people_with_email"]) if contacts else None,
              "campaigns_live": _live_campaigns(conn, p), "open_tenders": tender_count}

    from .. import tender_decisions, today_hub
    hub = today_hub.hub(conn, p, targets, now=now, db=db)           # rival moves at our accounts, the market shift, the review queue
    try:
        with conn.transaction():
            tender_reminders = tender_decisions.my_reminders(conn, p, now)
    except Exception:  # noqa: BLE001  (a broken reminder list never takes Today down)
        log.exception("Today: tender reminders failed")
        tender_reminders = []

    shown = _clean((q1(conn, "SELECT display_name FROM users WHERE id=%s", (p.user_id,)) or {}).get("display_name"))
    first = shown.split(" ")[0] if shown and "@" not in shown and shown.lower() != p.email.split("@")[0].lower() else None
    return {"generated_at": now, "name": first or None, "since": since, "last_visit": last_visit,
            "actions": actions, "done_today": done_today, "queue": queue, "more_actions": len(rest), "hidden": len(hidden),
            "week": week, "new": fresh[:NEW_LIMIT], "new_total": len(fresh),
            "hub": hub, "tender_reminders": tender_reminders,
            "glance": glance, "next_up": _next_up(conn, targets, companies, contacts) if len(actions) < 3 else [],
            "conversations": _conversations(conn, p, now) if contacts and conversations else None,
            "sync": sync_status(conn, p, settings, now) if settings is not None else None}


def _ts(v: Any) -> float:
    if isinstance(v, datetime):
        return v.timestamp()
    if isinstance(v, date):
        return datetime(v.year, v.month, v.day, 12, tzinfo=timezone.utc).timestamp()
    if isinstance(v, str):
        try:
            return datetime.fromisoformat(v).timestamp()
        except ValueError:
            return 0.0
    return 0.0


# ------------------------------------------------------------------ keeping it current: "Sync now"

def sync_status(conn: Conn, p: Principal, settings: Any, now: datetime | None = None) -> dict[str, Any]:
    """Where the page's data stands: when Lemlist (the company's campaigns) and this person's own Gmail were last read, whether a read is
    on its way, and when "Sync now" can be pressed again."""
    now = now or datetime.now(timezone.utc)
    lem = q1(conn, """SELECT max(updated_at) FILTER (WHERE status='completed') AS last_at,
                             coalesce(bool_or(status = ANY(%s) AND created_at > %s), false) AS running
                      FROM jobs WHERE kind='lemlist_sync'""", (list(IN_FLIGHT), now - SYNC_RUNNING_FOR)) or {}
    gm = q1(conn, "SELECT status, last_sync_at, last_error IS NOT NULL AS failing FROM user_connections WHERE user_id=%s AND provider='gmail'",
            (p.user_id,))
    gm_running = q1(conn, "SELECT 1 FROM jobs WHERE kind='gmail_sync' AND payload->>'user_id'=%s AND status = ANY(%s) AND created_at > %s LIMIT 1",
                    (p.user_id, list(IN_FLIGHT), now - SYNC_RUNNING_FOR))
    pressed = q1(conn, "SELECT max(at) AS at FROM product_events WHERE user_id=%s AND event='today_sync' AND at > %s",
                 (p.user_id, now - timedelta(seconds=SYNC_COOLDOWN_S)))
    connected = bool(gm) and gm["status"] in ("connected", "needs_attention")
    return {"lemlist": {"configured": bool(getattr(settings, "lemlist_api_key", None)), "last_at": lem.get("last_at"), "running": bool(lem.get("running"))},
            "gmail": {"connected": connected, "needs_attention": connected and (gm["status"] == "needs_attention" or bool(gm["failing"])),
                      "last_at": gm["last_sync_at"] if gm else None, "running": bool(gm_running)},
            "next_at": pressed["at"] + timedelta(seconds=SYNC_COOLDOWN_S) if pressed and pressed["at"] else None}


def sync_now(conn: Conn, p: Principal, settings: Any, now: datetime | None = None) -> dict[str, Any]:
    """Read Lemlist and this person's Gmail now instead of at the next hourly run: queues the company's Lemlist read and the person's own
    Gmail sync (each only if it is set up and not already on its way), at most once every SYNC_COOLDOWN_S seconds per person. Nothing
    is sent anywhere; both reads are the same jobs the hourly schedule runs."""
    from .. import vault
    from ..connections import store
    from ..jobs.queue import enqueue
    now = now or datetime.now(timezone.utc)
    st = sync_status(conn, p, settings, now)
    if st["next_at"] and st["next_at"] > now:
        return {"queued": [], "wait_s": int((st["next_at"] - now).total_seconds()) + 1, "status": st}
    queued = []
    if st["lemlist"]["configured"] and not st["lemlist"]["running"]:
        window = now.replace(second=0, microsecond=0) - timedelta(minutes=now.minute % 2)      # two presses in the same two minutes: one job
        _, created = enqueue(conn, "lemlist_sync", {"by": p.email}, idempotency_key=f"lemlist_sync:today:{window:%Y%m%d%H%M}", max_attempts=2,
                             correlation_id="today-sync")
        if created:
            queued.append("lemlist")
    if st["gmail"]["connected"] and not st["gmail"]["running"] and vault.available(getattr(settings, "vault_key", None)):
        if store.queue_sync(conn, p.user_id, "gmail", manual=True, by="today-sync"):
            queued.append("gmail")
    conn.execute("INSERT INTO product_events(user_id, event, detail) VALUES (%s,'today_sync',%s)", (p.user_id, jb({"queued": queued})))
    return {"queued": queued, "wait_s": 0, "status": sync_status(conn, p, settings, now)}


class ItemIn(BaseModel):
    key: str = Field(pattern=KEY_PATTERN)
    outcome: str = Field(pattern="^(done|later|undo|opened|dismissed|bid|no_bid)$")
    organization_id: str | None = Field(default=None, pattern=r"^[0-9a-fA-F-]{36}$")
    # for the "done today" list: what the item was called (a buyer without a company record has only its name), its kind, and
    # whether it was on today's list or in "up next"
    label: str | None = Field(default=None, max_length=160)
    kind: str | None = Field(default=None, pattern="^(reply|tender|signal|follow_up|rival)$")
    slot: str | None = Field(default=None, pattern="^(today|next)$")


# ------------------------------------------------------------------ the counts beside the sidebar's links

NAV_TTL_S = 120
# Older than NAV_TTL_S but younger than this: answered at once from the last read while a new read runs in the background. Each read is
# the whole Today brief (seconds to tens of seconds on a busy database), and the sidebar asks every five minutes, so without this nearly
# every sidebar read waited for a full brief.
NAV_STALE_S = 30 * 60
_nav_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_nav_refreshing: set[str] = set()
_nav_lock = threading.Lock()


def _refresh_nav(db: Any, p: Principal, settings: Any, key: str) -> None:
    """Read the counts again for `key` in a background thread; at most one such read per person at a time."""
    try:
        started = time.monotonic()
        with db.tx() as conn:
            value = nav_counts(conn, p, settings, db=db)
        with _nav_lock:
            prev = _nav_cache.get(key)
            if prev is None or prev[0] <= started:      # an item marked meanwhile cleared the entry: still store the fresher read
                _nav_cache[key] = (started, value)
    except Exception:  # noqa: BLE001  (the sidebar keeps the last counts; the next read tries again)
        log.exception("background refresh of the sidebar counts failed")
    finally:
        with _nav_lock:
            _nav_refreshing.discard(key)


def nav_counts(conn: Conn, p: Principal, settings: Any = None, db: Any = None) -> dict[str, Any]:
    """What the sidebar shows beside Today, Buying signals and Open tenders: the items left on today's list, the buying signals new since
    the last visit, and the tenders closing in the next two weeks. Read from the same brief the Today page shows, in a transaction that is
    rolled back, so asking does not count as a visit (which would move where "new" starts). Also how many of today's items are done and
    the name on the next one, for the sidebar's "Your day" ring."""
    out = brief(conn, p, settings=settings, conversations=False, db=db)
    conn.rollback()
    week = out.get("week") or {}
    actions = out.get("actions") or []
    return {"today": len(actions), "signals": int((week.get("new") or {}).get("signal") or 0),
            "tenders": len(week.get("deadlines") or []),
            "done": sum(1 for x in out.get("done_today") or [] if x.get("slot") == "today"),
            "next": ((actions[0].get("organization") or {}).get("name") or actions[0].get("buyer")) if actions else None}


def register_today(app: FastAPI) -> None:
    @app.get("/api/nav/counts")
    def counts(request: Request, p: Principal = Depends(require("today.read"))):
        """The sidebar's counts, kept for two minutes per person (marking an item on Today clears them). Older counts (up to
        NAV_STALE_S) are answered at once and read again in the background; with none kept, {"pending": true} at once and a background read."""
        key, now = str(p.user_id), time.monotonic()
        hit = _nav_cache.get(key)
        if hit and now - hit[0] < NAV_TTL_S:
            return hit[1]
        if hit and now - hit[0] < NAV_STALE_S:
            with _nav_lock:
                start = key not in _nav_refreshing
                _nav_refreshing.add(key)
            if start:
                threading.Thread(target=_refresh_nav, args=(request.app.state.db, p, request.app.state.settings, key),
                                 name="nav-counts", daemon=True).start()
            return hit[1]
        # Nothing kept (after a deploy or a restart, or more than NAV_STALE_S since the last read): the read is a whole Today brief, tens of seconds
        # on production in December, and the Today page asks for its own brief at the same moment. Answer at once and read in the
        # background; the sidebar asks again shortly when it gets {"pending": true}.
        with _nav_lock:
            start = key not in _nav_refreshing
            _nav_refreshing.add(key)
        if start:
            threading.Thread(target=_refresh_nav, args=(request.app.state.db, p, request.app.state.settings, key),
                             name="nav-counts", daemon=True).start()
        return {"pending": True}

    @app.get("/api/today/brief")
    def today_brief(request: Request, p: Principal = Depends(require("today.read"))):
        with request.app.state.db.tx() as conn:
            return brief(conn, p, settings=request.app.state.settings, db=request.app.state.db)

    @app.get("/api/today/sync")
    def today_sync_status(request: Request, p: Principal = Depends(require("today.read"))):
        """When Lemlist and your Gmail were last read, and whether a read is on its way (the page asks while a sync runs)."""
        with request.app.state.db.tx() as conn:
            return sync_status(conn, p, request.app.state.settings)

    @app.post("/api/today/sync")
    def today_sync(request: Request, p: Principal = Depends(require("today.read"))):
        """"Sync now": read Lemlist and your own Gmail now. Answers with what was queued and the new status; a second press within
        two minutes queues nothing and says how long to wait."""
        with request.app.state.db.tx() as conn:
            return sync_now(conn, p, request.app.state.settings)

    @app.post("/api/today/brief/items")
    def today_item(body: ItemIn, request: Request, p: Principal = Depends(require("today.read"))):
        """Mark one "Do today" item as done (hidden for 30 days), "not now" (3 days), not relevant (90 days: the next item takes its place;
        the page records why with /api/feedback), a tender as bid or no bid (120 days), undo any of these, or note that its link was opened.
        Recorded as a product event."""
        with request.app.state.db.tx() as conn:
            org = None
            if body.organization_id:
                where, args = org_scope_sql(p, "o.id")
                row = q1(conn, f"SELECT o.id FROM organizations o WHERE o.id=%s AND ({where})", [body.organization_id, *args])      # noqa: S608
                if not row:
                    raise HTTPException(404, "not found")
                org = row["id"]
            detail = {"key": body.key, "outcome": body.outcome, **{k: v for k, v in (("label", _clean(body.label)[:160] or None),
                                                                                    ("kind", body.kind), ("slot", body.slot)) if v}}
            conn.execute("INSERT INTO product_events(user_id, event, organization_id, detail) VALUES (%s,'today_item',%s,%s)",
                         (p.user_id, org, jb(detail)))
            if body.outcome in ("bid", "no_bid", "undo"):
                from .. import tender_decisions
                nid = tender_decisions.notice_id_of(body.key)
                if nid and tender_decisions.visible_notice(conn, p, nid):          # only a tender this person may see
                    tender_decisions.from_today(conn, p, body.key, body.outcome)
            _nav_cache.pop(str(p.user_id), None)
            return {"ok": True, "key": body.key, "outcome": body.outcome}
