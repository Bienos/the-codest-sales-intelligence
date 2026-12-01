"""Gmail sync: what each seller's own mailbox tells us about people who are ALREADY in our database.

For one person (job payload `{"user_id": ...}`) it looks up conversations with the contacts we hold an address for, and stores one
`contact_interactions` row per message: subject, Gmail's own short snippet, direction (in / out / both) and date. Nothing else:
  * read-only and metadata only (no bodies, no attachments), nothing is ever sent to an AI;
  * only mail about a known contact is stored: the rotation searches Gmail for our contacts' addresses, and the fast path reads the headers
    and Gmail's snippet of the last two days' mail (no chats, drafts, promotions or social updates) and keeps nothing of a message that names
    none of our contacts;
  * colleagues (the seller's own domain), erased people and suppressed or unsubscribed addresses are never looked up or stored;
  * the subject and snippet are visible to the owner only unless they switched on "share the gist of my emails" (`store.email_visibility`).

Each run starts with the FAST PATH: one search over the seller's mail of the last two days, each message not looked at before checked against
all our contacts, so a reply that arrived in the last hour is on Today at the next run. Then the ROTATION carries on: a "pass" checks every
eligible contact once. The first pass looks back 90 days; later passes start a day before the previous pass began. Once a week a pass looks
back 90 days again, so a contact added later gets their history. Each run does at most MAX_CONTACTS_PER_RUN contacts (in groups, one Gmail
search per group, no search longer than MAX_QUERY_CHARS) and carries on from the cursor next run. A search Google will not take is split and
tried again with fewer addresses, so one rejected search never skips the other contacts of its group. Messages already stored are never read
again, so a repeat run costs only the searches.

What was skipped is counted by reason in the job result (`skipped`: search_rejected, not_found, metadata_error, store_error) and named in one
warning line with the exception types only."""
from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any

from .. import vault
from ..db import Conn, q1, qa
from ..jobs.queue import enqueue
from ..people import email_domain, org_for_email
from . import gmail_api, store
from .gmail_api import GmailAuthError, GmailConfigError, GmailError, GmailNotFound, GmailRateLimited, GmailUnavailable, MessageMeta

log = logging.getLogger("ri.connections.gmail")

PROVIDER = "gmail"
LOOKBACK_DAYS = 90
SAFETY = timedelta(days=1)                 # later passes start this long before the previous pass began
DEEP_EVERY = timedelta(days=7)             # a full look-back again this often (picks up contacts added after the first pass)
GROUP_SIZE = 10                            # addresses per Gmail search
MAX_QUERY_CHARS = 900                      # and no search longer than this (Gmail refuses very long searches; long addresses go fewer to a search)
MIN_QUERY_CHARS = 300                      # what a mailbox that refused long searches is never squeezed below
WAITING_DAYS = 14                          # a contact who wrote in this many days and was not answered yet is checked first, every run
WAITING_MAX = 60                           # at most this many such contacts per run
MAX_CONTACTS_PER_RUN = 200                 # addresses checked per run (about 20 searches); the rest waits for the next run
MAX_MESSAGES_PER_RUN = 150                 # messages read per run by the rotation
MAX_SEARCHES_PER_RUN = 80                  # searches per run, splits of refused searches included
MAX_LIST_PAGES = 10                        # search result pages per group (100 messages each)
FAST_WINDOW = timedelta(days=2)            # the fast path: the seller's mail of the last two days
FAST_MAX_PAGES = 3                         # at most 300 messages listed
FAST_MAX_MESSAGES = 100                    # and at most this many read per run (the rest at the next run, newest first)
FAST_SEEN_MAX = 300                        # message ids the fast path remembers having looked at (so they are not read again)
SKIP_REASONS = ("search_rejected", "not_found", "metadata_error", "store_error")
TITLE_MAX, GIST_MAX = 300, 200
NO_SUBJECT = "(no subject)"
IN_FLIGHT = ("scheduled", "retryable_failed", "claimed", "fetching", "parsing", "verifying", "committing")
SAFE_ADDRESS = re.compile(r"^[a-z0-9][a-z0-9._-]*@[a-z0-9-]+(\.[a-z0-9-]+)+$")     # nothing that could change a Gmail search (spaces, quotes, brackets, colons)

