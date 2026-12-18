"""Official procurement connectors: EU TED and UK Find a Tender (OCDS).

STATUS: pending_connector_validation. Field names/endpoints below follow the public documentation as known at
build time; the sandbox egress proxy blocked live calls, so they have NOT been verified against live responses
(see docs/integrations/INVENTORY.md). Tests use hand-authored fixtures, not recorded traffic.
"""
from __future__ import annotations

import asyncio
import re
import time
from datetime import timedelta
from urllib.parse import quote

from datetime import datetime
from typing import Any

import httpx

from .base import (FetchBatch, HealthCheck, RawItem, SchemaDrift, SourceDescriptor, SourceDocumentDraft)
from .http import request_json, request_json_patient
from .util import excerpt, first_text, parse_dt, sha, tz_of, utcnow

TED_URL = "https://api.ted.europa.eu/v3/notices/search"
FTS_URL = "https://www.find-tender.service.gov.uk/api/1.0/ocdsReleasePackages"
# planning / planningUpdate: UK1 pipeline, UK2 preliminary market engagement and UK3 planned procurement notices (Procurement Act 2023), kept since
# 30 Nov 2026 for the pre-tender rule SRC-07; before that they were dropped here although canonicalize already had a planning branch.
FTS_TAGS = {"planning", "planningUpdate", "tender", "tenderUpdate", "tenderAmendment", "tenderCancellation", "award", "awardUpdate"}
TED_NOTICE_PAGE = re.compile(r"^https://ted\.europa\.eu/[a-z]{2}/notice/")
TED_FIELDS = ["publication-number", "notice-title", "buyer-name", "buyer-country", "notice-type", "publication-date",
              "deadline-receipt-tender-date-lot", "classification-cpv", "procedure-type", "links",
              "procedure-identifier", "change-notice-version-identifier",          # a change notice names the notice it changes (eForms)
              "estimated-value-proc", "estimated-value-cur-proc"]                  # the procedure's estimated value, when the buyer gives one


def derive_status(now: datetime, *, kind: str, deadline: datetime | None, amended: bool = False, cancelled: bool = False) -> str:
    """Spec 07 §13 / UJ-03: an award is never 'open'; a past deadline is 'expired'; amended notices stay open."""
    if cancelled:
        return "cancelled"
    if kind == "award":
        return "awarded"
    if kind == "planning":
        return "planning"
    if deadline is not None and deadline <= now:
        return "expired"
    if kind == "contract_notice":
        return "amended" if amended else "open"
    return "unknown"


def ted_english_url(url: str | None) -> str | None:
    """TED shows the same notice page in every EU language: always keep the English one (the tender list switches it to Polish for Polish users)."""
    return TED_NOTICE_PAGE.sub("https://ted.europa.eu/en/notice/", url) if url else url


def _ted_kind(notice_type: str | None) -> str:
    t = (notice_type or "").lower()
    if t.startswith("can") or "award" in t:
        return "award"
    if t.startswith(("pin", "pmc")) or "planning" in t:
        return "planning"
    if t.startswith(("cn", "competition")) or "contract-notice" in t:
        return "contract_notice"
    return "other"


