"""GEO collection (spec 4.4, 6; GEO-007/008) and metrics (spec 5; GEO-010/017): a batch from submission to frozen snapshot, the spend
gate, retries, uncertain outcomes, stale runs, human review overrides and drift. Fixture answers are synthetic (dev/test only); the
paid-path tests use scripted fake adapters, never the network."""
from __future__ import annotations

import dataclasses

import pytest

from ri import competitors as ct
from ri.aisearch import collect as C
from ri.aisearch import metrics as M
from ri.aisearch import providers as P
from ri.aisearch import registry as R
from ri.config import Settings
from ri.db import q1, qa

FIXTURE = [{"provider": "fixture", "mode": "natural_search"}]


@pytest.fixture()
def st():
    return dataclasses.replace(Settings.from_env(require_auth=False), env="test", geo_enabled=True)


@pytest.fixture()
def paid(st):
    return dataclasses.replace(st, anthropic_api_key="test-key", anthropic_model="claude-haiku-5-5", geo_paid_runs_enabled=True,
                               geo_monthly_cap_usd=10.0, anthropic_monthly_token_cap=10_000_000)


@pytest.fixture()
def seeded(conn):
    ct.load_seed(conn)
    R.seed(conn)
    conn.commit()
    return {r["key"]: str(r["id"]) for r in qa(conn, "SELECT id, key FROM geo_panels")}


def approve(conn, panel_id):
    R.approve_panel(conn, panel_id, "tester")
    conn.commit()


def small_panel(conn, n=3):
    vids = [str(r["id"]) for r in qa(conn, "SELECT v.id FROM geo_prompt_versions v JOIN geo_prompts p ON p.id=v.prompt_id WHERE p.kind='commercial' "
                                           "ORDER BY p.code LIMIT %s", (n,))]
    pid = R.create_panel(conn, "tester", key=f"small-{n}", kind="benchmark", prompt_version_ids=vids)
    conn.commit()
    return pid


def job(bid):
    return {"id": None, "payload": {"batch_id": bid}}


class Scripted:
    """A fake paid adapter: returns the scripted RunResult kinds in order, then successes."""
    provider = "anthropic"

    def __init__(self, script=()):
        self.script, self.calls = list(script), 0

    def execute(self, req):
        self.calls += 1
        kind = self.script.pop(0) if self.script else "ok"
        if kind == "ok":
            return P.RunResult(run_id=req.run_id, status="success", observed_at=P.now(), answer_text="1. **Netguru**\n2. **The Codest**\n",
                               sources=[P.SourceRef(url="https://thecodest.co/case-studies/?utm_source=x", relation="cited"),
                                        P.SourceRef(url="https://clutch.co/profile/the-codest", relation="cited")],
                               search_used=True, input_tokens=1000, output_tokens=100, searches=1, cost_usd=0.002, cost_basis="estimated_list_price",
                               raw={"ok": True}, http_status=200)
        return P.RunResult(run_id=req.run_id, status="error", observed_at=P.now(), error_class=kind, error=kind, retry_after=0, raw={"e": kind})


