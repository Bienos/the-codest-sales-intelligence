"""AI-search visibility (build 15): GET /api/ai-visibility (the latest check, the trend and the question set; competitors.read) and
POST /api/ai-visibility/run (start a check now; competitors.manage, only when switched on). See ri/ai_visibility.py."""
from __future__ import annotations

from fastapi import Depends, FastAPI, HTTPException, Request

from .. import ai_visibility as V
from ..access import Principal
from .auth import require


def register(app: FastAPI) -> None:
    def tx(request: Request):
        return request.app.state.db.tx()

    @app.get("/api/ai-visibility")
    def ai_visibility(request: Request, p: Principal = Depends(require("competitors.read"))):
        st = request.app.state.settings
        qs = V.question_set()
        with tx(request) as conn:
            return {"enabled": st.ai_visibility_enabled, "blocked": V.ready(st), "runs_per_question": st.ai_visibility_runs, "model": st.anthropic_model,
                    "every_days": V.EVERY_DAYS, "next_due": V.next_due(conn) if st.ai_visibility_enabled else None,
                    "question_set": {"version": qs["version"], "questions": qs["questions"]},
                    "latest": V.summary(conn), "history": V.history(conn), "can_run": p.can("competitors.manage")}

    @app.post("/api/ai-visibility/run")
    def ai_visibility_run(request: Request, p: Principal = Depends(require("competitors.manage"))):
        st = request.app.state.settings
        why = V.ready(st)
        if why:
            raise HTTPException(409, f"the AI-search check cannot run: {why}")
        with tx(request) as conn:
            rid = V.start(conn, st, p.email)
            if not rid:
                raise HTTPException(409, "a check is already running")
            V.queue(conn, rid)
            return {"run_id": rid}
