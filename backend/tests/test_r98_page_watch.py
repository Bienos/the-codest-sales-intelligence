"""Watching every ICP company's own pages item by item: discovery (home page, sitemap, feeds, career sites), the item diff (baseline,
new, unchanged, reordered, the first-check 30-day rule), careers-page adverts feeding the hiring rules, news items going to reading,
the new-company hook, the failure pause, politeness, and that nothing is fetched for companies outside the ICP. Sites are FAKES; all
names are synthetic; nothing here reads the internet, calls Exa or calls the AI."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import httpx

from ri.sources import page_items, scan_rotation
from ri.sources.account_scan import PoliteClient, discover, parse_page, run_scan, sitemap_sections
from ri.sources.registry import seed_registry

NOW = datetime.now(timezone.utc).replace(microsecond=0)
D = "synthbank.example"


def day(n: int) -> str:
    return (NOW - timedelta(days=n)).strftime("%Y-%m-%d")


HOME = """<html><head><link rel="alternate" type="application/rss+xml" href="/blog/feed.xml"></head><body>
<nav><a href="/about">About us</a></nav><main>
<a href="/careers/">Careers</a><a href="/newsroom/">Press</a><a href="/blog/">Blog</a><a href="/investors/">Investors</a>
<a href="https://other.example/news/">not ours</a></main></body></html>"""
CAREERS = """<html><body><main><h1>Open roles</h1><ul>
<li><a href="/careers/jobs/101-senior-java-engineer">Senior Java Engineer</a> <span>London</span></li>
<li><a href="/careers/jobs/102-product-owner">Product Owner, Payments</a> <span>Berlin</span></li>
<li><a href="/careers/benefits">Benefits</a></li><li><a href="/careers/life">Life at Synth Bank</a></li>
<li><a href="https://jobs.lever.co/synthbank">All jobs on Lever</a></li>
<li><a href="https://synthbank.softgarden.io/en/vacancies">Vacancies in Germany</a></li>
</ul></main></body></html>"""
NEWSROOM = f"""<html><body><main><div class="list">
<article><time datetime="{day(3)}"></time><h2><a href="/newsroom/synth-bank-selects-core-platform">Synth Bank selects a new core banking platform</a></h2></article>
<article><time datetime="{day(90)}"></time><h2><a href="/newsroom/synth-bank-annual-results-2025">Synth Bank publishes its annual results for 2025</a></h2></article>
<article><h2><a href="/newsroom/synth-bank-opens-office">Synth Bank opens a new office in Warsaw</a></h2></article>
</div></main></body></html>"""
RSS = (f"<rss><channel><item><title>How we migrated our payments platform to Kafka</title><link>https://{D}/blog/kafka</link><guid>b1</guid>"
       f"<pubDate>{(NOW - timedelta(days=5)).strftime('%a, %d %b %Y %H:%M:%S +0000')}</pubDate><description>Engineering story.</description></item>"
       f"<item><title>Our design system, two years on</title><link>https://{D}/blog/design</link><guid>b2</guid>"
       f"<pubDate>{(NOW - timedelta(days=60)).strftime('%a, %d %b %Y %H:%M:%S +0000')}</pubDate><description>Design story.</description></item></channel></rss>")


def site(pages: dict[str, str], log: list[str] | None = None, robots: str | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        u = request.url
        if log is not None:
            log.append(f"{u.host}{u.path}")
        if u.path == "/robots.txt":
            return httpx.Response(200, text=robots) if robots else httpx.Response(404)
        key = f"{u.host}{u.path}"
        if key in pages:
            body = pages[key]
            return httpx.Response(200, text=body, headers={"content-type": "application/rss+xml" if body.lstrip().startswith("<rss") else "text/html"})
        if u.host in ("api.lever.co",):
            return httpx.Response(200, json=[])
        return httpx.Response(404)
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def world() -> dict[str, str]:
    return {f"{D}/": HOME, f"{D}/careers/": CAREERS, f"{D}/newsroom/": NEWSROOM, f"{D}/blog/": "<html><body>Blog</body></html>",
            f"{D}/investors/": "<html><body><a href='/investors/reports/q3-2026-interim-report.pdf'>Interim report for the third quarter 2026</a></body></html>",
            f"{D}/blog/feed.xml": RSS}


def org(conn, name="Synth Bank AG", domain=D, segment="Banking", **kw) -> str:
    cols = {"display_name": name, "canonical_domain": domain, "country_code": "GB", "segment": segment, "entity_type": "company", **kw}
    names = ", ".join(cols)
    oid = str(conn.execute(f"insert into organizations({names}) values ({', '.join(['%s'] * len(cols))}) returning id", list(cols.values())).fetchone()["id"])   # noqa: S608
    conn.commit()
    return oid


def settled(conn, oid: str) -> str:
    """A company whose pages were looked for already (so a scan reads the endpoints the test made and looks for nothing else)."""
    conn.execute("insert into page_watch_discovery(organization_id, discovered_at) values (%s, now())", (oid,))
    for fam in ("newsroom", "jobs", "procurement"):
        conn.execute("insert into account_source_coverage(organization_id, source_family, coverage_state) values (%s,%s,'monitored_healthy')", (oid, fam))
    conn.commit()
    return oid


# ------------------------------------------------------------------ discovery
def test_discovery_finds_careers_newsroom_blog_investor_feed_and_career_systems_from_the_home_page():
    log: list[str] = []
    out = asyncio.run(discover(site(world(), log), D))
    eps = {(e["kind"], e["url"], e["provider"]) for e in out["endpoints"]}
    assert ("careers", f"https://{D}/careers/", None) in eps
    assert ("newsroom", f"https://{D}/newsroom/", None) in eps
    assert ("blog", f"https://{D}/blog/", None) in eps
    assert ("investor", f"https://{D}/investors/", None) in eps
    assert ("feed", f"https://{D}/blog/feed.xml", "Blog") in eps
    assert ("careers", "https://synthbank.softgarden.io/en/vacancies", "softgarden") in eps           # a career site on a provider's host: watched as a careers page
    assert ("job_board", "https://jobs.lever.co/synthbank", "lever") in eps                         # an ATS linked from the careers page: read through its interface
    assert not any("other.example" in u for _, u, _ in eps)
    assert f"{D}/sitemap.xml" not in log                                                            # every section was linked: no sitemap read


def test_the_sitemap_fills_in_sections_the_home_page_does_not_link():
    sm = f"""<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>https://{D}/en/careers/</loc></url><url><loc>https://{D}/en/careers/some-long-job-title-123</loc></url>
      <url><loc>https://{D}/investor-relations/</loc></url><url><loc>https://{D}/news/</loc></url><url><loc>https://{D}/news/2026/a/b/c</loc></url>
      <url><loc>https://other.example/careers/</loc></url></urlset>"""
    sec = sitemap_sections(sm, D)
    assert sec["careers"] == [f"https://{D}/en/careers/"] and sec["investor"] == [f"https://{D}/investor-relations/"] and sec["news"] == [f"https://{D}/news/"]
    pages = {f"{D}/": "<html><body><a href='/about'>About</a></body></html>", f"{D}/sitemap.xml": sm,
             f"{D}/en/careers/": "<html><body>Jobs</body></html>", f"{D}/news/": "<html><body>News</body></html>"}
    out = asyncio.run(discover(site(pages), D))
    kinds = {(e["kind"], e["url"]) for e in out["endpoints"]}
    assert ("careers", f"https://{D}/en/careers/") in kinds and ("investor", f"https://{D}/investor-relations/") in kinds and ("newsroom", f"https://{D}/news/") in kinds


