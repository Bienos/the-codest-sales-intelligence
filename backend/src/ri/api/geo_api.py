"""AI Search & Brand Intelligence API (/api/geo; spec 9-10; GEO-011..016). See ri/aisearch and docs/product/geo-ai-search.md.

Every route needs ``geo.read``; changes need ``geo.manage``; approving a panel, a prompt or an action needs ``geo.approve``. While the
module is switched off (RI_GEO_ENABLED) only /api/geo/status answers; everything else is 404, so nothing is reachable by accident.
Paid collection additionally needs RI_GEO_PAID_RUNS_ENABLED, provider keys, prices and a monthly cap (ri/aisearch/providers.status).
"""
from __future__ import annotations

import csv
import io
from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field

from ..access import Principal
from ..aisearch import collect as C
from ..aisearch import extract as X
from ..aisearch import metrics as M
from ..aisearch import opportunities as O
from ..aisearch import providers as P
from ..aisearch import registry as R
from ..audit import audit
from ..db import q1, qa
from .auth import require

Relation = Literal["explicit", "conditional", "comparison", "negative", "incidental"]


class Surface(BaseModel):
    provider: str
    mode: str = "natural_search"


class BatchIn(BaseModel):
    panel_id: str
    surfaces: list[Surface] = Field(min_length=1, max_length=8)
    repetitions: int = Field(3, ge=1, le=10)
    purpose: Literal["benchmark", "manual_test", "smoke"] = "benchmark"
    confirm_usd: float | None = Field(None, ge=0)


class PromptIn(BaseModel):
    kind: Literal["commercial", "branded", "comparison", "employer", "discovery"]
    text: str = Field(min_length=8, max_length=1000)
    language: str = Field("en", max_length=8)
    market: str = Field("europe", max_length=40)
    cluster: str = Field("unclustered", max_length=60)
    persona: str | None = Field(None, max_length=60)
    sector: str | None = Field(None, max_length=60)
    service: str | None = Field(None, max_length=60)
    stage: str | None = Field(None, max_length=60)
    comparison_targets: list[str] = Field(default_factory=list, max_length=5)
    ranking_intent: bool = False
    provenance: str = Field("manual", max_length=200)


class VersionIn(BaseModel):
    text: str | None = Field(None, min_length=8, max_length=1000)
    language: str | None = Field(None, max_length=8)
    market: str | None = Field(None, max_length=40)
    cluster: str | None = Field(None, max_length=60)
    persona: str | None = Field(None, max_length=60)
    sector: str | None = Field(None, max_length=60)
    service: str | None = Field(None, max_length=60)
    stage: str | None = Field(None, max_length=60)
    ranking_intent: bool | None = None


class StatusIn(BaseModel):
    status: Literal["approved", "rejected", "retired", "proposed"]


class PanelIn(BaseModel):
    key: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,40}$")
    kind: Literal["benchmark", "branded", "comparison", "employer", "discovery"]
    prompt_version_ids: list[str] = Field(min_length=1, max_length=500)
    description: str | None = Field(None, max_length=500)
    cadence: Literal["manual", "weekly", "monthly"] = "manual"


class ReviewIn(BaseModel):
    brand_id: str
    mentioned: bool
    relation: Relation | None = None
    rank: int | None = Field(None, ge=1, le=50)
    note: str | None = Field(None, max_length=1000)


class GenerateIn(BaseModel):
    batch_id: str


class ActionPatch(BaseModel):
    status: Literal["proposed", "reviewed", "approved", "planned", "in_progress", "implemented", "measuring", "closed", "rejected"]
    note: str | None = Field(None, max_length=2000)
    assignee: str | None = Field(None, max_length=200)