class TedConnector:
    def __init__(self, client: httpx.AsyncClient, *, query: str, source_id: str = "procurement-ted", page_size: int = 100,
                 now_fn=utcnow):
        self.client, self.query, self.source_id, self.page_size, self.now = client, query, source_id, page_size, now_fn

    def describe(self) -> SourceDescriptor:
        return SourceDescriptor(self.source_id, "TED", "official_api", "S1", "v3")

    async def health_check(self) -> HealthCheck:
        try:
            await request_json(self.client, "POST", TED_URL, json={"query": self.query, "fields": ["publication-number"], "page": 1, "limit": 1},
                               retries=0)
            return HealthCheck(True)
        except Exception as exc:  # noqa: BLE001
            return HealthCheck(False, str(exc), getattr(exc, "error_class", "transient_network"))

    async def fetch(self, cursor: str | None, limit: int) -> FetchBatch:
        page = int(cursor) if cursor else 1
        body = {"query": self.query, "fields": TED_FIELDS, "page": page, "limit": min(limit, self.page_size), "scope": "ACTIVE",
                "paginationMode": "PAGE_NUMBER"}
        data = await request_json(self.client, "POST", TED_URL, json=body)
        if not isinstance(data, dict) or "notices" not in data:
            raise SchemaDrift("TED response has no 'notices'")
        items = [RawItem(external_id=str(n["publication-number"]), version=None, payload=n) for n in data["notices"]
                 if n.get("publication-number")]
        total = int(data.get("totalNoticeCount", 0))
        has_more = page * body["limit"] < total
        return FetchBatch(items, str(page + 1) if has_more else None, has_more, self.now(), "v3",
                          quota_usage={"requests": 1}, partial_result=False)

    async def fetch_by_id(self, external_id: str) -> RawItem | None:
        body = {"query": f'publication-number = "{external_id}"', "fields": TED_FIELDS, "page": 1, "limit": 1, "scope": "ALL"}
        data = await request_json(self.client, "POST", TED_URL, json=body)
        ns = data.get("notices", [])
        return RawItem(external_id, None, ns[0]) if ns else None

    def canonicalize(self, item: RawItem) -> SourceDocumentDraft:
        n = item.payload
        raw_deadline = first_text(n.get("deadline-receipt-tender-date-lot"))
        deadline = parse_dt(raw_deadline)
        kind = _ted_kind(first_text(n.get("notice-type")))
        pub = parse_dt(first_text(n.get("publication-date")))
        links = n.get("links") or {}
        url = ted_english_url(first_text(links.get("html") if isinstance(links, dict) else None)) or f"https://ted.europa.eu/en/notice/-/detail/{item.external_id}"
        status = derive_status(self.now(), kind=kind, deadline=deadline)
        title = first_text(n.get("notice-title"))
        rec = {"notice_id": item.external_id, "buyer_name": first_text(n.get("buyer-name")), "title": title,
               "procedure": first_text(n.get("procedure-type")), "service_codes": [str(c) for c in (n.get("classification-cpv") or [])],
               "country": first_text(n.get("buyer-country")), "published_at": pub, "deadline_at": deadline,
               "deadline_tz": tz_of(raw_deadline), "status": status, "official_url": url, "notice_kind": kind,
               "procedure_ref": first_text(n.get("procedure-identifier")), "change_of": first_text(n.get("change-notice-version-identifier"))}
        value = _number(first_text(n.get("estimated-value-proc")))
        currency = first_text(n.get("estimated-value-cur-proc"))
        if value is not None and value >= 100 and currency and re.fullmatch(r"[A-Z]{3}", currency):
            # read at intake, so the value filter and sort see TED notices before (or without) an AI summary; the summary's richer reading replaces it
            rec["detail"] = {"value": value, "currency": currency, "value_basis": "estimated"}
        vkey = sha(item.external_id, raw_deadline, first_text(n.get("notice-type")), title)
        return SourceDocumentDraft(item.external_id, vkey, url, title, pub, None, excerpt(title), raw_meta={"notice_type": first_text(n.get("notice-type"))},
                                   structured=rec, kind="procurement_notice")


def _number(text: str | None) -> float | None:
    try:
        return float(str(text).replace(",", ".")) if text not in (None, "") else None
    except ValueError:
        return None


def official_notice_url(release: dict, host: str) -> str | None:
    """Use the notice URL supplied by the authority in the OCDS release."""
    sections = [release.get("tender") or {}, *(release.get("awards") or []), *(release.get("contracts") or [])]
    for section in sections:
        for document in section.get("documents") or []:
            url = document.get("url") or ""
            if url.startswith(f"https://{host}/Notice/"):
                return url
    return None