def test_a_sitemap_index_is_followed_once_and_robots_txt_is_honoured():
    index = f"""<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><sitemap><loc>https://{D}/post-sitemap.xml</loc></sitemap>
      <sitemap><loc>https://{D}/page-sitemap.xml</loc></sitemap></sitemapindex>"""
    child = f"""<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://{D}/karriere/</loc></url></urlset>"""
    log: list[str] = []
    pages = {f"{D}/": "<html></html>", f"{D}/sitemap.xml": index, f"{D}/page-sitemap.xml": child, f"{D}/karriere/": "<html>Jobs</html>"}
    out = asyncio.run(discover(site(pages, log), D))
    assert ("careers", f"https://{D}/karriere/") in {(e["kind"], e["url"]) for e in out["endpoints"]}
    assert f"{D}/post-sitemap.xml" not in log                                                       # the page sitemap, not the posts
    blocked: list[str] = []
    asyncio.run(discover(site(pages, blocked, robots="User-agent: *\nDisallow: /sitemap.xml\nDisallow: /page-sitemap.xml"), D))
    assert f"{D}/sitemap.xml" not in blocked and f"{D}/page-sitemap.xml" not in blocked


def test_career_sites_and_investor_pages_are_recognised_from_links():
    f = parse_page('<a href="https://career5.successfactors.eu/career?company=synth">Jobs</a><a href="/en/investors/">IR</a><a href="https://ir.synthbank.example/">IR</a>',
                   f"https://{D}/", D)
    assert f["career_sites"] == [("successfactors", "https://career5.successfactors.eu/career?company=synth")]
    assert f["investor"] == [f"https://{D}/en/investors/", "https://ir.synthbank.example/"]


