"""Competitor tracker API. Reading needs competitors.read; changing the research needs competitors.manage (marketing, managers, analysts, admins);
naming a competitor on a deal needs competitors.record and the deal's account must be one the person may see. Every change is audited.
Where-we-meet-them lists only accounts inside the person's row scope; head-to-head returns counts, never deal names."""
from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, Response, UploadFile
from pydantic import BaseModel, Field

from .. import competitors as ct
from ..access import Principal, org_scope_sql
from ..audit import audit
from .auth import require

DATE = r"^\d{4}(-\d{2}(-\d{2})?)?$"


class MoveIn(BaseModel):
    date: str = Field(pattern=DATE)
    type: str = Field(pattern="^(" + "|".join(ct.MOVE_TYPES) + ")$")
    headline: str = Field(min_length=5, max_length=300)
    detail: str | None = Field(None, max_length=2000)
    sowhat: str | None = Field(None, max_length=1000)
    source: str = Field(pattern=r"^https://", max_length=1000)
    grade: str = Field(pattern="^(official|reported|estimate)$")
    impact: int = Field(ge=1, le=3)
    confirm: bool = False


class ReviewIn(BaseModel):
    status: str = Field(pattern="^(confirmed|dismissed)$")
    impact: int | None = Field(None, ge=1, le=3)
    sowhat: str | None = Field(None, max_length=1000)


class CardDecisionIn(BaseModel):
    state: str = Field(pattern="^(accepted|done|dismissed)$")
    outcome: str | None = Field(None, max_length=500)


class CardVoteIn(BaseModel):
    verdict: str = Field(pattern="^(useful|incorrect|duplicate|irrelevant|action_taken)$")
    note: str | None = Field(None, max_length=300)


class EntityIn(BaseModel):
    jurisdiction: str = Field(pattern="^(PL|GB)$")
    registry_id: str = Field(min_length=6, max_length=12, alias="registryId")
    role: str = Field("main", pattern="^(main|group)$")
    name: str | None = Field(None, max_length=300)
    model_config = {"populate_by_name": True}


class FilingReviewIn(BaseModel):
    action: str = Field(pattern="^(accept|reject)$")
    note: str | None = Field(None, max_length=500)


class BenchmarkIn(BaseModel):
    metric: str = Field(pattern="^(revenue|headcount)$")
    value: float = Field(ge=0, le=1e15, allow_inf_nan=False)
    currency: str | None = Field(None, pattern="^[A-Z]{3}$")
    period_label: str = Field(min_length=2, max_length=60, alias="periodLabel")
    period_end: date | None = Field(None, alias="periodEnd")
    scope: str = Field("unconfirmed", pattern="^(unconfirmed|standalone|group)$")
    basis: str | None = Field(None, max_length=300)
    confirmation: str = Field("provisional", pattern="^(provisional|confirmed)$")
    source: str = Field(min_length=2, max_length=300)
    model_config = {"populate_by_name": True}


class DismissIn(BaseModel):
    source: str = Field(min_length=3, max_length=200)


class DealCompetitorIn(BaseModel):
    competitor: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,59}$")
    role: str = Field("unknown", pattern="^(" + "|".join(ct.ROLES) + ")$")
    reason: str | None = Field(None, max_length=300)


class CertCheckIn(BaseModel):
    status: str = Field(pattern="^(" + "|".join(ct.CERT_STATUS) + ")$")
    cert_no: str | None = Field(None, max_length=80)
    cert_body: str | None = Field(None, max_length=120)
    expires_on: str | None = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    note: str | None = Field(None, max_length=300)


class SourceOffIn(BaseModel):
    status: str = Field(pattern="^(not_applicable|blocked|unsupported)$")
    reason: str = Field(min_length=3, max_length=300)


class IdentityIn(BaseModel):
    action: str = Field(pattern="^(link|reject|reset)$")
    organization_id: UUID | None = None


class CandidatePromoteIn(BaseModel):
    origin: str | None = Field(default=None, pattern="^(PL|UA|EU|US)$")
    name: str | None = Field(default=None, min_length=2, max_length=120)


class CandidateDecisionIn(BaseModel):
    action: str = Field(pattern="^(reject|website)$")
    reason: str | None = Field(default=None, max_length=300)
    website: str | None = Field(default=None, max_length=300)


class CompetitorIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    origin: str = Field(pattern="^(PL|UA|EU|US)$")
    url: str = Field(pattern=r"^https://", max_length=300)


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60] or "firm"


