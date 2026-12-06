"""Signal dates and weight (docs/reviews/data-review-2026-12-05.md, findings 1 and 2): a signal never starts in the future, a role left open is a
test signal on its own, and several hiring rules at one company are one story, not several."""
from datetime import datetime, timedelta, timezone

from ri.api.buying_signals import _strength
from ri.signals.engine import EvalEvent, evaluate, load_rules
from ri.signal_verdicts import is_core

NOW = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)


def _rule(rid):
    return next(r for r in load_rules() if r["id"] == rid)


def test_an_event_dated_ahead_starts_its_signal_the_day_it_was_published():
    """"The acquisition will complete on 31 December": that is when it happens, not when we learnt it. Its signal starts on publication."""
    ev = EvalEvent(event_type="acquisition_announced", attrs={"source_tier": "S2", "integration_or_tsa_stated": True}, summary="synthetic",
                   pub_at=NOW - timedelta(days=2), event_at=datetime(2026, 12, 31, tzinfo=timezone.utc))
    m, trace = evaluate(_rule("COM-02"), ev, NOW)
    assert trace == "matched" and m.effective_from == NOW - timedelta(days=2)
    assert m.expires_at == datetime(2026, 12, 31, tzinfo=timezone.utc) + timedelta(days=180)       # it still lasts from the real date

    ev.pub_at = None
    m, _ = evaluate(_rule("COM-02"), ev, NOW)
    assert m.effective_from == NOW                                                                    # no publication date: today


def test_a_role_left_open_is_a_test_signal_on_its_own():
    assert not is_core("CAP-03")
    assert is_core("CAP-02")                       # contract roles: they already buy outside engineers


def _s(rule, strength=1):
    return {"rule_id": rule, "strength": strength, "tender": False, "intent": None}


def test_several_hiring_rules_at_one_company_are_one_story():
    """CAP-01, CAP-03 and CAP-06 are all read from the same job ads: together they are not stronger than one. Hiring and a new product line are."""
    assert _strength([_s("CAP-01"), _s("CAP-03"), _s("CAP-06")]) == (1, "early")
    assert _strength([_s("CAP-03"), _s("PRG-06", 2)]) == (3, "several")
    assert _strength([_s("CAP-03"), _s("PRG-06")]) == (2, "several")