# ------------------------------------------------------------------ items and the diff
def test_items_are_read_from_lists_with_titles_and_dates_and_navigation_is_left_out():
    jobs = page_items.extract_items(CAREERS, f"https://{D}/careers/", "careers", D)
    assert [j["title"] for j in jobs] == ["Senior Java Engineer", "Product Owner, Payments"]       # not Benefits, not the Lever or softgarden links
    news = page_items.extract_items(NEWSROOM, f"https://{D}/newsroom/", "newsroom", D)
    assert [n["title"] for n in news][0] == "Synth Bank selects a new core banking platform"
    assert news[0]["published_at"].date() == (NOW - timedelta(days=3)).date() and news[2]["published_at"] is None
    readmore = '<article><h3>Synth Bank wins a payments award</h3><p>12 March 2026</p><a href="/news/award?utm_source=x">Read more</a></article>'
    got = page_items.extract_items(readmore, f"https://{D}/news/", "newsroom", D)
    assert got[0]["title"] == "Synth Bank wins a payments award" and got[0]["published_at"] == datetime(2026, 3, 12, tzinfo=timezone.utc)
    assert page_items.norm_url("https://www.Synthbank.example/news/award/?utm_source=x&b=2&a=1#top") == "https://synthbank.example/news/award?a=1&b=2"
    assert page_items.fingerprint("https://synthbank.example/x/?utm_medium=y", "Title  ") == page_items.fingerprint("http://www.synthbank.example/x", "title")


def _endpoint(conn, oid, kind, url, **kw):
    cols = {"organization_id": oid, "kind": kind, "url": url, **kw}
    return dict(conn.execute(f"insert into account_endpoints({', '.join(cols)}) values ({', '.join(['%s'] * len(cols))}) returning *", list(cols.values())).fetchone())   # noqa: S608


