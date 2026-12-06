"""GEO statistics (spec 5.2, 14.2 "Statistics"): known synthetic scenarios, seeded reproducibility, paired grouping, cluster counting,
equal-provider aggregation, zero change and small-sample behaviour. Pure functions, no database."""
from __future__ import annotations

import math

from ri.aisearch import stats as S


def test_wilson_matches_the_textbook_interval_and_handles_empty_and_extreme_rates():
    lo, hi = S.wilson(50, 100)
    assert math.isclose(lo, 0.4038, abs_tol=1e-3) and math.isclose(hi, 0.5962, abs_tol=1e-3)
    assert S.wilson(0, 0) == (None, None)
    lo, hi = S.wilson(0, 20)
    assert lo == 0.0 and 0.1 < hi < 0.2
    assert S.wilson(20, 20)[1] == 1.0


def test_cluster_bootstrap_is_seeded_counts_clusters_not_answers_and_widens_with_fewer_clusters():
    many = [(1, 2)] * 40 + [(2, 2)] * 40                      # 80 prompts
    few = [(30, 60), (60, 60)]                                 # same answers in 2 prompts
    a = S.cluster_bootstrap(many, draws=1000, seed=1)
    b = S.cluster_bootstrap(many, draws=1000, seed=1)
    assert a == b and a["clusters"] == 80 and math.isclose(a["value"], 0.75)
    f = S.cluster_bootstrap(few, draws=1000, seed=1)
    assert f["clusters"] == 2 and math.isclose(f["value"], 0.75)
    assert (f["ci_high"] - f["ci_low"]) > (a["ci_high"] - a["ci_low"])
    assert S.cluster_bootstrap([], draws=10)["value"] is None
    assert S.cluster_bootstrap([(1, 3)])["ci_low"] is None                       # one cluster: no interval


def test_cav_gives_each_provider_equal_weight_and_reports_missing_clusters():
    rows = [  # provider A ran 10x more but recommends never; provider B always
        {"prompt": "p1", "cluster": "banking", "provider": "A", "num": 0, "den": 30},
        {"prompt": "p1", "cluster": "banking", "provider": "B", "num": 3, "den": 3},
        {"prompt": "p2", "cluster": "payments", "provider": "A", "num": 0, "den": 30},
        {"prompt": "p2", "cluster": "payments", "provider": "B", "num": 3, "den": 3},
    ]
    r = S.cav(rows, {"banking": 1, "payments": 1, "legacy": 2}, draws=500)
    assert math.isclose(r["value"], 50.0)                     # (0 + 1)/2 per cluster, not 6/66
    assert r["missing_clusters"] == ["legacy"] and r["weight_coverage"] == 0.5 and r["clusters_with_data"] == 2
    w = S.cav(rows, {"banking": 3, "payments": 1}, draws=200)
    assert math.isclose(w["value"], 50.0)                     # both clusters at 50: weights do not move it
    rows[1]["num"] = 0
    w = S.cav(rows, {"banking": 3, "payments": 1}, draws=200)
    assert math.isclose(w["value"], 100 * (3 * 0 + 1 * 0.5) / 4)
    assert S.cav([], {"x": 1})["value"] is None


def test_paired_bootstrap_detects_a_real_shift_and_not_a_zero_change():
    same = [(5, 10, 5, 10)] * 30
    z = S.paired_bootstrap(same, draws=500)
    assert z["diff"] == 0 and z["p_value"] == 1.0
    up = [(2, 10, 6, 10)] * 15 + [(3, 10, 7, 10)] * 15
    u = S.paired_bootstrap(up, draws=500)
    assert math.isclose(u["diff"], 0.4) and u["ci_low"] > 0 and u["p_value"] < 0.01 and u["clusters"] == 30


def test_benjamini_hochberg_hhi_and_stability():
    assert S.benjamini_hochberg([0.001, 0.04, 0.03, 0.5, None], q=0.05) == [True, False, False, False, False]
    assert S.benjamini_hochberg([0.01, 0.02, 0.03], q=0.05) == [True, True, True]
    assert S.hhi([1, 1, 1, 1]) == 0.25 and S.hhi([5]) == 1.0 and S.hhi([]) is None
    assert S.jaccard_stability([{"a", "b"}, {"a", "b"}]) == 1.0
    assert math.isclose(S.jaccard_stability([{"a", "b"}, {"a", "c"}, set()]), (1 / 3 + 0 + 0) / 3)
    assert S.jaccard_stability([{"a"}]) is None
