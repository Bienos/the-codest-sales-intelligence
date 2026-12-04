"""justjoin.it, the largest Polish IT job board, read for OUR accounts only (4 Dec 2026, for rule SRC-10 and the hiring rules).

What we read, and why it is allowed: robots.txt (checked 4 Dec 2026) publishes the sitemap of active offers (about 11,000 addresses, each with
the time it last changed) and allows the offer pages (/job-offer/...); only /api/, the profile pages and a few listing filters are disallowed,
and we read none of them. Every address is checked against robots.txt before it is called (Content Signals honoured), pages are read one at
a time with a pause, and at most ``MAX_PAGES`` offer pages a run. Each offer page carries a schema.org JobPosting (title, full ad text,
employer name and website, posting date, contract type).

How:
  1. Read the sitemap. An offer address starts with the employer's slug (``/job-offer/<employer>-<title>-<city>-<category>``); offers whose
     slug starts with the slug of one of our accounts, and whose title words look like an engineering role or a role that manages delivery,
     are kept. Nothing else is read.
  2. Read the offer page only when it is new to us or its "last changed" time moved; otherwise the stored ad is reused (and its stored
     sentence about an outside partner is kept: ``upsert_job`` never clears it on a read that did not see the text).
  3. The employer named on the page must match the account: its website is under the account's domain, or its name is the account's name.
     A guess from the slug alone is never stored.
The sitemap is the complete list of active offers, so an offer of ours that leaves it is closed (one board, "pl", for all of them).
B2B contracts are how most permanent engineering roles are paid in Poland, so justjoin's "contractor" type is not read as a contract role.
"""
from __future__ import annotations

import asyncio
import html
import json
import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

import httpx

from .ats import tech_keywords, vendor_mention_in
from .ats_more import parse_xml, request_text_patient
from .base import FetchBatch, HealthCheck, PolicyBlocked, RawItem, SourceDescriptor, SourceDocumentDraft
from .util import excerpt, parse_dt, sha, utcnow

