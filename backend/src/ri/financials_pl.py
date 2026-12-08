"""Polish e-sprawozdanie (structured annual financial statement) reader: CI v3 Phase 4.

A person downloads the statement a company filed with the register (the official RDF viewer, rdf-przegladarka.ms.gov.pl, which refuses
automated reading) and uploads it here. This module reads it deterministically. It never guesses a number:

- Layouts follow the Ministry of Finance schemas (StrukturyDanychSprFin v1-0, annexes 1, 4 and 5 to the Accounting Act, and the consolidated
  structure): JednostkaInna, JednostkaMala, JednostkaMikro, SkonsolidowanaJednostkaInna, each in złoty or in thousands of złoty. The
  layout of a section comes from its element name (a small company may file the full balance sheet, ``BilansJednostkaInna``), not from
  the root element.
- Every amount keeps the column it came from: ``KwotaA`` (this year), ``KwotaB`` (the previous year) and ``KwotaB1`` (the previous year as
  restated in this statement), the unit the statement uses, and the line it was read from.
- A line the statement leaves out is not zero, except where a formula needs it: the schema lets a company omit a line that does not occur.
  A figure computed from printed lines is marked ``derived`` with its formula.
- The statement's own sums are checked (total assets equal total equity and liabilities, the profit cascade). A failed check sends the
  statement to review: its figures are kept but not used for comparisons until a person accepts them.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import io
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any
from xml.etree.ElementTree import Element

from defusedxml import ElementTree as SafeET

MAX_BYTES = 20 * 1024 * 1024          # one uploaded file
MAX_ZIP_MEMBERS = 20
MAX_ZIP_TOTAL = 60 * 1024 * 1024      # bytes read out of one upload, nested archives and signed wrappers included
MAX_AMOUNT = Decimal(10) ** 15        # no statement line is this large; anything beyond is a broken or hostile file (and would not fit the table)

ROOTS = {"JednostkaInna": "inna", "JednostkaInnaWTys": "inna", "JednostkaMala": "mala", "JednostkaMalaWTys": "mala",
         "JednostkaMikro": "mikro", "JednostkaMikroWTys": "mikro", "SkonsolidowanaJednostkaInna": "skons", "SkonsolidowanaJednostkaInnaWTys": "skons"}
# a section's element name -> its layout; the plain names take the layout of the root
SECTIONS = {"Bilans": None, "BilansJednostkaInna": "inna", "BilansJednostkaMala": "mala", "BilansJednostkaMikro": "mikro",
            "RZiS": None, "RZiSJednostkaInna": "inna", "RZiSJednostkaMala": "mala", "RZiSJednostkaMikro": "mikro"}
LAYOUT_LABEL = {"inna": "full (annex 1)", "mala": "small entity (annex 5)", "mikro": "micro entity (annex 4)", "skons": "consolidated (group)"}
COLUMNS = {"current": "KwotaA", "prior": "KwotaB", "prior_restated": "KwotaB1"}

# Balance sheet lines, by layout. Cash is the narrow line (cash in hand and at bank) every layout but micro prints.
BALANCE = {
    "inna": {"total_assets": "Aktywa", "equity": "Pasywa_A", "liabilities": "Pasywa_B", "cash": "Aktywa_B_III_1_C_1"},
    "mala": {"total_assets": "Aktywa", "equity": "Pasywa_A", "liabilities": "Pasywa_B", "cash": "Aktywa_B_III_A_1"},
    "mikro": {"total_assets": "Aktywa", "equity": "Pasywa_A", "liabilities": "Pasywa_B"},
    "skons": {"total_assets": "Aktywa", "equity": "Pasywa_A", "liabilities": "Pasywa_D", "cash": "Aktywa_B_III_1_D_1"},
}
LIABILITY_PARTS = {"inna": ("Pasywa_A", "Pasywa_B"), "mala": ("Pasywa_A", "Pasywa_B"), "mikro": ("Pasywa_A", "Pasywa_B"),
                   "skons": ("Pasywa_A", "Pasywa_B", "Pasywa_C", "Pasywa_D")}

# Profit and loss, by (layout, variant). A line is a top-level letter of the statement; a formula is (sign, line) terms.
# revenue = net sales of products, goods and materials. The comparative variant's line A also holds the change in products and own work
# capitalised, so net sales there are A less those lines. revenue_total = line A as printed, whatever it holds.
Term = tuple[int, str]
PL: dict[tuple[str, str], dict[str, Any]] = {
    ("inna", "RZiSPor"): {"revenue": [(1, "A"), (-1, "A_II"), (-1, "A_III")], "operating_profit": "F", "net_profit": "L",
                          "checks": [("C", [(1, "A"), (-1, "B")]), ("F", [(1, "C"), (1, "D"), (-1, "E")]), ("I", [(1, "F"), (1, "G"), (-1, "H")]),
                                     ("L", [(1, "I"), (-1, "J"), (-1, "K")])],
                          "parts": ("A_I", "A_IV")},
    ("inna", "RZiSKalk"): {"revenue": "A", "operating_profit": "I", "net_profit": "O",
                           "checks": [("C", [(1, "A"), (-1, "B")]), ("F", [(1, "C"), (-1, "D"), (-1, "E")]), ("I", [(1, "F"), (1, "G"), (-1, "H")]),
                                      ("L", [(1, "I"), (1, "J"), (-1, "K")]), ("O", [(1, "L"), (-1, "M"), (-1, "N")])]},
    ("mala", "RZiSPor"): {"revenue": [(1, "A"), (-1, "A_II"), (-1, "A_III")], "operating_profit": [(1, "C"), (1, "D"), (-1, "E")], "net_profit": "J",
                          "checks": [("C", [(1, "A"), (-1, "B")]), ("H", [(1, "C"), (1, "D"), (-1, "E"), (1, "F"), (-1, "G")]), ("J", [(1, "H"), (-1, "I")])],
                          "parts": ("A_I",)},
    ("mala", "RZiSKalk"): {"revenue": "A", "operating_profit": [(1, "E"), (1, "F"), (-1, "G")], "net_profit": "L",
                           "checks": [("E", [(1, "A"), (-1, "B"), (-1, "C"), (-1, "D")]), ("J", [(1, "E"), (1, "F"), (-1, "G"), (1, "H"), (-1, "I")]),
                                      ("L", [(1, "J"), (-1, "K")])]},
    ("mikro", ""): {"revenue": None, "operating_profit": None, "net_profit": ("F", "G"),
                    "checks": [("F", [(1, "A"), (-1, "B"), (1, "C"), (-1, "D"), (-1, "E")])]},
    ("skons", "RZiSPor"): {"revenue": [(1, "A"), (-1, "A_II"), (-1, "A_III")], "operating_profit": "F", "net_profit": "S",
                           "checks": [("C", [(1, "A"), (-1, "B")]), ("F", [(1, "C"), (1, "D"), (-1, "E")])], "parts": ("A_I", "A_IV")},
    ("skons", "RZiSKalk"): {"revenue": "A", "operating_profit": "I", "net_profit": "W",
                            "checks": [("C", [(1, "A"), (-1, "B")]), ("F", [(1, "C"), (-1, "D"), (-1, "E")]), ("I", [(1, "F"), (1, "G"), (-1, "H")])]},
}
METRICS = ("revenue", "revenue_total", "operating_profit", "net_profit", "total_assets", "equity", "liabilities", "cash")


class StatementError(ValueError):
    """The upload is not a statement this reader can read; the message says why, in words a person can act on."""


@dataclass
class Statement:
    layout: str                      # inna | mala | mikro | skons (the root's)
    root: str
    scope: str                       # standalone | consolidated
    unit_scale: int                  # 1 (złoty) or 1000 (thousands of złoty)
    period_start: date
    period_end: date
    prepared_on: date | None
    krs: str | None
    nip: str | None
    name: str | None
    sha256: str
    size: int
    bs_layout: str | None
    pl_layout: str | None
    pl_variant: str | None
    figures: list[dict[str, Any]] = field(default_factory=list)
    checks: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def full_year(self) -> bool:
        return is_full_year(self.period_start, self.period_end)

    @property
    def ok(self) -> bool:
        return all(c["ok"] for c in self.checks)


def is_full_year(start: date | None, end: date | None) -> bool:
    """Twelve months to the day (any fiscal year end): the period ends the day before the same date a year after it starts."""
    if not start or not end:
        return False
    try:
        nxt = start.replace(year=start.year + 1)
    except ValueError:                                   # 29 February
        nxt = start.replace(year=start.year + 1, day=28) + timedelta(days=1)
    return end == nxt - timedelta(days=1)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _child(e: Element | None, name: str) -> Element | None:
    if e is None:
        return None
    for c in e:
        if _local(c.tag) == name:
            return c
    return None


def _find(e: Element | None, name: str) -> Element | None:
    """First descendant with this local name (line names are unique within one statement section)."""
    if e is None:
        return None
    for c in e.iter():
        if c is not e and _local(c.tag) == name:
            return c
    return None


def _date(s: str | None) -> date | None:
    try:
        return date.fromisoformat((s or "").strip()[:10])
    except ValueError:
        return None


def _amount(line: Element | None, column: str) -> tuple[Decimal | None, str | None]:
    """(value, printed text) of one column of a line; (None, None) when the line or the column is not in the statement."""
    k = _child(line, COLUMNS[column])
    if k is None or k.text is None:
        return None, None
    raw = k.text.strip()
    try:
        v: Decimal | None = Decimal(raw.replace(" ", "").replace(" ", ""))
    except InvalidOperation:
        v = None
    if v is None or not v.is_finite() or abs(v) >= MAX_AMOUNT:
        raise StatementError(f"{_local(line.tag) if line is not None else '?'} {COLUMNS[column]} is not a usable number: {raw[:40]!r}")
    return v, raw


# ------------------------------------------------------------------ the upload: plain XML, a signed file (XAdES) or a ZIP of either
def _parse_xml(data: bytes) -> Element:
    try:
        return SafeET.fromstring(data, forbid_dtd=True)
    except Exception as exc:  # noqa: BLE001 - defusedxml raises several kinds; all mean "not a readable statement"
        raise StatementError(f"not a readable XML document ({type(exc).__name__})") from exc


def _take(budget: dict[str, int], size: int) -> None:
    """Count one unpacked file against the whole upload's allowance (files and bytes), however deeply it was nested."""
    budget["files"] -= 1
    budget["bytes"] -= size
    if budget["files"] < 0:
        raise StatementError(f"the upload holds more than {MAX_ZIP_MEMBERS} files: upload the statement itself")
    if budget["bytes"] < 0:
        raise StatementError("the upload unpacks to too much data to read")


