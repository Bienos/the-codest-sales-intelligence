"""AI-search visibility, checked quarterly (build 15 of docs/plans/playbooks-into-the-platform-2026-12-05.md; AI 4-5, section 9.4).

A fixed, versioned set of buyer questions (rules/ai_visibility.yaml: persona x market x language, never naming us) is put to Claude with
web search, each RI_AI_VISIBILITY_RUNS times (default 10). For every answer the check records whether we are named, where we come among the
companies it names, which tracked rivals (the competitor tracker's firms) it names, and which pages it cites. Answers change almost every
run, so the page reports how often we are named, not our rank; the position is kept only as a detail.

Switched off until the small quarterly spend is approved: RI_AI_VISIBILITY_ENABLED. It also needs the AI key and the monthly token cap,
and every call reserves its tokens first (``budget.reserve``), so a spent month stops the check instead of overrunning. Web searches are
billed per search ($10 per 1,000) and recorded with the tokens in provider_usage.

The lane ``ai_visibility`` queues the job once a quarter. One job asks at most BATCH questions and queues the next, so a long check never
outlives a worker's lease. The API answers count what the model says, so they differ from what a person sees in a consumer app (memory,
location): the page says so.
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

import yaml

from .audit import audit
from .db import Conn, q1, qa

RULES = Path(__file__).resolve().parents[2] / "rules" / "ai_visibility.yaml"
JOB = "ai_visibility"
ACTOR = "system:ai-visibility"
BATCH = 8                       # questions per job: each takes up to half a minute with its searches, and a job's lease is five minutes
EVERY_DAYS = 90                 # once a quarter
MAX_SEARCHES = 3                # web searches the model may make for one answer
SEARCH_PRICE_USD = 0.01         # $10 per 1,000 web searches
TOOL = {"type": "web_search_20260318", "name": "web_search", "max_uses": MAX_SEARCHES}
US_NAMES = ("The Codest", "Codest", "thecodest.co")
US_DOMAIN = "thecodest.co"
ANSWER_KEEP = 4000              # characters of each answer kept, for a person to read why it counted


@lru_cache(maxsize=1)
def question_set() -> dict[str, Any]:
    d = yaml.safe_load(RULES.read_text(encoding="utf-8")) or {}
    return {"version": str(d.get("version") or "0"), "questions": list(d.get("questions") or [])}


def names_us(text: str) -> bool:
    return any(re.search(rf"(?<![\w.]){re.escape(n)}(?![\w])", text or "", re.I) for n in US_NAMES)


def _pattern(name: str) -> re.Pattern[str]:
    flags = 0 if (name.isupper() and len(name) <= 4) else re.I          # a short all-capitals alias (TSH) only in capitals
    return re.compile(rf"(?<![\w]){re.escape(name)}(?![\w])", flags)


def brands(conn: Conn) -> list[dict[str, Any]]:
    """The tracked firms with the names an answer may use for them: name, aliases and the bare domain of their site. Us first."""
    out = []
    for r in qa(conn, "SELECT key, name, is_us, profile FROM competitors WHERE retired_at IS NULL ORDER BY is_us DESC, name"):
        p = r["profile"] or {}
        names = [r["name"], *(p.get("aliases") or [])]
        host = urlparse(p.get("url") or "").hostname or ""
        if host:
            names.append(host.removeprefix("www."))
        if r["is_us"]:
            names += list(US_NAMES)
        out.append({"key": r["key"], "name": r["name"], "is_us": r["is_us"], "patterns": [_pattern(n) for n in dict.fromkeys(names) if n and len(n) >= 3],
                    "host": host.removeprefix("www.")})
    if not any(b["is_us"] for b in out):
        out.insert(0, {"key": "us", "name": "The Codest", "is_us": True, "patterns": [_pattern(n) for n in US_NAMES], "host": US_DOMAIN})
    return out


def read_answer(data: dict[str, Any]) -> dict[str, Any]:
    """The answer's text, the pages it cites (its citations first, then the search results it was given) and the searches made."""
    text, cited = [], []
    for b in data.get("content") or []:
        if b.get("type") == "text":
            text.append(b.get("text") or "")
            cited += [c.get("url") for c in b.get("citations") or [] if c.get("url")]
    u = (data.get("usage") or {})
    return {"text": "".join(text), "cited": list(dict.fromkeys(cited)), "searches": int((u.get("server_tool_use") or {}).get("web_search_requests") or 0),
            "tokens_in": int(u.get("input_tokens") or 0), "tokens_out": int(u.get("output_tokens") or 0)}


