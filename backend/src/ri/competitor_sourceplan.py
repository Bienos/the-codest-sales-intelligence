"""Competitor source plan (CI v3 Phase 2.3, migration 0126): for each firm and per-firm check, whether there is a source to read.

Worked out from the profile, never fetched:

- active: the check has what it needs (a website, a Clutch id, a KRS number, a careers source).
- missing: it would apply, but nothing is recorded (a Polish firm without a KRS number, no Clutch id, no careers source, no feed on the site).
- not_applicable: it does not apply (tier 3 firms are not searched for news; no UK entity recorded for Companies House).
- blocked: switched off globally (GDELT is off) or by a person for this firm.
- unsupported: the careers site runs on an ATS that no adapter reads.

A person can switch a source off for one firm with a reason (``competitor_source_overrides``). The collectors then skip it
(``competitor_watch.switched_off``), and coverage counts it as switched off, not missing. Shared checks (tenders, jobs board, partner pages,
awards) are not per firm and are not part of the plan.
"""
from __future__ import annotations

from typing import Any

from .db import Conn, qa

CHECKS = ("homepage", "news", "sitemap", "feed", "careers", "clutch", "krs", "ch", "aws", "cases", "gdelt")
STATUSES = ("active", "missing", "not_applicable", "blocked", "unsupported")
OFF = ("not_applicable", "blocked", "unsupported")       # what a person can set; each makes the collectors skip the source
LABELS = {"homepage": "Homepage", "news": "News search", "sitemap": "Sitemap", "feed": "Blog feed", "careers": "Careers (ATS)", "clutch": "Clutch",
          "krs": "KRS register", "ch": "Companies House", "aws": "AWS partner", "cases": "Case studies", "gdelt": "GDELT news"}


class SourcePlanError(ValueError):
    pass


def derived(c: dict[str, Any], check: str, *, watch: dict[str, Any] | None = None, gdelt_on: bool = False) -> tuple[str, str | None]:
    """(status, reason) from the profile alone. ``watch``: the firm's last check rows (only the feed uses one: a site found to have none)."""
    from .competitor_watch import sources_off
    if check in sources_off():
        return ("blocked", "switched off for every firm by the owner (RI_COMPETITOR_SOURCES_OFF)")
    url_ok = str(c.get("url") or "").startswith("https://")
    t = c.get("track") or {}
    tier = c.get("tier")
    if check in ("homepage", "sitemap", "aws", "cases"):
        return ("active", None) if url_ok else ("missing", "no https website on the profile")
    if check == "feed":
        if not url_ok:
            return "missing", "no https website on the profile"
        last = ((watch or {}).get("feed") or {}).get("last_value")
        if not t.get("rss") and isinstance(last, dict) and "feed" in last and last.get("feed") is None:
            return "missing", "no feed found on the site (looked at again monthly)"
        return "active", None
    if check == "news":
        return ("not_applicable", "tier 3 firms are not searched for news") if tier == 3 else ("active", None)
    if check == "gdelt":
        if tier == 3:
            return "not_applicable", "tier 3 firms are not searched for news"
        return ("active", None) if gdelt_on else ("blocked", "GDELT is off (RI_GDELT_ENABLED): it refuses cloud servers")
    if check == "careers":
        kind = (t.get("ats") or {}).get("kind")
        if kind not in (None, "other"):
            from .competitor_hiring import board
            return ("active", None) if board(c) else ("active", "counts only: no shared reader for this job system, so no advert-by-advert history")
        if t.get("nfj"):
            return "active", "No Fluff Jobs first page only: counts are incomplete"
        return ("unsupported", "careers site on an applicant system no adapter reads") if kind == "other" else ("missing", "no careers source recorded")
    if check == "clutch":
        return ("active", None) if t.get("clutchUid") else ("missing", "no Clutch profile id recorded")
    if check == "krs":
        if t.get("krs"):
            return "active", None
        return ("missing", "Polish firm without a KRS number recorded") if c.get("origin") == "PL" else ("not_applicable", "not a Polish company")
    if check == "ch":
        return ("active", None) if t.get("ukCompany") else ("not_applicable", "no UK company recorded")
    raise SourcePlanError(f"unknown check {check!r}")


def overrides(conn: Conn) -> dict[tuple[str, str], dict[str, Any]]:
    return {(r["competitor_key"], r["check_name"]): r for r in qa(conn, "SELECT competitor_key, check_name, status, reason, set_by, set_at FROM competitor_source_overrides")}


