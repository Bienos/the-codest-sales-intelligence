"""UK Companies House: which registered company each UK target account is, and who was newly appointed to run its technology.

Why: a new CTO, CIO or digital director often reviews suppliers and plans in their first months (MAN-01), and until now we only learnt of one
when the news wrote about it. Directors' appointments are filed at Companies House within 14 days, with the director's occupation, so the
official register tells us first, for every UK account, at no cost.

How it runs: as the source ``registry-companies-house`` (Administration, Sources: test it, switch it on, pause it). The scheduler reads it
every hour like any other source; each run spends a slice of the daily allowance (``RI_COMPANIES_HOUSE_DAILY_REQUESTS``, default 1,000 a day,
so about 42 calls an hour), and never more than ``RATE_MAX`` calls in ``RATE_WINDOW_S`` seconds (Companies House allows 600 per 5 minutes per
key). Nothing runs without ``COMPANIES_HOUSE_API_KEY``.

Each run, in this order:
1. Officers: matched companies not read for ``POLL_EVERY_DAYS`` days, the longest-unread first. An appointment counts when it is current (not
   resigned), was made in the last ``NEW_WITHIN_DAYS`` days and the occupation reads as a technology or digital leader (``leader_role``). Each
   one becomes a document (the officers page is its address) and then a ``technology_leader_appointed`` event of tier S1, which MAN-01 judges.
   Resignations are not used: no rule reads them.
2. Matching: UK target accounts without a company number. One search by name; only a confident match is kept (``choose``). A search that
   finds none is not repeated for ``MISS_RETRY_DAYS`` days.
"""
from __future__ import annotations

import asyncio
import base64
import json
import math
import re
import time
import unicodedata
from datetime import date, datetime, timedelta, timezone
from typing import Any, Awaitable, Callable

from ..db import Conn, jb, q1, qa
from .base import (AuthError, ConnectorError, FetchBatch, HealthCheck, NotFound, RateLimited, RawItem, SourceDescriptor,
                   SourceDocumentDraft)
from .http import request_json

SOURCE_ID = "registry-companies-house"
API = "https://api.company-information.service.gov.uk"
OFFICERS_PAGE = "https://find-and-update.company-information.service.gov.uk/company/{n}/officers"
RATE_MAX, RATE_WINDOW_S = 500, 300          # under Companies House's own 600 per 5 minutes, so a burst never reaches it
RUNS_PER_DAY = 24                           # the source is read hourly (poll_interval_s 3600)
POLL_EVERY_DAYS = 7                         # MAN-01 counts from day 30 in the role, so a weekly read is never late
NEW_WITHIN_DAYS = 90
MISS_RETRY_DAYS = 30
MAX_TIES = 3                                # at most this many company profiles are read to settle a tie between equal names
OFFICER_PAGES = 3                           # 100 officers a page; long histories are read up to this many pages
NO_KEY = "COMPANIES_HOUSE_API_KEY is not set: add the free key from developer.company-information.service.gov.uk on the worker."


# ------------------------------------------------------------------ technology leaders, from the occupation a director files
# Read in this order: a role that is clearly something else wins (a "Chief Information Security Officer" is security, not the CIO).
# Left out on purpose: a bare "CIO" (at an asset manager it is the Chief Investment Officer) and "Technical Director" (an underwriting
# title at insurers). leader_role uses MAN-01's own words; digital and data leaders have no slot of their own there, so they count as
# information leaders (cio), and the exact title is kept beside it as leader_title.
_NOT_TECH = re.compile(r"\b(accountan\w*|accounting|audit\w*|actuar\w*|underwrit\w*|financ\w*|cfo|treasur\w*|invest\w*|legal|counsel|solicitor|lawyer|"
                       r"marketing|sales|commercial|human resources|people|hr|recruit\w*|security|ciso|compliance|risk|operating|coo|credit|lending|"
                       r"customer|revenue|brand|communications?)\b", re.I)