def register(app: FastAPI) -> None:
    def tx(request: Request):
        return request.app.state.db.tx()

    def built_tracker(request: Request, response: Response, scope: str, args: list[Any], lang: str) -> dict[str, Any]:
        """``ct.tracker`` for this account scope and language, kept in ``ri.page_cache`` (two minutes; any change through the API empties
        it, and a worker's news shows within the two minutes). The build depends on nothing but the scope and the language, so people with
        the same scope share it. Moving between the competitor views (the tracker, each view's cut, a rival's page) reads it once.
        Returns a shallow copy: callers add top-level keys (``can``, ``waiting``) for one person."""
        from ..page_cache import cache
        key = ("competitors.tracker", scope, tuple(str(a) for a in args), lang)
        db = request.app.state.db

        def load() -> dict[str, Any]:
            with db.tx() as conn:
                return ct.tracker(conn, scope, args, lang=lang)
        data, how = cache.get_or_load(key, load)          # older than two minutes: answered at once, read again in the background
        response.headers["X-Page-Cache"] = how
        return dict(data)

    @app.get("/api/competitors")
    def tracker(request: Request, response: Response, lang: str = Query("en", pattern="^(en|pl)$"),
                view: str | None = Query(None, pattern="^(changed|map|deals|patterns|method|review)$"), p: Principal = Depends(require("competitors.read"))):
        """The whole tracker; with ``view``, only what that seller view reads (ct.VIEWS): the same build, every firm cut to its fields."""
        scope, args = org_scope_sql(p, "o.id")
        data = built_tracker(request, response, scope, args, lang)
        data["can"] = {"manage": p.can("competitors.manage"), "record": p.can("competitors.record")}
        if p.can("competitors.manage") and not data.get("empty"):
            with tx(request) as conn:
                data["waiting"] = conn.execute("SELECT count(*) AS n FROM competitor_moves WHERE status='candidate'").fetchone()["n"]
        return ct.view_of(data, view) if view and not data.get("empty") else data

    @app.get("/api/competitors/{key}/page")
    def rival_page(key: str, request: Request, response: Response, lang: str = Query("en", pattern="^(en|pl)$"), p: Principal = Depends(require("competitors.read"))):
        """One rival's page: the tracker's entry for the firm (or for us), our own entry and the few lists the page reads. The same build as
        GET /api/competitors, sent for one firm: about 13 KB instead of the whole tracker."""
        scope, args = org_scope_sql(p, "o.id")
        data = built_tracker(request, response, scope, args, lang)
        if data.get("empty"):
            raise HTTPException(404, "no competitors loaded")
        firm = next((c for c in data["competitors"] if c["key"] == key), None)
        if firm is None and data["us"]["key"] != key:
            raise HTTPException(404, "no such firm")
        return {"asOf": data["asOf"], "seedAsOf": data["seedAsOf"], "us": data["us"], "competitors": [firm] if firm else [],
                "moveTypes": data["moveTypes"], "headToHead": {"min_decided": data["headToHead"].get("min_decided")},
                "certRegisters": data["certRegisters"], "regulatoryLabels": data["regulatoryLabels"],
                "can": {"manage": p.can("competitors.manage"), "record": p.can("competitors.record")}}

    # ------------------------------------------------------------------ discovery (ri/competitor_discovery.py, Phase 5.1)
    @app.get("/api/competitors/candidates")
    def candidates(request: Request, status: str | None = Query(None, pattern="^(new|qualified|review|rejected|promoted|known)$"),
                   limit: int = Query(100, ge=1, le=200), offset: int = Query(0, ge=0, le=100_000), p: Principal = Depends(require("competitors.manage"))):
        """Firms we do not track yet, found in what we already hold, with where they were seen and what their homepage says; and per source,
        how many firms it found and what became of them. Database only."""
        from .. import competitor_discovery as cd
        with tx(request) as conn:
            return {**cd.listing(conn, status=status, limit=limit, offset=offset), "yield": cd.yield_by_source(conn), "recall": cd.recall(conn),
                    "search": cd.search_summary(conn, datetime.now(timezone.utc))}

    @app.post("/api/competitors/candidates/{cid:int}/promote")
    def promote_candidate(cid: int, body: CandidatePromoteIn, request: Request, p: Principal = Depends(require("competitors.manage"))):
        from fastapi.responses import JSONResponse

        from .. import competitor_discovery as cd
        try:
            with tx(request) as conn:
                out = cd.promote(conn, cid, actor=p.email, origin=body.origin, name=body.name)
                audit(conn, actor=p.email, operation="competitor_added", record_type="competitor", record_id=out["key"], after={**out, "candidate": cid})
                return out
        except cd.Refused as exc:
            return JSONResponse({"detail": exc.message}, status_code=exc.status)

    @app.post("/api/competitors/candidates/{cid:int}")       # digits only: a firm keyed "candidates" keeps its own routes
    def decide_candidate(cid: int, body: CandidateDecisionIn, request: Request, p: Principal = Depends(require("competitors.manage"))):
        from fastapi.responses import JSONResponse

        from .. import competitor_discovery as cd
        try:
            with tx(request) as conn:
                out = cd.decide(conn, cid, action=body.action, actor=p.email, reason=body.reason, website=body.website)
                audit(conn, actor=p.email, operation=f"competitor_candidate_{body.action}", record_type="competitor_candidate", record_id=str(cid),
                      after=body.model_dump())
                return out
        except cd.Refused as exc:
            return JSONResponse({"detail": exc.message}, status_code=exc.status)

    @app.get("/api/competitors/freshness")
    def freshness(request: Request, firms: str = Query("all", max_length=80), p: Principal = Depends(require("competitors.read"))):
        """When each collector last looked at each firm, what is late or failing, what waits for review, and whether this person may
        press "Check now" (ri/competitor_freshness.py)."""
        from .. import competitor_freshness as cf
        with tx(request) as conn:
            return cf.freshness(conn, p.can("research.request"), firms)          # firms: all (default), none, or one firm's key

    @app.post("/api/competitors/{key}/refresh")
    def refresh(key: str, request: Request, p: Principal = Depends(require("competitors.read"))):
        from fastapi.responses import JSONResponse

        from .. import competitor_freshness as cf
        if not p.can("research.request"):
            raise HTTPException(403, "checking a firm now needs research.request")
        try:
            with tx(request) as conn:
                return cf.refresh(conn, key, p.email)
        except cf.Refused as exc:
            headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after else None
            return JSONResponse({"detail": exc.message, "code": exc.code}, status_code=exc.status, headers=headers)

    @app.get("/api/competitors/overview")
    def overview(request: Request, lang: str = Query("en", pattern="^(en|pl)$"), p: Principal = Depends(require("competitors.read"))):
        """The precomputed overview (firms by tier and origin, confirmed moves and the latest that change something for us, Clutch prices of
        the closest firms, check coverage, movers). Never built on a read: answers the last copy with dataAsOf and stale (a rebuild is queued
        by the scheduler when inputs change). Firm-level public facts only. ``can``: what this person may do on the Competitors page."""
        from .. import competitor_readmodel as rm
        with tx(request) as conn:
            out = rm.overview(conn, can_manage=p.can("competitors.manage"), lang=lang)
        return {**out, "can": {"manage": p.can("competitors.manage"), "record": p.can("competitors.record")}}

    @app.get("/api/competitors/list")
    def firm_list(request: Request, cursor: str | None = Query(None, max_length=600), limit: int = Query(50, ge=1, le=200),
                  tier: int | None = Query(None, ge=1, le=3), origin: str | None = Query(None, pattern="^(PL|UA|EU|US)$"),
                  q: str | None = Query(None, max_length=80), late: bool | None = None, sort: str = Query("name", pattern="^(name|overlap)$"),
                  lang: str = Query("en", pattern="^(en|pl)$"), p: Principal = Depends(require("competitors.read"))):
        """One page of tracked firms (stable order: tier, then name or overlap), keyset-paginated with ``nextCursor``; filters by tier, origin,
        name and late checks."""
        from .. import competitor_readmodel as rm
        with tx(request) as conn:
            try:
                return rm.firms(conn, cursor=cursor, limit=limit, tier=tier, origin=origin, q=q, late=late, sort=sort, lang=lang)
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc

    @app.get("/api/competitors/operations")
    def operations(request: Request, days: int = Query(30), p: Principal = Depends(require("competitors.manage"))):
        """For the people who keep competitor intelligence running (ri/competitor_ops.py): coverage per source and the firms with late,
        failing or partial checks (read model); per-check runs over the last ``days`` (7 or 30): finished, failed, retried, typical and
        slowest time, last problem; and, for people who see costs (admin.costs), this and last month's competitor spend from the budget
        ledger next to the capped gauge. Database only."""
        from datetime import datetime, timezone

        from .. import competitor_ops as co
        if days not in co.WINDOW_DAYS:
            raise HTTPException(422, f"days must be one of {co.WINDOW_DAYS}")
        with tx(request) as conn:
            return co.operations(conn, now=datetime.now(timezone.utc), days=days, with_spend=p.can("admin.costs"))

    @app.get("/api/competitors/record")
    def our_record(request: Request, p: Principal = Depends(require("competitors.read"))):
        """Our record against each rival, for the Competitors home: deals met, won and lost and the win rate (shown only after enough decided
        deals), with the firm's name. Counts only, no deal or account names, no reasons. Read live: three small counting queries."""
        with tx(request) as conn:
            h = ct.head_to_head(conn)
            keys = list(h["by_competitor"])
            names = {r["key"]: r["name"] for r in conn.execute("SELECT key, name FROM competitors WHERE key = ANY(%s) AND retired_at IS NULL AND NOT is_us",
                                                                (keys,)).fetchall()}
        return {"byCompetitor": {k: {f: v[f] for f in ("met", "won", "lost", "win_rate")} for k, v in h["by_competitor"].items() if k in names},
                "names": names, "minDecided": h["min_decided"], "can": {"record": p.can("competitors.record")}}

    @app.get("/api/competitors/clients")
    def their_clients(request: Request, p: Principal = Depends(require("competitors.read"))):
        """Accounts of ours that a rival names as a client in its own case studies, with the rival, the page, and the account's own live,
        verified buying signals (those first). Only accounts the person may see."""
        from .. import competitor_cases as cc
        scope, args = org_scope_sql(p, "o.id")
        with tx(request) as conn:
            return cc.their_clients(conn, scope, args)

    @app.get("/api/competitors/pressure")
    def pressure(request: Request, lang: str = Query("en", pattern="^(en|pl)$"), p: Principal = Depends(require("competitors.read"))):
        """Each rival that names one of the person's accounts or had trouble in the last 180 days: a pressure score (0-100) with its parts
        and the confirmed, sourced moves behind it, its named clients on our list, how many show a buying signal of their own, the top
        three of those, and a one-line reason (ri/competitor_pressure.py). Only accounts the person may see are counted or named."""
        from .. import competitor_pressure as cp
        scope, args = org_scope_sql(p, "o.id")
        with tx(request) as conn:
            return cp.pressure(conn, scope, args, lang=lang)

    @app.get("/api/competitors/segments")
    def segments(request: Request, p: Principal = Depends(require("competitors.read"))):
        """Demand (your accounts with their own buying signals) against supply (rivals' case studies) by sector and market, and
        white-space hypotheses. Demand only for roles that can read accounts, and only within their account scope. DB only."""
        from .. import market_segments as ms
        demand = p.can("accounts.read")
        scope, args = org_scope_sql(p, "o.id") if demand else ("FALSE", [])
        with tx(request) as conn:
            return ms.matrix(conn, scope, args, with_demand=demand)

    @app.get("/api/competitors/journeys")
    def journeys(request: Request, p: Principal = Depends(require("competitors.read"))):
        """Growth journeys from filed accounts only: each rival's full-year revenue path, its class against stated thresholds, and cohorts
        by starting revenue band with the firms that did not grow as well as those that did. Public filings only; DB only."""
        from .. import growth_journeys as gj
        with tx(request) as conn:
            return gj.journeys(conn)

    @app.get("/api/competitors/{key}/journey")
    def journey(key: str, request: Request, p: Principal = Depends(require("competitors.read"))):
        """One rival's path and the confirmed moves dated inside it. The moves are listed beside the path, not as its cause."""
        from .. import growth_journeys as gj
        with tx(request) as conn:
            out = gj.journey(conn, key)
        if out is None:
            raise HTTPException(404, "no such competitor")
        return out

    @app.get("/api/competitors/cards")
    def cards(request: Request, state: str | None = Query("open", pattern="^(open|proposed|accepted|done|dismissed|expired|all)$"),
              key: str | None = Query(None, pattern=r"^[a-z0-9][a-z0-9-]{1,59}$"), limit: int = Query(50, ge=1, le=200),
              p: Principal = Depends(require("competitors.read"))):
        """Intelligence cards from confirmed moves: what changed, evidence, why it matters, unknowns, one next action, owner, state.
        The account a card names is shown only inside the reader's account scope. Reading never calls out and never writes."""
        from .. import competitor_cards as cc
        scope, args = org_scope_sql(p, "k.organization_id")
        with tx(request) as conn:
            return {**cc.cards(conn, scope, args, reviewer=p.email, state=None if state == "all" else state, key=key, limit=limit),
                    "canDecide": p.can("competitors.manage") or p.can("competitors.record")}

    @app.get("/api/competitors/cards/quality")
    def cards_quality(request: Request, p: Principal = Depends(require("competitors.manage"))):
        from .. import competitor_cards as cc
        with tx(request) as conn:
            return cc.quality(conn)

    @app.post("/api/competitors/cards/{card_id}/decision")
    def card_decision(card_id: UUID, body: CardDecisionIn, request: Request, p: Principal = Depends(require("competitors.read"))):
        """Accept (you become owner), close with what was done, or dismiss. Changes only the card: no outreach, no CRM write."""
        if not (p.can("competitors.manage") or p.can("competitors.record")):
            raise HTTPException(403, "not allowed")
        from .. import competitor_cards as cc
        with tx(request) as conn:
            try:
                diff = cc.decide(conn, str(card_id), state=body.state, actor=p.email, outcome=body.outcome)
            except KeyError:
                raise HTTPException(404, "no such card")
            except cc.CardError as e:
                raise HTTPException(422, str(e))
            audit(conn, actor=p.email, operation="competitor_card_decided", record_type="competitor_card", record_id=str(card_id),
                  before=diff["before"], after={**diff["after"], "outcome": body.outcome})
        return {"ok": True}

    @app.post("/api/competitors/cards/{card_id}/feedback")
    def card_feedback(card_id: UUID, body: CardVoteIn, request: Request, p: Principal = Depends(require("competitors.read"))):
        from .. import competitor_cards as cc
        with tx(request) as conn:
            try:
                cc.vote(conn, str(card_id), verdict=body.verdict, reviewer=p.email, note=body.note)
            except KeyError:
                raise HTTPException(404, "no such card")
        return {"ok": True}

    @app.get("/api/competitors/{key}/axes")
    def axes(key: str, request: Request, p: Principal = Depends(require("competitors.read"))):
        """This firm's score axes in full (ri/competitor_axes.py): each axis's value, formula version, weights, the inputs it used and the
        ones it could not use. From the read model; firm-level public facts only. 404 until the read model has the firm."""
        from .. import competitor_readmodel as rm
        with tx(request) as conn:
            out = rm.axes_of(conn, key)
        if out is None:
            raise HTTPException(404, "no axes for this competitor yet")
        return out

    @app.get("/api/competitors/{key}/cases")
    def cases(key: str, request: Request, p: Principal = Depends(require("competitors.read"))):
        """Every case study of this firm that was read: client, industry, country, what was built, technologies and languages, with the
        page and when it was read. A client that is one of our accounts is named only when the person may see that account."""
        from .. import competitor_cases as cc
        scope, args = org_scope_sql(p, "o.id")
        with tx(request) as conn:
            if not conn.execute("SELECT 1 FROM competitors WHERE key=%s", (key,)).fetchone():
                raise HTTPException(404, "no such competitor")
            return cc.for_firm(conn, key, scope, args)

    @app.get("/api/competitors/{key}/observations")
    def observations(key: str, request: Request, predicate: str | None = Query(None, pattern=r"^[a-z][a-z0-9_.]{1,59}$"),
                     limit: int = Query(100, ge=1, le=200), before: int | None = Query(None, ge=1), p: Principal = Depends(require("competitors.read"))):
        """The dated history behind this firm's profile facts (ri/competitor_observations.py), newest first: value, unit, as-of date at the
        source's precision, when it was read, source, grade, completeness and how it was recorded. Public firm facts only."""
        from .. import competitor_observations as co
        with tx(request) as conn:
            if not conn.execute("SELECT 1 FROM competitors WHERE key=%s AND NOT is_us", (key,)).fetchone():
                raise HTTPException(404, "no such competitor")
            return co.history(conn, key, predicate=predicate, limit=limit, before=before)

    # ------------------------------------------------------------------ financials (ri/competitor_financials.py, Phase 4)
    @app.get("/api/competitors/financials/peers")
    def financial_peers(request: Request, metric: str = Query("revenue"), year: int = Query(..., ge=2000, le=2100),
                        scope: str = Query("standalone", pattern="^(standalone|consolidated)$"), currency: str = Query("PLN", pattern="^(PLN|GBP)$"),
                        p: Principal = Depends(require("competitors.read"))):
        """One figure across firms for one year, scope and currency, from accepted full-year filings of each firm's own company: the
        distribution (quartiles), each firm's figure, what was left out and why, and coverage. With the restricted permission, where our own
        confirmed figure would sit (never part of the distribution)."""
        from .. import competitor_financials as fin
        with tx(request) as conn:
            try:
                out = fin.peers(conn, metric=metric, year=year, scope=scope, currency=currency)
            except fin.FinancialsError as exc:
                raise HTTPException(422, str(exc)) from exc
            if p.can("benchmark.internal"):
                out["internal"] = fin.benchmark_position(conn, out)
            return out

    @app.get("/api/competitors/financials/queue")
    def financial_queue(request: Request, limit: int = Query(100, ge=1, le=500), p: Principal = Depends(require("competitors.read"))):
        """Annual statements the Polish register lists as filed for a firm's own company that nobody has uploaded yet, newest first; filings
        read but waiting for a person's review (oldest first); and whether UK accounts can be read (they need COMPANIES_HOUSE_API_KEY)."""
        from .. import competitor_financials as fin
        with tx(request) as conn:
            return fin.queue(conn, limit=limit)

    @app.post("/api/competitors/financials/{filing_id}/review")
    def financial_review(filing_id: int, body: FilingReviewIn, request: Request, p: Principal = Depends(require("competitors.manage"))):
        """Accept a filing waiting for review (its figures then count in comparisons) or reject one (kept, never used). Audited."""
        from datetime import datetime, timezone

        from .. import competitor_financials as fin
        with tx(request) as conn:
            try:
                out = fin.review(conn, filing_id, action=body.action, actor=p.email, note=body.note, now=datetime.now(timezone.utc))
            except KeyError as exc:
                raise HTTPException(404, "no such filing") from exc
            except fin.FinancialsError as exc:
                raise HTTPException(409, str(exc)) from exc
            audit(conn, actor=p.email, operation=f"competitor_filing_{body.action}", record_type="competitor_filing", record_id=str(filing_id),
                  detail={"note": body.note, "status": out["status"]})
        return out

    @app.get("/api/competitors/{key}/financials")
    def financials(key: str, request: Request, p: Principal = Depends(require("competitors.read"))):
        """A firm's registered companies, every filing read (with each figure's column, unit, line and checks), the accepted series with
        year-on-year change, margins and growth where periods match, and what the register lists as filed but not read yet. Public filings only."""
        from .. import competitor_financials as fin
        with tx(request) as conn:
            if not conn.execute("SELECT 1 FROM competitors WHERE key=%s AND NOT is_us", (key,)).fetchone():
                raise HTTPException(404, "no such competitor")
            return fin.history(conn, key)

    @app.post("/api/competitors/{key}/financials/upload")
    def financial_upload(key: str, request: Request, file: UploadFile = File(...), p: Principal = Depends(require("competitors.manage"))):
        """Upload the structured annual statement (e-sprawozdanie XML, the signed .xades file, or a ZIP of either) a Polish company filed,
        as downloaded from the register's document viewer. It is read on the spot, checked, and stored as figures; the file itself is not
        kept, only its SHA-256. A statement whose sums do not add up waits for review. Audited."""
        from datetime import datetime, timezone

        from .. import competitor_financials as fin
        from ..financials_pl import MAX_BYTES, StatementError
        data = file.file.read(MAX_BYTES + 1)
        with tx(request) as conn:
            try:
                out = fin.upload(conn, key, data, filename=file.filename, actor=p.email, now=datetime.now(timezone.utc))
            except KeyError as exc:
                raise HTTPException(404, "no such competitor") from exc
            except (StatementError, fin.FinancialsError) as exc:
                raise HTTPException(422, str(exc)) from exc
            audit(conn, actor=p.email, operation="competitor_filing_upload", record_type="competitor", record_id=key,
                  detail={"filing_id": out["id"], "krs": out["krs"], "period_end": out["periodEnd"], "status": out["status"], "duplicate": out["duplicate"]})
        return out

    @app.post("/api/competitors/{key}/entities")
    def add_entity(key: str, body: EntityIn, request: Request, p: Principal = Depends(require("competitors.manage"))):
        """Record a registered company behind a firm (its own, or another of its group). One company belongs to one firm. Audited."""
        from .. import competitor_financials as fin
        with tx(request) as conn:
            try:
                out = fin.add_entity(conn, key, body.jurisdiction, body.registry_id, role=body.role, actor=p.email, name=body.name)
            except KeyError as exc:
                raise HTTPException(404, "no such competitor") from exc
            except fin.FinancialsError as exc:
                raise HTTPException(409 if "already recorded" in str(exc) else 422, str(exc)) from exc
            audit(conn, actor=p.email, operation="competitor_entity_added", record_type="competitor", record_id=key, detail=out)
        return out

    @app.delete("/api/competitors/{key}/entities/{entity_id}")
    def retire_entity(key: str, entity_id: int, request: Request, p: Principal = Depends(require("competitors.manage"))):
        """Retire a company from a firm (its filings stay). Audited."""
        from .. import competitor_financials as fin
        with tx(request) as conn:
            if not fin.retire_entity(conn, key, entity_id):
                raise HTTPException(404, "no such company for this firm")
            audit(conn, actor=p.email, operation="competitor_entity_retired", record_type="competitor", record_id=key, detail={"entity_id": entity_id})
        return {"key": key, "entityId": entity_id, "retired": True}

    @app.get("/api/internal/benchmark")
    def internal_benchmark(request: Request, p: Principal = Depends(require("benchmark.internal"))):
        """Our own figures (restricted): never seeded, never in a peer distribution."""
        from .. import competitor_financials as fin
        with tx(request) as conn:
            return {"items": fin.benchmark(conn)}

    @app.put("/api/internal/benchmark")
    def set_internal_benchmark(body: BenchmarkIn, request: Request, p: Principal = Depends(require("benchmark.internal"))):
        """Record our own figure with its period, scope, basis, source and whether it is confirmed; the previous one for the metric is
        retired. Audited without the value."""
        from decimal import Decimal

        from .. import competitor_financials as fin
        with tx(request) as conn:
            try:
                bid = fin.set_benchmark(conn, metric=body.metric, value=Decimal(str(body.value)), currency=body.currency, period_label=body.period_label,
                                        period_end=body.period_end, scope=body.scope, basis=body.basis,
                                        confirmation=body.confirmation, source=body.source, actor=p.email)
            except fin.FinancialsError as exc:
                raise HTTPException(422, str(exc)) from exc
            audit(conn, actor=p.email, operation="internal_benchmark_set", record_type="internal_benchmark", record_id=str(bid),
                  detail={"metric": body.metric, "scope": body.scope, "confirmation": body.confirmation})
        return {"id": bid}

    @app.get("/api/competitors/{key}/jobs")
    def jobs(key: str, request: Request, status: str | None = Query(None, pattern="^(open|closed)$"), limit: int = Query(100, ge=1, le=200),
             p: Principal = Depends(require("competitors.read"))):
        """This firm's adverts from its own job board (ri/competitor_hiring.py), newest first: posted, first and last seen, closed dates, and
        whether an open advert was missing from the last listing (it closes after a second). Public adverts only."""
        from .. import competitor_hiring as ch
        with tx(request) as conn:
            if not conn.execute("SELECT 1 FROM competitors WHERE key=%s AND NOT is_us", (key,)).fetchone():
                raise HTTPException(404, "no such competitor")
            return ch.history(conn, key, status=status, limit=limit)

    @app.get("/api/competitors/{key}/presence")
    def presence(key: str, request: Request, p: Principal = Depends(require("competitors.read"))):
        scope, args = org_scope_sql(p, "o.id")
        with tx(request) as conn:
            row = conn.execute("SELECT key, name, profile FROM competitors WHERE key=%s", (key,)).fetchone()
            if not row:
                raise HTTPException(404, "no such competitor")
            pres = ct.presence(conn, [{"key": row["key"], "name": row["name"], **row["profile"]}], scope, args, key=key)
            return pres[key]

    @app.get("/api/competitors/sources")
    def source_plan(request: Request, check: str | None = Query(None, pattern="^(homepage|news|sitemap|feed|careers|clutch|krs|ch|aws|cases|gdelt)$"),
                    status: str | None = Query(None, pattern="^(active|missing|not_applicable|blocked|unsupported)$"),
                    p: Principal = Depends(require("competitors.manage"))):
        """The source plan (ri/competitor_sourceplan.py): for each firm and per-firm check, whether there is a source (active, missing,
        not_applicable, blocked, unsupported), why, whether a person set it, and the check's last success, completeness and failures."""
        from .. import competitor_sourceplan as sp
        from ..competitor_sources import GDELT_ON
        from ..competitor_watch import tracked
        with tx(request) as conn:
            return sp.matrix(conn, tracked(conn, lean=True), check=check, status=status, gdelt_on=GDELT_ON())

    @app.put("/api/competitors/{key}/sources/{check}")
    def source_off(key: str, check: str, body: SourceOffIn, request: Request, p: Principal = Depends(require("competitors.manage"))):
        """Switch one source off for one firm, with a reason: the collectors skip it; coverage counts it as switched off. Audited."""
        from .. import competitor_sourceplan as sp
        with tx(request) as conn:
            try:
                diff = sp.switch_off(conn, key, check, status=body.status, reason=body.reason, actor=p.email)
            except KeyError as exc:
                raise HTTPException(404, "no such competitor") from exc
            except sp.SourcePlanError as exc:
                raise HTTPException(422, str(exc)) from exc
            audit(conn, actor=p.email, operation="competitor_source_switched_off", record_type="competitor", record_id=key,
                  before=diff["before"], after=diff["after"], detail={"check": check, **diff["after"]})
        return {"key": key, "check": check, **diff["after"]}

    @app.delete("/api/competitors/{key}/sources/{check}")
    def source_on(key: str, check: str, request: Request, p: Principal = Depends(require("competitors.manage"))):
        """Undo a switch-off: the source is worked out from the profile again. Audited."""
        from .. import competitor_sourceplan as sp
        with tx(request) as conn:
            try:
                diff = sp.switch_on(conn, key, check)
            except KeyError as exc:
                raise HTTPException(404, "this source is not switched off") from exc
            audit(conn, actor=p.email, operation="competitor_source_switched_on", record_type="competitor", record_id=key,
                  before=diff["before"], after=None, detail={"check": check})
        return {"key": key, "check": check, "status": "derived"}

    @app.get("/api/competitors/identity")
    def identity(request: Request, status: str | None = Query(None, pattern="^(unlinked|linked|review|rejected)$"),
                 p: Principal = Depends(require("identity.manage"))):
        """Each tracked firm's link to its company in the company graph (ri/competitor_identity.py): status, reason, linked company and
        candidates waiting for review. Companies are named only when the person may see them; others are counted (hiddenCandidates)."""
        from .. import competitor_identity as ci
        scope, args = org_scope_sql(p, "o.id")
        with tx(request) as conn:
            return ci.queue(conn, scope, args, status=status)

    @app.post("/api/competitors/{key}/identity")
    def decide_identity(key: str, body: IdentityIn, request: Request, p: Principal = Depends(require("identity.manage"))):
        """A person's identity decision: link (this company is the firm), reject (the link or candidates are not this firm; never proposed
        again) or reset (undo: forget the decisions and let the daily pass look again). Audited with before and after."""
        from .. import competitor_identity as ci
        scope, args = org_scope_sql(p, "o.id")
        with tx(request) as conn:
            try:
                diff = ci.decide(conn, key, action=body.action, actor=p.email, organization_id=str(body.organization_id) if body.organization_id else None,
                                 scope=scope, args=args)
            except KeyError as exc:
                raise HTTPException(404, "no such competitor" if str(exc).strip("'") == key else "no such company") from exc
            except ci.IdentityError as exc:
                raise HTTPException(409 if "already linked" in str(exc) else 422, str(exc)) from exc
            audit(conn, actor=p.email, operation=f"competitor_identity_{body.action}", record_type="competitor", record_id=key,
                  before=diff["before"], after=diff["after"], detail={"organization_id": diff["after"]["organization_id"], "status": diff["after"]["status"]})
        return diff["after"]

    @app.post("/api/competitors")
    def add(body: CompetitorIn, request: Request, p: Principal = Depends(require("competitors.manage"))):
        key = _key(body.name)
        with tx(request) as conn:
            if conn.execute("SELECT 1 FROM competitors WHERE key=%s", (key,)).fetchone():
                raise HTTPException(409, "this firm is already tracked")
            ct.add_competitor(conn, key=key, name=body.name.strip(), origin=body.origin, url=body.url, actor=p.email)
            audit(conn, actor=p.email, operation="competitor_added", record_type="competitor", record_id=key, after=body.model_dump())
        return {"key": key}

    @app.patch("/api/competitors/{key}")
    def update(key: str, body: dict[str, Any], request: Request, p: Principal = Depends(require("competitors.manage"))):
        if len(str(body)) > 50_000:
            raise HTTPException(413, "too large")
        with tx(request) as conn:
            try:
                diff = ct.update_profile(conn, key, body, p.email)
            except KeyError:
                raise HTTPException(404, "no such competitor")
            except ct.InvalidChange as e:
                raise HTTPException(422, str(e))
            audit(conn, actor=p.email, operation="competitor_updated", record_type="competitor", record_id=key, before=diff["before"], after=diff["after"])
        return {"ok": True}

    @app.put("/api/competitors/{key}/certificates/{standard}")
    def check_certificate(key: str, standard: str, body: CertCheckIn, request: Request, p: Principal = Depends(require("competitors.manage"))):
        """Record what the public register shows for one certificate of one firm (IAF CertSearch, IASME); it overrides the firm's own claim."""
        with tx(request) as conn:
            try:
                ct.record_cert_check(conn, key, standard, body.status, p.email, cert_no=body.cert_no, cert_body=body.cert_body,
                                     expires_on=body.expires_on, note=body.note)
            except KeyError:
                raise HTTPException(404, "no such competitor")
            except ct.InvalidChange as e:
                raise HTTPException(422, str(e))
            audit(conn, actor=p.email, operation="competitor_cert_checked", record_type="competitor", record_id=key, after={"standard": standard, **body.model_dump()})
        return {"ok": True}

    @app.post("/api/competitors/{key}/moves")
    def add_move(key: str, body: MoveIn, request: Request, p: Principal = Depends(require("competitors.read"))):
        """Anyone who can read may suggest a move (it waits as a candidate); only competitors.manage may confirm it straight away."""
        confirm = body.confirm and p.can("competitors.manage")
        with tx(request) as conn:
            if not conn.execute("SELECT 1 FROM competitors WHERE key=%s", (key,)).fetchone():
                raise HTTPException(404, "no such competitor")
            try:
                mid = ct.add_move(conn, key, body.model_dump(), p.email, confirm=confirm)
            except ct.InvalidChange as e:
                raise HTTPException(422, str(e))
            audit(conn, actor=p.email, operation="competitor_move_added", record_type="competitor_move", record_id=mid, after={**body.model_dump(), "confirmed": confirm})
        return {"id": mid, "status": "confirmed" if confirm else "candidate"}

    @app.get("/api/competitors/moves/waiting")
    def waiting(request: Request, p: Principal = Depends(require("competitors.manage"))):
        with tx(request) as conn:
            return {"items": ct.moves_queue(conn), "bySource": ct.waiting_by_source(conn)}

    @app.post("/api/competitors/moves/dismiss")
    def dismiss_all(body: DismissIn, request: Request, p: Principal = Depends(require("competitors.manage"))):
        """Clears a backlog: every waiting candidate from one source is dismissed. Audited with the count."""
        with tx(request) as conn:
            n = ct.dismiss_from_source(conn, body.source, p.email)
            audit(conn, actor=p.email, operation="competitor_moves_dismissed", record_type="competitor_move", record_id=body.source[:100],
                  after={"source": body.source, "dismissed": n})
        return {"dismissed": n}

    @app.post("/api/competitors/moves/{move_id}/review")
    def review(move_id: str, body: ReviewIn, request: Request, p: Principal = Depends(require("competitors.manage"))):
        if not re.fullmatch(r"[0-9a-f-]{36}", move_id):
            raise HTTPException(404, "no such move")
        with tx(request) as conn:
            try:
                diff = ct.review_move(conn, move_id, status=body.status, actor=p.email, impact=body.impact, so_what=body.sowhat)
            except KeyError:
                raise HTTPException(404, "no such move")
            except ct.InvalidChange as e:
                raise HTTPException(422, str(e))
            audit(conn, actor=p.email, operation="competitor_move_reviewed", record_type="competitor_move", record_id=move_id, before=diff["before"], after=diff["after"])
        return {"ok": True}

    @app.get("/api/competitors/deals")
    def deals(request: Request, q: str | None = Query(None, max_length=80), p: Principal = Depends(require("competitors.record"))):
        """Deals this person may see, with the competitors already named on them: the list sellers pick from on the Head-to-head tab."""
        scope, args = org_scope_sql(p, "co.organization_id")
        with tx(request) as conn:
            rows = conn.execute(
                f"SELECT d.crm_id, d.title, d.status, d.stage_name, coalesce(array_agg(dc.competitor_key) FILTER (WHERE dc.competitor_key IS NOT NULL), '{{}}') AS named "
                f"FROM crm_deals d LEFT JOIN crm_organizations co ON co.crm_id=d.crm_org_id LEFT JOIN deal_competitors dc ON dc.crm_deal_id=d.crm_id "
                f"WHERE ({scope}) AND (%s::text IS NULL OR d.title ILIKE '%%' || %s || '%%') GROUP BY d.crm_id ORDER BY d.update_time DESC NULLS LAST LIMIT 50",
                [*args, q, q]).fetchall()
            return {"items": [{"id": r["crm_id"], "title": r["title"], "status": r["status"], "stage": r["stage_name"], "competitors": list(r["named"])} for r in rows]}

    @app.put("/api/competitors/deals/{crm_deal_id}")
    def record(crm_deal_id: int, body: DealCompetitorIn, request: Request, p: Principal = Depends(require("competitors.record"))):
        scope, args = org_scope_sql(p, "co.organization_id")
        with tx(request) as conn:
            if not conn.execute(f"SELECT 1 FROM crm_deals d LEFT JOIN crm_organizations co ON co.crm_id=d.crm_org_id WHERE d.crm_id=%s AND ({scope})",
                                [crm_deal_id, *args]).fetchone():
                raise HTTPException(404, "no such deal in your accounts")
            if not conn.execute("SELECT 1 FROM competitors WHERE key=%s AND NOT is_us", (body.competitor,)).fetchone():
                raise HTTPException(422, "not a tracked competitor")
            ct.record_deal_competitor(conn, crm_deal_id, body.competitor, body.role, body.reason, p.email)
            audit(conn, actor=p.email, operation="deal_competitor_recorded", record_type="crm_deal", record_id=str(crm_deal_id), after=body.model_dump())
        return {"ok": True}

    @app.delete("/api/competitors/deals/{crm_deal_id}/{competitor}")
    def unrecord(crm_deal_id: int, competitor: str, request: Request, p: Principal = Depends(require("competitors.record"))):
        scope, args = org_scope_sql(p, "co.organization_id")
        with tx(request) as conn:
            if not conn.execute(f"SELECT 1 FROM crm_deals d LEFT JOIN crm_organizations co ON co.crm_id=d.crm_org_id WHERE d.crm_id=%s AND ({scope})",
                                [crm_deal_id, *args]).fetchone():
                raise HTTPException(404, "no such deal in your accounts")
            conn.execute("DELETE FROM deal_competitors WHERE crm_deal_id=%s AND competitor_key=%s", (crm_deal_id, competitor))
            audit(conn, actor=p.email, operation="deal_competitor_removed", record_type="crm_deal", record_id=str(crm_deal_id), after={"competitor": competitor})
        return {"ok": True}