# ---------------------------------------------------------------------------------------------------------------------------- fixture batch
def test_a_fixture_batch_runs_end_to_end_and_freezes_its_metrics(conn, st, seeded):
    approve(conn, seeded["pilot-30"])
    est = C.estimate(conn, st, panel_id=seeded["pilot-30"], surfaces=FIXTURE, repetitions=2)
    assert est["runs"] == 60 and est["estimate_usd"] == 0 and est["synthetic"] and not est["blocked"]
    out = C.submit(conn, st, "tester", panel_id=seeded["pilot-30"], surfaces=FIXTURE, repetitions=2)
    conn.commit()
    ords = [r["ord"] for r in qa(conn, "SELECT ord FROM geo_runs WHERE batch_id=%s ORDER BY prompt_version_id, repetition", (out["batch_id"],))]
    assert sorted(ords) == list(range(60)) and ords != sorted(ords)            # a shuffled order
    res = C.run_job(conn, job(out["batch_id"]), factory=lambda p: P.FixtureAdapter(), st=st)
    assert res["status"] == "complete", res
    b = q1(conn, "SELECT * FROM geo_batches WHERE id=%s", (out["batch_id"],))
    assert b["synthetic"] and b["status"] == "complete" and b["report_cohort"] == "spec-peers@v1"
    assert q1(conn, "SELECT count(*) n FROM geo_answers WHERE valid")["n"] == 60
    assert q1(conn, "SELECT count(*) n FROM geo_raw_responses")["n"] == 60
    assert q1(conn, "SELECT count(*) n FROM geo_recommendations WHERE rank IS NOT NULL")["n"] > 60
    owned = q1(conn, "SELECT count(*) n FROM geo_sources WHERE source_type='owned'")["n"]
    assert owned >= 0 and q1(conn, "SELECT count(*) n FROM geo_sources WHERE registrable_domain='clutch.co' AND source_type='review_platform'")["n"] <= 1
    snaps = qa(conn, "SELECT metric, stratum, value, suppressed FROM geo_metric_snapshots WHERE batch_id=%s", (out["batch_id"],))
    assert {"visibility", "recommendation_rate", "cav", "valid_answer_rate", "share_of_voice"} <= {s["metric"] for s in snaps}
    vis = next(s for s in snaps if s["metric"] == "visibility" and s["stratum"]["provider"] == "all")
    assert vis["suppressed"] is None and 0 <= float(vis["value"]) <= 1          # 30 prompt clusters: reportable
    assert C.reprocess(conn) == 0
    assert M.snapshot(conn, out["batch_id"]) == 0                                # frozen: never rewritten


def test_benchmarks_need_an_approved_panel_and_fixtures_never_mix_with_real_providers(conn, st, seeded, paid):
    with pytest.raises(C.CollectError, match="approved panel"):
        C.submit(conn, st, "tester", panel_id=seeded["pilot-30"], surfaces=FIXTURE, repetitions=1)
    assert C.submit(conn, st, "tester", panel_id=seeded["pilot-30"], surfaces=FIXTURE, repetitions=1, purpose="manual_test")["runs"] == 30
    with pytest.raises(C.CollectError, match="mixed"):
        C.estimate(conn, paid, panel_id=seeded["pilot-30"], surfaces=[*FIXTURE, {"provider": "anthropic", "mode": "natural_search"}], repetitions=1)
    with pytest.raises(C.CollectError, match="does not support"):
        C.estimate(conn, paid, panel_id=seeded["pilot-30"], surfaces=[{"provider": "perplexity", "mode": "model_only"}], repetitions=1)


def test_a_blocked_provider_cannot_be_submitted(conn, st, seeded):
    est = C.estimate(conn, st, panel_id=seeded["pilot-30"], surfaces=[{"provider": "openai", "mode": "natural_search"}], repetitions=1)
    assert est["blocked"] and est["estimate_usd"] is None
    with pytest.raises(C.CollectError):
        C.submit(conn, st, "tester", panel_id=seeded["pilot-30"], surfaces=[{"provider": "openai", "mode": "natural_search"}], repetitions=1,
                 purpose="manual_test", confirm_usd=100)


# ---------------------------------------------------------------------------------------------------------------------------- paid path
ANTH = [{"provider": "anthropic", "mode": "natural_search"}]


def test_paid_runs_need_the_estimate_confirmed_and_spend_is_settled(conn, paid, seeded):
    pid = small_panel(conn)
    est = C.estimate(conn, paid, panel_id=pid, surfaces=ANTH, repetitions=1)
    assert est["estimate_usd"] > 0 and not est["blocked"]
    with pytest.raises(C.CollectError, match="confirm"):
        C.submit(conn, paid, "tester", panel_id=pid, surfaces=ANTH, repetitions=1, purpose="manual_test")
    out = C.submit(conn, paid, "tester", panel_id=pid, surfaces=ANTH, repetitions=1, purpose="manual_test", confirm_usd=est["estimate_usd"])
    conn.commit()
    fake = Scripted()
    res = C.run_job(conn, job(out["batch_id"]), factory=lambda p: fake, st=paid)
    assert res["status"] == "complete" and fake.calls == 3
    s = C.spend(conn)
    assert s["spent_usd"] == pytest.approx(0.006) and s["reserved_usd"] == pytest.approx(0)
    tok = q1(conn, "SELECT reserved, spent FROM provider_budgets WHERE provider='anthropic' AND kind='monthly'")
    assert float(tok["reserved"]) == 0 and float(tok["spent"]) == 3 * 1100
    assert q1(conn, "SELECT count(*) n FROM provider_usage WHERE operation='geo_batch'")["n"] == 3
    src = q1(conn, "SELECT s.* FROM geo_sources s WHERE s.registrable_domain='thecodest.co'")
    assert src["source_type"] == "owned" and src["canonical_url"] == "https://thecodest.co/case-studies"


