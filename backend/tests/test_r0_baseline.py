import pytest
import psycopg

from ri.signals.baseline import import_baseline, import_extensions, load_extensions, load_rows, BaselineError, BASELINE_CSV, EXTENSION_ORDINAL
from ri.migrate import migrate


def test_csv_loads_64_rows_unchanged():
    rows, sha = load_rows()
    assert len(rows) == 64
    assert sha.startswith("c2ffda8e")
    fam = {r["ID"].split("-")[0] for r in rows}
    assert fam == {"REL", "SRC", "CAP", "PRG", "COM", "MAN", "REG", "NEG"}


def test_tampered_baseline_rejected(tmp_path):
    p = tmp_path / "x.csv"
    p.write_bytes(BASELINE_CSV.read_bytes() + b"\n")
    with pytest.raises(BaselineError):
        load_rows(p)


def test_import_idempotent_and_immutable(conn):
    assert import_baseline(conn) == 64
    assert import_baseline(conn) == 0
    assert conn.execute("select count(*) c from legacy_signals").fetchone()["c"] == 64
    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute("update legacy_signals set signal='x' where id='REL-01'")


def test_audit_is_append_only(conn):
    conn.execute("insert into audit_events(actor,operation,record_type) values ('t','x','y')")
    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute("delete from audit_events")


def test_migrations_idempotent_and_checksummed(db_url):
    assert migrate(db_url) == []


def test_extension_rules_sit_next_to_the_untouched_baseline(conn, tmp_path):
    """Rules the original tracker did not have (rules/signal_extensions.csv) go into the same table, after the 64, marked as extensions;
    the original file and rows are never touched, an extension may not reuse an original ID, and a stored extension is immutable."""
    rows, _ = load_extensions()
    assert [r["ID"] for r in rows] == ["SRC-07", "SRC-08", "SRC-09", "SRC-10"]
    assert import_baseline(conn) == 64 and import_extensions(conn) == 4 and import_extensions(conn) == 0
    ext = conn.execute("select id, ordinal, source_sha256 from legacy_signals where ordinal > %s order by ordinal", (EXTENSION_ORDINAL,)).fetchall()
    assert [r["id"] for r in ext] == ["SRC-07", "SRC-08", "SRC-09", "SRC-10"] and all(r["source_sha256"].startswith("extension:") for r in ext)
    assert conn.execute("select count(*) c from legacy_signals where source_sha256 not like 'extension:%%'").fetchone()["c"] == 64
    clash = tmp_path / "ext.csv"
    clash.write_text(open(BASELINE_CSV, encoding="utf-8-sig").read().splitlines()[0] + "\nSRC-01,x,y,1,1,,,,,,\n", encoding="utf-8")
    with pytest.raises(BaselineError, match="reuse original IDs"):
        load_extensions(clash)
    changed = tmp_path / "ext2.csv"
    from ri.signals.baseline import EXTENSIONS_CSV
    changed.write_text(EXTENSIONS_CSV.read_text(encoding="utf-8").replace("it already buys outsourced engineering", "it buys"), encoding="utf-8")
    with pytest.raises(BaselineError, match="new ID"):
        import_extensions(conn, changed)