def judge(text: str, cited: list[str], firms: list[dict[str, Any]]) -> dict[str, Any]:
    """Which tracked firms the answer names, in the order it first names them, and whether it names or cites us."""
    first: list[tuple[int, dict[str, Any]]] = []
    for f in firms:
        hits = [m.start() for p in f["patterns"] for m in [p.search(text or "")] if m]
        if hits:
            first.append((min(hits), f))
    first.sort(key=lambda x: x[0])
    order = [f for _, f in first]
    pos = next((i + 1 for i, f in enumerate(order) if f["is_us"]), None)
    hosts = [(urlparse(u).hostname or "").removeprefix("www.") for u in cited]
    return {"named_us": pos is not None, "our_position": pos, "rivals": [f["key"] for f in order if not f["is_us"]],
            "cited_us": any(h == US_DOMAIN or h.endswith("." + US_DOMAIN) for h in hosts)}


def model_ask(conn: Conn, st: Any, run_id: str) -> Callable[[str, int], dict[str, Any]]:
    """One question to Claude with web search, its tokens reserved first and its cost recorded. Returns the raw response."""
    import httpx

    from . import budget, usage
    from .config import LIST_PRICES
    from .ingest.pipeline import _run
    from .sources import http as http_mod

    async def post(body: dict[str, Any]) -> Any:
        async with httpx.AsyncClient(timeout=180) as c:
            return await http_mod.request_json(c, "POST", "https://api.anthropic.com/v1/messages",
                                               headers={"x-api-key": st.anthropic_api_key, "anthropic-version": "2023-06-01"}, json=body)

    def ask(question: str, attempt: int) -> dict[str, Any]:
        key = f"ai-visibility:{run_id}:{attempt}:{hashlib.sha1(question.encode()).hexdigest()[:12]}"
        est = 30000.0                    # search results come back as input: a generous reservation, settled with the real count
        period = usage.period_now()
        budget.reserve(conn, "anthropic", "monthly", period, est, key=key, ref_type=JOB, purpose=JOB)
        conn.commit()
        try:
            messages: list[dict[str, Any]] = [{"role": "user", "content": question}]
            data: dict[str, Any] = {}
            for _ in range(3):                                  # a long search turn can pause; it is continued at most twice
                data = _run(post({"model": st.anthropic_model, "max_tokens": 2000, "tools": [TOOL], "messages": messages}))
                if data.get("stop_reason") != "pause_turn":
                    break
                messages = [messages[0], {"role": "assistant", "content": data.get("content") or []}]
        except Exception:
            budget.release(conn, "anthropic", "monthly", period, est, key=key)
            conn.commit()
            raise
        a = read_answer(data)
        pin, pout = LIST_PRICES.get(st.anthropic_model, (st.anthropic_price_in_per_mtok, st.anthropic_price_out_per_mtok))
        cost, basis = usage.model_cost(a["tokens_in"], a["tokens_out"], pin, pout)
        cost = (cost or 0.0) + a["searches"] * SEARCH_PRICE_USD if cost is not None else None
        budget.settle(conn, "anthropic", "monthly", period, est, float(a["tokens_in"] + a["tokens_out"]), key=key)
        usage.record(conn, provider="anthropic", operation=JOB, units=float(a["tokens_in"] + a["tokens_out"]), unit="tokens", tokens_in=a["tokens_in"],
                     tokens_out=a["tokens_out"], cost_usd=cost, cost_basis=basis, detail={"model": st.anthropic_model, "searches": a["searches"]})
        conn.commit()
        return {**data, "_cost": cost, "_model": data.get("model") or st.anthropic_model}
    return ask


