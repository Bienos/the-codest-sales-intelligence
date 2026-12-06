"""USP check on the offer matrix: what customers want (research answers), what competitors already say (profiles, moves, case studies) and
what we can show (proof library), crossed into a verdict. Names are invented."""
from __future__ import annotations

import json
from datetime import date

import pytest
from test_r28_profiles import env, org, person  # noqa: F401 - fixtures used by name
from test_r110_offer_matrix import conversation

from ri import usp_check as U


@pytest.fixture(autouse=True)
def empty(conn):
    conn.execute("delete from offer_candidates")
    conn.commit()


def firm(conn, key, name, *, services=(), hero="We build software", reference=False, is_us=False):
    prof = {"url": f"https://{key}.example/", "hero": {"value": hero, "source": f"https://{key}.example/", "asOf": "2026-11"},
            "services": list(services), "models": [], "strengths": []}
    conn.execute("insert into competitors(key, name, is_us, reference, origin, profile, updated_by) values (%s,%s,%s,%s,'PL',%s,'seed')",
                 (key, name, is_us, reference, json.dumps(prof)))


def proof(conn, title, audience="internal_only", tags=()):
    extra = ("Sales lead", "Marketing") if audience == "external_approved" else (None, None)
    conn.execute("insert into proof_assets(title, approved_audience, service_tags, approval_owner, approved_by, client_name) values (%s,%s,%s,%s,%s,'Lynx Bank')",
                 (title, audience, list(tags), *extra))


def test_matching_words_whole_for_short_terms_and_prefix_for_long_ones():
    rx = U.matcher(["PoC", "prototyp", "proof of concept"])
    assert rx.search("We ran a PoC.") and not rx.search("pocket money")
    assert rx.search("Rapid prototyping for banks") and rx.search("Prototypy AI") and rx.search("a proof-of-concept")
    assert U.snippet("x " * 100 + "prototype" + " y" * 100, rx).startswith("…")
    assert U.default_terms("Rapid AI Prototyping", "rapid_ai_prototyping")[0] == "prototyp"           # the offer's own words
    assert U.default_terms("Bank onboarding accelerator", None) == ["Bank onboarding accelerator", "onboarding", "accelerator"]
    assert U.clean_terms([" PoC ", "poc", "x", "  proof   of  value "]) == ["PoC", "proof of value"]


def test_verdict_rules():
    assert U.verdict({"customers": "strong", "competitors": "none", "us": "proven"}, None, 0)["key"] == "usp_strong"
    assert U.verdict({"customers": "some", "competitors": "few", "us": "some"}, None, 1)["key"] == "usp"
    v = U.verdict({"customers": "strong", "competitors": "crowded", "us": "proven"}, 4.5, 5)
    assert v["key"] == "table_stakes" and v["warn"] == "team_high_crowded" and v["todo"] == ["sharpen"]
    assert U.verdict({"customers": "some", "competitors": "none", "us": "none"}, 2, 0) == \
        {"key": "gap", "todo": ["ask_buyers", "add_proof"], "warn": "team_low_open", "team_usp": 2, "firms": 0}
    assert U.verdict({"customers": "none", "competitors": "few", "us": "proven"}, None, 1)["key"] == "unasked"
    assert U.verdict({"customers": "none", "competitors": "none", "us": "none"}, None, 0)["key"] == "unknown"


