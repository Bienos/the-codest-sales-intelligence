"""11 Dec 2026 (CI v3 Phase 6.1): is a competitor's case study still listed on its site?

A read case study the firm's sitemap no longer lists is marked delisted (cleared if it comes back) and, for a named client, raises one
move for Review that says only that the page is no longer shown: never that the work or the relationship ended. A sitemap that shrank
sharply (a partial read) delists nobody, and a site rebuild that drops many pages at once raises no moves. No network."""
from datetime import timedelta

from test_r80_competitor_cases import CASE, NOW, FakeAsk, answer, budget_on, site, t1

from ri import competitor_cases as cc
from ri import competitors as ct


def _cases(conn, key):
    return {r["url"].rsplit("/", 1)[1]: r for r in conn.execute("select * from competitor_cases where competitor_key=%s", (key,))}


def _setup(conn, paths):
    ct.load_seed(conn)
    budget_on(conn)
    firm = t1(conn)
    base = firm["url"].rstrip("/")
    pages = {p: CASE.replace("Kestrel Bank", p.rsplit("/", 1)[1].title()) for p in paths}
    ask = FakeAsk({base + p: answer(client_name=p.rsplit("/", 1)[1].title(), quote=f"{p.rsplit('/', 1)[1].title()}, a UK challenger bank, asked us")
                   for p in paths})
    out = cc.run(conn, fetch=site(firm["url"], paths, pages), ask=ask, now=NOW, only=firm["key"])
    assert out["read"] == len(paths)
    return firm, pages, ask


def test_a_case_no_longer_listed_is_marked_and_raises_one_cautious_move_and_clears_when_it_returns(conn):
    paths = ["/case-studies/kestrel", "/case-studies/shopfront"]
    firm, pages, ask = _setup(conn, paths)
    rows = _cases(conn, firm["key"])
    assert all(r["last_listed_at"] == NOW and r["delisted_at"] is None for r in rows.values())    # read in the first run: listed

    later = NOW + timedelta(days=8)
    out = cc.run(conn, fetch=site(firm["url"], paths[:1], pages), ask=ask, now=later, only=firm["key"])
    assert out["delisted"] == 1
    rows = _cases(conn, firm["key"])
    assert rows["shopfront"]["delisted_at"] == later and rows["kestrel"]["delisted_at"] is None and rows["kestrel"]["last_listed_at"] == later
    mv = conn.execute("select * from competitor_moves where competitor_key=%s and source_url like %s", (firm["key"], "%#no-longer-listed")).fetchall()
    assert len(mv) == 1 and mv[0]["status"] == "candidate" and "no longer listed: Shopfront" in mv[0]["headline"]
    assert "may still continue" in mv[0]["headline"]                     # never claims the work ended
    shown = {x["client"]: x for x in cc.for_firm(conn, firm["key"], "TRUE", [])["cases"]}
    assert shown["Shopfront"]["listing"] == "delisted" and shown["Shopfront"]["delistedAt"] and shown["Kestrel"]["listing"] == "listed"

    back = NOW + timedelta(days=16)
    out = cc.run(conn, fetch=site(firm["url"], paths, pages), ask=ask, now=back, only=firm["key"])
    assert out["delisted"] == 0
    assert _cases(conn, firm["key"])["shopfront"]["delisted_at"] is None
    assert conn.execute("select count(*) n from competitor_moves where competitor_key=%s and source_url like %s",
                        (firm["key"], "%#no-longer-listed")).fetchone()["n"] == 1    # not raised again


def test_a_partial_sitemap_delists_nobody_and_a_site_rebuild_raises_no_moves(conn, monkeypatch):
    monkeypatch.setattr(cc, "PAGES_PER_FIRM", 10)                         # read all eight in the first run
    paths = [f"/case-studies/client{i}" for i in range(8)]
    firm, pages, ask = _setup(conn, paths)

    out = cc.run(conn, fetch=site(firm["url"], paths[:2], pages), ask=ask, now=NOW + timedelta(days=8), only=firm["key"])
    assert out["delisted"] == 0                                           # 2 of 8 listed: likely a partial read, nobody delisted
    assert all(r["delisted_at"] is None for r in _cases(conn, firm["key"]).values())

    out = cc.run(conn, fetch=site(firm["url"], paths[:4], pages), ask=ask, now=NOW + timedelta(days=16), only=firm["key"])
    assert out["delisted"] == 4             # 4 of 8 listed (compared with the 8 before the partial read, not the 2): half the cases gone
    assert conn.execute("select count(*) n from competitor_moves where competitor_key=%s and source_url like %s",
                        (firm["key"], "%#no-longer-listed")).fetchone()["n"] == 0    # many gone at once: a rebuild, no moves


def test_cases_never_checked_since_the_migration_are_unknown(conn):
    firm, _, _ = _setup(conn, ["/case-studies/kestrel"])
    conn.execute("update competitor_cases set last_listed_at=NULL where competitor_key=%s", (firm["key"],))
    assert cc.for_firm(conn, firm["key"], "TRUE", [])["cases"][0]["listing"] == "unknown"
