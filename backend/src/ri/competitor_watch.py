"""Weekly collection for the competitor tracker (docs/product/competitor-tracker.md, section 11). The lane ``competitor_watch`` queues one job a day; the job
works through a batch of firms so every firm gets its checks on time without one long run.

What it does, cheapest first:
* NEW PUBLIC AWARDS (no network): contract awards stored since the last run that a tracked firm won become candidate "client wins".
* OPEN ROLES (one public file): justjoin.it's sitemap of active offers, counted per firm by the firm's slug. Updated on the profile directly:
  a count is a fact, not a judgement. A big jump also becomes a candidate "hiring" move.
* HOMEPAGE HEADLINE (one page per firm): the first heading of the firm's homepage. When it differs from the headline on record, a candidate
  "positioning" move waits for review; confirming it updates the profile's headline.
* NEWS (Exa, inside the monthly Exa budget): pages from the last weeks that name the firm. Each becomes a candidate move with a type guessed
  from its words; a person confirms, re-types or dismisses it in Review.

What a collector finds waits as a candidate, then ``triage`` (after every check) sorts it by fixed rules, no model call:
* PUBLISHED AT ONCE, marked automatic and not reviewed (``reviewed_by`` 'auto:<rule>'): low-impact facts that need no judgement - a public
  contract a firm won (register), a hiring change between two complete job-system scans, a new case study, service or team page on the firm's
  own site, a new homepage headline. Medium and high impact moves still wait: confirming those needs a person's "so what".
* SET ASIDE: the firm's own blog posts (a feed item whose title announces nothing), and candidates nobody reviewed in CANDIDATE_DAYS.
* LEFT FOR A PERSON: everything else (news found by search, higher-impact moves). Before 18 Dec 2026 every candidate waited for a person and
  the queue stopped the Competitors page for weeks.
Every fetch goes through the public-address client (sources/safe.py). Each check remembers when it last ran per firm in ``competitor_watch``.
"""
from __future__ import annotations

import asyncio
import hashlib
import os
import re
import time
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from html import unescape
from html.parser import HTMLParser
from typing import Any, Callable
from urllib.parse import urlparse

from . import competitors as ct
from .competitor_observations import record as record_observation
from .db import Conn, jb, qa
from .research.vendor_intel import on_page

JOBS_SITEMAP = "https://justjoin.it/sitemaps/active-jobs/part{}.xml"
MAX_SITEMAP_PARTS = 6
EVERY_DAYS = {1: 7, 2: 7, 3: 30}             # homepage check per tier
NEWS_DAYS = {1: 7, 2: 30}                    # news search per tier; tier 3 has none
HOMEPAGES_PER_RUN = 12
SEARCHES_PER_RUN = 10
NEWS_PER_FIRM = 3                            # at most this many news candidates per firm per search
OUR_COUNTRIES = {"GB", "DE", "AT", "CH", "SE", "DK", "NO", "FI", "PL"}
Fetch = Callable[[str], str]
FORCE: ContextVar[frozenset[str]] = ContextVar("competitor_force", default=frozenset())    # firms a person asked to check now: every check is due


# ------------------------------------------------------------------ bookkeeping
# An attempt is not a success (migration 0122). A failure records the attempt and the error, keeps the last good value, and is retried after a
# back-off; it never moves the success clock, so a broken source shows as late instead of fresh. A partial run (some pages or sub-sources
# failed) is a success for freshness but not a complete one.
RETRY_FIRST_HOURS = 6            # first retry after a failure; doubles each failure in a row
RETRY_MAX_HOURS = 7 * 24         # never wait longer than a week between retries
OUTCOMES = ("complete", "partial", "failed")


def retry_delay(key: str, check: str, failures: int) -> timedelta:
    """Back-off after the n-th failure in a row: 6 h, 12 h, 24 h ... up to a week, with up to +/-15% jitter fixed per firm and check, so
    firms that failed together (a provider outage) do not all come back in the same minute. Deterministic: tests and replays agree."""
    hours = min(RETRY_FIRST_HOURS * 2 ** max(failures - 1, 0), RETRY_MAX_HOURS)
    spread = (int(hashlib.sha1(f"{key}:{check}".encode()).hexdigest()[:4], 16) / 0xFFFF - 0.5) * 0.3
    return timedelta(hours=hours * (1 + spread))


def last_run(conn: Conn, key: str, check: str) -> dict[str, Any] | None:
    return conn.execute("SELECT last_run_at, last_value, last_error, last_attempt_at, last_success_at, last_complete_success_at, completeness, "
                        "consecutive_failures, next_retry_at FROM competitor_watch WHERE competitor_key=%s AND check_name=%s", (key, check)).fetchone()


def why(exc: BaseException, cap: int = 200) -> str:
    """The error to keep for a failed check: its class first (as before), then the reason, so a failure can be understood later without
    the logs. For a wrapped provider error (ExaStopped from a 400, say) the reason is the underlying answer, e.g. "unexpected status 400:
    ...". Whitespace folded, capped; it never holds credentials (providers do not echo keys and we never put them in messages)."""
    name = type(exc).__name__
    inner = exc.__cause__ or exc.__context__
    parts = [str(exc)] + ([f"{type(inner).__name__}: {inner}"] if inner is not None and str(inner) and str(inner) != str(exc) else [])
    detail = " ".join(" — ".join(p for p in parts if p).split())
    cls = getattr(exc, "error_class", None)
    head = f"{name} ({cls})" if cls and cls.lower() not in name.lower() else name
    return (f"{head}: {detail}" if detail and detail != name else head)[:cap]


