"""Fetch an ORIGINAL page for verification. Hardened: only public addresses (no private, loopback, link-local or cloud-metadata ranges),
every redirect hop re-validated, robots.txt honoured, size cap, HTML/text only, no social-network scraping, no login or paywall bypass."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

import httpx

from ..sources.base import PolicyBlocked
from ..sources.http import UA, classify, transport_error
from ..sources.webwatch import RobotsCache, extract_section

MAX_BYTES = 2_000_000
MAX_REDIRECTS = 3
SOCIAL = ("linkedin.com", "facebook.com", "instagram.com", "x.com", "twitter.com", "t.co", "tiktok.com", "youtube.com", "youtu.be")


MAX_LINKS = 150
PREFER_MIN_CHARS = 400


@dataclass(frozen=True)
class Page:
    url: str
    title: str | None
    text: str
    published_at: datetime | None
    content_hash: str
    links: tuple[str, ...] = ()           # absolute addresses the page links to (the first MAX_LINKS)


async def assert_public(url: str) -> None:
    """Pre-flight check for a URL that came from a user, a sheet, a search result or a scraped page. The connection itself is pinned to a checked
    address by `sources.safe.public_transport`, so a name that changes between this check and the request cannot reach an internal host."""
    from ..sources.safe import ALLOWED_PORTS, resolve_public
    u = urlparse(url)
    host = (u.hostname or "").lower()
    if u.scheme not in {"http", "https"} or not host:
        raise PolicyBlocked("only http(s) URLs can be verified")
    if u.username or u.password:
        raise PolicyBlocked("URLs with credentials are refused")
    try:
        port = u.port or (443 if u.scheme == "https" else 80)
    except ValueError as exc:
        raise PolicyBlocked("the URL has an invalid port") from exc
    if port not in ALLOWED_PORTS:
        raise PolicyBlocked("only the standard web ports (80 and 443) are allowed")
    if any(host == d or host.endswith("." + d) for d in SOCIAL):
        raise PolicyBlocked("social-network pages are not fetched (terms of service); use the company's own page or a news article")
    await resolve_public(host, port)


_PUB = [
    re.compile(r'<meta[^>]+(?:property|name)=["\'](?:article:published_time|og:published_time|date|pubdate|publishdate|dc\.date)["\'][^>]+content=["\']([^"\']+)', re.I),
    re.compile(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\'](?:article:published_time|og:published_time)["\']', re.I),
    re.compile(r'"datePublished"\s*:\s*"([^"]+)"'),
    re.compile(r'<time[^>]+datetime=["\']([^"\']+)', re.I),
]


def parse_published(html: str) -> datetime | None:
    for rx in _PUB:
        m = rx.search(html)
        if m:
            try:
                d = datetime.fromisoformat(m.group(1).strip().replace("Z", "+00:00"))
                return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
            except ValueError:
                continue
    return None


async def fetch_page(client: httpx.AsyncClient, url: str, *, robots: RobotsCache | None = None, prefer: str | None = None) -> Page:
    """The page's visible text, title, date and links. `prefer` ("article"): use that element's text when it holds at least
    PREFER_MIN_CHARS, so a news page gives its story without the menus."""
    robots = robots or RobotsCache()
    cur = url
    for _ in range(MAX_REDIRECTS + 1):
        await assert_public(cur)
        if not await robots.allowed(client, cur):
            raise PolicyBlocked("robots.txt disallows fetching this page")
        try:
            async with client.stream("GET", cur, headers={"User-Agent": UA, "Accept": "text/html,text/plain;q=0.9"}, follow_redirects=False) as r:
                if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                    cur = urljoin(cur, r.headers["location"])
                    continue
                if r.status_code >= 400:
                    await r.aread()                       # classify() reads the body for diagnostics; a streamed response must be read first
                classify(r)
                ctype = r.headers.get("content-type", "").split(";")[0].strip().lower()
                if ctype and ctype not in {"text/html", "application/xhtml+xml", "text/plain"}:
                    raise PolicyBlocked(f"unsupported content type {ctype} (PDF and other files are not read yet)")
                buf = bytearray()
                async for chunk in r.aiter_bytes():
                    buf.extend(chunk)
                    if len(buf) > MAX_BYTES:
                        break
                enc = r.encoding or "utf-8"
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise transport_error(exc) from exc
        html = bytes(buf[:MAX_BYTES]).decode(enc, errors="replace")
        text, links = extract_section(html, None)
        if prefer:                                # an article page: its <article> when that holds the story, else the whole page
            inner, inner_links = extract_section(html, prefer)
            if len(inner) >= PREFER_MIN_CHARS:
                text, links = inner, inner_links
        tm = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
        title = re.sub(r"\s+", " ", tm.group(1)).strip()[:300] if tm else None
        absolute = tuple(dict.fromkeys(u for u in (urljoin(cur, x.strip()) for x in links[:400]) if u.startswith("http")))[:MAX_LINKS]
        return Page(cur, title, text[:60000], parse_published(html), hashlib.sha256(text.encode()).hexdigest(), absolute)
    raise PolicyBlocked("too many redirects")


def page_to_json(p: Page) -> str:      # for logs/tests only
    return json.dumps({"url": p.url, "title": p.title, "chars": len(p.text)})
