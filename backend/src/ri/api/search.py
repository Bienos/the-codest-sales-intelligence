"""Global keyword search plus the signal and URL library. One box finds accounts (and what the sheets say about them), signal rules,
sources and feeds, events, fetched documents, verification claims and the two knowledge-base documents."""
from __future__ import annotations

import logging
import re
from typing import Any
from urllib.parse import quote

import hashlib

from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import HTMLResponse

from .. import kb
from ..access import Principal, org_scope_sql
from ..db import qa
from ..target_market import target_sql
from .auth import principal_dep, require

log = logging.getLogger(__name__)


# The searched text of a company, a fetched page and a claim. Each is EXACTLY the expression a trigram index in migration 0094 covers
# (inside ri_fold); the database only uses the index when the query repeats it, so change the migration and these together.
ORG_SEARCH_TEXT = "(coalesce(o.display_name, '') || ' ' || coalesce(o.canonical_domain, '') || ' ' || coalesce(o.segment, ''))"
DOC_SEARCH_TEXT = "(coalesce(d.title, '') || ' ' || coalesce(d.canonical_url, ''))"
CLAIM_SEARCH_TEXT = "(coalesce(v.claimed_text, '') || ' ' || v.url)"


def tokens(q: str) -> list[str]:
    return [t for t in re.split(r"\s+", q.strip()) if len(t) >= 2][:5]


def like(t: str) -> str:
    return "%" + t.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


_FOLD = str.maketrans("ąćęłńóśźżäöüåæøéèêëáàâãíìîïóòôõúùûçñýÿšžčřěůđő", "acelnoszzaouaaoeeeeaaaaiiiioooouuucnyyszcreudo")


def fold(t: str) -> str:
    """Python twin of the SQL ri_fold(): lower case, accents removed, ß as ss."""
    return t.lower().replace("ß", "ss").translate(_FOLD)


def all_like(expr: str, toks: list[str]) -> tuple[str, list[str]]:
    """Every token must appear, ignoring case and accents. Short tokens (CTO, CIO, AI, API) must match a whole word, so "cto" does not hit "director"."""
    parts, args = [], []
    for t in toks:
        f = fold(t)
        if len(f) <= 3 and f.isalnum():
            parts.append(f"ri_fold({expr}) ~ %s")
            args.append(r"\m" + f + r"\M")
        else:
            parts.append(f"ri_fold({expr}) LIKE %s ESCAPE '\\'")
            args.append(like(f))
    return " AND ".join(parts), args