def test_the_three_circles_on_the_matrix(conn, env):  # noqa: F811
    c, h, o = env["c"], env["h"], env["o"]
    firm(conn, "us", "The Codest", services=["AI product prototyping"], is_us=True)
    firm(conn, "alpha", "Alpha Soft", services=["Team augmentation", "5-day Prototyping Sprint"])
    firm(conn, "beta", "Beta Labs", hero="Proof of concept in two weeks")
    firm(conn, "gamma", "Gamma IT", services=["Staff augmentation"])
    firm(conn, "delta", "Delta Ref", services=["AI prototyping"], reference=True)
    firm(conn, "omega", "Omega Old", services=["Rapid prototyping"])
    conn.execute("update competitors set retired_at=now() where key='omega'")          # a retired firm is not counted
    yr = date.today().year
    conn.execute("insert into competitor_moves(competitor_key, happened_on, move_type, headline, source_url, grade, impact, status, added_by, so_what) "
                 "values ('gamma', %s, 'offer', 'Gamma IT launches an AI PoC package', 'https://news.example/g', 'reported', 2, 'confirmed', 'seed', 'Our prototype offer meets theirs'), "
                 "('gamma', '2019-01', 'offer', 'Gamma IT old prototype offer', 'https://news.example/old', 'reported', 1, 'confirmed', 'seed', null), "
                 "('gamma', %s, 'offer', 'Gamma IT prototype rumour', 'https://news.example/c', 'reported', 1, 'candidate', 'seed', null)",
                 (f"{yr}-03", f"{yr}-04"))
    conn.execute("insert into competitor_cases(competitor_key, url, url_hash, status, title, built, published_on) "
                 "values ('alpha', 'https://alpha.example/case', 'h1', 'read', 'Bank chatbot', 'A prototype of a lending assistant', %s)", (date(yr, 1, 5),))
    proof(conn, "AI prototype of a claims workflow", "external_approved", ["llm"])
    proof(conn, "Hidden prototype", "restricted")
    proof(conn, "Payments platform rebuild", "internal_only")
    seen = conversation(conn, o["open"], quote="A working prototype in six weeks would be worth it to us.")
    conversation(conn, o["theirs"], quote="We pay for a proof of concept, not slides.", answer="Show us it works.", tags=("pain",))
    conversation(conn, o["open"], quote="Our core vendor is slow.", answer="Delivery keeps slipping.", tags=("pain",))                  # does not name it
    conn.commit()

    cand = c.post("/api/offer-matrix/candidates", json={"name": "Rapid AI Prototyping", "offer_key": "rapid_ai_prototyping"}, headers=h("bdm")).json()["id"]
    c.put(f"/api/offer-matrix/candidates/{cand}/scores", json={"scores": {"usp": {"score": 5}}}, headers=h("bdm"))
    u = c.get("/api/offer-matrix", headers=h("bdm")).json()["candidates"][0]["usp_check"]
    assert u["terms"][0] == "prototyp" and not u["custom_terms"] and u["tracked"] == 4
    # competitors: alpha (service + case), beta (headline), gamma (confirmed recent move only), delta (reference, tier 3)
    assert [(f["key"], f["tier"]) for f in u["competitors"]] == [("alpha", 1), ("beta", 1), ("gamma", 1), ("delta", 3)]
    alpha = u["competitors"][0]
    assert alpha["hits"] == 2 and alpha["cases"] == 1 and {e["kind"] for e in alpha["evidence"]} == {"profile", "case"}
    assert [e["url"] for e in u["competitors"][2]["evidence"]] == ["https://news.example/g"]
    # customers: two conversations name it, team-wide; bdm sees only the quote from the account in their scope
    cu = u["customers"]
    assert cu["conversations"] == 2 and cu["companies"] == 2 and cu["groups"] == {"banks": 2} and cu["tags"]["pain"] == 1
    assert [q["text"] for q in cu["quotes"]] == ["A working prototype in six weeks would be worth it to us."] and cu["hidden"] == 1
    assert cu["quotes"][0]["conversation_id"] == seen
    # us: the cleared proof (named, cleared), not the restricted one; our own profile says it too
    assert [(p["title"], p["cleared"], p["client_name"]) for p in u["us"]["proofs"]] == [("AI prototype of a claims workflow", True, "Lynx Bank")]
    assert u["us"]["we_say"] == ["AI product prototyping"]
    assert u["levels"] == {"customers": "some", "competitors": "crowded", "us": "proven"}
    assert u["verdict"]["key"] == "table_stakes" and u["verdict"]["warn"] == "team_high_crowded" and u["verdict"]["firms"] == 4

    # narrower words: only what nobody else says
    assert c.put(f"/api/offer-matrix/candidates/{cand}/terms", json={"terms": ["claims workflow", "six weeks"]}, headers=h("bdm2")).status_code == 403
    r = c.put(f"/api/offer-matrix/candidates/{cand}/terms", json={"terms": ["claims workflow", "six weeks", "six weeks"]}, headers=h("bdm"))
    assert r.json() == {"terms": ["claims workflow", "six weeks"]}
    u = c.get("/api/offer-matrix", headers=h("bdm")).json()["candidates"][0]["usp_check"]
    assert u["custom_terms"] and u["competitors"] == [] and u["customers"]["conversations"] == 1 and len(u["us"]["proofs"]) == 1
    assert u["verdict"]["key"] == "usp" and u["verdict"]["todo"] == ["ask_buyers"]
    # back to the offer's words
    c.put(f"/api/offer-matrix/candidates/{cand}/terms", json={"terms": []}, headers=h("mgr"))
    assert c.get("/api/offer-matrix", headers=h("bdm")).json()["candidates"][0]["usp_check"]["terms"][0] == "prototyp"
    assert conn.execute("select count(*) n from audit_events where operation='offer_usp_terms_set'").fetchone()["n"] == 2
