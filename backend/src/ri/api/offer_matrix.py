"""Offer matrix (build 7; LG 13–14): candidate offers scored 1–5 by several people, with the research behind each score, and a USP check
per candidate (ri/usp_check.py: research, tracked competitors and our proof library, matched by search words).

Each person scores a candidate on six criteria. The page shows per criterion the average, the spread (highest less lowest: 2 or more means
the scorers disagree and should talk) and how many scored, and each score's note and the research answers it cites. Strategic fit is the
filter that comes first (LG 13): a candidate averaging under 3 on it is set aside, whatever its other scores. The value is the average of
the other five; for time to result and client effort, 5 means fast and little effort, so a higher value is always better. Quotes show only
from conversations with accounts the reader may see. Plain arithmetic, no AI. It feeds the entry-offer workshop (Decision 14)."""
from __future__ import annotations

import json
from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from pydantic import BaseModel, Field

from .. import offers, usp_check
from ..access import Principal, org_scope_sql
from ..audit import audit
from ..db import q1, qa
from .auth import require
from .profiles import _uuid

CRITERIA: list[tuple[str, str, str]] = [
    ("strategic_fit", "Strategic fit", "5: fits where the company is going and what we want to be known for"),
    ("dream_outcome", "Dream outcome", "5: the result the buyer wants most"),
    ("likelihood", "Likelihood of success", "5: the buyer believes it will work for them"),
    ("time_delay", "Time to result", "5: they see a result quickly"),
    ("client_effort", "Client effort", "5: little work on the buyer's side"),
    ("usp", "How unique it is", "5: nobody else offers it this way"),
]
KEYS = [k for k, _, _ in CRITERIA]
VALUE_KEYS = KEYS[1:]
STRATEGY_MIN = 3.0          # under this on strategic fit, a candidate is set aside (LG 13)
DISAGREE = 2                # a spread of 2 or more: the scorers should talk

Criterion = Literal["strategic_fit", "dream_outcome", "likelihood", "time_delay", "client_effort", "usp"]


class Ref(BaseModel):
    conversation_id: str
    question_key: str = Field(min_length=1, max_length=40)


class ScoreIn(BaseModel):
    score: int | None = Field(default=None, ge=1, le=5)      # null: take my score back
    note: str | None = Field(default=None, max_length=600)
    evidence: list[Ref] = Field(default_factory=list, max_length=10)


class ScoresIn(BaseModel):
    scores: dict[Criterion, ScoreIn]


class TermsIn(BaseModel):
    terms: list[str] = Field(default_factory=list, max_length=usp_check.MAX_TERMS)     # empty: back to the linked offer's words


class CandidateIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    offer_key: str | None = Field(default=None, max_length=60)


def _offer_names() -> dict[str, str]:
    d = offers.load()
    return {**{k: v["name"] for k, v in d["offers"].items()}, **{k: v["name"] for k, v in d["entry_offers"].items()}}


def _avg(xs: list[int]) -> float | None:
    return round(sum(xs) / len(xs), 2) if xs else None