def remember(conn: Conn, key: str, check: str, value: Any, now: datetime, error: str | None = None, outcome: str | None = None) -> None:
    """Record one attempt. ``outcome``: complete (default without an error), partial (usable data, but part of the source failed: pass the
    error too) or failed (default with an error). A failure keeps the previous value when ``value`` is None."""
    outcome = outcome or ("failed" if error else "complete")
    if outcome not in OUTCOMES:
        raise ValueError(f"unknown outcome {outcome!r}")
    if outcome == "failed":                 # the count is incremented in the row itself: two jobs failing the same firm both count
        n = conn.execute(
            "INSERT INTO competitor_watch(competitor_key, check_name, last_run_at, last_attempt_at, last_value, last_error, completeness, consecutive_failures) "
            "VALUES (%s,%s,%s,%s,%s,%s,'failed',1) ON CONFLICT (competitor_key, check_name) DO UPDATE SET last_run_at=EXCLUDED.last_run_at, "
            "last_attempt_at=EXCLUDED.last_attempt_at, last_value=coalesce(EXCLUDED.last_value, competitor_watch.last_value), last_error=EXCLUDED.last_error, "
            "completeness='failed', consecutive_failures=competitor_watch.consecutive_failures + 1 RETURNING consecutive_failures",
            (key, check, now, now, jb(value) if value is not None else None, error or "failed")).fetchone()["consecutive_failures"]
        conn.execute("UPDATE competitor_watch SET next_retry_at=%s WHERE competitor_key=%s AND check_name=%s", (now + retry_delay(key, check, n), key, check))
        return
    complete = now if outcome == "complete" else None
    conn.execute(
        "INSERT INTO competitor_watch(competitor_key, check_name, last_run_at, last_attempt_at, last_success_at, last_complete_success_at, last_value, last_error, "
        "completeness, consecutive_failures, next_retry_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,0,NULL) ON CONFLICT (competitor_key, check_name) DO UPDATE SET "
        "last_run_at=EXCLUDED.last_run_at, last_attempt_at=EXCLUDED.last_attempt_at, last_success_at=EXCLUDED.last_success_at, "
        "last_complete_success_at=coalesce(EXCLUDED.last_complete_success_at, competitor_watch.last_complete_success_at), last_value=EXCLUDED.last_value, "
        "last_error=EXCLUDED.last_error, completeness=EXCLUDED.completeness, consecutive_failures=0, next_retry_at=NULL",
        (key, check, now, now, now, complete, jb(value), error if outcome == "partial" else None, outcome))


def sources_off() -> set[str]:
    """Sources the owner switched off for every firm (``RI_COMPETITOR_SOURCES_OFF``, comma separated check names, e.g. ``aws,clutch``):
    for a source whose terms do not allow automated collection until permission is given. Empty by default."""
    return {x.strip().lower() for x in os.environ.get("RI_COMPETITOR_SOURCES_OFF", "").split(",") if x.strip()}


def switched_off(conn: Conn, check: str) -> set[str]:
    """Firms a person switched this source off for (ri/competitor_sourceplan.py), or every firm when the owner switched the source off
    (``sources_off``): every collector skips them, a forced check included."""
    if check in sources_off():
        return {r["key"] for r in qa(conn, "SELECT key FROM competitors")}
    return {r["competitor_key"] for r in qa(conn, "SELECT competitor_key FROM competitor_source_overrides WHERE check_name=%s", (check,))}


def _due_row(r: dict[str, Any] | None, days: int, now: datetime) -> bool:
    if r is None:
        return True
    if r.get("next_retry_at") and now < r["next_retry_at"]:
        return False                                       # failed recently: wait out the back-off
    ok = r.get("last_success_at")
    if ok is None:
        return True                                        # never succeeded (and any back-off has passed)
    return now - ok >= timedelta(days=days) - timedelta(hours=2)


def due(conn: Conn, key: str, check: str, days: int, now: datetime) -> bool:
    """Due when forced, never run, past its cadence since the last SUCCESS, or failing and past its retry back-off."""
    if key in FORCE.get():
        return True
    return _due_row(last_run(conn, key, check), days, now)


NEVER_CHECKED_OVERDUE = 2.0      # a firm never checked ranks as if two cadences overdue: ahead of a slightly late re-check, never for ever


def most_overdue(conn: Conn, comps: list[dict[str, Any]], check: str, now: datetime,
                 cadence: Callable[[dict[str, Any]], int | None] | None = None) -> list[dict[str, Any]]:
    """Firms in the order a capped batch should take them: the most overdue relative to their own cadence first (time since the last success
    divided by the days between checks). A firm never checked counts as NEVER_CHECKED_OVERDUE cadences late, so adding many new firms cannot
    starve the re-checks of known ones for more than about twice their cadence (aging). Tier sets the cadence, and only breaks ties; the old
    order (tier, then name) kept skipping the same firms whenever a run hit its cap."""
    rows = {r["competitor_key"]: r for r in qa(conn, "SELECT competitor_key, last_success_at, last_attempt_at FROM competitor_watch WHERE check_name=%s", (check,))}

    def order(c: dict[str, Any]) -> tuple[float, int, str]:
        r = rows.get(c["key"])
        tier = int(c.get("tier") or 3)
        days = (cadence(c) if cadence else None) or 7
        if r is None or r["last_attempt_at"] is None:
            late = NEVER_CHECKED_OVERDUE
        elif r["last_success_at"] is None:
            late = NEVER_CHECKED_OVERDUE + (now - r["last_attempt_at"]).total_seconds() / 86400 / days      # failing from the start
        else:
            late = (now - r["last_success_at"]).total_seconds() / 86400 / days
        return (-late, tier, c["key"])
    return sorted(comps, key=order)


