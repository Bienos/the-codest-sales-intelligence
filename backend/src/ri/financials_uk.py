"""UK annual accounts from Companies House (CI v3 Phase 4): the official filing history and document APIs, read deterministically.

Access: the Companies House public data API (filing history) and document API with ``COMPANIES_HOUSE_API_KEY`` (free registration). Without
a key nothing is read; the filings show as waiting for the key. Only accounts filed electronically in inline XBRL (``application/xhtml+xml``)
can be read; a PDF or paper filing is recorded as not readable here, never guessed.

Reading: the tagged facts (``ix:nonFraction``) whose context has no dimensions (the figures for the reporting company as a whole), with the
tag's scale and sign. A figure is taken for the period the accounts are made up to and for the period before it; two different values for
one figure are a conflict, and that figure is left out. Many small companies file accounts without a profit and loss account: their revenue
and profit stay unknown.
"""
from __future__ import annotations

import base64
import hashlib
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlparse

API = "https://api.company-information.service.gov.uk"
DOC_HOSTS = ("document-api.company-information.service.gov.uk", "frontend-doc-api.company-information.service.gov.uk")
CONTENT_HOSTS = (".amazonaws.com", ".company-information.service.gov.uk")      # the document service answers with a short-lived link there
MAX_AMOUNT = Decimal(10) ** 18        # in currency units; competitor_financials.amount is numeric(24,2)
MAX_DOC = 15 * 1024 * 1024
XHTML = "application/xhtml+xml"
PAGE = "https://find-and-update.company-information.service.gov.uk/company/{n}/filing-history"

# FRC (UK GAAP) and IFRS concept names -> metric. Cash is cash at bank and in hand, the same line the Polish statements print; IFRS "cash and
# cash equivalents" is a wider figure and is not mixed in. FRS 102 balance sheets print no total assets or total liabilities.
CONCEPTS = {"TurnoverRevenue": "revenue", "Revenue": "revenue", "TurnoverGrossOperatingRevenue": "revenue",
            "OperatingProfitLoss": "operating_profit", "ProfitLossFromOperatingActivities": "operating_profit",
            "ProfitLoss": "net_profit", "ProfitLossForPeriod": "net_profit",
            "Assets": "total_assets", "Liabilities": "liabilities",
            "Equity": "equity", "ShareholderFunds": "equity",
            "CashBankOnHand": "cash", "CashBankInHand": "cash",
            "AverageNumberEmployeesDuringPeriod": "employees_avg"}
STOCK = {"total_assets", "liabilities", "equity", "cash"}       # balance sheet figures: at a date, not over a period


class AccountsError(ValueError):
    pass