def summarize(cands: list[dict[str, Any]], scores: list[dict[str, Any]], me: str, quotes: dict[tuple[str, str], dict[str, Any] | None],
              people: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """Per candidate and criterion: average, spread, how many scored and every score; the strategic filter and the value. Best first."""
    names = _offer_names()
    people = people or {}
    by: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for s in scores:
        by.setdefault(str(s["candidate_id"]), {}).setdefault(s["criterion"], []).append(s)
    out = []
    for c in cands:
        cid = str(c["id"])
        crit: dict[str, Any] = {}
        mine: dict[str, Any] = {}
        scorers: set[str] = set()
        for k in KEYS:
            rows = sorted(by.get(cid, {}).get(k, []), key=lambda r: r["scorer"])
            xs = [int(r["score"]) for r in rows]
            entries = []
            for r in rows:
                scorers.add(r["scorer"])
                refs = r["evidence"] or []
                shown = [quotes[(x["conversation_id"], x["question_key"])] for x in refs if quotes.get((x["conversation_id"], x["question_key"]))]
                entries.append({"scorer": r["scorer"], "name": people.get(r["scorer"]) or r["scorer"], "score": int(r["score"]), "note": r["note"], "evidence": shown, "hidden": len(refs) - len(shown)})
                if r["scorer"] == me:          # my own citations, with their text where I may still see it
                    mine[k] = {"score": int(r["score"]), "note": r["note"],
                               "evidence": [quotes.get((x["conversation_id"], x["question_key"])) or {**x, "text": None} for x in refs]}
            spread = (max(xs) - min(xs)) if xs else None
            crit[k] = {"avg": _avg(xs), "spread": spread, "n": len(xs), "disagree": spread is not None and spread >= DISAGREE, "scores": entries}
        sf = crit["strategic_fit"]["avg"]
        status = "not_scored" if sf is None else "passes" if sf >= STRATEGY_MIN else "set_aside"
        vals = [crit[k]["avg"] for k in VALUE_KEYS if crit[k]["avg"] is not None]
        out.append({"id": cid, "name": c["name"], "description": c["description"], "offer_key": c["offer_key"],
                    "offer_name": names.get(c["offer_key"] or ""), "created_by": c["created_by"], "status": status,
                    "value": round(sum(vals) / len(vals), 2) if vals else None, "value_complete": len(vals) == len(VALUE_KEYS),
                    "scorers": len(scorers), "criteria": crit, "mine": mine})
    order = {"passes": 0, "not_scored": 1, "set_aside": 2}
    out.sort(key=lambda x: (order[x["status"]], -(x["value"] or 0), x["name"].lower()))
    return out


def _quotes(conn: Any, p: Principal, refs: set[tuple[str, str]]) -> dict[tuple[str, str], dict[str, Any] | None]:
    """The cited research answers the reader may see: the sentence kept word for word, else the start of the answer."""
    if not refs:
        return {}
    where, params = org_scope_sql(p, "c.organization_id")
    rows = qa(conn, f"""
        SELECT a.conversation_id::text AS conversation_id, a.question_key, a.quote, left(a.answer, 300) AS answer, a.tags, a.theme,
               c.audience_group, c.held_at, o.display_name AS company
        FROM research_answers a JOIN research_conversations c ON c.id = a.conversation_id LEFT JOIN organizations o ON o.id = c.organization_id
        WHERE (a.conversation_id::text || '|' || a.question_key) = ANY(%s) AND ({where})""",      # noqa: S608
              [[f"{a}|{b}" for a, b in refs], *params])
    return {(r["conversation_id"], r["question_key"]): {**{k: r[k] for k in ("conversation_id", "question_key", "audience_group", "held_at",
                                                                                "company", "theme")},
                                                         "text": r["quote"] or r["answer"], "word_for_word": bool(r["quote"]), "tags": list(r["tags"])}
            for r in rows}


def register(app: FastAPI) -> None:
    def tx(request: Request):
        return request.app.state.db.tx()

    def candidate(conn: Any, cid: str) -> dict[str, Any]:
        c = q1(conn, "SELECT * FROM offer_candidates WHERE id=%s AND archived_at IS NULL", (_uuid(cid),))
        if not c:
            raise HTTPException(404, "not found")
        return c

    def check_offer(key: str | None) -> str | None:
        key = (key or "").strip() or None
        if key and key not in _offer_names():
            raise HTTPException(422, "not an offer or entry offer in offers.yaml")
        return key

    @app.get("/api/offer-matrix")
    def matrix(request: Request, p: Principal = Depends(require("draft.create"))):
        with tx(request) as conn:
            cands = qa(conn, "SELECT * FROM offer_candidates WHERE archived_at IS NULL")
            scores = qa(conn, "SELECT * FROM offer_scores WHERE candidate_id = ANY(%s::uuid[])", ([str(c["id"]) for c in cands],)) if cands else []
            refs = {(x["conversation_id"], x["question_key"]) for s in scores for x in (s["evidence"] or [])}
            people = {r["email"]: r["name"] for r in qa(conn, "SELECT email, display_name AS name FROM users WHERE email = ANY(%s)",
                                                       (list({s["scorer"] for s in scores}),))} if scores else {}
            items = summarize(cands, scores, p.email, _quotes(conn, p, refs), people)
            data = usp_check.load(conn, p) if cands else None
            raw = {str(c["id"]): c for c in cands}
            for it in items:
                it["usp_check"] = usp_check.check(data, raw[it["id"]], it["criteria"]["usp"]["avg"])
        return {"criteria": [{"key": k, "label": label, "hint": hint} for k, label, hint in CRITERIA], "strategy_min": STRATEGY_MIN,
                "disagree": DISAGREE, "candidates": items, "offers": [{"key": k, "name": v} for k, v in _offer_names().items()],
                "can_manage": p.can("forecast.manage")}

    @app.post("/api/offer-matrix/candidates")
    def add_candidate(body: CandidateIn, request: Request, p: Principal = Depends(require("draft.create"))):
        with tx(request) as conn:
            if q1(conn, "SELECT 1 FROM offer_candidates WHERE lower(btrim(name))=lower(btrim(%s)) AND archived_at IS NULL", (body.name,)):
                raise HTTPException(409, "a candidate with this name is already on the matrix")
            row = q1(conn, "INSERT INTO offer_candidates(name, description, offer_key, created_by) VALUES (%s,%s,%s,%s) RETURNING id",
                     (body.name.strip(), (body.description or "").strip() or None, check_offer(body.offer_key), p.email))
            audit(conn, actor=p.email, operation="offer_candidate_added", record_type="offer_candidate", record_id=str(row["id"]),
                  detail={"name": body.name.strip()})
            return {"id": str(row["id"])}

    @app.put("/api/offer-matrix/candidates/{cid}")
    def edit_candidate(cid: str, body: CandidateIn, request: Request, p: Principal = Depends(require("draft.create"))):
        with tx(request) as conn:
            c = candidate(conn, cid)
            if c["created_by"] != p.email and not p.can("forecast.manage"):
                raise HTTPException(403, "only who added it or sales leadership")
            if q1(conn, "SELECT 1 FROM offer_candidates WHERE lower(btrim(name))=lower(btrim(%s)) AND archived_at IS NULL AND id<>%s", (body.name, c["id"])):
                raise HTTPException(409, "a candidate with this name is already on the matrix")
            conn.execute("UPDATE offer_candidates SET name=%s, description=%s, offer_key=%s, updated_at=now() WHERE id=%s",
                         (body.name.strip(), (body.description or "").strip() or None, check_offer(body.offer_key), c["id"]))
            audit(conn, actor=p.email, operation="offer_candidate_edited", record_type="offer_candidate", record_id=str(c["id"]),
                  detail={"from": {"name": c["name"], "description": c["description"], "offer_key": c["offer_key"]},
                          "to": {"name": body.name.strip(), "description": body.description, "offer_key": body.offer_key}})
            return {"ok": True}

    @app.put("/api/offer-matrix/candidates/{cid}/terms")
    def set_terms(cid: str, body: TermsIn, request: Request, p: Principal = Depends(require("draft.create"))):
        """The words the USP check searches by. Who added the candidate, or sales leadership."""
        with tx(request) as conn:
            c = candidate(conn, cid)
            if c["created_by"] != p.email and not p.can("forecast.manage"):
                raise HTTPException(403, "only who added it or sales leadership")
            terms = usp_check.clean_terms(body.terms)
            conn.execute("UPDATE offer_candidates SET usp_terms=%s, updated_at=now() WHERE id=%s", (terms, c["id"]))
            audit(conn, actor=p.email, operation="offer_usp_terms_set", record_type="offer_candidate", record_id=str(c["id"]),
                  detail={"from": list(c.get("usp_terms") or []), "to": terms})
            return {"terms": terms}

    @app.delete("/api/offer-matrix/candidates/{cid}")
    def archive_candidate(cid: str, request: Request, p: Principal = Depends(require("draft.create"))):
        with tx(request) as conn:
            c = candidate(conn, cid)
            if c["created_by"] != p.email and not p.can("forecast.manage"):
                raise HTTPException(403, "only who added it or sales leadership")
            conn.execute("UPDATE offer_candidates SET archived_at=now() WHERE id=%s", (c["id"],))     # scores stay with it
            audit(conn, actor=p.email, operation="offer_candidate_archived", record_type="offer_candidate", record_id=str(c["id"]), detail={"name": c["name"]})
            return {"ok": True}

    @app.put("/api/offer-matrix/candidates/{cid}/scores")
    def score(cid: str, body: ScoresIn, request: Request, p: Principal = Depends(require("draft.create"))):
        with tx(request) as conn:
            c = candidate(conn, cid)
            refs = {(_uuid(r.conversation_id), r.question_key) for s in body.scores.values() for r in s.evidence}
            # a new citation must be an answer I may see; one already on my score stays even if the account has since moved out of my view
            kept = {(x["conversation_id"], x["question_key"]) for r in qa(conn, "SELECT evidence FROM offer_scores WHERE candidate_id=%s AND scorer=%s",
                                                                            (c["id"], p.email)) for x in (r["evidence"] or [])}
            if refs - kept - set(_quotes(conn, p, refs - kept)):
                raise HTTPException(422, "a cited research answer does not exist or is not visible to you")
            for k, s in body.scores.items():
                if s.score is None:
                    conn.execute("DELETE FROM offer_scores WHERE candidate_id=%s AND scorer=%s AND criterion=%s", (c["id"], p.email, k))
                    continue
                ev = json.dumps([{"conversation_id": _uuid(r.conversation_id), "question_key": r.question_key} for r in s.evidence])
                conn.execute("INSERT INTO offer_scores(candidate_id, scorer, criterion, score, note, evidence) VALUES (%s,%s,%s,%s,%s,%s) "
                             "ON CONFLICT (candidate_id, scorer, criterion) DO UPDATE SET score=EXCLUDED.score, note=EXCLUDED.note, "
                             "evidence=EXCLUDED.evidence, updated_at=now()",
                             (c["id"], p.email, k, s.score, (s.note or "").strip() or None, ev))
            audit(conn, actor=p.email, operation="offer_scored", record_type="offer_candidate", record_id=str(c["id"]),
                  detail={k: s.score for k, s in body.scores.items()})
            return {"ok": True}

    @app.get("/api/offer-matrix/quotes")
    def quotes(request: Request, q: str = Query("", max_length=80), p: Principal = Depends(require("draft.create"))):
        """Research answers to cite: those with a sentence kept word for word or a value anchor, newest first, from visible accounts."""
        where, params = org_scope_sql(p, "c.organization_id")
        like = f"%{q.strip()}%"
        with tx(request) as conn:
            rows = qa(conn, f"""
                SELECT a.conversation_id::text AS conversation_id, a.question_key, coalesce(a.quote, left(a.answer, 300)) AS text,
                       a.quote IS NOT NULL AS word_for_word, a.tags, a.theme, c.audience_group, c.held_at, o.display_name AS company
                FROM research_answers a JOIN research_conversations c ON c.id = a.conversation_id
                LEFT JOIN organizations o ON o.id = c.organization_id
                WHERE (a.quote IS NOT NULL OR 'value_anchor' = ANY(a.tags)) AND ({where})
                  AND (%s = '' OR a.answer ILIKE %s OR coalesce(a.quote, '') ILIKE %s OR coalesce(a.theme, '') ILIKE %s OR coalesce(o.display_name, '') ILIKE %s)
                ORDER BY c.held_at DESC NULLS LAST, a.question_key LIMIT 30""",      # noqa: S608
                      [*params, q.strip(), like, like, like, like])
        return {"items": [{**r, "tags": list(r["tags"])} for r in rows]}
