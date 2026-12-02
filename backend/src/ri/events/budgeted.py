"""Budget-gated model extraction (spec 14 §5/§8): reserve tokens BEFORE the call, settle with actual usage, release on failure.
Cap defaults to 0 => the model cannot run until someone sets RI_ANTHROPIC_MONTHLY_TOKEN_CAP. Units are TOKENS, so no provider price is assumed."""
from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any

from .. import budget, usage
from ..db import Conn


class BudgetedExtractor:
    provider, kind = "anthropic", "monthly"

    def __init__(self, inner: Any, conn: Conn, *, price_in: float | None = None, price_out: float | None = None, ledger_url: str | None = None):
        self.inner, self.conn = inner, conn
        # Reserve, settle and release on a connection of their own that commits at once (the worker passes its database URL). The document is
        # read inside a transaction on `conn`; a reservation made there kept the month's Anthropic budget row locked through the model call and
        # the rest of the document, and every other job that wanted the model waited for it (1.2 s per reservation on average, Dec 2026).
        self.ledger_url = ledger_url
        self._ledger_conn: Conn | None = None
        self.version = inner.version
        self.price_in, self.price_out = price_in, price_out
        self.reserve_fraction = 0.0         # background work sets this so it never uses up the budget sellers rely on
        self.ctx: dict[str, Any] = {}       # who this call is for (document, verification request, organisation): set by the caller

    @contextmanager
    def _ledger(self) -> Iterator[Conn]:
        if not self.ledger_url:
            yield self.conn
            return
        if self._ledger_conn is None or self._ledger_conn.closed:
            import psycopg
            from psycopg.rows import dict_row
            c = psycopg.connect(self.ledger_url, row_factory=dict_row, autocommit=True, prepare_threshold=None)
            c.execute("SET lock_timeout = '20s'")     # never wait forever on a row this process's own transaction might hold
            self._ledger_conn = c  # type: ignore[assignment]
        try:
            yield self._ledger_conn  # type: ignore[misc]
        except Exception:
            if self._ledger_conn is not None and self._ledger_conn.broken:
                self._ledger_conn = None
            raise

    def _book(self, op: str, *args: Any, **kw: Any) -> Any:
        with self._ledger() as c:
            return getattr(budget, op)(c, self.provider, self.kind, self.period(), *args, **kw)

    @staticmethod
    def period() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m")

    async def extract(self, *, title, text, published_at):
        est = float(min(len(text), 30000) // 3 + getattr(self.inner, "max_tokens_budget", 4000) + 1500)      # input chars/3 + max output + system prompt
        self._background_stop(est)
        key = f"ai:{uuid.uuid4()}"
        self._book("reserve", est, key=key, ref_type="document", purpose="event extraction")   # raises BudgetExceeded
        try:
            out = await self.inner.extract(title=title, text=text, published_at=published_at)
        except Exception:
            self._book("release", est, key=key)
            raise
        actual = float(getattr(self.inner, "last_usage_tokens", 0) or est)
        self._book("settle", est, actual, key=key)
        tin, tout = int(getattr(self.inner, "last_tokens_in", 0)), int(getattr(self.inner, "last_tokens_out", 0))
        cost, basis = usage.model_cost(tin, tout, self.price_in, self.price_out)
        usage.record(self.conn, provider="anthropic", operation="extract", units=actual, unit="tokens", tokens_in=tin or None, tokens_out=tout or None,
                     cost_usd=cost, cost_basis=basis, detail={"model": getattr(self.inner, "model", None), "estimated_reservation": est, "token_count_reported": bool(tin or tout)}, **self.ctx)
        return out

    @property
    def batch_ok(self) -> bool:
        """Can several short documents be read in one call (the inner extractor offers ``extract_batch``)?"""
        return hasattr(self.inner, "extract_batch")

    async def extract_batch(self, items: list[dict[str, Any]], *, document_ids: list[str] | None = None) -> list[dict[str, Any] | None]:
        """Several short documents in one budget-gated call: reserved, settled and recorded once, against the source in ``ctx``."""
        from .extract import BATCH_ITEM_CHARS
        est = float(sum(min(len(it.get("text") or ""), BATCH_ITEM_CHARS) for it in items) // 3 + getattr(self.inner, "max_tokens_budget", 4000) + 1700)
        self._background_stop(est)
        key = f"ai:{uuid.uuid4()}"
        self._book("reserve", est, key=key, ref_type="document_batch", purpose="event extraction (batch)")
        try:
            out = await self.inner.extract_batch(items)
        except Exception:
            self._book("release", est, key=key)
            raise
        actual = float(getattr(self.inner, "last_usage_tokens", 0) or est)
        self._book("settle", est, actual, key=key)
        tin, tout = int(getattr(self.inner, "last_tokens_in", 0)), int(getattr(self.inner, "last_tokens_out", 0))
        cost, basis = usage.model_cost(tin, tout, self.price_in, self.price_out)
        usage.record(self.conn, provider="anthropic", operation="extract", units=actual, unit="tokens", tokens_in=tin or None, tokens_out=tout or None,
                     cost_usd=cost, cost_basis=basis, detail={"model": getattr(self.inner, "model", None), "estimated_reservation": est, "token_count_reported": bool(tin or tout),
                                                              "batch": len(items), "document_ids": document_ids or []}, **self.ctx)
        return out

    def _background_stop(self, est: float) -> None:
        if self.reserve_fraction > 0:
            from ..sources.base import BudgetExceeded
            left = budget.remaining(self.conn, self.provider, self.kind, self.period())
            cap = self.conn.execute("SELECT cap FROM provider_budgets WHERE provider=%s AND kind=%s AND period=%s", (self.provider, self.kind, self.period())).fetchone()
            if cap and float(cap["cap"]) > 0 and left - est < float(cap["cap"]) * self.reserve_fraction:
                raise BudgetExceeded("background reading stops at 70% of the monthly model budget; the rest is reserved for seller checks")