# inside the leader words themselves only these spoil it ("Chief Operating and Technology Officer" still runs technology)
_NOT_TECH_IN_TITLE = re.compile(r"\b(financ\w*|invest\w*|accounting|legal|marketing|sales|security|risk|people|human)\b", re.I)
_TECH_WORD = re.compile(r"\b(technology|information|digital|data|engineering)\b", re.I)
_ROLES: list[tuple[str, re.Pattern[str]]] = [
    # information first: "IT Director" is read as "information technology director", which is the CIO's title, not the CTO's
    ("cio", re.compile(r"\b(c\.?d\.?i?\.?o|chief (information|digital|data)( and \w+)? officer|chief \w+ and (information|digital|data) officer|"
                       r"(information technology|information|digital|data) director|director of (information technology|information|digital|data)|"
                       r"head of (information technology|digital))\b", re.I)),
    ("cto", re.compile(r"\b(c\.?t\.?o|chief (technology|technical|tech)( and \w+)? officer|chief \w+ and (technology|technical) officer|"
                       r"(group |global )?(technology|tech) director|director of (technology|tech)|head of technology|vp,? (of )?technology|"
                       r"vice president,? (of )?technology)\b", re.I)),
    ("head_engineering", re.compile(r"\b(engineering director|director of (software )?engineering|software engineering director|head of (software )?engineering|"
                                    r"chief engineering officer|vp,? (of )?engineering|vice president,? (of )?engineering)\b", re.I)),
    ("head_platform", re.compile(r"\b(chief platform officer|platform director|director of platforms?|head of platforms?)\b", re.I)),
    ("head_payments", re.compile(r"\b(payments? (technology|engineering) director|head of payments? (technology|engineering))\b", re.I)),
]
_ACRONYM_IT = re.compile(r"\bIT\b")         # "IT" in capitals is information technology; "it" in a sentence is not


def leader_role(occupation: str | None) -> str | None:
    """The MAN-01 leader role an occupation reads as (cto, cio, head_engineering, head_platform, head_payments), or None.
    "Chief Technology Officer", "Group CTO", "Chief Digital Officer", "IT Director", "Director of Engineering" are leaders;
    "Chief Financial Officer", "Technical Accountant", "Chief Investment Officer", "CIO" and "Company Director" are not."""
    text = re.sub(r"\s+", " ", (occupation or "").replace("&", " and ")).strip()
    if not text:
        return None
    if _ACRONYM_IT.search(text):
        text = _ACRONYM_IT.sub("information technology", text)
    for role, rx in _ROLES:
        m = rx.search(text)
        if not m:
            continue
        rest = (text[:m.start()] + " " + text[m.end():]).strip()     # what the title says besides the leader words
        if _NOT_TECH_IN_TITLE.search(m.group(0)) or (_NOT_TECH.search(rest) and not _TECH_WORD.search(rest)):
            return None
        return role
    return None


# ------------------------------------------------------------------ company names
_LEGAL = re.compile(r"\b(public limited company|limited liability partnership|limited partnership|limited|ltd|plc|llp|lp|cyfyngedig|cyf|ccc|cic)\b")


def norm_name(name: str | None) -> str:
    """A company name for comparison: accents, case, punctuation, "the" and the UK legal form removed ("The Example Bank PLC" ->
    "example bank"; "J.P. Morgan & Co Ltd" -> "jp morgan and co"). Words such as Group, Holdings or UK are kept: they name another company."""
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().casefold()
    s = s.replace("&", " and ").replace("+", " and ")
    s = re.sub(r"[.'’]", "", s)
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    s = re.sub(r"^the ", "", s)
    s = _LEGAL.sub(" ", s)
    return re.sub(r"\s+", " ", s).strip()


def _mentions_domain(profile: dict[str, Any] | None, domain: str | None) -> bool:
    d = (domain or "").casefold().removeprefix("www.")
    return bool(profile and d and d in json.dumps(profile).casefold())


