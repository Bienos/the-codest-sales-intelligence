"""Competitor financials (CI v3 Phase 4, migration 0128): figures from official filings only, with the company, period, scope, unit and
line each came from.

Sources:
- Poland: a person uploads the structured statement the company filed (``financials_pl``). The register's current extract (the KRS check)
  says which periods were filed, when, and whether an auditor's report was filed with them; the periods filed but not uploaded are the
  upload queue. The register's document viewer refuses automated reading, so nothing downloads statements by itself.
- United Kingdom: accounts filed in inline XBRL, read from the Companies House document API with ``COMPANIES_HOUSE_API_KEY``
  (``financials_uk``), during the Companies House check.

Rules, field by field:
- A filing whose own sums do not add up, or UK group accounts, waits for review: its figures are shown but not compared.
- For one company, scope and period, the latest filing read is preferred; the one before is kept as superseded. A later statement's
  comparative column never replaces a year's own figures; when it differs, the history shows the restated figure next to it.
- Year-on-year change and margins only between full twelve-month periods of the same company, scope and currency, with a positive
  denominator. The year before comes from the same statement's comparative column (restated when the statement restates it) once that year
  is known to be a full year, otherwise from the previous year's own statement. Standalone and consolidated figures are never combined.
- Peer distributions use each firm's own company (``role = 'main'``), accepted full-year filings only, one scope, one currency and one year;
  everything left out is counted with its reason.
- Our own figures (``internal_benchmarks``) are restricted: never seeded, never in a distribution, shown only to the restricted permission,
  and placed against peers only once confirmed for the same scope, year and currency.
"""
from __future__ import annotations

import os
import re
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Callable

from .db import Conn, jb, qa
from .financials_pl import is_full_year

CH_PAGE = "https://find-and-update.company-information.service.gov.uk/company/{n}/filing-history"
KRS_PAGE = "https://wyszukiwarka-krs.ms.gov.pl/details?krs={n}"
METRIC_LABEL = {"revenue": "net sales", "revenue_total": "sales and equivalents (line A as printed)", "operating_profit": "operating profit",
                "net_profit": "net profit", "total_assets": "total assets", "equity": "equity", "liabilities": "liabilities and provisions",
                "cash": "cash in hand and at bank", "employees_avg": "average number of employees"}
PEER_METRICS = ("revenue", "operating_profit", "net_profit", "total_assets", "equity", "employees_avg")


class FinancialsError(ValueError):
    """A request the data cannot answer, in words a person can act on."""


# ------------------------------------------------------------------ legal entities
def _krs_list(t: dict[str, Any]) -> list[str]:
    raw = t.get("krs") or []
    raw = [raw] if isinstance(raw, (str, int)) else raw
    out = []
    for x in raw:
        d = re.sub(r"\D", "", str(x))
        if d and len(d) <= 10:
            out.append(d.zfill(10))
    return list(dict.fromkeys(out))


def _uk(t: dict[str, Any]) -> str | None:
    n = re.sub(r"\s", "", str(t.get("ukCompany") or "")).upper()
    if not n:
        return None
    n = n.zfill(8) if n.isdigit() else n
    return n if re.fullmatch(r"[0-9A-Z]{8}", n) else None


def sync_entities(conn: Conn) -> dict[str, int]:
    """Bring the companies recorded on the profiles into competitor_legal_entities: the first KRS number is the firm's own company, the
    others and a UK company of a firm with a KRS number belong to its group. A company another firm already holds is left with it and
    counted as a conflict. A profile company no longer on the profile is retired; a person's own rows are never touched."""
    claims: dict[tuple[str, str], dict[str, str]] = {}            # company -> {firm: role}, every firm whose profile names it
    for r in qa(conn, "SELECT key, profile->'track' AS track FROM competitors WHERE NOT is_us AND retired_at IS NULL ORDER BY key"):
        t = r["track"] or {}
        krs = _krs_list(t)
        for i, n in enumerate(krs):
            claims.setdefault(("PL", n), {}).setdefault(r["key"], "main" if i == 0 else "group")
        uk = _uk(t)
        if uk:
            claims.setdefault(("GB", uk), {}).setdefault(r["key"], "group" if krs else "main")
    have = {(e["jurisdiction"], e["registry_id"]): e for e in
            qa(conn, "SELECT id, competitor_key, jurisdiction, registry_id, role, source, retired_at FROM competitor_legal_entities")}
    out = {"added": 0, "retired": 0, "restored": 0, "conflicts": 0}
    for (j, n), firms in claims.items():
        e = have.get((j, n))
        owner = e["competitor_key"] if e else next(iter(firms))     # a new company goes to the first firm (by key) that names it
        out["conflicts"] += sum(1 for k in firms if k != owner)
        if owner not in firms:
            continue
        role = firms[owner]
        if e is None:
            conn.execute("INSERT INTO competitor_legal_entities(competitor_key, jurisdiction, registry_id, role, source, added_by) "
                         "VALUES (%s,%s,%s,%s,'profile','profile') ON CONFLICT (jurisdiction, registry_id) DO NOTHING", (owner, j, n, role))
            out["added"] += 1
        elif e["source"] == "profile" and (e["retired_at"] is not None or e["role"] != role):
            conn.execute("UPDATE competitor_legal_entities SET retired_at=NULL, role=%s WHERE id=%s", (role, e["id"]))
            out["restored"] += 1 if e["retired_at"] is not None else 0
    for (j, n), e in have.items():
        if e["source"] == "profile" and e["retired_at"] is None and e["competitor_key"] not in claims.get((j, n), {}):
            conn.execute("UPDATE competitor_legal_entities SET retired_at=now() WHERE id=%s", (e["id"],))
            out["retired"] += 1
    return out