class FindTenderConnector:
    """UK Find a Tender via OCDS release packages. Uses standard OCDS semantics (tag, tender.status, tenderPeriod)."""

    def __init__(self, client: httpx.AsyncClient, *, source_id: str = "procurement-uk-fts", stages: str = "tender,award",
                 now_fn=utcnow):
        self.client, self.source_id, self.stages, self.now = client, source_id, stages, now_fn
        self.page_pause = 1.5          # the live API answers 429 when pages are requested back to back
        self.sleep = asyncio.sleep     # replaced in tests

    async def _page(self, url: str, params: dict[str, Any] | None = None) -> Any:
        """One page. A 429 asking for a short wait is waited out and the page tried once more, so a run does not stop halfway."""
        return await request_json_patient(self.client, "GET", url, sleep=self.sleep, params=params)

    def describe(self) -> SourceDescriptor:
        return SourceDescriptor(self.source_id, "UK Find a Tender", "official_api", "S1", "1.0")

    async def health_check(self) -> HealthCheck:
        try:
            await request_json(self.client, "GET", FTS_URL, params={"limit": 1}, retries=0)
            return HealthCheck(True)
        except Exception as exc:  # noqa: BLE001
            return HealthCheck(False, str(exc), getattr(exc, "error_class", "transient_network"))

    async def fetch(self, cursor: str | None, limit: int) -> FetchBatch:
        requested = self.now()
        if cursor and cursor.startswith("http"):
            await self.sleep(self.page_pause)
            data = await self._page(cursor)
        else:
            # Checked against the live API: a comma-separated "stages" value silently returns no releases, and no updatedFrom pages through all history.
            # So: always a window (14 days on the first run), no stages filter, and relevance decided here.
            since = cursor.removeprefix("since:") if cursor else (requested - timedelta(days=14)).strftime("%Y-%m-%dT%H:%M:%S")
            params: dict[str, Any] = {"limit": min(limit, 100), "updatedFrom": since}
            if self.stages and "," not in self.stages:
                params["stages"] = self.stages
            data = await self._page(FTS_URL, params)
        if not isinstance(data, dict) or "releases" not in data:
            raise SchemaDrift("OCDS package has no 'releases'")
        items = [RawItem(external_id=r["ocid"], version=r.get("date"), payload=r) for r in data["releases"]
                 if r.get("ocid") and FTS_TAGS.intersection(r.get("tag") or []) and is_software_notice(r)]
        nxt = (data.get("links") or {}).get("next")
        # window cursor only advances once the whole window has been read
        return FetchBatch(items, nxt or f"since:{requested.strftime('%Y-%m-%dT%H:%M:%S')}", bool(nxt), requested, "ocds-1.1",
                          quota_usage={"requests": 1, "releases_seen": len(data["releases"]), "releases_kept": len(items)})

    async def fetch_by_id(self, external_id: str) -> RawItem | None:
        data = await request_json(self.client, "GET", f"{FTS_URL}/{external_id}")
        rels = data.get("releases", [])
        return RawItem(external_id, rels[-1].get("date"), rels[-1]) if rels else None

    def canonicalize(self, item: RawItem) -> SourceDocumentDraft:
        r = item.payload
        tender = r.get("tender") or {}
        tags = set(r.get("tag") or [])
        deadline_raw = (tender.get("tenderPeriod") or {}).get("endDate")
        deadline = parse_dt(deadline_raw)
        tstatus = tender.get("status")
        if "award" in tags or "contract" in tags:
            kind = "award"
        elif tstatus == "planned" or tags & {"planning", "planningUpdate"}:
            kind = "planning"
        else:
            kind = "contract_notice"
        status = derive_status(self.now(), kind=kind, deadline=deadline, amended="tenderUpdate" in tags,
                               cancelled=tstatus in {"cancelled", "withdrawn", "unsuccessful"})
        cpv = [it["classification"]["id"] for it in tender.get("items", []) if it.get("classification", {}).get("id")]
        url = official_notice_url(r, "www.find-tender.service.gov.uk") or f"{FTS_URL}/{r['ocid']}"
        rec = {"notice_id": r["ocid"], "buyer_name": (r.get("buyer") or {}).get("name"), "title": tender.get("title"),
               "scope": tender.get("description"), "procedure": tender.get("procurementMethod"), "service_codes": cpv,
               "country": "GB", "published_at": parse_dt(r.get("date")), "amended_at": parse_dt(r.get("date")) if "tenderUpdate" in tags else None,
               "deadline_at": deadline, "deadline_tz": tz_of(deadline_raw), "status": status, "official_url": url, "notice_kind": kind,
               "value_if_reported": ((tender.get("value") or {}).get("amount"))}
        vkey = sha(r["ocid"], r.get("date"), r.get("id"), deadline_raw, status)
        return SourceDocumentDraft(r["ocid"], vkey, url, tender.get("title"), parse_dt(r.get("date")), None, excerpt(tender.get("description")),
                                   raw_meta={"tags": sorted(tags)}, structured=rec, kind="procurement_notice")