def test_diff_takes_a_baseline_then_reports_only_new_items_and_ignores_reordering(conn):
    oid = org(conn)
    ep = _endpoint(conn, oid, "newsroom", f"https://{D}/newsroom/")
    items = page_items.extract_items(NEWSROOM, ep["url"], "newsroom", D)
    first = page_items.diff(conn, ep, items, NOW)
    assert first["first_scan"] and [i["title"] for i in first["new"]] == ["Synth Bank selects a new core banking platform"]   # only the item dated within 30 days
    assert conn.execute("select count(*) c from endpoint_items where endpoint_id=%s and baseline", (ep["id"],)).fetchone()["c"] == 2
    ep = dict(conn.execute("select * from account_endpoints where id=%s", (ep["id"],)).fetchone())
    assert ep["baseline_at"] == NOW and ep["last_new_item_at"] == NOW
    assert page_items.diff(conn, ep, items, NOW + timedelta(days=1))["new"] == []                  # unchanged page
    assert page_items.diff(conn, ep, list(reversed(items)), NOW + timedelta(days=2))["new"] == []  # reordered page
    later = items + [{"url": f"https://{D}/newsroom/synth-bank-hires-cto", "title": "Synth Bank appoints a new chief technology officer", "published_at": None}]
    later[-1]["fp"] = page_items.fingerprint(later[-1]["url"], later[-1]["title"])
    out = page_items.diff(conn, ep, later, NOW + timedelta(days=3))
    assert [i["title"] for i in out["new"]] == ["Synth Bank appoints a new chief technology officer"]   # undated, but not the first check: new
    assert page_items.diff(conn, ep, [], NOW + timedelta(days=4))["gone"] == []                     # an empty read proves nothing


def test_first_check_counts_only_items_dated_within_30_days():
    assert page_items.counts_as_new(True, NOW - timedelta(days=29), NOW)
    assert not page_items.counts_as_new(True, NOW - timedelta(days=31), NOW)
    assert not page_items.counts_as_new(True, None, NOW)
    assert page_items.counts_as_new(False, None, NOW) and page_items.counts_as_new(False, NOW - timedelta(days=400), NOW)
    assert page_items.is_first_scan({"kind": "careers", "last_success_at": NOW}) and not page_items.is_first_scan({"kind": "feed", "last_success_at": NOW})


# ------------------------------------------------------------------ the scan: adverts, posts, feeds
def test_careers_page_adverts_become_job_postings_and_only_new_engineering_roles_make_hiring_findings(conn):
    seed_registry(conn)
    oid = org(conn)
    _endpoint(conn, oid, "careers", f"https://{D}/careers/")
    conn.execute("insert into page_watch_discovery(organization_id, discovered_at) values (%s, now())", (oid,))
    for fam in ("newsroom", "jobs", "procurement"):
        conn.execute("insert into account_source_coverage(organization_id, source_family, coverage_state) values (%s,%s,'monitored_healthy')", (oid, fam))
    conn.commit()
    pages = world()
    out = run_scan(conn, oid, client=site(pages), now=NOW)
    assert out["status"] == "ok"
    jobs = conn.execute("select * from job_postings where organization_id=%s and provider='careers_page' order by title", (oid,)).fetchall()
    assert [j["title"] for j in jobs] == ["Product Owner, Payments", "Senior Java Engineer"] and all(j["open_status"] == "open" for j in jobs)
    assert conn.execute("select count(*) c from events where subject_org_id=%s", (oid,)).fetchone()["c"] == 0      # the baseline: no findings
    assert conn.execute("select count(*) c from account_endpoints where organization_id=%s and kind='job_board'", (oid,)).fetchone()["c"] == 1   # Lever found on the page
    pages[f"{D}/careers/"] = CAREERS.replace("<li><a href=\"/careers/benefits\">",
                                             '<li><a href="/careers/jobs/103-senior-python-engineer">Senior Python Engineer (AWS)</a></li><li><a href="/careers/benefits">')
    out2 = run_scan(conn, oid, client=site(pages), now=NOW + timedelta(days=3))
    ev = conn.execute("select * from events where subject_org_id=%s", (oid,)).fetchall()
    assert len(ev) == 1 and ev[0]["event_type"] == "engineering_job_opened" and ev[0]["attrs"]["title"] == "Senior Python Engineer (AWS)"
    assert ev[0]["attrs"]["provider"] == "careers_page" and ev[0]["verification_status"] == "verified" and "aws" in ev[0]["attrs"]["tech_keywords"]
    assert out2["job_changes"] == 1
    ep = conn.execute("select * from account_endpoints where organization_id=%s and kind='careers'", (oid,)).fetchone()
    assert ep["docs_seen"] == 3 and ep["last_new_item_at"] == NOW + timedelta(days=3) and "1 new of 3" in ep["last_detail"]
    # the advert disappears: closed only after two successful checks in a row without it
    pages[f"{D}/careers/"] = CAREERS
    run_scan(conn, oid, client=site(pages), now=NOW + timedelta(days=6))
    assert conn.execute("select open_status from job_postings where title like 'Senior Python%%'").fetchone()["open_status"] == "open"
    run_scan(conn, oid, client=site(pages), now=NOW + timedelta(days=9))
    assert conn.execute("select open_status from job_postings where title like 'Senior Python%%'").fetchone()["open_status"] == "closed"
    assert conn.execute("select count(*) c from events where subject_org_id=%s and event_type='job_closed'", (oid,)).fetchone()["c"] == 1


