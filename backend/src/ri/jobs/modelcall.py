"""One budget-gated model call: reserve tokens first, settle with the real count, release on failure, record usage. Tries the preferred model, then the fallback.

With `schema`, the answer is constrained to that JSON schema (structured output), so it always parses: the long research answers copy
excerpts from web pages full of quotes and accents, and free-written JSON broke on them. A model that refuses the schema (HTTP 400) is asked
once more without it, and the caller's tolerant parser takes over."""
from __future__ import annotations

from typing import Any, Awaitable, Callable

from .. import budget, usage
from ..config import LIST_PRICES, Settings
from ..db import Conn


class ModelAnswerError(ValueError):
    """The model answered, but not usably: cut off at the length limit, declined, or empty. Asking again with the same prompt gives the same
    answer, so the job queue treats it as permanent (``invalid_payload``) instead of as a network failure that is retried and replayed for a
    week. Still a ValueError, so callers that split a batch on these words keep working."""
    error_class = "invalid_payload"


COMPACT = ("\nWrite the answer compactly: JSON on as few lines as possible, no indentation, no text outside the JSON, every free-text field as "
           "short as its instructions allow.")
RETRY_CEILING = 32000      # the most output a second try may ask for (the reading models allow more; a larger answer means the batch is too big)


def retry_limit(max_tokens: int) -> int:
    """Output room for the one retry after an answer cut off at the length limit: one and a half times the first, at most RETRY_CEILING."""
    return min(max(max_tokens + 1000, int(max_tokens * 1.5)), RETRY_CEILING)


def make_call(conn: Conn, st: Settings, *, org_id: str | None, operation: str, key_prefix: str, models: list[str], max_tokens: int = 4000,
              schema: dict[str, Any] | None = None, retry: bool = True) -> Callable[[str, str], Awaitable[tuple[str, int, int, str]]]:
    """The returned call asks once; with `retry` (the default) it asks ONE more time before failing when the answer was cut off at the
    length limit (with ``retry_limit`` output room and the request to answer compactly) or came back empty (same limit, compact). A second
    cut-off or empty answer raises ModelAnswerError, and the caller splits its batch (tender summaries, fit checks) or skips the item.
    Each try reserves its own tokens first, so the budget is never overrun by the retry."""
    first = _one_call(conn, st, org_id=org_id, operation=operation, key_prefix=key_prefix, models=models, max_tokens=max_tokens, schema=schema)
    second = _one_call(conn, st, org_id=org_id, operation=operation, key_prefix=f"{key_prefix}:retry", models=models,
                       max_tokens=retry_limit(max_tokens), schema=schema)
    same = _one_call(conn, st, org_id=org_id, operation=operation, key_prefix=f"{key_prefix}:again", models=models, max_tokens=max_tokens, schema=schema)

    async def call(system: str, user: str) -> tuple[str, int, int, str]:
        try:
            return await first(system, user)
        except ModelAnswerError as exc:
            msg = str(exc)
            if not retry or not (msg.startswith("empty model output") or "cut off at the length limit" in msg):
                raise
            return await (second if "cut off" in msg else same)(system + COMPACT, user)
    return call


def _one_call(conn: Conn, st: Settings, *, org_id: str | None, operation: str, key_prefix: str, models: list[str], max_tokens: int,
              schema: dict[str, Any] | None) -> Callable[[str, str], Awaitable[tuple[str, int, int, str]]]:
    import httpx

    from ..sources import http as http_mod
    from ..sources.base import SchemaDrift
    n = {"i": 0}

    async def call(system: str, user: str) -> tuple[str, int, int, str]:
        n["i"] += 1
        key = f"{key_prefix}:{n['i']}"
        est = float(len(system + user) // 3 + max_tokens + 1000)
        period = usage.period_now()
        budget.reserve(conn, "anthropic", "monthly", period, est, key=key, ref_type=operation, purpose=operation)
        conn.commit()
        hdrs = {"x-api-key": st.anthropic_api_key, "anthropic-version": "2023-06-01"}

        async def post(c: Any, model: str, structured: bool) -> Any:
            body: dict[str, Any] = {"model": model, "max_tokens": max_tokens, "system": system, "messages": [{"role": "user", "content": user}]}
            if structured:
                body["output_config"] = {"format": {"type": "json_schema", "schema": schema}}
            return await http_mod.request_json(c, "POST", "https://api.anthropic.com/v1/messages", headers=hdrs, json=body)

        last: Exception | None = None
        for model in dict.fromkeys(models):
            try:
                async with httpx.AsyncClient(timeout=240) as c:
                    try:
                        data: Any = await post(c, model, schema is not None)
                    except SchemaDrift as exc:
                        if schema is None or exc.status != 400:
                            raise
                        data = await post(c, model, False)          # this model would not take the schema: a plain answer, parsed tolerantly
                stop = data.get("stop_reason")
                text = "".join(x.get("text", "") for x in data.get("content", []) if x.get("type") == "text")
                if stop == "refusal":
                    raise ModelAnswerError("the model declined to answer")
                if stop == "max_tokens":
                    raise ModelAnswerError(f"the answer was cut off at the length limit ({max_tokens} tokens)")
                if not text.strip():
                    raise ModelAnswerError(f"empty model output (stop_reason: {stop})")
                u = data.get("usage") or {}
                tin, tout = int(u.get("input_tokens", 0)), int(u.get("output_tokens", 0))
                pin, pout = LIST_PRICES.get(model, (st.anthropic_price_in_per_mtok, st.anthropic_price_out_per_mtok))
                cost, basis = usage.model_cost(tin, tout, pin, pout)
                budget.settle(conn, "anthropic", "monthly", period, est, float(tin + tout), key=key)
                usage.record(conn, provider="anthropic", operation=operation, units=float(tin + tout), unit="tokens", tokens_in=tin, tokens_out=tout, cost_usd=cost, cost_basis=basis,
                             organization_id=org_id, detail={"model": model, "structured": schema is not None})
                conn.commit()
                return text, tin, tout, model
            except Exception as exc:  # noqa: BLE001 - try the fallback model once
                last = exc
        budget.release(conn, "anthropic", "monthly", period, est, key=key)
        conn.commit()
        raise last  # type: ignore[misc]
    return call