@dataclass
class Accounts:
    period_start: date | None
    period_end: date
    scope: str
    standard: str
    currency: str
    sha256: str
    size: int
    figures: list[dict[str, Any]] = field(default_factory=list)
    checks: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class _Reader(HTMLParser):
    """Collects contexts, units and numeric facts from an inline XBRL (XHTML) document. html.parser never expands entities or loads a DTD."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.contexts: dict[str, dict[str, Any]] = {}
        self.units: dict[str, str] = {}
        self.facts: list[dict[str, Any]] = []
        self._ctx: dict[str, Any] | None = None
        self._unit: str | None = None
        self._field: str | None = None
        self._text: list[str] = []
        self._fact: dict[str, Any] | None = None
        self._depth = 0
        self.ifrs = False

    @staticmethod
    def _l(tag: str) -> str:
        return tag.rsplit(":", 1)[-1]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: v or "" for k, v in attrs}
        name = self._l(tag)
        if name == "context":
            self._ctx = {"id": a.get("id", ""), "dims": False, "start": None, "end": None, "instant": None}
        elif self._ctx is not None and name in ("explicitmember", "typedmember"):
            self._ctx["dims"] = True
        elif self._ctx is not None and name in ("startdate", "enddate", "instant"):
            self._field, self._text = name, []
        elif name == "unit":
            self._unit = a.get("id", "")
        elif self._unit is not None and name == "measure":
            self._field, self._text = "measure", []
        elif tag.endswith("nonfraction") and tag.startswith("ix"):
            if self._fact is not None:
                self._depth += 1            # a nested tag repeats the same figure; its text belongs to the outer one
                return
            if a.get("xsi:nil", "").lower() == "true":
                return
            self._fact = {"name": a.get("name", ""), "context": a.get("contextref", ""), "unit": a.get("unitref", ""), "scale": a.get("scale", "0"),
                          "sign": a.get("sign", ""), "format": a.get("format", "")}
            self.ifrs = self.ifrs or a.get("name", "").startswith("ifrs")
            self._text = []

    def handle_endtag(self, tag: str) -> None:
        name = self._l(tag)
        if self._field and name == self._field:
            val = "".join(self._text).strip()
            if self._field == "measure" and self._unit is not None:
                self.units[self._unit] = val
            elif self._ctx is not None:
                self._ctx[{"startdate": "start", "enddate": "end", "instant": "instant"}[self._field]] = val[:10]
            self._field = None
        elif name == "context" and self._ctx is not None:
            self.contexts[self._ctx["id"]] = self._ctx
            self._ctx = None
        elif name == "unit":
            self._unit = None
        elif tag.endswith("nonfraction") and tag.startswith("ix") and self._fact is not None:
            if self._depth:
                self._depth -= 1
                return
            self._fact["text"] = "".join(self._text).strip()
            self.facts.append(self._fact)
            self._fact = None

    def handle_data(self, data: str) -> None:
        if self._field or self._fact is not None:
            self._text.append(data)


def _number(f: dict[str, Any]) -> Decimal | None:
    text = f["text"].replace(" ", " ").strip()
    fmt = f["format"].lower()
    if re.search(r"zerodash|fixed-?zero|nocontent|fixedzero", fmt) or text in ("-", "–", "—"):
        v = Decimal(0)
    else:
        t = text.strip("()")
        if fmt.rsplit(":", 1)[-1].replace("-", "") in ("numcommadecimal", "numdotcomma", "numspacecomma"):      # 1.234,56
            t = t.replace(".", "").replace(" ", "").replace(",", ".")
        else:                                                                                                  # 1,234.56
            t = t.replace(",", "").replace(" ", "")
        try:
            v = Decimal(t)
        except InvalidOperation:
            return None
    try:
        scale = int(f["scale"] or 0)
    except ValueError:
        return None
    if not v.is_finite() or not -6 <= scale <= 9:                             # iXBRL uses 0, 3, 6 (and -2 for percentages)
        return None
    try:
        v = v.scaleb(scale).quantize(Decimal("0.01"))                          # plain notation, the precision the table keeps
    except ArithmeticError:                     # decimal's Overflow and InvalidOperation: an absurd exponent
        return None
    if abs(v) >= MAX_AMOUNT:                    # beyond any company's accounts (and the table): a broken document, not a figure
        return None
    return -v if f["sign"] == "-" else v


def _date(s: str | None) -> date | None:
    try:
        return date.fromisoformat((s or "")[:10])
    except ValueError:
        return None


def parse(doc: bytes, *, made_up_to: date | None, description: str = "") -> Accounts:
    """Read one inline XBRL accounts document. ``made_up_to``: the date the filing history gives; the document's latest period otherwise."""
    if len(doc) > MAX_DOC:
        raise AccountsError("the accounts document is too large to read")
    r = _Reader()
    try:
        r.feed(doc.decode("utf-8", errors="replace"))
        r.close()
    except Exception as exc:  # noqa: BLE001 - html.parser is lenient; anything it still refuses is an unreadable document
        raise AccountsError(f"the accounts document could not be read ({type(exc).__name__})") from exc
    if not r.facts:
        raise AccountsError("no tagged figures in the accounts document")
    plain = {k: c for k, c in r.contexts.items() if not c["dims"]}
    ends = sorted({d for c in plain.values() for d in (_date(c["end"]), _date(c["instant"])) if d}, reverse=True)
    end = made_up_to or (ends[0] if ends else None)
    if end is None:
        raise AccountsError("the accounts do not say which period they cover")
    prior_end = next((d for d in ends if d < end), None)
    def usual_start(at: date | None) -> date | None:
        got = [_date(c["start"]) for c in plain.values() if at and _date(c["end"]) == at and _date(c["start"])]
        return max(set(got), key=got.count) if got else None
    start, prior_start = usual_start(end), usual_start(prior_end)
    group = "group" in description.lower()
    cur = {r.units.get(f["unit"], "") for f in r.facts if CONCEPTS.get(f["name"].rsplit(":", 1)[-1]) not in (None, "employees_avg")}
    currencies = {u.split(":")[-1].upper() for u in cur if u.lower().startswith("iso4217:")}
    if len(currencies) > 1:
        raise AccountsError(f"the accounts tag figures in more than one currency ({', '.join(sorted(currencies))})")
    acc = Accounts(period_start=start, period_end=end, scope="consolidated" if group else "standalone",
                   standard="IFRS (as tagged)" if r.ifrs else "UK GAAP (FRC taxonomy, as tagged)", currency=(currencies or {"GBP"}).pop(),
                   sha256=hashlib.sha256(doc).hexdigest(), size=len(doc))
    if group:
        acc.warnings.append("group accounts: figures without dimensions are read as the group's; a person confirms before they are compared")
    seen: dict[tuple[str, str], tuple[Decimal, dict[str, Any]]] = {}
    conflict: set[tuple[str, str]] = set()
    net_assets: dict[str, Decimal] = {}
    for f in r.facts:
        local = f["name"].rsplit(":", 1)[-1]
        ctx = plain.get(f["context"])
        if ctx is None:
            continue
        metric = CONCEPTS.get(local)
        at = _date(ctx["instant"]) or _date(ctx["end"])
        col = "current" if at == end else "prior" if prior_end and at == prior_end else None
        if col is None:
            continue
        v = _number(f)
        if local == "NetAssetsLiabilities" and v is not None:
            net_assets[col] = v
        if metric is None:
            continue
        if v is None:
            acc.warnings.append(f"{f['name']} ({col}) is not a number as printed: {f['text'][:30]!r}")
            continue
        if (metric in STOCK) != bool(ctx["instant"]) and metric != "employees_avg":
            continue                                   # a flow tagged at a date, or a stock over a period: not the figure itself
        k = (metric, col)
        if k in seen and seen[k][0] != v:
            conflict.add(k)
        seen.setdefault(k, (v, {**f, "ctx": ctx}))
    for (metric, col), (v, f) in seen.items():
        if (metric, col) in conflict:
            acc.warnings.append(f"{metric} ({col}): different values are tagged; left out")
            continue
        acc.figures.append({"metric": metric, "col": col, "periodStart": None if metric in STOCK else start if col == "current" else prior_start,
                            "periodEnd": end if col == "current" else prior_end, "value": v, "amount": v,
                            "unit": "people" if metric == "employees_avg" else acc.currency, "derived": False,
                            "ref": f"{f['name']} (context {f['context']})"[:300], "excerpt": f"{f['text'][:60]} (scale {f['scale'] or 0}{', negative' if f['sign'] == '-' else ''})"})
    for col in ("current", "prior"):
        eq = seen.get(("equity", col))
        if eq and col in net_assets and ("equity", col) not in conflict:
            acc.checks.append({"check": f"equity = net assets ({col})", "ok": eq[0] == net_assets[col], "left": str(eq[0]), "right": str(net_assets[col])})
    return acc


