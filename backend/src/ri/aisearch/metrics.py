"""GEO metrics (spec 5; GEO-010, GEO-017). Computed from answer-level rows, never from model arithmetic.

Grain: one valid answer x one tracked brand. A person's review (newest per answer and brand) overrides the extractor for that pair; the
extractor's own rows stay untouched, so ``reviewed`` counts are reported beside every rate.

Uncertainty: answers to the same prompt are correlated (same wording, repetitions, providers), so headline rates are ratios of sums with a
prompt-cluster bootstrap interval (``stats.cluster_bootstrap``); Commercial AI Visibility uses ``stats.cav`` (topic-cluster weights,
providers weighted equally). A rate is suppressed when fewer than ``MIN_CLUSTERS`` prompts carry it or answer coverage is below
``MIN_COVERAGE``: the number is still returned, flagged, so the page can show it greyed with the reason rather than as a finding.

Metric dictionary (``METRICS``) is the single source for names, definitions and denominators, served to the UI as-is.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from ..db import Conn, jb, q1, qa
from . import extract as X
from . import stats as S
from . import urls as U

METRIC_VERSION = "metrics-1"
MIN_CLUSTERS = 15
MIN_COVERAGE = 0.9
DRIFT_PP = 0.05
RANKED = ("explicit", "conditional")

METRICS: dict[str, dict[str, str]] = {
    "valid_answer_rate": {"label": "Valid answer rate", "unit": "rate",
                          "definition": "Runs that returned a usable, complete answer / runs attempted (excludes canceled and budget-blocked runs)."},
    "visibility": {"label": "Visibility", "unit": "rate", "definition": "Valid answers that name the brand / valid answers."},
    "recommendation_rate": {"label": "Recommendation rate", "unit": "rate",
                            "definition": "Valid answers that recommend the brand (explicitly or conditionally) / valid answers."},
    "top3_rate": {"label": "Top-3 rate", "unit": "rate", "definition": "Valid answers ranking the brand 1-3 in an ordered list / valid answers."},
    "first_rate": {"label": "First-position rate", "unit": "rate", "definition": "Valid answers ranking the brand first / valid answers."},
    "mean_rank": {"label": "Mean rank when ranked", "unit": "rank",
                  "definition": "Average position in ordered lists, over answers that rank the brand (conditional on being ranked; lower is better)."},
    "share_of_voice": {"label": "Share of voice", "unit": "rate",
                       "definition": "The brand's mentions / mentions of all brands in the frozen peer cohort, over valid answers."},
    "shortlist_share": {"label": "Shortlist share", "unit": "rate",
                        "definition": "The brand's recommendations / recommendations of all cohort brands."},
    "owned_citation_rate": {"label": "Owned citation exposure", "unit": "rate",
                            "definition": "Valid answers that used search and cite at least one of the brand's own pages / valid answers that used search."},
    "independent_evidence_rate": {"label": "Independent evidence exposure", "unit": "rate",
                                  "definition": "Answers naming the brand that cite at least one independent third-party source / answers naming the brand."},
    "citation_concentration": {"label": "Citation concentration (HHI)", "unit": "index",
                               "definition": "Sum of squared shares of cited domains (1 = every citation from one site)."},
    "search_activation": {"label": "Search activation", "unit": "rate",
                          "definition": "Valid answers where the system searched the web / valid answers in natural-search mode."},
    "stability": {"label": "Recommendation stability", "unit": "index",
                  "definition": "Mean Jaccard similarity of the recommended-brand sets across repetitions of the same prompt and provider."},
    "cav": {"label": "Commercial AI Visibility", "unit": "score",
            "definition": "100 x weighted mean over topic clusters of the brand's recommendation rate; each provider weighs the same within a cluster."},
}


# ---------------------------------------------------------------------------------------------------------------------------- rows
def answer_rows(conn: Conn, batch_ids: Iterable[str], *, extractor_version: str = X.VERSION) -> dict[str, Any]:
    """Answer-level rows for the batches: {answers: [...], runs: {batch: attempted}, brands: {id: row}}."""
    ids = [str(b) for b in batch_ids]
    answers = qa(conn, """
        SELECT a.id, a.valid, a.search_used, r.batch_id, r.repetition, p.code AS prompt, p.kind, v.id AS prompt_version_id, v.cluster, v.market,
               v.language, v.sector, v.service, v.stage, c.provider, c.mode, a.observed_at
          FROM geo_answers a JOIN geo_runs r ON r.id=a.run_id JOIN geo_prompt_versions v ON v.id=r.prompt_version_id
          JOIN geo_prompts p ON p.id=v.prompt_id JOIN geo_provider_configs c ON c.id=r.provider_config_id
         WHERE r.batch_id = ANY(%s::uuid[])""", (ids,))
    attempted = {str(r["batch_id"]): int(r["n"]) for r in qa(conn, "SELECT batch_id, count(*) n FROM geo_runs WHERE batch_id = ANY(%s::uuid[]) "
                                                                  "AND status NOT IN ('canceled','blocked_budget','queued') GROUP BY 1", (ids,))}
    aids = [str(a["id"]) for a in answers]
    recs: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for r in qa(conn, "SELECT answer_id, brand_id, relation, rank FROM geo_recommendations WHERE answer_id = ANY(%s::uuid[]) AND extractor_version=%s",
                (aids, extractor_version)):
        recs[str(r["answer_id"])][str(r["brand_id"])] = {"relation": r["relation"], "rank": r["rank"], "reviewed": False}
    for r in qa(conn, "SELECT DISTINCT ON (answer_id, brand_id) answer_id, brand_id, mentioned, relation, rank FROM geo_reviews "
                      "WHERE answer_id = ANY(%s::uuid[]) ORDER BY answer_id, brand_id, created_at DESC", (aids,)):
        a, b = str(r["answer_id"]), str(r["brand_id"])
        if r["mentioned"]:
            recs[a][b] = {"relation": r["relation"] or "incidental", "rank": r["rank"], "reviewed": True}
        else:
            recs[a].pop(b, None)
            recs[a].setdefault("_reviewed_absent", {}).update({b: True})  # type: ignore[union-attr]
    cites: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in qa(conn, "SELECT x.answer_id, s.registrable_domain, s.source_type, s.owner_brand_id FROM geo_answer_sources x JOIN geo_sources s ON s.id=x.source_id "
                      "WHERE x.answer_id = ANY(%s::uuid[]) AND x.relation='cited'", (aids,)):
        cites[str(r["answer_id"])].append({"domain": r["registrable_domain"], "type": r["source_type"],
                                           "owner": str(r["owner_brand_id"]) if r["owner_brand_id"] else None})
    out = []
    for a in answers:
        aid = str(a["id"])
        br = {k: v for k, v in recs.get(aid, {}).items() if k != "_reviewed_absent"}
        out.append({**a, "id": aid, "batch_id": str(a["batch_id"]), "brands": br, "reviewed": bool(recs.get(aid, {}).get("_reviewed_absent"))
                    or any(v["reviewed"] for v in br.values()), "cited": cites.get(aid, [])})
    return {"answers": out, "attempted": attempted}


def _cluster_rate(valid: list[dict[str, Any]], hit: Any, base: Any = None) -> dict[str, Any]:
    """Ratio of sums per prompt cluster: numerator = answers where hit(a), denominator = answers where base(a) (default all)."""
    cl: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for a in valid:
        if base is not None and not base(a):
            continue
        c = cl[a["prompt"]]
        c[1] += 1
        c[0] += 1 if hit(a) else 0
    res = S.cluster_bootstrap([tuple(v) for v in cl.values()])  # type: ignore[misc]
    res.update(numerator=sum(v[0] for v in cl.values()), denominator=sum(v[1] for v in cl.values()))
    return res


def _share(valid: list[dict[str, Any]], brand: str, cohort: set[str], relations: tuple[str, ...] | None) -> dict[str, Any]:
    cl: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for a in valid:
        inside = [b for b, r in a["brands"].items() if b in cohort and (relations is None or r["relation"] in relations)]
        c = cl[a["prompt"]]
        c[1] += len(inside)
        c[0] += 1 if brand in inside else 0
    res = S.cluster_bootstrap([tuple(v) for v in cl.values() if v[1] > 0])  # type: ignore[misc]
    res.update(numerator=sum(v[0] for v in cl.values()), denominator=sum(v[1] for v in cl.values()))
    return res


def _flag(res: dict[str, Any], coverage: float | None) -> str | None:
    if res.get("value") is None:
        return "no data"
    if (res.get("clusters") or 0) < MIN_CLUSTERS:
        return f"fewer than {MIN_CLUSTERS} prompts"
    if coverage is not None and coverage < MIN_COVERAGE:
        return f"answer coverage below {int(MIN_COVERAGE * 100)}%"
    return None


def brand_metrics(valid: list[dict[str, Any]], brand: str, cohort: set[str], *, owned_brand: bool, coverage: float | None,
                  cluster_weights: dict[str, float] | None = None) -> dict[str, dict[str, Any]]:
    """Every per-brand metric for one set of valid answers."""
    def rel(a: dict[str, Any]) -> dict[str, Any] | None:
        return a["brands"].get(brand)

    m: dict[str, dict[str, Any]] = {
        "visibility": _cluster_rate(valid, lambda a: rel(a) is not None),
        "recommendation_rate": _cluster_rate(valid, lambda a: (rel(a) or {}).get("relation") in X.RECOMMENDED),
        "top3_rate": _cluster_rate(valid, lambda a: (rel(a) or {}).get("relation") in RANKED and ((rel(a) or {}).get("rank") or 99) <= 3),
        "first_rate": _cluster_rate(valid, lambda a: (rel(a) or {}).get("relation") in RANKED and (rel(a) or {}).get("rank") == 1),
        "share_of_voice": _share(valid, brand, cohort, None),
        "shortlist_share": _share(valid, brand, cohort, X.RECOMMENDED),
        "independent_evidence_rate": _cluster_rate(valid, lambda a: any(c["type"] in U.INDEPENDENT for c in a["cited"]), lambda a: rel(a) is not None),
    }
    ranks = [(a["prompt"], r["rank"]) for a in valid if (r := rel(a)) and r.get("rank") and r["relation"] in RANKED]
    if ranks:
        by: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
        for p, rk in ranks:
            by[p][0] += rk
            by[p][1] += 1
        mr = S.cluster_bootstrap([tuple(v) for v in by.values()])  # type: ignore[misc]
        mr.update(numerator=sum(v[0] for v in by.values()), denominator=len(ranks))
    else:
        mr = {"value": None, "ci_low": None, "ci_high": None, "clusters": 0, "numerator": 0, "denominator": 0, "method": "cluster_bootstrap"}
    m["mean_rank"] = mr
    if owned_brand:
        m["owned_citation_rate"] = _cluster_rate(valid, lambda a: any(c["type"] == "owned" for c in a["cited"]), lambda a: bool(a["search_used"]))
    else:
        m["owned_citation_rate"] = _cluster_rate(valid, lambda a: any(c["owner"] == brand for c in a["cited"]), lambda a: bool(a["search_used"]))
    if cluster_weights:
        cells: dict[tuple[str, str], dict[str, Any]] = {}
        for a in valid:
            k = (a["prompt"], a["provider"])
            c = cells.setdefault(k, {"prompt": a["prompt"], "cluster": a["cluster"], "provider": a["provider"], "num": 0, "den": 0})
            c["den"] += 1
            c["num"] += 1 if (rel(a) or {}).get("relation") in X.RECOMMENDED else 0
        cav = S.cav(list(cells.values()), cluster_weights)
        cav["clusters"] = cav.get("prompts", 0)
        m["cav"] = cav
    for k, v in m.items():
        cov = coverage if k != "cav" else (v.get("weight_coverage") if v.get("value") is not None else None)
        v["suppressed"] = _flag(v, coverage if k != "cav" else min(coverage or 1.0, cov or 0.0))
    return m


def global_metrics(valid: list[dict[str, Any]], attempted: int) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    out["valid_answer_rate"] = {"value": len(valid) / attempted if attempted else None, "numerator": len(valid), "denominator": attempted,
                                "ci_low": None, "ci_high": None, "clusters": len({a["prompt"] for a in valid}), "method": "wilson"}
    lo, hi = S.wilson(len(valid), attempted) if attempted else (None, None)
    out["valid_answer_rate"].update(ci_low=lo, ci_high=hi, suppressed=None if attempted else "no data")
    grounded_mode = [a for a in valid if a["mode"] != "model_only"]
    sa = _cluster_rate(grounded_mode, lambda a: bool(a["search_used"]))
    sa["suppressed"] = None if sa.get("value") is not None else "no data"
    out["search_activation"] = sa
    doms: dict[str, int] = defaultdict(int)
    for a in valid:
        for c in a["cited"]:
            doms[c["domain"]] += 1
    h = S.hhi(list(doms.values()))
    out["citation_concentration"] = {"value": h, "numerator": None, "denominator": sum(doms.values()), "ci_low": None, "ci_high": None,
                                     "clusters": len(doms), "method": "hhi", "suppressed": None if h is not None else "no citations"}
    return out


def stability(valid: list[dict[str, Any]]) -> dict[str, Any]:
    sets: dict[tuple[str, str, str], list[set[str]]] = defaultdict(list)
    for a in valid:
        sets[(a["batch_id"], a["prompt"], a["provider"])].append({b for b, r in a["brands"].items() if r["relation"] in X.RECOMMENDED})
    vals = [j for s in sets.values() if (j := S.jaccard_stability(s)) is not None]
    return {"value": sum(vals) / len(vals) if vals else None, "numerator": None, "denominator": len(vals), "ci_low": None, "ci_high": None,
            "clusters": len(vals), "method": "mean_jaccard", "suppressed": None if vals else "needs repetitions"}


# ---------------------------------------------------------------------------------------------------------------------------- views
def context(conn: Conn, batch_id: str) -> dict[str, Any]:
    b = q1(conn, "SELECT b.*, pn.key AS panel_key, pn.version AS panel_version, pn.kind AS panel_kind FROM geo_batches b "
                 "JOIN geo_panels pn ON pn.id=b.panel_id WHERE b.id=%s", (batch_id,))
    if not b:
        return {}
    weights: dict[str, float] = defaultdict(float)
    for r in qa(conn, "SELECT stratum, weight FROM geo_panel_members WHERE panel_id=%s", (b["panel_id"],)):
        weights[r["stratum"] or "unclustered"] += float(r["weight"])
    cohort = qa(conn, "SELECT b.id FROM geo_peer_cohorts c JOIN geo_brands b ON b.key = ANY(c.brand_keys) WHERE c.id=%s", (b["cohort_id"],)) \
        if b["cohort_id"] else []
    target = q1(conn, "SELECT id, key, name FROM geo_brands WHERE is_target")
    return {"batch": b, "weights": dict(weights), "cohort": {str(x["id"]) for x in cohort},
            "target": {**target, "id": str(target["id"])} if target else None}


def compute(conn: Conn, batch_id: str, *, provider: str | None = None, segment: dict[str, str] | None = None,
            brands: list[str] | None = None) -> dict[str, Any]:
    """Live metrics for one batch (reviews applied). ``segment`` filters by prompt dimensions (market, language, cluster, sector, service, stage)."""
    ctx = context(conn, batch_id)
    if not ctx:
        return {}
    data = answer_rows(conn, [batch_id])
    rows = data["answers"]
    attempted = data["attempted"].get(str(batch_id), 0)
    if provider:
        rows = [a for a in rows if a["provider"] == provider]
        attempted = int(q1(conn, "SELECT count(*) n FROM geo_runs r JOIN geo_provider_configs c ON c.id=r.provider_config_id WHERE r.batch_id=%s "
                                 "AND c.provider=%s AND r.status NOT IN ('canceled','blocked_budget','queued')", (batch_id, provider))["n"])
    for k, v in (segment or {}).items():
        if v:
            rows = [a for a in rows if str(a.get(k)) == v]
    seg_planned = len(rows) if segment and any(segment.values()) else attempted
    valid = [a for a in rows if a["valid"]]
    coverage = len(valid) / seg_planned if seg_planned else None
    tid = ctx["target"]["id"] if ctx["target"] else None
    weights = ctx["weights"] if ctx["batch"]["panel_kind"] == "benchmark" and not (segment and any(segment.values())) else None
    targets = brands or ([tid] if tid else [])
    out = {"batch_id": str(batch_id), "metric_version": METRIC_VERSION, "extractor_version": X.VERSION, "answers": len(rows), "valid": len(valid),
           "attempted": seg_planned, "coverage": coverage, "reviewed": sum(1 for a in valid if a["reviewed"]), "synthetic": ctx["batch"]["synthetic"],
           "global": global_metrics(valid, seg_planned), "stability": stability(valid), "brands": {}}
    for b in targets:
        out["brands"][b] = brand_metrics(valid, b, ctx["cohort"] | {b}, owned_brand=b == tid, coverage=coverage, cluster_weights=weights)
    return out


def leaderboard(conn: Conn, batch_id: str, *, provider: str | None = None) -> list[dict[str, Any]]:
    """Cohort brands ranked by recommendation rate (cluster intervals), for the competitor page."""
    ctx = context(conn, batch_id)
    if not ctx:
        return []
    rows = answer_rows(conn, [batch_id])["answers"]
    if provider:
        rows = [a for a in rows if a["provider"] == provider]
    valid = [a for a in rows if a["valid"]]
    names = {str(r["id"]): r for r in qa(conn, "SELECT id, key, name, is_target FROM geo_brands")}
    out = []
    cohort = ctx["cohort"] | ({ctx["target"]["id"]} if ctx["target"] else set())
    for b in cohort:
        if b not in names:
            continue
        vis = _cluster_rate(valid, lambda a, b=b: b in a["brands"])
        rec = _cluster_rate(valid, lambda a, b=b: (a["brands"].get(b) or {}).get("relation") in X.RECOMMENDED)
        sov = _share(valid, b, cohort, None)
        out.append({"brand_id": b, "key": names[b]["key"], "name": names[b]["name"], "is_target": names[b]["is_target"], "visibility": vis,
                    "recommendation_rate": rec, "share_of_voice": sov, "suppressed": _flag(rec, None)})
    out.sort(key=lambda r: (-(r["recommendation_rate"]["value"] or 0), -(r["visibility"]["value"] or 0), r["name"]))
    return out


def co_occurrence(conn: Conn, batch_id: str) -> list[dict[str, Any]]:
    """How often each brand appears in the same valid answer as the target (who the systems put next to us)."""
    ctx = context(conn, batch_id)
    if not ctx or not ctx["target"]:
        return []
    tid = ctx["target"]["id"]
    valid = [a for a in answer_rows(conn, [batch_id])["answers"] if a["valid"]]
    with_t = [a for a in valid if tid in a["brands"]]
    counts: dict[str, int] = defaultdict(int)
    for a in with_t:
        for b in a["brands"]:
            if b != tid:
                counts[b] += 1
    names = {str(r["id"]): r for r in qa(conn, "SELECT id, key, name FROM geo_brands")}
    return [{"brand_id": b, "key": names[b]["key"], "name": names[b]["name"], "answers": n, "share": n / len(with_t)}
            for b, n in sorted(counts.items(), key=lambda x: -x[1]) if b in names]


def candidates(conn: Conn, batch_id: str | None = None, *, limit: int = 50) -> list[dict[str, Any]]:
    """Unknown names that answers present as list heads (spec 7.1: discovered competitors, for a person to accept or ignore)."""
    where, args = ("WHERE r.batch_id=%s", (batch_id,)) if batch_id else ("", ())
    rows = qa(conn, "SELECT e.detail->'candidates' AS c, p.code FROM geo_extractions e JOIN geo_answers a ON a.id=e.answer_id JOIN geo_runs r ON r.id=a.run_id "
                    "JOIN geo_prompt_versions v ON v.id=r.prompt_version_id JOIN geo_prompts p ON p.id=v.prompt_id "
                    f"{where} {'AND' if where else 'WHERE'} e.extractor_version=%s", (*args, X.VERSION))
    seen: dict[str, dict[str, Any]] = {}
    for r in rows:
        for name in r["c"] or []:
            k = name.strip().lower()
            d = seen.setdefault(k, {"name": name.strip(), "answers": 0, "prompts": set()})
            d["answers"] += 1
            d["prompts"].add(r["code"])
    out = [{"name": d["name"], "answers": d["answers"], "prompts": len(d["prompts"])} for d in seen.values()]
    out.sort(key=lambda d: (-d["prompts"], -d["answers"], d["name"]))
    return out[:limit]


def sources(conn: Conn, batch_id: str, *, limit: int = 100) -> dict[str, Any]:
    """Cited domains for a batch: counts, type, owner, and whether answers citing them name the target (citation intelligence)."""
    ctx = context(conn, batch_id)
    tid = ctx["target"]["id"] if ctx and ctx["target"] else None
    rows = qa(conn, """
        SELECT s.registrable_domain AS domain, s.source_type, b.key AS owner, b.name AS owner_name, count(DISTINCT x.answer_id) answers,
               count(DISTINCT v.prompt_id) prompts, count(DISTINCT c.provider) providers, count(*) citations,
               count(DISTINCT x.answer_id) FILTER (WHERE EXISTS (SELECT 1 FROM geo_mentions m WHERE m.answer_id=x.answer_id AND m.brand_id=%s
                     AND m.extractor_version=%s)) AS with_target,
               min(s.precision) AS precision, (array_agg(s.canonical_url ORDER BY s.canonical_url))[1:5] AS sample_urls
          FROM geo_answer_sources x JOIN geo_sources s ON s.id=x.source_id LEFT JOIN geo_brands b ON b.id=s.owner_brand_id
          JOIN geo_answers a ON a.id=x.answer_id JOIN geo_runs r ON r.id=a.run_id JOIN geo_prompt_versions v ON v.id=r.prompt_version_id
          JOIN geo_provider_configs c ON c.id=r.provider_config_id
         WHERE r.batch_id=%s AND x.relation='cited' AND a.valid
         GROUP BY 1,2,3,4 ORDER BY answers DESC, domain LIMIT %s""", (tid, X.VERSION, batch_id, limit))
    by_type: dict[str, int] = defaultdict(int)
    for r in rows:
        by_type[r["source_type"]] += int(r["citations"])
    return {"domains": rows, "by_type": dict(by_type)}


# ---------------------------------------------------------------------------------------------------------------------------- snapshot & drift
def snapshot(conn: Conn, batch_id: str) -> int:
    """Freeze the batch's headline metrics (overall and per provider) under the current metric and extractor versions. Idempotent."""
    ctx = context(conn, batch_id)
    if not ctx:
        return 0
    provs = [r["provider"] for r in qa(conn, "SELECT DISTINCT c.provider FROM geo_runs r JOIN geo_provider_configs c ON c.id=r.provider_config_id WHERE r.batch_id=%s",
                                         (batch_id,))]
    n = 0
    for prov in [None, *provs]:
        res = compute(conn, batch_id, provider=prov)
        if not res:
            continue
        cells = [("*", k, v) for k, v in res["global"].items()] + [("*", "stability", res["stability"])]
        cells += [(b, k, v) for b, ms in res["brands"].items() for k, v in ms.items()]
        for brand, metric, v in cells:
            stratum = {"provider": prov or "all", "brand": brand}
            r = conn.execute(
                "INSERT INTO geo_metric_snapshots(batch_id, metric, metric_version, extractor_version, stratum, numerator, denominator, value, ci_low, "
                "ci_high, ci_method, n_answers, n_clusters, coverage, suppressed) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT (batch_id, metric, metric_version, extractor_version, stratum) DO NOTHING",
                (batch_id, metric, METRIC_VERSION, X.VERSION, jb(stratum), v.get("numerator"), v.get("denominator"), v.get("value"), v.get("ci_low"),
                 v.get("ci_high"), v.get("method"), res["valid"], v.get("clusters") or 0, res["coverage"], v.get("suppressed")))
            n += r.rowcount
    return n


