"""Failure classes for the digest speed fixes (17 Dec 2026): code bugs fail once, spend caps stop a provider, never retried as a pause."""
import httpx
import psycopg
import pytest

from ri.aisearch.providers import _http_error
from ri.jobs.queue import JobError, error_class_of
from ri.sources.base import BillingError, RateLimited
from ri.sources.http import classify


def test_code_bugs_are_permanent_and_unknown_errors_stay_transient():
    assert error_class_of(psycopg.ProgrammingError("Explicit commit() forbidden within a Transaction context")) == "code_error"
    assert error_class_of(KeyError("x")) == "code_error" and error_class_of(AttributeError("y")) == "code_error"
    assert error_class_of(OSError("connection reset")) == "transient_network"
    assert error_class_of(JobError("out of credit", "provider_billing")) == "provider_billing"   # an explicit class always wins


def _resp(status: int, text: str) -> httpx.Response:
    return httpx.Response(status, text=text, request=httpx.Request("POST", "https://api.example.test/v1/messages"))


def test_anthropic_spend_limits_are_billing_not_drift_or_rate_limit():
    with pytest.raises(BillingError):
        classify(_resp(400, '{"error":{"message":"You have reached your specified API usage limits."}}'))
    with pytest.raises(BillingError):
        classify(_resp(429, '{"error":{"type":"enforced_spend_limit_reached"}}'))
    with pytest.raises(RateLimited):
        classify(_resp(429, '{"error":{"type":"rate_limit_error"}}'))          # an ordinary 429 is still a pause


def test_geo_provider_errors_treat_spend_caps_as_billing():
    class Req:
        run_id = "r1"
    assert _http_error(Req(), 429, {"error": "enforced_spend_limit_reached"}, None, None).error_class == "billing"
    assert _http_error(Req(), 400, {"error": "You have reached your specified API usage limits"}, None, None).error_class == "billing"
    assert _http_error(Req(), 429, {"error": "rate limited"}, None, None).error_class == "rate_limited"


def test_people_autosearch_runs_without_a_wrapping_transaction():
    from ri.jobs.handlers import build_handlers
    h = build_handlers(connector_factory=lambda sid: None)
    assert getattr(h["people_autosearch"], "own_transactions", False)    # its run() commits before the Apollo call
