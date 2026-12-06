"""GEO API (/api/geo; GEO-011..016): off by default, permissions per route, a batch from approval to answers, review, competitors,
sources, export, and the Action Center workflow with its approval rule. Answers come from scripted dev-only adapters (synthetic)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from test_r4_crm_notify import mk_user
from test_r64_forecast import SECRET

from ri import competitors as ct
from ri.aisearch import collect as C
from ri.aisearch import opportunities as O
from ri.aisearch import providers as P
from ri.aisearch import registry as R
from ri.api.app import create_app
from ri.api.auth import make_dev_token
from ri.config import Settings
from ri.db import Database, q1, qa

FIXTURE = [{"provider": "fixture", "mode": "natural_search"}]


class PeersOnly:
    """Every answer recommends two peers and an untracked firm, cites a review platform, and never names the target."""
    provider = "fixture"

    def execute(self, req):
        return P.RunResult(run_id=req.run_id, status="success", observed_at=P.now(), actual_model="fixture-1",
                           answer_text="Synthetic test answer:\n\n1. **Netguru** - x\n2. **STX Next** - y\n3. **Acme Labs** - z\n",
                           sources=[P.SourceRef(url="https://clutch.co/it-services/poland", relation="cited")], search_used=True,
                           input_tokens=0, output_tokens=0, searches=0, cost_usd=0.0, cost_basis="fixture", raw={"fixture": True}, http_status=200)


def h(who):
    return {"Authorization": f"Bearer {make_dev_token(SECRET, who + '@x')}"}


@pytest.fixture()
def api(conn, db_url):
    for email, role in (("bdm@x", "bdm"), ("mkt@x", "marketing"), ("adm@x", "admin")):
        mk_user(conn, email, role)
    ct.load_seed(conn)
    R.seed(conn)
    conn.commit()
    db = Database(db_url, max_size=4)
    st = Settings(env="development", auth_mode="dev", dev_auth_secret=SECRET, geo_enabled=True)
    yield TestClient(create_app(st, db=db)), TestClient(create_app(Settings(env="development", auth_mode="dev", dev_auth_secret=SECRET), db=db)), st
    db.close()


def run_batch(conn, st, bid, adapter):
    res = C.run_job(conn, {"id": None, "payload": {"batch_id": bid}}, factory=lambda p: adapter, st=st)
    assert res["status"] == "complete", res


def test_switched_off_only_status_answers(api):
    _, off, _ = api
    assert off.get("/api/geo/status", headers=h("bdm")).json() == {"enabled": False}
    assert off.get("/api/geo/overview", headers=h("adm")).status_code == 404
    assert off.post("/api/geo/batches/estimate", headers=h("adm"), json={"panel_id": "x", "surfaces": FIXTURE}).status_code == 404


def test_a_batch_from_approval_to_answers_reviews_and_export(api, conn):
    c, _, st = api
    s = c.get("/api/geo/status", headers=h("bdm")).json()
    assert s["enabled"] and not s["can_manage"] and {p["provider"] for p in s["providers"]} >= {"anthropic", "openai", "gemini", "perplexity", "fixture"}
    assert all(p["blocked"] for p in s["providers"] if p["provider"] != "fixture")            # no keys, paid runs off
    assert c.get("/api/geo/overview", headers=h("bdm")).json()["batch"] is None
    panels = {p["key"]: p for p in c.get("/api/geo/panels", headers=h("bdm")).json()["panels"]}
    pid = str(panels["pilot-30"]["id"])
    assert c.post(f"/api/geo/panels/{pid}/approve", headers=h("mkt")).status_code == 403      # marketing manages, does not approve
    assert c.post(f"/api/geo/panels/{pid}/approve", headers=h("adm")).json()["prompts"] == 30
    body = {"panel_id": pid, "surfaces": FIXTURE, "repetitions": 1}
    est = c.post("/api/geo/batches/estimate", headers=h("bdm"), json=body).json()
    assert est["runs"] == 30 and est["synthetic"]
    assert c.post("/api/geo/batches", headers=h("bdm"), json=body).status_code == 403
    r = c.post("/api/geo/batches", headers=h("mkt"), json=body)
    assert r.status_code == 200, r.text
    bid = r.json()["batch_id"]
    run_batch(conn, st, bid, P.FixtureAdapter())

    ov = c.get("/api/geo/overview", headers=h("bdm")).json()
    assert ov["batch"]["id"] == bid and ov["batch"]["synthetic"] and ov["metrics"]["valid"] == 30
    tid = ov["target"]["id"]
    assert "cav" in ov["metrics"]["brands"][tid] and ov["filters"]["market"]
    assert c.get("/api/geo/overview", headers=h("bdm"), params={"market": ov["filters"]["market"][0]}).json()["metrics"]["valid"] < 30

    ans = c.get("/api/geo/answers", headers=h("bdm"), params={"batch_id": bid, "limit": 5}).json()
    assert ans["total"] == 30 and len(ans["answers"]) == 5 and ans["answers"][0]["brands"]
    one = c.get(f"/api/geo/answers/{ans['answers'][0]['id']}", headers=h("bdm")).json()
    assert one["has_raw"] and one["synthetic"] and one["mentions"] and one["prompt_text"]
    brand = one["mentions"][0]["brand_id"]
    review = {"brand_id": brand, "mentioned": True, "relation": "incidental"}
    assert c.post(f"/api/geo/answers/{one['id']}/review", headers=h("bdm"), json=review).status_code == 403
    assert c.post(f"/api/geo/answers/{one['id']}/review", headers=h("mkt"), json={**review, "relation": None}).status_code == 422
    assert c.post(f"/api/geo/answers/{one['id']}/review", headers=h("mkt"), json=review).status_code == 200
    assert c.get("/api/geo/review-queue", headers=h("bdm")).json()["reviewed"] == 1

    comp = c.get("/api/geo/competitors", headers=h("bdm")).json()
    assert len(comp["leaderboard"]) == 17 and comp["cohort"] == "spec-peers@v1"
    src = c.get("/api/geo/sources", headers=h("bdm")).json()
    assert src["domains"] and {"owned", "competitor"} & set(src["by_type"])
    csv = c.get("/api/geo/export.csv", headers=h("bdm"), params={"batch_id": bid})
    assert csv.status_code == 200 and csv.text.startswith("answer_id,prompt,provider")
    assert c.get("/api/geo/drift", headers=h("bdm"), params={"before": bid, "after": bid}).status_code == 422


def test_the_action_center_turns_measured_gaps_into_cards_and_needs_approval_rights(api, conn):
    c, _, st = api
    pid = str(q1(conn, "SELECT id FROM geo_panels WHERE key='pilot-30'")["id"])
    out = C.submit(conn, st, "mkt@x", panel_id=pid, surfaces=FIXTURE, repetitions=1, purpose="manual_test")
    conn.commit()
    run_batch(conn, st, out["batch_id"], PeersOnly())
    gen = c.post("/api/geo/actions/generate", headers=h("mkt"), json={"batch_id": out["batch_id"]})
    assert gen.status_code == 200, gen.text
    assert gen.json()["created"] >= 3
    cards = c.get("/api/geo/actions", headers=h("bdm")).json()["actions"]
    rules = {x["rule"] for x in cards}
    assert {"citation_gap", "cluster_gap", "discovered_competitor"} <= rules
    gap = next(x for x in cards if x["rule"] == "citation_gap")
    assert gap["title"].startswith("[synthetic test data]") and gap["evidence"]["gap_answers"] == 30 and gap["evidence"]["answer_ids"]
    assert gap["segment"]["source_domain"] == "clutch.co" and gap["category"] == "quick_win" and gap["priority_band"] in ("high", "medium", "low")
    for f in ("hypotheses", "alternatives", "success_metrics", "guardrail_metrics", "test_design", "review_date", "owner_role", "recommended_change"):
        assert gap[f], f
    disc = next(x for x in cards if x["rule"] == "discovered_competitor")
    assert "Acme Labs" in disc["title"]
    # workflow
    url = f"/api/geo/actions/{gap['id']}"
    assert c.patch(url, headers=h("mkt"), json={"status": "approved"}).status_code == 422                   # must be reviewed first
    assert c.patch(url, headers=h("mkt"), json={"status": "reviewed", "note": "evidence checked"}).status_code == 200
    assert c.patch(url, headers=h("mkt"), json={"status": "approved"}).status_code == 403                   # needs geo.approve
    assert c.patch(url, headers=h("adm"), json={"status": "approved", "assignee": "mkt@x"}).status_code == 200
    d = c.get(url, headers=h("bdm")).json()
    assert d["status"] == "approved" and d["assignee"] == "mkt@x" and [e["to_status"] for e in d["events"]] == ["proposed", "reviewed", "approved"]
    # regenerating keeps a card someone worked on and refreshes untouched ones
    again = O.generate(conn, out["batch_id"], "mkt@x")
    assert again.get("kept") == 1 and not again.get("created")
    assert len(qa(conn, "SELECT id FROM geo_opportunities")) == len(cards)
