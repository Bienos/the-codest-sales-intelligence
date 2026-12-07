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
from ..connections import gmail_send, store
from ..db import jb, q1
from ..notify import daily_brief
from .auth import principal_dep

COOLDOWN = timedelta(minutes=5)


def register_daily_brief(app, settings) -> None:
    def state(p: Principal, conn) -> dict:
        cfg = daily_brief.config()
        row = store.get(conn, p.user_id, "gmail_send")
        own = bool(row and row["status"] != "disconnected" and row.get("secret_enc"))
        return {"on": p.email.lower() in cfg.to, "sender_ready": own or email_sink() is not None, "gmail_send_connected": own,
                "gmail_send_account": row.get("account_label") if own else None, "send_at": cfg.at.strftime("%H:%M"),
                "time_zone": str(cfg.tz), "days": "Monday to Friday" if len(cfg.days) == 5 else "every day"}

    @app.get("/api/me/daily-brief")
    def my_brief(request: Request, p: Principal = Depends(principal_dep)):
        with request.app.state.db.tx() as conn:
            user = q1(conn, "SELECT * FROM users WHERE id=%s", (p.user_id,))
            if not user:
                raise HTTPException(404, "No such user.")
            st = state(p, conn)
            d = daily_brief.compose(conn, settings, user)
            msg = daily_brief.render(d, settings.public_url or str(request.base_url))
        return {**st, "quiet": daily_brief.is_quiet(d), "calendar_connected": d["calendar"]["connected"], **msg}

    @app.post("/api/me/daily-brief/send")
    def send_mine(request: Request, p: Principal = Depends(principal_dep)):
        now = datetime.now(timezone.utc)
        with request.app.state.db.tx() as conn:
            if not state(p, conn)["on"]:
                raise HTTPException(403, "The daily brief is not switched on for your address. An administrator adds it to RI_DAILY_BRIEF_TO.")
            user = q1(conn, "SELECT * FROM users WHERE id=%s", (p.user_id,))
            sink = gmail_send.sink_for(conn, settings, user) or email_sink("Your day")
            if not sink:
                raise HTTPException(409, "Nothing can send email yet: connect \"Send from my Gmail\" above, or an administrator sets up SMTP.")
            if q1(conn, "SELECT 1 FROM product_events WHERE user_id=%s AND event='daily_brief_test' AND at > %s", (p.user_id, now - COOLDOWN)):
                raise HTTPException(429, "A test brief was sent a moment ago. Try again in a few minutes.")
            conn.execute("INSERT INTO product_events(user_id, event, detail) VALUES (%s,'daily_brief_test',%s)", (p.user_id, jb({})))
            status = daily_brief.deliver(conn, settings, user, sink, now=now, force=True)
            audit(conn, actor=p.email, operation="daily_brief_test", record_type="user", record_id=p.user_id, detail={"status": status})
        if status != "sent":
            raise HTTPException(502, "The email could not be sent. Try connecting \"Send from my Gmail\" again, or ask an administrator to check the email settings.")
        return {"sent": True, "to": p.email}
