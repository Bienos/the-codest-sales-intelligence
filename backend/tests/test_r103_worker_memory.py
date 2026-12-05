"""The 5 Dec 2026 worker crash loop: one company's 147 MB sitemap file ran the 512 MB worker out of memory, and the queue took the job back
every 5 minutes for ever. A scan never holds a huge response whole, and a job that already used its attempts is not taken back.
All data here is SYNTHETIC."""
import asyncio
import gzip

import httpx
import pytest

from ri.jobs import queue
from ri.sources import account_scan, safe


def _client(monkeypatch, handler):
    async def ok(_url):
        return None
    monkeypatch.setattr("ri.verify.fetch.assert_public", ok)
    monkeypatch.setattr(safe, "public_client", lambda timeout=30, **kw: httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    return safe.SafeClient()


def test_a_response_past_the_cap_is_refused_not_held(monkeypatch):
    big = b"<urlset>" + b"x" * 3_000_000 + b"</urlset>"
    c = _client(monkeypatch, lambda req: httpx.Response(200, content=big, headers={"content-type": "application/xml"}))
    with pytest.raises(safe.ResponseTooLarge):
        asyncio.run(c.get("https://big.example.invalid/sitemap.xml", max_bytes=1_000_000))
    r = asyncio.run(c.get("https://big.example.invalid/sitemap.xml", max_bytes=5_000_000))
    assert r.status_code == 200 and len(r.content) == len(big)


def test_a_small_page_reads_as_before_including_gzip_and_redirects(monkeypatch):
    html = "<html><body>Carriere é</body></html>"

    def handler(req):
        if req.url.path == "/old":
            return httpx.Response(301, headers={"location": "/new"})
        return httpx.Response(200, content=gzip.compress(html.encode()), headers={"content-encoding": "gzip", "content-type": "text/html; charset=utf-8"})
    c = _client(monkeypatch, handler)
    r = asyncio.run(c.get("https://site.example.invalid/old", follow_redirects=True, max_bytes=1_000_000))
    assert r.status_code == 200 and r.text == html and str(r.url).endswith("/new")


def test_a_gzip_bomb_counts_by_its_decoded_size(monkeypatch):
    bomb = gzip.compress(b"0" * 20_000_000)
    assert len(bomb) < 100_000
    c = _client(monkeypatch, lambda req: httpx.Response(200, content=bomb, headers={"content-encoding": "gzip"}))
    with pytest.raises(safe.ResponseTooLarge):
        asyncio.run(c.get("https://bomb.example.invalid/", max_bytes=2_000_000))


def test_the_scan_client_applies_the_cap_and_a_too_large_sitemap_is_unreadable_not_fatal(monkeypatch):
    monkeypatch.setenv("RI_SCAN_MAX_BYTES", "1000000")
    assert account_scan.scan_max_bytes() == 1_000_000
    big = b"y" * 2_000_000
    inner = _client(monkeypatch, lambda req: httpx.Response(200, content=big))
    polite = account_scan.PoliteClient(inner, min_interval=0)
    page, _ = asyncio.run(account_scan._get_page(polite, account_scan.RobotsCache(), "https://huge.example.invalid/products.xml"))
    assert page is None                                                          # "cannot be read", the scan goes on with its other pages


def test_a_job_that_used_its_attempts_is_not_taken_back_after_its_worker_dies(conn):
    jid, _ = queue.enqueue(conn, "account_scan_background", {"organization_id": "00000000-0000-0000-0000-000000000001"}, max_attempts=2)
    conn.commit()
    for attempt in (1, 2):
        job = queue.claim(conn, "w1", ["account_scan_background"])
        conn.commit()
        assert job and str(job["id"]) == jid and job["attempts"] == attempt
        conn.execute("update jobs set lease_expires_at = now() - interval '1 minute' where id=%s", (jid,))       # the worker died: lease ran out
        conn.commit()
        if attempt == 1:
            continue
    assert queue.claim(conn, "w2", ["account_scan_background"]) is None          # attempts used up: not claimed a third time
    conn.commit()
    row = conn.execute("select status, last_error_class from jobs where id=%s", (jid,)).fetchone()
    assert row["status"] == "permanent_failed" and row["last_error_class"] == "timeout"
    assert conn.execute("select count(*) n from dead_letters where job_id=%s", (jid,)).fetchone()["n"] == 1
    assert queue.expire_exhausted(conn) == 0                                      # nothing left to expire


def test_a_page_refused_for_size_is_listed_in_the_scan_notes(monkeypatch):
    monkeypatch.setenv("RI_SCAN_MAX_BYTES", "1000000")
    inner = _client(monkeypatch, lambda req: httpx.Response(200, content=b"y" * 2_000_000))
    polite = account_scan.PoliteClient(inner, min_interval=0)
    asyncio.run(account_scan._get_page(polite, account_scan.RobotsCache(), "https://huge.example.invalid/products.xml"))
    assert "https://huge.example.invalid/products.xml" in polite.over_cap


def test_the_self_test_flags_a_job_ended_because_its_worker_vanished(conn):
    from ri import canary
    assert "worker_lost_jobs" not in {b["code"] for b in canary.run_checks(conn)}
    jid, _ = queue.enqueue(conn, "account_scan_background", {"organization_id": "00000000-0000-0000-0000-000000000001"}, max_attempts=1)
    conn.commit()
    assert queue.claim(conn, "w1", ["account_scan_background"])
    conn.execute("update jobs set lease_expires_at = now() - interval '1 minute' where id=%s", (jid,))
    conn.commit()
    assert queue.expire_exhausted(conn) == 1
    conn.commit()
    assert "worker_lost_jobs" in {b["code"] for b in canary.run_checks(conn)}
