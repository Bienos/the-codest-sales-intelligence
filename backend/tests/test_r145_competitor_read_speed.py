"""11 Dec 2026 (CI v3 Phase 7.4): the competitor views read one tracker build per account scope and language.

The build is kept in ri.page_cache: the tracker, each view's cut and a rival's page share it; a different scope never gets another's;
what is added per person (may manage, moves waiting) never leaks into the kept build; a change through the API shows at once."""
import pytest
from test_r65_competitors import api  # noqa: F401  (fixture)

from ri import page_cache
from ri.page_cache import PageCache


@pytest.fixture()
def on(monkeypatch):
    c = PageCache(ttl=120)
    monkeypatch.setattr(page_cache, "cache", c)
    return c


def _get(c, h, who, path):
    r = c.get(path, headers=h(who))
    assert r.status_code == 200, r.text
    return r.headers.get("X-Page-Cache"), r.json()


def test_the_views_share_one_build_per_scope(api, on):
    c, h = api
    assert _get(c, h, "bdm", "/api/competitors")[0] == "miss"
    hit, whole = _get(c, h, "bdm", "/api/competitors")
    assert hit == "hit"
    assert _get(c, h, "bdm", "/api/competitors?view=map")[0] == "hit"
    hit, page = _get(c, h, "bdm", "/api/competitors/stx-next/page")
    assert hit == "hit" and page["competitors"][0]["key"] == "stx-next"
    assert next(x for x in whole["competitors"] if x["key"] == "stx-next")["presence"] == page["competitors"][0]["presence"]
    assert _get(c, h, "bdm", "/api/competitors?lang=pl")[0] == "miss"            # the language is part of the build
    assert _get(c, h, "bdm2", "/api/competitors")[0] == "miss"                  # another seller's accounts: a build of its own


def test_what_is_added_per_person_stays_with_that_person(api, on):
    c, h = api
    _, mine = _get(c, h, "admin", "/api/competitors")
    assert mine["can"]["manage"] is True and "waiting" in mine
    for who in ("admin", "mkt", "bdm"):
        _, d = _get(c, h, who, "/api/competitors")
        assert d["can"]["manage"] is (who != "bdm")
        assert ("waiting" in d) is (who != "bdm")                                 # a kept build never carries someone else's count


def test_a_change_through_the_api_shows_at_once(api, on):
    c, h = api
    _get(c, h, "mkt", "/api/competitors")
    move = {"date": "2026-11", "type": "pricing", "headline": "Publishes a day rate for AI pods", "source": "https://example.com/rates", "grade": "official", "impact": 3}
    r = c.post("/api/competitors/neontri/moves", headers=h("bdm"), json=move)        # a seller suggests: one more waiting
    assert r.status_code == 200, r.text
    hit, d = _get(c, h, "mkt", "/api/competitors")
    assert hit == "miss" and d["waiting"] >= 1