SOURCE_ID = "jobs-justjoin-pl"
PROVIDER, BOARD = "justjoin", "pl"
SITEMAP = "https://justjoin.it/sitemaps/active-jobs.xml"
SITEMAP_HOST, SITEMAP_PATH = "public.justjoin.com", "/justjoinit/sitemaps/"     # where justjoin.it's own sitemap addresses redirect
MAX_PAGES = 120                  # offer pages read in one run (each is about 0.8 MB)
PAGE_PAUSE = 1.0                 # seconds between offer pages
MIN_SLUG = 4                     # shorter account slugs ("ing", "pko") match too much by prefix: they need the employer's website instead
_LD = re.compile(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", re.S | re.I)
_LEGAL = re.compile(r"\b(sp\.?\s*z\s*o\.?\s*o\.?|s\.?\s*a\.?|spółka akcyjna|sp\.?\s*k\.?|ltd\.?|limited|plc|gmbh|ag|ab|as|oy|inc\.?|llc|group|grupa|polska|poland)\b", re.I)


def slugify(name: str | None) -> str:
    t = _LEGAL.sub(" ", (name or "").casefold())
    t = t.translate(str.maketrans("ąćęłńóśźżäöüß", "acelnoszzaous"))
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")


def _host(url: str | None) -> str:
    h = (urlparse(url or "").hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def _under(host: str, domain: str | None) -> bool:
    d = (domain or "").lower().removeprefix("www.")
    return bool(host and d) and (host == d or host.endswith("." + d))


def offer_slug(url: str) -> str | None:
    m = re.match(r"https://justjoin\.it/job-offer/([a-z0-9-]+)/?$", url or "")
    return m.group(1) if m else None


def match_account(slug: str, accounts: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The account whose slug is the longest prefix of the offer's slug (followed by a hyphen)."""
    best = None
    for a in accounts:
        s = a["slug"]
        if len(s) >= MIN_SLUG and slug.startswith(s + "-") and (best is None or len(s) > len(best["slug"])):
            best = a
    return best


def job_posting(page: str) -> dict[str, Any] | None:
    for m in _LD.finditer(page or ""):
        try:
            d = json.loads(m.group(1))
        except ValueError:
            continue
        for x in d if isinstance(d, list) else [d]:
            if isinstance(x, dict) and x.get("@type") == "JobPosting" and x.get("title"):
                return x
    return None


def plain(markup: str | None) -> str:
    t = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", markup or "", flags=re.I | re.S)
    t = re.sub(r"<\s*(br|/p|/li|/h\d|li)\b[^>]*>", "\n", t, flags=re.I)
    return re.sub(r"[ \t\r\f\v]+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t))).strip()


def employment(types: Any, title: str) -> str:
    t = " ".join(types if isinstance(types, list) else [str(types or "")]).upper()
    if "INTERN" in t or re.search(r"\b(intern|internship|sta[zż])\b", title, re.I):
        return "internship"
    if "TEMPORARY" in t:
        return "contract"
    return "permanent" if t.strip() else "unknown"


def same_employer(ld: dict[str, Any], account: dict[str, Any]) -> bool:
    org = ld.get("hiringOrganization") or {}
    site = _host(org.get("sameAs") if isinstance(org.get("sameAs"), str) else None)
    if site and account.get("domain") and _under(site, account["domain"]):
        return True
    return slugify(org.get("name")) == account["slug"]          # the same name once legal forms are set aside ("Sp. z o.o.", "Polska"), never a longer one


class JustJoinConnector:
    def __init__(self, client: httpx.AsyncClient, *, accounts: list[dict[str, Any]], known: dict[str, dict[str, Any]] | None = None,
                 source_id: str = SOURCE_ID, now_fn=utcnow, robots=None, max_pages: int = MAX_PAGES):
        """``accounts``: [{id, name, slug, domain}], our accounts; ``known``: stored open justjoin ads by job id (title, url, updated_at_source...)."""
        from .webwatch import RobotsCache
        self.client, self.accounts, self.known, self.source_id, self.now = client, accounts, known or {}, source_id, now_fn
        self.robots = robots or RobotsCache()
        self.max_pages, self.pause = max_pages, PAGE_PAUSE
        self.sleep = asyncio.sleep          # replaced in tests

    def describe(self) -> SourceDescriptor:
        return SourceDescriptor(self.source_id, "justjoin.it", "official_api", "S2", "v1")

    async def _check(self, url: str) -> None:
        # justjoin.it's robots.txt lists its sitemaps for crawlers, and those addresses redirect to the publisher's file store, which has no
        # robots.txt of its own (it answers 403 for any missing file). Only that sitemap folder is taken as published; every other address,
        # the offer pages included, is checked against robots.txt as usual.
        u = urlparse(url)
        if u.scheme == "https" and u.hostname == SITEMAP_HOST and u.path.startswith(SITEMAP_PATH):
            return
        if not await self.robots.allowed(self.client, url):
            raise PolicyBlocked(self.robots.refusal(url))

    async def _get(self, url: str) -> str:
        return await request_text_patient(self.client, url, check=self._check, sleep=self.sleep, accept="text/html, application/xml, */*")

    async def _sitemap(self) -> tuple[list[tuple[str, str | None]], bool]:
        """Every (offer address, last changed) in the sitemap, and whether every part was read."""
        root = parse_xml(await self._get(SITEMAP), "justjoin.it sitemap")
        ns = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
        parts = [e.text.strip() for e in root.iter(f"{ns}loc") if e.text] if root.tag.endswith("sitemapindex") else []
        out: list[tuple[str, str | None]] = []
        complete = True
        docs = [root] if not parts else []
        for p in parts:
            try:
                docs.append(parse_xml(await self._get(p), "justjoin.it sitemap part"))
            except PolicyBlocked:
                raise
            except Exception:  # noqa: BLE001 - one unreadable part: keep the rest, but close nothing on this read
                complete = False
        for d in docs:
            for u in d.iter(f"{ns}url"):
                loc, mod = u.find(f"{ns}loc"), u.find(f"{ns}lastmod")
                if loc is not None and loc.text:
                    out.append((loc.text.strip(), mod.text.strip() if mod is not None and mod.text else None))
        return out, complete and bool(out)

    async def health_check(self) -> HealthCheck:
        try:
            urls, _ = await self._sitemap()
            return HealthCheck(bool(urls), None if urls else "the sitemap lists no offers")
        except Exception as exc:  # noqa: BLE001
            return HealthCheck(False, str(exc), getattr(exc, "error_class", "transient_network"))

    async def fetch(self, cursor: str | None, limit: int) -> FetchBatch:
        from ..signals.vendor_mention import relevant_title
        started = self.now()
        n = {"offers_listed": 0, "offers_of_our_accounts": 0, "pages_read": 0, "reused": 0, "not_our_employer": 0, "not_a_wanted_role": 0, "page_errors": 0}
        urls, complete = await self._sitemap()
        n["offers_listed"] = len(urls)
        items: list[RawItem] = []
        for url, mod in urls:
            slug = offer_slug(url)
            acc = match_account(slug, self.accounts) if slug else None
            if not acc:
                continue
            n["offers_of_our_accounts"] += 1
            k = self.known.get(slug)
            if k and (mod is None or str(k.get("updated_at_source") or "") == mod):
                n["reused"] += 1
                items.append(RawItem(external_id=slug, version=mod, url=url, payload={"_reused": True, "account": acc, "known": k, "lastmod": mod, "url": url}))
                continue
            if not relevant_title(slug[len(acc["slug"]) + 1:].replace("-", " ")):
                n["not_a_wanted_role"] += 1
                continue
            if n["pages_read"] >= self.max_pages:
                if k:            # out of reads this run: keep the stored ad listed rather than closing it
                    items.append(RawItem(external_id=slug, version=k.get("updated_at_source"), url=url,
                                         payload={"_reused": True, "account": acc, "known": k, "lastmod": k.get("updated_at_source"), "url": url}))
                continue
            if n["pages_read"]:
                await self.sleep(self.pause)
            n["pages_read"] += 1
            try:
                ld = job_posting(await self._get(url))
            except PolicyBlocked:
                raise
            except Exception:  # noqa: BLE001 - one unreadable page loses that ad this run, never the run
                ld = None
            if ld is None:
                n["page_errors"] += 1
                if k:
                    items.append(RawItem(external_id=slug, version=k.get("updated_at_source"), url=url,
                                         payload={"_reused": True, "account": acc, "known": k, "lastmod": k.get("updated_at_source"), "url": url}))
                continue
            if not same_employer(ld, acc):
                n["not_our_employer"] += 1
                continue
            if not relevant_title(ld.get("title") or ""):
                n["not_a_wanted_role"] += 1
                continue
            items.append(RawItem(external_id=slug, version=mod, url=url, payload={"ld": ld, "account": acc, "lastmod": mod, "url": url}))
        return FetchBatch(items, None, False, started, "v1", quota_usage={"requests": 1 + n["pages_read"], **n}, complete_listing=complete)

    async def fetch_by_id(self, external_id: str) -> RawItem | None:
        return None

    def canonicalize(self, item: RawItem) -> SourceDocumentDraft:
        p = item.payload
        acc = p["account"]
        if p.get("_reused"):
            k = p["known"]
            rec = {"provider": PROVIDER, "board": BOARD, "job_id": item.external_id, "employer_name": acc["name"], "title": k["title"], "team": k.get("team"),
                   "location": k.get("location"), "employment_type": k.get("employment_type") or "unknown", "posted_at": k.get("posted_at"),
                   "updated_at_source": p.get("lastmod"), "url": p["url"], "tech_keywords": list(k.get("tech_keywords") or []), "open_status": "open",
                   "vendor_mention": None}
            return SourceDocumentDraft(item.external_id, sha(item.external_id, p.get("lastmod"), k["title"]), p["url"], k["title"], k.get("posted_at"), None,
                                       None, structured=rec, kind="job_posting")
        ld = p["ld"]
        title = re.sub(r"\s+", " ", ld.get("title") or "").strip()
        text = plain(ld.get("description"))
        addr = ((ld.get("jobLocation") or {}).get("address") or {}) if isinstance(ld.get("jobLocation"), dict) else {}
        posted = parse_dt(ld.get("datePosted"))
        org = ld.get("hiringOrganization") or {}
        # the account's own name, so the pipeline links the ad to the account we matched (the page's name is kept beside it)
        rec = {"provider": PROVIDER, "board": BOARD, "job_id": item.external_id, "employer_name": acc["name"], "title": title, "team": None,
               "location": addr.get("addressLocality"), "employment_type": employment(ld.get("employmentType"), title), "posted_at": posted,
               "updated_at_source": p.get("lastmod"), "url": p["url"], "tech_keywords": tech_keywords(f"{title} {text}"), "open_status": "open",
               "vendor_mention": vendor_mention_in(text), "country": addr.get("addressCountry") or "PL"}
        return SourceDocumentDraft(item.external_id, sha(item.external_id, p.get("lastmod"), title), p["url"], title, posted, None, excerpt(text),
                                   raw_meta={"employer_on_page": org.get("name"), "employer_site": org.get("sameAs"), "valid_through": ld.get("validThrough"),
                                             "account_id": acc["id"]},
                                   structured=rec, kind="job_posting")


def build(conn: Any, client: httpx.AsyncClient) -> JustJoinConnector:
    """Our accounts (with a slug long enough to match safely) and the open justjoin ads we already hold."""
    from ..db import qa
    accounts = []
    for o in qa(conn, "SELECT id, display_name, legal_name, canonical_domain FROM organizations WHERE in_master_list"):
        for name in {o["display_name"], o["legal_name"]} - {None}:
            s = slugify(name)
            if len(s) >= MIN_SLUG:
                accounts.append({"id": str(o["id"]), "name": o["display_name"], "slug": s, "domain": o["canonical_domain"]})
    known = {r["job_id"]: r for r in qa(conn, "SELECT job_id, title, team, location, employment_type, posted_at, url, tech_keywords, updated_at_source "
                                              "FROM job_postings WHERE provider=%s AND board=%s AND open_status='open'", (PROVIDER, BOARD))}
    for k in known.values():           # stored as a timestamp; the sitemap gives text: compare as the sitemap writes it
        v = k.get("updated_at_source")
        k["updated_at_source"] = v.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S+00:00") if isinstance(v, datetime) else v
    return JustJoinConnector(client, accounts=accounts, known=known)