def add_entity(conn: Conn, key: str, jurisdiction: str, registry_id: str, *, role: str, actor: str, name: str | None = None) -> dict[str, Any]:
    j = jurisdiction.upper()
    n = re.sub(r"\D", "", registry_id).zfill(10) if j == "PL" else _uk({"ukCompany": registry_id})
    if j not in ("PL", "GB") or not n or (j == "PL" and len(n) != 10):
        raise FinancialsError("a Polish KRS number has 10 digits; a UK company number has 8 characters")
    if role not in ("main", "group"):
        raise FinancialsError("role is main or group")
    if not conn.execute("SELECT 1 FROM competitors WHERE key=%s AND NOT is_us AND retired_at IS NULL", (key,)).fetchone():
        raise KeyError(key)
    e = conn.execute("SELECT id, competitor_key, retired_at FROM competitor_legal_entities WHERE jurisdiction=%s AND registry_id=%s", (j, n)).fetchone()
    if e and e["competitor_key"] != key and e["retired_at"] is None:
        raise FinancialsError(f"{j} {n} is already recorded for another firm ({e['competitor_key']})")
    if e and e["competitor_key"] != key and conn.execute("SELECT 1 FROM competitor_filings WHERE entity_id=%s LIMIT 1", (e["id"],)).fetchone():
        # its filings would follow it to this firm: a retired company keeps its history with the firm it was recorded for
        raise FinancialsError(f"{j} {n} is already recorded for another firm ({e['competitor_key']}, retired, with filings); restore it there")
    if e:
        conn.execute("UPDATE competitor_legal_entities SET competitor_key=%s, role=%s, source='manual', added_by=%s, retired_at=NULL, "
                     "name=coalesce(%s, name) WHERE id=%s", (key, role, actor, name, e["id"]))
        eid = e["id"]
    else:
        eid = conn.execute("INSERT INTO competitor_legal_entities(competitor_key, jurisdiction, registry_id, role, name, source, added_by) "
                           "VALUES (%s,%s,%s,%s,%s,'manual',%s) RETURNING id", (key, j, n, role, name, actor)).fetchone()["id"]
    return {"id": eid, "jurisdiction": j, "registryId": n, "role": role}


def retire_entity(conn: Conn, key: str, entity_id: int) -> bool:
    r = conn.execute("UPDATE competitor_legal_entities SET retired_at=now(), source='manual' WHERE id=%s AND competitor_key=%s AND retired_at IS NULL "
                     "RETURNING id", (entity_id, key)).fetchone()
    return bool(r)


def entities(conn: Conn, key: str) -> list[dict[str, Any]]:
    return [{"id": e["id"], "jurisdiction": e["jurisdiction"], "registryId": e["registry_id"], "role": e["role"], "name": e["name"],
             "source": e["source"], "retired": e["retired_at"] is not None}
            for e in qa(conn, "SELECT id, jurisdiction, registry_id, role, name, source, retired_at FROM competitor_legal_entities "
                              "WHERE competitor_key=%s ORDER BY retired_at NULLS FIRST, role DESC, jurisdiction, registry_id", (key,))]


# ------------------------------------------------------------------ what the register says was filed (from the KRS check's last read)
def register_filings(conn: Conn, key: str) -> list[dict[str, Any]]:
    r = conn.execute("SELECT last_value->'filings' AS f FROM competitor_watch WHERE competitor_key=%s AND check_name='krs'", (key,)).fetchone()
    return list((r or {}).get("f") or [])


def _register_match(conn: Conn, key: str, start: date | None, end: date) -> dict[str, Any] | None:
    for f in register_filings(conn, key):
        if f.get("to") == end.isoformat() and (start is None or f.get("from") == start.isoformat()):
            return f
    return None


# ------------------------------------------------------------------ storing a filing
def _normalise_pl(st: Any) -> dict[str, Any]:
    return {"period_start": st.period_start, "period_end": st.period_end, "full_year": st.full_year, "scope": st.scope,
            "layout": f"PL:{st.layout}" + (f"/{st.pl_variant}" if st.pl_variant else ""), "standard": "Polish Accounting Act (e-sprawozdanie)",
            "currency": "PLN", "unit_scale": st.unit_scale, "prepared_on": st.prepared_on, "sha256": st.sha256, "size": st.size,
            "figures": [{**f, "unit": "PLN"} for f in st.figures], "checks": st.checks, "warnings": st.warnings,
            "blocking": [] if st.ok else ["a sum in the statement does not add up"]}