def drift(conn: Conn, before: str, after: str, *, brand: str | None = None, metric: str = "recommendation_rate") -> dict[str, Any]:
    """Change between two batches over the prompts both asked (paired by prompt), overall and per provider, with Benjamini-Hochberg
    across the per-provider tests. A change is reported as material only when the interval excludes 0 and it is at least 5 points."""
    if str(before) == str(after):
        raise ValueError("choose two different batches")
    if metric not in ("recommendation_rate", "visibility", "top3_rate"):
        raise ValueError("drift is available for recommendation_rate, visibility and top3_rate")
    tgt = brand or (lambda t: str(t["id"]) if t else None)(q1(conn, "SELECT id FROM geo_brands WHERE is_target"))
    data = answer_rows(conn, [before, after])["answers"]

    def hit(a: dict[str, Any]) -> bool:
        r = a["brands"].get(tgt)
        if metric == "visibility":
            return r is not None
        if metric == "top3_rate":
            return bool(r) and r["relation"] in RANKED and (r.get("rank") or 99) <= 3
        return bool(r) and r["relation"] in X.RECOMMENDED

    def pairs(prov: str | None) -> list[tuple[float, float, float, float]]:
        cell: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0, 0.0])
        for a in data:
            if not a["valid"] or (prov and a["provider"] != prov):
                continue
            off = 0 if a["batch_id"] == str(before) else 2
            cell[a["prompt"]][off + 1] += 1
            cell[a["prompt"]][off] += 1 if hit(a) else 0
        return [tuple(v) for v in cell.values()]  # type: ignore[misc]

    provs = sorted({a["provider"] for a in data})
    tests = [{"provider": "all", **S.paired_bootstrap(pairs(None))}] + [{"provider": p, **S.paired_bootstrap(pairs(p))} for p in provs]
    keep = S.benjamini_hochberg([t["p_value"] if t["provider"] != "all" else None for t in tests])
    for t, k in zip(tests, keep, strict=True):
        excl = t["ci_low"] is not None and (t["ci_low"] > 0 or t["ci_high"] < 0)
        t["significant"] = bool(excl and (k or t["provider"] == "all"))
        t["material"] = bool(t["significant"] and t["diff"] is not None and abs(t["diff"]) >= DRIFT_PP)
        t["suppressed"] = None if (t["clusters"] or 0) >= MIN_CLUSTERS else f"fewer than {MIN_CLUSTERS} shared prompts"
    return {"before": str(before), "after": str(after), "brand_id": tgt, "metric": metric, "tests": tests, "threshold_pp": DRIFT_PP}


__all__ = ["METRICS", "METRIC_VERSION", "answer_rows", "compute", "leaderboard", "co_occurrence", "candidates", "sources", "snapshot", "drift"]