def _statements_in(data: bytes, depth: int = 0, budget: dict[str, int] | None = None) -> list[bytes]:
    """The statement documents inside one upload: the file itself, or one embedded in a signed (XAdES) file or a ZIP archive. One
    allowance of files and bytes covers the whole upload, so archives inside archives cannot multiply it."""
    if budget is None:
        budget = {"files": MAX_ZIP_MEMBERS, "bytes": MAX_ZIP_TOTAL}
    if depth > 2:
        return []
    if data[:5] == b"%PDF-":
        raise StatementError("this is a PDF: only the structured statement (the XML file the company filed) can be read; record figures from a PDF by hand")
    if data[:4] == b"PK\x03\x04":
        out: list[bytes] = []
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                members = [m for m in z.infolist() if not m.is_dir()][:MAX_ZIP_MEMBERS + 1]
                if len(members) > MAX_ZIP_MEMBERS:
                    raise StatementError(f"the archive holds more than {MAX_ZIP_MEMBERS} files: upload the statement itself")
                for m in members:
                    if not re.search(r"\.(xml|xades|zip)$", m.filename, re.I):
                        continue
                    if m.file_size > MAX_BYTES or m.file_size > budget["bytes"]:
                        raise StatementError("a file in the archive is too large to read")
                    with z.open(m) as f:
                        body = f.read(min(MAX_BYTES, budget["bytes"]) + 1)
                    if len(body) > MAX_BYTES:
                        raise StatementError("a file in the archive is too large to read")
                    _take(budget, len(body))
                    out += _statements_in(body, depth + 1, budget)
        except zipfile.BadZipFile as exc:
            raise StatementError("the ZIP archive could not be opened") from exc
        return out
    root = _parse_xml(data)
    if _local(root.tag) in ROOTS:
        return [data]
    found: list[bytes] = []
    for e in root.iter():                       # an enveloping signature keeps the signed document in ds:Object, as base64 or inline
        if _local(e.tag) != "Object":
            continue
        for c in e:
            if _local(c.tag) in ROOTS:
                from xml.etree.ElementTree import tostring
                found.append(tostring(c, encoding="utf-8"))
        text = re.sub(r"\s+", "", e.text or "")
        if len(text) > 64:
            try:
                inner = base64.b64decode(text, validate=True)
            except (ValueError, binascii.Error):
                continue
            if len(inner) <= MAX_BYTES and inner.lstrip()[:1] == b"<":
                _take(budget, len(inner))
                found += _statements_in(inner, depth + 1, budget)
    return found


