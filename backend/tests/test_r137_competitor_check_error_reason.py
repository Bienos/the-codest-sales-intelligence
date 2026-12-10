"""A failed competitor check keeps why it failed (ri/competitor_watch.why), not only the error's class: on 10 Dec 2026 every news search
was refused by the provider and the record said only "ExaStopped". Names are made up."""
from datetime import datetime, timezone

import httpx

from ri import competitor_watch as cw
from ri import competitors as ct
from ri.research.exa_search import ExaStopped
from ri.sources.base import SchemaDrift

NOW = datetime(2026, 12, 10, 5, 10, tzinfo=timezone.utc)


def _refused(purpose, body):
    try:
        raise SchemaDrift('unexpected status 400: {"error": "invalid startPublishedDate"}', status=400)
    except SchemaDrift as e:
        raise ExaStopped("Exa did not accept the request.", "schema_drift") from e


def test_why_keeps_the_class_first_and_the_underlying_reason():
    try:
        _refused("x", {})
    except ExaStopped as e:
        text = cw.why(e)
    assert text.startswith("ExaStopped (schema_drift): Exa did not accept the request.")
    assert 'SchemaDrift: unexpected status 400: {"error": "invalid startPublishedDate"}' in text
    assert cw.why(httpx.ConnectError("All connection attempts failed")) == "ConnectError: All connection attempts failed"
    assert cw.why(RuntimeError()) == "RuntimeError"                                 # nothing more to say: the class alone, as before
    assert len(cw.why(RuntimeError("x " * 500))) == 200


def test_a_refused_news_search_records_the_providers_answer(conn):
    ct.load_seed(conn)
    out = cw.run_check(conn, "news", fetch=lambda u: "", search=_refused, now=NOW)
    assert out["news_failed"] > 0
    errs = [r["last_error"] for r in conn.execute("SELECT last_error FROM competitor_watch WHERE check_name='news'").fetchall()]
    assert errs and all("unexpected status 400" in e and e.startswith("ExaStopped") for e in errs)


def test_a_source_switched_off_for_everyone_is_neither_failing_nor_late(conn, monkeypatch):
    """A source the owner switched off (RI_COMPETITOR_SOURCES_OFF) or GDELT while it is disabled: old errors and old results stay as
    history, but the coverage view counts the firms as switched off, not failing or late."""
    from ri import competitor_freshness as fr
    ct.load_seed(conn)
    key = cw.tracked(conn)[0]["key"]
    old = datetime(2026, 11, 1, tzinfo=timezone.utc)
    for check in ("clutch", "gdelt", "homepage"):
        cw.remember(conn, key, check, None, old, error="HTTPStatusError")
    monkeypatch.delenv("RI_GDELT_ENABLED", raising=False)
    monkeypatch.setenv("RI_COMPETITOR_SOURCES_OFF", "aws,clutch")
    out = fr.freshness(conn, can_refresh=False)
    by = {c["key"]: c for c in out["checks"]}
    for name in ("clutch", "gdelt", "aws"):
        assert by[name]["failing"] == 0 and by[name]["late"] == 0 and by[name]["firms"] == 0 and by[name]["switchedOff"] > 0
    assert by["homepage"]["failing"] == 1                                  # a source still read keeps its real failure
    f = out["firms"][key]
    assert {"clutch", "aws"} <= set(f["switchedOff"]) and "gdelt" not in f["switchedOff"]       # GDELT off is a platform default: not listed
    assert "clutch" not in f["errors"] and "gdelt" not in f["errors"] and "gdelt" not in f["late"]
    assert "homepage" in f["errors"]
    monkeypatch.setenv("RI_GDELT_ENABLED", "true")                         # switched back on: its failure counts again
    assert {c["key"]: c for c in fr.freshness(conn, can_refresh=False)["checks"]}["gdelt"]["failing"] == 1
