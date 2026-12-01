"""A feed item that passes the free word check is read from its full article before the model reads it; an item that fails stays
summary-only and its page is never fetched. Pages here are fakes (no network); names are invented."""
from __future__ import annotations

import asyncio
import pytest

import httpx

from ri.ingest.pipeline import RunResult, upsert_document
from ri.ingest.process import process_run
from ri.sources import article
from ri.sources.base import NotFound, PolicyBlocked, RawItem
from ri.sources.registry import seed_registry
from ri.sources.webwatch import FeedConnector
from ri.verify.fetch import Page, fetch_page

STORY = ("Kestrel Bank today said it will replace its core banking platform with Synthetic Core by 2027, with Synthetic Integrator "
         "running the migration of payments and retail accounts in three dated phases. ") * 6


class Reader:
    version = "fake:article"

    def __init__(self):
        self.texts: list[str] = []

    async def extract(self, *, title, text, published_at):
        self.texts.append(text)
        return {"events": []}


def _doc(conn, guid, title, summary, link):
    con = FeedConnector(None, "https://news.example/feed", source_id="corporate-ir-newsrooms")
    d = con.canonicalize(RawItem(guid, None, {"title": title, "link": link, "summary": summary, "published": None}, link))
    assert d.raw_meta == {"feed_item": True}
    return upsert_document(conn, "corporate-ir-newsrooms", d, "excerpt")[0]


def test_only_items_that_pass_the_word_check_are_read_in_full(conn):
    seed_registry(conn)
    good = _doc(conn, "g1", "Kestrel Bank selects vendor for core banking platform replacement", "Short summary.", "https://news.example/a/1")
    dull = _doc(conn, "g2", "Annual charity bake sale raises funds", "Cakes were sold.", "https://news.example/a/2")
    fetched: list[str] = []

    def fetch(url):
        fetched.append(url)
        return Page(url, "Story", STORY, None, "h", ("https://kestrelbank.example/news/core", "https://news.example/other"))
    reader = Reader()
    out = process_run(conn, RunResult("r", "completed", new_doc_ids=[good, dull]), extractor=reader, fetch_article=fetch)
    assert fetched == ["https://news.example/a/1"] and out["articles_full"] == 1 and out["skipped_not_relevant"] == 1
    assert len(reader.texts) == 1 and "Synthetic Integrator" in reader.texts[0] and reader.texts[0].startswith("Kestrel Bank selects")
    meta = conn.execute("select raw_meta from source_documents where id=%s", (good,)).fetchone()["raw_meta"]
    assert meta["article"]["status"] == "full" and meta["article"]["links"] == ["https://kestrelbank.example/news/core"]


def test_a_page_that_cannot_be_read_or_adds_nothing_leaves_the_summary(conn):
    seed_registry(conn)
    a = _doc(conn, "f1", "Kestrel Bank selects vendor for core banking platform replacement", "The summary says enough.", "https://news.example/a/3")
    b = _doc(conn, "f2", "Kestrel Bank launches payments platform migration programme", "The summary says enough.", "https://news.example/a/4")

    def fetch(url):
        if url.endswith("/3"):
            raise NotFound("404 not found")
        return Page(url, "Paywall", "Subscribe to read.", None, "h")
    reader = Reader()
    out = process_run(conn, RunResult("r", "completed", new_doc_ids=[a, b]), extractor=reader, fetch_article=fetch)
    assert out["articles_failed"] == 1 and out["articles_short"] == 1 and len(reader.texts) == 2
    assert all("The summary says enough." in t for t in reader.texts)
    assert conn.execute("select raw_meta->'article'->>'error' e from source_documents where id=%s", (a,)).fetchone()["e"] == "not_found"


def test_at_most_a_few_articles_a_run_and_never_without_a_reader(conn, monkeypatch):
    seed_registry(conn)
    monkeypatch.setattr(article, "MAX_PER_RUN", 2)
    ids = [_doc(conn, f"m{i}", f"Kestrel Bank {i} selects vendor for core banking platform replacement", "s", f"https://news.example/m/{i}") for i in range(4)]
    fetched: list[str] = []

    def fetch(url):
        fetched.append(url)
        return Page(url, "t", STORY, None, "h")
    process_run(conn, RunResult("r", "completed", new_doc_ids=ids), extractor=Reader(), fetch_article=fetch)
    assert len(fetched) == 2
    fetched.clear()
    process_run(conn, RunResult("r2", "completed", new_doc_ids=[_doc(conn, "n1", "Kestrel Bank core banking platform migration", "s", "https://news.example/n/1")]),
                extractor=None, fetch_article=fetch)
    assert fetched == []                    # no model to read it now: the page waits with the item


def test_the_article_page_gives_its_story_and_links_and_honours_robots(monkeypatch):
    body = ("<html><head><title>Kestrel</title></head><body><nav>Menu Home About</nav><article><p>" + STORY + "</p>"
            '<a href="https://kestrelbank.example/press/core">press release</a></article><footer>Cookies</footer></body></html>')

    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /private/\n")
        return httpx.Response(200, text=body, headers={"content-type": "text/html"})

    async def go(url):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await fetch_page(c, url, prefer="article")
    import ri.verify.fetch as vf

    async def public(url):                   # the fake host has no address to check
        return None
    monkeypatch.setattr(vf, "assert_public", public)
    p = asyncio.run(go("https://news.example/a/1"))
    assert "Menu Home" not in p.text and "Synthetic Core" in p.text and p.links == ("https://kestrelbank.example/press/core",)
    with pytest.raises(PolicyBlocked):
        asyncio.run(go("https://news.example/private/x"))
