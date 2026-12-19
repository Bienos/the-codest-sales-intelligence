"""Competitor news asks each firm about one kind of news at a time and rotates through six, so over six checks every kind is covered while the
number of searches (and what they cost) stays what it was. Firms are the seed's; nothing leaves the machine."""
from datetime import datetime, timedelta, timezone

from ri import competitor_watch as cw
from ri import competitors as ct

NOW = datetime(2026, 12, 19, 6, tzinfo=timezone.utc)


def _due_again(conn, days=8):
    conn.execute("UPDATE competitor_watch SET last_run_at = last_run_at - make_interval(days => %s), last_success_at = last_success_at - make_interval(days => %s) WHERE check_name='news'", (days, days))


def test_each_check_asks_the_next_kind_of_news_and_polish_firms_are_also_asked_in_polish(conn):
    ct.load_seed(conn)
    comps = [c for c in cw.tracked(conn, lean=True) if c.get("tier") in (1, 2)]
    asked: list[tuple[str, str]] = []

    def search(purpose, body):
        asked.append((purpose.removeprefix("competitor_news:"), body["query"]))
        return []
    first = cw.news(conn, comps, search, NOW)
    per_run = first["news_searches"]
    assert 0 < per_run <= cw.SEARCHES_PER_RUN and len(asked) == per_run                                           # one search per firm, same cap as before
    firms = {k for k, _ in asked}
    q1 = dict(asked)
    asked.clear()
    _due_again(conn)
    cw.news(conn, comps, search, NOW + timedelta(days=8))
    q2 = {k: q for k, q in asked if k in firms}
    assert q2 and all(q1[k] != q2[k] for k in q2)                                                                  # the next kind of news for the same firm
    assert all(q.startswith('"') and '" ' in q for q in q1.values())                                               # the firm is named exactly


def test_the_polish_wording_is_only_for_firms_from_poland_and_six_checks_cover_every_family(conn):
    pl = {"name": "Example Soft", "origin": "PL", "key": "x"}
    uk = {"name": "Example Ltd", "origin": "EU", "key": "y"}
    seen = [cw.news_query(pl, n) for n in range(12)]
    assert [f for _, f in seen] == [0, 1, 2, 3, 4, 5] * 2                                                          # six families, then round again
    assert all("OR" in q for q, _ in seen) and any("umowa" in q for q, _ in seen[:1]) and not any("umowa" in cw.news_query(uk, n)[0] for n in range(6))
    assert cw.news_query(pl, 5)[0] == '"Example Soft" layoffs OR redundancies OR restructuring OR insolvency OR investigation OR zwolnienia OR restrukturyzacja OR upadłość OR postępowanie'


def test_a_failed_search_does_not_use_up_its_kind_of_news(conn):
    ct.load_seed(conn)
    comps = [c for c in cw.tracked(conn, lean=True) if c.get("tier") == 1][:2]
    queries: list[str] = []

    def ok(purpose, body):
        queries.append(body["query"])
        return []

    def broken(purpose, body):
        raise RuntimeError("this firm's search failed")
    cw.news(conn, comps, ok, NOW)
    first = list(queries)
    queries.clear()
    _due_again(conn)
    cw.news(conn, comps, broken, NOW + timedelta(days=8))                                                          # the second kind fails for each firm
    _due_again(conn, 8)
    conn.execute("UPDATE competitor_watch SET next_retry_at = NULL WHERE check_name='news'")
    cw.news(conn, comps, ok, NOW + timedelta(days=16))
    assert len(queries) == len(first) and all(a != b for a, b in zip(first, queries, strict=True))                              # asked the second kind then, not skipped to the third
    assert not any("acquisition" in q or "przejęcie" in q for q in queries)