async def choose(names: list[str], domain: str | None, items: list[dict[str, Any]], profile: Callable[[str], Awaitable[dict[str, Any] | None]]) -> dict[str, Any]:
    """The confident match among search results, or why there is none. Confident means: the registered name equals one of the account's
    names once the legal form is set aside, and the company is active. Several active companies with that name are told apart only when
    one profile shows the account's website (at most ``MAX_TIES`` profiles are read); otherwise it is ``ambiguous``, never a guess."""
    wanted = {n for n in (norm_name(x) for x in names) if n}
    same = [i for i in items if i.get("company_number") and norm_name(i.get("title")) in wanted]
    if not same:
        return {"status": "no_match", "basis": "no_exact_name", "seen": [i.get("title") for i in items[:5]]}
    active = [i for i in same if (i.get("company_status") or "").lower() == "active"]
    if not active:
        return {"status": "no_match", "basis": "not_active", "seen": [f"{i.get('title')} ({i.get('company_status')})" for i in same[:5]]}
    if len(active) == 1:
        return {"status": "matched", "basis": "exact_name", "number": active[0]["company_number"], "name": active[0].get("title")}
    shown = [i for i in active[:MAX_TIES] if _mentions_domain(await profile(i["company_number"]), domain)] if domain else []
    if len(shown) == 1:
        return {"status": "matched", "basis": "exact_name_and_website", "number": shown[0]["company_number"], "name": shown[0].get("title")}
    return {"status": "ambiguous", "basis": "several_active_companies", "seen": [f"{i.get('title')} ({i['company_number']})" for i in active[:5]]}


# ------------------------------------------------------------------ the API, with the rate window and the run's allowance
class OutOfAllowance(Exception):
    """This run has used its share of the day's calls: stop cleanly, the next run carries on."""


class RateWindow:
    """At most ``max_requests`` calls in any ``window_s`` seconds: a call that would pass it waits for the oldest to leave the window."""

    def __init__(self, max_requests: int = RATE_MAX, window_s: float = RATE_WINDOW_S, *, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep):
        self.max, self.window, self.clock, self.sleep = max_requests, window_s, clock, sleep
        self.sent: list[float] = []

    async def wait(self) -> None:
        now = self.clock()
        self.sent = [t for t in self.sent if now - t < self.window]
        if len(self.sent) >= self.max:
            await self.sleep(self.window - (now - self.sent[0]))
            now = self.clock()
            self.sent = [t for t in self.sent if now - t < self.window]
        self.sent.append(now)


class Api:
    """Every call to Companies House goes through here: it needs the key, waits for the rate window, counts the call and stops at the
    run's allowance. The key is the user name of HTTP basic authentication, with an empty password."""

    def __init__(self, client: Any, api_key: str | None, *, allowance: int, window: RateWindow | None = None):
        self.client, self.key, self.allowance = client, api_key, allowance
        self.window = window or RateWindow()
        self.used = 0

    def left(self) -> int:
        return self.allowance - self.used

    async def get(self, path: str, **params: Any) -> Any:
        if not self.key:
            raise AuthError(NO_KEY)
        if self.used >= self.allowance:
            raise OutOfAllowance()
        await self.window.wait()
        self.used += 1
        auth = "Basic " + base64.b64encode(f"{self.key}:".encode()).decode()
        return await request_json(self.client, "GET", API + path, params=params or None, headers={"Authorization": auth}, retries=0)

    async def search(self, name: str) -> list[dict[str, Any]]:
        return list((await self.get("/search/companies", q=name, items_per_page=20)).get("items") or [])

    async def profile(self, number: str) -> dict[str, Any] | None:
        try:
            return await self.get(f"/company/{number}")
        except NotFound:
            return None

    async def officers(self, number: str) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for page in range(OFFICER_PAGES):
            data = await self.get(f"/company/{number}/officers", items_per_page=100, start_index=page * 100)
            items = list(data.get("items") or [])
            out += items
            if not items or len(out) >= int(data.get("total_results") or 0) or self.left() <= 0:
                break
        return out


