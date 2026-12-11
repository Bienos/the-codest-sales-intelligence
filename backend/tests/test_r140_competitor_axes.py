"""11 Dec 2026 (CI v3 Phase 6.2): interpretable score axes per competitor. Each axis carries its version, weights, raw inputs and the
inputs it could not use; unknown is never zero (an axis with too little to go on has no value). Synthetic firms; no network."""
from datetime import datetime, timezone

from test_r65_competitors import api  # noqa: F401  (fixture)

from ri import competitor_axes as ax

NOW = datetime(2026, 12, 11, 12, tzinfo=timezone.utc)
PARTS = {"buyers": 20, "selling": 25, "markets": 10, "size": 10}
FIRM = {"key": "acme", "fs": {"score": 2}, "pos": {"y": 5}, "markets": ["UK", "Nordics"], "headcount": {"n": 300},
        "certs": ["ISO 27001", "OpenAI Select Partner"], "overlap": {**PARTS, "total": 65},
        "moves": [{"id": "1", "date": "2026-11-20", "type": "client", "headline": "New bank client", "impact": 2, "grade": "official", "source": "https://a.example/1"},
                  {"id": "2", "date": "2026-11-01", "type": "content", "headline": "A blog post", "impact": 1, "grade": "official", "source": "https://a.example/2"},
                  {"id": "3", "date": "2026-10-01", "type": "leadership", "headline": "CEO steps down", "impact": 2, "grade": "official", "source": "https://a.example/3"},
                  {"id": "4", "date": "2026-05-01", "type": "partner", "headline": "Old partnership", "impact": 1, "grade": "official", "source": "https://a.example/4"}]}
FRESH = {"checkedAt": "2026-12-10T06:00:00+00:00", "checks": {"cases": {"completeness": "complete"}, "news": {"completeness": "failed"},
                                                             "gdelt": {"completeness": None}}, "switchedOff": ["gdelt"], "late": ["news"]}
CASES = {"n": 7, "named": 6, "finance": 4}
SOURCES = {"active": 6, "missing": ["clutch", "registers"]}


def test_a_checked_firm_gets_values_with_their_inputs_and_weights():
    a = ax.axes(FIRM, FRESH, CASES, SOURCES, NOW)
    assert a["version"] == ax.VERSION
    assert a["overlap"]["value"] == 65 and a["overlap"]["unknown"] == [] and a["overlap"]["weights"] == ax.OVERLAP_MAX
    # momentum: only active, confirmed moves of the last 90 days (the blog post and the 7-month-old partnership are left out)
    assert a["momentum"]["inputs"] == {"moves": 1, "byType": {"client": 1}} and a["momentum"]["value"] == 20
    # capability: 3 finance cases (capped) x15 + 5 named (capped) x6 + security 15 + AI partner 10
    assert a["capability"]["value"] == 100 and a["capability"]["inputs"]["financeCases"] == 4
    assert a["pressure"]["value"] > 0 and a["pressure"]["inputs"]["parts"][0]["kind"] == "leadership"
    # coverage: 1 of 2 live checks complete (gdelt is switched off), 6 of 8 planned sources: 0.7*0.5 + 0.3*0.75
    assert a["coverage"]["value"] == round(100 * (0.7 * 0.5 + 0.3 * 0.75))
    assert a["threat"]["value"] is None and a["opportunity"]["value"] is None and a["threat"]["note"]


def test_unknown_parts_are_left_out_of_the_scale_not_scored_zero():
    firm = {**FIRM, "fs": {}, "markets": []}
    o = ax.overlap(firm, PARTS)
    assert o["unknown"] == ["buyers", "markets"] and o["inputs"] == {"selling": 25, "size": 10}
    assert o["value"] == round(100 * 35 / 50)                       # known parts over what they could give, not over 100
    thin = ax.overlap({"pos": {}, "headcount": {"n": 300}}, PARTS)
    assert thin["value"] is None and thin["note"]                   # one known part: no value


def test_a_firm_never_checked_has_no_momentum_capability_or_coverage_and_a_missing_case_is_not_a_weakness():
    a = ax.axes({**FIRM, "certs": None}, {}, {}, {}, NOW)
    assert a["momentum"]["value"] is None and a["pressure"]["value"] is None and a["coverage"]["value"] is None
    assert a["capability"]["value"] is None and set(a["capability"]["unknown"]) == {"cases", "certs"}
    zero_cases = ax.axes(FIRM, FRESH, {}, SOURCES, NOW)["capability"]
    assert zero_cases["value"] == 25 and zero_cases["inputs"]["cases"] == 0     # cases read, none found: only the certificates count


def test_the_read_model_lists_axis_values_and_serves_one_firms_axes_in_full(conn):
    from ri import competitor_readmodel as rm
    from ri import competitors as ct
    ct.load_seed(conn)
    rm.rebuild(conn)
    row = rm.firms(conn, limit=5)["items"][0]
    assert set(row["axes"]) <= {"overlap", "momentum", "capability", "pressure", "coverage"}      # no value: left out (unknown)
    assert all(isinstance(v, int) for v in row["axes"].values())                                 # values only in the list
    full = rm.axes_of(conn, row["key"])
    assert full["overlap"]["version"] == ax.VERSION and "inputs" in full["overlap"] and full["computedAt"]
    assert rm.axes_of(conn, "no-such-firm") is None


def test_api_axes_needs_read_access_and_404s_unknown(api, conn):
    from ri import competitor_readmodel as rm
    from ri import competitors as ct
    ct.load_seed(conn)
    rm.rebuild(conn)
    key = rm.firms(conn, limit=1)["items"][0]["key"]
    c, auth = api
    r = c.get(f"/api/competitors/{key}/axes", headers=auth("bdm"))
    assert r.status_code == 200 and r.json()["version"] == ax.VERSION
    assert c.get("/api/competitors/no-such-firm/axes", headers=auth("bdm")).status_code == 404
    assert c.get(f"/api/competitors/{key}/axes").status_code == 401