def start(conn: Conn, st: Any, actor: str) -> str | None:
    """A new check, unless one is running. Returns its id (None: one is already running)."""
    if q1(conn, "SELECT 1 FROM ai_visibility_runs WHERE status='running'"):
        return None
    qs = question_set()
    rid = str(conn.execute("INSERT INTO ai_visibility_runs(question_set_version, model, runs_per_question, questions, started_by) VALUES (%s,%s,%s,%s,%s) RETURNING id",
                           (qs["version"], st.anthropic_model, st.ai_visibility_runs, len(qs["questions"]), actor)).fetchone()["id"])
    audit(conn, actor=actor, operation="ai_visibility_started", record_type="ai_visibility_run", record_id=rid,
          detail={"questions": len(qs["questions"]), "runs": st.ai_visibility_runs, "version": qs["version"]})
    return rid


def queue(conn: Conn, run_id: str, step: int = 0) -> bool:
    from .jobs.queue import enqueue
    _, created = enqueue(conn, JOB, {"run_id": run_id}, idempotency_key=f"ai-visibility:{run_id}:{step}", max_attempts=2, correlation_id="ai-visibility")
    return created


def _todo(conn: Conn, run: dict[str, Any]) -> list[tuple[dict[str, Any], int]]:
    done = {(r["question_id"], r["attempt"]) for r in qa(conn, "SELECT question_id, attempt FROM ai_visibility_answers WHERE run_id=%s", (run["id"],))}
    return [(q, a) for a in range(1, run["runs_per_question"] + 1) for q in question_set()["questions"] if (q["id"], a) not in done]


def _finish(conn: Conn, run_id: str, status: str, reason: str | None = None) -> None:
    conn.execute("UPDATE ai_visibility_runs SET status=%s, stop_reason=%s, finished_at=now() WHERE id=%s AND status='running'", (status, reason, run_id))
    audit(conn, actor=ACTOR, operation=f"ai_visibility_{status}", record_type="ai_visibility_run", record_id=run_id, detail={"reason": reason} if reason else {})


def step(conn: Conn, run_id: str, ask: Callable[[str, int], dict[str, Any]], *, limit: int = BATCH) -> dict[str, Any]:
    """Ask up to `limit` of the run's remaining questions. Every attempt leaves a row, also a failed one, so it is never asked twice."""
    from .sources.base import BudgetExceeded
    run = q1(conn, "SELECT * FROM ai_visibility_runs WHERE id=%s", (run_id,))
    out = {"asked": 0, "errors": 0, "left": 0, "status": run["status"] if run else "missing"}
    if not run or run["status"] != "running":
        return out
    firms = brands(conn)
    todo = _todo(conn, run)
    for q, attempt in todo[:limit]:
        row: dict[str, Any] = {"named_us": False, "our_position": None, "rivals": [], "cited_urls": [], "cited_us": False, "searches": 0, "cost": None,
                               "answer": None, "error": None, "model": run["model"]}
        try:
            data = ask(q["text"], attempt)
            a = read_answer(data)
            row.update(judge(a["text"], a["cited"], firms), cited_urls=a["cited"][:20], searches=a["searches"], cost=data.get("_cost"),
                       answer=a["text"][:ANSWER_KEEP], model=data.get("_model") or run["model"])
            if data.get("stop_reason") == "refusal" or not a["text"].strip():
                row["error"] = "no answer" if data.get("stop_reason") != "refusal" else "the model declined to answer"
        except BudgetExceeded:
            _finish(conn, run_id, "stopped", "the month's AI budget is spent")
            conn.commit()
            return {**out, "status": "stopped"}
        except Exception as exc:          # noqa: BLE001 - one failed question does not stop the check
            row["error"] = str(exc)[:300] or exc.__class__.__name__
        conn.execute("""INSERT INTO ai_visibility_answers(run_id, question_id, attempt, model, named_us, our_position, rivals, cited_urls, cited_us, searches,
                        cost_usd, answer, error) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (run_id, question_id, attempt) DO NOTHING""",
                     (run_id, q["id"], attempt, row["model"], row["named_us"], row["our_position"], row["rivals"], row["cited_urls"], row["cited_us"],
                      row["searches"], row["cost"], row["answer"], row["error"]))
        conn.commit()
        out["asked"] += 1
        out["errors"] += bool(row["error"])
    out["left"] = max(0, len(todo) - limit)
    if not out["left"]:
        _finish(conn, run_id, "done")
        out["status"] = "done"
    conn.commit()
    return out