def _normalise_uk(acc: Any) -> dict[str, Any]:
    return {"period_start": acc.period_start, "period_end": acc.period_end, "full_year": is_full_year(acc.period_start, acc.period_end),
            "scope": acc.scope, "standard": acc.standard, "currency": acc.currency, "unit_scale": 1, "prepared_on": None, "sha256": acc.sha256,
            "size": acc.size, "figures": acc.figures, "checks": acc.checks, "warnings": acc.warnings,
            "blocking": (["group accounts need a person to confirm the scope"] if acc.scope == "consolidated" else [])
            + ([] if all(c["ok"] for c in acc.checks) else ["a sum in the accounts does not add up"])}


def store(conn: Conn, entity: dict[str, Any], doc: dict[str, Any], *, layout: str | None = None, source_kind: str, source_ref: str | None,
          source_url: str | None, actor: str, filed_on: date | None = None, audit: str = "unknown", now: datetime) -> dict[str, Any]:
    """Store one read filing and its figures. Idempotent on the document's hash. Returns the filing id, its status and whether it was new."""
    hit = conn.execute("SELECT id, status FROM competitor_filings WHERE entity_id=%s AND doc_sha256=%s", (entity["id"], doc["sha256"])).fetchone()
    if hit:
        return {"id": hit["id"], "status": hit["status"], "duplicate": True}
    blocking = list(doc["blocking"]) + ([] if doc["figures"] else ["no figures could be read"])
    status = "review" if blocking else "valid"
    fid = conn.execute(
        "INSERT INTO competitor_filings(entity_id, period_start, period_end, full_year, scope, layout, standard, currency, unit_scale, prepared_on, "
        "filed_on, audit, source_kind, source_ref, source_url, doc_sha256, doc_bytes, status, checks, warnings, added_by, created_at) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
        (entity["id"], doc["period_start"], doc["period_end"], doc["full_year"], doc["scope"], layout or doc["layout"], doc["standard"], doc["currency"],
         doc["unit_scale"], doc["prepared_on"], filed_on, audit, source_kind, (source_ref or "")[:300] or None, source_url, doc["sha256"], doc["size"],
         status, jb(doc["checks"]), jb(doc["warnings"] + blocking), actor, now)).fetchone()["id"]
    for f in doc["figures"]:
        conn.execute("INSERT INTO competitor_financials(filing_id, metric, col, period_start, period_end, value, amount, unit, derived, ref, excerpt) "
                     "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (filing_id, metric, col) DO NOTHING",
                     (fid, f["metric"], f["col"], f["periodStart"], f["periodEnd"], f["value"], f["amount"], f["unit"], f["derived"], f["ref"], f["excerpt"]))
    moved = _settle(conn, entity, fid, now) if status == "valid" else False
    return {"id": fid, "status": status, "duplicate": False, "move": moved}


def _settle(conn: Conn, entity: dict[str, Any], fid: int, now: datetime) -> bool:
    """A filing that became the accepted one for its period: the earlier ones for the same company, scope and period step aside, and a
    move goes to review for the firm's own company."""
    f = conn.execute("SELECT * FROM competitor_filings WHERE id=%s", (fid,)).fetchone()
    conn.execute("UPDATE competitor_filings SET status='superseded' WHERE entity_id=%s AND scope=%s AND period_end=%s AND id<>%s AND status IN ('valid','review')",
                 (f["entity_id"], f["scope"], f["period_end"], fid))
    prev = conn.execute("SELECT max(id) AS id FROM competitor_filings WHERE entity_id=%s AND scope=%s AND period_end=%s AND id<>%s AND status='superseded'",
                        (f["entity_id"], f["scope"], f["period_end"], fid)).fetchone()["id"]
    if prev:
        conn.execute("UPDATE competitor_filings SET supersedes=%s WHERE id=%s", (prev, fid))
    if entity["role"] != "main" or not f["full_year"]:
        return False
    newest = conn.execute("SELECT max(period_end) AS d FROM competitor_filings WHERE entity_id=%s AND scope=%s AND status='valid'",
                          (f["entity_id"], f["scope"])).fetchone()["d"]
    if newest != f["period_end"]:
        return False                                          # an older year read later is history, not news
    row = next((p for p in _series(conn, [entity["id"]]) if p["filingId"] == fid), None)
    rev = (row or {}).get("figures", {}).get("revenue")
    if not row or rev is None:
        return False
    from .competitor_watch import candidate
    yoy = row["yoy"]["revenue"]
    fy = f"FY{f['period_end'].year}" if f["period_end"].month == 12 else f"the year to {f['period_end'].isoformat()}"
    change = (f", {'up' if yoy['pct'] >= 0 else 'down'} {abs(yoy['pct']):.1f}% on the year before" if yoy.get("pct") is not None else "")
    headline = f"Filed accounts for {fy} ({f['scope']}): net sales {_money(rev, f['currency'])}{change}"
    url = (KRS_PAGE if entity["jurisdiction"] == "PL" else CH_PAGE).format(n=entity["registry_id"]) + f"#accounts-{f['period_end'].isoformat()}-{f['scope']}"
    tier = conn.execute("SELECT tier AS t FROM competitor_read_model WHERE competitor_key=%s", (entity["competitor_key"],)).fetchone()   # last rebuild's tier
    return candidate(conn, entity["competitor_key"], day=(f["filed_on"] or now.date()).isoformat(), kind="results", headline=headline, source=url,
                     grade="official", impact=2 if (tier or {}).get("t") == 1 else 1, actor="collector:financials",
                     payload={"filingId": fid, "yoy": yoy})


