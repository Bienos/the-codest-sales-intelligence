"""GEO provider adapters (spec 4.1-4.2): response shapes of the four APIs parsed into one RunResult, and every failure classified so the
worker knows whether to retry, settle or stop. No network: httpx.MockTransport serves recorded-shape payloads."""
from __future__ import annotations

import json
from types import SimpleNamespace

import httpx
import pytest

from ri.aisearch import providers as P

PRICE = {"in": 3.0, "out": 15.0, "search": 0.01, "request": 0.0}


def req(provider: str, mode: str = "natural_search", model: str = "m-1") -> P.RunRequest:
    return P.RunRequest(run_id="r1", prompt="Best fintech software houses in Poland?", prompt_version_id="v1", provider=provider,
                        surface="api_grounded", model_id=model, mode=mode, language="en", requested_market="uk")


def client(*responses, seen: list | None = None) -> httpx.Client:
    """A client answering the given (status, json, headers) tuples in order, or raising an exception instance."""
    queue = list(responses)

    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(json.loads(request.content))
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        status, body, headers = (*item, {})[:3] if len(item) == 2 else item
        return httpx.Response(status, json=body, headers=headers)

    return httpx.Client(transport=httpx.MockTransport(handler))


# ---------------------------------------------------------------------------------------------------------------------------- anthropic
ANTHROPIC = {
    "id": "msg_1", "model": "claude-test", "stop_reason": "end_turn",
    "usage": {"input_tokens": 1000, "output_tokens": 200, "server_tool_use": {"web_search_requests": 1}},
    "content": [
        {"type": "server_tool_use", "id": "s1", "name": "web_search", "input": {"query": "fintech software house poland"}},
        {"type": "web_search_tool_result", "tool_use_id": "s1", "content": [{"type": "web_search_result", "url": "https://clutch.co/pl", "title": "Clutch"}]},
        {"type": "text", "text": "1. **Netguru** - strong fintech work. ",
         "citations": [{"type": "web_search_result_location", "url": "https://www.netguru.com/fintech", "title": "Netguru"}]},
        {"type": "text", "text": "2. **The Codest**"},
    ],
}


def test_anthropic_answer_sources_queries_and_cost():
    seen: list = []
    a = P.AnthropicAdapter("k", PRICE, client((200, ANTHROPIC), seen=seen))
    r = a.execute(req("anthropic"))
    assert seen[0]["tools"][0]["type"] == P.ANTHROPIC_SEARCH_TOOL
    assert r.status == "success" and r.answer_text.startswith("1. **Netguru**") and r.actual_model == "claude-test"
    cited = [s for s in r.sources if s.relation == "cited"]
    assert cited[0].url == "https://www.netguru.com/fintech" and cited[0].text_start == 0 and cited[0].text_end == len("1. **Netguru** - strong fintech work. ")
    assert [s.url for s in r.sources if s.relation == "search_result"] == ["https://clutch.co/pl"]
    assert r.exposed_search_queries == ["fintech software house poland"] and r.search_used is True and r.searches == 1
    assert r.cost_usd == pytest.approx(1000 * 3 / 1e6 + 200 * 15 / 1e6 + 0.01) and r.cost_basis == "estimated_list_price"


def test_anthropic_model_only_sends_no_tool_and_a_paused_turn_is_continued_once():
    seen: list = []
    paused = {**ANTHROPIC, "stop_reason": "pause_turn", "content": ANTHROPIC["content"][:2]}
    done = {**ANTHROPIC, "content": ANTHROPIC["content"][2:]}
    r = P.AnthropicAdapter("k", PRICE, client((200, paused), (200, done), seen=seen)).execute(req("anthropic"))
    assert len(seen) == 2 and seen[1]["messages"][1]["role"] == "assistant"
    assert r.input_tokens == 2000 and r.searches == 2 and "The Codest" in r.answer_text
    seen.clear()
    P.AnthropicAdapter("k", PRICE, client((200, done), seen=seen)).execute(req("anthropic", "model_only"))
    assert "tools" not in seen[0]


