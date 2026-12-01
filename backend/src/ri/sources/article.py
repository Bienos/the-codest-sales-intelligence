"""The full article behind a feed item, read only when the item already passed the free word check.

Why: a feed gives a title and a summary of about 1,500 characters, and the reader (the model) can only quote what it is given. The facts
that make a rule fire (the named system, the dated milestone, who the integrator is) are usually further down the article. So for a feed
item from a news feed or a company's own newsroom feed that passes ``events.triage.looks_relevant``, the page at the item's link is read
before the model reads the item. Items that fail the word check stay summary-only and cost nothing.

Politeness and safety are the page check's (``verify.fetch.fetch_page``): public addresses only, every redirect re-checked, robots.txt and
Content-Signal ai-input=no honoured, HTML or plain text only, at most 2 MB read, ``TIMEOUT`` seconds. At most ``MAX_PER_RUN`` articles are
read per run. The text is kept in ``source_documents.content_text`` like the summary was (at most ``MAX_CHARS``), so the normal retention rule
still removes it after reading for licence-restricted sources. The page's links to the company's own site or an official site are kept
(``raw_meta.article.links``): ``events.confirm`` uses them to confirm a press claim on a first-party page.
"""
from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any
from urllib.parse import urlparse

from ..db import Conn, jb, q1

TIMEOUT = 20
MAX_PER_RUN = 15
MAX_CHARS = 30000            # the reader reads at most this much of a document
MIN_GAIN = 200               # a page that adds less than this to the summary is not worth keeping (a paywall, a cookie wall)
MAX_KEPT_LINKS = 40

Fetch = Callable[[str], Any]


def article_fetcher(timeout: float = TIMEOUT) -> Fetch:
    """Blocking fetcher for the worker: one safe client per call (pinned to the checked address), one robots cache for the whole run."""
    from ..verify.fetch import fetch_page
    from .safe import public_client
    from .webwatch import RobotsCache
    robots = RobotsCache()

    def go(url: str):
        async def inner():
            async with public_client(timeout) as c:
                return await fetch_page(c, url, robots=robots, prefer="article")
        return asyncio.run(inner())
    return go


def wants_article(meta: dict[str, Any] | None, url: str | None) -> bool:
    """A feed item with a web address whose page was not read yet."""
    m = meta or {}
    return bool(m.get("feed_item")) and not m.get("article") and bool(url) and str(url).lower().startswith(("http://", "https://"))


def expand(conn: Conn, doc_id: str, fetch: Fetch) -> str:
    """Read the article behind one feed item and keep its text in place of the summary. Returns what happened: full, short (the page added
    too little), or failed (the page could not be read: the summary stays). Never raises for a page that cannot be read."""
    d = q1(conn, "SELECT canonical_url, title, content_text, raw_meta FROM source_documents WHERE id=%s", (doc_id,))
    if not d or not wants_article(d["raw_meta"], d["canonical_url"]):
        return "skipped"
    meta = dict(d["raw_meta"] or {})
    try:
        page = fetch(d["canonical_url"])
    except Exception as exc:  # noqa: BLE001 - a page that cannot be read leaves the summary as it was
        meta["article"] = {"status": "failed", "error": getattr(exc, "error_class", None) or type(exc).__name__}
        conn.execute("UPDATE source_documents SET raw_meta=%s WHERE id=%s", (jb(meta), doc_id))
        return "failed"
    body = d["content_text"] or ""
    text = (page.text or "").strip()
    if len(text) < len(body) + MIN_GAIN:
        meta["article"] = {"status": "short", "url": page.url, "chars": len(text)}
        conn.execute("UPDATE source_documents SET raw_meta=%s WHERE id=%s", (jb(meta), doc_id))
        return "short"
    lead = body.split(". ", 1)[0] + ". " if body.startswith("Published by ") else ""      # keep who published it (a company's own feed)
    full = f"{lead}{d['title'] or ''}. {text}".strip()[:MAX_CHARS]
    meta["article"] = {"status": "full", "url": page.url, "chars": len(full), "links": [u for u in page.links if _keep_link(u, page.url)][:MAX_KEPT_LINKS]}
    from .util import sha
    conn.execute("UPDATE source_documents SET content_text=%s, content_hash=%s, raw_meta=%s WHERE id=%s", (full, sha(full), jb(meta), doc_id))
    return "full"


def _keep_link(url: str, page_url: str) -> bool:
    """Links to another site than the article's own: the company's site or an official page a claim can be confirmed on."""
    try:
        host, own = (urlparse(url).hostname or "").lower(), (urlparse(page_url).hostname or "").lower()
    except ValueError:
        return False
    return bool(host) and host.removeprefix("www.") != own.removeprefix("www.")