def guarded(conn: Conn, fn: Callable[..., Any], *, renew: Callable[[], None] | None = None) -> Callable[..., Any]:
    """Wrap a network call (fetch, post) so it never runs inside an open transaction: whatever the step wrote so far is committed first, so no
    row lock, snapshot or idle-in-transaction connection is held while a remote site answers. ``renew`` extends the job's lease on the way, BEFORE
    the commit: when the lease was lost (another worker owns the job), the unit of work is rolled back instead of committed (LeaseLost)."""
    def checkpoint() -> None:
        if renew is not None:
            renew()
        conn.commit()

    def call(*args: Any, **kwargs: Any) -> Any:
        checkpoint()
        return fn(*args, **kwargs)
    call.checkpoint = checkpoint          # type: ignore[attr-defined]  # readers with their own client (competitor_hiring.scan) call it before reading
    return call


def candidate(conn: Conn, key: str, *, day: str, kind: str, headline: str, source: str, grade: str, impact: int, actor: str,
              detail: str | None = None, payload: dict[str, Any] | None = None) -> bool:
    """A move waiting for review. Returns False when the same move (or the same source page for this firm) is already recorded."""
    headline = re.sub(r"\s+", " ", headline).strip()[:300]
    if len(headline) < 5 or not source.startswith("https://"):
        return False
    if conn.execute("SELECT 1 FROM competitor_moves WHERE competitor_key=%s AND source_url=%s", (key, source)).fetchone():
        return False
    r = conn.execute("INSERT INTO competitor_moves(competitor_key, happened_on, move_type, headline, detail, source_url, grade, impact, status, added_by, payload) "
                     "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'candidate',%s,%s) ON CONFLICT (competitor_key, happened_on, headline) DO NOTHING RETURNING id",
                     (key, day, kind, headline, detail, source, grade, impact, actor, jb(payload or {}))).fetchone()
    return bool(r)


# ------------------------------------------------------------------ triage of candidates (fixed rules)
CANDIDATE_DAYS = 30
# rule -> (collector, move types) whose low-impact candidates are facts: published at once, marked automatic
AUTO_PUBLISH: dict[str, tuple[str, tuple[str, ...]]] = {
    "register": ("collector:awards", ("client",)),                                  # a contract award in a public register
    "scan": ("collector:careers", ("hiring", "vertical", "market")),                 # two complete job-system scans compared
    "own-site": ("collector:sitemap", ("client", "offer", "leadership")),            # a new case study, service or team page on their site
    "headline": ("collector:homepage", ("positioning",)),                           # the first heading of their homepage changed
}


def is_auto(reviewed_by: str | None) -> bool:
    return bool(reviewed_by and reviewed_by.startswith("auto:"))


def triage(conn: Conn, now: datetime) -> dict[str, int]:
    """Sort waiting candidates (see the module notes). Idempotent: a candidate is touched once, then it is no longer a candidate."""
    out = {"auto_published": 0, "blog_posts_set_aside": 0, "expired": 0}
    for rule, (actor, kinds) in AUTO_PUBLISH.items():
        out["auto_published"] += conn.execute(
            "UPDATE competitor_moves SET status='confirmed', reviewed_by=%s, reviewed_at=%s "
            "WHERE status='candidate' AND impact=1 AND grade='official' AND added_by=%s AND move_type = ANY(%s)",
            (f"auto:{rule}", now, actor, list(kinds))).rowcount
    for m in qa(conn, "SELECT id, headline FROM competitor_moves WHERE status='candidate' AND (added_by='collector:feed' "
                      "OR (added_by='collector:sitemap' AND move_type='content'))"):
        if not announces(m["headline"].split(": ", 1)[-1]):           # the title announces nothing: an article, not a move
            out["blog_posts_set_aside"] += conn.execute("UPDATE competitor_moves SET status='dismissed', reviewed_by='auto:blog-post', reviewed_at=%s "
                                                        "WHERE id=%s AND status='candidate'", (now, m["id"])).rowcount
    out["expired"] = conn.execute("UPDATE competitor_moves SET status='dismissed', reviewed_by='auto:expired', reviewed_at=%s "
                                  "WHERE status='candidate' AND created_at < %s", (now, now - timedelta(days=CANDIDATE_DAYS))).rowcount
    return out


# Battlecard text no check reads. ``tracked(lean=True)`` leaves it in the database (Supabase bills every byte a query sends back): a daily
# check job reads about a quarter of the profile bytes. Tiering keeps what it needs (fs.score, pos.y, markets, headcount, reference).
# Collectors write facts with jsonb_set in the database, never the whole profile, so a lean copy can never overwrite the full one.
LEAN_DROP = ("oneLiner", "strengths", "weaknesses", "howWeWin", "questions", "quickDismiss", "relevance", "fitNote", "services", "offices", "clients",
             "archetype", "ownership", "revenue", "ai", "founded", "hq", "certs", "offers", "entryOffer", "models", "plDelivery")
_LEAN_PROFILE = ("jsonb_set(jsonb_set(profile - %s::text[], '{fs}', jsonb_strip_nulls(jsonb_build_object('score', profile->'fs'->'score'))), "
                 "'{pos}', jsonb_strip_nulls(jsonb_build_object('y', profile->'pos'->'y'))) AS profile")