# ------------------------------------------------------------------ the Companies House APIs (called only with a key)
def _auth(key: str) -> dict[str, str]:
    return {"Authorization": "Basic " + base64.b64encode(f"{key}:".encode()).decode()}


def accounts_filings(http: Any, key: str, number: str, *, limit: int = 25) -> list[dict[str, Any]]:
    """The company's accounts filings, newest first: transaction id, filed date, made-up date, description, document metadata link."""
    r = http.get(f"{API}/company/{number}/filing-history", params={"category": "accounts", "items_per_page": limit}, headers=_auth(key))
    r.raise_for_status()
    out = []
    for it in (r.json() or {}).get("items") or []:
        meta = ((it.get("links") or {}).get("document_metadata") or "").strip()
        out.append({"id": str(it.get("transaction_id") or ""), "filed": _date(it.get("date")), "description": str(it.get("description") or ""),
                    "madeUpTo": _date((it.get("description_values") or {}).get("made_up_date")), "meta": meta, "type": it.get("type")})
    return [x for x in out if x["id"]]


def document(http: Any, key: str, meta_url: str) -> bytes | None:
    """The inline XBRL accounts behind a filing, or None when the filing has no XHTML version (a PDF or paper filing)."""
    u = urlparse(meta_url)
    if u.scheme != "https" or u.hostname not in DOC_HOSTS:
        raise AccountsError(f"unexpected document address {u.hostname!r}")
    r = http.get(meta_url, headers=_auth(key))
    r.raise_for_status()
    if XHTML not in ((r.json() or {}).get("resources") or {}):
        return None
    r = http.get(meta_url.rstrip("/") + "/content", headers={**_auth(key), "Accept": XHTML}, follow_redirects=False)
    if r.status_code in (301, 302, 303, 307, 308):
        loc = urlparse(r.headers.get("location", ""))
        if loc.scheme != "https" or not (loc.hostname or "").endswith(CONTENT_HOSTS):
            raise AccountsError(f"the document service pointed to an unexpected address {loc.hostname!r}")
        return _capped(http, loc.geturl(), {"Accept": XHTML})          # a signed link: the key is not sent there
    r.raise_for_status()
    if len(r.content) > MAX_DOC:
        raise AccountsError("the accounts document is too large to read")
    return r.content


def _capped(http: Any, url: str, headers: dict[str, str]) -> bytes:
    """GET a document, stopping at MAX_DOC bytes."""
    with http.stream("GET", url, headers=headers, follow_redirects=False) as r:
        r.raise_for_status()
        buf = bytearray()
        for chunk in r.iter_bytes():
            buf += chunk
            if len(buf) > MAX_DOC:
                raise AccountsError("the accounts document is too large to read")
    return bytes(buf)