def test_news_items_and_feed_items_go_to_reading_only_when_new_and_the_first_check_does_not_flood(conn):
    seed_registry(conn)
    oid = settled(conn, org(conn))
    news = _endpoint(conn, oid, "newsroom", f"https://{D}/newsroom/")
    feed = _endpoint(conn, oid, "feed", f"https://{D}/blog/feed.xml")
    conn.commit()
    out = run_scan(conn, oid, client=site(world()), now=NOW, force_discover=False)
    assert out["documents"] == 2                                                                     # one press item (3 days old) and one feed item (5 days old)
    pending = conn.execute("select title, raw_meta from source_documents where raw_meta->>'pending_extraction'='true' order by title").fetchall()
    assert [p["title"] for p in pending] == ["How we migrated our payments platform to Kafka", "Synth Bank selects a new core banking platform"]
    assert next(p for p in pending if p["title"].startswith("Synth"))["raw_meta"]["page_item"] == "newsroom"
    assert conn.execute("select raw_meta->>'triage' t from source_documents where title like 'Our design system%%'").fetchone()["t"] == "baseline"
    again = run_scan(conn, oid, client=site(world()), now=NOW + timedelta(days=1))
    assert again["documents"] == 0                                                                    # nothing new: nothing to read
    recent = page_items.watched_pages(conn, oid, NOW + timedelta(days=1))
    assert {r["title"] for r in recent["recent"]} == {"How we migrated our payments platform to Kafka", "Synth Bank selects a new core banking platform"}
    assert recent["summary"]["posts_7d"] == 2 and recent["summary"]["roles_7d"] == 0
    assert {i["kind"] for i in recent["items"]} >= {"newsroom", "feed"} and news and feed


def test_a_page_item_already_read_from_the_feed_is_not_read_again(conn):
    seed_registry(conn)
    oid = settled(conn, org(conn))
    _endpoint(conn, oid, "feed", f"https://{D}/blog/feed.xml")
    _endpoint(conn, oid, "blog", f"https://{D}/blog/", baseline_at=NOW - timedelta(days=10))
    pages = world()
    pages[f"{D}/blog/"] = f"<html><body><article><h2><a href='https://{D}/blog/kafka'>How we migrated our payments platform to Kafka</a></h2></article></body></html>"
    conn.commit()
    run_scan(conn, oid, client=site(pages), now=NOW)
    assert conn.execute("select count(*) c from source_documents where canonical_url=%s", (f"https://{D}/blog/kafka",)).fetchone()["c"] == 1
    item = conn.execute("select i.* from endpoint_items i join account_endpoints e on e.id=i.endpoint_id where e.kind='blog'").fetchone()
    assert item["document_id"] is not None and not item["baseline"]


def test_a_page_with_no_readable_list_is_watched_as_a_whole_as_before(conn):
    seed_registry(conn)
    oid = settled(conn, org(conn))
    _endpoint(conn, oid, "careers", f"https://{D}/careers/")
    pages = {f"{D}/careers/": "<html><body><div id='app'>Loading our open roles. Please enable JavaScript to see them all here.</div></body></html>"}
    conn.commit()
    out = run_scan(conn, oid, client=site(pages), now=NOW)
    assert out["documents"] == 1 and "watched as a whole" in conn.execute("select last_detail from account_endpoints").fetchone()["last_detail"]
    assert run_scan(conn, oid, client=site(pages), now=NOW + timedelta(days=1))["documents"] == 0