def register(app: FastAPI) -> None:
    def tx(request: Request):
        return request.app.state.db.tx()

    def st(request: Request) -> Any:
        s = request.app.state.settings
        if not s.geo_enabled:
            raise HTTPException(404, "AI search intelligence is switched off")
        return s

    def latest_batch(conn, kind: str = "benchmark") -> str | None:
        r = q1(conn, "SELECT b.id FROM geo_batches b JOIN geo_panels p ON p.id=b.panel_id WHERE b.status='complete' AND p.kind=%s "
                     "ORDER BY (b.purpose='benchmark') DESC, b.finished_at DESC NULLS LAST LIMIT 1", (kind,))
        return str(r["id"]) if r else None

    def batch_or_404(conn, batch_id: str | None, kind: str = "benchmark") -> str | None:
        if batch_id:
            if not q1(conn, "SELECT 1 FROM geo_batches WHERE id=%s", (batch_id,)):
                raise HTTPException(404, "batch not found")
            return batch_id
        return latest_batch(conn, kind)

    def bad(exc: Exception) -> HTTPException:
        return HTTPException(422, str(exc))

    # ------------------------------------------------------------------------------------------------------------------------- status
    @app.get("/api/geo/status")
    def geo_status(request: Request, p: Principal = Depends(require("geo.read"))):
        s = request.app.state.settings
        out: dict[str, Any] = {"enabled": s.geo_enabled}
        if not s.geo_enabled:
            return out
        with tx(request) as conn:
            out.update(paid_runs_enabled=s.geo_paid_runs_enabled, schedule_enabled=s.geo_schedule_enabled, schedule_blocked=C.schedule_ready(s),
                       monthly_cap_usd=s.geo_monthly_cap_usd, spend=C.spend(conn), providers=P.all_status(s),
                       can_manage=p.can("geo.manage"), can_approve=p.can("geo.approve"), metrics=M.METRICS,
                       versions={"extractor": X.VERSION, "metrics": M.METRIC_VERSION, "adapters": P.ADAPTER_VERSION, "normalizer": C.NORMALIZER_VERSION})
        return out

    # ------------------------------------------------------------------------------------------------------------------------- overview
    @app.get("/api/geo/overview")
    def geo_overview(request: Request, batch_id: str | None = None, provider: str | None = None, market: str | None = None,
                     language: str | None = None, cluster: str | None = None, p: Principal = Depends(require("geo.read"))):
        st(request)
        with tx(request) as conn:
            bid = batch_or_404(conn, batch_id)
            batches = qa(conn, "SELECT b.id, b.status, b.purpose, b.synthetic, b.created_at, b.finished_at, p.key AS panel_key, p.version AS panel_version "
                               "FROM geo_batches b JOIN geo_panels p ON p.id=b.panel_id WHERE b.status='complete' ORDER BY b.finished_at DESC LIMIT 30")
            if not bid:
                return {"batch": None, "batches": batches, "metrics": None}
            seg = {"market": market, "language": language, "cluster": cluster}
            res = M.compute(conn, bid, provider=provider, segment=seg)
            b = M.context(conn, bid)
            trend = qa(conn, "SELECT b.id AS batch_id, b.finished_at, s.metric, s.value, s.ci_low, s.ci_high, s.suppressed FROM geo_metric_snapshots s "
                             "JOIN geo_batches b ON b.id=s.batch_id WHERE s.metric IN ('cav','recommendation_rate','visibility','share_of_voice') "
                             "AND s.stratum->>'provider'=%s AND s.stratum->>'brand'=%s AND b.panel_id=%s AND s.extractor_version=%s "
                             "ORDER BY b.finished_at", (provider or "all", b["target"]["id"] if b["target"] else "", b["batch"]["panel_id"], X.VERSION))
            filters = qa(conn, "SELECT DISTINCT v.market, v.language, v.cluster FROM geo_runs r JOIN geo_prompt_versions v ON v.id=r.prompt_version_id "
                               "WHERE r.batch_id=%s", (bid,))
            return {"batch": {**{k: b["batch"][k] for k in ("id", "status", "purpose", "synthetic", "created_at", "finished_at", "panel_key",
                                                             "panel_version", "report_cohort", "repetitions")}, "progress": C.progress(conn, bid)},
                    "target": b["target"], "metrics": res, "trend": trend, "batches": batches,
                    "filters": {k: sorted({f[k] for f in filters if f[k]}) for k in ("market", "language", "cluster")},
                    "providers": sorted({r["provider"] for r in qa(conn, "SELECT c.provider FROM geo_runs r JOIN geo_provider_configs c "
                                                                         "ON c.id=r.provider_config_id WHERE r.batch_id=%s GROUP BY 1", (bid,))})}

    # ------------------------------------------------------------------------------------------------------------------------- batches
    @app.get("/api/geo/batches")
    def geo_batches(request: Request, p: Principal = Depends(require("geo.read"))):
        st(request)
        with tx(request) as conn:
            rows = qa(conn, "SELECT b.*, p.key AS panel_key, p.version AS panel_version FROM geo_batches b JOIN geo_panels p ON p.id=b.panel_id "
                            "ORDER BY b.created_at DESC LIMIT 100")
            for r in rows:
                r["progress"] = C.progress(conn, str(r["id"]))
            return {"batches": rows}

    @app.get("/api/geo/batches/{batch_id}")
    def geo_batch(batch_id: str, request: Request, p: Principal = Depends(require("geo.read"))):
        st(request)
        with tx(request) as conn:
            b = q1(conn, "SELECT b.*, p.key AS panel_key, p.version AS panel_version FROM geo_batches b JOIN geo_panels p ON p.id=b.panel_id WHERE b.id=%s",
                   (batch_id,))
            if not b:
                raise HTTPException(404, "batch not found")
            b["progress"] = C.progress(conn, batch_id)
            b["surfaces"] = qa(conn, "SELECT id, provider, surface, mode, model_id FROM geo_provider_configs WHERE id = ANY(%s::uuid[])",
                               ([str(x) for x in b["provider_config_ids"]],))
            b["errors"] = qa(conn, "SELECT r.status, r.error_class, r.error, count(*) n FROM geo_runs r WHERE r.batch_id=%s AND r.error IS NOT NULL "
                                   "GROUP BY 1,2,3 ORDER BY n DESC LIMIT 20", (batch_id,))
            return b

    @app.post("/api/geo/batches/estimate")
    def geo_estimate(body: BatchIn, request: Request, p: Principal = Depends(require("geo.read"))):
        s = st(request)
        with tx(request) as conn:
            try:
                return C.estimate(conn, s, panel_id=body.panel_id, surfaces=[x.model_dump() for x in body.surfaces], repetitions=body.repetitions)
            except C.CollectError as exc:
                raise bad(exc)

    @app.post("/api/geo/batches")
    def geo_submit(body: BatchIn, request: Request, p: Principal = Depends(require("geo.manage"))):
        s = st(request)
        with tx(request) as conn:
            try:
                return C.submit(conn, s, p.email, panel_id=body.panel_id, surfaces=[x.model_dump() for x in body.surfaces], repetitions=body.repetitions,
                                purpose=body.purpose, confirm_usd=body.confirm_usd)
            except C.CollectError as exc:
                raise bad(exc)

    @app.post("/api/geo/batches/{batch_id}/cancel")
    def geo_cancel(batch_id: str, request: Request, p: Principal = Depends(require("geo.manage"))):
        st(request)
        with tx(request) as conn:
            try:
                return {"runs_canceled": C.cancel(conn, batch_id, p.email)}
            except C.CollectError as exc:
                raise bad(exc)

    # ------------------------------------------------------------------------------------------------------------------------- prompts & panels
    @app.get("/api/geo/prompts")
    def geo_prompts(request: Request, kind: str | None = None, status: str | None = None, p: Principal = Depends(require("geo.read"))):
        st(request)
        with tx(request) as conn:
            rows = qa(conn, "SELECT p.id, p.code, p.kind, p.status, p.provenance, p.decided_by, p.decided_at, v.id AS version_id, v.version, v.text, "
                            "v.language, v.market, v.cluster, v.persona, v.sector, v.service, v.stage, v.branded, v.comparison_targets, v.ranking_intent, "
                            "v.priority, v.priority_inputs FROM geo_prompts p JOIN LATERAL (SELECT * FROM geo_prompt_versions WHERE prompt_id=p.id "
                            "ORDER BY version DESC LIMIT 1) v ON true WHERE (%s::text IS NULL OR p.kind=%s) AND (%s::text IS NULL OR p.status=%s) "
                            "ORDER BY p.code", (kind, kind, status, status))
            return {"prompts": rows}

    @app.get("/api/geo/prompts/{prompt_id}")
    def geo_prompt(prompt_id: str, request: Request, p: Principal = Depends(require("geo.read"))):
        st(request)
        with tx(request) as conn:
            pr = q1(conn, "SELECT * FROM geo_prompts WHERE id=%s", (prompt_id,))
            if not pr:
                raise HTTPException(404, "prompt not found")
            pr["versions"] = qa(conn, "SELECT * FROM geo_prompt_versions WHERE prompt_id=%s ORDER BY version DESC", (prompt_id,))
            pr["panels"] = qa(conn, "SELECT pn.id, pn.key, pn.version, pn.status, v.version AS prompt_version FROM geo_panel_members m "
                                    "JOIN geo_panels pn ON pn.id=m.panel_id JOIN geo_prompt_versions v ON v.id=m.prompt_version_id WHERE v.prompt_id=%s",
                              (prompt_id,))
            return pr

    @app.post("/api/geo/prompts")
    def geo_prompt_create(body: PromptIn, request: Request, p: Principal = Depends(require("geo.manage"))):
        st(request)
        with tx(request) as conn:
            try:
                d = body.model_dump()
                return R.create_prompt(conn, p.email, kind=d.pop("kind"), text=d.pop("text"), provenance=d.pop("provenance"), **d)
            except R.RegistryError as exc:
                raise bad(exc)

    @app.post("/api/geo/prompts/{prompt_id}/versions")
    def geo_prompt_version(prompt_id: str, body: VersionIn, request: Request, p: Principal = Depends(require("geo.manage"))):
        st(request)
        with tx(request) as conn:
            try:
                return {"version_id": R.new_version(conn, prompt_id, p.email, body.model_dump(exclude_none=True))}
            except R.RegistryError as exc:
                raise bad(exc)

    @app.post("/api/geo/prompts/{prompt_id}/status")
    def geo_prompt_status(prompt_id: str, body: StatusIn, request: Request, p: Principal = Depends(require("geo.manage"))):
        st(request)
        if body.status in ("approved", "rejected") and not p.can("geo.approve"):
            raise HTTPException(403, "missing permission geo.approve")
        with tx(request) as conn:
            try:
                R.set_prompt_status(conn, prompt_id, body.status, p.email)
            except R.RegistryError as exc:
                raise HTTPException(404, str(exc))
            return {"status": body.status}

    @app.get("/api/geo/panels")
    def geo_panels(request: Request, p: Principal = Depends(require("geo.read"))):
        st(request)
        with tx(request) as conn:
            return {"panels": qa(conn, "SELECT pn.*, (SELECT count(*) FROM geo_panel_members m WHERE m.panel_id=pn.id) AS prompts FROM geo_panels pn "
                                       "ORDER BY pn.key, pn.version DESC")}

    @app.get("/api/geo/panels/{panel_id}")
    def geo_panel(panel_id: str, request: Request, p: Principal = Depends(require("geo.read"))):
        st(request)
        with tx(request) as conn:
            pn = q1(conn, "SELECT * FROM geo_panels WHERE id=%s", (panel_id,))
            if not pn:
                raise HTTPException(404, "panel not found")
            pn["members"] = R.panel_members(conn, panel_id)
            return pn

    @app.post("/api/geo/panels")
    def geo_panel_create(body: PanelIn, request: Request, p: Principal = Depends(require("geo.manage"))):
        st(request)
        with tx(request) as conn:
            try:
                return {"panel_id": R.create_panel(conn, p.email, key=body.key, kind=body.kind, prompt_version_ids=body.prompt_version_ids,
                                                   description=body.description, cadence=body.cadence)}
            except R.RegistryError as exc:
                raise bad(exc)

    @app.post("/api/geo/panels/{panel_id}/approve")
    def geo_panel_approve(panel_id: str, request: Request, p: Principal = Depends(require("geo.approve"))):
        st(request)
        with tx(request) as conn:
            try:
                return R.approve_panel(conn, panel_id, p.email)
            except R.RegistryError as exc:
                raise bad(exc)

    @app.post("/api/geo/panels/{panel_id}/retire")
    def geo_panel_retire(panel_id: str, request: Request, p: Principal = Depends(require("geo.approve"))):
        st(request)
        with tx(request) as conn:
            if not q1(conn, "SELECT 1 FROM geo_panels WHERE id=%s AND status='approved'", (panel_id,)):
                raise HTTPException(422, "only an approved panel can be retired")
            R.retire_panel(conn, panel_id, p.email)
            return {"status": "retired"}

    # ------------------------------------------------------------------------------------------------------------------------- answers
    @app.get("/api/geo/answers")
    def geo_answers(request: Request, batch_id: str | None = None, provider: str | None = None, brand_id: str | None = None, prompt: str | None = None,
                    relation: str | None = None, valid: bool | None = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                    p: Principal = Depends(require("geo.read"))):
        st(request)
        with tx(request) as conn:
            bid = batch_or_404(conn, batch_id)
            if not bid:
                return {"answers": [], "total": 0}
            where = ["r.batch_id=%s"]
            args: list[Any] = [bid]
            if provider:
                where.append("c.provider=%s")
                args.append(provider)
            if prompt:
                where.append("p.code=%s")
                args.append(prompt)
            if valid is not None:
                where.append("a.valid=%s")
                args.append(valid)
            if brand_id:
                where.append("EXISTS (SELECT 1 FROM geo_recommendations g WHERE g.answer_id=a.id AND g.brand_id=%s AND g.extractor_version=%s"
                             + (" AND g.relation=%s)" if relation else ")"))
                args += [brand_id, X.VERSION] + ([relation] if relation else [])
            w = " AND ".join(where)
            base = (" FROM geo_answers a JOIN geo_runs r ON r.id=a.run_id JOIN geo_prompt_versions v ON v.id=r.prompt_version_id "
                    "JOIN geo_prompts p ON p.id=v.prompt_id JOIN geo_provider_configs c ON c.id=r.provider_config_id WHERE " + w)
            total = q1(conn, "SELECT count(*) n" + base, args)["n"]
            rows = qa(conn, "SELECT a.id, a.status, a.valid, a.invalid_reason, left(a.text, 280) AS excerpt, a.actual_model, a.search_used, a.observed_at, "
                            "r.repetition, p.code AS prompt, v.text AS prompt_text, v.market, v.language, v.cluster, c.provider, c.mode, "
                            "(SELECT count(*) FROM geo_answer_sources x WHERE x.answer_id=a.id AND x.relation='cited') AS citations, "
                            "(SELECT coalesce(json_agg(json_build_object('brand_id', g.brand_id, 'key', b.key, 'name', b.name, 'relation', g.relation, "
                            "'rank', g.rank, 'confidence', g.confidence, 'is_target', b.is_target) ORDER BY g.rank NULLS LAST, b.name), '[]') "
                            " FROM geo_recommendations g JOIN geo_brands b ON b.id=g.brand_id WHERE g.answer_id=a.id AND g.extractor_version=%s) AS brands"
                            + base + " ORDER BY p.code, c.provider, r.repetition LIMIT %s OFFSET %s", [X.VERSION, *args, limit, offset])
            return {"answers": rows, "total": total, "batch_id": bid}

    @app.get("/api/geo/answers/{answer_id}")
    def geo_answer(answer_id: str, request: Request, p: Principal = Depends(require("geo.read"))):
        st(request)
        with tx(request) as conn:
            a = q1(conn, "SELECT a.*, r.batch_id, r.repetition, r.cost_usd, r.cost_basis, r.tokens_in, r.tokens_out, r.searches, r.attempts, "
                         "p.code AS prompt, p.kind AS prompt_kind, v.text AS prompt_text, v.version AS prompt_version, v.market, v.language, v.cluster, "
                         "c.provider, c.mode, c.model_id, b.synthetic, (rr.run_id IS NOT NULL) AS has_raw, rr.payload_sha256, rr.adapter_version "
                         "FROM geo_answers a JOIN geo_runs r ON r.id=a.run_id JOIN geo_batches b ON b.id=r.batch_id "
                         "JOIN geo_prompt_versions v ON v.id=r.prompt_version_id JOIN geo_prompts p ON p.id=v.prompt_id "
                         "JOIN geo_provider_configs c ON c.id=r.provider_config_id LEFT JOIN geo_raw_responses rr ON rr.run_id=r.id WHERE a.id=%s", (answer_id,))
            if not a:
                raise HTTPException(404, "answer not found")
            a["sources"] = qa(conn, "SELECT x.relation, x.original_url, x.title, x.text_start, x.text_end, x.ord, s.canonical_url, s.registrable_domain, "
                                    "s.source_type, s.precision, ob.name AS owner FROM geo_answer_sources x JOIN geo_sources s ON s.id=x.source_id "
                                    "LEFT JOIN geo_brands ob ON ob.id=s.owner_brand_id WHERE x.answer_id=%s ORDER BY x.relation, x.ord", (answer_id,))
            a["mentions"] = qa(conn, "SELECT m.brand_id, b.key, b.name, b.is_target, m.spans, m.first_offset FROM geo_mentions m JOIN geo_brands b ON b.id=m.brand_id "
                                     "WHERE m.answer_id=%s AND m.extractor_version=%s ORDER BY m.first_offset", (answer_id, X.VERSION))
            a["recommendations"] = qa(conn, "SELECT g.*, b.key, b.name, b.is_target FROM geo_recommendations g JOIN geo_brands b ON b.id=g.brand_id "
                                            "WHERE g.answer_id=%s ORDER BY g.extractor_version DESC, g.rank NULLS LAST, b.name", (answer_id,))
            a["reviews"] = qa(conn, "SELECT r.*, b.name FROM geo_reviews r JOIN geo_brands b ON b.id=r.brand_id WHERE r.answer_id=%s ORDER BY r.created_at DESC",
                              (answer_id,))
            a["extraction"] = q1(conn, "SELECT extractor_version, method, detail FROM geo_extractions WHERE answer_id=%s ORDER BY created_at DESC LIMIT 1",
                                 (answer_id,))
            return a

    @app.post("/api/geo/answers/{answer_id}/review")
    def geo_review(answer_id: str, body: ReviewIn, request: Request, p: Principal = Depends(require("geo.manage"))):
        st(request)
        if not body.mentioned and (body.relation or body.rank):
            raise HTTPException(422, "a brand that is not mentioned has no relation or rank")
        if body.mentioned and not body.relation:
            raise HTTPException(422, "choose the relation")
        with tx(request) as conn:
            if not q1(conn, "SELECT 1 FROM geo_answers WHERE id=%s", (answer_id,)) or not q1(conn, "SELECT 1 FROM geo_brands WHERE id=%s", (body.brand_id,)):
                raise HTTPException(404, "answer or brand not found")
            rid = conn.execute("INSERT INTO geo_reviews(answer_id, brand_id, mentioned, relation, rank, note, reviewer) VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                               (answer_id, body.brand_id, body.mentioned, body.relation, body.rank, body.note, p.email)).fetchone()["id"]
            audit(conn, actor=p.email, operation="geo_answer_reviewed", record_type="geo_answer", record_id=answer_id,
                  detail={"brand_id": body.brand_id, "mentioned": body.mentioned, "relation": body.relation, "rank": body.rank})
            return {"review_id": str(rid)}

    @app.get("/api/geo/review-queue")
    def geo_review_queue(request: Request, batch_id: str | None = None, limit: int = Query(50, ge=1, le=200), p: Principal = Depends(require("geo.read"))):
        """Answers worth a person's look: low-confidence readings, negatives about any brand, and the target named but unranked in a list
        answer. Unreviewed first."""
        st(request)
        with tx(request) as conn:
            bid = batch_or_404(conn, batch_id)
            if not bid:
                return {"items": [], "reviewed": 0}
            items = qa(conn, """
                SELECT a.id AS answer_id, p.code AS prompt, c.provider, b.name AS brand, b.id AS brand_id, b.is_target, g.relation, g.rank, g.confidence,
                       g.rationale, CASE WHEN g.relation='negative' THEN 'negative' WHEN g.confidence='low' THEN 'low confidence' ELSE 'check' END AS reason,
                       EXISTS (SELECT 1 FROM geo_reviews rv WHERE rv.answer_id=a.id AND rv.brand_id=g.brand_id) AS reviewed
                  FROM geo_recommendations g JOIN geo_answers a ON a.id=g.answer_id JOIN geo_runs r ON r.id=a.run_id
                  JOIN geo_prompt_versions v ON v.id=r.prompt_version_id JOIN geo_prompts p ON p.id=v.prompt_id
                  JOIN geo_provider_configs c ON c.id=r.provider_config_id JOIN geo_brands b ON b.id=g.brand_id
                 WHERE r.batch_id=%s AND g.extractor_version=%s AND a.valid AND (g.confidence='low' OR g.relation='negative')
                 ORDER BY reviewed, b.is_target DESC, (g.relation='negative') DESC, p.code LIMIT %s""", (bid, X.VERSION, limit))
            reviewed = q1(conn, "SELECT count(DISTINCT rv.answer_id) n FROM geo_reviews rv JOIN geo_answers a ON a.id=rv.answer_id "
                                "JOIN geo_runs r ON r.id=a.run_id WHERE r.batch_id=%s", (bid,))["n"]
            return {"items": items, "reviewed": reviewed, "batch_id": bid}

    # ------------------------------------------------------------------------------------------------------------------------- competitors & sources
    @app.get("/api/geo/competitors")
    def geo_competitors(request: Request, batch_id: str | None = None, provider: str | None = None, p: Principal = Depends(require("geo.read"))):
        st(request)
        with tx(request) as conn:
            bid = batch_or_404(conn, batch_id)
            if not bid:
                return {"batch_id": None, "leaderboard": [], "co_occurrence": [], "candidates": []}
            ctx = M.context(conn, bid)
            return {"batch_id": bid, "cohort": ctx["batch"]["report_cohort"], "leaderboard": M.leaderboard(conn, bid, provider=provider),
                    "co_occurrence": M.co_occurrence(conn, bid), "candidates": M.candidates(conn, bid), "synthetic": ctx["batch"]["synthetic"]}

    @app.get("/api/geo/sources")
    def geo_sources(request: Request, batch_id: str | None = None, p: Principal = Depends(require("geo.read"))):
        st(request)
        with tx(request) as conn:
            bid = batch_or_404(conn, batch_id)
            if not bid:
                return {"batch_id": None, "domains": [], "by_type": {}}
            return {"batch_id": bid, **M.sources(conn, bid), "synthetic": M.context(conn, bid)["batch"]["synthetic"]}

    @app.get("/api/geo/drift")
    def geo_drift(request: Request, before: str, after: str, metric: str = "recommendation_rate", brand_id: str | None = None,
                  p: Principal = Depends(require("geo.read"))):
        st(request)
        with tx(request) as conn:
            for b in (before, after):
                batch_or_404(conn, b)
            try:
                return M.drift(conn, before, after, brand=brand_id, metric=metric)
            except ValueError as exc:
                raise bad(exc)

    @app.get("/api/geo/export.csv")
    def geo_export(request: Request, batch_id: str, p: Principal = Depends(require("geo.read"))):
        """Answer x brand rows of one batch (reviews applied), for analysis outside the app."""
        st(request)
        with tx(request) as conn:
            batch_or_404(conn, batch_id)
            rows = M.answer_rows(conn, [batch_id])["answers"]
            names = {str(r["id"]): r["key"] for r in qa(conn, "SELECT id, key FROM geo_brands")}
            audit(conn, actor=p.email, operation="geo_export", record_type="geo_batch", record_id=batch_id, detail={"rows": len(rows)})
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["answer_id", "prompt", "provider", "mode", "repetition", "market", "language", "cluster", "valid", "search_used", "brand", "relation",
                    "rank", "reviewed", "cited_domains"])
        for a in rows:
            doms = ";".join(sorted({c["domain"] for c in a["cited"]}))
            base = [a["id"], a["prompt"], a["provider"], a["mode"], a["repetition"], a["market"], a["language"], a["cluster"], a["valid"], a["search_used"]]
            if not a["brands"]:
                w.writerow([*base, "", "", "", "", doms])
            for b, r in sorted(a["brands"].items(), key=lambda x: names.get(x[0], x[0])):
                w.writerow([*base, names.get(b, b), r["relation"], r["rank"] or "", r["reviewed"], doms])
        return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="geo-{batch_id}.csv"'})

    # ------------------------------------------------------------------------------------------------------------------------- action center
    @app.get("/api/geo/actions")
    def geo_actions(request: Request, status: str | None = None, p: Principal = Depends(require("geo.read"))):
        st(request)
        with tx(request) as conn:
            return {"actions": O.listing(conn, status), "can_approve": p.can("geo.approve"), "can_manage": p.can("geo.manage"),
                    "transitions": {k: sorted(v) for k, v in O.TRANSITIONS.items()}}

    @app.get("/api/geo/actions/{opp_id}")
    def geo_action(opp_id: str, request: Request, p: Principal = Depends(require("geo.read"))):
        st(request)
        with tx(request) as conn:
            o = O.detail(conn, opp_id)
            if not o:
                raise HTTPException(404, "action not found")
            return o

    @app.post("/api/geo/actions/generate")
    def geo_actions_generate(body: GenerateIn, request: Request, p: Principal = Depends(require("geo.manage"))):
        st(request)
        with tx(request) as conn:
            try:
                return O.generate(conn, body.batch_id, p.email)
            except O.OpportunityError as exc:
                raise bad(exc)

    @app.patch("/api/geo/actions/{opp_id}")
    def geo_action_patch(opp_id: str, body: ActionPatch, request: Request, p: Principal = Depends(require("geo.manage"))):
        st(request)
        with tx(request) as conn:
            try:
                return O.transition(conn, opp_id, body.status, p.email, can_approve=p.can("geo.approve"), note=body.note, assignee=body.assignee)
            except PermissionError as exc:
                raise HTTPException(403, str(exc))
            except O.OpportunityError as exc:
                raise bad(exc)
