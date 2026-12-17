"""Slack Events API endpoint for the Slack agent (ri/slack_agent.py). Slack must get its 200 within three seconds, so the question is answered
in the background; Slack retries an event it thinks failed, and each event id is handled once.

Set up (once): a Slack app with bot scopes ``chat:write``, ``im:history``, ``app_mentions:read`` and ``users:read.email``, Event Subscriptions
pointed at ``https://<app>/webhooks/slack/events`` for the bot events ``message.im`` and ``app_mention``, the Messages tab enabled for direct
messages. Then set SLACK_SIGNING_SECRET and SLACK_BOT_TOKEN, and RI_SLACK_AGENT_ENABLED=true."""
from __future__ import annotations

import asyncio
import json

from fastapi import FastAPI, HTTPException, Request

from .. import slack_agent as agent
from ..db import q1

_tasks: set[asyncio.Task] = set()          # strong references, so a running answer is not collected


def wanted(ev: dict) -> bool:
    """A person's direct message or an @mention; never a bot's own message, an edit, a delete or any other subtype."""
    if ev.get("bot_id") or ev.get("subtype") or not ev.get("user"):
        return False
    return (ev.get("type") == "message" and ev.get("channel_type") == "im") or ev.get("type") == "app_mention"


def register(app: FastAPI) -> None:
    @app.post("/webhooks/slack/events")
    async def slack_events(request: Request):
        st = request.app.state.settings
        if not st.slack_signing_secret:
            raise HTTPException(503, "Slack is not configured")
        raw = await request.body()
        if not agent.verify_signature(st.slack_signing_secret, request.headers.get("x-slack-request-timestamp", ""), raw, request.headers.get("x-slack-signature", "")):
            raise HTTPException(401, "bad signature")
        try:
            body = json.loads(raw or b"null")
        except ValueError as exc:
            raise HTTPException(400, "body is not JSON") from exc
        if not isinstance(body, dict):
            raise HTTPException(400, "body is not an object")
        if body.get("type") == "url_verification":
            return {"challenge": str(body.get("challenge") or "")}
        import os
        if body.get("type") != "event_callback" or (os.environ.get("RI_SLACK_AGENT_ENABLED") or "").lower() not in ("1", "true", "yes") or not st.slack_bot_token:
            return {}
        ev = body.get("event") or {}
        eid = str(body.get("event_id") or "")
        if not (eid and isinstance(ev, dict) and wanted(ev)):
            return {}
        with request.app.state.db.tx() as conn:
            fresh = q1(conn, "INSERT INTO slack_events_seen(event_id) VALUES (%s) ON CONFLICT DO NOTHING RETURNING event_id", (eid,))
            conn.execute("DELETE FROM slack_events_seen WHERE seen_at < now() - interval '2 days'")
        if fresh:
            task = asyncio.create_task(agent.handle_event(request.app, ev))
            _tasks.add(task)
            task.add_done_callback(_tasks.discard)
        return {}
