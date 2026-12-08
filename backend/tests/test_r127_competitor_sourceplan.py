"""Competitor source plan (migration 0126): each firm × per-firm check is active, missing, not_applicable, blocked or unsupported, worked out
from the profile; a person can switch a source off with a reason, the collectors then skip it, and coverage says so. Undo restores it."""
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from ri import competitor_readmodel as rm
from ri import competitor_sourceplan as sp
from ri import competitor_sources as cs
from ri import competitor_watch as cw
from ri import competitors as ct
from ri.api.app import create_app
from ri.api.auth import make_dev_token
from ri.config import Settings
from ri.db import Database

SECRET = "x" * 32
NOW = datetime(2026, 12, 1, 6, 0, tzinfo=timezone.utc)


def test_the_plan_is_worked_out_from_the_profile():
    pl = {"url": "https://x.pl", "origin": "PL", "tier": 1, "track": {"krs": ["1"], "clutchUid": 5, "ats": {"kind": "lever", "slug": "x"}}}
    assert {k: sp.derived(pl, k)[0] for k in sp.CHECKS} == {
        "homepage": "active", "news": "active", "sitemap": "active", "feed": "active", "careers": "active", "clutch": "active", "krs": "active",
        "ch": "not_applicable", "aws": "active", "cases": "active", "gdelt": "blocked"}
    bare = {"url": "http://old.example", "origin": "PL", "tier": 3, "track": {"ats": {"kind": "other"}}}
    got = {k: sp.derived(bare, k) for k in sp.CHECKS}
    assert got["homepage"][0] == "missing" and got["krs"] == ("missing", "Polish firm without a KRS number recorded")
    assert got["news"][0] == "not_applicable" and got["careers"][0] == "unsupported" and got["clutch"][0] == "missing"
    assert sp.derived({**bare, "origin": "UA"}, "krs")[0] == "not_applicable"
    assert sp.derived({**pl, "track": {"nfj": "x"}}, "careers") == ("active", "No Fluff Jobs first page only: counts are incomplete")
    assert sp.derived(pl, "gdelt", gdelt_on=True)[0] == "active"
    assert sp.derived(pl, "feed", watch={"feed": {"last_value": {"feed": None}}})[0] == "missing"            # the site was found to have none


def test_switching_a_source_off_makes_the_collectors_skip_it_and_undo_restores_it(conn):
    ct.load_seed(conn)
    comps = cw.tracked(conn, lean=True)
    tsh = next(c for c in comps if c["key"] == "the-software-house")
    other = next(c for c in comps if c["key"] != tsh["key"] and str(c.get("url") or "").startswith("https://"))
    with pytest.raises(sp.SourcePlanError):
        sp.switch_off(conn, tsh["key"], "clutch", status="active", reason="no", actor="m")               # only off states, with a reason
    with pytest.raises(sp.SourcePlanError):
        sp.switch_off(conn, tsh["key"], "clutch", status="blocked", reason="x", actor="m")
    with pytest.raises(KeyError):
        sp.switch_off(conn, "nope", "clutch", status="blocked", reason="Not tracked", actor="m")
    sp.switch_off(conn, tsh["key"], "clutch", status="blocked", reason="Widget removed from the profile", actor="mkt@x")
    sp.switch_off(conn, tsh["key"], "homepage", status="blocked", reason="Site refuses automated reading", actor="mkt@x")
    p = sp.plan(conn, comps)[tsh["key"]]
    assert p["clutch"]["status"] == "blocked" and p["clutch"]["origin"] == "override" and p["clutch"]["setBy"] == "mkt@x"
    assert tsh["key"] not in {c["key"] for c in cs._due_firms(conn, [tsh], "clutch", NOW, lambda c: True)}
    asked: list[str] = []
    cw.homepages(conn, [tsh, other], lambda u: asked.append(u) or "<h1>Hi</h1>", NOW)
    assert asked == [other["url"]]                                                              # the switched-off firm is not read
    sp.switch_on(conn, tsh["key"], "clutch")
    assert sp.plan(conn, comps)[tsh["key"]]["clutch"]["status"] == "active"
    assert tsh["key"] in {c["key"] for c in cs._due_firms(conn, [tsh], "clutch", NOW, lambda c: True)}
    with pytest.raises(KeyError):
        sp.switch_on(conn, tsh["key"], "clutch")                                               # nothing left to undo