AUTH_MESSAGE = "Google no longer accepts this connection (access was removed, expired or the password changed). Connect Gmail again."


# ---------------------------------------------------------------- addresses
def _split(addr: str | None) -> tuple[str, str] | None:
    a = (addr or "").strip().lower()
    if a.count("@") != 1:
        return None
    local, domain = a.split("@")
    local = local.split("+", 1)[0]                      # plus-addressing: jane+news@x is jane@x
    if domain == "googlemail.com":
        domain = "gmail.com"
    return (local, domain) if local and domain else None


def match_key(addr: str | None) -> str | None:
    """The form two addresses are compared in: lower case, no +tag, googlemail = gmail, dots ignored on gmail.com (as Gmail does)."""
    s = _split(addr)
    if not s:
        return None
    local, domain = s
    return f"{local.replace('.', '') if domain == 'gmail.com' else local}@{domain}"


def query_form(addr: str | None) -> str | None:
    """The address as it goes into a Gmail search; None unless it is plainly safe to put there."""
    s = _split(addr)
    form = f"{s[0]}@{s[1]}" if s else ""
    return form if SAFE_ADDRESS.match(form) else None


def build_query(addresses: list[str], after: date) -> str:
    group = " OR ".join(addresses)
    return f"(from:({group}) OR to:({group}) OR cc:({group})) after:{after:%Y/%m/%d}"


# ---------------------------------------------------------------- who we look for
@dataclass(frozen=True)
class Contact:
    person_id: str
    organization_id: str | None
    query: str
    key: str


def load_contacts(conn: Conn, own_domains: set[str], own_keys: set[str]) -> list[Contact]:
    """People with an address who may be written about: not erased, not suppressed (people, Pipedrive mirror) and not unsubscribed or bounced
    in a campaign; colleagues and the seller's own addresses left out. One entry per address (the oldest person record wins)."""
    rows = qa(conn,
              "SELECT p.id AS person_id, p.work_email, "
              "  (SELECT e.organization_id FROM employment e WHERE e.person_id=p.id ORDER BY (e.valid_to IS NULL) DESC, e.observed_at DESC LIMIT 1) AS organization_id "
              "FROM people p WHERE p.erased_at IS NULL AND NOT p.suppressed AND position('@' in p.work_email) > 1 "
              "AND NOT EXISTS (SELECT 1 FROM crm_persons cp WHERE cp.person_id=p.id AND cp.suppressed) "
              "AND NOT EXISTS (SELECT 1 FROM outbound_enrolments oe WHERE oe.status IN ('unsubscribed','bounced') AND lower(trim(oe.email)) = lower(trim(p.work_email))) "
              "ORDER BY p.created_at, p.id")
    out: dict[str, Contact] = {}
    for r in rows:
        key, query = match_key(r["work_email"]), query_form(r["work_email"])
        if not key or not query or key in out or key in own_keys:
            continue
        s = _split(r["work_email"])
        if s and s[1] in own_domains:
            continue
        out[key] = Contact(str(r["person_id"]), str(r["organization_id"]) if r["organization_id"] else None, query, key)
    return list(out.values())


def classify(m: MessageMeta, index: dict[str, Contact], own_keys: set[str]) -> tuple[Contact, str] | None:
    """Which contact a message is about and which way it went. 'out': the seller wrote it to the contact. 'in': the contact wrote it.
    'both': someone else wrote it and the seller and the contact are both on it. None: no known contact on it (or a draft)."""
    if "DRAFT" in m.labels:
        return None
    senders = [k for k in (match_key(a) for a in m.sender) if k]
    others = [k for k in (match_key(a) for a in (*m.to, *m.cc)) if k]
    if "SENT" in m.labels or any(k in own_keys for k in senders):
        return next(((index[k], "out") for k in others if k in index), None)
    hit = next((k for k in senders if k in index), None)
    if hit:
        return index[hit], "in"
    return next(((index[k], "both") for k in others if k in index), None)


