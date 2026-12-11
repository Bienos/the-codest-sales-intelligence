"""11 Dec 2026 (CI v3 Phase 6.3): intelligence cards from confirmed competitor moves, with review and feedback.

A card is made only from a confirmed, sourced move (medium or high impact, or a client move naming one of our accounts). It carries the
evidence, the reviewer's own "So what", what is unknown, one action from a fixed list, owner, state and expiry. A client named by a rival
leads to account research only when the account has its own buyer-side signal; otherwise the card says that signal is missing. Cards
never contact anyone or write to the CRM. Synthetic data; no network."""
import json
from datetime import datetime, timedelta, timezone

from test_r65_competitors import _org, api  # noqa: F401  (fixture)

from ri import competitor_cards as cc
from ri import competitors as ct

NOW = datetime(2026, 12, 11, 12, tzinfo=timezone.utc)


def _move(conn, key="software-mind", *, type="pricing", impact=2, grade="official", date="2026-12-02", sowhat="They undercut our day rate",
          payload=None, status="candidate", headline=None):
    mid = conn.execute("INSERT INTO competitor_moves(competitor_key, happened_on, move_type, headline, so_what, source_url, grade, impact, status, added_by, payload) "
                       "VALUES (%s,%s,%s,%s,%s,'https://example.com/news/1',%s,%s,%s,'test',%s) RETURNING id",
                       (key, date, type, headline or f"A {type} move by {key}", sowhat, grade, impact, status, json.dumps(payload or {}))).fetchone()["id"]
    return str(mid)


def _case(conn, key, org):
    return str(conn.execute("INSERT INTO competitor_cases(competitor_key, url, url_hash, status, client_name, organization_id) "
                            "VALUES (%s,'https://example.com/case/kestrel','h1','read','Kestrel Bank',%s) RETURNING id", (key, org)).fetchone()["id"])


def _card(conn, mid):
    return conn.execute("SELECT * FROM competitor_cards WHERE move_id=%s", (mid,)).fetchone()


def test_confirming_a_move_makes_one_card_with_evidence_unknowns_and_an_action(conn):
    ct.load_seed(conn)
    mid = _move(conn, grade="reported", date="2026-12")
    assert _card(conn, mid) is None                                          # a candidate has no card
    ct.review_move(conn, mid, status="confirmed", actor="mgr@x")
    k = _card(conn, mid)
    assert k["action_type"] == "update_battlecard" and k["state"] == "proposed" and k["rule_version"] == cc.RULE_VERSION
    assert set(k["unknowns"]) == {"source_reported", "date_imprecise"}
    ct.review_move(conn, mid, status="confirmed", actor="mgr@x")             # confirming again makes no second card
    assert conn.execute("SELECT count(*) AS n FROM competitor_cards").fetchone()["n"] == 1
    out = cc.cards(conn, "TRUE", [], reviewer="a@x")["items"][0]
    assert out["evidence"] == [{"url": "https://example.com/news/1", "grade": "reported", "date": "2026-12"}]
    assert out["why"] == "They undercut our day rate" and out["account"] is None and out["state"] == "proposed"

    low = _move(conn, impact=1, sowhat=None, headline="A small blog post by them")
    ct.review_move(conn, low, status="confirmed", actor="mgr@x")
    assert _card(conn, low) is None                                          # low impact and no account named: no card

    ct.review_move(conn, mid, status="dismissed", actor="mgr@x")             # the move turns out wrong: its proposed card goes too
    assert _card(conn, mid)["state"] == "dismissed"


def test_a_client_claim_leads_to_account_research_only_with_the_accounts_own_buyer_signal(conn, monkeypatch):
    ct.load_seed(conn)
    org = _org(conn, "Kestrel Bank")
    case = _case(conn, "software-mind", org)
    quiet = _move(conn, type="client", impact=1, sowhat=None, payload={"case_id": case}, headline="Kestrel Bank named as a client")
    ct.review_move(conn, quiet, status="confirmed", actor="mgr@x")
    k = _card(conn, quiet)                                                   # low impact, but it names our account: a card
    assert str(k["organization_id"]) == org and k["action_type"] == "monitor"
    assert {"relationship_unconfirmed", "no_buyer_signal", "no_so_what"} <= set(k["unknowns"])

    monkeypatch.setattr(cc, "has_signal", lambda conn, org, now: True)
    loud = _move(conn, type="client", impact=1, sowhat=None, payload={"case_id": case}, headline="Kestrel Bank case study published")
    ct.review_move(conn, loud, status="confirmed", actor="mgr@x")
    k = _card(conn, loud)
    assert k["action_type"] == "account_research" and "no_buyer_signal" not in k["unknowns"] and "relationship_unconfirmed" in k["unknowns"]

    gone = _move(conn, type="client", impact=1, sowhat=None, payload={"case_id": case, "delisted": True},
                 headline="Case study no longer listed: Kestrel Bank (the work may still continue)")
    ct.review_move(conn, gone, status="confirmed", actor="mgr@x")
    k = _card(conn, gone)                                                    # a taken-down page is never read as an opening
    assert k["action_type"] == "monitor" and "work_may_continue" in k["unknowns"]

    # the account is shown only to readers whose scope includes it; the card (a public move) is shown either way
    hidden = cc.cards(conn, "FALSE", [], reviewer="a@x")["items"]
    assert hidden and all(i["account"] is None for i in hidden)
    shown = cc.cards(conn, "TRUE", [], reviewer="a@x")["items"]
    assert {i["account"]["name"] for i in shown if i["account"]} == {"Kestrel Bank"}