def test_coverage_in_the_read_model_counts_every_firm_once_per_check(conn):
    ct.load_seed(conn)
    rm.rebuild(conn)
    ov = rm.overview(conn, can_manage=True)["overview"]
    assert set(ov["sources"]) == set(sp.CHECKS)
    assert all(sum(v.values()) == 84 for v in ov["sources"].values())
    assert ov["sources"]["krs"]["active"] == 41 and ov["sources"]["gdelt"]["active"] == 0       # 41 firms carry a KRS number; GDELT is off
    before = rm.watermark(conn)
    sp.switch_off(conn, "neontri", "cases", status="not_applicable", reason="No case studies published", actor="mkt@x")
    conn.commit()
    assert rm.watermark(conn) != before                                                         # a switch-off is a new input
    rm.rebuild(conn)
    item = next(i for i in rm.firms(conn, limit=200)["items"] if i["key"] == "neontri")
    assert "cases" in item["sources"]["off"] and isinstance(item["sources"]["missing"], list)


# ------------------------------------------------------------------ the API
@pytest.fixture()
def api(conn, db_url):
    ct.load_seed(conn)
    for email, role in (("bdm@x", "bdm"), ("mkt@x", "marketing")):
        conn.execute("insert into users(email, display_name, role, team) values (%s,%s,%s,'t1')", (email, email.split("@")[0], role))
    conn.commit()
    db = Database(db_url, max_size=4)
    app = create_app(Settings(env="development", auth_mode="dev", dev_auth_secret=SECRET), db=db)
    yield TestClient(app), (lambda who: {"Authorization": f"Bearer {make_dev_token(SECRET, who + '@x')}"})
    db.close()


def test_api_source_plan_access_switch_off_undo_and_audit(api, conn):
    c, h = api
    assert c.get("/api/competitors/sources", headers=h("bdm")).status_code == 403
    assert c.put("/api/competitors/neontri/sources/clutch", json={"status": "blocked", "reason": "Gone"}, headers=h("bdm")).status_code == 403
    m = c.get("/api/competitors/sources?check=krs&status=missing", headers=h("mkt")).json()
    assert m["firms"] and all(set(f["checks"]) == {"krs"} and f["checks"]["krs"]["status"] == "missing" for f in m["firms"])
    assert c.get("/api/competitors/sources?check=linkedin", headers=h("mkt")).status_code == 422
    assert c.put("/api/competitors/neontri/sources/clutch", json={"status": "active", "reason": "On"}, headers=h("mkt")).status_code == 422
    assert c.put("/api/competitors/neontri/sources/linkedin", json={"status": "blocked", "reason": "No"}, headers=h("mkt")).status_code == 422
    assert c.put("/api/competitors/nope/sources/clutch", json={"status": "blocked", "reason": "Gone"}, headers=h("mkt")).status_code == 404
    r = c.put("/api/competitors/neontri/sources/clutch", json={"status": "blocked", "reason": "Profile removed"}, headers=h("mkt"))
    assert r.status_code == 200 and r.json()["status"] == "blocked"
    one = c.get("/api/competitors/sources?check=clutch&status=blocked", headers=h("mkt")).json()["firms"]
    assert [f["key"] for f in one] == ["neontri"] and one[0]["checks"]["clutch"]["reason"] == "Profile removed"
    assert c.delete("/api/competitors/neontri/sources/clutch", headers=h("mkt")).status_code == 200
    assert c.delete("/api/competitors/neontri/sources/clutch", headers=h("mkt")).status_code == 404
    ops = [r["operation"] for r in conn.execute("select operation from audit_events where record_id='neontri' order by id").fetchall()]
    assert ops == ["competitor_source_switched_off", "competitor_source_switched_on"]