def test_a_job_boards_first_read_keeps_old_adverts_as_the_baseline(conn):
    seed_registry(conn)
    oid = settled(conn, org(conn))
    _endpoint(conn, oid, "job_board", "https://boards.greenhouse.io/synthbank", provider="greenhouse", board="synthbank")
    conn.commit()
    gh = {"jobs": [{"id": 1, "title": "Senior Java Engineer", "location": {"name": "London"}, "updated_at": NOW.isoformat(), "first_published": (NOW - timedelta(days=90)).isoformat(),
                    "absolute_url": "https://boards.greenhouse.io/synthbank/jobs/1", "content": "Java", "departments": [{"name": "Engineering"}]},
                   {"id": 2, "title": "Backend Engineer, Payments", "location": {"name": "London"}, "updated_at": NOW.isoformat(), "first_published": (NOW - timedelta(days=4)).isoformat(),
                    "absolute_url": "https://boards.greenhouse.io/synthbank/jobs/2", "content": "Kotlin", "departments": [{"name": "Engineering"}]}]}
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=gh) if r.url.host == "boards-api.greenhouse.io" else httpx.Response(404)))
    run_scan(conn, oid, client=client, now=NOW)
    titles = [r["attrs"]["title"] for r in conn.execute("select attrs from events where subject_org_id=%s and event_type='engineering_job_opened'", (oid,))]
    assert titles == ["Backend Engineer, Payments"]                                                  # the 90-day-old advert is stored, not news
    assert conn.execute("select count(*) c from job_postings where organization_id=%s", (oid,)).fetchone()["c"] == 2
    assert page_items.watched_pages(conn, oid, NOW)["summary"]["roles_7d"] == 1


# ------------------------------------------------------------------ failures, politeness, who is watched
def test_an_endpoint_that_failed_five_times_in_a_row_rests_for_14_days(conn):
    seed_registry(conn)
    oid = settled(conn, org(conn))
    _endpoint(conn, oid, "newsroom", f"https://{D}/newsroom/", fail_streak=5, last_scanned_at=NOW - timedelta(days=2), last_status="failed")
    log: list[str] = []
    conn.commit()
    out = run_scan(conn, oid, client=site({}, log), now=NOW)
    assert out["paused"] == 1 and out["scanned"] == 0 and log == []
    out = run_scan(conn, oid, client=site({}, log), now=NOW + timedelta(days=11))      # 13 days after its last failed check
    assert log == []
    out = run_scan(conn, oid, client=site({}, log), now=NOW + timedelta(days=15))                   # tried again: still failing
    assert log and conn.execute("select fail_streak from account_endpoints").fetchone()["fail_streak"] == 6
    run_scan(conn, oid, client=site(world()), now=NOW + timedelta(days=30))
    assert conn.execute("select fail_streak, last_status from account_endpoints").fetchone() == {"fail_streak": 0, "last_status": "ok"}


def test_the_background_check_fetches_nothing_for_sellers_public_bodies_or_companies_outside_the_icp(conn):
    def boom(request):
        raise AssertionError(f"no request may be made: {request.url}")
    client = httpx.AsyncClient(transport=httpx.MockTransport(boom))
    seller = org(conn, "Nearshore Code House", "codehouse.example", "Software house")
    public = org(conn, "Synth City Council", "council.example", "Banking", entity_type="public_body")
    other = org(conn, "Synth Bakery Ltd", "bakery.example", "Food production")
    state = org(conn, "Synth State Bank", "statebank.example", "Banking", company_ownership="state_owned")
    for oid in (seller, public, other, state):
        assert run_scan(conn, oid, client=client, require_icp=True)["status"] == "skipped_not_icp"
        assert not scan_rotation.queue_new_company(conn, oid)
    assert conn.execute("select count(*) c from jobs").fetchone()["c"] == 0