def test_decisions_feedback_expiry_and_backfill(conn):
    ct.load_seed(conn)
    mid = _move(conn, type="offer", status="confirmed")                      # confirmed outside review: no card yet
    assert _card(conn, mid) is None
    old = _move(conn, type="offer", status="confirmed", date="2025-01-10", headline="An old offer from last year")
    assert cc.backfill(conn, now=datetime.now(timezone.utc)) >= 1           # recent confirmed moves (the seed has some too)
    assert cc.backfill(conn, now=datetime.now(timezone.utc)) == 0           # nothing twice
    k = _card(conn, mid)
    assert k["action_type"] == "evaluate_offer" and _card(conn, old) is None
    cid = str(k["id"])

    cc.vote(conn, cid, verdict="useful", reviewer="a@x")
    cc.vote(conn, cid, verdict="duplicate", reviewer="a@x")                  # a second vote replaces the first
    cc.vote(conn, cid, verdict="useful", reviewer="b@x")
    out = next(i for i in cc.cards(conn, "TRUE", [], reviewer="a@x", limit=200)["items"] if i["id"] == cid)
    assert out["myVote"] == "duplicate" and out["votes"] == {"duplicate": 1, "useful": 1}

    try:
        cc.decide(conn, cid, state="done", actor="a@x")
        raise AssertionError("closing without an outcome must fail")
    except cc.CardError:
        pass
    cc.decide(conn, cid, state="accepted", actor="a@x")
    cc.decide(conn, cid, state="done", actor="b@x", outcome="Priced our own two-week assessment")
    k = _card(conn, mid)
    assert k["state"] == "done" and k["owner"] == "a@x" and k["decided_by"] == "b@x" and k["outcome"].startswith("Priced")
    try:
        cc.decide(conn, cid, state="dismissed", actor="a@x")
        raise AssertionError("a closed card stays closed")
    except cc.CardError:
        pass
    q = cc.quality(conn)["byAction"]["evaluate_offer"]
    assert q["done"] == 1 and q["useful"] == 1 and q["duplicate"] == 1

    late = _move(conn, type="positioning", status="candidate", headline="New positioning on their homepage")
    ct.review_move(conn, late, status="confirmed", actor="mgr@x")
    later = datetime.now(timezone.utc) + timedelta(days=cc.TTL_DAYS + 1)
    st = {i["changed"]["headline"]: i["state"] for i in cc.cards(conn, "TRUE", [], reviewer="a@x", now=later, limit=200)["items"]}
    assert st["New positioning on their homepage"] == "expired" and st["A offer move by software-mind"] == "done"
    assert cc.cards(conn, "TRUE", [], reviewer="a@x", state="open", now=later)["items"] == []
    # no card ever touches the CRM or creates outreach
    for t in ("outreach_drafts", "campaign_drafts", "crm_activities"):
        assert conn.execute(f"SELECT count(*) AS n FROM {t}").fetchone()["n"] == 0


def test_api_cards_list_decide_and_vote(api, conn):
    c, auth = api
    mid = _move(conn)
    ct.review_move(conn, mid, status="confirmed", actor="mgr@x")
    conn.commit()
    r = c.get("/api/competitors/cards", headers=auth("bdm"))
    assert r.status_code == 200 and r.json()["canDecide"] is True
    cid = r.json()["items"][0]["id"]
    assert c.get("/api/competitors/cards", headers=auth("comp")).status_code == 403
    assert c.get("/api/competitors/cards", headers=auth("mkt")).json()["items"][0]["id"] == cid
    assert c.post(f"/api/competitors/cards/{cid}/feedback", json={"verdict": "useful"}, headers=auth("mkt")).status_code == 200
    assert c.post(f"/api/competitors/cards/{cid}/feedback", json={"verdict": "great"}, headers=auth("mkt")).status_code == 422
    assert c.post(f"/api/competitors/cards/{cid}/decision", json={"state": "done"}, headers=auth("bdm")).status_code == 422
    assert c.post(f"/api/competitors/cards/{cid}/decision", json={"state": "accepted"}, headers=auth("bdm")).status_code == 200
    assert c.post("/api/competitors/cards/00000000-0000-0000-0000-000000000000/decision", json={"state": "accepted"},
                  headers=auth("bdm")).status_code == 404
    got = c.get("/api/competitors/cards?state=accepted", headers=auth("bdm")).json()["items"][0]
    assert got["owner"] == "bdm@x" and got["votes"] == {"useful": 1}
    assert c.get("/api/competitors/cards/quality", headers=auth("bdm")).status_code == 403
    assert c.get("/api/competitors/cards/quality", headers=auth("admin")).status_code == 200