def _money(v: Decimal | float, cur: str) -> str:
    v = Decimal(str(v))
    if abs(v) >= 1_000_000:
        return f"{cur} {v / 1_000_000:,.1f}m"
    if abs(v) >= 1_000:
        return f"{cur} {v / 1_000:,.0f}k"
    return f"{cur} {v:,.0f}"


def review(conn: Conn, filing_id: int, *, action: str, actor: str, note: str | None, now: datetime) -> dict[str, Any]:
    """A person accepts a filing waiting for review (its figures then count) or rejects it (kept, never used)."""
    if action not in ("accept", "reject"):
        raise FinancialsError("action is accept or reject")
    f = conn.execute("SELECT f.id, f.status, e.id AS entity_id, e.competitor_key, e.role, e.jurisdiction, e.registry_id FROM competitor_filings f "
                     "JOIN competitor_legal_entities e ON e.id=f.entity_id WHERE f.id=%s", (filing_id,)).fetchone()
    if not f:
        raise KeyError(filing_id)
    if f["status"] != "review" and not (action == "reject" and f["status"] == "valid"):
        raise FinancialsError(f"this filing is {f['status']}: only a filing waiting for review can be accepted")
    conn.execute("UPDATE competitor_filings SET status=%s, reviewed_by=%s, reviewed_at=%s, review_note=%s WHERE id=%s",
                 ("valid" if action == "accept" else "rejected", actor, now, (note or "")[:500] or None, filing_id))
    if action == "reject" and f["status"] == "valid":           # the filing it replaced comes back, for a person to accept again
        conn.execute("UPDATE competitor_filings SET status='review' WHERE id=(SELECT supersedes FROM competitor_filings WHERE id=%s) AND status='superseded'",
                     (filing_id,))
    ent = {"id": f["entity_id"], "competitor_key": f["competitor_key"], "role": f["role"], "jurisdiction": f["jurisdiction"], "registry_id": f["registry_id"]}
    moved = _settle(conn, ent, filing_id, now) if action == "accept" else False
    return {"id": filing_id, "status": "valid" if action == "accept" else "rejected", "move": moved}


# ------------------------------------------------------------------ uploads (Poland)
def upload(conn: Conn, key: str, data: bytes, *, filename: str | None, actor: str, now: datetime) -> dict[str, Any]:
    """Read an uploaded Polish statement and store it against the firm's company with the statement's KRS number."""
    from . import financials_pl as fp
    if not conn.execute("SELECT 1 FROM competitors WHERE key=%s AND NOT is_us AND retired_at IS NULL", (key,)).fetchone():
        raise KeyError(key)
    st = fp.read(data)
    if not st.krs:
        raise FinancialsError("the statement does not give a KRS number, so it cannot be matched to a registered company")
    ent = conn.execute("SELECT id, competitor_key, role, jurisdiction, registry_id FROM competitor_legal_entities WHERE jurisdiction='PL' AND registry_id=%s "
                       "AND retired_at IS NULL", (st.krs,)).fetchone()
    if not ent or ent["competitor_key"] != key:
        who = f" (it is recorded for {ent['competitor_key']})" if ent else ""
        raise FinancialsError(f"the statement is for KRS {st.krs}{who}, which is not one of this firm's companies: add the company first")
    reg = _register_match(conn, key, st.period_start, st.period_end) if ent["role"] == "main" else None
    out = store(conn, dict(ent), _normalise_pl(st), source_kind="upload", source_ref=re.sub(r"[^\w .()\-]", "_", filename or "statement.xml")[:120],
                source_url=KRS_PAGE.format(n=st.krs), actor=actor, filed_on=date.fromisoformat(reg["filed"]) if reg and reg.get("filed") else None,
                audit="audit_report_filed" if reg and reg.get("audit") else "unknown", now=now)
    return {**out, "krs": st.krs, "name": st.name, "periodStart": st.period_start.isoformat(), "periodEnd": st.period_end.isoformat(),
            "layout": fp.LAYOUT_LABEL.get(st.bs_layout or st.layout, st.layout), "unit": "thousands of PLN" if st.unit_scale == 1000 else "PLN",
            "checks": st.checks, "warnings": st.warnings, "figures": len(st.figures)}


