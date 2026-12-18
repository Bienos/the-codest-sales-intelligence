"""Which web search research and discovery use: Exa, or Claude web search in Exa's place (``research.claude_search``).

``RI_WEB_SEARCH`` = ``exa`` | ``claude``; when it is not set, ``RI_COMPETITOR_SEARCH`` decides (the switch competitor news has used since
11 Dec 2026), so one setting moves everything. Claude web search books to its own monthly dollar cap (``RI_CLAUDE_SEARCH_MONTHLY_CAP_USD``,
budget provider ``claude_search``); Exa to the Exa cap. People search and the champion re-check look up LinkedIn profile pages, which Claude
web search does not reach: they stay on Exa whatever this says.
"""
from __future__ import annotations

import os
from typing import Any, Callable

from ..db import Conn

CLAUDE_EST_COST = 0.03          # reserved per Claude web search: $0.01 for the search and the tokens (settled at the real cost)


def choice() -> str:
    v = (os.environ.get("RI_WEB_SEARCH") or os.environ.get("RI_COMPETITOR_SEARCH") or "exa").strip().lower()
    return "claude" if v == "claude" else "exa"


def budget_provider() -> str:
    """The provider_budgets row the chosen search books to."""
    return "claude_search" if choice() == "claude" else "exa"


def claude_cap() -> float:
    return float(os.environ.get("RI_CLAUDE_SEARCH_MONTHLY_CAP_USD", "0") or 0)


def ready(st: Any) -> bool:
    """Whether the chosen search has its key and a budget in this process."""
    if choice() == "claude":
        return bool(getattr(st, "anthropic_api_key", None)) and claude_cap() > 0
    return bool(getattr(st, "exa_api_key", None)) and float(getattr(st, "exa_monthly_cap_usd", 0) or 0) > 0


def web_search(conn: Conn, st: Any) -> tuple[Callable[[dict[str, Any]], Any], str, float | None] | None:
    """(post, budget provider, reservation per search or None for the caller's own) for the chosen search, with its monthly cap set;
    None when it is not set up. ``post`` takes an Exa search body and answers in Exa's shape whichever search runs."""
    from .. import budget, usage
    if not ready(st):
        return None
    if choice() == "claude":
        from ..config import LIST_PRICES
        from .claude_search import claude_post
        budget.set_cap(conn, "claude_search", "monthly", usage.period_now(), claude_cap(), "usd")
        model = os.environ.get("RI_CLAUDE_SEARCH_MODEL") or st.anthropic_model
        prices = LIST_PRICES.get(model, (st.anthropic_price_in_per_mtok or 0.10, st.anthropic_price_out_per_mtok or 0.50))
        return claude_post(st.anthropic_api_key, model, prices), "claude_search", CLAUDE_EST_COST
    from .exa_search import exa_post
    budget.set_cap(conn, "exa", "monthly", usage.period_now(), st.exa_monthly_cap_usd, "usd")
    return exa_post(st.exa_api_key), "exa", None