CF_URL = "https://www.contractsfinder.service.gov.uk/Published/Notices/OCDS/Search"
_SOFTWARE_CPV = ("72", "48", "73")      # IT services, software packages, R&D/consulting
_SOFTWARE_WORDS = re.compile(r"\b(software|digital|cloud|platform|application|api|data|ai|machine learning|cyber|payments?|banking|engineering|"
                             r"development|devops|integration|modernis|migration|IT services?)\b", re.I)


def is_software_notice(release: dict) -> bool:
    """The Contracts Finder search has no CPV filter, so relevance is decided here: an IT/software CPV code, or software wording in the title."""
    tender = release.get("tender") or {}
    cpvs = [str((it.get("classification") or {}).get("id") or "") for it in tender.get("items", [])]
    cpvs += [str((a or {}).get("id") or "") for a in (tender.get("additionalClassifications") or [])]
    if any(c.startswith(_SOFTWARE_CPV) for c in cpvs):
        return True
    return bool(_SOFTWARE_WORDS.search(f"{tender.get('title') or ''}"))


class ContractsFinderConnector(FindTenderConnector):
    """UK Contracts Finder (OCDS search: publishedFrom, publishedTo, stages, limit, cursor). Same release shape as Find a Tender; filtered to software work."""

    def __init__(self, client: httpx.AsyncClient, *, source_id: str = "procurement-uk-contracts-finder", stages: str = "tender,award", now_fn=utcnow):
        super().__init__(client, source_id=source_id, stages=stages, now_fn=now_fn)

    def describe(self) -> SourceDescriptor:
        return SourceDescriptor(self.source_id, "UK Contracts Finder", "official_api", "S1", "1.0")

    async def health_check(self) -> HealthCheck:
        try:
            await request_json(self.client, "GET", CF_URL, params={"limit": 1, "stages": "tender"}, retries=0)
            return HealthCheck(True)
        except Exception as exc:  # noqa: BLE001
            return HealthCheck(False, str(exc), getattr(exc, "error_class", "transient_network"))

    async def fetch(self, cursor: str | None, limit: int) -> FetchBatch:
        requested = self.now()
        if cursor and cursor.startswith("http"):
            await self.sleep(self.page_pause)          # like Find a Tender, back-to-back pages are answered with 429
            data = await self._page(cursor)
        else:
            since = cursor.removeprefix("since:") if cursor else (requested - timedelta(days=14)).strftime("%Y-%m-%dT%H:%M:%S")
            data = await self._page(CF_URL, {"limit": min(limit, 100), "stages": self.stages, "publishedFrom": since,
                                             "publishedTo": requested.strftime("%Y-%m-%dT%H:%M:%S")})
        if not isinstance(data, dict) or "releases" not in data:
            raise SchemaDrift("OCDS package has no 'releases'")
        items = [RawItem(external_id=r["ocid"], version=r.get("date"), payload=r) for r in data["releases"] if r.get("ocid") and is_software_notice(r)]
        nxt = (data.get("links") or {}).get("next")
        return FetchBatch(items, nxt or f"since:{requested.strftime('%Y-%m-%dT%H:%M:%S')}", bool(nxt), requested, "ocds-1.1", quota_usage={"requests": 1})

    def canonicalize(self, item: RawItem) -> SourceDocumentDraft:
        d = super().canonicalize(item)
        url = official_notice_url(item.payload, "www.contractsfinder.service.gov.uk")
        if d.structured:
            d.structured["official_url"] = url
        d.canonical_url = url
        return d


# /notice, not /Board/Search: from 1 Dec 2026 the production worker got "403 forbidden" from /Board/Search on every run while /notice on the
# same host kept answering it (the competitor award check reads it daily). Checked against the live service on 18 Dec 2026: /notice ignores
# PageNumber (every page is the first), needs PublicationDateTo (compared by date, so the whole end day is included), returns notices oldest
# first, and honours PublicationDateFrom to the second. So a window is read by time: ask again from the last notice's publication time.
BZP_URL = "https://ezamowienia.gov.pl/mo-board/api/v1/notice"
BZP_PAGE = 100                   # notices per request; each carries its full HTML body (about 35 KB), which is dropped on arrival
BZP_REQUESTS_PER_RUN = 30
BZP_PAUSE_S = 0.5                # between requests: a public service, read politely
BZP_RUN_SECONDS = 150            # one run reads for at most this long (the job lease is 300 s); the cursor resumes the window at the next run
BZP_KINDS = ("ContractNotice", "TenderResultNotice")
_BZP_CODE = re.compile(r"\b(\d{8})-\d\b")
_BZP_WORDS = re.compile(r"(oprogramowani|system\w* informatyczn|informatyk|aplikacj|licencj|wdro[zż]eni\w* system|rozw[oó]j system|chmur|cyberbezpiecz|"
                        r"integracj\w* system|hosting|us[lł]ug\w* it\b|portal|platform\w* (cyfrow|internet|e-))", re.I)