# ---------------------------------------------------------------- helpers
def _ts(value: Any) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(value))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _clean(text: str, limit: int) -> str:
    return text.replace("\x00", "")[:limit]


def queue_sync(conn: Conn, user_id: str, *, now: datetime | None = None) -> bool:
    """Queue a sync for this person right now (after connecting). Nothing is added while an earlier sync still waits or runs; the same minute is the same job."""
    now = now or datetime.now(timezone.utc)
    if q1(conn, "SELECT 1 FROM jobs WHERE kind='gmail_sync' AND payload->>'user_id'=%s AND status = ANY(%s) LIMIT 1", (str(user_id), list(IN_FLIGHT))):
        return False
    _, created = enqueue(conn, "gmail_sync", {"user_id": str(user_id)}, idempotency_key=f"usersync:gmail:{user_id}:first:{now:%Y%m%d%H%M}", max_attempts=2,
                         correlation_id="first-connection")
    return created


def revoke_for(conn: Conn, vault_key: str | None, user_id: str) -> bool:
    """For a disconnect: ask Google to forget this person's refresh token. Best effort, never raises; call it BEFORE `store.disconnect` (which forgets the token)."""
    try:
        token = store.secret(conn, vault_key, user_id, PROVIDER)
    except vault.VaultError:
        return False
    return gmail_api.revoke_token(token) if token else False


def _known(conn: Conn, user_id: str, ids: list[str]) -> set[str]:
    if not ids:
        return set()
    return {r["external_id"] for r in qa(conn, "SELECT external_id FROM contact_interactions WHERE user_id=%s AND channel='email' AND external_id = ANY(%s)", (user_id, ids))}


def _fail(conn: Conn, user_id: str, now: datetime, message: str, out: dict[str, Any]) -> dict[str, Any]:
    """A problem a person must look at: the connection shows 'needs attention' with this plain message."""
    store.record_sync(conn, user_id, PROVIDER, now, error=message)
    conn.commit()
    log.warning("gmail sync needs attention user=%s", user_id)
    return {**out, "needs_attention": True, "error": message}


# ---------------------------------------------------------------- the job
def _stop_reason(exc: Exception) -> str:
    return "Google asked us to slow down" if isinstance(exc, GmailRateLimited) else "Google could not be reached"


def pack(addresses: list[str], after: date, max_chars: int = MAX_QUERY_CHARS) -> list[list[str]]:
    """Addresses in search groups: at most GROUP_SIZE to a search, and no search longer than `max_chars` (long addresses go fewer to a search)."""
    groups: list[list[str]] = []
    cur: list[str] = []
    for a in addresses:
        if cur and (len(cur) >= GROUP_SIZE or len(build_query([*cur, a], after)) > max_chars):
            groups.append(cur)
            cur = []
        cur.append(a)
    if cur:
        groups.append(cur)
    return groups


def fast_query(now: datetime) -> str:
    """The seller's recent mail, newest first, without chats, drafts, promotions and social updates. The start is given in seconds, which Gmail
    reads exactly (a day such as 2026/11/29 would be read in the mailbox's own time zone)."""
    return f"after:{int((now - FAST_WINDOW).timestamp())} -in:chats -in:drafts -category:promotions -category:social"


class _Stop(Exception):
    """Stop this run here (Google asked us to slow down or could not be reached, or the run's searches are spent); the next run carries on."""


class _Gone(Exception):
    """The connection was removed while we were reading: store nothing more."""


