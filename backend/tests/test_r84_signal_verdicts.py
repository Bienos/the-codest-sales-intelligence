"""How far each buying signal can be trusted (rules/signal_verdicts.yaml) and what the Buying signals page gets from it: a verdict, an evidence
grade, an official or reported source, how long each signal stays warm, a fingerprint per company, and the "core signals only" switch."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

from ri import signal_verdicts
from ri.api.buying_signals import _grade, _warm
from test_r29_buying_signals import _names, world  # noqa: F401  (the world fixture: Kestrel Pay with funding news, Fjord Bank with a payments programme)

RULES = Path(signal_verdicts.__file__).resolve().parents[2] / "rules" / "signal_rules.yaml"


def test_every_active_signal_rule_has_a_verdict():
    rules = yaml.safe_load(RULES.read_text(encoding="utf-8"))["rules"]
    active = {r["id"] for r in rules if r.get("status") == "active" and r.get("kind") == "signal"}
    table = signal_verdicts.table()
    assert active - set(table) == set(), "an active rule without a verdict would silently count as 'test'"
    assert {v["verdict"] for v in table.values()} <= set(signal_verdicts.VERDICTS)
    assert all(v["note"] for v in table.values())
    # the strongest evidence from the audit
    assert signal_verdicts.of("SRC-01")["verdict"] == "core" and signal_verdicts.of("SRC-01")["evidence"] == "D"
    assert signal_verdicts.is_core("MAN-01") and signal_verdicts.is_core("COM-01") and signal_verdicts.is_core("REL-03")
    assert not signal_verdicts.is_core("CAP-01") and not signal_verdicts.is_core("PRG-06")
    assert signal_verdicts.of("ZZZ-99") == signal_verdicts.DEFAULT           # an unlisted rule is "test"


def test_a_typo_in_the_verdicts_file_fails_loudly(tmp_path):
    bad = tmp_path / "v.yaml"
    bad.write_text("verdicts:\n  SRC-01: {verdict: maybe, evidence: A, note: x}\n", encoding="utf-8")
    with pytest.raises(ValueError):
        signal_verdicts.table.__wrapped__(bad)


def test_official_or_reported():
    assert _grade("S1", None, "https://ted.europa.eu/x", "bank.example") == "official"            # a notice
    assert _grade("S4", "https://bank.example/press", None, "bank.example") == "official"          # an official URL on the claim
    assert _grade("S4", None, "https://news.bank.example/a", "bank.example") == "official"         # the company's own site
    assert _grade("S4", None, "https://www.finextra.com/a", "bank.example") == "reported"          # press
    assert _grade(None, None, "https://notbank.example/a", "bank.example") == "reported"           # a look-alike domain is not theirs


def test_how_long_a_signal_stays_warm():
    now = datetime(2026, 11, 30, tzinfo=timezone.utc)
    half = _warm(now - timedelta(days=45), now + timedelta(days=45), now)
    assert half["left"] == 0.5 and half["until"] == now + timedelta(days=45)
    assert _warm(now - timedelta(days=100), now - timedelta(days=10), now)["left"] == 0.0
    assert _warm(now, None, now) == {"until": None, "left": None}
    assert _warm(None, "2026-12-07T10:00:00+00:00", now)["left"] == 1.0         # a tender deadline as text, with no start: still open


def test_buying_signals_carry_verdicts_and_the_core_switch(world):  # noqa: F811
    c, h = world["c"], world["h"]
    body = c.get("/api/buying-signals", headers=h("bdm")).json()
    assert body["verdict"] == "" and body["verdicts"] == {"core": 1, "test": 1}
    by = {x["organization"]["name"]: x for x in body["companies"]}
    kestrel, fjord = by["Kestrel Pay"], by["Fjord Bank"]

    # funding with a stated build is core (COM-01: +25% purchases in the study); a named payments programme is still being tested
    assert kestrel["verdict"] == "core" and fjord["verdict"] == "test"
    s = kestrel["signals"][0]
    assert (s["rule_id"], s["verdict"], s["evidence_grade"]) == ("COM-01", "core", "A") and s["evidence_note"]
    assert s["evidence"]["grade"] == "official"                    # the page is on kestrelpay.example, the company's own domain
    assert 1 <= len(s["check_first"]) <= 2 and all(q.endswith("?") for q in s["check_first"])   # the rule's commercial questions
    assert body["pulse"]["tenders_soon"] == 0 and body["pulse"]["tenders_soon_days"] == 15
    assert kestrel["family_counts"] == {"COM": 2}                   # this funding news and the older one folded into it
    assert fjord["family_counts"] == {"PRG": 1}
    warm = s["warm"]
    assert warm["until"] and 0 < warm["left"] < 1                   # ten days into its window
    assert kestrel["warm"]["closes"] is False and kestrel["warm"]["until"] == warm["until"]

    core = c.get("/api/buying-signals?verdict=core", headers=h("bdm")).json()
    assert _names(core) == ["Kestrel Pay"]                          # only companies with a core signal
    assert core["verdict"] == "core" and core["verdicts"] == {"core": 1, "test": 1}      # the counts still say what the switch hides
    assert core["totals"]["companies"] == 1
    assert c.get("/api/buying-signals?verdict=maybe", headers=h("bdm")).status_code == 422


def test_sector_map_and_the_sector_filter(world):  # noqa: F811
    c, h = world["c"], world["h"]
    body = c.get("/api/buying-signals", headers=h("bdm")).json()
    by = {x["organization"]["name"]: x for x in body["companies"]}
    # the same words as the Tenders page: a payments company is "payments", a bank is "banks"
    assert by["Kestrel Pay"]["organization"]["sector"] == "payments" and by["Fjord Bank"]["organization"]["sector"] == "banks"
    assert "list_eligibility" not in by["Kestrel Pay"]["organization"]                    # only the answer leaves the server
    # banks first, then payments; each family counts companies, not news
    assert body["sectors"] == [{"sector": "banks", "companies": 1, "families": {"PRG": 1}},
                               {"sector": "payments", "companies": 1, "families": {"COM": 1}}]

    banks = c.get("/api/buying-signals?sector=banks", headers=h("bdm")).json()
    assert _names(banks) == ["Fjord Bank"] and banks["sector"] == "banks"
    assert len(banks["sectors"]) == 2                                                   # the map still shows every sector to click

    # the map follows the core switch: Fjord Bank's only signal is still being tested
    core = c.get("/api/buying-signals?verdict=core", headers=h("bdm")).json()
    assert core["sectors"] == [{"sector": "payments", "companies": 1, "families": {"COM": 1}}]
    # and not the kind filter, so the other cells stay there to click
    assert len(c.get("/api/buying-signals?family=COM", headers=h("bdm")).json()["sectors"]) == 2
    assert c.get("/api/buying-signals?sector=fintechs", headers=h("bdm")).status_code == 422
