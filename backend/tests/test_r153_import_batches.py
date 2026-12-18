"""Sheet import, 18 Dec 2026: reconcile commits in batches and records each handled row (staging_reconciled), so a worker that dies
part-way loses at most one batch, and the next import picks up rows a dead run staged but never reconciled."""
from fixtures.sheets_factory import client_for, master_row, workbook_a

from ri.sheets import reconcile as R
from ri.sheets.importer import import_workbook


NAMES = ["Aurora", "Bramble", "Cobalt", "Delphi", "Ember", "Fjord", "Granite"]       # distinct, so fuzzy matching never merges them


def _rows(n):
    return [master_row(f"{NAMES[i]} Holdings plc", "United Kingdom") for i in range(n)]


def test_reconcile_commits_in_batches_and_marks_every_row(conn, monkeypatch):
    monkeypatch.setattr(R, "BATCH", 3)
    r = import_workbook(conn, client_for(a=workbook_a(_rows(7))), "A")
    assert r.status == "completed"
    assert conn.execute("select count(*) c from staging_reconciled").fetchone()["c"] == 7
    assert conn.execute("select count(*) c from organizations where display_name like '%% Holdings plc'").fetchone()["c"] == 7


def test_a_run_that_died_before_reconciling_is_not_unchanged_next_time(conn, monkeypatch):
    calls = {"n": 0}
    real = R.reconcile_staged_row

    def dies_after_two(*a, **k):                # the worker is lost while reconciling: two rows done, then nothing
        calls["n"] += 1
        if calls["n"] > 2:
            raise SystemExit("worker lost")
        return real(*a, **k)
    monkeypatch.setattr(R, "BATCH", 2)
    monkeypatch.setattr(R, "reconcile_staged_row", dies_after_two)
    try:
        import_workbook(conn, client_for(a=workbook_a(_rows(5))), "A")
    except SystemExit:
        pass
    conn.rollback()                             # what was not committed is gone, as after a crash
    assert conn.execute("select count(*) c from staging_reconciled").fetchone()["c"] == 2          # the first batch was kept
    monkeypatch.setattr(R, "reconcile_staged_row", real)
    r2 = import_workbook(conn, client_for(a=workbook_a(_rows(5))), "A")
    tab = r2.tabs["MASTER ACCOUNTS"]
    assert tab["unchanged"] == 2 and tab["new"] == 3                                                # the 3 never reconciled are new work
    assert conn.execute("select count(*) c from organizations where display_name like '%% Holdings plc'").fetchone()["c"] == 5


def test_the_uploaded_workbook_is_released_before_reconcile(conn):
    cl = client_for(a=workbook_a(_rows(2)))
    released = []
    cl.release = lambda: released.append(True)     # type: ignore[attr-defined]
    import_workbook(conn, cl, "A")
    assert released == [True]