class _Run:
    """One run's searches, reads and writes, with what was skipped and why. A skipped search or message is counted under its reason; the log
    names only the reason and the exception's type (and Google's HTTP status), never an address, a subject or any other content."""

    def __init__(self, conn: Conn, uid: str, index: dict[str, Contact], own_keys: set[str], query_max: int):
        self.conn, self.uid, self.index, self.own_keys = conn, uid, index, own_keys
        self.gm: Any = None
        self.skipped = dict.fromkeys(SKIP_REASONS, 0)
        self.why: dict[str, dict[str, int]] = {}
        self.searches = 0
        self.examined: set[str] = set()                 # messages read (or found unreadable) in this run: never read twice in one run
        self.stored: set[str] = set()                   # messages about a contact, stored in this run
        self.org_by_address: dict[str, str | None] = {}
        self.unmatched = 0
        self.new = 0
        self.stopped: str | None = None
        self.query_max = query_max                      # the longest search Google is known to take for this mailbox

    def skip(self, reason: str, exc: BaseException | None = None) -> None:
        self.skipped[reason] += 1
        label = type(exc).__name__ if exc is not None else "unknown"
        status = getattr(exc, "status", None)
        if status:
            label += f" {status}"
        by_type = self.why.setdefault(reason, {})
        by_type[label] = by_type.get(label, 0) + 1

    def search(self, q: str, max_pages: int) -> list[str]:
        if self.searches >= MAX_SEARCHES_PER_RUN:
            self.stopped = "search limit"
            raise _Stop(self.stopped)
        self.searches += 1
        try:
            return self.gm.list_message_ids(q, max_pages=max_pages)[0]
        except (GmailRateLimited, GmailUnavailable) as exc:
            self.stopped = _stop_reason(exc)
            raise _Stop(self.stopped) from None

    def search_group(self, group: list[str], after: date) -> list[str]:
        """Message ids for a group of addresses. A search Google will not take is split in two and tried again, down to a single address, so a
        search that is too long or one address Google refuses never hides the other contacts of the group; an address refused on its own is
        skipped (counted as 'search_rejected'). When both halves of a refused search go through, the refusal was about its length: later
        runs keep their searches as short as the longer half."""
        try:
            return self.search(build_query(group, after), MAX_LIST_PAGES)
        except (GmailAuthError, GmailConfigError):
            raise
        except GmailError as exc:
            if len(group) == 1:
                self.skip("search_rejected", exc)
                return []
            refused = self.skipped["search_rejected"]
            mid = len(group) // 2
            halves = (group[:mid], group[mid:])
            ids = self.search_group(halves[0], after) + self.search_group(halves[1], after)
            if self.skipped["search_rejected"] == refused:
                self.query_max = max(MIN_QUERY_CHARS, min(self.query_max, max(len(build_query(h, after)) for h in halves)))
            return list(dict.fromkeys(ids))

    def read(self, ids: list[str], limit: int) -> tuple[list[MessageMeta], int, bool]:
        """Metadata of these messages, at most `limit` reads: (what was read, how many reads, whether all of them were read). A message that is
        gone or that we cannot read is skipped and counted; one odd message never stops the rest."""
        metas: list[MessageMeta] = []
        n = 0
        for mid in ids:
            if n >= limit:
                return metas, n, False
            n += 1
            try:
                metas.append(self.gm.get_metadata(mid))
            except GmailNotFound as exc:
                self.skip("not_found", exc)                    # deleted since the search
            except (GmailRateLimited, GmailUnavailable) as exc:
                self.stopped = _stop_reason(exc)
                return metas, n - 1, False
            except (GmailAuthError, GmailConfigError):
                raise
            except (GmailError, ValueError) as exc:
                self.skip("metadata_error", exc)
            self.examined.add(mid)
        return metas, n, True

    def store(self, metas: list[MessageMeta]) -> None:
        """Store the messages that are about a contact (subject, snippet, direction and date only). Raises _Gone when the connection was
        removed while we were reading."""
        if not metas:
            return
        live = store.get(self.conn, self.uid, PROVIDER)
        if not live or live["status"] == "disconnected":
            raise _Gone()
        vis = store.email_visibility(live.get("settings"))
        for m in metas:
            hit = classify(m, self.index, self.own_keys)
            if not hit:
                self.unmatched += 1
                continue
            contact, direction = hit
            org = contact.organization_id
            if org is None:
                if contact.query not in self.org_by_address:
                    self.org_by_address[contact.query] = org_for_email(self.conn, contact.query)
                org = self.org_by_address[contact.query]
            try:
                with self.conn.transaction():                     # a savepoint: one row that the database refuses never spoils the others
                    if store.upsert_interaction(self.conn, user_id=self.uid, channel="email", external_id=m.id, occurred_at=m.occurred_at, visibility=vis,
                                                person_id=contact.person_id, organization_id=org, direction=direction,
                                                title=_clean(m.subject, TITLE_MAX) or NO_SUBJECT, gist=_clean(m.snippet, GIST_MAX) or None,
                                                meta={"thread": m.thread_id} if m.thread_id else {}):
                        self.new += 1
                self.stored.add(m.id)
            except Exception as exc:  # noqa: BLE001
                self.skip("store_error", exc)

    def fast(self, cur: dict[str, Any], now: datetime) -> dict[str, int]:
        """The fast path: one search over the seller's mail of the last two days, each new message checked against all our contacts, so a
        reply shows within the hour instead of when the rotation reaches that contact. Messages looked at before (stored, or about nobody we
        know) are not read again; `cur["fast_seen"]` remembers the ones that were not stored."""
        seen_before = set(cur.get("fast_seen") or [])
        try:
            ids = self.search(fast_query(now), FAST_MAX_PAGES)
        except (GmailAuthError, GmailConfigError, _Stop):
            raise
        except GmailError as exc:
            self.skip("search_rejected", exc)
            return {"seen": 0, "read": 0, "new_interactions": 0}
        known = _known(self.conn, self.uid, ids)
        todo = [i for i in ids if i not in known and i not in seen_before]
        before = self.new
        metas, n, _complete = self.read(todo, FAST_MAX_MESSAGES)
        self.store(metas)
        self.conn.commit()
        cur["fast_seen"] = [i for i in ids if (i in seen_before or i in self.examined) and i not in known and i not in self.stored][:FAST_SEEN_MAX]
        if not self.stopped:
            cur["fast_at"] = now.isoformat()
        return {"seen": len(ids), "read": n, "new_interactions": self.new - before}