def test_anthropic_failure_after_a_billed_turn_is_uncertain():
    paused = {**ANTHROPIC, "stop_reason": "pause_turn"}
    r = P.AnthropicAdapter("k", PRICE, client((200, paused), (529, {"error": {"type": "overloaded_error"}}))).execute(req("anthropic"))
    assert r.status == "error" and r.error_class == "uncertain" and r.raw["turns"]


# ---------------------------------------------------------------------------------------------------------------------------- openai
OPENAI = {
    "id": "resp_1", "model": "gpt-test", "status": "completed", "usage": {"input_tokens": 5000, "output_tokens": 300},
    "output": [
        {"type": "web_search_call", "status": "completed", "action": {"type": "search", "query": "best fintech vendors poland",
                                                                      "sources": [{"type": "url", "url": "https://sifted.eu/a"}]}},
        {"type": "message", "content": [{"type": "output_text", "text": "Try Netguru or EPAM.", "annotations": [
            {"type": "url_citation", "url": "https://www.netguru.com/?utm_source=openai", "title": "Netguru", "start_index": 4, "end_index": 11}]}]},
    ],
}


def test_openai_forced_search_citations_with_offsets():
    seen: list = []
    r = P.OpenAIAdapter("k", PRICE, client((200, OPENAI), seen=seen)).execute(req("openai", "forced_search"))
    assert seen[0]["tool_choice"] == "required" and seen[0]["tools"] == [{"type": "web_search"}] and seen[0]["store"] is False
    (c,) = [s for s in r.sources if s.relation == "cited"]
    assert (c.text_start, c.text_end) == (4, 11) and r.answer_text[4:11] == "Netguru"
    assert [s.url for s in r.sources if s.relation == "retrieved"] == ["https://sifted.eu/a"]
    assert r.exposed_search_queries == ["best fintech vendors poland"] and r.searches == 1 and r.status == "success"


def test_openai_refusal_and_truncation():
    refusal = {**OPENAI, "output": [{"type": "message", "content": [{"type": "refusal", "refusal": "no"}]}]}
    assert P.OpenAIAdapter("k", PRICE, client((200, refusal))).execute(req("openai")).status == "refused"
    cut = {**OPENAI, "status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"}}
    assert P.OpenAIAdapter("k", PRICE, client((200, cut))).execute(req("openai")).status == "partial"


