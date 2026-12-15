"""Saved signals: a star on Buying signals puts an item on one shared list (migration 0134, ri.saved_signals), kept as the page showed it, within
each reader's account scope, with an Excel/CSV download. Company names are invented."""
import csv
import io
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

from openpyxl import load_workbook
from test_r4_crm_notify import mk_user
from test_r95_research_signals import world  # noqa: F401  (pytest fixture)

from ri import saved_signals as ss
from ri.db import q1, qa

NOW = datetime.now(UTC)


def _page(world, who="bdm"):
    body = world["c"].get("/api/buying-signals", headers=world["h"](who)).json()
    return {co["organization"]["name"]: co for co in body["companies"]}


def _platform(world):
    """Kestrel Pay's own checked funding signal, as the page lists it, and the key the page gives it."""
    co = _page(world)["Kestrel Pay"]
    s = next(s for s in co["signals"] if not s.get("origin"))
    return f"signal:{co['organization']['id']}:{s['id']}", s


def _put(world, key, who="bdm", **body):
    return world["c"].put("/api/saved-signals", json={"key": key, **body}, headers=world["h"](who))


def test_a_signal_is_starred_kept_as_the_page_showed_it_and_survives_its_window(conn, world):
    c, h = world["c"], world["h"]
    key, s = _platform(world)
    assert c.get("/api/saved-signals", headers=h("bdm")).json()["items"] == []
    r = _put(world, key)
    assert r.status_code == 200, r.text
    got = r.json()
    assert (got["key"], got["kind"], got["company"], got["rule_id"], got["summary"], got["saved_by"], got["note"]) == \
        (key, "signal", "Kestrel Pay", s["rule_id"], s["summary"], "bdm", None)
    assert got["evidence"]["url"] == s["evidence"]["url"] and got["rule_name"] and got["saved_at"]
    row = q1(conn, "select * from saved_signals")
    assert (row["item_key"], row["kind"], str(row["signal_id"]), str(row["event_id"]), row["rule_id"]) == (key, "signal", s["id"], s["event_id"], s["rule_id"])
    assert row["snapshot"]["summary"] == s["summary"] and row["snapshot"]["company"] == "Kestrel Pay"

    # starring again is harmless: one row, the first person stays; a note is kept until a new one (or an empty one) is sent
    assert _put(world, key).status_code == 200 and q1(conn, "select count(*) n from saved_signals")["n"] == 1
    assert _put(world, key, note="  call the CTO\nthis week ").json()["note"] == "call the CTO this week"
    assert _put(world, key).json()["note"] == "call the CTO this week"
    assert _put(world, key, note="").json()["note"] is None
    assert [e["event"] for e in qa(conn, "select event from product_events where event like 'signal_%%saved'")] == ["signal_saved"]

    assert c.get("/api/saved-signals/keys", headers=h("bdm")).json() == {"keys": [key]}
    assert [i["key"] for i in c.get("/api/saved-signals", headers=h("bdm")).json()["items"]] == [key]

    # the window ends: the page drops the signal, the saved find stays readable
    conn.execute("update signals set expires_at = now() - interval '1 day' where id=%s", (s["id"],))
    conn.commit()
    assert not [x for x in _page(world)["Kestrel Pay"]["signals"] if x["id"] == s["id"]]
    kept = c.get("/api/saved-signals", headers=h("bdm")).json()["items"]
    assert [(i["key"], i["summary"]) for i in kept] == [(key, s["summary"])]

    assert c.delete(f"/api/saved-signals?key={key}", headers=h("bdm")).json() == {"key": key, "saved": False}
    assert c.get("/api/saved-signals", headers=h("bdm")).json()["items"] == [] and c.delete(f"/api/saved-signals?key={key}", headers=h("bdm")).status_code == 200
    assert {e["event"] for e in qa(conn, "select event from product_events")} >= {"signal_saved", "signal_unsaved"}