def run_job(conn: Conn, job: dict[str, Any], *, ask_factory: Callable[[Conn, str], Callable[[str, int], dict[str, Any]]] | None = None) -> dict[str, Any]:
    """Worker job `ai_visibility`: one batch of a check, then the next batch is queued. A fake model can be passed in tests."""
    from .config import Settings
    st = Settings.from_env(require_auth=False)
    run_id = (job.get("payload") or {}).get("run_id")
    if not run_id:
        return {"status": "missing"}
    if ask_factory is not None:
        ask = ask_factory(conn, run_id)
    elif not (st.anthropic_api_key and st.anthropic_monthly_token_cap > 0):
        _finish(conn, run_id, "stopped", "no AI key or monthly token cap")
        conn.commit()
        return {"status": "stopped"}
    else:
        from . import budget, usage
        budget.set_cap(conn, "anthropic", "monthly", usage.period_now(), st.anthropic_monthly_token_cap, "tokens")
        conn.commit()
        ask = model_ask(conn, st, run_id)
    res = step(conn, run_id, ask)
    if res["status"] == "running" and res["left"]:
        n = q1(conn, "SELECT count(*) n FROM ai_visibility_answers WHERE run_id=%s", (run_id,))["n"]
        queue(conn, run_id, n)
        conn.commit()
    return res


def ready(st: Any) -> str | None:
    """Why a check cannot run now (None: it can)."""
    if not st.ai_visibility_enabled:
        return "switched off"
    if not (st.anthropic_api_key and st.anthropic_monthly_token_cap > 0):
        return "no AI key or monthly token cap"
    return None


def schedule(conn: Conn, now: datetime, st: Any | None = None) -> int:
    """The lane: a new check once a quarter, when switched on. Nothing while one runs."""
    from .config import Settings
    st = st or Settings.from_env(require_auth=False)
    if ready(st):
        return 0
    last = q1(conn, "SELECT started_at, status FROM ai_visibility_runs ORDER BY started_at DESC LIMIT 1")
    if last and (last["status"] == "running" or last["started_at"] > now - timedelta(days=EVERY_DAYS)):
        return 0
    rid = start(conn, st, ACTOR)
    return int(bool(rid and queue(conn, rid)))


def _rate(n: int, d: int) -> float | None:
    return round(n / d, 3) if d else None


