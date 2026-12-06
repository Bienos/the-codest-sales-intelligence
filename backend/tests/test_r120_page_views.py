"""Page views (docs/reviews/usability-review-2026-12-05.md, 3.6 "Measure before cutting"): each page a person opens is recorded as a route, ids
folded to :id, so after a few weeks an administrator sees which pages are used and which nobody opens."""
from test_r4_crm_notify import mk_user

from ri.page_views import route_of

from test_r36_today import world  # noqa: F401  (pytest fixture)


def test_an_address_becomes_a_route():
    assert route_of("/accounts/6f1c2a7e-1b2c-4d3e-8f9a-0b1c2d3e4f5a") == "/accounts/:id"
    assert route_of("/opportunities/123?tab=x#top") == "/opportunities/:id"
    assert route_of("/campaigns", "results") == "/campaigns?view=results"
    assert route_of("/Competitors/briefing/") == "/competitors/briefing"
    assert route_of("/campaigns", "<script>") == "/campaigns"                    # a view that is not a plain word is dropped
    for bad in ("", "accounts", "/api/insights", "/a/b/c/d/e/f/g", "/x y", "/" + "a" * 400):
        assert route_of(bad) is None, bad


def test_views_are_recorded_and_read_back_by_page(world, conn):  # noqa: F811
    mk_user(conn, "boss@x", "admin")
    conn.commit()
    c, h = world["c"], world["h"]
    for who, path, view in (("bdm", "/today", None), ("bdm", "/accounts/6f1c2a7e-1b2c-4d3e-8f9a-0b1c2d3e4f5a", None), ("bdm", "/today", None),
                            ("boss", "/today", None), ("boss", "/campaigns", "results"), ("bdm", "/api/secret", None)):
        r = c.post("/api/telemetry/page-viewed", headers=h(who), json={"path": path, "view": view})
        assert r.status_code == 200, r.text
    assert c.post("/api/telemetry/page-viewed", json={"path": "/today"}).status_code == 401          # signed in only
    assert c.get("/api/admin/usage/pages", headers=h("bdm")).status_code == 403                     # read by an administrator
    out = c.get("/api/admin/usage/pages", headers=h("boss")).json()
    pages = {p["route"]: p for p in out["pages"]}
    assert set(pages) == {"/today", "/accounts/:id", "/campaigns?view=results"}
    assert (pages["/today"]["views"], pages["/today"]["people"]) == (3, 2)
    assert out["pages"][0]["route"] == "/today" and out["people"] == 2