def test_the_list_is_shared_but_each_reader_sees_only_the_accounts_in_their_scope(conn, world):
    c, h, o = world["c"], world["h"], world["o"]
    key, _ = _platform(world)
    assert _put(world, key, note="our best lead").status_code == 200
    # a colleague (another seller) sees it, adds their own note, and the first person stays on it
    seen = c.get("/api/saved-signals", headers=h("other")).json()["items"]
    assert [(i["key"], i["saved_by"], i["note"]) for i in seen] == [(key, "bdm", "our best lead")]
    assert _put(world, key, who="other", note="agreed").json()["saved_by"] == "bdm"
    assert c.get("/api/saved-signals/keys", headers=h("bdm")).json()["keys"] == [key]

    # an account that belongs to another seller: its signal can be starred by someone who may see it, and only by them
    mk_user(conn, "admin@x", "admin")
    conn.commit()
    theirs = next(s for s in _page(world, "admin")["Owned Elsewhere"]["signals"])
    their_key = f"signal:{o['theirs']}:{theirs['id']}"
    assert _put(world, their_key, who="bdm").status_code == 404 and _put(world, their_key, who="other").status_code == 404
    assert _put(world, their_key, who="admin").status_code == 200
    for who in ("bdm", "other"):
        assert [i["key"] for i in c.get("/api/saved-signals", headers=h(who)).json()["items"]] == [key]
        assert c.get("/api/saved-signals/keys", headers=h(who)).json()["keys"] == [key]
        assert "Owned Elsewhere" not in c.get("/api/saved-signals.csv", headers=h(who)).content.decode("utf-8-sig")
        assert c.delete(f"/api/saved-signals?key={their_key}", headers=h(who)).status_code == 200      # nothing to take off for them
    assert _put(world, their_key, who="bdm", note="mine now").status_code == 404
    assert q1(conn, "select count(*) n from saved_signals where item_key=%s", (their_key,))["n"] == 1 and q1(conn, "select note from saved_signals where item_key=%s", (their_key,))["note"] is None
    assert sorted(i["key"] for i in c.get("/api/saved-signals", headers=h("admin")).json()["items"]) == sorted([key, their_key])
    # anyone in scope may take a shared star off
    assert c.delete(f"/api/saved-signals?key={key}", headers=h("other")).status_code == 200
    assert c.get("/api/saved-signals", headers=h("bdm")).json()["items"] == []


def test_unknown_keys_are_refused_and_sign_in_and_permission_are_required(conn, world):
    c, h, o = world["c"], world["h"], world["o"]
    nothing = "00000000-0000-0000-0000-000000000000"
    for bad in ("signal:not-a-key", f"signal:{o['kestrel']}:{nothing}", f"signal:{o['kestrel']}:research:nope", f"signal:{nothing}:{nothing}",
                f"tender:{nothing}", f"list:{o['kestrel']}:row-7", "campaign:123456"):
        assert _put(world, bad).status_code == 404, bad
    assert _put(world, "abc").status_code == 422                                          # too short to be a key at all
    assert q1(conn, "select count(*) n from saved_signals")["n"] == 0
    assert c.put("/api/saved-signals", json={"key": f"signal:{o['kestrel']}:{nothing}"}).status_code in (401, 403)
    for path in ("/api/saved-signals", "/api/saved-signals/keys", "/api/saved-signals.csv", "/api/saved-signals.xlsx"):
        assert c.get(path).status_code in (401, 403), path
        assert c.get(path, headers=h("mkt")).status_code == 403, path                  # marketing does not read accounts


def test_the_list_downloads_as_csv_and_excel_and_text_never_runs_as_a_formula(conn, world):
    c, h = world["c"], world["h"]
    key, s = _platform(world)
    evil = '=HYPERLINK("http://evil.example","click")'
    assert _put(world, key, note=evil).status_code == 200
    r = c.get("/api/saved-signals.csv", headers=h("bdm"))
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv") and "saved-signals.csv" in r.headers["content-disposition"]
    assert r.content.startswith(b"\xef\xbb\xbf")                                          # a byte-order mark: Excel reads accents
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert rows[0] == ss.HEADER and len(rows) == 2
    row = dict(zip(rows[0], rows[1], strict=True))
    assert (row["Company"], row["Signal"], row["What happened"], row["Saved by"], row["Source link"]) == \
        ("Kestrel Pay", "Funding round", s["summary"], "bdm", s["evidence"]["url"])           # the rule's long text, cut at its first bracket
    assert row["Note"] == "'" + evil and row["Saved on"] == NOW.date().isoformat()

    x = c.get("/api/saved-signals.xlsx", headers=h("bdm"))
    assert x.status_code == 200 and "spreadsheetml" in x.headers["content-type"] and "saved-signals.xlsx" in x.headers["content-disposition"]
    ws = load_workbook(io.BytesIO(x.content)).active
    assert [c_.value for c_ in ws[1]] == ss.HEADER and ws.max_row == 2
    cells = {ws.cell(1, i).value: ws.cell(2, i) for i in range(1, len(ss.HEADER) + 1)}
    assert cells["Company"].value == "Kestrel Pay" and cells["Note"].value == evil and cells["Note"].data_type == "s"      # text, not a formula
    assert [(a["detail"]["format"], a["detail"]["rows"]) for a in qa(conn, "select detail from audit_events where operation='saved_signals_exported' order by id")] == [("csv", 1), ("xlsx", 1)]

    assert c.delete(f"/api/saved-signals?key={key}", headers=h("bdm")).status_code == 200
    assert list(csv.reader(io.StringIO(c.get("/api/saved-signals.csv", headers=h("bdm")).content.decode("utf-8-sig")))) == [ss.HEADER]       # an empty list is still a file


