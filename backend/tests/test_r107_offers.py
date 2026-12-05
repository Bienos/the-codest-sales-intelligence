"""Build 1: every play carries an offer, an entry offer, an asset and a style (rules/offers.yaml, rules/sales_plays.yaml)."""
from __future__ import annotations

import yaml

from ri import feed, offers
from ri.buyer.plays import catalogue


def test_the_rule_files_agree_and_pass_the_brand_check():
    assert offers.problems() == []
    ids = [p["id"] for p in catalogue()]
    assert ids[-2:] == ["SP-11", "SP-12"] and len(ids) == len(set(ids))
    o = offers.load()
    assert {x["name"] for x in o["offers"].values()} == {"Rapid AI Prototyping", "AI-Assisted Engineering", "AI Solutions & Integration",
                                                        "Staff Augmentation", "Product Development / Team Extension"}
    assert all(x["price"] == "to be set" for x in o["offers"].values())            # until Delivery and Finance decide (Decision 14)
    assert all(x["price"] == "to be set" and x["scope"] == "to be set" for x in o["entry_offers"].values())


def test_the_loader_refuses_names_and_rules_it_does_not_know(monkeypatch):
    bad = {p["id"]: dict(p) for p in catalogue()}
    bad["SP-01"]["offer"] = "consulting_hours"
    bad["SP-02"]["asset"] = "a_webinar"
    bad["SP-03"]["style"] = "loud"
    bad["SP-04"]["triggers"] = {"rules": ["XYZ-99"]}
    del bad["SP-05"]["entry_offer"]
    monkeypatch.setattr(offers, "_plays", lambda: bad)
    found = "\n".join(offers.problems())
    for text in ("SP-01: offer 'consulting_hours'", "SP-02: asset 'a_webinar'", "SP-03: style 'loud'", "SP-04: trigger rule XYZ-99",
                 "SP-05: no entry_offer key"):
        assert text in found


def test_offer_text_goes_through_the_brand_check(monkeypatch):
    o = offers.load()
    bad = {**o, "offers": {**o["offers"], "staff_augmentation": {**o["offers"]["staff_augmentation"], "name": "World-class Staff Augmentation"}},
           "assets": {**o["assets"], "case_study": {**o["assets"]["case_study"], "problem": "How MUFG cut costs by 40%"}}}
    monkeypatch.setattr(offers, "load", lambda: bad)
    found = "\n".join(offers.problems())
    assert "avoid-list word: World-class" in found and "MUFG must never appear" in found and "40% is not in any verified source" in found


def test_every_live_signal_type_has_an_offer_line():
    rules = yaml.safe_load((offers.RULES / "signal_rules.yaml").read_text(encoding="utf-8"))["rules"]
    for r in rules:
        if r.get("kind") == "negative" or r.get("status") != "active":
            continue
        line = offers.for_rules([r["id"]])
        assert line and line["set"] and line["style"], r["id"]
    assert offers.for_rules(["NEG-03"]) is None and offers.for_rules(["RES-01"]) is None     # leads to no play: the screen says "Offer not set"


def test_fit_and_plays_carry_the_block():
    f = feed.fit_for(["CAP-01"])
    assert f["offer"]["offer"]["name"] == "Staff Augmentation" and f["offer"]["entry_offer"]["name"] == "A low-risk start"
    assert f["plays"][0]["offer"] == f["offer"]
    lead = feed.fit_for(["MAN-01"])["offer"]                 # a new technology leader now has its own play
    assert (lead["play_id"], lead["offer"]["name"], lead["entry_offer"]["id"], lead["style"]["id"]) == ("SP-11", "AI-Assisted Engineering", "leader_review", "insight")
    ai = offers.offer_line("SP-07")
    assert (ai["offer"]["name"], ai["entry_offer"]["name"], ai["asset"]["name"]) == ("AI Solutions & Integration", "Rapid AI Prototyping", "AI Banking Report 2027")
    tender = offers.offer_line("SP-09")
    assert tender["offer"]["derived"] and tender["entry_offer"] is None and tender["asset"]["id"] == "supplier_pack"
    assert offers.offer_line("SP-12")["live"] is True and offers.offer_line("SP-01")["live"] is True      # SP-12 went live with build 10
    engaged = offers.for_rules(["REL-07"])
    assert engaged["play_id"] == "SP-12" and engaged["offer"]["derived"]   # on its own: the offer of the signal it comes with
