"""Claude web search in Exa's place for research and discovery (ri.research.web_search). From 10 Dec 2026 the Exa account was out of credit
and every Exa search failed; competitor news already used Claude web search. One setting now moves the rest. Nothing leaves the machine;
names are invented."""
from __future__ import annotations

from types import SimpleNamespace

from ri import budget, usage
from ri.research import web_search as ws
from ri.research.claude_search import request_body
from ri.sources.exa import ExaClient

from test_r47_discovery_coverage import mk_target, run

ST = SimpleNamespace(anthropic_api_key="sk-test", anthropic_model="claude-test", anthropic_price_in_per_mtok=1.0, anthropic_price_out_per_mtok=5.0,
                     exa_api_key="exa-test", exa_monthly_cap_usd=40.0)


def test_one_setting_chooses_the_search_and_the_competitor_switch_counts(monkeypatch):
    monkeypatch.delenv("RI_WEB_SEARCH", raising=False)
    monkeypatch.delenv("RI_COMPETITOR_SEARCH", raising=False)
    assert ws.choice() == "exa" and ws.budget_provider() == "exa"
    monkeypatch.setenv("RI_COMPETITOR_SEARCH", "claude")                 # what production already sets for competitor news
    assert ws.choice() == "claude" and ws.budget_provider() == "claude_search"
    monkeypatch.setenv("RI_WEB_SEARCH", "exa")                           # its own setting wins
    assert ws.choice() == "exa"


def test_claude_search_needs_its_key_and_budget_and_books_to_its_own_cap(conn, monkeypatch):
    monkeypatch.setenv("RI_WEB_SEARCH", "claude")
    monkeypatch.setenv("RI_CLAUDE_SEARCH_MONTHLY_CAP_USD", "0")
    assert ws.web_search(conn, ST) is None                               # no budget: nothing searches
    monkeypatch.setenv("RI_CLAUDE_SEARCH_MONTHLY_CAP_USD", "25")
    post, provider, est = ws.web_search(conn, ST)
    assert provider == "claude_search" and est == ws.CLAUDE_EST_COST and callable(post)
    cap = conn.execute("SELECT cap FROM provider_budgets WHERE provider='claude_search' AND kind='monthly' AND period=%s", (usage.period_now(),)).fetchone()
    assert float(cap["cap"]) == 25


def test_research_readiness_follows_the_chosen_search(monkeypatch):
    from ri.research.exa_search import configured
    monkeypatch.setenv("RI_WEB_SEARCH", "claude")
    monkeypatch.setenv("RI_CLAUDE_SEARCH_MONTHLY_CAP_USD", "25")
    no_exa = SimpleNamespace(**{**vars(ST), "exa_api_key": None, "exa_monthly_cap_usd": 0})
    assert configured(no_exa)["ready"]                                    # Exa out of the picture: research still runs
    monkeypatch.setenv("RI_CLAUDE_SEARCH_MONTHLY_CAP_USD", "0")
    assert not configured(no_exa)["ready"] and "RI_CLAUDE_SEARCH_MONTHLY_CAP_USD" in configured(no_exa)["note"]


def test_a_search_kept_to_named_sites_stays_on_them():
    tool = request_body({"query": "supplier portal invitation", "includeDomains": ["portal.example"], "excludeDomains": ["x.example"]}, "m")["tools"][0]
    assert tool["allowed_domains"] == ["portal.example"] and "blocked_domains" not in tool        # the API takes one or the other


def test_discovery_with_claude_search_books_to_the_claude_budget_not_exa(conn):
    budget.set_cap(conn, "claude_search", "monthly", usage.period_now(), 10.0, "usd")
    budget.set_cap(conn, "anthropic", "monthly", usage.period_now(), 1_000_000, "tokens")
    mk_target(conn, "Fjordline Bank", "NO")
    conn.commit()
    asked = []

    async def post(body):                                                 # Claude web search answering in Exa's shape
        asked.append(body)
        return {"results": [{"url": "https://news.invalid/fjordline/1", "title": "Fjordline Bank picks a core platform", "publishedDate": "2026-11-20"}],
                "costDollars": {"total": 0.012}}
    out = run(conn, ExaClient(None, None, post=post, provider="claude_search"), coverage_searches=1)
    assert out["searches"] == 1 and asked and asked[0]["query"]
    rows = {r["provider"]: float(r["spent"]) for r in conn.execute("SELECT provider, spent FROM provider_budgets WHERE period=%s", (usage.period_now(),))}
    assert rows["claude_search"] == 0.012 and rows.get("exa", 0.0) == 0.0
    rec = conn.execute("SELECT provider, status FROM provider_usage WHERE operation='search'").fetchall()
    assert [(r["provider"], r["status"]) for r in rec] == [("claude_search", "ok")]
