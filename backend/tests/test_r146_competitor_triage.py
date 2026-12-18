"""Collected competitor moves no longer all wait for a person (ri/competitor_watch.triage). On 18 Dec 2026 the review queue held weeks of
candidates and nothing a collector found had reached the Competitors page since 28 Nov; most of the queue was the firms' own blog posts.
Firm names and headlines are made up."""
from datetime import datetime, timedelta, timezone

from ri import competitor_watch as cw
from ri import competitors as ct

NOW = datetime(2026, 12, 18, 6, tzinfo=timezone.utc)


def _firm(conn) -> str:
    ct.load_seed(conn)
    return conn.execute("SELECT key FROM competitors WHERE NOT is_us AND retired_at IS NULL ORDER BY key LIMIT 1").fetchone()["key"]


def _cand(conn, key, actor, kind, headline, *, impact=1, grade="official", n=[0], created=None):  # noqa: B006  (a counter for unique sources)
    n[0] += 1
    cw.candidate(conn, key, day="2026-12-15", kind=kind, headline=headline, source=f"https://example.invalid/{n[0]}", grade=grade, impact=impact, actor=actor)
    if created:
        conn.execute("UPDATE competitor_moves SET created_at=%s WHERE headline=%s", (created, headline))


def _status(conn, headline):
    return conn.execute("SELECT status, reviewed_by FROM competitor_moves WHERE headline=%s", (headline,)).fetchone()


def test_facts_from_official_sources_are_published_marked_automatic(conn):
    key = _firm(conn)
    _cand(conn, key, "collector:awards", "client", "Wins a public IT contract from Example Agency (PL)")
    _cand(conn, key, "collector:careers", "hiring", "More AI and data science roles: 6 to 9")
    _cand(conn, key, "collector:sitemap", "client", "New case study on their site: example payments platform")
    _cand(conn, key, "collector:homepage", "positioning", "New homepage headline: Example engineering since 2002")
    out = cw.triage(conn, NOW)
    assert out["auto_published"] == 4
    assert _status(conn, "Wins a public IT contract from Example Agency (PL)") == {"status": "confirmed", "reviewed_by": "auto:register"}
    assert _status(conn, "More AI and data science roles: 6 to 9")["reviewed_by"] == "auto:scan"
    moves = [m for c in ct.tracker(conn)["competitors"] if c["key"] == key for m in c["moves"]]
    shown = {m["headline"]: m for m in moves}
    assert shown["New case study on their site: example payments platform"]["auto"] is True           # the page says nobody reviewed it


def test_judgement_calls_still_wait_for_a_person(conn):
    key = _firm(conn)
    _cand(conn, key, "collector:awards", "client", "Wins a public IT contract from Example Ministry (PL)", impact=2)   # needs a "so what"
    _cand(conn, key, "collector:news", "ma_buy", "Example Group acquires a stake in Example Labs", grade="reported")   # found by search
    _cand(conn, key, "collector:sitemap", "content", "News on their site: example earns a data competency")
    _cand(conn, key, "collector:sitemap", "content", "News on their site: why harness engineering matters")    # an article in their news section
    cw.triage(conn, NOW)
    assert _status(conn, "News on their site: why harness engineering matters")["reviewed_by"] == "auto:blog-post"
    for h in ("Wins a public IT contract from Example Ministry (PL)", "Example Group acquires a stake in Example Labs",
              "News on their site: example earns a data competency"):
        assert _status(conn, h)["status"] == "candidate"


def test_blog_posts_are_set_aside_by_their_title_and_stale_candidates_expire(conn):
    key = _firm(conn)
    _cand(conn, key, "collector:feed", "partner", "Vendor due diligence checklist: how to vet a software development partner")  # typed from its body before
    _cand(conn, key, "collector:feed", "content", "AI knowledge layer: the context agents cannot work without")
    _cand(conn, key, "collector:feed", "partner", "Example and Example Cloud announce a partnership")                # the title announces it
    _cand(conn, key, "collector:news", "offer", "Example launches an agentic delivery squad", grade="reported", created=NOW - timedelta(days=31))
    out = cw.triage(conn, NOW)
    assert out == {"auto_published": 0, "blog_posts_set_aside": 2, "expired": 1}
    assert _status(conn, "Vendor due diligence checklist: how to vet a software development partner")["reviewed_by"] == "auto:blog-post"
    assert _status(conn, "AI knowledge layer: the context agents cannot work without") == {"status": "dismissed", "reviewed_by": "auto:blog-post"}
    assert _status(conn, "Example and Example Cloud announce a partnership")["status"] == "candidate"
    assert _status(conn, "Example launches an agentic delivery squad") == {"status": "dismissed", "reviewed_by": "auto:expired"}
    assert cw.triage(conn, NOW) == {"auto_published": 0, "blog_posts_set_aside": 0, "expired": 0}                  # touched once


def test_a_title_announces_or_it_is_an_article():
    for t in ("Example opens a new office in Berlin", "Example acquires Example Labs", "Example earns AWS data competency",
              "Example and Example Cloud announce a partnership", "Example appoints a new CTO",
              "Example dołącza do programu partnerskiego Example Automation", "Dwie nominacje do nagrody branżowej dla Example",
              "Example übernimmt Example Labs"):
        assert cw.announces(t), t
    for t in ("Vendor due diligence checklist: how to vet a software development partner", "Top 10 Jira implementation partners",
              "The future of banking: 9 trends redefining banks through 2030", "SnowPro Core Certification: a practical study guide",
              "Bancassurance: are banks measuring the wrong value?", "AI knowledge layer: the context agents cannot work without"):
        assert not cw.announces(t), t


def test_the_feed_check_no_longer_turns_blog_posts_into_moves(conn):
    from ri.competitor_sources import feeds
    key = _firm(conn)
    url = "https://example.invalid/feed.xml"
    cw.remember(conn, key, "feed", {"feed": url, "seen": ["old"]}, NOW - timedelta(days=8))
    rss = ("<rss><channel>"
           "<item><title>Five lessons from migrating a legacy core</title><link>https://example.invalid/blog/1</link>"
           "<description>Our partner network and hiring plans helped</description><pubDate>Mon, 15 Dec 2026 09:00:00 GMT</pubDate></item>"
           "<item><title>Example opens a new office in Berlin</title><link>https://example.invalid/news/2</link>"
           "<description>x</description><pubDate>Mon, 15 Dec 2026 10:00:00 GMT</pubDate></item>"
           "</channel></rss>")
    comps = [c for c in cw.tracked(conn, lean=True) if c["key"] == key]
    feeds(conn, comps, lambda u: rss, NOW)
    heads = [r["headline"] for r in conn.execute("SELECT headline FROM competitor_moves WHERE competitor_key=%s AND added_by='collector:feed'", (key,))]
    assert heads == ["Example opens a new office in Berlin"]