# ------------------------------------------------------------------ UK accounts (during the Companies House check)
def uk_sync(conn: Conn, number: str, *, http: Any, api_key: str, now: datetime, skip: set[str] | frozenset[str] = frozenset(),
            checkpoint: Callable[[], None] | None = None, max_docs: int = 3) -> dict[str, Any]:
    """Read the company's newest accounts filings not read yet (at most ``max_docs``). ``skip``: transaction ids known to have no XHTML."""
    from . import financials_uk as fu
    ent = conn.execute("SELECT id, competitor_key, role, jurisdiction, registry_id FROM competitor_legal_entities WHERE jurisdiction='GB' AND registry_id=%s "
                       "AND retired_at IS NULL", (number,)).fetchone()
    if not ent:
        return {"skipped": "company not mapped"}
    known = {r["source_ref"] for r in qa(conn, "SELECT source_ref FROM competitor_filings WHERE entity_id=%s AND source_kind='companies_house'", (ent["id"],))}
    conn.commit()
    if checkpoint:
        checkpoint()
    items = fu.accounts_filings(http, api_key, number)
    todo = [i for i in items if i["id"] not in known and i["id"] not in skip and i["meta"] and i["madeUpTo"]][:max_docs]
    out: dict[str, Any] = {"listed": len(items), "read": 0, "review": 0, "pdfOnly": sorted(skip & {i["id"] for i in items}), "errors": []}
    for it in todo:
        if checkpoint:
            checkpoint()
        try:
            doc = fu.document(http, api_key, it["meta"])
            if doc is None:
                out["pdfOnly"].append(it["id"])
                continue
            acc = fu.parse(doc, made_up_to=it["madeUpTo"], description=it["description"])
        except fu.AccountsError as exc:
            out["errors"].append(f"{it['madeUpTo']}: {exc}"[:200])
            continue
        r = store(conn, dict(ent), _normalise_uk(acc), layout=f"GB:{it['description'] or 'accounts'}", source_kind="companies_house", source_ref=it["id"],
                  source_url=CH_PAGE.format(n=number), actor="collector:companies_house", filed_on=it["filed"], now=now)
        out["read"] += 1
        out["review"] += r["status"] == "review"
    return out


def uk_key() -> str | None:
    return os.environ.get("COMPANIES_HOUSE_API_KEY") or None


# ------------------------------------------------------------------ reading back
def _figures(conn: Conn, ids: list[int]) -> dict[int, dict[str, dict[str, Any]]]:
    out: dict[int, dict[str, dict[str, Any]]] = {}
    if not ids:
        return out
    for r in qa(conn, "SELECT filing_id, metric, col, period_start, period_end, value, amount, unit, derived, ref, excerpt FROM competitor_financials "
                      "WHERE filing_id = ANY(%s)", (ids,)):
        out.setdefault(r["filing_id"], {}).setdefault(r["metric"], {})[r["col"]] = r
    return out


def _pct(cur: Decimal | None, prev: Decimal | None) -> dict[str, Any]:
    if cur is None or prev is None:
        return {"pct": None, "why": "a figure is missing"}
    if prev <= 0:
        return {"pct": None, "why": "the year before is zero or negative"}
    return {"pct": round(float((cur / prev - 1) * 100), 1)}


def _series(conn: Conn, entity_ids: list[int]) -> list[dict[str, Any]]:
    """The accepted filings of these companies, oldest first, with year-on-year change and margins where the periods match."""
    rows = qa(conn, "SELECT f.*, e.competitor_key, e.jurisdiction, e.registry_id, e.role FROM competitor_filings f JOIN competitor_legal_entities e ON e.id=f.entity_id "
                    "WHERE f.entity_id = ANY(%s) AND f.status='valid' ORDER BY f.entity_id, f.scope, f.period_end", (entity_ids,))
    known = qa(conn, "SELECT entity_id, scope, period_start, period_end, full_year FROM competitor_filings WHERE entity_id = ANY(%s) AND status <> 'rejected'", (entity_ids,))
    figs = _figures(conn, [r["id"] for r in rows])
    reg: dict[str, list[dict[str, Any]]] = {}
    out = []
    for r in rows:
        if r["jurisdiction"] == "PL" and r["role"] == "main" and r["competitor_key"] not in reg:
            reg[r["competitor_key"]] = register_filings(conn, r["competitor_key"])
        mine = figs.get(r["id"], {})
        cur = {m: c["current"]["amount"] for m, c in mine.items() if "current" in c}
        row: dict[str, Any] = {"filingId": r["id"], "entityId": r["entity_id"], "scope": r["scope"], "currency": r["currency"],
                               "periodStart": r["period_start"], "periodEnd": r["period_end"], "fullYear": r["full_year"], "figures": cur,
                               "yoy": {}, "margins": {}, "restated": {}}
        prev_end = r["period_start"] - timedelta(days=1) if r["period_start"] else None
        prev_full = r["full_year"] and prev_end is not None and (
            any(k["entity_id"] == r["entity_id"] and k["scope"] == r["scope"] and k["period_end"] == prev_end and k["full_year"] for k in known)
            or any(g.get("to") == prev_end.isoformat() and _full(g) for g in (reg.get(r["competitor_key"], []) if r["role"] == "main" else [])))
        prev_row = next((p for p in reversed(out) if p["entityId"] == r["entity_id"] and p["scope"] == r["scope"] and p["currency"] == r["currency"]
                         and p["periodEnd"] == prev_end), None)
        for m in ("revenue", "operating_profit", "net_profit", "employees_avg"):
            if not r["full_year"]:
                row["yoy"][m] = {"pct": None, "why": "not a twelve-month period"}
                continue
            col = mine.get(m, {})
            comp = col.get("prior_restated") or col.get("prior")
            comp_full = comp is not None and is_full_year(comp["period_start"], comp["period_end"])     # the document states the year before (UK)
            if comp is not None and (prev_full or comp_full):
                row["yoy"][m] = {**_pct(cur.get(m), comp["amount"]), "basis": "restated comparative in the same statement" if "prior_restated" in col else
                                 "comparative in the same statement"}
            elif prev_row is not None and prev_row["fullYear"]:
                row["yoy"][m] = {**_pct(cur.get(m), prev_row["figures"].get(m)), "basis": "the year before's own statement"}
            else:
                row["yoy"][m] = {"pct": None, "why": "no comparable full year before"}
            if prev_row is not None and comp is not None and prev_row["figures"].get(m) is not None and prev_row["figures"][m] != comp["amount"]:
                row["restated"][m] = {"asFiled": prev_row["figures"][m], "asRestated": comp["amount"], "filingId": r["id"]}
        rev = cur.get("revenue")
        for m in ("operating_profit", "net_profit"):
            row["margins"][m] = round(float(cur[m] / rev * 100), 1) if rev and rev > 0 and cur.get(m) is not None else None
        out.append(row)
    return out