def read(data: bytes) -> Statement:
    """Read one uploaded statement. Raises StatementError with a plain reason when the file is not one."""
    if len(data) > MAX_BYTES:
        raise StatementError(f"the file is larger than {MAX_BYTES // (1024 * 1024)} MB")
    try:
        docs = _statements_in(data)
    except RecursionError as exc:
        raise StatementError("the document is nested too deeply to be a statement") from exc
    if not docs:
        raise StatementError("no structured financial statement (e-sprawozdanie XML) found in the file; a PDF or a scan cannot be read here")
    distinct = {hashlib.sha256(d).hexdigest(): d for d in docs}
    if len(distinct) > 1:
        raise StatementError(f"the file holds {len(distinct)} different statements: upload them one at a time")
    doc = next(iter(distinct.values()))
    return parse(doc)


def parse(doc: bytes) -> Statement:
    root = _parse_xml(doc)
    rname = _local(root.tag)
    if rname not in ROOTS:
        raise StatementError(f"{rname} is not a financial statement layout this reader knows")
    layout = ROOTS[rname]
    head = _child(root, "Naglowek")
    code = (_child(head, "KodSprawozdania").text or "") if _child(head, "KodSprawozdania") is not None else ""
    thousands = rname.endswith("WTys") or "WTysiacach" in code
    start, end = _date(getattr(_child(head, "OkresOd"), "text", None)), _date(getattr(_child(head, "OkresDo"), "text", None))
    if not start or not end or end < start:
        raise StatementError("the statement has no valid reporting period (Naglowek/OkresOd, OkresDo)")
    krs_el, nip_el, name_el = _find(root, "KRS"), _find(root, "NIP"), _find(root, "NazwaFirmy")
    st = Statement(layout=layout, root=rname, scope="consolidated" if layout == "skons" else "standalone", unit_scale=1000 if thousands else 1,
                   period_start=start, period_end=end, prepared_on=_date(getattr(_child(head, "DataSporzadzenia"), "text", None)),
                   krs=re.sub(r"\D", "", krs_el.text or "").zfill(10) if krs_el is not None and (krs_el.text or "").strip() else None,
                   nip=re.sub(r"\D", "", nip_el.text or "") or None if nip_el is not None else None,
                   name=(name_el.text or "").strip()[:300] or None if name_el is not None else None,
                   sha256=hashlib.sha256(doc).hexdigest(), size=len(doc), bs_layout=None, pl_layout=None, pl_variant=None)
    tol = Decimal(1) if thousands else Decimal(0)       # a statement in thousands may round each line on its own
    bs = pl = None
    for c in root:
        n = _local(c.tag)
        if n in SECTIONS and n.startswith("Bilans"):
            bs, st.bs_layout = c, SECTIONS[n] or layout
        elif n in SECTIONS and n.startswith("RZiS"):
            pl, st.pl_layout = c, SECTIONS[n] or layout
    if bs is None and pl is None:
        raise StatementError("the statement has neither a balance sheet nor a profit and loss account")
    if bs is not None:
        _balance(st, bs, tol)
    if pl is not None:
        _profit_and_loss(st, pl, tol)
    if not st.full_year:
        st.warnings.append(f"the period {start} to {end} is not twelve months: it is kept, but not compared with full years")
    return st