def plan(conn: Conn, comps: list[dict[str, Any]], *, gdelt_on: bool = False) -> dict[str, dict[str, dict[str, Any]]]:
    """firm key -> check -> {status, reason, origin (derived | override), setBy, setAt, lastSuccessAt, completeness, failures, retryAt}."""
    ov = overrides(conn)
    watch: dict[str, dict[str, Any]] = {}
    for r in qa(conn, "SELECT competitor_key, check_name, last_success_at, completeness, consecutive_failures, next_retry_at, "
                      "CASE WHEN check_name='feed' AND last_value ? 'feed' THEN jsonb_build_object('feed', last_value->'feed') END AS last_value "
                      "FROM competitor_watch WHERE check_name = ANY(%s)", (list(CHECKS),)):
        watch.setdefault(r["competitor_key"], {})[r["check_name"]] = r
    out: dict[str, dict[str, dict[str, Any]]] = {}
    for c in comps:
        w = watch.get(c["key"]) or {}
        row: dict[str, dict[str, Any]] = {}
        for check in CHECKS:
            o = ov.get((c["key"], check))
            status, reason = (o["status"], o["reason"]) if o else derived(c, check, watch=w, gdelt_on=gdelt_on)
            s = w.get(check) or {}
            row[check] = {"status": status, "reason": reason, "origin": "override" if o else "derived",
                          "setBy": o["set_by"] if o else None, "setAt": o["set_at"].isoformat() if o else None,
                          "lastSuccessAt": s["last_success_at"].isoformat() if s.get("last_success_at") else None,
                          "completeness": s.get("completeness"), "failures": s.get("consecutive_failures") or 0,
                          "retryAt": s["next_retry_at"].isoformat() if s.get("next_retry_at") else None}
        out[c["key"]] = row
    return out


def counts(p: dict[str, dict[str, dict[str, Any]]]) -> dict[str, dict[str, int]]:
    """check -> status -> firms."""
    out = {check: {s: 0 for s in STATUSES} for check in CHECKS}
    for row in p.values():
        for check, x in row.items():
            out[check][x["status"]] += 1
    return out


def matrix(conn: Conn, comps: list[dict[str, Any]], *, check: str | None = None, status: str | None = None, gdelt_on: bool = False) -> dict[str, Any]:
    p = plan(conn, comps, gdelt_on=gdelt_on)
    names = {c["key"]: (c["name"], c.get("tier"), c.get("origin")) for c in comps}
    firms = []
    for key in sorted(p, key=lambda k: (names[k][1] or 9, names[k][0])):
        checks = {k: v for k, v in p[key].items() if (check is None or k == check) and (status is None or v["status"] == status)}
        if checks:
            firms.append({"key": key, "name": names[key][0], "tier": names[key][1], "origin": names[key][2], "checks": checks})
    return {"checks": [{"key": k, "label": LABELS[k]} for k in CHECKS], "counts": counts(p), "firms": firms}


def switch_off(conn: Conn, key: str, check: str, *, status: str, reason: str, actor: str) -> dict[str, Any]:
    if check not in CHECKS:
        raise SourcePlanError("unknown check")
    if status not in OFF:
        raise SourcePlanError("a source can be switched off as not_applicable, blocked or unsupported")
    reason = (reason or "").strip()
    if not 3 <= len(reason) <= 300:
        raise SourcePlanError("say why in 3 to 300 characters")
    if not conn.execute("SELECT 1 FROM competitors WHERE key=%s AND NOT is_us", (key,)).fetchone():
        raise KeyError(key)
    before = conn.execute("SELECT status, reason FROM competitor_source_overrides WHERE competitor_key=%s AND check_name=%s", (key, check)).fetchone()
    conn.execute("INSERT INTO competitor_source_overrides(competitor_key, check_name, status, reason, set_by) VALUES (%s,%s,%s,%s,%s) "
                 "ON CONFLICT (competitor_key, check_name) DO UPDATE SET status=EXCLUDED.status, reason=EXCLUDED.reason, set_by=EXCLUDED.set_by, set_at=now()",
                 (key, check, status, reason, actor))
    return {"before": dict(before) if before else None, "after": {"status": status, "reason": reason}}


def switch_on(conn: Conn, key: str, check: str) -> dict[str, Any]:
    gone = conn.execute("DELETE FROM competitor_source_overrides WHERE competitor_key=%s AND check_name=%s RETURNING status, reason", (key, check)).fetchone()
    if not gone:
        raise KeyError(f"{key}/{check}")
    return {"before": dict(gone), "after": None}
