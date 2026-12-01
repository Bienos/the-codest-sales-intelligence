"""A model answer cut off at the length limit, or empty, is asked ONCE more before it fails (production, 7 days to 1 Dec 2026: 32 tender
summary runs cut off at 12,000 tokens, 11 at 4,000, 9 empty answers). The retry asks for a compact answer, a cut-off one with half as much
room again; each try reserves its own tokens. No network: the Anthropic call is a fake."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from ri import budget, usage
from ri.jobs import modelcall
from ri.jobs.modelcall import COMPACT, ModelAnswerError, make_call, retry_limit
from ri.sources import http as http_mod

ST = SimpleNamespace(anthropic_api_key="test-key", anthropic_price_in_per_mtok=1.0, anthropic_price_out_per_mtok=5.0)


def _answers(monkeypatch, answers):
    seen = []

    async def fake(client, method, url, **kw):
        seen.append({"max_tokens": kw["json"]["max_tokens"], "system": kw["json"]["system"]})
        stop, text = answers[min(len(seen) - 1, len(answers) - 1)]
        return {"content": [{"type": "text", "text": text}], "stop_reason": stop, "usage": {"input_tokens": 100, "output_tokens": 50}}
    monkeypatch.setattr(http_mod, "request_json", fake)
    return seen


def _call(conn, **kw):
    budget.set_cap(conn, "anthropic", "monthly", usage.period_now(), 10_000_000, "tokens")
    return make_call(conn, ST, org_id=None, operation="test", key_prefix="t", models=["m"], max_tokens=4000, **kw)


def test_a_cut_off_answer_is_asked_once_more_with_more_room_and_a_compact_request(conn, monkeypatch):
    seen = _answers(monkeypatch, [("max_tokens", '{"items": [{"id"'), ("end_turn", '{"items":[]}')])
    text, tin, tout, model = asyncio.run(_call(conn)("SYSTEM", "user"))
    assert text == '{"items":[]}' and model == "m"
    assert [s["max_tokens"] for s in seen] == [4000, retry_limit(4000)] and retry_limit(4000) == 6000
    assert seen[0]["system"] == "SYSTEM" and seen[1]["system"] == "SYSTEM" + COMPACT
    left = conn.execute("select reserved from provider_budgets where provider='anthropic'").fetchone()["reserved"]
    assert float(left) == 0                       # the first try's reservation was released, the second's settled


def test_an_empty_answer_is_asked_once_more_with_the_same_room(conn, monkeypatch):
    seen = _answers(monkeypatch, [("end_turn", "  "), ("end_turn", '{"ok": true}')])
    assert asyncio.run(_call(conn)("S", "u"))[0] == '{"ok": true}'
    assert [s["max_tokens"] for s in seen] == [4000, 4000]


def test_a_second_cut_off_fails_so_the_caller_can_split_its_batch(conn, monkeypatch):
    seen = _answers(monkeypatch, [("max_tokens", "{")])
    with pytest.raises(ModelAnswerError, match="cut off at the length limit \\(6000 tokens\\)"):
        asyncio.run(_call(conn)("S", "u"))
    assert len(seen) == 2


def test_a_refusal_is_not_asked_again_and_retry_can_be_switched_off(conn, monkeypatch):
    seen = _answers(monkeypatch, [("refusal", "no")])
    with pytest.raises(ModelAnswerError, match="declined"):
        asyncio.run(_call(conn)("S", "u"))
    assert len(seen) == 1
    seen = _answers(monkeypatch, [("max_tokens", "{")])
    with pytest.raises(ModelAnswerError):
        asyncio.run(_call(conn, retry=False)("S", "u"))
    assert len(seen) == 1


def test_the_retry_room_is_sensible():
    assert retry_limit(12000) == 18000 and retry_limit(700) == 1700 and retry_limit(30000) == modelcall.RETRY_CEILING


def test_the_callers_ask_for_compact_answers_and_have_sensible_limits():
    from ri import tender_summary as ts
    from ri.events import fit
    assert "compact" in ts.SYSTEM and ts.BATCH == 6 and ts.MAX_TOKENS == 12000
    assert "compact" in fit.SYSTEM and fit.MAX_TOKENS == 8000