def waiting_contacts(conn: Conn, uid: str, index: dict[str, "Contact"], now: datetime) -> list[tuple[str, date]]:
    """Contacts who wrote to us (a Lemlist reply, or an incoming email in this mailbox) in the last WAITING_DAYS and to whom this mailbox has
    not written since: (search address, the day to search from). They are checked first on every run, from the day they wrote, so an answer
    sent from Gmail ticks their reply off on Today within the hour instead of when the rotation reaches them. Someone who wrote within the
    fast path's window is left to the fast path, which already reads everything since then."""
    by_person = {c.person_id: c.query for c in index.values()}
    if not by_person:
        return []
    from ..api.today import REPLY_TYPES
    rows = qa(conn, """
        SELECT x.person_id::text AS person_id, min(x.at) AS at FROM (
            SELECT la.person_id, la.happened_at AS at FROM lemlist_activities la
             WHERE la.type = ANY(%s) AND la.happened_at > %s AND la.person_id = ANY(%s::uuid[])
            UNION ALL
            SELECT ci.person_id, ci.occurred_at FROM contact_interactions ci
             WHERE ci.user_id = %s AND ci.channel = 'email' AND ci.direction = 'in' AND ci.occurred_at > %s AND ci.person_id = ANY(%s::uuid[])
        ) x
        WHERE NOT EXISTS (SELECT 1 FROM contact_interactions o WHERE o.user_id = %s AND o.person_id = x.person_id AND o.channel = 'email'
                          AND o.direction = 'out' AND o.occurred_at > x.at)
        GROUP BY x.person_id HAVING min(x.at) < %s ORDER BY min(x.at) DESC LIMIT %s""",
              (list(REPLY_TYPES), now - timedelta(days=WAITING_DAYS), list(by_person), uid, now - timedelta(days=WAITING_DAYS), list(by_person), uid,
               now - FAST_WINDOW, WAITING_MAX))
    return [(by_person[r["person_id"]], (r["at"] - timedelta(days=1)).date()) for r in rows if r["person_id"] in by_person]


