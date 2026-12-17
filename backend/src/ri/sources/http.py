"""Shared async HTTP helper: timeout, bounded retry budget, Retry-After, error classification, secret-safe logging."""
from __future__ import annotations

import asyncio
import re
from typing import Any

import httpx

from .base import (AccessDenied, AuthError, BillingError, ConnectorError, EgressBlocked, NotFound, RateLimited, SchemaDrift, ServerError,
                   TlsInvalid, TransientError)

UA = "CodestSalesOS/0.1 (+contact: sales-intelligence@thecodest.co)"
RATE_LIMIT_MAX_WAIT = 30.0          # a page that answers 429 is retried once when the provider asks us to wait at most this long
RATE_LIMIT_DEFAULT_WAIT = 10.0      # used when a 429 carries no Retry-After header
_NO_HOST = re.compile(r"name or service not known|nodename nor servname|getaddrinfo failed|no address associated|name resolution|"
                      r"host does not resolve|errno -2\]|errno -5\]|errno 8\]|errno 11001\]", re.I)
_BAD_CERT = re.compile(r"certificate_verify_failed|certificate has expired|certificate verify failed|hostname mismatch|self[- ]signed certificate", re.I)


def transport_error(exc: Exception) -> ConnectorError:
    """What a connection that never got an answer means for the job. A host that does not resolve, or a certificate that is expired or
    for another name, fails the same way every time: permanent for that address (NotFound, TlsInvalid), so it is not retried for a week.
    A timeout, a reset or a refused connection may pass: TransientError, retried with backoff. Neither holds a whole lane: the lanes that
    stop after repeated failures (the research sprint) count neither (``jobs.errors``)."""
    text = f"{type(exc).__name__}: {exc} {exc.__cause__ or ''} {exc.__context__ or ''}"
    if _BAD_CERT.search(text):
        return TlsInvalid(f"the site's certificate is not valid (expired or for another name): {exc}"[:300])
    if isinstance(exc, httpx.ConnectError) and _NO_HOST.search(text):
        return NotFound(f"host does not resolve: {exc}"[:300])
    return TransientError(f"{type(exc).__name__}: {exc}")


def retry_after_seconds(value: str | None) -> float | None:
    """Retry-After is either a number of seconds or an HTTP date."""
    if not value:
        return None
    v = value.strip()
    if v.isdigit():
        return float(v)
    try:
        from datetime import datetime, timezone
        from email.utils import parsedate_to_datetime
        return max(0.0, (parsedate_to_datetime(v) - datetime.now(timezone.utc)).total_seconds())
    except (TypeError, ValueError, IndexError):
        return None


# Anthropic: a self-set limit answers 400 "You have reached your specified API usage limits"; the tier cap answers 429 enforced_spend_limit_reached.
BILLING_WORDS = r"credit balance|credits? limit|out of credits?|billing|insufficient (funds|credits?)|payment required|quota exceeded|usage limits?|spend(ing)? limit"
SPEND_LIMIT_429 = r"enforced_spend_limit|spend(ing)? limit|usage limits?"


def classify(resp: httpx.Response) -> None:
    s = resp.status_code
    if s < 400 or s == 304:
        return
    if s == 401:
        raise AuthError("401 unauthorized", status=s)
    if s == 403:
        # the sandbox/egress proxy answers 403 with an [agent-proxy] marker; real provider denial otherwise
        if "agent proxy" in resp.text[:300].lower():
            raise EgressBlocked("egress proxy refused host", status=s)
        raise AccessDenied("403 forbidden", status=s)
    if s == 404:
        raise NotFound("404 not found", status=s)
    if s == 429:
        try:
            if re.search(SPEND_LIMIT_429, resp.text[:400], re.I):   # a spend cap, not a pace: retrying fails until someone raises it
                raise BillingError(f"provider billing: {resp.text[:240]}", status=s)
        except BillingError:
            raise
        except Exception:  # noqa: BLE001  (a streaming response that was not read)
            pass
        raise RateLimited("429 rate limited", retry_after=retry_after_seconds(resp.headers.get("Retry-After")), status=s)
    if s >= 500:
        raise ServerError(f"{s} server error", status=s)
    body = ""
    try:
        body = resp.text[:240].replace("\n", " ")        # providers explain 4xx errors in the body; keep it so failures are diagnosable
    except Exception:  # noqa: BLE001  (a streaming response that was not read)
        pass
    # 402 is "payment required" by definition (Exa answers it with "You have exceeded your credits limit"); a 400 only when it says so
    if s == 402 or (s == 400 and re.search(BILLING_WORDS, body, re.I)):
        raise BillingError(f"provider billing: {body}", status=s)
    raise SchemaDrift(f"unexpected status {s}" + (f": {body}" if body else ""), status=s)


async def request_json(client: httpx.AsyncClient, method: str, url: str, *, retries: int = 2, backoff: float = 0.5,
                       sleep: Any = None, wait_rate_limit: bool = True, **kw: Any) -> Any:
    """Retries transient classes inside the call (timeouts, resets, 5xx) with growing pauses. A 429 that asks for a short wait (Retry-After
    up to RATE_LIMIT_MAX_WAIT, or no header: RATE_LIMIT_DEFAULT_WAIT) is waited out and tried again within the same retry budget; a longer
    wait, or a 429 on the last attempt, is raised with its Retry-After for the job layer to schedule. A host that does not resolve or an
    invalid certificate is raised at once (permanent for that address). Auth and other refusals propagate unchanged."""
    sleep = sleep or asyncio.sleep
    last: Exception | None = None
    extra_headers = kw.pop("headers", {})
    for attempt in range(retries + 1):
        pause = backoff * (2 ** attempt)
        try:
            resp = await client.request(method, url, headers={"User-Agent": UA, **extra_headers}, **kw)
            classify(resp)
            try:
                return resp.json()
            except ValueError as exc:
                raise SchemaDrift("response was not JSON") from exc
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last = transport_error(exc)
            if not isinstance(last, TransientError):
                raise last from exc
        except ServerError as exc:
            last = exc
        except RateLimited as exc:
            wait = RATE_LIMIT_DEFAULT_WAIT if exc.retry_after is None else exc.retry_after
            if not wait_rate_limit or attempt >= retries or wait > RATE_LIMIT_MAX_WAIT:
                raise
            last, pause = exc, max(wait, pause)
        if attempt < retries:
            await sleep(pause)
    assert last is not None
    raise last


async def request_json_patient(client: httpx.AsyncClient, method: str, url: str, *, sleep=asyncio.sleep,
                               max_wait: float = RATE_LIMIT_MAX_WAIT, **kw: Any) -> Any:
    """request_json, but a 429 that asks for a short wait (Retry-After up to `max_wait`, or no header at all) is waited out and the
    same request is tried ONCE more, so a paged run does not stop halfway. A longer wait, or a second 429, is raised for the job layer."""
    try:
        return await request_json(client, method, url, sleep=sleep, wait_rate_limit=False, **kw)
    except RateLimited as exc:
        wait = RATE_LIMIT_DEFAULT_WAIT if exc.retry_after is None else exc.retry_after
        if wait > max_wait:
            raise
        await sleep(wait)
    return await request_json(client, method, url, sleep=sleep, wait_rate_limit=False, **kw)