def bzp_codes(raw: str | None) -> list[str]:
    return _BZP_CODE.findall(raw or "")


def is_bzp_software(n: dict) -> bool:
    """INTAKE filter, deliberately broad so nothing IT-shaped is missed: any IT services or software code (not servers), or wording about building
    or implementing software. Licence renewals are dropped. Whether a kept notice is work for us is decided later by services_relevant, which
    sets the flag the feed and Today use, so a stricter rule can be re-applied to everything already collected."""
    from ..events.classify import _LICENCE_ONLY, _WORK
    codes = bzp_codes(n.get("cpvCode"))
    text = n.get("orderObject") or ""
    work = bool(_WORK.search(text))
    if _LICENCE_ONLY.search(text) and not work:
        return False
    return work or any(c.startswith(("72", "48")) and not c.startswith("4882") for c in codes)


class PolishBzpConnector:
    """Polish Biuletyn Zamówień Publicznych via the open e-Zamówienia notice API. Public, no key. Contract notices and tender results.
    A window (from the start of the previous run to now) is read kind by kind, oldest first, BZP_PAGE notices a request, each request starting
    at the publication time of the last notice of the one before (the API has no working page number)."""

    def __init__(self, client: httpx.AsyncClient, *, source_id: str = "procurement-ezamowienia", now_fn=utcnow, backfill_days: int = 3, sleep=None,
                 clock=None):
        self.client, self.source_id, self.now, self.backfill = client, source_id, now_fn, backfill_days
        self.sleep = sleep or asyncio.sleep
        self.clock = clock or time.monotonic
        self._run_started: float | None = None          # the pipeline calls fetch repeatedly in one run; the time limit spans all of them

    def describe(self) -> SourceDescriptor:
        return SourceDescriptor(self.source_id, "e-Zamówienia (BZP)", "official_api", "S1", "v1")

    def _params(self, kind: str, since: str, now: datetime) -> dict[str, Any]:
        return {"NoticeType": kind, "PublicationDateFrom": since, "PublicationDateTo": (now + timedelta(days=1)).strftime("%Y-%m-%dT00:00:00"),
                "PageSize": BZP_PAGE}

    async def health_check(self) -> HealthCheck:
        try:
            now = self.now()
            data = await request_json(self.client, "GET", BZP_URL, params={**self._params("ContractNotice", (now - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ"), now),
                                                                            "PageSize": 1}, retries=0)
            if not isinstance(data, list):
                raise SchemaDrift("BZP notice search did not return a list")
            return HealthCheck(True)
        except Exception as exc:  # noqa: BLE001
            return HealthCheck(False, str(exc), getattr(exc, "error_class", "transient_network"))

    async def fetch(self, cursor: str | None, limit: int) -> FetchBatch:
        """Cursor 'from=<window start>;kind=<ContractNotice|TenderResultNotice>;at=<publication time to resume from>'. The older form with
        ';page=<n>' (the /Board/Search reader) resumes at its window start. A finished window starts the next one at the time this one began."""
        started = self.now()
        st = dict(p.split("=", 1) for p in (cursor or "").split(";") if "=" in p)
        window = st.get("from") or (started - timedelta(days=self.backfill)).strftime("%Y-%m-%dT%H:%M:%SZ")
        kind = st.get("kind") if st.get("kind") in BZP_KINDS and "page" not in st else BZP_KINDS[0]   # an old /Board/Search cursor re-reads its whole window
        at = st.get("at") or window
        items: list[RawItem] = []
        seen: set[str] = set()
        done_window = False
        requests = 0
        if self._run_started is None:
            self._run_started = self.clock()
        out_of_time = False
        for _ in range(BZP_REQUESTS_PER_RUN):
            if self.clock() - self._run_started >= BZP_RUN_SECONDS:
                out_of_time = True                  # stop this run here; the cursor below resumes the window at the next one
                break
            if requests:
                await self.sleep(BZP_PAUSE_S)
            requests += 1
            data = await request_json(self.client, "GET", BZP_URL, params=self._params(kind, at, started))
            if not isinstance(data, list):
                raise SchemaDrift("BZP notice search did not return a list")
            if data and "noticeNumber" not in data[0]:
                raise SchemaDrift("BZP notice has no noticeNumber")
            for n in data:
                num = n.get("noticeNumber")
                if not num or num in seen:          # the notice at the boundary time comes back at the top of the next request
                    continue
                seen.add(num)
                if is_bzp_software(n):
                    items.append(RawItem(external_id=str(num), version=str(n.get("publicationDate")), payload={k: v for k, v in n.items() if k != "htmlBody"}))
            if len(data) < BZP_PAGE:                    # the rest of this kind's window fitted: next kind, or the window is done
                if kind == BZP_KINDS[0]:
                    kind, at = BZP_KINDS[1], window
                    continue
                done_window = True
                break
            last = str(data[-1].get("publicationDate") or "")
            if not last or not parse_dt(last) or parse_dt(last) <= parse_dt(at):
                raise SchemaDrift(f"BZP notices did not move past {at}: more than {BZP_PAGE} notices published at one instant, or the order changed")
            at = last
        if done_window:
            nxt = f"from={started.strftime('%Y-%m-%dT%H:%M:%SZ')};kind={BZP_KINDS[0]};at={started.strftime('%Y-%m-%dT%H:%M:%SZ')}"
        else:
            nxt = f"from={window};kind={kind};at={at}"
        return FetchBatch(items, nxt, not (done_window or out_of_time), started, "v1", quota_usage={"requests": requests})

    def canonicalize(self, item: RawItem) -> SourceDocumentDraft:
        n = item.payload
        deadline_raw = n.get("submittingOffersDate")
        deadline = parse_dt(deadline_raw)
        result = (n.get("procedureResult") or "").lower()
        is_result = n.get("noticeType") == "TenderResultNotice"
        kind = "award" if is_result and result == "zawarcieumowy" else "contract_notice"
        cancelled = is_result and result != "zawarcieumowy"          # annulled or no contract concluded: never shown as open or awarded
        status = derive_status(self.now(), kind=kind, deadline=deadline, cancelled=cancelled)
        pub = parse_dt(n.get("publicationDate"))
        num = str(n["noticeNumber"])
        url = "https://ezamowienia.gov.pl/mo-client-board/bzp/notice-details/id/" + quote(num, safe="")
        title = (n.get("orderObject") or "").strip("„”\" ") or None
        rec = {"notice_id": num, "buyer_name": n.get("organizationName"), "title": title, "procedure": n.get("tenderType"), "service_codes": bzp_codes(n.get("cpvCode")),
               "country": n.get("organizationCountry") or "PL", "published_at": pub, "deadline_at": deadline, "deadline_tz": tz_of(deadline_raw), "status": status,
               "official_url": url, "notice_kind": kind, "below_eu_threshold": n.get("isTenderAmountBelowEU"), "order_type": n.get("orderType"),
               "awarded_to": [c.get("contractorName") for c in (n.get("contractors") or []) if c.get("contractorName")] if kind == "award" else []}
        # kept with the notice (source_detail): before 18 Dec 2026 these were read and then dropped by the store
        rec["detail"] = {k: v for k, v in (("below_eu_threshold", rec["below_eu_threshold"]), ("order_type", rec["order_type"]),
                                           ("awarded_to", rec["awarded_to"] or None),
                                           ("awarded_to_ids", [c.get("contractorNationalId") for c in (n.get("contractors") or []) if c.get("contractorNationalId")]
                                            if kind == "award" else None)) if v not in (None, [])}
        vkey = sha(num, str(n.get("publicationDate")), deadline_raw, status)
        return SourceDocumentDraft(num, vkey, url, title, pub, None, excerpt(title), raw_meta={"notice_type": n.get("noticeType")}, structured=rec, kind="procurement_notice")
