from __future__ import annotations

import os
import uuid

import pytest

from ri.db import connect
from ri.migrate import migrate

BASE_URL = os.environ.get("TEST_DATABASE_URL", "postgresql://postgres@localhost:54329/postgres")


def _ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _literal(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _admin(url: str):
    import psycopg
    return psycopg.connect(url, autocommit=True)


@pytest.fixture(autouse=True)
def _no_page_cache(monkeypatch):
    """Tests write to the database directly and read the page right after, so the page cache is off (nothing is kept) unless a test
    switches it on itself (tests/test_r97_page_cache.py)."""
    from ri import page_cache
    monkeypatch.setattr(page_cache, "cache", page_cache.PageCache(ttl=0, stale=0))


@pytest.fixture(scope="session")
def db_url():
    """One throw-away database per test session, fully migrated."""
    try:
        admin = _admin(BASE_URL)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"PostgreSQL unavailable: {exc}")
    name = f"ri_test_{uuid.uuid4().hex[:10]}"
    admin.execute(f'CREATE DATABASE "{name}"')
    base, _, _ = BASE_URL.rpartition("/")
    url = f"{base}/{name}"
    migrate(url)
    yield url
    admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
    admin.close()


@pytest.fixture()
def conn(db_url):
    """Importers commit by design, so isolation = truncate all data tables after each test."""
    c = connect(db_url)
    try:
        yield c
    finally:
        c.rollback()
        names = [r["tablename"] for r in c.execute(
            "select tablename from pg_tables where schemaname='public' and tablename not in ('schema_migrations','legacy_signals')")]
        # Truncating all ~175 tables costs about a second even when they are empty, which made the suite take ~20 minutes in CI.
        # Only the tables this test left rows in need it; finding them is one query of a few milliseconds.
        tables = []
        if names:
            probe = " union all ".join(
                f"select {_literal(t)} as t where exists (select 1 from {_ident(t)})" for t in names)
            tables = [r["t"] for r in c.execute(probe)]
        if tables:
            c.execute("TRUNCATE " + ", ".join(f'"{t}"' for t in tables) + " RESTART IDENTITY CASCADE")
            c.commit()
        c.close()
