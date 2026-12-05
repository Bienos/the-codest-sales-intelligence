"""The sequence a signal campaign sends: every email carries the lead's own signal, and every line passes the brand review. No database."""
from datetime import datetime

import pytest

from ri.outbound import signal_campaigns as sc
from ri.outbound.brand_check import review_sequence

WHEN = datetime(2026, 11, 3)
JOB = {"event_type": "engineering_job_opened", "attrs": {"title": "Senior Fullstack Engineer (m/f/d) - AI Health tech"}, "summary": "x"}
HARD = {"event_type": "job_hard_to_fill", "attrs": {"title": "Senior Platform Engineer", "days_open": 196}, "summary": "x"}
VENDOR = {"event_type": "job_mentions_external_vendor", "attrs": {"title": "Senior Analyst – ETF Operations"}, "summary": "x"}
NEWS = {"event_type": "funding_announced", "attrs": {}, "date": WHEN,
        "summary": "Payhawk raised $280m in a Series C round at a $2bn valuation. Goldman Sachs Alternatives led the round."}


def rendered(rule_id: str, signal: dict, company: str = "Acme Pay") -> tuple[str, list[dict]]:
    hook = sc.hook_for(signal, company)
    v = {"firstName": "Ada", "companyName": company, **sc.signal_variables(rule_id, hook)}
    return hook, [{**s, "subject": sc.render(s["subject"], v), "body": sc.render(s["body"], v)} for s in sc.DEFAULT_STEPS]


def test_job_ads_open_with_the_role_not_the_record():
    assert sc.hook_for(JOB, "voize") == "I noticed voize is hiring a Senior Fullstack Engineer - AI Health tech."
    assert sc.hook_for(HARD, "ENSEK") == "I noticed the Senior Platform Engineer role at ENSEK is still open after 196 days."
    assert sc.hook_for({**HARD, "attrs": {"title": "Java Developer", "reposted": True}}, "ENSEK") == "I noticed the Java Developer role at ENSEK has been posted again."
    assert sc.hook_for(VENDOR, "Delta") == "I noticed the Senior Analyst, ETF Operations ad at Delta says the team works with outside engineering partners."
    assert sc.hook_for({"event_type": "contractor_job_opened", "attrs": {"title": "AI Solution Architect"}}, "Delta") == "I noticed Delta is hiring a contract AI Solution Architect."
    assert sc.hook_for({"event_type": "engineering_job_opened", "attrs": {"title": "ML Ops (US Federal)"}}, "Sana") == "I noticed Sana is hiring engineers."


def test_news_quotes_one_clean_sentence_or_says_what_kind_of_news_it_was():
    assert sc.hook_for(NEWS, "Payhawk") == "I saw the news from November 2026: Payhawk raised $280m in a Series C round at a $2bn valuation."
    noted = {**NEWS, "summary": "Pliant announced a Series C round, which the article says will fund its expansion."}
    assert sc.hook_for(noted, "Pliant") == "I saw the news about the new funding round at Pliant."          # an extractor's note is never quoted
    long = {**NEWS, "event_type": "product_launch", "summary": "Acme launched " + "a very long product description " * 8 + "."}
    assert sc.hook_for(long, "Acme") == "I saw the news about the new product at Acme."
    leader = {"event_type": "technology_leader_appointed", "attrs": {}, "date": WHEN, "summary": "Jan Kowalski joins Acme as Chief Technology Officer."}
    assert "Kowalski" not in sc.hook_for(leader, "Acme")                                           # the reader may be the new leader
    moved = {"event_type": "relationship_changed", "attrs": {"person_id": "p1"}, "summary": "Ann Lee, known to us from X, now works at Acme."}
    assert "known to us" not in sc.hook_for(moved, "Acme") and "Ann" not in sc.hook_for(moved, "Acme")


def test_company_names_drop_legal_forms():
    assert [sc.short_company(n) for n in ("InPost sp. z o.o.", "Avida Finans AB (publ)", "SAP SE", "Delta Capita Ltd", "N26", "Capital Group")] == \
        ["InPost", "Avida Finans", "SAP", "Delta Capita", "N26", "Capital Group"]


def test_every_email_carries_the_signal():
    _, steps = rendered("COM-06", {**NEWS, "event_type": "product_launch", "summary": "Acme launched a card for small firms."})
    assert steps[0]["subject"] == "Acme Pay and the new product"
    assert "Acme launched a card for small firms" in steps[0]["body"] and sc.copy_for("COM-06")["question"] in steps[0]["body"]
    assert sc.copy_for("COM-06")["follow_up"] in steps[1]["body"] and steps[1]["subject"] == "Re: Acme Pay and the new product"
    assert sc.copy_for("COM-06")["scope"] in steps[2]["body"]
    assert sc.copy_for("CAP-03")["topic"] == "the role that is still open" and sc.copy_for("CAP-03")["question"] == sc.COPY_FAMILY["CAP"]["question"]


@pytest.mark.parametrize("rule_id", sorted({*sc.ANGLES, *sc.COPY, "PRG-10", "PRG-16", "SRC-03", "REL-03"}))
@pytest.mark.parametrize("signal", [JOB, HARD, VENDOR, NEWS], ids=["job", "hard", "vendor", "news"])
def test_the_sequence_passes_the_brand_review_for_every_signal(rule_id, signal):
    hook, steps = rendered(rule_id, signal)
    review = review_sequence(steps, {"signal": f"{hook} Acme Pay"})
    assert review["passed"], review["breaks"]


def test_the_template_names_only_known_variables():
    template = review_sequence(sc.DEFAULT_STEPS, {"signal": ""}, placeholders=sc.CAMPAIGN_PLACEHOLDERS)
    assert not [b for b in template["breaks"] if b["code"] != "number_not_in_source"]


def test_first_party_engagement_is_never_a_cold_campaign():
    assert {"REL-02", "REL-07"} <= sc.NO_OUTREACH
