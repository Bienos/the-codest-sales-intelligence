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
