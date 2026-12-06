"""Collection pipeline (spec 4.1-4.4, 6; GEO-007, GEO-008): batches, the budget-gated worker, raw storage, normalization, extraction.

A batch is panel x provider configurations x repetitions, frozen when it is submitted. Its runs are created up front in a seeded random
order (providers and prompts interleaved, so a slow provider or a mid-batch model change does not hit one segment only) and worked by the
``geo_batch`` job, a few at a time, each run committed on its own:

    queued -> running -> extracted                      answer stored, normalized and read by the extractor
                      -> rate_limited / retryable_failure   released, retried later with backoff (MAX_ATTEMPTS)
                      -> uncertain                      request sent, no answer: settled at the estimate, never retried
                      -> permanent_failure              auth / bad request / out of credit (the last stops the batch)
                      -> blocked_budget                 the monthly cap would be exceeded: the batch stops

Spend is gated twice before every call: the GEO monthly USD cap (``provider_budgets`` provider 'geo', kind 'monthly') and, for
Anthropic, the app's existing monthly token cap. A run whose reservation is refused is never sent.

Metrics are not computed here: the batch's snapshot is frozen by ``metrics.snapshot`` once the batch completes.
"""
from __future__ import annotations

import hashlib
import random
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import httpx

from .. import budget, usage
from ..audit import audit
from ..config import DEV_ENVS
from ..db import Conn, canonical_json, jb, q1, qa
from ..sources.base import BudgetExceeded
from . import extract as X
from . import providers as P
from . import registry as R
from . import urls as U

JOB = "geo_batch"
ACTOR = "geo-worker"
NORMALIZER_VERSION = "norm-1"
MAX_ATTEMPTS = 4
BACKOFF = (60, 300, 900, 3600)
STEP_SECONDS = 150            # stop starting new calls after this long; the job requeues itself (the lease is 300 s)
STALE_RUNNING = timedelta(minutes=15)
MAX_RUNS_PER_BATCH = 3000
WAITING = ("queued", "rate_limited", "retryable_failure")
USAGE_BASIS = {"provider_reported": "reported", "unknown": "unmetered"}     # provider_usage keeps three bases
OPEN = (*WAITING, "running")


class CollectError(ValueError):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------------------------------------------------------- caps
def set_caps(conn: Conn, st: Any) -> str:
    """This month's caps from configuration (a cap of 0 blocks every paid call)."""
    period = usage.period_now()
    budget.set_cap(conn, "geo", "monthly", period, float(st.geo_monthly_cap_usd or 0), "usd")
    budget.set_cap(conn, "anthropic", "monthly", period, float(st.anthropic_monthly_token_cap or 0), "tokens")
    return period


def spend(conn: Conn) -> dict[str, Any]:
    period = usage.period_now()
    r = q1(conn, "SELECT cap, reserved, spent FROM provider_budgets WHERE provider='geo' AND kind='monthly' AND period=%s", (period,))
    return {"period": period, "cap_usd": float(r["cap"]) if r else 0.0, "reserved_usd": float(r["reserved"]) if r else 0.0,
            "spent_usd": float(r["spent"]) if r else 0.0, "remaining_usd": float(r["cap"] - r["reserved"] - r["spent"]) if r else 0.0}