def tracked(conn: Conn, *, lean: bool = False) -> list[dict[str, Any]]:
    """Live firms with their tier, worked out the same way as the page. ``lean``: without the battlecard text (for the checks)."""
    rows = qa(conn, "SELECT key, name, is_us, reference, origin, " + (_LEAN_PROFILE if lean else "profile") + " FROM competitors WHERE retired_at IS NULL",
              (list(LEAN_DROP),) if lean else ())
    us = next((r["profile"] for r in rows if r["is_us"]), {"pos": {"y": 5}})
    comps = [{**r["profile"], "key": r["key"], "name": r["name"], "reference": r["reference"], "origin": r["origin"]} for r in rows if not r["is_us"]]
    tiers = ct.assign_tiers(comps, us)
    for c in comps:
        c["tier"] = tiers[c["key"]]
    return comps


# ------------------------------------------------------------------ new public awards
def awards_since(conn: Conn, comps: list[dict[str, Any]], now: datetime) -> int:
    since = last_run(conn, "_all", "awards")
    cutoff = since["last_run_at"] if since else now - timedelta(days=35)
    match = ct._matcher(comps)
    tiers = {c["key"]: c["tier"] for c in comps}
    made = 0
    for r in qa(conn, "SELECT notice_id, buyer_name, buyer_country, winners, awarded_on, official_url, title FROM awarded_contracts "
                      "WHERE relevant AND first_seen_at > %s AND official_url LIKE 'https://%%'", (cutoff,)):
        for k in {ct.match_name(match, w) for w in r["winners"]} - {None}:
            ours = r["buyer_country"] in OUR_COUNTRIES
            made += candidate(conn, k, day=(r["awarded_on"] or now.date()).isoformat(), kind="client",
                              headline=f"Wins a public IT contract from {r['buyer_name'] or 'a public buyer'} ({r['buyer_country'] or '?'})",
                              detail=(r["title"] or "")[:500] or None, source=r["official_url"], grade="official",
                              impact=2 if ours and tiers.get(k) == 1 else 1, actor="collector:awards")
    remember(conn, "_all", "awards", {"new": made}, now)
    return made


# ------------------------------------------------------------------ open roles (justjoin.it)
def job_slug(c: dict[str, Any]) -> str:
    return str(c.get("jobSlug") or c["key"]).lower()


def count_offers(urls: list[str], slugs: dict[str, str]) -> dict[str, int]:
    """Offers per firm, by the slug at the start of the offer address (https://justjoin.it/job-offer/<slug>-<title>-...). Longest slug wins, so
    'sii' never takes 'sii-something-else' from a firm whose own slug is longer."""
    order = sorted(slugs.items(), key=lambda kv: -len(kv[1]))
    out = {k: 0 for k in slugs}
    for u in urls:
        m = re.match(r"https://justjoin\.it/job-offer/([a-z0-9-]+)", u)
        if not m:
            continue
        path = m.group(1) + "-"
        for k, slug in order:
            if path.startswith(slug + "-"):
                out[k] += 1
                break
    return out


def _status(exc: Exception) -> int | None:
    """The HTTP status behind a fetch error, when there is one (httpx.HTTPStatusError carries the response)."""
    resp = getattr(exc, "response", None)
    return getattr(resp, "status_code", None)


def open_roles(conn: Conn, comps: list[dict[str, Any]], fetch: Fetch, now: datetime) -> dict[str, int]:
    if not due(conn, "_all", "jobs", 7, now):
        return {}
    urls: list[str] = []
    for i in range(MAX_SITEMAP_PARTS):
        try:
            xml = fetch(JOBS_SITEMAP.format(i))
        except Exception as exc:  # noqa: BLE001  (a part that does not exist (404) ends the list; any other failure leaves the read incomplete)
            if i == 0 or _status(exc) != 404:
                # An incomplete list would under-count every firm and look like job cuts: keep the last complete counts and try again later.
                remember(conn, "_all", "jobs", None, now, error=f"justjoin.it sitemap part {i} did not load ({type(exc).__name__})")
                return {}
            break
        found = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", xml)
        if not found:
            break
        urls += found
    counts = count_offers(urls, {c["key"]: job_slug(c) for c in comps})
    source = JOBS_SITEMAP.format(0)
    for c in comps:
        n = counts[c["key"]]
        before = (c.get("jobs") or {}).get("n")
        if n == 0 and before is None:
            continue            # never seen on justjoin.it: leave the profile as it is
        fact = {"value": f"{n} open offers", "n": n, "source": source, "asOf": now.date().isoformat(), "grade": "reported"}
        conn.execute("UPDATE competitors SET profile = jsonb_set(profile, '{jobs}', %s) WHERE key=%s", (jb(fact), c["key"]))
        record_observation(conn, c["key"], "jobs", fact, extractor="collector:jobs", observed_at=now)     # only a complete read gets here
        if isinstance(before, int) and c["tier"] in (1, 2) and abs(n - before) >= 10 and abs(n - before) >= max(before, 1) * 0.5:
            verb = "Opens" if n > before else "Cuts"
            candidate(conn, c["key"], day=now.date().isoformat(), kind="hiring", headline=f"{verb} job ads on justjoin.it: {before} to {n} open offers in a week",
                      source=f"https://justjoin.it/job-offers/all-locations?keyword={job_slug(c)}#{now.date().isoformat()}", grade="reported", impact=1,
                      actor="collector:jobs")
    remember(conn, "_all", "jobs", {"offers": len(urls)}, now)
    from .market_pulse import record_job_market
    record_job_market(conn, len(urls), source, now)          # the whole Polish IT job board's size, for Market trends
    return counts