def _signature_once(conn: Conn, uid: str, email: str, gm: Any) -> None:
    """The first time Gmail is connected (and no signature is kept yet): take the signature from this Gmail account as the default under
    replies sent from the app. Never replaces one that is kept, never fails the sync: the "Import from Gmail" button reports what went wrong."""
    from ..outbound import signature as sig
    try:
        if sig.stored(conn, uid) is None:
            sig.import_from_gmail(conn, user_id=uid, actor=email, client=gm, only_if_none=True)
        conn.commit()
    except Exception:  # noqa: BLE001 - best effort
        conn.rollback()


def run(conn: Conn, job: dict[str, Any], *, settings: Any, now: datetime | None = None) -> dict[str, Any]:
    """Background job `gmail_sync` for `job["payload"]["user_id"]`. Commits as it goes. First the fast path (the last two days of mail), then
    the rotation through the contacts. Returns counts: contacts checked, messages seen, new interactions (both paths), what was skipped by
    reason, and `more` = True when it stopped early (limit, Google asked us to slow down, more contacts wait for the next run)."""
    now = now or datetime.now(timezone.utc)
    out: dict[str, Any] = {"contacts_checked": 0, "messages_seen": 0, "new_interactions": 0, "more": False}
    uid = str(((job or {}).get("payload") or {}).get("user_id") or "")
    try:
        uuid.UUID(uid)
    except ValueError:
        return {**out, "skipped": "no user in the job"}
    user = q1(conn, "SELECT email, active FROM users WHERE id=%s", (uid,))
    row = store.get(conn, uid, PROVIDER)
    if not user or not user["active"] or not row or row["status"] == "disconnected" or not row.get("secret_enc"):
        return {**out, "skipped": "not connected"}

    if not vault.available(settings.vault_key):
        return _fail(conn, uid, now, "Gmail is paused: the server has no encryption key for personal connections. An administrator needs to set it.", out)
    if not (settings.google_client_id and settings.google_client_secret):
        return _fail(conn, uid, now, "Gmail is paused: the Google client id or secret is not set on the server. An administrator needs to add it.", out)
    try:
        token = store.secret(conn, settings.vault_key, uid, PROVIDER)
    except vault.VaultError:
        return _fail(conn, uid, now, "We could not open the saved Gmail permission. Connect Gmail again.", out)
    if not token:
        return {**out, "skipped": "not connected"}

    label = (row.get("account_label") or "").strip().lower()
    cur: dict[str, Any] = dict(row.get("cursor") or {})
    if cur.get("account") != label:                       # first run, or another Gmail account was connected: look back afresh
        cur = {"account": label}
    own_keys = {k for k in (match_key(label), match_key(user["email"])) if k}
    own_domains = {d for d in (email_domain(label), email_domain(user["email"]), (settings.allowed_email_domain or "").strip().lower() or None) if d}

    # where this pass stands
    if cur.get("pass_start"):                              # a pass is in progress: same window, carry on after the last group done
        pass_start, after = _ts(cur["pass_start"]) or now, _ts(cur.get("pass_after")) or now - timedelta(days=LOOKBACK_DAYS)
        deep, last = bool(cur.get("pass_deep")), str(cur.get("last") or "")
    else:
        done, deep_at = _ts(cur.get("synced_through")), _ts(cur.get("deep_at"))
        deep = done is None or deep_at is None or now - deep_at >= DEEP_EVERY
        pass_start = now
        after = now - timedelta(days=LOOKBACK_DAYS) if deep else (done - SAFETY)             # type: ignore[operator]
        last = ""
    after_day = after.date()

    contacts = load_contacts(conn, own_domains, own_keys)
    index = {c.key: c for c in contacts}
    queries = sorted({c.query for c in contacts})
    todo = [a for a in queries if a > last]
    batch = todo[:MAX_CONTACTS_PER_RUN]
    try:
        query_max = max(MIN_QUERY_CHARS, min(MAX_QUERY_CHARS, int(cur.get("query_max") or MAX_QUERY_CHARS)))
    except (TypeError, ValueError):
        query_max = MAX_QUERY_CHARS
    groups = pack(batch, after_day, query_max)
    conn.commit()                                          # nothing open while we wait for Google

    r = _Run(conn, uid, index, own_keys, query_max)

    def state(finished: bool) -> dict[str, Any]:
        base = {"account": label, "synced_through": cur.get("synced_through"), "deep_at": cur.get("deep_at"),
                **{k: cur[k] for k in ("fast_seen", "fast_at") if k in cur}}
        if r.query_max < MAX_QUERY_CHARS:
            base["query_max"] = r.query_max
        if finished:
            return {**base, "synced_through": pass_start.isoformat(), "deep_at": pass_start.isoformat() if deep else cur.get("deep_at")}
        return {**base, "pass_start": pass_start.isoformat(), "pass_after": after.isoformat(), "pass_deep": deep, "last": last}

    stopped: str | None = None
    fetched = known_skipped = 0
    fast: dict[str, int] = {"seen": 0, "read": 0, "new_interactions": 0}
    try:
        with gmail_api.GmailClient(token, settings.google_client_id, settings.google_client_secret) as gm:
            r.gm = gm
            _signature_once(conn, uid, user["email"], gm)
            try:
                # first the contacts who wrote earlier and wait for an answer (replies recorded in earlier runs), then the last two days
                waited = waiting_contacts(conn, uid, index, now)
                conn.commit()
                since = min((d for _, d in waited), default=None)
                for group in pack([a for a, _ in waited], since, r.query_max) if since else []:
                    ids = r.search_group(group, since)
                    known = _known(conn, uid, ids)
                    metas, n, _complete = r.read([i for i in ids if i not in known and i not in r.examined], MAX_MESSAGES_PER_RUN - fetched)
                    fetched += n
                    r.store(metas)
                    conn.commit()
                out["waiting_checked"] = len(waited)
                fast = r.fast(cur, now) if not r.stopped else fast
                stopped = r.stopped
                for group in [] if stopped else groups:
                    if fetched >= MAX_MESSAGES_PER_RUN:
                        stopped = "message limit"
                        break
                    ids = r.search_group(group, after_day)
                    out["messages_seen"] += len(ids)
                    known = _known(conn, uid, ids)
                    known_skipped += sum(1 for i in ids if i in known)
                    metas, n, complete = r.read([i for i in ids if i not in known and i not in r.examined], MAX_MESSAGES_PER_RUN - fetched)
                    fetched += n
                    if not complete:
                        stopped = r.stopped or "message limit"
                    r.store(metas)
                    if complete:
                        out["contacts_checked"] += len(group)
                        last = group[-1]
                        store.record_sync(conn, uid, PROVIDER, now, cursor=state(False))
                    conn.commit()
                    if not complete:
                        break
            except _Stop:
                stopped = r.stopped or "search limit"
            except _Gone:
                conn.rollback()
                return {**out, "new_interactions": r.new, "stopped": "disconnected", "more": False}
    except GmailAuthError:
        conn.rollback()
        return _fail(conn, uid, now, AUTH_MESSAGE, out)
    except GmailConfigError as exc:
        conn.rollback()
        return _fail(conn, uid, now, str(exc), out)

    finished = stopped is None and len(todo) <= len(batch)
    store.record_sync(conn, uid, PROVIDER, now, cursor=state(finished))
    conn.commit()
    out["more"] = bool(stopped) or not finished
    out.update({"new_interactions": r.new, "pass_complete": finished, "deep": deep, "already_stored": known_skipped, "no_contact_on_message": r.unmatched,
                "skipped_messages": r.skipped["not_found"] + r.skipped["metadata_error"] + r.skipped["store_error"], "skipped": r.skipped,
                "searches": r.searches, "fast": fast, "contacts_known": len(queries)})
    if r.why:
        out["skipped_why"] = r.why
        log.warning("gmail sync user=%s skipped %s", uid, "; ".join(f"{reason}={r.skipped[reason]} ({', '.join(f'{t} x{n}' for t, n in sorted(types.items()))})"
                                                                  for reason, types in sorted(r.why.items())))
    if stopped:
        out["stopped"] = stopped
    log.info("gmail sync user=%s contacts=%d seen=%d new=%d fast_new=%d searches=%d more=%s", uid, out["contacts_checked"], out["messages_seen"],
             out["new_interactions"], fast["new_interactions"], r.searches, out["more"])
    return out