def summary(conn: Conn, run_id: str | None = None) -> dict[str, Any] | None:
    """One check's result: how often we were named, by question, persona, market and language; the rivals named and the sites cited."""
    run = q1(conn, "SELECT * FROM ai_visibility_runs WHERE id=%s", (run_id,)) if run_id else \
        q1(conn, "SELECT * FROM ai_visibility_runs ORDER BY (status='done') DESC, started_at DESC LIMIT 1")
    if not run:
        return None
    rows = [r for r in qa(conn, "SELECT * FROM ai_visibility_answers WHERE run_id=%s", (run["id"],)) if not r["error"]]
    qs = {q["id"]: q for q in question_set()["questions"]}
    names = {r["key"]: r["name"] for r in qa(conn, "SELECT key, name FROM competitors")}

    def group(field: str) -> list[dict[str, Any]]:
        g: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            g.setdefault(str((qs.get(r["question_id"]) or {}).get(field) or "?"), []).append(r)
        return [{"key": k, "answers": len(v), "named": sum(x["named_us"] for x in v), "rate": _rate(sum(x["named_us"] for x in v), len(v))} for k, v in sorted(g.items())]

    per_q: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        per_q.setdefault(r["question_id"], []).append(r)
    questions = []
    for qid, q in qs.items():
        v = per_q.get(qid, [])
        pos = sorted(x["our_position"] for x in v if x["our_position"])
        questions.append({"id": qid, "text": q["text"], "persona": q["persona"], "market": q["market"], "language": q["language"], "answers": len(v),
                          "named": sum(x["named_us"] for x in v), "rate": _rate(sum(x["named_us"] for x in v), len(v)),
                          "median_position": pos[len(pos) // 2] if pos else None})
    rivals: dict[str, int] = {}
    sites: dict[str, int] = {}
    for r in rows:
        for k in set(r["rivals"] or []):
            rivals[k] = rivals.get(k, 0) + 1
        for h in {(urlparse(u).hostname or "").removeprefix("www.") for u in r["cited_urls"] or []} - {""}:
            sites[h] = sites.get(h, 0) + 1
    n = len(rows)
    errors = q1(conn, "SELECT count(*) n FROM ai_visibility_answers WHERE run_id=%s AND error IS NOT NULL", (run["id"],))["n"]
    cost = q1(conn, "SELECT coalesce(sum(cost_usd),0) c, coalesce(sum(searches),0) s FROM ai_visibility_answers WHERE run_id=%s", (run["id"],))
    return {"run": {"id": str(run["id"]), "status": run["status"], "stop_reason": run["stop_reason"], "model": run["model"], "version": run["question_set_version"],
                    "runs_per_question": run["runs_per_question"], "started_at": run["started_at"].isoformat(),
                    "finished_at": run["finished_at"].isoformat() if run["finished_at"] else None,
                    "expected": run["questions"] * run["runs_per_question"], "errors": errors, "searches": int(cost["s"]), "cost_usd": float(cost["c"])},
            "answers": n, "named": sum(r["named_us"] for r in rows), "rate": _rate(sum(r["named_us"] for r in rows), n),
            "cited_us": sum(r["cited_us"] for r in rows),
            "by_persona": group("persona"), "by_market": group("market"), "by_language": group("language"), "questions": questions,
            "rivals": sorted([{"key": k, "name": names.get(k, k), "answers": v, "rate": _rate(v, n)} for k, v in rivals.items()], key=lambda x: (-x["answers"], x["name"]))[:15],
            "sites": sorted([{"host": h, "answers": v} for h, v in sites.items()], key=lambda x: (-x["answers"], x["host"]))[:15]}


def history(conn: Conn, limit: int = 8) -> list[dict[str, Any]]:
    """Earlier checks with how often we were named in each, newest first: the trend across quarters."""
    return [{"id": str(r["id"]), "started_at": r["started_at"].isoformat(), "status": r["status"], "version": r["question_set_version"], "model": r["model"],
             "answers": r["n"], "rate": _rate(r["named"], r["n"])}
            for r in qa(conn, """SELECT r.id, r.started_at, r.status, r.question_set_version, r.model,
                                 count(a.id) FILTER (WHERE a.error IS NULL) n, count(a.id) FILTER (WHERE a.error IS NULL AND a.named_us) named
                                 FROM ai_visibility_runs r LEFT JOIN ai_visibility_answers a ON a.run_id = r.id
                                 GROUP BY r.id ORDER BY r.started_at DESC LIMIT %s""", (limit,))]


def next_due(conn: Conn, now: datetime | None = None) -> str | None:
    now = now or datetime.now(timezone.utc)
    last = q1(conn, "SELECT started_at FROM ai_visibility_runs ORDER BY started_at DESC LIMIT 1")
    return (max(now, last["started_at"] + timedelta(days=EVERY_DAYS)) if last else now).date().isoformat()


__all__ = ["question_set", "brands", "read_answer", "judge", "start", "step", "run_job", "schedule", "summary", "history", "ready"]
