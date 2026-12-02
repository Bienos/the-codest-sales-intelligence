"""Migration 0096 and the extraction budget: an earlier copy of an article is found by an index, also after its text was deleted, and reading a
document no longer keeps the month's model budget locked for everyone else."""
import asyncio
from datetime import timedelta

import psycopg
from test_r1_events import NOW, TEXT, add_doc, env  # noqa: F401  (fixture)

from ri import budget
from ri.events.budgeted import BudgetedExtractor
from ri.events.origin import THRESHOLD, assign_origin, bands, minhash, minhash_similarity, shingles

MIRROR = TEXT + " Read more at Finextra. Our newsletter covers banking technology every week."
OTHER = ("Northwind Insurance opens a tender for claims handling software. The buyer expects a cloud platform with integration to its policy "
         "administration system and a phased migration from 2027.")


def _strip_text(conn, doc):
    """As for a licence-restricted source once its events are read: the text and the excerpt are gone."""
    conn.execute("update source_documents set content_text=null, excerpt=null where id=%s", (doc,))


# ------------------------------------------------------------------ the fingerprint
def test_fingerprint_estimates_how_much_two_texts_share():
    a, b, c = minhash(shingles(TEXT)), minhash(shingles(MIRROR)), minhash(shingles(OTHER))
    assert minhash_similarity(a, a) == 1.0
    assert minhash_similarity(a, b) >= THRESHOLD and set(bands(a)) & set(bands(b))       # a mirror shares a band key, so it is a candidate
    assert minhash_similarity(a, c) < 0.1 and not set(bands(a)) & set(bands(c))
    assert minhash(shingles(TEXT)) == a                                                   # the same every time: stored values stay comparable
    assert minhash(set()) is None and bands(None) is None
    long = " ".join(f"w{i}" for i in range(20000))                                        # sliced, not one 20,000 x 128 table
    assert len(minhash(shingles(long))) == 128


def test_a_copy_is_found_after_the_first_ones_text_was_deleted(conn, env):  # noqa: F811
    first = add_doc(conn, "vendor-temenos-news", "o1", TEXT, "Example Bank selects Temenos", NOW - timedelta(days=3))
    g = assign_origin(conn, first)
    _strip_text(conn, first)
    copy = add_doc(conn, "attention-finextra", "m1", MIRROR, "Temenos wins at Example Bank", NOW - timedelta(days=2))   # another headline
    assert assign_origin(conn, copy, MIRROR) == g
    row = conn.execute("select origin_document_id from source_documents where id=%s", (copy,)).fetchone()
    assert str(row["origin_document_id"]) == str(first)
    unrelated = add_doc(conn, "attention-finextra", "n1", OTHER, "Northwind tender", NOW - timedelta(days=2))
    assert assign_origin(conn, unrelated, OTHER) != g


def test_the_same_title_still_makes_a_copy_and_a_document_without_text_or_title_stands_alone(conn, env):  # noqa: F811
    first = add_doc(conn, "vendor-temenos-news", "o1", TEXT, "Example Bank selects Temenos!", NOW - timedelta(days=3))
    g = assign_origin(conn, first)
    _strip_text(conn, first)
    same = add_doc(conn, "attention-finextra", "m1", OTHER, "example bank SELECTS temenos", NOW - timedelta(days=1))
    assert assign_origin(conn, same, OTHER) == g
    bare = add_doc(conn, "attention-finextra", "b1", "", None, NOW - timedelta(days=1))
    assert assign_origin(conn, bare, "") not in {g, None}


def test_the_candidate_search_reads_only_the_window(conn, env):  # noqa: F811
    """A year of grouped documents (production had 3,177 in Dec 2026): only the four weeks around the new one are read, and no text is."""
    conn.execute("insert into source_documents(source_id, external_id, version_key, canonical_url, title, published_at, change_status, "
                 "independent_origin_group, text_bands) select 'attention-finextra', 'x' || i, 'x' || i, 'https://e.invalid/x' || i, 'Headline ' || i, "
                 "%s - (i %% 365) * interval '1 day', 'new', 'grp:' || i, array(select (random() * 9e18)::bigint from generate_series(1, 32) where i > 0) "
                 "from generate_series(1, 20000) i", (NOW,))
    conn.execute("analyze source_documents")
    doc = add_doc(conn, "vendor-temenos-news", "o1", TEXT, "Headline 1", NOW)
    plan = "\n".join(r["QUERY PLAN"] for r in conn.execute(
        "explain select d.id from source_documents d where d.independent_origin_group is not null "
        "and coalesce(d.published_at, d.fetched_at) between %s and %s "
        "and ((d.title is not null and btrim(regexp_replace(lower(coalesce(d.title, '')), '[^a-z0-9]+', ' ', 'g')) = %s) "
        "or d.text_bands && %s::bigint[])", (NOW - timedelta(days=14), NOW + timedelta(days=14), "headline 1", bands(minhash(shingles(TEXT))))))
    assert "source_documents_grouped_at_idx" in plan, plan
    assert assign_origin(conn, doc, TEXT) == "grp:1"                                    # the same title, a year's worth of others ignored


# ------------------------------------------------------------------ the budget row is not held through the model call
class _Inner:
    version, max_tokens_budget, last_usage_tokens = "fake/1", 100, 500

    def __init__(self, url):
        self.url, self.other_waited = url, None

    async def extract(self, *, title, text, published_at):
        # another worker reserving from the same month's budget while this document is being read
        with psycopg.connect(self.url, autocommit=True) as other:
            other.execute("set lock_timeout = '2s'")
            try:
                other.execute("update provider_budgets set reserved = reserved + 1 where provider='anthropic' and kind='monthly'")
                self.other_waited = False
            except psycopg.errors.LockNotAvailable:
                self.other_waited = True
        return {"events": []}


def test_reading_a_document_does_not_keep_the_budget_row_locked(conn, db_url):
    period = BudgetedExtractor.period()
    budget.set_cap(conn, "anthropic", "monthly", period, 1_000_000, "tokens")
    conn.commit()
    conn.execute("select 1")                                      # the document's transaction is open, as in ingest.process._read_one
    inner = _Inner(db_url)
    asyncio.run(BudgetedExtractor(inner, conn, ledger_url=db_url).extract(title="t", text="x" * 300, published_at=None))
    assert inner.other_waited is False
    conn.rollback()                                               # the document failed after the call: the spend still counts
    row = conn.execute("select reserved, spent from provider_budgets where provider='anthropic' and kind='monthly' and period=%s", (period,)).fetchone()
    assert float(row["spent"]) == 500 and float(row["reserved"]) == 1
    assert conn.execute("select count(*) n from budget_ledger where entry in ('reserve','settle')").fetchone()["n"] == 2

    inner = _Inner(db_url)                                        # without a ledger connection (tests, one-off scripts): as before
    asyncio.run(BudgetedExtractor(inner, conn).extract(title="t", text="x" * 300, published_at=None))
    assert inner.other_waited is True
    conn.rollback()