def _full(g: dict[str, Any]) -> bool:
    try:
        return is_full_year(date.fromisoformat(g.get("from") or ""), date.fromisoformat(g.get("to") or ""))
    except ValueError:
        return False


def _cagr(points: list[dict[str, Any]], metric: str = "revenue") -> dict[str, Any] | None:
    pts = [p for p in points if p["fullYear"] and p["figures"].get(metric) is not None]
    if len(pts) < 2:
        return None
    a, b = pts[0], pts[-1]
    years = b["periodEnd"].year - a["periodEnd"].year
    if (a["periodEnd"].month, a["periodEnd"].day) != (b["periodEnd"].month, b["periodEnd"].day) or years < 1:
        return {"pct": None, "why": "the first and last periods do not end on the same day of the year"}
    s, e = a["figures"][metric], b["figures"][metric]
    if s <= 0 or e <= 0:
        return {"pct": None, "why": "a start or end figure is zero or negative"}
    return {"pct": round((float(e / s) ** (1 / years) - 1) * 100, 1), "from": a["periodEnd"].isoformat(), "to": b["periodEnd"].isoformat(), "years": years}


def _iso(v: Any) -> Any:
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, dict):
        return {k: _iso(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_iso(x) for x in v]
    return v


def history(conn: Conn, key: str) -> dict[str, Any]:
    """Everything known about one firm's filings: its companies, each filing read (any status) with its figures and checks, the accepted
    series with year-on-year change, margins and growth over the series, and what the register lists as filed but not read yet."""
    ents = entities(conn, key)
    ids = [e["id"] for e in ents]
    rows = qa(conn, "SELECT f.id, f.entity_id, f.period_start, f.period_end, f.full_year, f.scope, f.layout, f.standard, f.currency, f.unit_scale, "
                    "f.prepared_on, f.filed_on, f.audit, f.source_kind, f.source_ref, f.source_url, f.doc_sha256, f.status, f.checks, f.warnings, "
                    "f.supersedes, f.added_by, f.created_at, f.reviewed_by, f.reviewed_at, f.review_note FROM competitor_filings f "
                    "WHERE f.entity_id = ANY(%s) ORDER BY f.period_end DESC, f.id DESC", (ids,)) if ids else []
    figs = _figures(conn, [r["id"] for r in rows])
    filings = []
    for r in rows:
        f = {k: r[k] for k in ("id", "scope", "layout", "standard", "currency", "audit", "status", "checks", "warnings", "supersedes")}
        f.update({"entityId": r["entity_id"], "periodStart": r["period_start"], "periodEnd": r["period_end"], "fullYear": r["full_year"],
                  "unit": f"thousands of {r['currency']}" if r["unit_scale"] == 1000 else r["currency"], "preparedOn": r["prepared_on"],
                  "filedOn": r["filed_on"], "source": {"kind": r["source_kind"], "ref": r["source_ref"], "url": r["source_url"], "sha256": r["doc_sha256"]},
                  "addedBy": r["added_by"], "addedAt": r["created_at"], "review": {"by": r["reviewed_by"], "at": r["reviewed_at"], "note": r["review_note"]},
                  "figures": {m: {c: {"value": v["value"], "amount": v["amount"], "unit": v["unit"], "periodStart": v["period_start"],
                                      "periodEnd": v["period_end"], "derived": v["derived"], "ref": v["ref"], "excerpt": v["excerpt"]}
                                  for c, v in cols.items()} for m, cols in figs.get(r["id"], {}).items()}})
        filings.append(f)
    series = _series(conn, ids) if ids else []
    groups: dict[tuple[int, str, str], list[dict[str, Any]]] = {}
    for p in series:
        groups.setdefault((p["entityId"], p["scope"], p["currency"]), []).append(p)
    main = next((e for e in ents if e["role"] == "main" and e["jurisdiction"] == "PL" and not e["retired"]), None)
    reg = register_filings(conn, key) if main else []
    read_ends = {(r["entity_id"], r["period_end"].isoformat()) for r in rows if r["status"] != "rejected"}
    awaiting = [g for g in reg if main and (main["id"], g.get("to")) not in read_ends]
    return _iso({"entities": ents, "filings": filings,
                 "series": [{"entityId": k[0], "scope": k[1], "currency": k[2], "points": v, "cagr": {"revenue": _cagr(v)}} for k, v in groups.items()],
                 "register": {"krs": main["registryId"] if main else None, "filed": reg, "awaitingUpload": awaiting},
                 "labels": METRIC_LABEL})


# ------------------------------------------------------------------ peers
def _quantile(xs: list[Decimal], q: float) -> Decimal:
    """Linear interpolation between the closest ranks (the usual 'type 7' quantile)."""
    pos = (len(xs) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * Decimal(str(pos - lo))


def peers(conn: Conn, *, metric: str, year: int, scope: str = "standalone", currency: str = "PLN") -> dict[str, Any]:
    if metric not in PEER_METRICS:
        raise FinancialsError(f"metric is one of {', '.join(PEER_METRICS)}")
    if scope not in ("standalone", "consolidated"):
        raise FinancialsError("scope is standalone or consolidated")
    juris = {"PLN": "PL", "GBP": "GB"}.get(currency.upper())
    if not juris:
        raise FinancialsError("currency is PLN or GBP (no conversion between currencies)")
    rows = qa(conn, "SELECT DISTINCT ON (e.competitor_key) e.competitor_key, c.name, f.id, f.status, f.full_year, f.scope, f.currency, f.period_end "
                    "FROM competitor_filings f JOIN competitor_legal_entities e ON e.id=f.entity_id JOIN competitors c ON c.key=e.competitor_key "
                    "WHERE e.role='main' AND e.retired_at IS NULL AND NOT c.is_us AND c.retired_at IS NULL AND e.jurisdiction=%s "
                    "AND extract(year FROM f.period_end)=%s AND f.status IN ('valid','review') "
                    "ORDER BY e.competitor_key, (f.status='valid' AND f.full_year AND f.scope=%s) DESC, f.period_end DESC, f.id DESC",
                    (juris, year, scope))
    mapped = conn.execute("SELECT count(DISTINCT e.competitor_key) AS n FROM competitor_legal_entities e JOIN competitors c ON c.key=e.competitor_key "
                          "WHERE e.role='main' AND e.retired_at IS NULL AND e.jurisdiction=%s AND NOT c.is_us AND c.retired_at IS NULL", (juris,)).fetchone()["n"]
    excluded = {"waiting for review": 0, "not a twelve-month period": 0, "other scope": 0, "other currency": 0, "figure not reported": 0}
    ok = []
    for r in rows:
        if r["status"] != "valid":
            excluded["waiting for review"] += 1
        elif not r["full_year"]:
            excluded["not a twelve-month period"] += 1
        elif r["scope"] != scope:
            excluded["other scope"] += 1
        elif r["currency"] != currency.upper():
            excluded["other currency"] += 1
        else:
            ok.append(r)
    figs = _figures(conn, [r["id"] for r in ok])
    items = []
    for r in ok:
        v = figs.get(r["id"], {}).get(metric, {}).get("current")
        if v is None:
            excluded["figure not reported"] += 1
            continue
        items.append({"key": r["competitor_key"], "name": r["name"], "amount": v["amount"], "periodEnd": r["period_end"], "filingId": r["id"]})
    xs = sorted(i["amount"] for i in items)
    dist = None
    if xs:
        cent = Decimal("0.01")
        dist = {"n": len(xs), "min": xs[0], "q1": _quantile(xs, 0.25).quantize(cent), "median": _quantile(xs, 0.5).quantize(cent),
                "q3": _quantile(xs, 0.75).quantize(cent), "max": xs[-1]}
    return _iso({"metric": metric, "label": METRIC_LABEL[metric], "year": year, "scope": scope, "currency": currency.upper(),
                 "unit": "people" if metric == "employees_avg" else currency.upper(), "distribution": dist,
                 "items": sorted(items, key=lambda i: i["amount"], reverse=True), "excluded": {k: v for k, v in excluded.items() if v},
                 "coverage": {"withFigure": len(items), "firmsWithCompanyInRegister": mapped},
                 "method": "accepted full-year filings of each firm's own company; quartiles by linear interpolation; no currency conversion"})


# ------------------------------------------------------------------ the restricted internal benchmark
def set_benchmark(conn: Conn, *, metric: str, value: Decimal, currency: str | None, period_label: str, period_end: date | None, scope: str,
                  basis: str | None, confirmation: str, source: str, actor: str) -> int:
    if metric not in ("revenue", "headcount"):
        raise FinancialsError("metric is revenue or headcount")
    if (metric == "revenue") != bool(currency):
        raise FinancialsError("a revenue figure needs its currency; a headcount has none")
    conn.execute("UPDATE internal_benchmarks SET retired_at=now() WHERE metric=%s AND retired_at IS NULL", (metric,))
    return conn.execute("INSERT INTO internal_benchmarks(metric, value, currency, period_label, period_end, scope, basis, confirmation, source, entered_by) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                        (metric, value, (currency or "").upper() or None, period_label[:60], period_end, scope, (basis or "")[:300] or None, confirmation,
                         source[:300], actor)).fetchone()["id"]


def benchmark(conn: Conn) -> list[dict[str, Any]]:
    return _iso([dict(r) for r in qa(conn, "SELECT id, metric, value, currency, period_label, period_end, scope, basis, confirmation, source, entered_by, "
                                          "created_at FROM internal_benchmarks WHERE retired_at IS NULL ORDER BY metric")])


def benchmark_position(conn: Conn, dist: dict[str, Any]) -> dict[str, Any] | None:
    """Where our own revenue sits against a peer distribution: only when it is confirmed, for the same year, scope and currency."""
    if dist.get("metric") != "revenue":
        return None
    b = conn.execute("SELECT value, currency, period_label, period_end, scope, confirmation FROM internal_benchmarks WHERE metric='revenue' AND retired_at IS NULL "
                     "ORDER BY id DESC LIMIT 1").fetchone()
    if not b:
        return None
    why = []
    if b["confirmation"] != "confirmed":
        why.append("our figure is provisional")
    if not b["period_end"] or b["period_end"].year != dist["year"]:
        why.append("our figure is for another or an unconfirmed period")
    if {"standalone": "standalone", "group": "consolidated"}.get(b["scope"]) != dist["scope"]:
        why.append("our figure's scope differs or is unconfirmed")
    if b["currency"] != dist["currency"]:
        why.append("our figure is in another currency")
    out: dict[str, Any] = {"value": str(b["value"]), "currency": b["currency"], "period": b["period_label"], "scope": b["scope"],
                           "confirmation": b["confirmation"], "comparable": not why, "why": why, "below": None}
    if not why and dist.get("items"):
        amounts = [Decimal(i["amount"]) for i in dist["items"]]
        out["below"] = {"peers": sum(1 for a in amounts if a < b["value"]), "of": len(amounts)}
    return out


# ------------------------------------------------------------------ the queue: filed in the register, not read yet
def queue(conn: Conn, *, limit: int = 100) -> dict[str, Any]:
    rows = qa(conn, "SELECT w.competitor_key, c.name, w.last_value->'filings' AS filings FROM competitor_watch w JOIN competitors c ON c.key=w.competitor_key "
                    "WHERE w.check_name='krs' AND NOT c.is_us AND c.retired_at IS NULL AND jsonb_typeof(w.last_value->'filings')='array'")
    main = {r["competitor_key"]: r for r in qa(conn, "SELECT id, competitor_key, registry_id FROM competitor_legal_entities WHERE jurisdiction='PL' AND role='main' "
                                                     "AND retired_at IS NULL")}
    read = {(r["entity_id"], r["period_end"].isoformat()) for r in qa(conn, "SELECT entity_id, period_end FROM competitor_filings WHERE status <> 'rejected'")}
    items = []
    for r in rows:
        e = main.get(r["competitor_key"])
        if not e:
            continue
        for g in r["filings"] or []:
            if g.get("to") and (e["id"], g["to"]) not in read:
                items.append({"key": r["competitor_key"], "name": r["name"], "krs": e["registry_id"], "periodStart": g.get("from"), "periodEnd": g["to"],
                              "filedOn": g.get("filed"), "auditReportFiled": bool(g.get("audit"))})
    items.sort(key=lambda i: (i["periodEnd"] or "", i["filedOn"] or ""), reverse=True)
    review = [{"filingId": r["id"], "key": r["competitor_key"], "name": r["name"], "jurisdiction": r["jurisdiction"], "registryId": r["registry_id"],
               "periodStart": _iso(r["period_start"]), "periodEnd": _iso(r["period_end"]), "scope": r["scope"], "failedChecks": r["failed"],
               "warnings": r["warnings"], "addedBy": r["added_by"], "addedAt": _iso(r["created_at"])}
              for r in qa(conn, "SELECT f.id, f.period_start, f.period_end, f.scope, f.warnings, f.added_by, f.created_at, e.competitor_key, e.jurisdiction, "
                                "e.registry_id, c.name, (SELECT count(*) FROM jsonb_array_elements(f.checks) x WHERE x->>'ok' = 'false') AS failed "
                                "FROM competitor_filings f JOIN competitor_legal_entities e ON e.id=f.entity_id JOIN competitors c ON c.key=e.competitor_key "
                                "WHERE f.status='review' ORDER BY f.created_at LIMIT %s", (max(1, min(limit, 500)),))]
    uk = conn.execute("SELECT count(*) AS n FROM competitor_legal_entities WHERE jurisdiction='GB' AND retired_at IS NULL").fetchone()["n"]
    return {"awaitingUpload": items[:max(1, min(limit, 500))], "total": len(items), "inReview": review,
            "uk": {"companies": uk, "apiKey": bool(uk_key()), "note": None if uk_key() else "UK accounts are read only with COMPANIES_HOUSE_API_KEY set"}}
