"""Statistics for GEO metrics (spec 5.1-5.2; GEO-010, GEO-017). Pure functions, deterministic for a given seed. No model arithmetic.

* ``wilson``: interval for a simple binary rate of independent observations. Repeated answers to the same prompt are NOT independent, so
  headline rates use ``cluster_bootstrap`` instead and Wilson is shown only for per-prompt / descriptive cells.
* ``cluster_bootstrap``: resamples prompt clusters (a prompt with all its providers and repetitions) with replacement and recomputes the
  ratio of sums each draw (percentile interval). A segment of 3 prompts asked 30 times still has 3 clusters.
* ``cav``: Commercial AI Visibility = 100 * sum_i w_i r_i / sum_i w_i over prompt clusters i (topic clusters), where r_i is the
  equal-provider mean of each provider's recommended/valid rate in the cluster, so a provider with more runs cannot dominate. Clusters
  without any valid answer are excluded and reported as missing coverage.
* ``paired_bootstrap``: difference between two windows over the prompts present in both, resampling prompts (paired), with a two-sided
  bootstrap p-value; ``benjamini_hochberg`` controls the false discovery rate across segment comparisons.
"""
from __future__ import annotations

import math
import warnings
from collections.abc import Sequence
from typing import Any

import numpy as np

DEFAULT_DRAWS = 2000
DEFAULT_SEED = 20261206
Z95 = 1.959963984540054


def wilson(k: float, n: float, z: float = Z95) -> tuple[float | None, float | None]:
    if n <= 0:
        return None, None
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return max(0.0, centre - half), min(1.0, centre + half)


def _multiplicities(k: int, draws: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return rng.multinomial(k, np.full(k, 1.0 / k), size=draws).astype(float)


def cluster_bootstrap(clusters: Sequence[tuple[float, float]], *, draws: int = DEFAULT_DRAWS, seed: int = DEFAULT_SEED,
                      alpha: float = 0.05) -> dict[str, Any]:
    """Ratio of sums (sum num / sum den) with a percentile interval from resampling clusters. ``clusters``: (num, den) per cluster."""
    cl = [(float(a), float(b)) for a, b in clusters if b > 0]
    k = len(cl)
    if not k:
        return {"value": None, "ci_low": None, "ci_high": None, "clusters": 0, "method": "cluster_bootstrap"}
    num = np.array([a for a, _ in cl])
    den = np.array([b for _, b in cl])
    point = float(num.sum() / den.sum())
    if k == 1:
        return {"value": point, "ci_low": None, "ci_high": None, "clusters": 1, "method": "cluster_bootstrap"}
    m = _multiplicities(k, draws, seed)
    est = (m @ num) / (m @ den)
    lo, hi = np.quantile(est, [alpha / 2, 1 - alpha / 2])
    return {"value": point, "ci_low": float(lo), "ci_high": float(hi), "clusters": k, "method": f"cluster_bootstrap({draws})"}


def _cav_from(m: np.ndarray, n: np.ndarray, d: np.ndarray, groups: list[np.ndarray], w: np.ndarray) -> np.ndarray:
    """CAV for each row of multiplicities m (B x K). n, d: K x P counts per prompt and provider."""
    out_num = np.zeros(m.shape[0])
    out_w = np.zeros(m.shape[0])
    for g, wg in zip(groups, w, strict=True):
        mn = m[:, g] @ n[g]                                  # B x P
        md = m[:, g] @ d[g]
        with np.errstate(invalid="ignore", divide="ignore"):
            r = np.where(md > 0, mn / np.where(md > 0, md, 1), np.nan)
        has = ~np.all(np.isnan(r), axis=1)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)         # an all-NaN row (no provider answered in this draw) is masked by `has`
            rc = np.where(has, np.nanmean(r, axis=1), 0)            # equal weight for each provider that has answers in the cluster
        out_num += np.where(has, wg * rc, 0)
        out_w += np.where(has, wg, 0)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(out_w > 0, 100 * out_num / np.where(out_w > 0, out_w, 1), np.nan)


