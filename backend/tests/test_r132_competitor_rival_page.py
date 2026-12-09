"""GET /api/competitors/{key}/page: one rival's page from the same build as the whole tracker, without the other firms."""
import json

import pytest
from fastapi.testclient import TestClient

from ri import competitors as ct
from ri.api.app import create_app
from ri.api.auth import make_dev_token
from ri.config import Settings
from ri.db import Database

SECRET = "x" * 32


@pytest.fixture()
def api(conn, db_url):
    ct.load_seed(conn)
    for email, role in (("bdm@x", "bdm"), ("adm@x", "admin")):
        conn.execute("insert into users(email, display_name, role, team) values (%s,%s,%s,'t1')", (email, email.split("@")[0], role))
    conn.commit()
    db = Database(db_url, max_size=4)
    app = create_app(Settings(env="development", auth_mode="dev", dev_auth_secret=SECRET), db=db)
    yield TestClient(app), (lambda who: {"Authorization": f"Bearer {make_dev_token(SECRET, who + '@x')}"})
    db.close()


@pytest.mark.parametrize("lang", ["en", "pl"])
def test_page_is_the_trackers_entry_for_one_firm(api, lang):
    c, h = api
    full = c.get(f"/api/competitors?lang={lang}", headers=h("bdm")).json()
    key = full["competitors"][0]["key"]
    r = c.get(f"/api/competitors/{key}/page?lang={lang}", headers=h("bdm"))
    page = r.json()
    assert page["competitors"] == [full["competitors"][0]] and page["us"] == full["us"]
    assert page["moveTypes"] == full["moveTypes"] and page["headToHead"]["min_decided"] == full["headToHead"]["min_decided"]
    assert page["certRegisters"] == full["certRegisters"] and page["regulatoryLabels"] == full["regulatoryLabels"]
    assert page["can"] == full["can"] and page["asOf"] == full["asOf"]
    assert len(r.content) * 10 < len(json.dumps(full))                                     # a slice, not the tracker


def test_our_own_page_unknown_firm_and_access(api):
    c, h = api
    us = c.get("/api/competitors", headers=h("adm")).json()["us"]["key"]
    mine = c.get(f"/api/competitors/{us}/page", headers=h("adm")).json()
    assert mine["competitors"] == [] and mine["us"]["key"] == us and mine["can"]["manage"] is True
    assert c.get("/api/competitors/no-such-firm/page", headers=h("adm")).status_code == 404
    assert c.get("/api/competitors/x/page?lang=de", headers=h("adm")).status_code == 422
    assert c.get("/api/competitors/x/page").status_code == 401


@pytest.mark.parametrize("view", sorted(ct.VIEWS))
def test_a_view_is_the_same_build_cut_to_its_fields(api, view):
    c, h = api
    full = c.get("/api/competitors?lang=pl", headers=h("adm")).json()
    r = c.get(f"/api/competitors?lang=pl&view={view}", headers=h("adm"))
    d = r.json()
    firm, top = ct.VIEWS[view]
    keep = set(firm)
    assert d["view"] == view and d["us"] == full["us"] and d["can"] == full["can"]
    assert {k for k in d if k not in ("competitors", "view")} == {k for k in (*ct.ALWAYS_TOP, *top) if k in full}
    assert all(d[k] == full[k] for k in d if k not in ("competitors", "view"))                      # nothing recomputed: the same build
    assert [x["key"] for x in d["competitors"]] == [x["key"] for x in full["competitors"]]           # every firm
    for got, whole in zip(d["competitors"], full["competitors"], strict=True):
        assert got == {k: v for k, v in whole.items() if k in keep}                                   # cut, never changed
    assert len(r.content) < len(json.dumps(full))


def test_no_view_is_the_whole_tracker_and_an_unknown_view_is_refused(api):
    c, h = api
    full = c.get("/api/competitors", headers=h("bdm")).json()
    assert "view" not in full and "watch" in full["competitors"][0]
    assert c.get("/api/competitors?view=everything", headers=h("bdm")).status_code == 422
