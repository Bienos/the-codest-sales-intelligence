"""11 Dec 2026 (CI v3 Phase 7.1): Ask the Market through the existing assistant.

Small structured reads of the competitor read model (overview, list, one firm with sections, cards, segments, journeys, financial peers),
each behind its endpoint's permission, read as the signed-in person. Our own restricted benchmark never reaches a model. The assistant's
instructions say how to answer: freshness, sources, unknown is never zero, judgements labelled. No web research, no writes."""
import asyncio
import json

from test_r65_competitors import api  # noqa: F401  (fixture)

from ri.access import principal_from_row
from ri.assistant import chat as C
from ri.assistant import tools as T
from ri.db import q1

MARKET = {"competitor_overview", "find_competitors", "get_competitor", "competitor_cards", "market_segments", "growth_journeys", "financial_peers"}


def _ctx(app, conn, email):
    p = principal_from_row(q1(conn, "SELECT * FROM users WHERE email=%s", (email,)))
    return T.ToolContext(app, p, "in-app", "https://ri.example.test")


def _run(c, name, args):
    text, err = asyncio.run(T.call_tool(c, name, args))
    return (text if err else json.loads(text)), err


def test_market_tools_follow_the_endpoint_permissions(api, conn):
    c, _ = api
    names = lambda email: {t.name for t in T.tools_for(c.app, principal_from_row(q1(conn, "SELECT * FROM users WHERE email=%s", (email,))))}
    assert MARKET <= names("bdm@x") and MARKET <= names("mkt@x")
    assert not (MARKET & names("comp@x"))                                   # compliance cannot read competitors: no tool at all
    assert all(t.spec()["annotations"]["readOnlyHint"] for t in T.tools_for(c.app, principal_from_row(q1(conn, "SELECT * FROM users WHERE email='bdm@x'"))))


def test_get_competitor_reads_one_firm_with_sections_and_a_page_link(api, conn):
    c, _ = api
    ctx = _ctx(c.app, conn, "bdm@x")
    out, err = _run(ctx, "get_competitor", {"key": "stx-next", "include": ["journey", "axes", "nonsense"], "cards": True})
    assert not err and out["firm"]["key"] == "stx-next" and out["page"] == "https://ri.example.test/competitors/rival/stx-next"
    assert out["journey"]["why"] == "no full year of filed accounts read"           # unknown, said as unknown
    assert "nonsense" not in out and "items" in out["cards"]
    assert isinstance(out["axes"], dict)                                            # the read model may not have built axes in a test DB: then "unavailable"
    bad, err = _run(ctx, "get_competitor", {"key": "../admin"})
    assert err and "not valid" in bad
    missing, err = _run(ctx, "get_competitor", {"key": "no-such-firm"})
    assert err


def test_segments_and_journeys_answer_as_the_person(api, conn):
    c, _ = api
    seg, err = _run(_ctx(c.app, conn, "bdm@x"), "market_segments", {})
    assert not err and seg["withDemand"] is True
    seg, err = _run(_ctx(c.app, conn, "mkt@x"), "market_segments", {})
    assert not err and seg["withDemand"] is False                                   # marketing cannot read accounts: supply only
    j, err = _run(_ctx(c.app, conn, "bdm@x"), "growth_journeys", {})
    assert not err and j["coverage"]["withFiling"] == 0 and j["cohorts"] == []


def test_financial_peers_never_hands_our_benchmark_to_a_model(api, conn):
    c, auth = api
    conn.execute("INSERT INTO internal_benchmarks(metric, value, currency, period_label, scope, source, entered_by) "
                 "VALUES ('revenue', 12345678, 'PLN', 'FY2024', 'unconfirmed', 'test', 't')")
    conn.commit()
    direct = c.get("/api/competitors/financials/peers", params={"metric": "revenue", "year": 2024}, headers=auth("admin")).json()
    assert direct["internal"]["value"] == "12345678.00"                            # the person's own view still shows it
    out, err = _run(_ctx(c.app, conn, "admin@x"), "financial_peers", {"metric": "revenue", "year": 2024})
    assert not err and out["internal"] == "shown only on the financial peers page" and "12345678" not in json.dumps(out)


def test_the_instructions_set_the_rules_for_market_answers(api, conn):
    c, _ = api
    text = C.system_prompt(_ctx(c.app, conn, "bdm@x"), "en")
    assert "COMPETITORS AND THE MARKET" in text and "Unknown is never zero" in text and "never research the web" in text
    assert "never as zero" in T.INSTRUCTIONS