# ------------------------------------------------------------------ homepage headline
class _Head(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.h1: list[str] = []
        self.title = ""
        self.og = ""
        self._in: str | None = None
        self._buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag == "meta" and (a.get("property") or a.get("name")) in ("og:title",) and a.get("content"):
            self.og = self.og or str(a["content"])
        if tag in ("h1", "title") and self._in is None:
            self._in, self._buf = tag, []
        if tag in ("script", "style") and self._in:
            self._in, self._buf = None, []

    def handle_endtag(self, tag: str) -> None:
        if tag == self._in:
            text = re.sub(r"\s+", " ", unescape(" ".join(self._buf))).strip()
            if tag == "h1" and text:
                self.h1.append(text)
            elif tag == "title" and not self.title:
                self.title = text
            self._in = None

    def handle_data(self, data: str) -> None:
        if self._in:
            self._buf.append(data)


def headline_of(html: str) -> str:
    """The homepage's first heading; the social-card title or page title when the page has no heading in its HTML."""
    p = _Head()
    p.feed(html[:800_000])
    return (p.h1[0] if p.h1 else p.og or p.title)[:300]


def _same(a: str, b: str) -> bool:
    w = lambda s: re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()      # noqa: E731
    return bool(w(a)) and (w(a) == w(b) or w(a) in w(b) or w(b) in w(a))


def homepages(conn: Conn, comps: list[dict[str, Any]], fetch: Fetch, now: datetime) -> dict[str, int]:
    done = changed = failed = 0
    off = switched_off(conn, "homepage")
    for c in most_overdue(conn, [c for c in comps if c["key"] not in off], "homepage", now, lambda c: EVERY_DAYS.get(c["tier"])):
        if done >= HOMEPAGES_PER_RUN:
            break
        url = c.get("url") or ""
        if not url.startswith("https://") or not due(conn, c["key"], "homepage", EVERY_DAYS[c["tier"]], now):
            continue
        done += 1
        try:
            head = headline_of(fetch(url))
        except Exception as exc:  # noqa: BLE001  (one unreachable site never stops the others)
            failed += 1
            remember(conn, c["key"], "homepage", None, now, error=why(exc))
            continue
        prev = (last_run(conn, c["key"], "homepage") or {}).get("last_value")
        on_record = (c.get("hero") or {}).get("value") or ""
        if head and not _same(head, on_record) and not (isinstance(prev, str) and _same(head, prev)):
            changed += candidate(conn, c["key"], day=now.date().isoformat(), kind="positioning", headline=f"New homepage headline: “{head}”",
                                 detail=f"On record: “{on_record}”" if on_record else None, source=f"{url.split('#')[0]}#seen-{now.date().isoformat()}",
                                 grade="official", impact=2 if c["tier"] == 1 else 1, actor="collector:homepage", payload={"hero": head, "url": url})
        remember(conn, c["key"], "homepage", head or prev, now)
    return {"homepages_checked": done, "headlines_changed": changed, "homepages_failed": failed}


# ------------------------------------------------------------------ news (Exa)
TYPE_WORDS: list[tuple[str, str]] = [
    (r"\b(acquires|acquired|acquisition|buys|bought|merger|merges)\b", "ma_buy"),
    (r"\b(appoints|appointed|new ceo|chief executive|managing director|joins as)\b", "leadership"),
    (r"\b(opens|opened|new office|expands to|enters)\b", "market"),
    (r"\b(partner|partnership|certified|certification|iso 27001|soc 2)\b", "partner"),
    (r"\b(revenue|results|profit|quarter|q[1-4] 20\d\d)\b", "results"),
    (r"\b(layoffs?|redundanc|hiring|hires|recruit)\b", "hiring"),
    (r"\b(launches|launched|introduces|new service|offering)\b", "offer"),
    (r"\b(award|ranked|ranking|winner)\b", "award"),
    (r"\b(selects|selected|chosen|contract|wins)\b", "client"),
]


# A post on a firm's own blog is a move only when its TITLE announces something; how-to articles, guides and lists that merely mention
# partners, hiring or results are content (in the review queue of 18 Dec 2026 most feed candidates were such articles).
ANNOUNCES = re.compile(r"\b(acquires|acquired|acquisition of|merges?|merged|appoints|appointed|joins as|welcomes|opens|opened|expands (to|into)|enters|"
                       r"launches|launched|introduces|announces?|announced|partners with|partnership with|teams up|selected by|chosen by|wins|won|"
                       r"awarded|achieves|achieved|earns|earned|receives|received|named|ranks|ranked|recogni[sz]ed|"
                       # Polish and German: most tracked firms post in their own language
                       r"dołącza|przejmuje|przejęci\w*|otwiera|otworzy\w*|uruchamia|wprowadza|ogłasza|nawiązuje|partnerem|wygrywa|wygrał\w*|zdobywa|"
                       r"zdobył\w*|nagrod\w*|nominacj\w*|wyróżni\w*|w gronie|powołuje|prezesem|"
                       r"übernimmt|eröffnet|startet|kooperiert|partnerschaft|gewinnt|ernennt|ausgezeichnet)\b", re.I)
NOT_NEWS = re.compile(r"\b(how to|guide|checklist|tips|lessons|what is|why |vs\.?|top \d+|\d+ (ways|trends|steps|reasons))\b|\?\s*$", re.I)


def announces(title: str) -> bool:
    return bool(ANNOUNCES.search(title or "")) and not NOT_NEWS.search(title or "")


STOP_CLASSES = {"budget_exceeded", "provider_billing", "auth", "access_denied", "rate_limited"}


def stops_search(exc: Exception) -> bool:
    """Errors that would hit every next search the same way (no budget, no credit, refused key, rate limit). Others belong to one query."""
    from .sources.base import BudgetExceeded
    return isinstance(exc, BudgetExceeded) or getattr(exc, "error_class", None) in STOP_CLASSES


def guess_type(text: str) -> str:
    t = (text or "").lower()
    for pat, kind in TYPE_WORDS:
        if re.search(pat, t):
            return kind
    return "content"


# One search per firm per check, as before; WHICH search rotates through these families, so over six checks a firm is asked about each kind of
# news and the monthly spend does not rise. A firm from Poland is also asked in Polish (its own press writes Polish). The headline must still
# name the firm and carry its own date (see news()).
NEWS_FAMILIES: list[tuple[str, str, str]] = [
    ("clients", "new client OR contract OR customer OR won", "nowy klient OR umowa OR kontrakt OR wygrał"),
    ("partners", "partnership OR partner OR alliance announced", "partnerstwo OR partner OR współpraca"),
    ("investment", "acquisition OR acquires OR investment OR funding", "przejęcie OR przejmuje OR inwestycja OR finansowanie"),
    ("leadership", "appoints OR new CEO OR new CTO OR managing director", "nowy prezes OR nowy dyrektor OR powołanie zarząd"),
    ("markets", "opens office OR expands OR new market OR launches", "nowe biuro OR ekspansja OR rynek OR uruchamia"),
    ("trouble", "layoffs OR redundancies OR restructuring OR insolvency OR investigation", "zwolnienia OR restrukturyzacja OR upadłość OR postępowanie"),
]


def news_query(c: dict[str, Any], n: int) -> tuple[str, int]:
    """(the query, its family number) for the n-th news check of this firm: the family after the last one asked."""
    i = n % len(NEWS_FAMILIES)
    _, en, pl = NEWS_FAMILIES[i]
    words = f"{en} OR {pl}" if (c.get("origin") or "") == "PL" else en
    return f"\"{c['name']}\" {words}", i


def news(conn: Conn, comps: list[dict[str, Any]], search: Callable[[str, dict[str, Any]], list[dict[str, Any]]] | None, now: datetime) -> dict[str, int]:
    if search is None:
        return {"news_searches": 0}
    from .research.exa_search import since, text_contents
    done = made = failed = 0
    stopped = None
    off = switched_off(conn, "news")
    for c in most_overdue(conn, [c for c in comps if c["key"] not in off], "news", now, lambda c: NEWS_DAYS.get(c["tier"])):
        days = NEWS_DAYS.get(c["tier"])
        if not days or done >= SEARCHES_PER_RUN or not due(conn, c["key"], "news", days, now):
            continue
        done += 1
        last = (last_run(conn, c["key"], "news") or {}).get("last_value") or {}
        query, family = news_query(c, int(last.get("family", -1)) + 1 if isinstance(last, dict) else 0)
        body = {"query": query, "type": "auto", "numResults": 8, "startPublishedDate": since(days + 3, now),
                "contents": text_contents(1500)}
        try:
            pages = search(f"competitor_news:{c['key']}", body)
        except Exception as exc:  # noqa: BLE001
            if stops_search(exc):         # budget used up, billing, key or rate limit: the provider's problem, not this firm's; stop searching
                stopped = type(exc).__name__
                break
            remember(conn, c["key"], "news", None, now, error=why(exc))       # anything else: this firm's search failed; go on
            failed += 1
            continue
        variants = sorted(ct.name_keys(c)) + [c["name"]]
        own = urlparse(c.get("url") or "").hostname or ""
        own = own.removeprefix("www.")
        kept = 0
        for p in pages:
            title, text = p.get("title") or "", f"{p.get('title') or ''} {p.get('text') or ''}"
            if kept >= NEWS_PER_FIRM or not p.get("url", "").startswith("https://") or not on_page(variants, title):
                continue                      # the headline must name the firm: a passing mention in the text is not news about it
            host = (urlparse(p["url"]).hostname or "").removeprefix("www.")
            ours = bool(own and host.endswith(own))
            kind = guess_type(text[:600])
            if kind == "content" and not ours:
                continue                      # blog posts and opinion pieces elsewhere say nothing about what the firm did
            if not p.get("published"):
                continue                      # no date on the page: a move needs its own date, never the day we happened to find it
            got = candidate(conn, c["key"], day=p["published"][:10], kind=kind,
                            headline=title, source=p["url"], grade="official" if ours else "reported",
                            impact=1, actor="collector:news", detail=(p.get("text") or "")[:400] or None)
            made += got
            kept += got
        remember(conn, c["key"], "news", {"pages": len(pages), "family": family}, now)
    return {"news_searches": done, "news_candidates": made, "news_failed": failed, **({"news_stopped": stopped} if stopped else {})}


# ------------------------------------------------------------------ the job
def run(conn: Conn, *, fetch: Fetch, search: Callable[[str, dict[str, Any]], list[dict[str, Any]]] | None = None, now: datetime | None = None,
        post: Callable[[str, dict[str, Any]], str] | None = None, sleep: Callable[[float], None] | None = None,
        renew: Callable[[], None] | None = None) -> dict[str, Any]:
    """Every check for every due firm in one job: the single weekly job used before the split (RI_COMPETITOR_WATCH_MODE=legacy)."""
    now = now or datetime.now(timezone.utc)
    fetch, post, search = _guard_all(conn, fetch, post, search, renew)
    comps = tracked(conn, lean=True)
    if not comps:
        return {"firms": 0}
    out: dict[str, Any] = {"firms": len(comps)}
    from .competitor_sources import run_all                 # tenders first: the awards step below turns new wins into candidates
    out.update(run_all(conn, comps, fetch=fetch, post=post, now=now, **({"sleep": sleep} if sleep else {})))
    out["award_candidates"] = awards_since(conn, comps, now)
    conn.commit()
    roles = open_roles(conn, comps, fetch, now)
    out["firms_with_roles"] = sum(1 for v in roles.values() if v)
    conn.commit()
    out.update(homepages(conn, comps, fetch, now))
    conn.commit()
    out.update(news(conn, comps, search, now))
    out.update(triage(conn, now))
    conn.commit()
    return out


# Checks that look at one firm at a time; a person's "Check now" runs these for one firm. The checks that read one shared list for every firm
# (public tenders, contract awards, justjoin.it, vendor partner pages, GDELT) keep their daily run: run for one firm they would move the
# shared "last checked" mark and the other firms would miss what came in.
PER_FIRM_CHECKS = ("homepage", "news", "sitemap", "feed", "clutch", "careers", "krs", "ch", "aws", "cases")


def refresh_firm(conn: Conn, key: str, *, fetch: Fetch, search: Callable[[str, dict[str, Any]], list[dict[str, Any]]] | None = None,
                 post: Callable[[str, dict[str, Any]], str] | None = None, ask: Any = None, now: datetime | None = None,
                 renew: Callable[[], None] | None = None) -> dict[str, Any]:
    """Every per-firm check for one firm, now, whatever its cadence: what a person's "Check now" queues (job ``competitor_refresh``).
    The first run of a check is still a baseline, and what it finds still waits on Review. Case studies are read when the model is set up."""
    from . import competitor_sources as cs
    now = now or datetime.now(timezone.utc)
    fetch, post, search = _guard_all(conn, fetch, post, search, renew)
    comps = [c for c in tracked(conn, lean=True) if c["key"] == key]
    if not comps:
        return {"firms": 0}
    out: dict[str, Any] = {"firm": key}
    token = FORCE.set(frozenset([key]))
    try:
        steps: list[Callable[[], dict[str, Any]]] = [
            lambda: cs.sitemaps(conn, comps, fetch, now), lambda: cs.feeds(conn, comps, fetch, now), lambda: cs.clutch(conn, comps, fetch, now),
            lambda: cs.careers(conn, comps, fetch, post, now), lambda: cs.registers(conn, comps, fetch, now),
            lambda: cs.aws(conn, comps, fetch, now, lambda _s: None), lambda: homepages(conn, comps, fetch, now), lambda: news(conn, comps, search, now)]
        if ask is not None:
            from .competitor_cases import run as read_cases
            steps.append(lambda: {f"cases_{k}": v for k, v in read_cases(conn, fetch=fetch, ask=ask, now=now, only=key).items()})
        for step in steps:
            try:
                out.update(step())
            except Exception as exc:  # noqa: BLE001  (one broken source never stops the others)
                conn.rollback()
                out.setdefault("errors", []).append(f"{type(exc).__name__}: {exc}"[:200])
            conn.commit()
    finally:
        FORCE.reset(token)
    return out


def http_fetch(url: str, headers: dict[str, str] | None = None) -> str:
    """One public page, through the client that only reaches public addresses and re-checks every redirect."""
    from .sources.safe import SafeClient

    async def go() -> str:
        r = await SafeClient(timeout=20).get(url, headers={"User-Agent": "Mozilla/5.0 (compatible; CodestResearch/1.0)", "Accept": "text/html,application/xml", **(headers or {})},
                                             follow_redirects=True)
        r.raise_for_status()
        return r.text[:3_000_000]
    return asyncio.run(go())


def http_post(url: str, body: dict[str, Any]) -> str:
    """A JSON POST to a public address (job boards that search by POST), through the same public-address client."""
    from .sources.safe import SafeClient

    async def go() -> str:
        r = await SafeClient(timeout=20).post(url, json=body, headers={"User-Agent": "Mozilla/5.0 (compatible; CodestResearch/1.0)", "Accept": "application/json"})
        r.raise_for_status()
        return r.text[:3_000_000]
    return asyncio.run(go())


def _guard_all(conn: Conn, fetch: Fetch, post: Any, search: Any, renew: Callable[[], None] | None) -> tuple[Any, Any, Any]:
    return (guarded(conn, fetch, renew=renew), guarded(conn, post, renew=renew) if post else None,
            guarded(conn, search, renew=renew) if search else None)


# ------------------------------------------------------------------ one small job per check (the split lane)
# Each check is its own short, idempotent job ("competitor_check", payload {check, day}), queued once a day and spread over the day, so the
# background lane takes CRM and Lemlist syncs in between instead of waiting behind one long run of every source for every firm. Each job
# works through the firms that are due for its check, most overdue first, up to the check's own per-run cap.
def _steps() -> dict[str, Callable[..., dict[str, Any]]]:
    from . import competitor_sources as cs

    def tenders(conn: Conn, comps: list[dict[str, Any]], fetch: Fetch, post: Any, search: Any, now: datetime, sleep: Any) -> dict[str, Any]:
        out = dict(cs.tenders(conn, comps, fetch, now, sleep))
        out["award_candidates"] = awards_since(conn, comps, now)          # awards read what the tenders step just stored
        return out

    def jobs(conn: Conn, comps: list[dict[str, Any]], fetch: Fetch, post: Any, search: Any, now: datetime, sleep: Any) -> dict[str, Any]:
        roles = open_roles(conn, comps, fetch, now)
        return {"firms_with_roles": sum(1 for v in roles.values() if v)}

    def identity(conn: Conn, comps: list[dict[str, Any]], fetch: Fetch, post: Any, search: Any, now: datetime, sleep: Any) -> dict[str, Any]:
        from . import competitor_identity as ci
        return {"links": ci.link_all(conn, now=now)}           # database only: no fetch

    def discovery(conn: Conn, comps: list[dict[str, Any]], fetch: Fetch, post: Any, search: Any, now: datetime, sleep: Any) -> dict[str, Any]:
        from . import competitor_discovery as cd
        return cd.run(conn, fetch, now, search)                  # reads the tracked firms itself; homepages and searches through the guarded callers

    return {
        "identity": identity,
        "discovery": discovery,
        "tenders": tenders,
        "sitemap": lambda conn, comps, fetch, post, search, now, sleep: cs.sitemaps(conn, comps, fetch, now),
        "feed": lambda conn, comps, fetch, post, search, now, sleep: cs.feeds(conn, comps, fetch, now),
        "gdelt": lambda conn, comps, fetch, post, search, now, sleep: cs.gdelt(conn, comps, fetch, now, sleep) if cs.GDELT_ON() else {"skipped": "off"},
        "clutch": lambda conn, comps, fetch, post, search, now, sleep: cs.clutch(conn, comps, fetch, now),
        "careers": lambda conn, comps, fetch, post, search, now, sleep: cs.careers(conn, comps, fetch, post, now),
        "registers": lambda conn, comps, fetch, post, search, now, sleep: cs.registers(conn, comps, fetch, now),
        "aws": lambda conn, comps, fetch, post, search, now, sleep: cs.aws(conn, comps, fetch, now, sleep),
        "partners": lambda conn, comps, fetch, post, search, now, sleep: cs.partner_pages(conn, comps, fetch, now),
        "jobs": jobs,
        "homepage": lambda conn, comps, fetch, post, search, now, sleep: homepages(conn, comps, fetch, now),
        "news": lambda conn, comps, fetch, post, search, now, sleep: news(conn, comps, search, now),
    }


CHECK_ORDER = ("identity", "tenders", "jobs", "homepage", "sitemap", "feed", "careers", "clutch", "registers", "aws", "partners", "news", "gdelt", "discovery")
NO_FIRM_LIST = {"identity", "discovery"}         # checks that read what they need themselves
CHECK_SPACING_MINUTES = 20          # the day's check jobs start this far apart, so other background work runs in between


def run_check(conn: Conn, check: str, *, fetch: Fetch, post: Any = None, search: Any = None, now: datetime | None = None,
              sleep: Callable[[float], None] | None = None, renew: Callable[[], None] | None = None) -> dict[str, Any]:
    """One check for the firms that are due for it (job ``competitor_check``). Re-running the same day is harmless: what ran is not due."""
    steps = _steps()
    if check not in steps:
        raise ValueError(f"unknown competitor check {check!r}")
    if check in sources_off():
        return {"check": check, "skipped": "off (RI_COMPETITOR_SOURCES_OFF)"}
    now = now or datetime.now(timezone.utc)
    fetch, post, search = _guard_all(conn, fetch, post, search, renew)
    comps = [] if check in NO_FIRM_LIST else tracked(conn, lean=True)
    if not comps and check not in NO_FIRM_LIST:
        return {"check": check, "firms": 0}
    t0 = time.monotonic()
    out = {"check": check, "firms": len(comps), **steps[check](conn, comps, fetch, post, search, now, sleep or time.sleep)}
    out.update(triage(conn, now))
    conn.commit()
    out["seconds"] = round(time.monotonic() - t0, 2)
    return out


def mode() -> str:
    """split (default): one small job per check each day. legacy: the single job of every check, once a week, as before migration 0122."""
    return "legacy" if os.environ.get("RI_COMPETITOR_WATCH_MODE", "").strip().lower() == "legacy" else "split"


def schedule(conn: Conn, now: datetime) -> int:
    """The lane (daily). Split mode queues the day's check jobs, spaced out; each job decides which firms are due for its check."""
    from .jobs.queue import enqueue
    if not conn.execute("SELECT 1 FROM competitors LIMIT 1").fetchone():
        return 0
    if mode() == "legacy":
        year, week, _ = now.isocalendar()
        _, created = enqueue(conn, "competitor_watch", {"week": f"{year}-W{week:02d}"}, idempotency_key=f"competitor_watch:{year}-W{week:02d}", max_attempts=2)
        return int(created)
    day = now.date().isoformat()
    made = 0
    for i, check in enumerate(CHECK_ORDER):
        _, created = enqueue(conn, "competitor_check", {"check": check, "day": day}, idempotency_key=f"competitor_check:{check}:{day}", max_attempts=2,
                             run_after=now + timedelta(minutes=CHECK_SPACING_MINUTES * i), correlation_id=f"competitor-check:{day}")
        made += int(created)
    return made


def watch_status(conn: Conn) -> dict[str, Any]:
    rows = qa(conn, "SELECT check_name, max(last_run_at) AS at, count(*) FILTER (WHERE last_error IS NOT NULL) AS errors FROM competitor_watch GROUP BY check_name")
    return {r["check_name"]: {"last_run": r["at"].isoformat() if r["at"] else None, "errors": r["errors"]} for r in rows}

