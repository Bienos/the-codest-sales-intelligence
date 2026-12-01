"""1 Dec 2026, production: 21 jobs dead-lettered as "429 rate limited", six ConnectTimeouts, five hosts that do not resolve and two expired
certificates. A 429 is waited out (Retry-After honoured) and gets extra attempts; a timeout is retried; a host that does not resolve or
an invalid certificate is permanent for that address at once and never holds a lane. No network: every response is a fake transport."""
from __future__ import annotations

import asyncio
import ssl

import httpx
import pytest

from ri.jobs import errors, queue
from ri.sources.base import NotFound, RateLimited, ServerError, TlsInvalid, TransientError
from ri.sources.http import request_json, transport_error


def _client(responses):
    calls = []

    def handler(request):
        calls.append(str(request.url))
        r = responses[min(len(calls) - 1, len(responses) - 1)]
        if isinstance(r, Exception):
            raise r
        return r
    return httpx.AsyncClient(transport=httpx.MockTransport(handler)), calls


def _run(client, **kw):
    slept: list[float] = []

    async def sleep(s):
        slept.append(s)

    async def go():
        async with client as c:
            return await request_json(c, "GET", "https://api.example/x", sleep=sleep, **kw)
    return asyncio.run(go()), slept


def test_a_short_429_is_waited_out_honouring_retry_after_and_then_succeeds():
    client, calls = _client([httpx.Response(429, headers={"Retry-After": "7"}), httpx.Response(200, json={"ok": 1})])
    out, slept = _run(client)
    assert out == {"ok": 1} and len(calls) == 2 and slept == [7.0]


def test_a_long_429_is_raised_with_its_retry_after_for_the_queue():
    client, calls = _client([httpx.Response(429, headers={"Retry-After": "600"})])
    with pytest.raises(RateLimited) as e:
        _run(client)
    assert e.value.retry_after == 600.0 and len(calls) == 1


def test_a_timeout_is_retried_and_a_host_that_does_not_resolve_is_not():
    client, calls = _client([httpx.ConnectTimeout("timed out"), httpx.Response(200, json={"ok": 2})])
    assert _run(client)[0] == {"ok": 2} and len(calls) == 2
    client, calls = _client([httpx.ConnectError("[Errno -2] Name or service not known")])
    with pytest.raises(NotFound):
        _run(client)
    assert len(calls) == 1


def test_an_expired_certificate_is_permanent_for_that_address():
    e = transport_error(httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: certificate has expired (_ssl.c:1006)"))
    assert isinstance(e, TlsInvalid) and e.error_class == "tls_invalid" and "tls_invalid" in queue.PERMANENT
    inner = httpx.ConnectError("connect failed")
    inner.__cause__ = ssl.SSLCertVerificationError("certificate has expired")
    assert isinstance(transport_error(inner), TlsInvalid)
    assert isinstance(transport_error(httpx.ReadTimeout("slow")), TransientError)


def test_the_queue_gives_a_429_more_attempts_and_waits_as_long_as_asked(conn):
    jid, _ = queue.enqueue(conn, "k", {"a": 1}, idempotency_key="rl1", max_attempts=2)
    seen = []
    for _ in range(2 + queue.RATE_LIMIT_GRACE):
        job = queue.claim(conn, "w")
        assert job is not None
        seen.append(queue.fail(conn, job, RateLimited("429 rate limited", retry_after=900)))
        row = conn.execute("select extract(epoch from run_after - now()) as wait from jobs where id=%s", (jid,)).fetchone()
        if seen[-1] == "retryable_failed":
            assert float(row["wait"]) >= 890          # never sooner than the provider asked
        conn.execute("update jobs set run_after=now() where id=%s", (jid,))
    assert seen == ["retryable_failed"] * (1 + queue.RATE_LIMIT_GRACE) + ["permanent_failed"]


def test_a_server_error_still_stops_at_the_jobs_own_limit(conn):
    queue.enqueue(conn, "k", {"a": 2}, idempotency_key="se1", max_attempts=1)
    job = queue.claim(conn, "w")
    assert queue.fail(conn, job, ServerError("503")) == "permanent_failed"


@pytest.mark.parametrize("cls, text, holds", [
    ("rate_limited", None, False), (None, "JobError: 429 rate limited", False), (None, "TransientError: ConnectTimeout: timed out", False),
    (None, "ServerError: 502 server error", False), ("not_found", None, False), (None, "host does not resolve: x.example", False),
    ("tls_invalid", None, False), (None, "Exa refused the API key. Check EXA_API_KEY.", True), ("auth", None, True),
    (None, "The Exa account is out of credit.", True)])
def test_which_failures_hold_a_lane(cls, text, holds):
    assert errors.holds_a_lane(cls, text) is holds