def test_polite_client_waits_between_requests_to_the_same_host(monkeypatch):
    waits: list[float] = []

    async def fake_sleep(s):
        waits.append(s)
    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    inner = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, text="ok")))
    pc = PoliteClient(inner, min_interval=1.0)

    async def go():
        await pc.get("https://a.example/1")
        await pc.get("https://b.example/1")
        await pc.get("https://a.example/2")
    asyncio.run(go())
    assert len(waits) == 1 and 0.5 < waits[0] <= 1.0


# ------------------------------------------------------------------ new companies
def test_a_new_icp_company_gets_its_first_look_queued_once(conn):
    oid = org(conn)
    assert scan_rotation.queue_new_company(conn, oid)
    assert not scan_rotation.queue_new_company(conn, oid)                                           # a scan is waiting: not doubled
    job = conn.execute("select * from jobs where kind=%s", (scan_rotation.KIND,)).fetchone()
    assert job["idempotency_key"] == f"page-watch-new:{oid}" and job["payload"]["rotation"] is True and job["payload"]["new_company"] is True
    looked = org(conn, "Synth Looked Bank", "looked.example")
    conn.execute("insert into page_watch_discovery(organization_id) values (%s)", (looked,))
    assert not scan_rotation.queue_new_company(conn, looked)                                         # its pages were already looked for
    nosite = org(conn, "Synth No Site Bank", None)
    assert not scan_rotation.queue_new_company(conn, nosite)


def test_company_facts_finding_the_website_queues_the_first_look(conn):
    from ri.research.company_facts import record
    oid = org(conn, "Synth Fintech Bank", None)
    fact = {"website": {"value": "synthfintech.example", "url": "https://synthfintech.example/about", "quote": "synthfintech.example"}}
    record(conn, oid, fact, {}, "found", NOW)
    assert conn.execute("select count(*) c from jobs where idempotency_key=%s", (f"page-watch-new:{oid}",)).fetchone()["c"] == 1


def test_a_pipedrive_organisation_newly_linked_to_a_company_queues_its_first_look(conn):
    from ri.crm.pipedrive import upsert_org
    oid = org(conn)
    assert upsert_org(conn, {"id": 4242, "name": "Synth Bank AG", "website": f"https://{D}"}) == "linked"
    assert conn.execute("select count(*) c from jobs where idempotency_key=%s", (f"page-watch-new:{oid}",)).fetchone()["c"] == 1
    upsert_org(conn, {"id": 4242, "name": "Synth Bank AG", "website": f"https://{D}"})                # the next sync: already linked, nothing more
    assert conn.execute("select count(*) c from jobs").fetchone()["c"] == 1


def test_every_place_that_adds_or_links_a_company_calls_the_hook():
    from pathlib import Path

    import ri
    root = Path(ri.__file__).parent
    for f in ("sheets/reconcile.py", "identity/review.py", "identity/discovery.py", "research/company_facts.py", "crm/pipedrive.py"):
        assert "queue_new_company(" in (root / f).read_text(), f


def test_the_rotation_puts_never_checked_companies_first_and_counts_all_watched_companies(conn):
    old = org(conn, "Synth Old Bank", "old.example", list_eligibility="Eligible")
    _endpoint(conn, old, "careers", "https://old.example/careers", last_scanned_at=NOW - timedelta(days=20))
    new = org(conn, "Synth New Fintech", "newfin.example", "Fintech")
    out = scan_rotation.schedule(conn, NOW, scan_rotation.Limits(per_day=100, per_run=100, max_queued=100))
    order = [str(r["payload"]["organization_id"]) for r in conn.execute("select payload from jobs where kind=%s order by run_after, id", (scan_rotation.KIND,))]
    assert set(order) == {old, new} and out["targets_total"] == 2 and out["targets_checked"] == 1
