"""RI_COMPETITOR_SOURCES_OFF: the owner switches a source off for every firm (a source whose terms do not allow automated collection until
permission is given). Nothing is fetched for it, in the daily check, the old weekly job or a person's "Check now", and the source plan shows
it as blocked with the reason. Empty by default: nothing changes."""
from datetime import datetime, timezone

from ri import competitor_sourceplan as sp
from ri import competitor_sources as cs
from ri import competitor_watch as cw
from ri import competitors as ct

NOW = datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc)


def _fetch(calls):
    def fetch(url):
        calls.append(url)
        if "partners.aws" in url:
            return '{"message": {"results": []}}'
        return "<html></html>"
    return fetch


def test_a_source_switched_off_by_the_owner_fetches_nothing(conn, monkeypatch):
    ct.load_seed(conn)
    conn.commit()
    comps = cw.tracked(conn, lean=True)
    monkeypatch.setenv("RI_COMPETITOR_SOURCES_OFF", "aws, Clutch")
    calls: list[str] = []
    assert cw.run_check(conn, "aws", fetch=_fetch(calls), now=NOW)["skipped"].startswith("off")
    assert cw.run_check(conn, "clutch", fetch=_fetch(calls), now=NOW)["skipped"].startswith("off")
    assert cs.aws(conn, comps, _fetch(calls), NOW, lambda s: None)["aws_checked"] == 0             # the old weekly job's path
    assert cs.clutch(conn, comps, _fetch(calls), NOW)["clutch_checked"] == 0
    assert calls == []
    key = comps[0]["key"]
    plan = sp.plan(conn, comps)
    assert plan[key]["aws"]["status"] == "blocked" and "RI_COMPETITOR_SOURCES_OFF" in plan[key]["aws"]["reason"]
    assert plan[key]["clutch"]["status"] == "blocked" and plan[key]["homepage"]["status"] != "blocked"


def test_nothing_changes_while_the_switch_is_empty(conn, monkeypatch):
    ct.load_seed(conn)
    conn.commit()
    monkeypatch.delenv("RI_COMPETITOR_SOURCES_OFF", raising=False)
    calls: list[str] = []
    out = cw.run_check(conn, "aws", fetch=_fetch(calls), now=NOW, sleep=lambda s: None)
    assert "skipped" not in out and out["aws_checked"] > 0 and all("partners.aws" in u for u in calls)
    assert cw.sources_off() == set()