def cav(rows: Sequence[dict[str, Any]], cluster_weights: dict[str, float], *, draws: int = DEFAULT_DRAWS, seed: int = DEFAULT_SEED,
        alpha: float = 0.05) -> dict[str, Any]:
    """rows: one per prompt x provider with keys prompt, cluster, provider, num (recommended valid answers), den (valid answers).
    ``cluster_weights``: frozen panel weight per topic cluster (all clusters of the panel, so missing ones count against coverage)."""
    prompts = sorted({r["prompt"] for r in rows})
    providers = sorted({r["provider"] for r in rows})
    total_w = sum(cluster_weights.values())
    if not prompts or total_w <= 0:
        return {"value": None, "ci_low": None, "ci_high": None, "clusters_with_data": 0, "clusters_total": len(cluster_weights),
                "weight_coverage": 0.0, "prompts": 0, "providers": providers, "missing_clusters": sorted(cluster_weights), "method": "cav"}
    pi = {p: i for i, p in enumerate(prompts)}
    qi = {p: i for i, p in enumerate(providers)}
    n = np.zeros((len(prompts), len(providers)))
    d = np.zeros_like(n)
    pc: dict[str, str] = {}
    for r in rows:
        n[pi[r["prompt"]], qi[r["provider"]]] += r["num"]
        d[pi[r["prompt"]], qi[r["provider"]]] += r["den"]
        pc[r["prompt"]] = r["cluster"]
    clusters = sorted(c for c in cluster_weights if any(pc.get(p) == c and d[pi[p]].sum() > 0 for p in prompts))
    groups = [np.array([pi[p] for p in prompts if pc.get(p) == c]) for c in clusters]
    w = np.array([cluster_weights[c] for c in clusters])
    point = _cav_from(np.ones((1, len(prompts))), n, d, groups, w)[0]
    res: dict[str, Any] = {"value": None if np.isnan(point) else float(point), "ci_low": None, "ci_high": None, "clusters_with_data": len(clusters),
                           "clusters_total": len(cluster_weights), "weight_coverage": round(float(w.sum() / total_w), 4) if len(w) else 0.0,
                           "prompts": int(sum(1 for p in prompts if d[pi[p]].sum() > 0)), "providers": providers,
                           "missing_clusters": sorted(set(cluster_weights) - set(clusters)), "method": f"cav+prompt_bootstrap({draws})"}
    if len(prompts) > 1 and clusters:
        est = _cav_from(_multiplicities(len(prompts), draws, seed), n, d, groups, w)
        est = est[~np.isnan(est)]
        if len(est):
            lo, hi = np.quantile(est, [alpha / 2, 1 - alpha / 2])
            res.update(ci_low=float(lo), ci_high=float(hi))
    return res


def paired_bootstrap(pairs: Sequence[tuple[float, float, float, float]], *, draws: int = DEFAULT_DRAWS, seed: int = DEFAULT_SEED,
                     alpha: float = 0.05) -> dict[str, Any]:
    """Change in a ratio between two windows over the same prompts. ``pairs``: (num_before, den_before, num_after, den_after) per prompt
    present in both windows. Returns the point difference (after - before), its interval and a two-sided bootstrap p-value."""
    p = [x for x in pairs if x[1] > 0 and x[3] > 0]
    k = len(p)
    if not k:
        return {"diff": None, "ci_low": None, "ci_high": None, "p_value": None, "clusters": 0}
    a = np.array(p, dtype=float)
    diff = float(a[:, 2].sum() / a[:, 3].sum() - a[:, 0].sum() / a[:, 1].sum())
    if k == 1:
        return {"diff": diff, "ci_low": None, "ci_high": None, "p_value": None, "clusters": 1, "before": float(a[0, 0] / a[0, 1])}
    m = _multiplicities(k, draws, seed)
    est = (m @ a[:, 2]) / (m @ a[:, 3]) - (m @ a[:, 0]) / (m @ a[:, 1])
    lo, hi = np.quantile(est, [alpha / 2, 1 - alpha / 2])
    pv = float(min(1.0, 2 * min((est <= 0).mean(), (est >= 0).mean())))
    return {"diff": diff, "ci_low": float(lo), "ci_high": float(hi), "p_value": pv, "clusters": k,
            "before": float(a[:, 0].sum() / a[:, 1].sum()), "after": float(a[:, 2].sum() / a[:, 3].sum())}


def benjamini_hochberg(pvalues: Sequence[float | None], q: float = 0.10) -> list[bool]:
    """Which hypotheses are rejected at false discovery rate q (None p-values are never rejected)."""
    idx = sorted((p, i) for i, p in enumerate(pvalues) if p is not None)
    m = len(idx)
    cut = 0
    for rank, (p, _) in enumerate(idx, start=1):
        if p <= q * rank / m:
            cut = rank
    keep = {i for _, i in idx[:cut]}
    return [i in keep for i in range(len(pvalues))]


def hhi(counts: Sequence[float]) -> float | None:
    """Concentration: sum of squared shares (1 = one source only)."""
    t = float(sum(counts))
    return None if t <= 0 else sum((c / t) ** 2 for c in counts)


def jaccard_stability(sets: Sequence[set[str]]) -> float | None:
    """Mean pairwise Jaccard similarity of candidate sets from repeated identical runs (two empty sets agree perfectly)."""
    if len(sets) < 2:
        return None
    vals = []
    for i in range(len(sets)):
        for j in range(i + 1, len(sets)):
            u = sets[i] | sets[j]
            vals.append(1.0 if not u else len(sets[i] & sets[j]) / len(u))
    return sum(vals) / len(vals)