def test_rate_limits_are_retried_and_uncertain_runs_are_settled_never_resent(conn, paid, seeded):
    pid = small_panel(conn, 2)
    est = C.estimate(conn, paid, panel_id=pid, surfaces=ANTH, repetitions=1)
    out = C.submit(conn, paid, "tester", panel_id=pid, surfaces=ANTH, repetitions=1, purpose="manual_test", confirm_usd=est["estimate_usd"])
    conn.commit()
    fake = Scripted(["rate_limited", "uncertain"])
    res = C.run_job(conn, job(out["batch_id"]), factory=lambda p: fake, st=paid)
    assert res["status"] == "running" and res["left"] == 1
    statuses = sorted(r["status"] for r in qa(conn, "SELECT status FROM geo_runs WHERE batch_id=%s", (out["batch_id"],)))
    assert statuses == ["rate_limited", "uncertain"]
    per_call = float(est["estimate_usd"]) / 2
    assert C.spend(conn)["spent_usd"] == pytest.approx(per_call)                 # the uncertain call is paid at its estimate
    assert q1(conn, "SELECT count(*) n FROM jobs WHERE kind='geo_batch'")["n"] == 2   # the next step is queued for the retry time
    conn.execute("UPDATE geo_runs SET next_attempt_at=now() WHERE status='rate_limited'")
    conn.commit()
    res = C.run_job(conn, job(out["batch_id"]), factory=lambda p: fake, st=paid)
    assert res["status"] == "complete" and fake.calls == 3
    assert q1(conn, "SELECT attempts FROM geo_runs WHERE status='extracted'")["attempts"] == 2
    assert q1(conn, "SELECT count(*) n FROM geo_runs WHERE status='uncertain' AND attempts=1")["n"] == 1


def test_the_budget_cap_stops_a_batch_before_the_call(conn, paid, seeded):
    pid = small_panel(conn, 3)
    est = C.estimate(conn, paid, panel_id=pid, surfaces=ANTH, repetitions=1)
    per_call = float(est["estimate_usd"]) / 3
    tight = dataclasses.replace(paid, geo_monthly_cap_usd=round(per_call * 2.5, 6))
    with pytest.raises(C.CollectError, match="remaining budget"):
        C.submit(conn, tight, "tester", panel_id=pid, surfaces=ANTH, repetitions=1, purpose="manual_test", confirm_usd=1)
    out = C.submit(conn, paid, "tester", panel_id=pid, surfaces=ANTH, repetitions=1, purpose="manual_test", confirm_usd=1)
    conn.commit()
    fake = Scripted(["uncertain", "uncertain"])                                   # each uncertain call consumes its full estimate
    res = C.run_job(conn, job(out["batch_id"]), factory=lambda p: fake, st=tight)
    assert res["status"] == "blocked_budget" and fake.calls == 2
    b = q1(conn, "SELECT status, stop_reason FROM geo_batches WHERE id=%s", (out["batch_id"],))
    assert b["status"] == "blocked_budget" and "budget" in b["stop_reason"]
    assert q1(conn, "SELECT count(*) n FROM geo_runs WHERE status='blocked_budget'")["n"] == 1


