"""Cited-URL normalization and source classification (spec 4.3 step 3, 7.2). Pure functions: no network, no database.

* ``canonical_url`` lower-cases the host, treats http and https as one page, drops ``www.``, default ports, fragments and known tracking parameters (``utm_*`` - OpenAI
  adds ``utm_source=openai`` to every citation - ``gclid`` and the like), sorts the remaining query and trims a trailing slash. Meaningful
  query parameters stay. The original URL is always kept next to it (``geo_answer_sources.original_url``).
* ``registrable_domain`` uses the Public Suffix List bundled with tldextract (ICANN section, no download at run time).
* Gemini cites through ``vertexaisearch.cloud.google.com/grounding-api-redirect/...`` links whose title is the site's domain. Following them
  would mean fetching (SSRF rules, spec 12.3), so they are stored at *domain precision*: ``https://<domain>/`` with ``precision='domain'``.
  The page itself stays unknown rather than guessed.
* Redirects are never followed here; unsafe schemes and IP/loopback hosts are rejected (they are never stored as sources).
"""
from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import yaml

RULES = Path(__file__).resolve().parents[3] / "rules" / "geo_sources.yaml"
TRACKING = re.compile(r"^(utm_[a-z_]+|gclid|fbclid|dclid|msclkid|yclid|mc_cid|mc_eid|_hsenc|_hsmi|igshid|ref_src|srsltid|spm|_ga|_gl|trk|trkCampaign|si)$", re.I)
GEMINI_REDIRECT = ("vertexaisearch.cloud.google.com", "/grounding-api-redirect/")
DOMAIN_RX = re.compile(r"^(?=.{4,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")


@lru_cache(maxsize=1)
def _extractor() -> Any:
    import tldextract
    return tldextract.TLDExtract(suffix_list_urls=(), cache_dir=None)


@lru_cache(maxsize=1)
def rules() -> dict[str, Any]:
    return yaml.safe_load(RULES.read_text(encoding="utf-8")) or {}


def registrable_domain(host: str) -> str:
    """bbc.co.uk for www.bbc.co.uk; the host itself when the suffix list knows no registrable part."""
    host = (host or "").lower().strip(".")
    r = _extractor()(host)
    dom = getattr(r, "top_domain_under_public_suffix", None) or getattr(r, "registered_domain", "")
    return dom or host


def _bad_host(host: str) -> bool:
    if not host or "." not in host or host in {"localhost"} or host.endswith((".local", ".internal", ".localhost")):
        return True
    try:
        ipaddress.ip_address(host.strip("[]"))
        return True                 # citations to raw IP addresses are not sources we keep
    except ValueError:
        return False


@dataclass(frozen=True)
class Normalized:
    original_url: str
    canonical_url: str
    host: str
    registrable_domain: str
    precision: str                  # url | domain


def normalize(url: str, title: str | None = None) -> Normalized | None:
    """The canonical form of a cited URL, or None for something that is not a usable public web address."""
    raw = (url or "").strip()
    try:
        parts = urlsplit(raw)
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https"):
        return None
    host = (parts.hostname or "").lower().rstrip(".")
    if host == GEMINI_REDIRECT[0] and parts.path.startswith(GEMINI_REDIRECT[1]):
        dom = (title or "").strip().lower().removeprefix("www.")
        if not DOMAIN_RX.match(dom) or _bad_host(dom):
            return None
        reg = registrable_domain(dom)
        return Normalized(raw, f"https://{dom}/", dom, reg, "domain")
    if _bad_host(host):
        return None
    host = host.removeprefix("www.")
    port = parts.port
    netloc = host if port in (None, 80, 443) else f"{host}:{port}"
    query = urlencode(sorted((k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not TRACKING.match(k)))
    path = re.sub(r"/{2,}", "/", parts.path or "/")
    if len(path) > 1:
        path = path.rstrip("/")
    canon = urlunsplit(("https" if scheme in ("http", "https") else scheme, netloc, path, query, ""))
    return Normalized(raw, canon, host, registrable_domain(host), "url")


def classify(domain: str, owned: set[str], competitor: dict[str, str]) -> tuple[str, str | None]:
    """(source_type, owner brand key). Owned and competitor sites first, then the taxonomy lists; anything else stays 'unknown'."""
    if domain in owned:
        return "owned", None
    if domain in competitor:
        return "competitor", competitor[domain]
    r = rules()
    for kind, domains in (r.get("source_types") or {}).items():
        if domain in set(domains):
            return kind, None
    if any(domain == s or domain.endswith("." + s) for s in r.get("government_suffixes") or []):
        return "government_academic", None
    return "unknown", None


INDEPENDENT = {"review_platform", "vendor_directory", "developer_community", "independent_media", "industry_publication", "reference",
               "government_academic"}