def test_your_research_signals_and_open_tenders_can_be_starred_too(conn, world, monkeypatch):
    c, h, o = world["c"], world["h"], world["o"]
    # a signal from the owner's own workbook (an RFP row with a deadline)
    sheet = _page(world)["Sheet Only Bank"]
    rfp = next(s for s in sheet["signals"] if s["rule_id"] == "SRC-01")
    assert rfp["origin"] == "your_research" and rfp["id"].startswith("research:")
    key = f"signal:{o['sheet']}:{rfp['id']}"
    got = _put(world, key).json()
    assert (got["kind"], got["company"], got["rule_id"], got["origin"], got["summary"]) == ("research", "Sheet Only Bank", "SRC-01", "your_research", rfp["summary"])
    assert got["tender"] and got["workbook"] == rfp["workbook"]
    row = q1(conn, "select signal_id, event_id from saved_signals where item_key=%s", (key,))
    assert (row["signal_id"], row["event_id"]) == (None, None)                            # a workbook row has no platform signal or event behind it

    # an open tender finding (what the page lists through ri.findings); the finding's id is its event
    ev = q1(conn, "select id::text as id from events where subject_org_id=%s", (o["kestrel"],))["id"]
    finding = {"id": ev, "event_ids": [ev], "type": "procurement_notice", "summary": "Kestrel Pay tender", "summary_en": "A payments platform build", "summary_pl": None,
               "happened": NOW - timedelta(days=2), "why": None,
               "tender": {"title": "Payments platform build", "url": "https://ted.example/T-9", "deadline": NOW + timedelta(days=12), "scope": None, "notice_id": "T-9", "checked_at": None},
               "evidence": [{"claim": "Notice T-9: payments platform", "translation": None, "url": "https://ted.example/T-9", "source": "TED", "published_at": NOW}],
               "organization": {"id": o["kestrel"], "name": "Kestrel Pay", "country": "GB"}}
    monkeypatch.setattr("ri.findings.findings", lambda *a, **k: [finding])
    tkey = f"signal:{o['kestrel']}:{ev}"
    t = _put(world, tkey).json()
    assert (t["kind"], t["rule_id"], t["summary"], t["summary_en"], t["tender"]["url"], t["evidence"]["source"]) == \
        ("tender", "SRC-01", "Payments platform build", "A payments platform build", "https://ted.example/T-9", "TED")
    assert t["tender"]["deadline"].startswith((NOW + timedelta(days=12)).date().isoformat()) and t["rule_name"]
    assert str(q1(conn, "select event_id from saved_signals where item_key=%s", (tkey,))["event_id"]) == ev
    assert sorted(i["kind"] for i in c.get("/api/saved-signals", headers=h("bdm")).json()["items"]) == ["research", "tender"]
    csv_rows = list(csv.DictReader(io.StringIO(c.get("/api/saved-signals.csv", headers=h("bdm")).content.decode("utf-8-sig"))))
    assert {r["Company"]: r["Tender deadline"] for r in csv_rows}["Kestrel Pay"] == (NOW + timedelta(days=12)).date().isoformat()


def test_the_migration_rolls_back_and_runs_again_without_harm(conn):
    sql = (Path(ss.__file__).resolve().parents[2] / "migrations" / "0134_saved_signals.sql").read_text(encoding="utf-8")
    rollback = re.search(r"^-- Rollback: (.+)$", sql, re.M)
    assert rollback and rollback.group(1).strip() == "DROP TABLE IF EXISTS saved_signals;"
    conn.execute(rollback.group(1))
    conn.commit()
    assert q1(conn, "select to_regclass('saved_signals') as t")["t"] is None
    for _ in range(2):                                                                     # re-running it is safe
        conn.execute(sql)
        conn.commit()
    assert q1(conn, "select relrowsecurity from pg_class where relname='saved_signals'")["relrowsecurity"] is True
    assert q1(conn, "select count(*) n from saved_signals")["n"] == 0