def snippet(text: str, toks: list[str], width: int = 230) -> str:
    text = re.sub(r"\s+", " ", text or "")
    i = min([j for j in (text.casefold().find(t.casefold()) for t in toks) if j >= 0], default=0)
    a = max(0, i - width // 3)
    return ("…" if a else "") + text[a:a + width] + ("…" if a + width < len(text) else "")


# Tenders, competitor moves, award notices and people are searched on the expressions migration 0140 indexes (trigram and full text, inside
# ri_fold): change the migration and these together.
TENDER_SEARCH_TEXT = ("(coalesce(n.title, '') || ' ' || coalesce(n.buyer_name, '') || ' ' || coalesce(n.notice_id, '') || ' ' || "
                      "coalesce(n.summary->>'title_en', '') || ' ' || coalesce(n.summary->>'title_pl', ''))")
MOVE_SEARCH_TEXT = "(m.headline || ' ' || coalesce(m.detail, '') || ' ' || coalesce(m.so_what, ''))"
AWARD_SEARCH_TEXT = "(coalesce(a.title, '') || ' ' || coalesce(a.buyer_name, ''))"
PERSON_SEARCH_TEXT = "coalesce(pe.full_name, '')"
FIRM_SEARCH_TEXT = "(c.name || ' ' || c.key)"


def _tenders(conn: Any, p: Principal, toks: list[str]) -> dict[str, Any]:
    """Public tenders by title, buyer, notice number or summary title: open ones first, then newest. A notice a later change notice was
    applied to ('superseded') is never listed."""
    from ..market import alpha2
    where, wargs = org_scope_sql(p, "o.id")
    mw, mp = all_like(TENDER_SEARCH_TEXT, toks)
    rows = qa(conn, f"""
        SELECT n.id, n.title, n.buyer_name, n.country, n.status, n.deadline_at,
               (n.status IN ('open', 'amended') AND n.deadline_at > now()) AS is_open
        FROM procurement_notices n LEFT JOIN organizations o ON o.id = n.buyer_org_id
        WHERE n.status <> 'superseded' AND ({mw}) AND (n.buyer_org_id IS NULL OR ({where}))
        ORDER BY is_open DESC, coalesce(n.published_at, n.first_seen_at) DESC LIMIT 10""", [*mp, *wargs])      # noqa: S608
    items = []
    for r in rows:
        state = ("open until " + r["deadline_at"].strftime("%-d %b %Y")) if r["is_open"] else (r["status"] if r["status"] != "amended" else "open")
        items.append({"title": r["title"] or r["buyer_name"] or "Public tender", "meta": " · ".join(x for x in (r["buyer_name"], alpha2(r["country"]), state) if x),
                      "snippet": "", "link": f"/tenders?notice={r['id']}"})
    return {"key": "tenders", "label": "Public tenders", "items": items}


def _awards(conn: Any, toks: list[str]) -> dict[str, Any]:
    """Public contracts already awarded (the relevant ones), by title or buyer, newest first; the winner and the notice are shown."""
    mw, mp = all_like(AWARD_SEARCH_TEXT, toks)
    rows = qa(conn, f"""
        SELECT a.title, a.buyer_name, a.buyer_country, a.winners, a.awarded_on, a.official_url
        FROM awarded_contracts a WHERE a.relevant AND ({mw}) ORDER BY a.awarded_on DESC NULLS LAST LIMIT 8""", mp)      # noqa: S608
    items = []
    for r in rows:
        won = ", ".join((r["winners"] or [])[:2])
        items.append({"title": r["title"] or r["buyer_name"] or "Awarded contract",
                      "meta": " · ".join(x for x in (r["buyer_name"], r["buyer_country"], ("won by " + won) if won else None,
                                                     ("awarded " + r["awarded_on"].isoformat()) if r["awarded_on"] else None) if x),
                      "snippet": "", **({"url": r["official_url"]} if r["official_url"] else {"link": "/renewals"})})
    return {"key": "awards", "label": "Awarded public contracts", "items": items}


def _competitors(conn: Any, toks: list[str]) -> list[dict[str, Any]]:
    """Tracked firms by name, and their confirmed moves (what a collector found and a person or a fixed rule published)."""
    fw, fp = all_like(FIRM_SEARCH_TEXT, toks)
    firms = qa(conn, f"SELECT c.key, c.name, c.origin FROM competitors c WHERE c.retired_at IS NULL AND NOT c.is_us AND ({fw}) ORDER BY c.name LIMIT 8", fp)      # noqa: S608
    mw, mp = all_like(MOVE_SEARCH_TEXT, toks)
    moves = qa(conn, f"""
        SELECT m.competitor_key, c.name, m.headline, m.happened_on, m.move_type
        FROM competitor_moves m JOIN competitors c ON c.key = m.competitor_key
        WHERE m.status = 'confirmed' AND c.retired_at IS NULL AND ({mw}) ORDER BY m.happened_on DESC LIMIT 10""", mp)      # noqa: S608
    return [{"key": "competitors", "label": "Competitors", "items": [{"title": f["name"], "meta": f"{f['origin']} · tracked rival", "snippet": "",
                                                                      "link": f"/competitors/rival/{f['key']}"} for f in firms]},
            {"key": "moves", "label": "Competitor moves", "items": [{"title": m["headline"], "meta": f"{m['name']} · {m['move_type']} · {m['happened_on']}", "snippet": "",
                                                                      "link": f"/competitors/rival/{m['competitor_key']}?tab=moves"} for m in moves]}]


def _live_signals(conn: Any, p: Principal, toks: list[str], focus: str) -> dict[str, Any]:
    """Buying signals that are live now (active, verified, not expired) at accounts the person may see; weak or cut rules are left out the
    same way the Buying signals page leaves them out."""
    from .buying_signals import worth_showing
    where, wargs = org_scope_sql(p, "o.id")
    mw, mp = all_like("concat_ws(' ', o.display_name, e.summary, l.signal)", toks)
    rows = qa(conn, f"""
        SELECT s.rule_id, s.strength, o.id::text AS organization_id, o.display_name, e.summary, l.signal,
               coalesce(e.event_at, e.pub_at, s.effective_from) AS at
        FROM signals s JOIN events e ON e.id = s.event_id AND e.subject_org_id = s.organization_id
        JOIN organizations o ON o.id = s.organization_id JOIN legacy_signals l ON l.id = s.rule_id
        WHERE s.status = 'active' AND s.verification_status = 'verified' AND (s.expires_at IS NULL OR s.expires_at > now())
          AND e.verification_status = 'verified' AND e.lifecycle_status = 'active' AND NOT e.is_historical_replay
          AND e.lane IS DISTINCT FROM 'public' AND s.rule_id NOT LIKE 'NEG-%%' AND ({where}) AND {focus} AND ({mw})
        ORDER BY s.strength DESC, at DESC LIMIT 30""", [*wargs, *mp])      # noqa: S608
    items = [{"title": r["display_name"], "meta": f"{r['rule_id']} {r['signal']} · strength {r['strength']}", "snippet": snippet(r["summary"] or "", toks),
              "link": f"/accounts/{r['organization_id']}"} for r in worth_showing(rows)[:10]]
    return {"key": "live_signals", "label": "Buying signals now", "items": items}


def _people(conn: Any, p: Principal, toks: list[str]) -> dict[str, Any]:
    """People by name, with their current job; suppressed and erased people are never listed here."""
    from ..people import current_person_sql
    where, wargs = org_scope_sql(p, "o.id")
    mw, mp = all_like(PERSON_SEARCH_TEXT, toks)
    rows = qa(conn, f"""
        SELECT pe.id, pe.full_name, e.title, o.display_name
        FROM people pe
        JOIN LATERAL (SELECT * FROM employment e WHERE e.person_id = pe.id ORDER BY (e.valid_to IS NULL) DESC, e.observed_at DESC NULLS LAST LIMIT 1) e ON TRUE
        JOIN organizations o ON o.id = e.organization_id
        WHERE ({mw}) AND pe.erased_at IS NULL AND NOT pe.suppressed AND {current_person_sql("pe")} AND ({where})
        ORDER BY pe.full_name LIMIT 10""", [*mp, *wargs])      # noqa: S608
    return {"key": "people", "label": "People", "items": [{"title": r["full_name"], "meta": " · ".join(x for x in (r["title"], r["display_name"]) if x), "snippet": "",
                                                          "link": f"/people/{r['id']}"} for r in rows]}


def _similar(conn: Any, p: Principal, toks: list[str], focus: str) -> dict[str, Any]:
    """Only when nothing matched: company and rival names that are close to what was typed (trigram word similarity), so a misspelt name
    still finds its record. Never fails the search: without pg_trgm the group is simply empty."""
    whole = fold(" ".join(toks))
    items: list[dict[str, Any]] = []
    try:
        with conn.transaction():
            conn.execute("SET LOCAL pg_trgm.word_similarity_threshold = 0.45")
            where, wargs = org_scope_sql(p, "o.id")
            if p.can("accounts.read"):
                for r in qa(conn, f"""SELECT o.id, o.display_name, o.country_code, word_similarity(%s, ri_fold({ORG_SEARCH_TEXT})) AS sim
                                      FROM organizations o WHERE %s <%% ri_fold({ORG_SEARCH_TEXT}) AND ({where}) AND {focus}
                                      ORDER BY sim DESC, o.display_name LIMIT 6""", [whole, whole, *wargs]):      # noqa: S608
                    items.append({"title": r["display_name"], "meta": r["country_code"] or "", "snippet": "", "link": f"/accounts/{r['id']}"})
            if p.can("competitors.read"):
                for r in qa(conn, f"""SELECT c.key, c.name, word_similarity(%s, ri_fold({FIRM_SEARCH_TEXT})) AS sim FROM competitors c
                                      WHERE c.retired_at IS NULL AND NOT c.is_us AND %s <%% ri_fold({FIRM_SEARCH_TEXT}) ORDER BY sim DESC LIMIT 4""", [whole, whole]):      # noqa: S608
                    items.append({"title": r["name"], "meta": "tracked rival", "snippet": "", "link": f"/competitors/rival/{r['key']}"})
    except Exception:  # noqa: BLE001
        log.warning("close-name search failed", exc_info=True)
        return {"key": "similar", "label": "Did you mean", "items": []}
    return {"key": "similar", "label": "Did you mean", "items": items}


def register(app: FastAPI) -> None:
    def tx(request: Request):
        return request.app.state.db.tx()

    @app.get("/api/search")
    def search(request: Request, q: str = Query("", max_length=120), target: bool = False, p: Principal = Depends(principal_dep)):
        toks = tokens(q)
        if not toks:
            return {"query": q, "groups": [], "total": 0}
        if not (p.can("today.read") or p.can("accounts.read") or p.can("sources.read")):
            raise HTTPException(403, "no access")
        groups: list[dict[str, Any]] = []
        focus = target_sql() if target else "TRUE"
        with tx(request) as conn:
            if p.can("accounts.read"):
                where, params = org_scope_sql(p, "o.id")
                # ORG_SEARCH_TEXT is the exact expression organizations_search_fold_trgm indexes (migration 0094); the two branches are
                # looked up separately (each through its own index) and joined, because "a workbook hit OR a name hit" read every company.
                nm, nmp = all_like(ORG_SEARCH_TEXT, toks)
                tx_, txp = all_like("r.original::text", toks)
                whole = fold(" ".join(toks))
                rows = qa(conn,
                    f"WITH hits AS (SELECT DISTINCT ON (r.organization_id) r.organization_id, r.original FROM legacy_account_research r WHERE {tx_} "     # noqa: S608
                    f"ORDER BY r.organization_id, (r.kind='priority_outreach') DESC), "
                    f"named AS (SELECT o.id FROM organizations o WHERE {nm}), "
                    f"found AS (SELECT organization_id AS id FROM hits UNION SELECT id FROM named) "
                    f"SELECT o.id, o.display_name, o.country_code, o.segment, o.logo_url, h.original AS hit FROM found f JOIN organizations o ON o.id=f.id "
                    f"LEFT JOIN hits h ON h.organization_id=o.id "
                    f"WHERE ({where}) AND {focus} "
                    # the company whose name IS the search first, then names that start with it, then any name hit, then workbook-only hits
                    f"ORDER BY (ri_fold(o.display_name) = %s) DESC, (ri_fold(o.display_name) LIKE %s ESCAPE '\\') DESC, (o.id IN (SELECT id FROM named)) DESC, "
                    f"o.in_master_list DESC, o.display_name LIMIT 25",
                    [*txp, *nmp, *params, whole, like(whole)[1:]])
                items = []
                for r in rows:
                    o = r["hit"] or {}
                    field = next((k for k, v in o.items() if isinstance(v, str) and any(t.casefold() in v.casefold() for t in toks)), None)
                    items.append({"title": r["display_name"], "meta": " · ".join(x for x in (r["country_code"], r["segment"]) if x), "snippet": snippet(str(o.get(field, "")), toks) if field else "",
                                  "field": field, "link": f"/accounts/{r['id']}", "logo_url": r["logo_url"]})
                groups.append({"key": "accounts", "label": "Accounts and what your sheets say", "items": items})
                ev_w, ev_p = all_like("e.summary", toks)
                ew, ep = org_scope_sql(p, "e.subject_org_id")
                evs = qa(conn, f"SELECT e.id, e.summary, e.event_type, e.subject_org_id, coalesce(e.event_at, e.pub_at) AS at, o.display_name FROM events e LEFT JOIN organizations o ON o.id=e.subject_org_id "    # noqa: S608
                              f"WHERE {ev_w} AND {focus} AND (e.subject_org_id IS NULL OR ({ew})) AND (NOT %s OR (e.lane <> 'public' AND e.verification_status = 'verified')) ORDER BY at DESC NULLS LAST LIMIT 10", [*ev_p, *ep, target])
                groups.append({"key": "events", "label": "Verified events", "items": [{"title": e["summary"], "meta": f"{e['event_type']} · {e['display_name'] or 'unmatched'}", "snippet": "", "link": f"/accounts/{e['subject_org_id']}" if e["subject_org_id"] else "/feed?q=" + quote(" ".join(toks))} for e in evs]})
                if not target:
                    dw, dp = all_like(DOC_SEARCH_TEXT, toks)
                    docs = qa(conn, f"SELECT d.title, d.canonical_url, d.fetched_at, s.display_name FROM source_documents d JOIN sources s USING (source_id) WHERE {dw} ORDER BY d.fetched_at DESC LIMIT 10", dp)   # noqa: S608
                    groups.append({"key": "documents", "label": "Pages the platform has read", "items": [{"title": d["title"] or d["canonical_url"], "meta": d["display_name"], "snippet": "", "url": d["canonical_url"]} for d in docs]})
            if p.can("today.read") or p.can("explorer.read"):
                groups += [_tenders(conn, p, toks), _awards(conn, toks)]
            if p.can("accounts.read"):
                groups.append(_live_signals(conn, p, toks, focus))
            if p.can("competitors.read"):
                groups += _competitors(conn, toks)
            if p.can("contacts.read"):
                groups.append(_people(conn, p, toks))
            if not any(g["items"] for g in groups):
                groups.append(_similar(conn, p, toks, focus))
            if not target and (p.can("sources.read") or p.can("research.request")):
                vw, vp = all_like(CLAIM_SEARCH_TEXT, toks)
                if p.can("sources.read"):
                    vscope, vsp = "TRUE", []
                else:      # a seller sees claims on accounts they can see, and their own reports, never another seller's accounts
                    sw_, sp0 = org_scope_sql(p, "o.id")
                    vscope, vsp = f"((v.organization_id IS NOT NULL AND ({sw_})) OR (v.organization_id IS NULL AND v.requested_by=%s))", [*sp0, p.email]
                vs = qa(conn, f"SELECT v.url, v.claimed_text, v.status, o.display_name FROM verification_requests v LEFT JOIN organizations o ON o.id=v.organization_id WHERE {vw} AND {vscope} ORDER BY v.created_at DESC LIMIT 10", [*vp, *vsp])    # noqa: S608
                groups.append({"key": "verifications", "label": "Claims being verified", "items": [{"title": v["claimed_text"] or v["url"], "meta": f"{v['display_name'] or 'unmatched'} · {v['status']}", "snippet": "", "url": v["url"]} for v in vs]})
            sg_w, sg_p = all_like("(id || ' ' || coalesce(grp,'') || ' ' || signal || ' ' || coalesce(how_to_spot,'') || ' ' || coalesce(who_to_contact,'') || ' ' || coalesce(check_it_is_real,'') || ' ' || coalesce(window_note,''))", toks)
            sigs = qa(conn, f"SELECT id AS rule_id, grp, signal, strength, how_to_spot, who_to_contact, check_it_is_real FROM legacy_signals WHERE {sg_w} ORDER BY id LIMIT 15", sg_p)    # noqa: S608
            groups.append({"key": "signals", "label": "Signals (the 64 rules)", "items": [{"title": f"{s['rule_id']}  {s['signal']}", "meta": f"{s['grp']} · strength {s['strength']}", "snippet": snippet(" ".join(filter(None, [s["how_to_spot"], s["who_to_contact"], s["check_it_is_real"]])), toks), "link": "/library?tab=signals&q=" + quote(" ".join(toks))} for s in sigs]})
            sw, sp_ = all_like("(s.display_name || ' ' || coalesce(s.provider,'') || ' ' || coalesce(s.canonical_domain,'') || ' ' || s.source_id || ' ' || coalesce(s.config->>'url','') || ' ' || array_to_string(s.signal_rule_ids,' ') || ' ' || coalesce(s.licence_notes,''))", toks)
            srcs = qa(conn, f"SELECT s.source_id, s.display_name, s.source_tier, s.status, s.config->>'url' AS url, s.canonical_domain FROM sources s WHERE {sw} ORDER BY s.source_tier, s.display_name LIMIT 15", sp_)    # noqa: S608
            kbh = kb.search(toks, conn=conn)
            groups.append({"key": "sources", "label": "Sources, URLs and feeds", "items": [{"title": s["display_name"], "meta": f"{s['source_tier']} · {s['status']}", "snippet": s["url"] or s["canonical_domain"] or "", "link": "/library?tab=sources&q=" + quote(" ".join(toks))} for s in srcs]})
        groups.append({"key": "kb", "label": "Knowledge base", "items": [{"title": h["doc_title"], "meta": "", "snippet": snippet(h["text"], toks, 260), "link": f"/knowledge/{h['doc']}"} for h in kbh]})
        groups = [g for g in groups if g["items"]]
        return {"query": q, "groups": groups, "total": sum(len(g["items"]) for g in groups)}

    # ------------------------------------------------------------ library
    @app.get("/api/library/signals")
    def lib_signals(request: Request, q: str = Query("", max_length=120), group: str = "", status: str = "", p: Principal = Depends(require("today.read"))):
        toks = tokens(q)
        w, wp = all_like("(l.id || ' ' || coalesce(l.grp,'') || ' ' || l.signal || ' ' || coalesce(l.how_to_spot,'') || ' ' || coalesce(l.who_to_contact,'') || ' ' || coalesce(l.check_it_is_real,''))", toks) if toks else ("TRUE", [])
        with tx(request) as conn:
            rows = qa(conn,
                f"SELECT l.id AS rule_id, l.grp, l.signal, l.strength, l.fresh_for_days, l.window_note, l.how_to_spot, l.who_to_contact, l.check_it_is_real, l.pairs_best_with, l.stop_effect, "     # noqa: S608
                f"coalesce(v.status,'defined_not_activated') AS status, v.version, "
                f"(SELECT coalesce(array_agg(s.display_name ORDER BY s.display_name), '{{}}') FROM sources s WHERE l.id = ANY(s.signal_rule_ids)) AS fed_by "
                f"FROM legacy_signals l LEFT JOIN LATERAL (SELECT status, version FROM signal_rule_versions r WHERE r.rule_id=l.id ORDER BY created_at DESC LIMIT 1) v ON TRUE "
                f"WHERE ({w}) AND (%s='' OR l.grp=%s) AND (%s='' OR coalesce(v.status,'defined_not_activated')=%s) ORDER BY l.ordinal", [*wp, group, group, status, status])
            groups = [r["grp"] for r in qa(conn, "SELECT DISTINCT grp, min(ordinal) AS o FROM legacy_signals GROUP BY grp ORDER BY o")]
            # the directory's squares: verdict, check-first questions, play, live count and (for people who read accounts) the measured outcome
            from ..signal_directory import enrich
            measured = p.can("accounts.read")
            enrich(conn, p, rows, outcomes=measured)
            return {"items": rows, "groups": groups, "outcomes": {"days": 365, "settle_days": 60, "follow_days": 60, "min_companies": 10} if measured else None}

    @app.get("/api/library/urls")
    def lib_urls(request: Request, q: str = Query("", max_length=120), limit: int = Query(80, le=300), p: Principal = Depends(require("accounts.read"))):
        toks = tokens(q)
        with tx(request) as conn:
            where, params = org_scope_sql(p, "o.id")
            uw, up = all_like("v.value", toks) if toks else ("TRUE", [])
            rows = qa(conn,
                f"SELECT DISTINCT ON (v.value) v.value AS url, v.key AS field, o.display_name, o.id, substring(v.value from '^https?://(?:www\\.)?([^/]+)') AS domain "   # noqa: S608
                f"FROM legacy_account_research r JOIN organizations o ON o.id=r.organization_id, LATERAL jsonb_each_text(r.original) v "
                f"WHERE v.value ~* '^https?://' AND v.key NOT ILIKE '%%linkedin%%' AND v.value NOT ILIKE '%%linkedin.com%%' AND ({where}) AND ({uw}) ORDER BY v.value LIMIT %s", [*params, *up, limit * 3])
            domains: dict[str, int] = {}
            for r in rows:
                domains[r["domain"]] = domains.get(r["domain"], 0) + 1
            items = [{"url": r["url"], "domain": r["domain"], "field": r["field"], "organization": r["display_name"], "organization_id": str(r["id"])} for r in rows][:limit]
            top = sorted(domains.items(), key=lambda kv: -kv[1])[:25]
            feeds = qa(conn, "SELECT s.source_id, s.display_name, s.source_tier, s.status, s.collection_method, s.config->>'url' AS url, s.config->>'url_basis' AS basis, s.canonical_domain "
                             "FROM sources s WHERE s.config->>'url' IS NOT NULL ORDER BY s.source_tier, s.display_name")
            return {"items": items, "domains": [{"domain": d, "count": c} for d, c in top], "feeds": feeds, "linkedin_excluded": True}

    # ------------------------------------------------------------ knowledge base (signed, short-lived links)
    @app.get("/api/kb")
    def kb_list(request: Request, p: Principal = Depends(require("today.read"))):
        with tx(request) as conn:
            return {"items": [{"id": k, "title": v["title"], "blurb": v["blurb"], "source": v["source"], "available": kb.available(k, conn), "meta": kb.stored(conn, k),
                               "built_in": kb.is_md(k)} for k, v in kb.DOCS.items()]}

    @app.post("/api/kb/{doc_id}/link")
    def kb_link(doc_id: str, request: Request, p: Principal = Depends(require("today.read"))):
        with tx(request) as conn:
            ok = kb.available(doc_id, conn)
        if not ok:
            raise HTTPException(404, "document not loaded")
        return {"url": f"/kb/view/{doc_id}?t=" + kb.sign_link(kb.link_secret(request.app.state.settings), doc_id, p.user_id), "expires_in": kb.LINK_TTL_S}

    @app.get("/kb/view/{doc_id}", response_class=HTMLResponse, include_in_schema=False)
    def kb_view(doc_id: str, t: str, request: Request):
        with tx(request) as conn:
            ok = kb.available(doc_id, conn)
            doc = kb.read_doc(doc_id, conn) if ok else ""
        if not ok or not kb.verify_link(kb.link_secret(request.app.state.settings), t, doc_id):
            raise HTTPException(404, "not found")
        return HTMLResponse(doc, headers={"Content-Security-Policy": kb.KB_CSP, "X-Frame-Options": "SAMEORIGIN", "Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


def register_kb_admin(app: FastAPI) -> None:
    from ..audit import audit

    def tx(request: Request):
        return request.app.state.db.tx()

    @app.post("/api/admin/kb/{doc_id}")
    async def kb_upload(doc_id: str, request: Request, file: UploadFile = File(...), p: Principal = Depends(require("admin.sources"))):
        if doc_id not in kb.DOCS:
            raise HTTPException(404, "unknown document")
        if kb.is_md(doc_id):
            raise HTTPException(400, "this document is kept in the code repository and changes with each release; it cannot be uploaded")
        raw = await file.read(2_500_001)
        if len(raw) > 2_500_000:
            raise HTTPException(400, "file is larger than 2.5 MB")
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise HTTPException(400, "file must be UTF-8 HTML") from exc
        if "<html" not in text[:2000].lower() and "<!doctype html" not in text[:200].lower():
            raise HTTPException(400, "this does not look like an HTML document")
        sha = hashlib.sha256(raw).hexdigest()
        with tx(request) as conn:
            conn.execute("INSERT INTO kb_documents(doc_id, html, sha256, size_bytes, uploaded_by) VALUES (%s,%s,%s,%s,%s) "
                         "ON CONFLICT (doc_id) DO UPDATE SET html=EXCLUDED.html, sha256=EXCLUDED.sha256, size_bytes=EXCLUDED.size_bytes, uploaded_by=EXCLUDED.uploaded_by, uploaded_at=now()",
                         (doc_id, text, sha, len(raw), p.email))
            audit(conn, actor=p.email, operation="kb_upload", record_type="kb_document", record_id=doc_id, detail={"bytes": len(raw), "sha256": sha})
        return {"doc_id": doc_id, "bytes": len(raw), "sha256": sha}