# ---------------------------------------------------------------------------------------------------------------------------- planning
def _surfaces(st: Any, surfaces: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Validate the requested provider/mode pairs and attach status, model and per-call estimate."""
    if not surfaces:
        raise CollectError("choose at least one provider")
    out, seen = [], set()
    for s in surfaces:
        prov, mode = s.get("provider"), s.get("mode") or "natural_search"
        if prov not in P.MODES:
            raise CollectError(f"unknown provider {prov!r}")
        if mode not in P.MODES[prov]:
            raise CollectError(f"{prov} does not support {mode}")
        if (prov, mode) in seen:
            continue
        seen.add((prov, mode))
        stt = P.status(st, prov)
        model = stt["model"]
        out.append({"provider": prov, "mode": mode, "model": model, "blocked": stt["blocked"], "synthetic": stt["synthetic"],
                    "per_call_usd": P.estimate(st, prov, mode, model or "") if not stt["blocked"] else None})
    if len({x["synthetic"] for x in out}) > 1:
        raise CollectError("synthetic fixture answers cannot be mixed with real providers in one batch")
    return out


def estimate(conn: Conn, st: Any, *, panel_id: str, surfaces: list[dict[str, str]], repetitions: int) -> dict[str, Any]:
    """What a batch would cost and whether it can run (GEO-007: shown and confirmed before submission)."""
    panel = q1(conn, "SELECT id, key, version, status, kind FROM geo_panels WHERE id=%s", (panel_id,))
    if not panel:
        raise CollectError("panel not found")
    if not 1 <= int(repetitions) <= 10:
        raise CollectError("repetitions must be between 1 and 10")
    prompts = int(q1(conn, "SELECT count(*) n FROM geo_panel_members WHERE panel_id=%s", (panel_id,))["n"])
    sfs = _surfaces(st, surfaces)
    runs = prompts * len(sfs) * int(repetitions)
    blocked = [f"{s['provider']}: {s['blocked']}" for s in sfs if s["blocked"]]
    total = None if blocked else round(sum((s["per_call_usd"] or 0) * prompts * int(repetitions) for s in sfs), 4)
    room = spend(conn)
    reasons = list(blocked)
    if panel["status"] == "retired":
        reasons.append("the panel is retired")
    if runs > MAX_RUNS_PER_BATCH:
        reasons.append(f"{runs} runs is more than one batch may hold ({MAX_RUNS_PER_BATCH})")
    synthetic = all(s["synthetic"] for s in sfs)
    room["cap_usd"] = float(st.geo_monthly_cap_usd or 0)             # the configured cap applies even before this month's row exists
    room["remaining_usd"] = round(max(0.0, room["cap_usd"] - room["spent_usd"] - room["reserved_usd"]), 4)
    if total is not None and not synthetic and total > room["remaining_usd"]:
        reasons.append(f"the estimate (${total:.2f}) is more than this month's remaining budget (${room['remaining_usd']:.2f})")
    return {"panel": {k: (str(v) if k == "id" else v) for k, v in panel.items()}, "prompts": prompts, "repetitions": int(repetitions),
            "surfaces": sfs, "runs": runs, "estimate_usd": total, "synthetic": synthetic, "budget": room, "blocked": reasons or None,
            "benchmark_allowed": panel["status"] == "approved"}


def submit(conn: Conn, st: Any, actor: str, *, panel_id: str, surfaces: list[dict[str, str]], repetitions: int, purpose: str = "benchmark",
           confirm_usd: float | None = None, seed: int | None = None) -> dict[str, Any]:
    """Create a batch and its runs, then queue the worker. The caller must confirm the estimate (``confirm_usd`` >= estimate)."""
    if purpose not in ("benchmark", "manual_test", "smoke"):
        raise CollectError("unknown purpose")
    est = estimate(conn, st, panel_id=panel_id, surfaces=surfaces, repetitions=repetitions)
    if est["blocked"]:
        raise CollectError("; ".join(est["blocked"]))
    if purpose == "benchmark" and not est["benchmark_allowed"]:
        raise CollectError("a benchmark batch needs an approved panel (draft panels can be used for manual tests)")
    if not est["synthetic"]:
        if confirm_usd is None or float(confirm_usd) + 1e-9 < float(est["estimate_usd"] or 0):
            raise CollectError(f"confirm the estimated cost (${est['estimate_usd']:.2f}) to start")
    elif st.env not in DEV_ENVS:
        raise CollectError("fixture answers exist only in development and test")
    cohort = R.latest_cohort(conn)
    seed = int(seed if seed is not None else random.SystemRandom().randrange(1, 2**62))
    configs = [(s, P.config_id(conn, s["provider"], s["mode"], s["model"])) for s in est["surfaces"]]
    bid = str(conn.execute(
        "INSERT INTO geo_batches(panel_id, cohort_id, purpose, report_cohort, repetitions, provider_config_ids, estimate_usd, synthetic, seed, requested_by) "
        "VALUES (%s,%s,%s,%s,%s,%s::uuid[],%s,%s,%s,%s) RETURNING id",
        (panel_id, cohort["id"] if cohort else None, purpose, f"{cohort['key']}@v{cohort['version']}" if cohort else "none", int(repetitions),
         [c for _, c in configs], est["estimate_usd"], est["synthetic"], seed, actor)).fetchone()["id"])
    members = R.panel_members(conn, panel_id)
    cells = [(m, s, cid, rep) for m in members for s, cid in configs for rep in range(1, int(repetitions) + 1)]
    random.Random(seed).shuffle(cells)
    for ord_, (m, s, cid, rep) in enumerate(cells):
        conn.execute("INSERT INTO geo_runs(batch_id, prompt_version_id, provider_config_id, repetition, ord, idempotency_key, est_cost_usd) "
                     "VALUES (%s,%s,%s,%s,%s,%s,%s)", (bid, m["id"], cid, rep, ord_, f"geo:{bid}:{m['id']}:{cid}:{rep}", s["per_call_usd"]))
    audit(conn, actor=actor, operation="geo_batch_submitted", record_type="geo_batch", record_id=bid,
          detail={"panel": est["panel"]["key"], "panel_version": est["panel"]["version"], "runs": len(cells), "estimate_usd": est["estimate_usd"],
                  "surfaces": [f"{s['provider']}/{s['mode']}/{s['model']}" for s in est["surfaces"]], "purpose": purpose, "synthetic": est["synthetic"]})
    queue(conn, bid, 0)
    return {"batch_id": bid, "runs": len(cells), "estimate_usd": est["estimate_usd"], "synthetic": est["synthetic"]}


def queue(conn: Conn, batch_id: str, step: int | str, run_after: datetime | None = None) -> None:
    from ..jobs.queue import enqueue
    enqueue(conn, JOB, {"batch_id": batch_id}, idempotency_key=f"geo-batch:{batch_id}:{step}", run_after=run_after, max_attempts=3,
            correlation_id=f"geo:{batch_id}")


def cancel(conn: Conn, batch_id: str, actor: str) -> int:
    b = q1(conn, "SELECT status FROM geo_batches WHERE id=%s FOR UPDATE", (batch_id,))
    if not b:
        raise CollectError("batch not found")
    if b["status"] not in ("queued", "running"):
        raise CollectError(f"batch is {b['status']}")
    n = conn.execute("UPDATE geo_runs SET status='canceled', finished_at=now() WHERE batch_id=%s AND status = ANY(%s)", (batch_id, list(WAITING))).rowcount
    conn.execute("UPDATE geo_batches SET status='canceled', stop_reason=%s, finished_at=now() WHERE id=%s", (f"canceled by {actor}", batch_id))
    audit(conn, actor=actor, operation="geo_batch_canceled", record_type="geo_batch", record_id=batch_id, detail={"runs_canceled": n})
    return int(n)


# ---------------------------------------------------------------------------------------------------------------------------- storage
def _fingerprint(text: str | None) -> str | None:
    if not text:
        return None
    return hashlib.sha256(re.sub(r"\s+", " ", text.strip().lower()).encode()).hexdigest()


def store_raw(conn: Conn, run_id: str, res: P.RunResult) -> None:
    if res.raw is None:
        return
    payload = canonical_json(res.raw)
    conn.execute("INSERT INTO geo_raw_responses(run_id, payload, payload_sha256, provider_response_id, http_status, adapter_version) "
                 "VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT (run_id) DO NOTHING",
                 (run_id, jb(res.raw), hashlib.sha256(payload.encode()).hexdigest(), res.provider_response_id, res.http_status, P.ADAPTER_VERSION))


def _site_maps(brands: list[dict[str, Any]]) -> tuple[set[str], dict[str, str], dict[str, str]]:
    owned, comp, ids = set(), {}, {}
    for b in brands:
        ids[b["key"]] = str(b["id"])
        for d in b.get("official_domains") or []:
            dom = U.registrable_domain(d.lower())
            if b["is_target"]:
                owned.add(dom)
            else:
                comp[dom] = b["key"]
    return owned, comp, ids


def store_sources(conn: Conn, answer_id: str, sources: list[P.SourceRef], brands: list[dict[str, Any]]) -> int:
    owned, comp, ids = _site_maps(brands)
    target = next((str(b["id"]) for b in brands if b["is_target"]), None)
    ords: dict[str, int] = {}
    n = 0
    for s in sources:
        norm = U.normalize(s.url, s.title)
        if not norm:
            continue
        kind, owner = U.classify(norm.registrable_domain, owned, comp)
        owner_id = target if kind == "owned" else ids.get(owner) if owner else None
        sid = conn.execute(
            "INSERT INTO geo_sources(canonical_url, host, registrable_domain, precision, source_type, owner_brand_id) VALUES (%s,%s,%s,%s,%s,%s) "
            "ON CONFLICT (canonical_url) DO UPDATE SET last_seen=now() RETURNING id",
            (norm.canonical_url, norm.host, norm.registrable_domain, norm.precision, kind, owner_id)).fetchone()["id"]
        o = ords.get(s.relation, 0)
        ords[s.relation] = o + 1
        conn.execute("INSERT INTO geo_answer_sources(answer_id, source_id, relation, original_url, title, text_start, text_end, ord) "
                     "VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (answer_id, relation, ord) DO NOTHING",
                     (answer_id, sid, s.relation, s.url[:2000], (s.title or None) and s.title[:500], s.text_start,
                      s.text_end if s.text_start is not None else None, o))
        n += 1
    return n


def store_extraction(conn: Conn, answer_id: str, text: str, brands: list[dict[str, Any]], prompt_kind: str) -> X.Extraction:
    """Persist one extractor version's reading of an answer (idempotent per answer and version)."""
    ex = X.extract(text, brands, prompt_kind=prompt_kind)
    created = conn.execute("INSERT INTO geo_extractions(answer_id, extractor_version, method, detail) VALUES (%s,%s,'rules',%s) "
                           "ON CONFLICT DO NOTHING RETURNING answer_id", (answer_id, X.VERSION, jb(ex.detail))).fetchone()
    if not created:
        return ex
    for bid, m in ex.mentions.items():
        conn.execute("INSERT INTO geo_mentions(answer_id, brand_id, extractor_version, spans, first_offset) VALUES (%s,%s,%s,%s,%s)",
                     (answer_id, bid, X.VERSION, jb(m["spans"]), m["first_offset"]))
    for bid, r in ex.recommendations.items():
        conn.execute("INSERT INTO geo_recommendations(answer_id, brand_id, extractor_version, relation, rank, in_ordered_list, rationale, confidence) "
                     "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)", (answer_id, bid, X.VERSION, r["relation"], r["rank"], r["in_ordered_list"],
                                                          (r.get("rationale") or "")[:500] or None, r["confidence"]))
    return ex


def _validity(res: P.RunResult) -> tuple[bool, str | None]:
    if res.status == "success" and (res.answer_text or "").strip():
        return True, None
    return False, {"partial": "truncated answer", "refused": "the provider declined to answer", "no_ai_answer": "no AI answer was shown",
                   "error": res.error or "no answer"}.get(res.status, res.status)


def store_answer(conn: Conn, run: dict[str, Any], res: P.RunResult, brands: list[dict[str, Any]]) -> str:
    """Normalize a provider answer: the answer row, its sources and the extractor's reading. Returns the answer id."""
    valid, reason = _validity(res)
    aid = conn.execute(
        "INSERT INTO geo_answers(run_id, status, valid, invalid_reason, text, actual_model, provider_response_id, search_used, exposed_queries, "
        "effective_locale, fingerprint, observed_at, normalizer_version) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
        "ON CONFLICT (run_id) DO UPDATE SET run_id=EXCLUDED.run_id RETURNING id",
        (run["id"], res.status, valid, reason, res.answer_text, res.actual_model, res.provider_response_id, res.search_used,
         res.exposed_search_queries, res.effective_locale, _fingerprint(res.answer_text), res.observed_at, NORMALIZER_VERSION)).fetchone()["id"]
    store_sources(conn, str(aid), res.sources, brands)
    if res.answer_text:
        store_extraction(conn, str(aid), res.answer_text, brands, run.get("prompt_kind") or "commercial")
    return str(aid)


def reprocess(conn: Conn, *, limit: int = 500) -> int:
    """Read answers the current extractor version has not read yet (after an extractor change). Older versions' rows are kept."""
    brands = R.brands(conn)
    rows = qa(conn, "SELECT a.id, a.text, p.kind FROM geo_answers a JOIN geo_runs r ON r.id=a.run_id JOIN geo_prompt_versions v ON v.id=r.prompt_version_id "
                    "JOIN geo_prompts p ON p.id=v.prompt_id WHERE a.text IS NOT NULL AND NOT EXISTS (SELECT 1 FROM geo_extractions e "
                    "WHERE e.answer_id=a.id AND e.extractor_version=%s) ORDER BY a.observed_at LIMIT %s", (X.VERSION, limit))
    for r in rows:
        store_extraction(conn, str(r["id"]), r["text"], brands, r["kind"])
    return len(rows)


# ---------------------------------------------------------------------------------------------------------------------------- worker
AdapterFactory = Callable[[str], P.Adapter]


def _finish_batch(conn: Conn, batch_id: str, status: str, reason: str | None = None) -> None:
    conn.execute("UPDATE geo_batches SET status=%s, stop_reason=coalesce(%s, stop_reason), finished_at=now() WHERE id=%s AND status IN ('queued','running')",
                 (status, reason, batch_id))
    if status in ("blocked_budget", "failed"):
        conn.execute("UPDATE geo_runs SET status=%s, finished_at=now() WHERE batch_id=%s AND status = ANY(%s)",
                     ("blocked_budget" if status == "blocked_budget" else "canceled", batch_id, list(WAITING)))
    audit(conn, actor=ACTOR, operation=f"geo_batch_{status}", record_type="geo_batch", record_id=batch_id, detail={"reason": reason} if reason else {})
    if status == "complete":
        from . import metrics
        metrics.snapshot(conn, batch_id)


def recover_stale(conn: Conn) -> int:
    """Runs left 'running' by a worker that died: the request may have been sent, so they are uncertain (settled at the estimate)."""
    rows = qa(conn, "SELECT r.id, r.attempts, r.est_cost_usd, c.provider FROM geo_runs r JOIN geo_provider_configs c ON c.id=r.provider_config_id "
                    "WHERE r.status='running' AND r.started_at < now() - %s FOR UPDATE OF r SKIP LOCKED", (STALE_RUNNING,))
    for r in rows:
        _settle(conn, r, float(r["est_cost_usd"] or 0), None, "uncertain")
        conn.execute("UPDATE geo_runs SET status='uncertain', error_class='uncertain', error='worker stopped during the call', finished_at=now(), "
                     "cost_usd=est_cost_usd, cost_basis='reserved_estimate' WHERE id=%s", (r["id"],))
    return len(rows)


def _keys(run: dict[str, Any]) -> tuple[str, str]:
    k = f"geo:{run['id']}:{run['attempts']}"
    return k, f"{k}:tokens"


def _token_estimate(provider: str, mode: str) -> float:
    ti, to, _ = P.ESTIMATE.get((provider, mode), (2000, 2000, 1))
    return float(ti + to)


def _reserve(conn: Conn, run: dict[str, Any]) -> None:
    period = usage.period_now()
    usd_key, tok_key = _keys(run)
    if run["provider"] == "fixture":
        return
    budget.reserve(conn, "geo", "monthly", period, float(run["est_cost_usd"] or 0), key=usd_key, ref_type="geo_run", ref_id=str(run["id"]), purpose=JOB)
    if run["provider"] == "anthropic":     # the app-wide Anthropic token cap applies as well
        budget.reserve(conn, "anthropic", "monthly", period, _token_estimate("anthropic", run["mode"]), key=tok_key, ref_type="geo_run",
                       ref_id=str(run["id"]), purpose=JOB)


def _settle(conn: Conn, run: dict[str, Any], usd: float, tokens: float | None, how: str) -> None:
    """how: 'settle' (actual spend), 'uncertain' (spend unknown: settle at the reservation) or 'release' (nothing was spent)."""
    if run["provider"] == "fixture":
        return
    period = usage.period_now()
    usd_key, tok_key = _keys(run)
    est = float(run["est_cost_usd"] or 0)
    tok_est = _token_estimate("anthropic", run.get("mode") or "natural_search")
    if how == "release":
        budget.release(conn, "geo", "monthly", period, est, key=usd_key)
        if run["provider"] == "anthropic":
            budget.release(conn, "anthropic", "monthly", period, tok_est, key=tok_key)
        return
    budget.settle(conn, "geo", "monthly", period, est, usd if how == "settle" else est, key=usd_key)
    if run["provider"] == "anthropic":
        budget.settle(conn, "anthropic", "monthly", period, tok_est, tokens if (how == "settle" and tokens is not None) else tok_est, key=tok_key)


def _claim(conn: Conn, batch_id: str) -> dict[str, Any] | None:
    return q1(conn, "UPDATE geo_runs r SET status='running', attempts=attempts+1, started_at=now(), next_attempt_at=NULL WHERE id = ("
                    " SELECT id FROM geo_runs WHERE batch_id=%s AND status = ANY(%s) AND (next_attempt_at IS NULL OR next_attempt_at <= now()) "
                    " ORDER BY ord FOR UPDATE SKIP LOCKED LIMIT 1) RETURNING r.*", (batch_id, list(WAITING)))


def _context(conn: Conn, run: dict[str, Any]) -> dict[str, Any]:
    ctx = q1(conn, "SELECT v.text, v.language, v.market, p.kind AS prompt_kind, c.provider, c.mode, c.surface, c.model_id FROM geo_prompt_versions v "
                   "JOIN geo_prompts p ON p.id=v.prompt_id, geo_provider_configs c WHERE v.id=%s AND c.id=%s",
             (run["prompt_version_id"], run["provider_config_id"]))
    return {**run, **ctx}


def process_run(conn: Conn, run: dict[str, Any], adapter: P.Adapter, brands: list[dict[str, Any]]) -> str:
    """Execute one claimed run end to end. Returns the run's new status. Commits before the provider call and after storing."""
    run = _context(conn, run)
    try:
        _reserve(conn, run)
    except BudgetExceeded as exc:
        conn.execute("UPDATE geo_runs SET status='blocked_budget', error_class='budget', error=%s, finished_at=now() WHERE id=%s", (str(exc)[:300], run["id"]))
        conn.commit()
        return "blocked_budget"
    conn.commit()
    req = P.RunRequest(run_id=str(run["id"]), prompt=run["text"], prompt_version_id=str(run["prompt_version_id"]), provider=run["provider"],
                       surface=run["surface"], model_id=run["model_id"], mode=run["mode"], language=run["language"], requested_market=run["market"])
    try:
        res = adapter.execute(req)
    except Exception as exc:        # noqa: BLE001 - an adapter bug after sending must not cause a second paid call
        res = P.RunResult(run_id=str(run["id"]), status="error", observed_at=P.now(), error_class="uncertain", error=f"{type(exc).__name__}: {exc}"[:300])
    cls = res.error_class if res.status == "error" else None
    tokens = float((res.input_tokens or 0) + (res.output_tokens or 0)) if res.input_tokens is not None else None
    if cls not in ("rate_limited", "retryable"):     # one raw row per run: a retried run keeps the response of its final attempt
        store_raw(conn, str(run["id"]), res)
    if cls in ("rate_limited", "retryable"):
        _settle(conn, run, 0.0, None, "release")
        attempts = int(run["attempts"])
        if attempts >= MAX_ATTEMPTS:
            new = "permanent_failure"
            conn.execute("UPDATE geo_runs SET status=%s, error_class=%s, error=%s, finished_at=now() WHERE id=%s", (new, cls, res.error, run["id"]))
        else:
            new = "rate_limited" if cls == "rate_limited" else "retryable_failure"
            wait = max(float(res.retry_after or 0), BACKOFF[min(attempts - 1, len(BACKOFF) - 1)])
            conn.execute("UPDATE geo_runs SET status=%s, error_class=%s, error=%s, next_attempt_at=now() + make_interval(secs => %s) WHERE id=%s",
                         (new, cls, res.error, wait, run["id"]))
    elif cls in ("permanent", "billing"):
        _settle(conn, run, 0.0, None, "release")
        new = "permanent_failure"
        conn.execute("UPDATE geo_runs SET status=%s, error_class=%s, error=%s, finished_at=now() WHERE id=%s", (new, cls, res.error, run["id"]))
    elif cls is not None:          # uncertain (or anything unknown): spend may have happened, never retried
        _settle(conn, run, 0.0, None, "uncertain")
        new = "uncertain"
        conn.execute("UPDATE geo_runs SET status='uncertain', error_class=%s, error=%s, cost_usd=est_cost_usd, cost_basis='reserved_estimate', "
                     "finished_at=now() WHERE id=%s", (cls, res.error, run["id"]))
    else:
        actual = res.cost_usd if res.cost_usd is not None else float(run["est_cost_usd"] or 0)
        basis = res.cost_basis if res.cost_usd is not None else "reserved_estimate"
        _settle(conn, run, actual, tokens, "settle")
        store_answer(conn, run, res, brands)
        new = "extracted"
        conn.execute("UPDATE geo_runs SET status='extracted', cost_usd=%s, cost_basis=%s, tokens_in=%s, tokens_out=%s, searches=%s, error_class=NULL, "
                     "error=NULL, finished_at=now() WHERE id=%s", (actual, basis, res.input_tokens, res.output_tokens, res.searches, run["id"]))
        if run["provider"] != "fixture":
            usage.record(conn, provider=run["provider"], operation=JOB, units=tokens or 0, unit="tokens", tokens_in=res.input_tokens,
                         tokens_out=res.output_tokens, cost_usd=actual, cost_basis=USAGE_BASIS.get(basis, "estimated"), query=run["text"][:300],
                         detail={"batch_id": str(run["batch_id"]), "run_id": str(run["id"]), "mode": run["mode"], "searches": res.searches})
    conn.commit()
    return "billing" if cls == "billing" else new


def step(conn: Conn, batch_id: str, factory: AdapterFactory, *, seconds: float = STEP_SECONDS, job_id: str | None = None) -> dict[str, Any]:
    """Work a batch's due runs until the time budget is used. Returns counts and the batch status."""
    from ..jobs.queue import set_stage
    b = q1(conn, "SELECT * FROM geo_batches WHERE id=%s", (batch_id,))
    out: dict[str, Any] = {"processed": 0, "by_status": {}, "status": b["status"] if b else "missing"}
    if not b or b["status"] not in ("queued", "running"):
        return out
    if b["status"] == "queued":
        conn.execute("UPDATE geo_batches SET status='running', started_at=coalesce(started_at, now()) WHERE id=%s", (batch_id,))
    recover_stale(conn)
    conn.commit()
    brands = R.brands(conn)
    adapters: dict[str, P.Adapter] = {}
    t0 = time.monotonic()
    while time.monotonic() - t0 < seconds:
        if q1(conn, "SELECT status FROM geo_batches WHERE id=%s", (batch_id,))["status"] != "running":     # canceled meanwhile
            break
        run = _claim(conn, batch_id)
        conn.commit()
        if not run:
            break
        prov = q1(conn, "SELECT provider FROM geo_provider_configs WHERE id=%s", (run["provider_config_id"],))["provider"]
        if job_id:
            set_stage(conn, job_id, "fetching")       # extends the job lease before a call that can take two minutes
        try:
            adapter = adapters.get(prov) or adapters.setdefault(prov, factory(prov))
        except PermissionError as exc:                # the provider became blocked (key removed, paid runs switched off)
            conn.execute("UPDATE geo_runs SET status='queued', attempts=attempts-1, started_at=NULL WHERE id=%s", (run["id"],))
            _finish_batch(conn, batch_id, "failed", str(exc))
            conn.commit()
            out["status"] = "failed"
            return out
        new = process_run(conn, run, adapter, brands)
        out["processed"] += 1
        out["by_status"][new] = out["by_status"].get(new, 0) + 1
        if new == "blocked_budget":
            _finish_batch(conn, batch_id, "blocked_budget", "the monthly GEO budget is spent; the remaining runs were not sent")
            conn.commit()
            out["status"] = "blocked_budget"
            return out
        if new == "billing":
            _finish_batch(conn, batch_id, "failed", f"{prov}: the provider account is out of credit")
            conn.commit()
            out["status"] = "failed"
            return out
    left = q1(conn, "SELECT count(*) FILTER (WHERE status = ANY(%s)) n, min(next_attempt_at) FILTER (WHERE status = ANY(%s)) nxt FROM geo_runs WHERE batch_id=%s",
              (list(OPEN), list(WAITING), batch_id))
    out["left"] = int(left["n"])
    out["next_attempt_at"] = left["nxt"]
    st = q1(conn, "SELECT status FROM geo_batches WHERE id=%s", (batch_id,))["status"]
    if st == "running" and not out["left"]:
        _finish_batch(conn, batch_id, "complete")
        st = "complete"
    conn.commit()
    out["status"] = st
    return out


def default_factory(st: Any) -> tuple[AdapterFactory, httpx.Client]:
    client = httpx.Client(timeout=P.TIMEOUT)
    return (lambda provider: P.adapter(st, provider, client)), client


def run_job(conn: Conn, job: dict[str, Any], *, factory: AdapterFactory | None = None, seconds: float = STEP_SECONDS, st: Any | None = None) -> dict[str, Any]:
    """Worker job ``geo_batch``: one time-boxed step of a batch, then the next step is queued while runs remain."""
    from ..config import Settings
    st = st or Settings.from_env(require_auth=False)
    batch_id = (job.get("payload") or {}).get("batch_id")
    if not batch_id:
        return {"status": "missing"}
    client = None
    if factory is None:
        if not st.geo_enabled:
            _finish_batch(conn, batch_id, "failed", "the AI search module is switched off (RI_GEO_ENABLED)")
            conn.commit()
            return {"status": "failed"}
        factory, client = default_factory(st)
    set_caps(conn, st)
    conn.commit()
    try:
        res = step(conn, batch_id, factory, seconds=seconds, job_id=str(job["id"]) if job.get("id") else None)
    finally:
        if client is not None:
            client.close()
    if res["status"] == "running" and res.get("left"):
        n = int(q1(conn, "SELECT count(*) n FROM geo_runs WHERE batch_id=%s AND status <> ALL(%s)", (batch_id, list(OPEN)))["n"])
        nxt = res.get("next_attempt_at")
        due_now = q1(conn, "SELECT 1 FROM geo_runs WHERE batch_id=%s AND status='queued' LIMIT 1", (batch_id,))
        queue(conn, batch_id, f"{n}:{time.time_ns()}", None if due_now else nxt)
        conn.commit()
    return {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in res.items()}


def progress(conn: Conn, batch_id: str) -> dict[str, Any]:
    rows = qa(conn, "SELECT c.provider, c.mode, r.status, count(*) n, sum(r.cost_usd) cost FROM geo_runs r JOIN geo_provider_configs c ON c.id=r.provider_config_id "
                    "WHERE r.batch_id=%s GROUP BY 1,2,3 ORDER BY 1,2,3", (batch_id,))
    total = sum(r["n"] for r in rows)
    done = sum(r["n"] for r in rows if r["status"] not in OPEN)
    return {"total": total, "done": done, "cost_usd": round(sum(float(r["cost"] or 0) for r in rows), 4),
            "by_provider": [{**r, "cost": float(r["cost"]) if r["cost"] is not None else None} for r in rows]}


__all__ = ["estimate", "submit", "cancel", "run_job", "step", "process_run", "reprocess", "progress", "set_caps", "spend", "CollectError", "JOB"]


# ---------------------------------------------------------------------------------------------------------------------------- schedule
SCHEDULE_REPETITIONS = 3
SCHEDULE_EVERY = timedelta(days=7)


def schedule_ready(st: Any) -> str | None:
    """Why the weekly benchmark cannot run (None: it can). Every switch must be on: the module, paid runs, the schedule and a cap."""
    if not st.geo_enabled:
        return "the module is switched off (RI_GEO_ENABLED)"
    if not st.geo_schedule_enabled:
        return "the weekly benchmark is switched off (RI_GEO_SCHEDULE_ENABLED)"
    if not st.geo_paid_runs_enabled or float(st.geo_monthly_cap_usd or 0) <= 0:
        return "paid runs are switched off or there is no monthly cap"
    return None


def schedule(conn: Conn, now: datetime, st: Any | None = None) -> int:
    """The lane: once a week, the most recently approved benchmark panel on every provider that can collect (natural search), within the
    month's remaining budget. Nothing while a batch runs, nothing without an approved panel, nothing when any switch is off."""
    from ..config import Settings
    st = st or Settings.from_env(require_auth=False)
    if schedule_ready(st):
        return 0
    if q1(conn, "SELECT 1 FROM geo_batches WHERE status IN ('queued','running') LIMIT 1"):
        return 0
    last = q1(conn, "SELECT created_at FROM geo_batches WHERE purpose='benchmark' AND requested_by=%s ORDER BY created_at DESC LIMIT 1", (ACTOR,))
    if last and last["created_at"] > now - SCHEDULE_EVERY:
        return 0
    panel = q1(conn, "SELECT id FROM geo_panels WHERE status='approved' AND kind='benchmark' ORDER BY approved_at DESC LIMIT 1")
    if not panel:
        return 0
    surfaces = [{"provider": s["provider"], "mode": "natural_search"} for s in P.all_status(st)
                if not s["blocked"] and not s["synthetic"] and "natural_search" in s["modes"]]
    if not surfaces:
        return 0
    set_caps(conn, st)
    est = estimate(conn, st, panel_id=str(panel["id"]), surfaces=surfaces, repetitions=SCHEDULE_REPETITIONS)
    if est["blocked"]:
        audit(conn, actor=ACTOR, operation="geo_benchmark_skipped", record_type="geo_panel", record_id=str(panel["id"]), detail={"reasons": est["blocked"]})
        return 0
    submit(conn, st, ACTOR, panel_id=str(panel["id"]), surfaces=surfaces, repetitions=SCHEDULE_REPETITIONS, purpose="benchmark",
           confirm_usd=est["estimate_usd"])
    return 1
