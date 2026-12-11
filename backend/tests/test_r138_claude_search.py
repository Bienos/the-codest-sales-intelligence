"""Claude web search as a stand-in for Exa: Exa-shaped answers, page text only from Claude's citations, dates only when readable,
errors classified, cost from the answer's usage, booked to its own budget. Synthetic pages; no network."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest

from ri import budget, usage
from ri.research.claude_search import TOOL, WEB_SEARCH_USD, page_date, request_body, to_exa
from ri.research.exa_search import ExaSearcher, ExaStopped
from ri.sources.base import BillingError, RateLimited, SchemaDrift

NOW = datetime(2026, 12, 11, 12, tzinfo=timezone.utc)
PRICES = (0.10, 0.50)


def answer(results=None, citations=None, error=None, searches=1, tin=2000, tout=300):
    content = [{"type": "server_tool_use", "id": "s1", "name": "web_search", "input": {"query": "q"}},
               {"type": "web_search_tool_result", "tool_use_id": "s1", "content": error if error else (results or [])}]
    if citations:
        content.append({"type": "text", "text": "x", "citations": citations})
    return {"content": content, "usage": {"input_tokens": tin, "output_tokens": tout, "server_tool_use": {"web_search_requests": searches}}}


R1 = {"type": "web_search_result", "url": "https://acme.example/news/win", "title": "Acme wins bank deal", "page_age": "December 2, 2026", "encrypted_content": "zz"}
R2 = {"type": "web_search_result", "url": "https://old.example/a", "title": "Old", "page_age": "2025-01-05", "encrypted_content": "zz"}
R3 = {"type": "web_search_result", "url": "https://clutch.co/profile/acme", "title": "Acme on Clutch", "page_age": None, "encrypted_content": "zz"}
R4 = {"type": "web_search_result", "url": "https://undated.example/", "title": "Undated", "encrypted_content": "zz"}
CIT = [{"type": "web_search_result_location", "url": "https://acme.example/news/win", "title": "Acme wins bank deal", "cited_text": "Acme signed a five-year contract.", "encrypted_index": "e"},
       {"type": "web_search_result_location", "url": "https://acme.example/news/win", "title": "Acme wins bank deal", "cited_text": "Acme signed a five-year contract.", "encrypted_index": "e"}]


def test_the_request_is_one_basic_search_with_exclusions_and_the_window_in_words():
    b = request_body({"query": "Acme software company news", "numResults": 8, "startPublishedDate": "2026-11-01T00:00:00.000Z",
                      "excludeDomains": ["clutch.co"], "category": "company"}, "claude-haiku-5-5")
    tool = b["tools"][0]
    assert tool == {"type": TOOL, "name": "web_search", "max_uses": 1, "blocked_domains": ["clutch.co"]}
    text = b["messages"][0]["content"]
    assert "Acme software company news" in text and "2026-11-01" in text and "homepages of companies" in text
    assert b["model"] == "claude-haiku-5-5" and "allowed_domains" not in tool


def test_text_is_only_what_claude_quoted_dates_only_when_readable_and_old_or_excluded_pages_dropped():
    body = {"query": "q", "numResults": 8, "startPublishedDate": "2026-11-01T00:00:00.000Z", "excludeDomains": ["clutch.co"],
            "contents": {"text": {"maxCharacters": 1500}}}
    out = to_exa(answer([R1, R2, R3, R4], CIT), body, PRICES, NOW)
    by = {r["url"]: r for r in out["results"]}
    assert set(by) == {"https://acme.example/news/win", "https://undated.example/"}       # R2 before the window, R3 excluded
    assert by["https://acme.example/news/win"]["text"] == "Acme signed a five-year contract."  # verbatim citation, once
    assert by["https://acme.example/news/win"]["publishedDate"] == "2026-12-02"
    assert by["https://undated.example/"] == {"url": "https://undated.example/", "title": "Undated", "publishedDate": None, "text": ""}


def test_cost_is_the_search_plus_tokens_at_list_price():
    out = to_exa(answer([R1], CIT, tin=2000, tout=400), {"query": "q"}, PRICES, NOW)
    assert out["costDollars"]["total"] == pytest.approx(WEB_SEARCH_USD + 2000 / 1e6 * 0.10 + 400 / 1e6 * 0.50)


@pytest.mark.parametrize("code,exc", [("too_many_requests", RateLimited), ("invalid_input", SchemaDrift)])
def test_a_search_error_object_is_raised_as_a_classified_error(code, exc):
    with pytest.raises(exc):
        to_exa(answer(error={"type": "web_search_tool_result_error", "error_code": code}), {"query": "q"}, PRICES, NOW)


def test_page_dates():
    assert page_date("3 days ago", NOW) == "2026-12-08"
    assert page_date("30 Nov 2026", NOW) == "2026-11-30"
    assert page_date("Sep. 4, 2026", NOW) == "2026-09-04"
    assert page_date("recently", NOW) is None and page_date(None, NOW) is None


def test_searcher_books_claude_search_to_its_own_budget_and_usage(conn):
    budget.set_cap(conn, "claude_search", "monthly", usage.period_now(), 5.0, "usd")
    conn.commit()

    async def post(body):
        return to_exa(answer([R1], CIT), body, PRICES, NOW)
    s = ExaSearcher(conn, post=post, operation="competitor_news", ref_type="t", ref_id="1", est_cost=0.03, provider="claude_search")
    pages = s.search("competitor_news:acme", {"query": "Acme news"})
    assert [p["url"] for p in pages] == ["https://acme.example/news/win"] and pages[0]["published"] == "2026-12-02"
    row = conn.execute("SELECT provider, status, cost_usd FROM provider_usage ORDER BY id DESC LIMIT 1").fetchone()
    assert row["provider"] == "claude_search" and row["status"] == "ok" and float(row["cost_usd"]) > 0
    b = conn.execute("SELECT spent, reserved FROM provider_budgets WHERE provider='claude_search'").fetchone()
    assert float(b["spent"]) == pytest.approx(float(row["cost_usd"])) and float(b["reserved"]) == 0


def test_out_of_credit_stops_with_the_anthropic_reason(conn):
    budget.set_cap(conn, "claude_search", "monthly", usage.period_now(), 5.0, "usd")
    conn.commit()

    async def post(body):
        raise BillingError("provider billing: credit balance is too low", status=400)
    s = ExaSearcher(conn, post=post, operation="competitor_news", ref_type="t", ref_id="1", provider="claude_search", run=asyncio.run)
    with pytest.raises(ExaStopped) as e:
        s.search("p", {"query": "q"})
    assert e.value.error_class == "provider_billing" and "Anthropic" in str(e.value)
    assert float(conn.execute("SELECT reserved FROM provider_budgets WHERE provider='claude_search'").fetchone()["reserved"]) == 0


def test_the_competitor_search_switch_needs_a_key_and_a_cap(conn, monkeypatch):
    from ri.jobs import handlers
    monkeypatch.setenv("RI_COMPETITOR_SEARCH", "claude")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-not-a-key")
    monkeypatch.delenv("RI_CLAUDE_SEARCH_MONTHLY_CAP_USD", raising=False)
    assert handlers.competitor_search(conn, "t", "1") is None                          # no cap: off, nothing is sent
    monkeypatch.setenv("RI_CLAUDE_SEARCH_MONTHLY_CAP_USD", "3")
    assert callable(handlers.competitor_search(conn, "t", "1"))
    cap = conn.execute("SELECT cap, unit FROM provider_budgets WHERE provider='claude_search'").fetchone()
    assert float(cap["cap"]) == 3 and cap["unit"] == "usd"


def test_a_news_page_without_a_date_makes_no_move(conn):
    """Claude search often has no date for a page; the news check must not date such a page with the day it was found."""
    from datetime import datetime, timezone

    from ri import competitor_watch as cw
    from ri import competitors as ct
    ct.load_seed(conn)
    firm = [c for c in cw.tracked(conn, lean=True) if c["tier"] == 1][0]
    now = datetime(2026, 12, 11, 6, tzinfo=timezone.utc)
    pages = [{"url": "https://news.example.com/a", "title": f"{firm['name']} opens an office in London", "text": "opens an office in London"},
             {"url": "https://news.example.com/b", "title": f"{firm['name']} acquires a data firm", "text": "acquires a data firm",
              "published": "2026-12-03T00:00:00Z"}]
    out = cw.news(conn, [firm], lambda purpose, body: pages, now)
    rows = conn.execute("select happened_on, source_url from competitor_moves where competitor_key=%s and added_by='collector:news'", (firm["key"],)).fetchall()
    assert out["news_candidates"] == 1 and [(r["happened_on"], r["source_url"]) for r in rows] == [("2026-12-03", "https://news.example.com/b")]
