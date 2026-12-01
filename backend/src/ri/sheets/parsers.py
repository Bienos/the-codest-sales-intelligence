"""Tolerant, lossless-by-design cell parsers. Originals are always kept in staging; parsed values are derived."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from urllib.parse import urlparse

_COUNTRIES = {
    "united kingdom": "GB", "uk": "GB", "england": "GB", "scotland": "GB", "great britain": "GB",
    "germany": "DE", "deutschland": "DE", "switzerland": "CH", "austria": "AT", "poland": "PL", "polska": "PL",
    "sweden": "SE", "norway": "NO", "denmark": "DK", "finland": "FI", "iceland": "IS", "ireland": "IE",
    "netherlands": "NL", "the netherlands": "NL", "france": "FR", "spain": "ES", "italy": "IT", "belgium": "BE",
    "luxembourg": "LU", "united states": "US", "usa": "US", "canada": "CA", "estonia": "EE", "latvia": "LV",
    "lithuania": "LT", "greece": "GR", "cyprus": "CY", "czech republic": "CZ", "czechia": "CZ", "portugal": "PT", "singapore": "SG",
    "hong kong": "HK", "australia": "AU", "india": "IN", "turkey": "TR", "malta": "MT", "liechtenstein": "LI",
}


def parse_country(raw: str | None) -> str | None:
    """'Sweden; Stockholm', 'United Kingdom — London', 'Germany' -> ISO2 (None when not recognised)."""
    if not raw:
        return None
    first = re.split(r"[;—–\-,/|]", raw, maxsplit=1)[0].strip().lower()
    return _COUNTRIES.get(first)


@dataclass(frozen=True)
class Employees:
    value: int | None
    basis: str            # sheet_recorded | provider_estimate | unknown
    uncertain: bool


def parse_employees(raw: str | None) -> Employees:
    """'218 271' -> 218271; '1,027 employees (Exa estimate, reverify)' -> estimate/uncertain; '580 Exa estimate'."""
    if raw is None or not raw.strip():
        return Employees(None, "unknown", False)
    s = raw.strip()
    m = re.search(r"\d[\d\s,.  ]*", s)
    if not m:
        return Employees(None, "unknown", False)
    digits = re.sub(r"[^\d]", "", m.group(0))
    if not digits:
        return Employees(None, "unknown", False)
    est = bool(re.search(r"estimate|exa|reverify|approx|~|about", s, re.I))
    return Employees(int(digits), "provider_estimate" if est else "sheet_recorded", est)


def parse_date(raw: str | None) -> date | None:
    """ISO date, tolerating annotations ('2026-11-13 (amended EU notice)'). Unknown stays None - never guessed."""
    if not raw:
        return None
    m = re.match(r"\s*(\d{4})-(\d{2})-(\d{2})", raw)
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


_MULTI_TLD = {"co.uk", "org.uk", "ac.uk", "com.pl", "com.au", "co.nz", "com.tr", "com.sg", "com.hk", "co.za"}


def normalize_domain(raw: str | None) -> str | None:
    if not raw:
        return None
    s = raw.strip().lower()
    if not s or s in {"n/a", "-"}:
        return None
    if "//" not in s:
        s = "https://" + s
    host = (urlparse(s).hostname or "").removeprefix("www.")
    if not host or "." not in host:
        return None
    parts = host.split(".")
    if len(parts) >= 3 and ".".join(parts[-2:]) in _MULTI_TLD:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


_LEGAL = {
    "plc", "ltd", "limited", "llc", "inc", "incorporated", "corp", "corporation", "co", "gmbh", "ag", "se", "sa",
    "nv", "bv", "ab", "as", "asa", "oy", "oyj", "abp", "spa", "sas", "kg", "ug", "sp", "zoo", "zo", "oo", "s", "a",
    "publ", "aps", "lp", "llp", "pte", "bhd", "kk",
}
_NOISE = {"the", "and", "&", "group", "holdings", "holding", "bank", "banking"}


def normalize_name(raw: str | None, *, keep_bank: bool = True) -> str:
    """Casefolded, accent-folded, legal-form-stripped. 'bank' is kept by default: 'Nordea Bank' != 'Nordea'."""
    if not raw:
        return ""
    s = unicodedata.normalize("NFKD", raw).casefold()
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r"\(.*?\)", " ", s)
    s = re.sub(r"[^\w\s&]", " ", s)
    toks = [t for t in s.split() if t not in _LEGAL]
    noise = {"the", "and", "&"} if keep_bank else _NOISE
    toks = [t for t in toks if t not in noise]
    return " ".join(toks)


def split_alternatives(raw: str) -> list[str]:
    """'Nordea Bank Abp / Nordea Group' -> both spellings become aliases (never separate orgs)."""
    return [p.strip() for p in re.split(r"\s+/\s+", raw) if p.strip()]


_MONTH_NAMES = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), start=1)}
_MON_RE = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"


def _safe_date(y: int, m: int, d: int = 1) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def parse_period(raw: str | None) -> date | None:
    """The first day a written date or period stands for: '2026-11-13' -> that day, '2026 Q3' / 'Q3 2026' -> 1 Jul 2026, 'H2 2026' ->
    1 Jul 2026, 'Nov 2026' -> 1 Nov 2026, '13 Nov 2026' -> that day, '2026-11' -> 1 Nov 2026, '2026' -> 1 Jan 2026. Ranges take their
    start ('Dec 2025 – Jan 2026' -> 1 Dec 2025). Anything else ('recent', 'Late 2026') is None: never guessed."""
    if not raw or not str(raw).strip():
        return None
    s = str(raw).strip()
    if (d := parse_date(s)) is not None:
        return d
    low = s.lower()
    cands: list[tuple[int, date]] = []        # (position in the text, date): the earliest mention is the period's start
    for m in re.finditer(r"\b([qh])([1-4])\s*[-–—/]\s*[qh][1-4]\s*[-/ ]?\s*(20\d\d)\b", low):      # 'Q1–Q2 2027', 'H1-H2 2026'
        month = 3 * (int(m.group(2)) - 1) + 1 if m.group(1) == "q" else (1 if m.group(2) == "1" else 7)
        if (d := _safe_date(int(m.group(3)), month)):
            cands.append((m.start(), d))
    for m in re.finditer(r"\b(20\d\d)\s*[-/ ]?\s*q([1-4])\b|\bq([1-4])\s*[-/ ]?\s*(20\d\d)\b", low):
        y, q = (int(m.group(1)), int(m.group(2))) if m.group(1) else (int(m.group(4)), int(m.group(3)))
        if (d := _safe_date(y, 3 * (q - 1) + 1)):
            cands.append((m.start(), d))
    for m in re.finditer(r"\b(20\d\d)\s*[-/ ]?\s*h([12])\b|\bh([12])\s*[-/ ]?\s*(20\d\d)\b", low):
        y, h = (int(m.group(1)), int(m.group(2))) if m.group(1) else (int(m.group(4)), int(m.group(3)))
        if (d := _safe_date(y, 1 if h == 1 else 7)):
            cands.append((m.start(), d))
    for m in re.finditer(r"(?<!\d)(\d{1,2})(?:st|nd|rd|th)?\s+" + _MON_RE + r",?\s+(20\d\d)\b", low):
        if (d := _safe_date(int(m.group(3)), _MONTH_NAMES[m.group(2)], int(m.group(1)))):
            cands.append((m.start(), d))
    for m in re.finditer(r"\b" + _MON_RE + r"\s+(\d{1,2})(?:st|nd|rd|th)?,\s+(20\d\d)\b", low):
        if (d := _safe_date(int(m.group(3)), _MONTH_NAMES[m.group(1)], int(m.group(2)))):
            cands.append((m.start(), d))
    if not cands:
        # two months before one year: 'Nov-Dec 2026' starts in November ('Dec-Jan 2026' is too vague: which December?)
        m = re.search(r"\b" + _MON_RE + r"\s*[-–—/]\s*" + _MON_RE + r"\s+(20\d\d)\b", low)
        if m and _MONTH_NAMES[m.group(1)] <= _MONTH_NAMES[m.group(2)] and (d := _safe_date(int(m.group(3)), _MONTH_NAMES[m.group(1)])):
            cands.append((m.start(), d))
    if not cands:
        for m in re.finditer(r"\b" + _MON_RE + r"\s+(20\d\d)\b", low):
            if (d := _safe_date(int(m.group(2)), _MONTH_NAMES[m.group(1)])):
                cands.append((m.start(), d))
    if not cands and (m := re.fullmatch(r"\s*(20\d\d)[-/.](\d{1,2})\s*", low)):
        if (d := _safe_date(int(m.group(1)), int(m.group(2)))):
            cands.append((0, d))
    if not cands and (m := re.fullmatch(r"\s*(?:fy\s*)?(20\d\d)\s*", low)):
        cands.append((0, date(int(m.group(1)), 1, 1)))
    if not cands:
        return None
    return min(cands, key=lambda c: (c[0], c[1]))[1]


_URL_RE = re.compile(r"https?://[^\s,;|<>\"')\]]+", re.I)


def first_url(raw: str | None) -> str | None:
    """The first web address in a cell ('https://a.example/x; https://b.example' -> the first). Only http(s); anything else is None."""
    m = _URL_RE.search(str(raw or ""))
    return m.group(0).rstrip(".") if m else None


def normalize_linkedin(raw: str | None) -> str | None:
    """'https://www.linkedin.com/in/Ada-Example/?trk=x' -> 'linkedin.com/in/ada-example' (for matching only; the stored URL is kept)."""
    u = first_url(raw)
    if not u:
        return None
    p = urlparse(u)
    host = (p.hostname or "").lower()
    if not (host == "linkedin.com" or host.endswith(".linkedin.com")):
        return None
    path = re.sub(r"/+$", "", p.path or "").lower()
    return f"linkedin.com{path}" if path else None


_ROLE_WORDS = re.compile(r"\b(chief|head|director|officer|manager|lead|vp|vice|president|cto|cio|ciso|cdo|ceo|cfo|coo|partner|founder|"
                         r"engineer|architect|owner|board|executive|svp|evp|md|team|unknown|tbc|tbd|vacant|not\s+(?:named|identified|found))\b", re.I)


def looks_like_name(s: str | None) -> bool:
    """Two to five words of letters (hyphens, apostrophes and a trailing dot allowed) and no role words: 'Ada Example', "Jean-Luc O'Brien"."""
    s = (s or "").strip()
    toks = s.split()
    if not 2 <= len(toks) <= 5 or _ROLE_WORDS.search(s) or re.search(r"\d|@|https?:|n/a", s, re.I):
        return False
    return all(re.fullmatch(r"[^\W\d_]+(?:['’\-][^\W\d_]+)*\.?", t) for t in toks)


def split_person(raw: str | None) -> tuple[str | None, str | None]:
    """'Ada Example | Chief Technology Officer' -> ('Ada Example', 'Chief Technology Officer'); ' — ', ' – ' and ' - ' also separate.
    A cell that names only a role ('CTO (not yet named)') gives (None, the role): a role is never turned into a person."""
    s = re.sub(r"\s+", " ", str(raw or "")).strip()
    if not s:
        return None, None
    parts = [p.strip() for p in re.split(r"\s*\|\s*|\s+[—–]\s+|\s+-\s+", s, maxsplit=1)]
    name = re.sub(r"\s*\(.*?\)\s*", " ", parts[0]).strip()
    title = parts[1] if len(parts) > 1 and parts[1] else None
    if not looks_like_name(name):
        if title and looks_like_name(title):          # 'Group CTO | Ada Example': the name came second
            return title, parts[0]
        return None, (title if title else s)
    return name, title