# ------------------------------------------------------------------ which accounts, and what is due
def _targets_sql() -> str:
    from ..target_market import target_sql
    return f"{target_sql('o')} AND o.country_code = 'GB'"


def due_polls(conn: Conn, now: datetime, limit: int) -> list[dict[str, Any]]:
    """Matched UK target accounts whose officers were not read for ``POLL_EVERY_DAYS`` days, the longest-unread first."""
    return qa(conn, f"""
        SELECT l.organization_id, l.company_number, l.company_name, o.display_name FROM companies_house_links l JOIN organizations o ON o.id=l.organization_id
        WHERE l.status='matched' AND {_targets_sql()} AND (l.officers_checked_at IS NULL OR l.officers_checked_at < %s)
        ORDER BY l.officers_checked_at NULLS FIRST, o.display_name LIMIT %s""", (now - timedelta(days=POLL_EVERY_DAYS), limit))   # noqa: S608


def due_matches(conn: Conn, now: datetime, limit: int) -> list[dict[str, Any]]:
    """UK target accounts with no company number yet: never searched, or searched without a confident match over ``MISS_RETRY_DAYS`` ago."""
    return qa(conn, f"""
        SELECT o.id, o.display_name, o.legal_name, o.canonical_domain,
               (SELECT i.identifier FROM organization_identifiers i WHERE i.organization_id=o.id AND i.scheme='COMPANIES_HOUSE' ORDER BY i.created_at LIMIT 1) AS known_number
        FROM organizations o LEFT JOIN companies_house_links l ON l.organization_id=o.id
        WHERE {_targets_sql()} AND (l.organization_id IS NULL OR (l.status <> 'matched' AND l.checked_at < %s))
        ORDER BY l.checked_at NULLS FIRST, o.in_master_list DESC, o.display_name LIMIT %s""", (now - timedelta(days=MISS_RETRY_DAYS), limit))   # noqa: S608


def used_today(conn: Conn, now: datetime) -> int:
    day = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)
    return int((q1(conn, "SELECT coalesce(sum(units), 0) AS n FROM provider_usage WHERE provider='companies_house' AND at >= %s AND at < %s",
                   (day, day + timedelta(days=1))) or {"n": 0})["n"])


def run_allowance(conn: Conn, now: datetime, daily: int) -> int:
    """This run's share of the day: the daily allowance spread over the hourly runs, never past what is left today."""
    return max(0, min(math.ceil(daily / RUNS_PER_DAY), daily - used_today(conn, now)))


def save_link(conn: Conn, org_id: str, res: dict[str, Any], now: datetime) -> str:
    """Remember the outcome of a search. A match also goes into organization_identifiers; a number already given to another account
    is not taken twice (the two accounts are probably one company), so this one is left ambiguous for a person to look at."""
    status, number = res["status"], res.get("number")
    if status == "matched":
        other = q1(conn, "SELECT organization_id FROM organization_identifiers WHERE scheme='COMPANIES_HOUSE' AND jurisdiction='GB' AND identifier=%s", (number,))
        if other and str(other["organization_id"]) != org_id:
            status, res = "ambiguous", {**res, "basis": "number_on_another_account", "other_account": str(other["organization_id"])}
        else:
            conn.execute("INSERT INTO organization_identifiers(organization_id, scheme, jurisdiction, identifier) VALUES (%s,'COMPANIES_HOUSE','GB',%s) "
                         "ON CONFLICT DO NOTHING", (org_id, number))
    conn.execute(
        "INSERT INTO companies_house_links(organization_id, status, company_number, company_name, basis, checked_at, detail) VALUES (%s,%s,%s,%s,%s,%s,%s) "
        "ON CONFLICT (organization_id) DO UPDATE SET status=EXCLUDED.status, company_number=EXCLUDED.company_number, company_name=EXCLUDED.company_name, "
        "basis=EXCLUDED.basis, checked_at=EXCLUDED.checked_at, detail=EXCLUDED.detail",
        (org_id, status, number if status == "matched" else None, res.get("name") if status == "matched" else None, res.get("basis"), now,
         jb({k: v for k, v in res.items() if k in ("seen", "other_account")})))
    return status