def _add(st: Statement, metric: str, column: str, value: Decimal, *, ref: str, excerpt: str | None, derived: bool = False) -> None:
    if column == "current":
        ps, pe = st.period_start, st.period_end
    else:
        ps, pe = None, st.period_start - timedelta(days=1)          # the previous year ends the day before this one starts; its start is not stated
    st.figures.append({"metric": metric, "col": column, "periodStart": ps, "periodEnd": pe, "value": value, "amount": value * st.unit_scale,
                       "ref": ref[:300], "excerpt": (excerpt or "")[:300] or None, "derived": derived})


def _balance(st: Statement, bs: Element, tol: Decimal) -> None:
    lay = st.bs_layout or st.layout
    lines = BALANCE[lay]
    sec = _local(bs.tag)
    for col in COLUMNS:
        for metric, name in lines.items():
            v, raw = _amount(_find(bs, name), col)
            if v is not None:
                _add(st, metric, col, v, ref=f"{sec}/{name}/{COLUMNS[col]}", excerpt=raw)
        a, _ = _amount(_find(bs, "Aktywa"), col)
        p, _ = _amount(_find(bs, "Pasywa"), col)
        if a is not None and p is not None:
            st.checks.append({"check": f"total assets = total equity and liabilities ({COLUMNS[col]})", "ok": abs(a - p) <= tol, "left": str(a), "right": str(p)})
        if p is not None:
            parts = [_amount(_find(bs, n), col)[0] for n in LIABILITY_PARTS[lay]]
            if parts[0] is not None:
                s = sum((x for x in parts if x is not None), Decimal(0))
                st.checks.append({"check": f"equity and liabilities = {' + '.join(LIABILITY_PARTS[lay])} ({COLUMNS[col]})", "ok": abs(p - s) <= tol * len(parts),
                                  "left": str(p), "right": str(s)})


