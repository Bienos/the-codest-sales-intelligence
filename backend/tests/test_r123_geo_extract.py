"""GEO extraction (spec 4.3, 5.3): brand mentions, list structure, rank semantics and recommendation relation, scored against the
annotated gold set in tests/fixtures/geo_gold.yaml. Brands are the real tracker brands (competitor seed + rules/geo_sources.yaml)."""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from ri import competitors as ct
from ri.aisearch import extract as X
from ri.aisearch import registry as R

GOLD = yaml.safe_load((Path(__file__).parent / "fixtures" / "geo_gold.yaml").read_text(encoding="utf-8"))["cases"]
CLASSES = ("explicit", "conditional", "comparison", "negative", "incidental")


@pytest.fixture()
def brands(conn):
    ct.load_seed(conn)
    R.sync_brands(conn)
    conn.commit()
    return R.brands(conn)


def score(brands):
    """Mention precision/recall over (case, brand) pairs; relation macro-F1 and rank accuracy over correctly found brands."""
    key = {str(b["id"]): b["key"] for b in brands}
    tp = fp = fn = 0
    pairs: list[tuple[str, str]] = []
    rank_ok = rank_n = 0
    misses = []
    for c in GOLD:
        ex = X.extract(c["text"], brands, prompt_kind=c["kind"])
        got = {key[bid]: r for bid, r in ex.recommendations.items()}
        want = c["expect"] or {}
        tp += len(set(got) & set(want))
        fp += len(set(got) - set(want))
        fn += len(set(want) - set(got))
        if set(got) != set(want):
            misses.append((c["id"], "mentions", sorted(got), sorted(want)))
        for k in set(got) & set(want):
            pairs.append((want[k]["relation"], got[k]["relation"]))
            rank_n += 1
            rank_ok += got[k]["rank"] == want[k]["rank"]
            if (want[k]["relation"], want[k]["rank"]) != (got[k]["relation"], got[k]["rank"]):
                misses.append((c["id"], k, (got[k]["relation"], got[k]["rank"]), (want[k]["relation"], want[k]["rank"])))
    f1s = []
    for cl in CLASSES:
        t = sum(1 for w, g in pairs if w == cl and g == cl)
        p = sum(1 for _, g in pairs if g == cl)
        r = sum(1 for w, _ in pairs if w == cl)
        if r or p:
            f1s.append(0.0 if not t else 2 * t / (p + r))
    return {"precision": tp / (tp + fp), "recall": tp / (tp + fn), "macro_f1": sum(f1s) / len(f1s), "rank_accuracy": rank_ok / rank_n, "misses": misses}


def test_the_gold_set_meets_the_spec_engineering_targets(brands):
    s = score(brands)
    print({k: v for k, v in s.items() if k != "misses"}, *s["misses"], sep="\n")
    assert s["precision"] >= 0.97 and s["recall"] >= 0.95, s["misses"]
    assert s["macro_f1"] >= 0.85, s["misses"]
    assert s["rank_accuracy"] >= 0.95, s["misses"]


def test_short_names_need_their_capitals_and_overlaps_count_once(brands):
    target = [b for b in brands if b["is_target"]]
    m = X.find_mentions("The Codest (thecodest.co) and The Codest's team", target)
    (only,) = m.values()
    assert len(only["spans"]) == 3 and only["first_offset"] == 0
    sii = [b for b in brands if b["key"] == "sii"]
    assert X.find_mentions("the sii directive", sii) == {} and X.find_mentions("Sii Poland and Sii", sii)


def test_a_numbered_list_keeps_counting_across_unindented_paragraphs_and_restarts_after_a_heading(brands):
    text = "1. **Netguru**\n\nA paragraph.\n\n2. **STX Next**\n\n## Other\n\n1. **EPAM**\n"
    ex = X.extract(text, brands)
    k = {b["key"]: str(b["id"]) for b in brands}
    assert ex.recommendations[k["netguru"]]["rank"] == 1 and ex.recommendations[k["stx-next"]]["rank"] == 2
    assert ex.recommendations[k["epam"]]["rank"] == 1 and ex.detail["ordered_shortlist"] is True


def test_unknown_bold_heads_are_candidates_never_brands(brands):
    ex = X.extract("1. **Acme Engineering** – x\n2. **Netguru** – y\n3. **Pros**: fast\n", brands)
    assert ex.detail["candidates"] == ["Acme Engineering"]
    assert len(ex.recommendations) == 1