def new_leaders(officers: list[dict[str, Any]], now: datetime) -> list[dict[str, Any]]:
    """Current officers appointed in the last ``NEW_WITHIN_DAYS`` days whose occupation reads as a technology leader."""
    out = []
    for o in officers:
        try:
            start = date.fromisoformat(str(o.get("appointed_on") or "")[:10])
        except ValueError:
            continue
        role = leader_role(o.get("occupation"))
        if o.get("resigned_on") or not role or not (0 <= (now.date() - start).days <= NEW_WITHIN_DAYS):
            continue
        out.append({"name": (o.get("name") or "").strip(), "occupation": (o.get("occupation") or "").strip(), "officer_role": o.get("officer_role"),
                    "appointed_on": start.isoformat(), "officer_id": officer_id(o), "leader_role": role})
    return out


def officer_id(officer: dict[str, Any]) -> str:
    """Companies House's own id for the person (from the link to their appointments), else their name: the same person keeps the same id."""
    link = ((officer.get("links") or {}).get("officer") or {}).get("appointments") or ""
    m = re.search(r"/officers/([^/]+)/", link)
    return m.group(1) if m else norm_name(officer.get("name")).replace(" ", "-")


# ------------------------------------------------------------------ the connector
class CompaniesHouseConnector:
    """The source connector (spec 02 §5). ``fetch`` does one run's slice of work against the database it was built with and returns each
    new technology-leader appointment as an item; the ingest pipeline stores it and makes the event (``events.structured.emit_officer_event``)."""

    def __init__(self, client: Any, api_key: str | None, conn: Conn, *, daily_requests: int = 1000, window: RateWindow | None = None,
                 now_fn: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self.client, self.key, self.conn, self.daily, self.window, self.now_fn = client, api_key, conn, daily_requests, window, now_fn
        self.last: dict[str, Any] = {}

    def describe(self) -> SourceDescriptor:
        return SourceDescriptor(SOURCE_ID, "Companies-House", "official_api", "S1", "1")

    async def health_check(self) -> HealthCheck:
        if not self.key:
            return HealthCheck(False, NO_KEY, "auth")
        api = Api(self.client, self.key, allowance=1, window=self.window)
        try:
            data = await api.get("/search/companies", q="bank", items_per_page=1)
        except ConnectorError as exc:
            return HealthCheck(False, str(exc)[:200], exc.error_class)
        return HealthCheck("items" in data, "search answered" if "items" in data else "search answered without results", None if "items" in data else "schema_drift")

    async def fetch(self, cursor: str | None, limit: int) -> FetchBatch:
        now = self.now_fn()
        if not self.key:
            raise AuthError(NO_KEY)
        api = Api(self.client, self.key, allowance=run_allowance(self.conn, now, self.daily), window=self.window)
        items: list[RawItem] = []
        stats = {"polled": 0, "matched": 0, "no_match": 0, "ambiguous": 0, "leaders": 0, "errors": 0}
        stopped = None
        try:
            await self._poll(api, now, items, stats)
            await self._match(api, now, stats)
        except OutOfAllowance:
            stopped = "allowance"
        except RateLimited:
            stopped = "rate_limited"           # Companies House asked us to wait: what this run did is kept, the next run carries on
        finally:
            if api.used:
                self.conn.execute("INSERT INTO provider_usage(at, period, provider, operation, units, unit, cost_usd, cost_basis, source_id, detail) "
                                  "VALUES (%s,%s,'companies_house','officers_and_search',%s,'requests',0,'reported',%s,%s)",
                                  (now, now.strftime("%Y-%m"), api.used, SOURCE_ID, jb({**stats, "stopped": stopped})))
        self.last = {**stats, "requests": api.used, "allowance": api.allowance, "stopped": stopped}
        return FetchBatch(items=items, next_cursor=None, has_more=False, requested_at=now,
                          quota_usage={"requests": api.used, **{k: v for k, v in stats.items() if v}})

    async def _poll(self, api: Api, now: datetime, items: list[RawItem], stats: dict[str, int]) -> None:
        for c in due_polls(self.conn, now, max(api.left(), 0)):
            if api.left() <= 0:
                raise OutOfAllowance()
            officers: list[dict[str, Any]] = []
            try:
                officers = await api.officers(c["company_number"])
            except NotFound:                   # the number is no longer on the register: search the name again in MISS_RETRY_DAYS
                self.conn.execute("UPDATE companies_house_links SET status='no_match', basis='number_not_found', checked_at=%s WHERE organization_id=%s",
                                  (now, c["organization_id"]))
            except (OutOfAllowance, RateLimited, AuthError):
                raise
            except ConnectorError:
                stats["errors"] += 1           # read again on its next turn (POLL_EVERY_DAYS), not at once: one broken company cannot block the rest
            self.conn.execute("UPDATE companies_house_links SET officers_checked_at=%s WHERE organization_id=%s", (now, c["organization_id"]))
            stats["polled"] += 1
            for leader in new_leaders(officers, now):
                stats["leaders"] += 1
                payload = {**leader, "company_number": c["company_number"], "company_name": c["company_name"] or c["display_name"],
                           "account_name": c["display_name"], "organization_id": str(c["organization_id"])}
                items.append(RawItem(f"{c['company_number']}:{leader['officer_id']}:{leader['appointed_on']}", leader["appointed_on"], payload,
                                     OFFICERS_PAGE.format(n=c["company_number"])))

    async def _match(self, api: Api, now: datetime, stats: dict[str, int]) -> None:
        # a few more rows than calls left: accounts whose number is already known cost no call
        for o in due_matches(self.conn, now, max(api.left(), 0) + 50):
            oid = str(o["id"])
            if o["known_number"]:              # a person or the identity resolver already gave the number: no search needed
                stats[save_link(self.conn, oid, {"status": "matched", "basis": "identifier", "number": o["known_number"]}, now)] += 1
                continue
            if api.left() <= 0:
                raise OutOfAllowance()
            names = [n for n in (o["display_name"], o["legal_name"]) if n]
            res = await choose(names, o["canonical_domain"], await api.search(o["legal_name"] or o["display_name"]), api.profile)
            stats[save_link(self.conn, oid, res, now)] += 1

    async def fetch_by_id(self, external_id: str) -> RawItem | None:
        return None

    def canonicalize(self, item: RawItem) -> SourceDocumentDraft:
        p = item.payload
        start = datetime.fromisoformat(p["appointed_on"]).replace(tzinfo=timezone.utc)
        title = f"{p['company_name']}: {p['name']} appointed {str(p.get('officer_role') or 'officer').replace('-', ' ')} ({p['occupation']})"
        return SourceDocumentDraft(external_id=item.external_id, version_key=item.version or p["appointed_on"], canonical_url=item.url, title=title[:300],
                                   published_at=start, content_text=None, excerpt=None, language="en", raw_meta={"officer": p}, structured=p,
                                   kind="officer_appointment")


def build(conn: Conn, client: Any | None = None) -> CompaniesHouseConnector:
    """The connector with the worker's key and daily allowance. Without a key it is still built, so the source says why it cannot run."""
    from ..config import Settings
    from .safe import SafeClient
    st = Settings.from_env(require_auth=False)
    return CompaniesHouseConnector(client or SafeClient(timeout=30), st.companies_house_api_key, conn, daily_requests=st.companies_house_daily_requests)
