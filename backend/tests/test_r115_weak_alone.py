"""Build 12: signals that are weak on their own (Growth Playbook 11) count only as a second signal. An account whose every live signal is one of
them stays in "watch", never "now"; one other signal lifts the cap. Companies are invented."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from test_r11_hunters import _org, _signal
from test_r11_hunters import sig as _sig

from ri import tiers
from ri.scoring import WARM, recompute_scores, score_account, weak_alone_rules
from ri.signals.engine import load_rules

NOW = datetime(2026, 11, 21, 12, tzinfo=timezone.utc)
WEAK = frozenset({"COM-01", "COM-06", "COM-07", "COM-08", "SRC-08"})


def sig(rule, strength=2, tier="D4", age=1):
    return _sig(rule, strength, tier, age)


def test_the_weak_rules_are_marked_in_the_rule_file_and_keep_their_names_and_versions():
    rules = {r["id"]: r for r in load_rules()}
    assert weak_alone_rules() == WEAK
    for rid in WEAK:                                                     # marked, still active, still version 1.0.0: nothing is re-judged
        # (COM-01 is 1.1.0 since 19 Dec 2026: it now accepts any disclosed round, a change of its match, not of its weak-alone mark)
        assert rules[rid]["status"] == "active" and rules[rid]["version"] == ("1.1.0" if rid == "COM-01" else "1.0.0") and rules[rid]["kind"] == "signal"
    assert rules["COM-01"]["reason_code"] == "funding_for_build" and rules["COM-08"]["reason_code"] == "cost_programme_with_tech_scope"
    assert not any(r.get("weak_alone") for r in rules.values() if r["id"] not in WEAK)


def test_weak_signals_alone_stay_in_watch_however_many_there_are():
    # funding, a new AI product line, a partnership and a cost programme: 3 + 3 + 2 + 2 = 10 points, which would be hot
    alone = [sig("COM-01", 3), sig("COM-06", 3), sig("COM-07", 2), sig("COM-08", 2)]
    uncapped = score_account(alone, stopped=False, downgraded=False, now=NOW, weak=frozenset())
    assert uncapped["band"] == "hot"
    capped = score_account(alone, stopped=False, downgraded=False, now=NOW)
    assert capped["band"] == "watch" and capped["score"] < WARM and capped["weak_only"] is True
    assert all(t.get("weak_alone") for t in capped["top"])
    # a fit with no trigger (a competitor's case study names them) adds a family but is weak too
    assert score_account([*alone, sig("SRC-08", 1)], stopped=False, downgraded=False, now=NOW)["band"] == "watch"


def test_one_other_signal_lifts_the_cap():
    both = score_account([sig("COM-01", 2), sig("COM-06", 3), sig("CAP-01", 2, "D3")], stopped=False, downgraded=False, now=NOW)
    assert both["weak_only"] is False and both["band"] in ("warm", "hot") and both["score"] > WARM
    flags = {t["rule_id"]: t.get("weak_alone", False) for t in both["top"]}
    assert flags == {"COM-01": True, "COM-06": True, "CAP-01": False}
    # a strong signal alone is unchanged
    assert score_account([sig("SRC-01", 3, "D1")], stopped=False, downgraded=False, now=NOW)["weak_only"] is False


def test_the_tier_says_a_weak_signal_needs_a_second_one(conn):
    weak = _org(conn, "Synthetic Funded Fintech Ltd", "GB", "Fintech", 900, "funded.example")
    mixed = _org(conn, "Synthetic Hiring Bank plc", "GB", "Bank", 5000, "hiring.example")
    conn.execute("update organizations set list_priority='P1' where id = any(%s::uuid[])", ([weak, mixed],))
    for rule, strength in (("COM-01", 3), ("COM-06", 3), ("COM-08", 3)):
        _signal(conn, weak, rule, strength, days=1)
    _signal(conn, mixed, "COM-01", 3, days=1)
    _signal(conn, mixed, "COM-06", 3, days=1)
    _signal(conn, mixed, "SRC-01", 3, days=1)
    recompute_scores(conn, datetime.now(timezone.utc) + timedelta(seconds=1))
    band = {r["organization_id"]: r["band"] for r in conn.execute("select organization_id::text, band from account_scores where organization_id = any(%s::uuid[])",
                                                                    ([weak, mixed],)).fetchall()}
    assert band[weak] == "watch" and band[mixed] in ("warm", "hot")
    t = tiers.tiers_for(conn, [weak, mixed])
    assert t[weak]["timing"] == "watch" and t[weak]["n"] == 2 and t[weak]["weak_only"] is True
    assert t[weak]["why"] == "P1 on your lead list · " + tiers.WEAK_ONLY_TEXT
    assert "weak_only" not in t[mixed] and t[mixed]["timing"] in ("now", "soon")
    # in talks with us is still "now", whatever the signals
    conn.execute("update organizations set relationship='in_talks' where id=%s", (weak,))
    assert tiers.tiers_for(conn, [weak])[weak]["timing"] == "now"
