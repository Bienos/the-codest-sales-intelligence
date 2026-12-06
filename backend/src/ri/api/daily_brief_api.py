"""The signed-in person's own daily brief email (notify/daily_brief.py).

GET  /api/me/daily-brief          -> whether it is on for them (their address is in RI_DAILY_BRIEF_TO), whether email can be sent, when it goes,
                                     and today's brief as it would be sent now (subject, text, HTML). Reads only; not a Today visit.
POST /api/me/daily-brief/send     -> send today's brief to themselves now (a test). Only for people the brief is switched on for, at most
                                     once every five minutes."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request

from ..access import Principal
from ..audit import audit
from ..competitor_digest import email_sink
from ..db import jb, q1
from ..notify import daily_brief
from .auth import principal_dep

COOLDOWN = timedelta(minutes=5)


def register_daily_brief(app, settings) -> None:
    def state(p: Principal) -> dict:
        cfg = daily_brief.config()
        return {"on": p.email.lower() in cfg.to, "sender_ready": email_sink() is not None, "send_at": cfg.at.strftime("%H:%M"),
                "time_zone": str(cfg.tz), "days": "Monday to Friday" if len(cfg.days) == 5 else "every day"}

    @app.get("/api/me/daily-brief")
    def my_brief(request: Request, p: Principal = Depends(principal_dep)):
        with request.app.state.db.tx() as conn:
            user = q1(conn, "SELECT * FROM users WHERE id=%s", (p.user_id,))
            if not user:
                raise HTTPException(404, "No such user.")
            d = daily_brief.compose(conn, settings, user)
            msg = daily_brief.render(d, settings.public_url or str(request.base_url))
        return {**state(p), "quiet": daily_brief.is_quiet(d), "calendar_connected": d["calendar"]["connected"], **msg}

    @app.post("/api/me/daily-brief/send")
    def send_mine(request: Request, p: Principal = Depends(principal_dep)):
        st = state(p)
        if not st["on"]:
            raise HTTPException(403, "The daily brief is not switched on for your address. An administrator adds it to RI_DAILY_BRIEF_TO.")
        sink = email_sink("Your day")
        if not sink:
            raise HTTPException(409, "Email is not set up on the server yet: an administrator needs to set RI_SMTP_HOST and RI_SMTP_FROM.")
        now = datetime.now(timezone.utc)
        with request.app.state.db.tx() as conn:
            if q1(conn, "SELECT 1 FROM product_events WHERE user_id=%s AND event='daily_brief_test' AND at > %s", (p.user_id, now - COOLDOWN)):
                raise HTTPException(429, "A test brief was sent a moment ago. Try again in a few minutes.")
            conn.execute("INSERT INTO product_events(user_id, event, detail) VALUES (%s,'daily_brief_test',%s)", (p.user_id, jb({})))
            user = q1(conn, "SELECT * FROM users WHERE id=%s", (p.user_id,))
            status = daily_brief.deliver(conn, settings, user, sink, now=now, force=True)
            audit(conn, actor=p.email, operation="daily_brief_test", record_type="user", record_id=p.user_id, detail={"status": status})
        if status != "sent":
            raise HTTPException(502, "The email could not be sent. The server's email settings need a look.")
        return {"sent": True, "to": p.email}