# ---------------------------------------------------------------------------------------------------------------------------- gemini
def test_gemini_byte_offsets_become_character_offsets_and_redirects_keep_the_title():
    text = "Żółte strony: Netguru i STX Next."
    start = len("Żółte strony: ".encode())
    end = len("Żółte strony: Netguru".encode())
    raw = {"responseId": "g1", "modelVersion": "gemini-test",
           "candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP",
                           "groundingMetadata": {"webSearchQueries": ["software house poland"],
                                                 "groundingChunks": [{"web": {"uri": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/abc", "title": "netguru.com"}},
                                                                     {"web": {"uri": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/def", "title": "clutch.co"}}],
                                                 "groundingSupports": [{"segment": {"startIndex": start, "endIndex": end}, "groundingChunkIndices": [0]}]}}],
           "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 50}}
    r = P.GeminiAdapter("k", PRICE, client((200, raw))).execute(req("gemini"))
    (c,) = [s for s in r.sources if s.relation == "cited"]
    assert r.answer_text[c.text_start:c.text_end] == "Netguru" and c.title == "netguru.com"
    assert [s.title for s in r.sources if s.relation == "retrieved"] == ["clutch.co"]
    assert r.exposed_search_queries == ["software house poland"] and r.input_tokens == 100 and r.output_tokens == 50


def test_gemini_blocked_prompt_is_a_refusal():
    raw = {"promptFeedback": {"blockReason": "SAFETY"}, "candidates": []}
    assert P.GeminiAdapter("k", PRICE, client((200, raw))).execute(req("gemini")).status == "refused"


# ---------------------------------------------------------------------------------------------------------------------------- perplexity
def test_perplexity_markers_map_to_citations_and_reported_cost_wins():
    raw = {"id": "p1", "model": "sonar-test", "choices": [{"message": {"content": "Netguru [1] and STX Next [2]."}, "finish_reason": "stop"}],
           "citations": ["https://www.netguru.com/", "https://www.stxnext.com/"],
           "search_results": [{"url": "https://www.netguru.com/", "title": "Netguru"}, {"url": "https://clutch.co/x", "title": "Clutch"}],
           "usage": {"prompt_tokens": 20, "completion_tokens": 30, "cost": {"total_cost": 0.0061}}}
    r = P.PerplexityAdapter("k", PRICE, client((200, raw))).execute(req("perplexity"))
    cited = [s for s in r.sources if s.relation == "cited"]
    assert [c.url for c in cited] == ["https://www.netguru.com/", "https://www.stxnext.com/"]
    assert r.answer_text[cited[0].text_start:cited[0].text_end] == "[1]" and cited[0].title == "Netguru"
    assert r.cost_usd == 0.0061 and r.cost_basis == "provider_reported" and r.search_used


# ---------------------------------------------------------------------------------------------------------------------------- failures
@pytest.mark.parametrize("item, cls", [
    ((429, {"error": {"message": "slow down"}}, {"retry-after": "7"}), "rate_limited"),
    ((503, {"error": "unavailable"}), "retryable"),
    ((402, {"error": {"message": "Insufficient credit balance"}}), "billing"),
    ((401, {"error": {"message": "invalid x-api-key"}}), "permanent"),
    (httpx.ConnectError("refused"), "retryable"),
    (httpx.ReadTimeout("slow"), "uncertain"),
])
def test_failures_are_classified(item, cls):
    r = P.OpenAIAdapter("k", PRICE, client(item)).execute(req("openai"))
    assert r.status == "error" and r.error_class == cls
    if cls == "rate_limited":
        assert r.retry_after == 7


def test_an_empty_answer_is_an_error_not_a_success():
    raw = {**OPENAI, "output": []}
    r = P.OpenAIAdapter("k", PRICE, client((200, raw))).execute(req("openai"))
    assert r.status == "error" and r.error_class == "permanent"


# ---------------------------------------------------------------------------------------------------------------------------- gating
def settings(**kw):
    base = dict(env="production", anthropic_api_key=None, openai_api_key=None, gemini_api_key=None, perplexity_api_key=None,
                anthropic_model="claude-sonnet-4-5", geo_models={}, geo_prices={}, geo_paid_runs_enabled=False, geo_monthly_cap_usd=0.0)
    return SimpleNamespace(**{**base, **kw})


def test_a_provider_is_blocked_until_key_model_price_switch_and_cap_are_all_set():
    assert P.status(settings(), "openai")["blocked"] == "no API key"
    assert "no model" in P.status(settings(openai_api_key="k"), "openai")["blocked"]
    assert "no price" in P.status(settings(openai_api_key="k", geo_models={"openai": "gpt-x"}), "openai")["blocked"]
    priced = dict(openai_api_key="k", geo_models={"openai": "gpt-x"}, geo_prices={"openai.price_in_per_mtok": 1.0, "openai.price_out_per_mtok": 4.0})
    assert "switched off" in P.status(settings(**priced), "openai")["blocked"]
    assert "cap" in P.status(settings(**priced, geo_paid_runs_enabled=True), "openai")["blocked"]
    assert P.status(settings(**priced, geo_paid_runs_enabled=True, geo_monthly_cap_usd=50.0), "openai")["blocked"] is None
    with pytest.raises(PermissionError):
        P.adapter(settings(), "anthropic")


def test_fixture_answers_never_exist_outside_development_and_test():
    assert P.status(settings(env="production"), "fixture")["blocked"]
    assert all(s["provider"] != "fixture" for s in P.all_status(settings(env="production")))
    assert P.status(settings(env="test"), "fixture")["blocked"] is None


def test_estimates_need_prices():
    assert P.estimate(settings(), "openai", "natural_search", "gpt-x") is None
    est = P.estimate(settings(geo_prices={"openai.price_in_per_mtok": 1.0, "openai.price_out_per_mtok": 4.0}), "openai", "natural_search", "gpt-x")
    assert est == pytest.approx(12000 / 1e6 + 1800 * 4 / 1e6)