def test_an_account_out_of_credit_stops_the_batch(conn, paid, seeded):
    pid = small_panel(conn, 3)
    out = C.submit(conn, paid, "tester", panel_id=pid, surfaces=ANTH, repetitions=1, purpose="manual_test", confirm_usd=1)
    conn.commit()
    fake = Scripted(["billing"])
    res = C.run_job(conn, job(out["batch_id"]), factory=lambda p: fake, st=paid)
    assert res["status"] == "failed" and fake.calls == 1
    assert sorted(r["status"] for r in qa(conn, "SELECT status FROM geo_runs")) == ["canceled", "canceled", "permanent_failure"]
    assert C.spend(conn)["reserved_usd"] == pytest.approx(0)


def test_a_run_left_running_by_a_dead_worker_becomes_uncertain(conn, paid, seeded):
    pid = small_panel(conn, 1)
    out = C.submit(conn, paid, "tester", panel_id=pid, surfaces=ANTH, repetitions=1, purpose="manual_test", confirm_usd=1)
    conn.execute("UPDATE geo_runs SET status='running', attempts=1, started_at=now() - interval '1 hour'")
    conn.commit()
    C.set_caps(conn, paid)
    run = q1(conn, "SELECT r.*, 'anthropic' AS provider FROM geo_runs r")
    C._reserve(conn, {**run, "mode": "natural_search"})
    conn.commit()
    res = C.run_job(conn, job(out["batch_id"]), factory=lambda p: Scripted(), st=paid)
    assert res["status"] == "complete"
    assert q1(conn, "SELECT status, cost_basis FROM geo_runs")["status"] == "uncertain"
    assert C.spend(conn)["reserved_usd"] == pytest.approx(0) and C.spend(conn)["spent_usd"] > 0


def test_cancel_stops_waiting_runs(conn, st, seeded):
    out = C.submit(conn, st, "tester", panel_id=seeded["pilot-30"], surfaces=FIXTURE, repetitions=1, purpose="manual_test")
    assert C.cancel(conn, out["batch_id"], "tester") == 30
    conn.commit()
    assert C.run_job(conn, job(out["batch_id"]), factory=lambda p: P.FixtureAdapter(), st=st)["status"] == "canceled"
    with pytest.raises(C.CollectError):
        C.cancel(conn, out["batch_id"], "tester")


# ---------------------------------------------------------------------------------------------------------------------------- metrics
def test_a_review_overrides_the_extractor_in_metrics(conn, st, seeded):
    approve(conn, seeded["pilot-30"])
    out = C.submit(conn, st, "tester", panel_id=seeded["pilot-30"], surfaces=FIXTURE, repetitions=1)
    conn.commit()
    C.run_job(conn, job(out["batch_id"]), factory=lambda p: P.FixtureAdapter(), st=st)
    target = q1(conn, "SELECT id FROM geo_brands WHERE is_target")["id"]
    before = M.compute(conn, out["batch_id"])
    vb = before["brands"][str(target)]["visibility"]
    hit = q1(conn, "SELECT answer_id FROM geo_mentions WHERE brand_id=%s LIMIT 1", (target,))
    assert hit, "fixture answers name the target in some prompts"
    conn.execute("INSERT INTO geo_reviews(answer_id, brand_id, mentioned, reviewer) VALUES (%s,%s,false,'tester')", (hit["answer_id"], target))
    conn.commit()
    after = M.compute(conn, out["batch_id"])
    assert after["brands"][str(target)]["visibility"]["numerator"] == vb["numerator"] - 1 and after["reviewed"] == 1


def test_drift_pairs_prompts_and_flags_only_material_significant_changes(conn, st, seeded):
    approve(conn, seeded["pilot-30"])
    ids = []
    for seed in (1, 2):
        out = C.submit(conn, st, "tester", panel_id=seeded["pilot-30"], surfaces=FIXTURE, repetitions=1, seed=seed)
        conn.commit()
        C.run_job(conn, job(out["batch_id"]), factory=lambda p: P.FixtureAdapter(), st=st)
        ids.append(out["batch_id"])
    d = M.drift(conn, ids[0], ids[1])
    overall = d["tests"][0]
    assert overall["provider"] == "all" and overall["clusters"] == 30 and isinstance(overall["material"], bool)
    assert d["tests"][1]["provider"] == "fixture"
    lb = M.leaderboard(conn, ids[1])
    assert lb and any(r["is_target"] for r in lb) and len(lb) == 17
