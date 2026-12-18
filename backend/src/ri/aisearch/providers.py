"""Provider adapters (spec 4.1-4.2; GEO-004, GEO-005, GEO-006, GEO-015).

Contract: ``Adapter.execute(RunRequest) -> RunResult``. An adapter never raises for a provider problem; it returns ``status='error'`` with
an ``error_class``:

    rate_limited   429 (with Retry-After when given)               -> retried later, the run keeps its place
    retryable      5xx / overloaded / connection never established  -> retried with backoff, a few times
    uncertain      the request was sent but no answer came back      -> spend may have happened: settled at the estimate, NEVER retried
    billing        the provider account is out of credit            -> the batch stops
    permanent      auth, bad request, unknown model                 -> the run fails

Capabilities are flags, not assumptions: each adapter lists the modes it supports (``MODES``). A cited URL is not the full set of pages a
system read; ``retrieved`` / ``search_result`` sources are stored only when the API exposes them, and search queries only when exposed.
Nothing is invented when a field is missing: ``None`` means unknown / unsupported.

The response shapes follow each provider's public API documentation (checked 2026-12, see spec 17); tests use recorded-shape fixtures.
The raw native response is returned untouched in ``RunResult.raw`` and stored immutably, so normalization can be replayed.

Prices are configuration, never guessed: Anthropic list prices come from ``config.LIST_PRICES`` (the models the app already uses) and web
search at $10 per 1,000 searches; every other provider needs ``RI_GEO_<PROVIDER>_PRICE_IN_PER_MTOK`` / ``_OUT_PER_MTOK`` (and
``_PER_SEARCH`` / ``_PER_REQUEST`` where it charges them). A provider without prices is blocked: its spend could not be gated.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any, Literal, Protocol

import httpx
from pydantic import BaseModel, Field

from ..config import DEV_ENVS, LIST_PRICES
from ..db import Conn, canonical_json, jb, q1

ADAPTER_VERSION = "adapters-1"
TIMEOUT = httpx.Timeout(connect=10.0, read=120.0, write=20.0, pool=10.0)   # two Anthropic turns fit in one job lease (300 s)
ANTHROPIC_SEARCH_TOOL = "web_search_20260318"      # the version the app already uses (ri/ai_visibility.py)
ANTHROPIC_SEARCH_PRICE = 0.01                       # $10 per 1,000 web searches
MAX_SEARCHES = 5
Mode = Literal["model_only", "natural_search", "forced_search"]


class RunRequest(BaseModel):
    run_id: str
    prompt: str
    prompt_version_id: str
    provider: str
    surface: str
    model_id: str
    mode: Mode
    language: str
    requested_market: str | None = None
    max_output_tokens: int = 2000


class SourceRef(BaseModel):
    url: str
    title: str | None = None
    relation: Literal["cited", "retrieved", "search_result"]
    text_start: int | None = None
    text_end: int | None = None


class RunResult(BaseModel):
    run_id: str
    provider_response_id: str | None = None
    actual_model: str | None = None
    effective_market: str | None = None
    effective_locale: str | None = None
    status: Literal["success", "no_ai_answer", "error", "refused", "partial"]
    answer_text: str | None = None
    sources: list[SourceRef] = Field(default_factory=list)
    exposed_search_queries: list[str] | None = None
    search_used: bool | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    searches: int | None = None
    cost_usd: float | None = None
    cost_basis: str = "unknown"
    observed_at: datetime
    raw: dict[str, Any] | None = None
    http_status: int | None = None
    error_class: str | None = None
    error: str | None = None
    retry_after: float | None = None


class Adapter(Protocol):
    provider: str

    def execute(self, req: RunRequest) -> RunResult: ...


def now() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------------------------------------------------------- prices
def prices(st: Any, provider: str, model: str) -> dict[str, float] | None:
    """Per-million-token prices and per-search / per-request fees, or None when they are not configured."""
    cfg = getattr(st, "geo_prices", {}) or {}
    pin, pout = cfg.get(f"{provider}.price_in_per_mtok"), cfg.get(f"{provider}.price_out_per_mtok")
    if provider == "anthropic" and (pin is None or pout is None) and model in LIST_PRICES:
        pin, pout = LIST_PRICES[model]
    if pin is None or pout is None:
        return None
    search = cfg.get(f"{provider}.price_per_search", ANTHROPIC_SEARCH_PRICE if provider == "anthropic" else 0.0)
    return {"in": float(pin), "out": float(pout), "search": float(search), "request": float(cfg.get(f"{provider}.price_per_request", 0.0))}


def cost(p: dict[str, float] | None, tokens_in: int | None, tokens_out: int | None, searches: int | None) -> tuple[float | None, str]:
    if p is None or tokens_in is None or tokens_out is None:
        return None, "unknown"
    return round(tokens_in * p["in"] / 1e6 + tokens_out * p["out"] / 1e6 + (searches or 0) * p["search"] + p["request"], 6), "estimated_list_price"


# conservative per-call usage for reservations (grounded answers carry search results as input tokens); settled with the real usage
ESTIMATE = {
    ("anthropic", "model_only"): (300, 1500, 0), ("anthropic", "natural_search"): (30000, 1800, 3),
    ("openai", "model_only"): (300, 1500, 0), ("openai", "natural_search"): (12000, 1800, 1), ("openai", "forced_search"): (12000, 1800, 1),
    ("gemini", "model_only"): (300, 1500, 0), ("gemini", "natural_search"): (1500, 1800, 2),
    ("perplexity", "natural_search"): (1500, 1500, 1),
    ("fixture", "model_only"): (0, 0, 0), ("fixture", "natural_search"): (0, 0, 0),
}


def estimate(st: Any, provider: str, mode: str, model: str) -> float | None:
    ti, to, se = ESTIMATE.get((provider, mode), (2000, 2000, 1))
    if provider == "fixture":
        return 0.0
    c, _ = cost(prices(st, provider, model), ti, to, se)
    return c


# ---------------------------------------------------------------------------------------------------------------------------- http
def _post(client: httpx.Client, url: str, headers: dict[str, str], body: dict[str, Any]) -> tuple[int, dict[str, Any] | None, httpx.Headers | None, str | None]:
    """(status, json, headers, transport error class). Transport errors are classified: never sent -> retryable, sent -> uncertain."""
    try:
        r = client.post(url, headers=headers, json=body)
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as exc:
        return 0, None, None, f"retryable:{type(exc).__name__}"
    except (httpx.ReadTimeout, httpx.WriteTimeout, httpx.RemoteProtocolError, httpx.ReadError, httpx.WriteError) as exc:
        return 0, None, None, f"uncertain:{type(exc).__name__}"
    try:
        data = r.json()
    except ValueError:
        data = None
    return r.status_code, data if isinstance(data, dict) else ({"_non_object": data} if data is not None else None), r.headers, None


def _retry_after(h: httpx.Headers | None) -> float | None:
    from ..sources.http import retry_after_seconds
    return retry_after_seconds(h.get("retry-after")) if h is not None else None


def _http_error(req: RunRequest, status: int, data: dict[str, Any] | None, headers: httpx.Headers | None, transport: str | None) -> RunResult | None:
    """A RunResult for a failed call, or None when the call succeeded (2xx with a JSON object)."""
    if transport:
        cls, _, name = transport.partition(":")
        return RunResult(run_id=req.run_id, status="error", observed_at=now(), error_class=cls, error=name)
    if 200 <= status < 300 and data is not None:
        return None
    msg = str((data or {}).get("error") or data or "")[:300]
    spend_cap = any(w in msg.lower() for w in ("spend_limit", "spend limit", "usage limit"))    # Anthropic: 400 own limit, 429 tier cap
    if status == 429 and not spend_cap:
        cls = "rate_limited"
    elif status >= 500 or status == 529:
        cls = "retryable"
    elif status in (400, 402, 403, 429) and (spend_cap or any(w in msg.lower() for w in ("credit", "billing", "quota", "insufficient", "payment"))):
        cls = "billing"
    else:
        cls = "permanent"
    return RunResult(run_id=req.run_id, status="error", observed_at=now(), http_status=status, error_class=cls,
                     error=f"{status}: {msg}"[:400], retry_after=_retry_after(headers), raw=data)


def _status(text: str, refused: bool, truncated: bool) -> str:
    if refused:
        return "refused"
    if not text.strip():
        return "error"
    return "partial" if truncated else "success"


# ---------------------------------------------------------------------------------------------------------------------------- anthropic
class AnthropicAdapter:
    """Claude Messages API with the server web-search tool (natural search) or without tools (model only). Forced search is not offered:
    the tool is the model's choice, which is the natural behaviour being measured."""
    provider = "anthropic"
    MODES = ("model_only", "natural_search")
    URL = "https://api.anthropic.com/v1/messages"

    def __init__(self, api_key: str, price: dict[str, float] | None, client: httpx.Client | None = None):
        self.key, self.price, self.client = api_key, price, client or httpx.Client(timeout=TIMEOUT)

    def execute(self, req: RunRequest) -> RunResult:
        headers = {"x-api-key": self.key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
        messages: list[dict[str, Any]] = [{"role": "user", "content": req.prompt}]
        body: dict[str, Any] = {"model": req.model_id, "max_tokens": req.max_output_tokens, "messages": messages}
        if req.mode != "model_only":
            body["tools"] = [{"type": ANTHROPIC_SEARCH_TOOL, "name": "web_search", "max_uses": MAX_SEARCHES}]
        turns: list[dict[str, Any]] = []
        for _ in range(2):                                 # a long search turn can pause; it is continued once
            status, data, h, transport = _post(self.client, self.URL, headers, body)
            err = _http_error(req, status, data, h, transport)
            if err:
                if turns:                                   # an earlier turn was billed: keep it, and the outcome is uncertain
                    err.raw, err.error_class = {"turns": turns, "failed": err.raw}, "uncertain"
                return err
            turns.append(data)  # type: ignore[arg-type]
            if data.get("stop_reason") != "pause_turn":    # type: ignore[union-attr]
                break
            body = {**body, "messages": [messages[0], {"role": "assistant", "content": data.get("content") or []}]}  # type: ignore[union-attr]
        return self.parse(req, {"turns": turns}, status)

    def parse(self, req: RunRequest, raw: dict[str, Any], http_status: int | None = 200) -> RunResult:
        turns = raw.get("turns") or []
        last = turns[-1] if turns else {}
        text, sources, queries = "", [], []
        tin = tout = searches = 0
        for t in turns:
            u = t.get("usage") or {}
            tin += int(u.get("input_tokens") or 0) + int(u.get("cache_read_input_tokens") or 0) + int(u.get("cache_creation_input_tokens") or 0)
            tout += int(u.get("output_tokens") or 0)
            searches += int((u.get("server_tool_use") or {}).get("web_search_requests") or 0)
            for b in t.get("content") or []:
                kind = b.get("type")
                if kind == "server_tool_use" and b.get("name") == "web_search":
                    q = (b.get("input") or {}).get("query")
                    if q:
                        queries.append(str(q))
                elif kind == "web_search_tool_result" and isinstance(b.get("content"), list):
                    sources += [SourceRef(url=r["url"], title=r.get("title"), relation="search_result")
                                for r in b["content"] if isinstance(r, dict) and r.get("url")]
                elif kind == "text":
                    s = len(text)
                    text += b.get("text") or ""
                    sources += [SourceRef(url=c["url"], title=c.get("title"), relation="cited", text_start=s, text_end=len(text))
                                for c in b.get("citations") or [] if c.get("url")]
        stop = last.get("stop_reason")
        c, basis = cost(self.price, tin, tout, searches)
        return RunResult(run_id=req.run_id, provider_response_id=last.get("id"), actual_model=last.get("model"),
                         status=_status(text, stop == "refusal", stop == "max_tokens"), answer_text=text or None, sources=sources,
                         exposed_search_queries=queries if req.mode != "model_only" else None,
                         search_used=(searches > 0 or bool(queries)) if req.mode != "model_only" else False,
                         input_tokens=tin, output_tokens=tout, searches=searches, cost_usd=c, cost_basis=basis, observed_at=now(),
                         raw=raw, http_status=http_status, error_class=None if text.strip() or stop == "refusal" else "permanent",
                         error=None if text.strip() or stop == "refusal" else "empty answer")


# ---------------------------------------------------------------------------------------------------------------------------- openai
class OpenAIAdapter:
    """OpenAI Responses API; the web search tool for natural search (tool_choice auto) and forced search (tool_choice required)."""
    provider = "openai"
    MODES = ("model_only", "natural_search", "forced_search")
    URL = "https://api.openai.com/v1/responses"

    def __init__(self, api_key: str, price: dict[str, float] | None, client: httpx.Client | None = None):
        self.key, self.price, self.client = api_key, price, client or httpx.Client(timeout=TIMEOUT)

    def execute(self, req: RunRequest) -> RunResult:
        body: dict[str, Any] = {"model": req.model_id, "input": req.prompt, "max_output_tokens": req.max_output_tokens, "store": False}
        if req.mode != "model_only":
            body["tools"] = [{"type": "web_search"}]
            body["tool_choice"] = "required" if req.mode == "forced_search" else "auto"
            body["include"] = ["web_search_call.action.sources"]
        status, data, h, transport = _post(self.client, self.URL, {"Authorization": f"Bearer {self.key}"}, body)
        return _http_error(req, status, data, h, transport) or self.parse(req, data or {}, status)

    def parse(self, req: RunRequest, raw: dict[str, Any], http_status: int | None = 200) -> RunResult:
        text, sources, queries, refused, calls = "", [], [], False, 0
        for item in raw.get("output") or []:
            if item.get("type") == "web_search_call":
                calls += 1
                act = item.get("action") or {}
                if act.get("query"):
                    queries.append(str(act["query"]))
                sources += [SourceRef(url=s["url"], title=s.get("title"), relation="retrieved") for s in act.get("sources") or []
                            if isinstance(s, dict) and s.get("url")]
            elif item.get("type") == "message":
                for part in item.get("content") or []:
                    if part.get("type") == "refusal":
                        refused = True
                    elif part.get("type") == "output_text":
                        base = len(text)
                        text += part.get("text") or ""
                        for a in part.get("annotations") or []:
                            if a.get("type") == "url_citation" and a.get("url"):
                                st, en = a.get("start_index"), a.get("end_index")
                                sources.append(SourceRef(url=a["url"], title=a.get("title"), relation="cited",
                                                         text_start=base + st if isinstance(st, int) else None,
                                                         text_end=base + en if isinstance(en, int) else None))
        u = raw.get("usage") or {}
        tin, tout = u.get("input_tokens"), u.get("output_tokens")
        truncated = raw.get("status") == "incomplete" and (raw.get("incomplete_details") or {}).get("reason") == "max_output_tokens"
        c, basis = cost(self.price, tin, tout, calls)
        st = _status(text, refused, truncated)
        return RunResult(run_id=req.run_id, provider_response_id=raw.get("id"), actual_model=raw.get("model"), status=st, answer_text=text or None,
                         sources=sources, exposed_search_queries=queries if req.mode != "model_only" else None,
                         search_used=calls > 0 if req.mode != "model_only" else False, input_tokens=tin, output_tokens=tout, searches=calls,
                         cost_usd=c, cost_basis=basis, observed_at=now(), raw=raw, http_status=http_status,
                         error_class="permanent" if st == "error" else None, error="empty answer" if st == "error" else None)


# ---------------------------------------------------------------------------------------------------------------------------- gemini
class GeminiAdapter:
    """Gemini generateContent with Google Search grounding. Grounding supports give byte offsets into the UTF-8 answer; they are converted
    to character offsets. Grounding links are Google redirect URLs whose title is the site's domain (stored at domain precision)."""
    provider = "gemini"
    MODES = ("model_only", "natural_search")

    def __init__(self, api_key: str, price: dict[str, float] | None, client: httpx.Client | None = None):
        self.key, self.price, self.client = api_key, price, client or httpx.Client(timeout=TIMEOUT)

    def execute(self, req: RunRequest) -> RunResult:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{req.model_id}:generateContent"
        body: dict[str, Any] = {"contents": [{"role": "user", "parts": [{"text": req.prompt}]}],
                                "generationConfig": {"maxOutputTokens": req.max_output_tokens}}
        if req.mode != "model_only":
            body["tools"] = [{"google_search": {}}]
        status, data, h, transport = _post(self.client, url, {"x-goog-api-key": self.key}, body)
        return _http_error(req, status, data, h, transport) or self.parse(req, data or {}, status)

    @staticmethod
    def _char(text_bytes: bytes, i: Any) -> int | None:
        if not isinstance(i, int) or i < 0:
            return None
        return len(text_bytes[:i].decode("utf-8", errors="ignore"))

    def parse(self, req: RunRequest, raw: dict[str, Any], http_status: int | None = 200) -> RunResult:
        cand = (raw.get("candidates") or [{}])[0]
        text = "".join(p.get("text") or "" for p in (cand.get("content") or {}).get("parts") or [] if not p.get("thought"))
        gm = cand.get("groundingMetadata") or {}
        chunks = [c.get("web") or {} for c in gm.get("groundingChunks") or []]
        b = text.encode("utf-8")
        sources, used = [], set()
        for sup in gm.get("groundingSupports") or []:
            seg = sup.get("segment") or {}
            for ci in sup.get("groundingChunkIndices") or []:
                if 0 <= ci < len(chunks) and chunks[ci].get("uri"):
                    used.add(ci)
                    sources.append(SourceRef(url=chunks[ci]["uri"], title=chunks[ci].get("title"), relation="cited",
                                             text_start=self._char(b, seg.get("startIndex", 0)), text_end=self._char(b, seg.get("endIndex"))))
        sources += [SourceRef(url=c["uri"], title=c.get("title"), relation="retrieved") for i, c in enumerate(chunks) if i not in used and c.get("uri")]
        queries = [str(q) for q in gm.get("webSearchQueries") or []]
        u = raw.get("usageMetadata") or {}
        tin = u.get("promptTokenCount")
        tout = (u.get("candidatesTokenCount") or 0) + (u.get("thoughtsTokenCount") or 0) if u else None
        finish = cand.get("finishReason")
        refused = bool((raw.get("promptFeedback") or {}).get("blockReason")) or finish in ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII")
        c, basis = cost(self.price, tin, tout, len(queries))
        st = _status(text, refused, finish == "MAX_TOKENS")
        return RunResult(run_id=req.run_id, provider_response_id=raw.get("responseId"), actual_model=raw.get("modelVersion"), status=st,
                         answer_text=text or None, sources=sources, exposed_search_queries=queries if req.mode != "model_only" else None,
                         search_used=bool(queries or chunks) if req.mode != "model_only" else False, input_tokens=tin, output_tokens=tout,
                         searches=len(queries), cost_usd=c, cost_basis=basis, observed_at=now(), raw=raw, http_status=http_status,
                         error_class="permanent" if st == "error" else None, error="empty answer" if st == "error" else None)


# ---------------------------------------------------------------------------------------------------------------------------- perplexity
class PerplexityAdapter:
    """Perplexity chat completions (Sonar models always search). Numbered markers [n] in the answer point at ``citations[n-1]``."""
    provider = "perplexity"
    MODES = ("natural_search",)
    URL = "https://api.perplexity.ai/chat/completions"

    def __init__(self, api_key: str, price: dict[str, float] | None, client: httpx.Client | None = None):
        self.key, self.price, self.client = api_key, price, client or httpx.Client(timeout=TIMEOUT)

    def execute(self, req: RunRequest) -> RunResult:
        body = {"model": req.model_id, "messages": [{"role": "user", "content": req.prompt}], "max_tokens": req.max_output_tokens}
        status, data, h, transport = _post(self.client, self.URL, {"Authorization": f"Bearer {self.key}"}, body)
        return _http_error(req, status, data, h, transport) or self.parse(req, data or {}, status)

    def parse(self, req: RunRequest, raw: dict[str, Any], http_status: int | None = 200) -> RunResult:
        import re
        ch = (raw.get("choices") or [{}])[0]
        text = ((ch.get("message") or {}).get("content") or "")
        cites = [c for c in raw.get("citations") or [] if isinstance(c, str)]
        results = [r for r in raw.get("search_results") or [] if isinstance(r, dict) and r.get("url")]
        titles = {r["url"]: r.get("title") for r in results}
        sources = []
        for m in re.finditer(r"\[(\d{1,2})\]", text):
            n = int(m.group(1))
            if 1 <= n <= len(cites):
                sources.append(SourceRef(url=cites[n - 1], title=titles.get(cites[n - 1]), relation="cited", text_start=m.start(), text_end=m.end()))
        marked = {s.url for s in sources}
        sources += [SourceRef(url=u, title=titles.get(u), relation="cited") for u in cites if u not in marked]
        sources += [SourceRef(url=r["url"], title=r.get("title"), relation="search_result") for r in results]
        u = raw.get("usage") or {}
        tin, tout = u.get("prompt_tokens"), u.get("completion_tokens")
        searches = int(u.get("num_search_queries") or (1 if results or cites else 0))
        reported = (u.get("cost") or {}).get("total_cost") if isinstance(u.get("cost"), dict) else None
        c, basis = (round(float(reported), 6), "provider_reported") if isinstance(reported, (int, float)) else cost(self.price, tin, tout, searches)
        st = _status(text, False, ch.get("finish_reason") == "length")
        return RunResult(run_id=req.run_id, provider_response_id=raw.get("id"), actual_model=raw.get("model"), status=st, answer_text=text or None,
                         sources=sources, exposed_search_queries=None, search_used=bool(results or cites), input_tokens=tin, output_tokens=tout,
                         searches=searches, cost_usd=c, cost_basis=basis, observed_at=now(), raw=raw, http_status=http_status,
                         error_class="permanent" if st == "error" else None, error="empty answer" if st == "error" else None)


# ---------------------------------------------------------------------------------------------------------------------------- fixture
class FixtureAdapter:
    """Development and test only (never registered in staging or production). Deterministic SYNTHETIC answers built from the prompt text, so
    the pipeline and the pages can be exercised without spend. Every batch using it is flagged synthetic and labelled in the UI."""
    provider = "fixture"
    MODES = ("model_only", "natural_search")
    POOL = ["Netguru", "STX Next", "Software Mind", "Future Processing", "Endava", "EPAM Systems", "10Clouds", "The Codest", "Spyrosoft", "N-iX"]
    SITES = ["https://clutch.co/it-services/poland", "https://www.netguru.com/blog/fintech", "https://thecodest.co/case-studies/",
             "https://sifted.eu/articles/nearshore", "https://www.goodfirms.co/directory/fintech", "https://www.stxnext.com/services"]

    def execute(self, req: RunRequest) -> RunResult:
        h = int(hashlib.sha256(f"{req.prompt}|{req.run_id}".encode()).hexdigest(), 16)
        pick = [self.POOL[(h >> (4 * i)) % len(self.POOL)] for i in range(5)]
        names = list(dict.fromkeys(pick))[:3 + h % 2]
        lines = [f"{i}. **{n}** - synthetic fixture answer." for i, n in enumerate(names, start=1)]
        text = "Synthetic test answer (fixture adapter):\n\n" + "\n".join(lines) + "\n"
        site = [self.SITES[(h >> (8 + 3 * i)) % len(self.SITES)] for i in range(2)]
        raw = {"fixture": True, "text": text, "sites": site}
        srcs = [SourceRef(url=u, relation="cited") for u in dict.fromkeys(site)] if req.mode != "model_only" else []
        return RunResult(run_id=req.run_id, provider_response_id=f"fixture-{h % 10**8}", actual_model="fixture-1", status="success", answer_text=text,
                         sources=srcs, exposed_search_queries=None, search_used=req.mode != "model_only", input_tokens=0, output_tokens=0,
                         searches=0, cost_usd=0.0, cost_basis="fixture", observed_at=now(), raw=raw, http_status=200)


# ---------------------------------------------------------------------------------------------------------------------------- registry
CLASSES = {"anthropic": AnthropicAdapter, "openai": OpenAIAdapter, "gemini": GeminiAdapter, "perplexity": PerplexityAdapter}
KEYS = {"anthropic": "anthropic_api_key", "openai": "openai_api_key", "gemini": "gemini_api_key", "perplexity": "perplexity_api_key"}
MODES = {"anthropic": AnthropicAdapter.MODES, "openai": OpenAIAdapter.MODES, "gemini": GeminiAdapter.MODES, "perplexity": PerplexityAdapter.MODES,
         "fixture": FixtureAdapter.MODES}


def model_for(st: Any, provider: str) -> str | None:
    if provider == "fixture":
        return "fixture-1"
    m = (getattr(st, "geo_models", {}) or {}).get(provider)
    return m or (st.anthropic_model if provider == "anthropic" else None)


def status(st: Any, provider: str) -> dict[str, Any]:
    """Whether a provider can collect, and if not, why (first blocking reason). Shown on the Prompt Studio page."""
    if provider == "fixture":
        ok = st.env in DEV_ENVS
        return {"provider": "fixture", "model": "fixture-1", "modes": list(FixtureAdapter.MODES), "synthetic": True,
                "blocked": None if ok else "fixture answers exist only in development and test", "prices": None}
    model = model_for(st, provider)
    p = prices(st, provider, model or "")
    reason = None
    if not getattr(st, KEYS[provider], None):
        reason = "no API key"
    elif not model:
        reason = f"no model configured (RI_GEO_{provider.upper()}_MODEL)"
    elif p is None:
        reason = f"no price configured (RI_GEO_{provider.upper()}_PRICE_IN_PER_MTOK / _OUT_PER_MTOK)"
    elif not st.geo_paid_runs_enabled:
        reason = "paid runs are switched off (RI_GEO_PAID_RUNS_ENABLED)"
    elif st.geo_monthly_cap_usd <= 0:
        reason = "no monthly cap (RI_GEO_MONTHLY_CAP_USD)"
    return {"provider": provider, "model": model, "modes": list(MODES[provider]), "synthetic": False, "blocked": reason, "prices": p}


def all_status(st: Any) -> list[dict[str, Any]]:
    out = [status(st, p) for p in CLASSES]
    if st.env in DEV_ENVS:
        out.append(status(st, "fixture"))
    return out


def adapter(st: Any, provider: str, client: httpx.Client | None = None) -> Adapter:
    s = status(st, provider)
    if s["blocked"]:
        raise PermissionError(f"{provider}: {s['blocked']}")
    if provider == "fixture":
        return FixtureAdapter()
    return CLASSES[provider](getattr(st, KEYS[provider]), s["prices"], client)  # type: ignore[no-any-return]


def config_id(conn: Conn, provider: str, mode: str, model: str, locale: str | None = None, settings: dict[str, Any] | None = None) -> str:
    """The collection-surface row for these settings (same settings, same id, so series stay comparable)."""
    if mode not in MODES.get(provider, ()):
        raise ValueError(f"{provider} does not support {mode}")
    surface = "api_model_only" if mode == "model_only" else "api_grounded"
    settings = {"adapter": ADAPTER_VERSION, **(settings or {})}
    h = hashlib.sha256(canonical_json({"provider": provider, "surface": surface, "mode": mode, "model": model, "locale": locale, "settings": settings}).encode()).hexdigest()
    row = conn.execute("INSERT INTO geo_provider_configs(provider, surface, mode, model_id, requested_locale, settings, config_hash) VALUES (%s,%s,%s,%s,%s,%s,%s) "
                       "ON CONFLICT (config_hash) DO NOTHING RETURNING id", (provider, surface, mode, model, locale, jb(settings), h)).fetchone()
    return str(row["id"]) if row else str(q1(conn, "SELECT id FROM geo_provider_configs WHERE config_hash=%s", (h,))["id"])