def _line(sec: Element, name: str) -> Element | None:
    """A top-level letter is a direct child of the statement; a sub-line (A_I) sits under its letter."""
    return _child(sec, name) if "_" not in name else _find(sec, name)


def _formula(sec: Element, terms: list[Term], col: str) -> tuple[Decimal | None, bool]:
    """Sum of signed lines. The first term must be printed; a later one the statement leaves out does not occur (the schema lets a
    company omit it), so it counts as zero. Returns (value, used_more_than_the_first_line)."""
    first, _ = _amount(_line(sec, terms[0][1]), col)
    if first is None:
        return None, False
    total, more = first * terms[0][0], False
    for sign, name in terms[1:]:
        v, _ = _amount(_line(sec, name), col)
        if v is not None and v != 0:
            more = True
        total += sign * (v or Decimal(0))
    return total, more


def _profit_and_loss(st: Statement, pl: Element, tol: Decimal) -> None:
    lay = st.pl_layout or st.layout
    variant = ""
    sec = pl
    if lay != "mikro":
        for v in ("RZiSPor", "RZiSKalk"):
            if _child(pl, v) is not None:
                variant, sec = v, _child(pl, v)
                break
        if not variant:
            st.warnings.append("the profit and loss account has neither the comparative nor the cost-of-sales variant")
            return
    st.pl_variant = variant or None
    spec = PL[(lay, variant)]
    where = f"{_local(pl.tag)}/{variant}".rstrip("/")
    for col in COLUMNS:
        top, raw = _amount(_child(sec, "A"), col)
        if top is not None:
            _add(st, "revenue_total", col, top, ref=f"{where}/A/{COLUMNS[col]}", excerpt=raw)
        for metric in ("revenue", "operating_profit", "net_profit"):
            how = spec[metric]
            if how is None:
                continue
            if isinstance(how, str):
                v, raw = _amount(_line(sec, how), col)
                if v is not None:
                    _add(st, metric, col, v, ref=f"{where}/{how}/{COLUMNS[col]}", excerpt=raw)
            elif isinstance(how, tuple):                 # alternatives: the first line printed
                for name in how:
                    v, raw = _amount(_line(sec, name), col)
                    if v is not None:
                        _add(st, metric, col, v, ref=f"{where}/{name}/{COLUMNS[col]}", excerpt=raw)
                        break
            else:
                v, more = _formula(sec, how, col)
                if v is not None:
                    text = " ".join(("+ " if s > 0 else "- ") + n for s, n in how).lstrip("+ ")
                    _add(st, metric, col, v, ref=f"{where}: {text} ({COLUMNS[col]})" if more else f"{where}/{how[0][1]}/{COLUMNS[col]}",
                         excerpt=None if more else _amount(_line(sec, how[0][1]), col)[1], derived=more)
        for total, terms in spec["checks"]:
            t, _ = _amount(_line(sec, total), col)
            v, _ = _formula(sec, terms, col)
            if t is not None and v is not None:
                text = " ".join(("+ " if s > 0 else "- ") + n for s, n in terms).lstrip("+ ")
                st.checks.append({"check": f"{total} = {text} ({COLUMNS[col]})", "ok": abs(t - v) <= tol * len(terms), "left": str(t), "right": str(v)})
        parts = spec.get("parts")
        rev = next((f["value"] for f in st.figures if f["metric"] == "revenue" and f["col"] == col), None)
        if parts and rev is not None:
            got = [_amount(_line(sec, n), col)[0] for n in parts]
            if all(x is not None for x in got):
                s = sum(got, Decimal(0))       # type: ignore[arg-type]
                st.checks.append({"check": f"net sales = {' + '.join(parts)} ({COLUMNS[col]})", "ok": abs(rev - s) <= tol * len(parts), "left": str(rev), "right": str(s)})
