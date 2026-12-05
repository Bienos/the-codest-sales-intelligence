"""The in-app assistant's API: ask a question (streamed), see whether the assistant is ready, and save or remove one's own Anthropic key.

The answer streams as newline-delimited JSON events (see ri/assistant/chat.py) so the page can show what is being looked up. The person's key is
sealed with ri/vault.py (bound to them), never returned and never logged.

Conversations (migration 0078) are kept per person, like a chat app: GET /api/assistant/conversations lists them (pinned first, then the most
recent), GET .../{id} returns one with its messages, PATCH renames or pins it, DELETE removes it, POST imports the conversation an older page
kept in the browser. /api/assistant/chat takes an optional conversation_id; without one it starts a conversation named after the question and
says so in its first event ({"type": "conversation"}). Every question and answer is stored. Only the owner can read, change or continue a
conversation; another person's id answers 404, as if it did not exist."""
from __future__ import annotations

import json
import re

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from .. import usage, vault
from ..access import Principal
from ..assistant import chat
from ..assistant import tools as T
from ..assistant import voice
from ..audit import audit
from ..db import jb, q1, qa
from .auth import principal_dep
from .oauth import issuer


IMAGE_TYPES = ("image/png", "image/jpeg", "image/gif", "image/webp")
FILE_TYPES = IMAGE_TYPES + ("application/pdf", "text/plain")
MAX_FILES = 5                       # per question
MAX_FILE_CHARS = 14_000_000         # one file's base64 (about 10 MB of PDF), or one text file's characters
CHAT_MAX_BYTES = 40_000_000         # the whole request, files included (app.py lets this path past the JSON limit)


class VoiceUsage(BaseModel):
    seconds: float = Field(ge=0, le=300)
    first_ms: int | None = Field(None, ge=0, le=120_000)       # from pressing the microphone to the first words on screen
    model: str | None = Field(None, max_length=60)
    retried: bool = False


class Attachment(BaseModel):
    """A file sent with a question. `data` is base64 (images, PDFs) or the text itself (text/plain); it is absent when the page only knows
    the file's name (a reopened conversation), and then the model is told a file was there."""
    name: str = Field(min_length=1, max_length=200)
    media_type: str = Field(pattern="^(" + "|".join(re.escape(t) for t in FILE_TYPES) + ")$")
    size: int = Field(0, ge=0, le=50_000_000)
    data: str | None = Field(None, max_length=MAX_FILE_CHARS)


class Turn(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(max_length=20000)
    attachments: list[Attachment] = Field(default_factory=list, max_length=MAX_FILES)


class AskIn(BaseModel):
    messages: list[Turn] = Field(min_length=1, max_length=60)
    lang: str = Field("en", pattern="^(en|pl)$")
    model: str | None = Field(None, pattern="^(haiku|sonnet|opus)$")     # honoured only with the person's own key
    conversation_id: str | None = Field(None, pattern=r"^[0-9a-fA-F-]{36}$")


class ConvoPatch(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=120)
    pinned: bool | None = None


class SavedTurn(Turn):
    steps: list[dict] = Field(default_factory=list, max_length=40)
    model: str | None = Field(None, max_length=80)
    error: bool = False


class ImportIn(BaseModel):
    messages: list[SavedTurn] = Field(min_length=1, max_length=80)


def title_from(question: str) -> str:
    """A conversation's first name: its first question on one line, cut at a word near 60 characters."""
    t = re.sub(r"\s+", " ", question).strip()
    if len(t) <= 60:
        return t or "New conversation"
    cut = t[:60].rsplit(" ", 1)[0]
    return (cut if len(cut) > 20 else t[:60]).rstrip(",.;:") + "…"


def _own(conn, p: Principal, cid: str) -> dict | None:
    return q1(conn, "SELECT * FROM assistant_conversations WHERE id=%s AND user_id=%s", (cid, p.user_id))


def _save_message(conn, cid: str, role: str, content: str, *, steps: list | None = None, model: str | None = None, error: bool = False,
                  followups: list[str] | None = None, attachments: list[Attachment] | None = None) -> None:
    files = [{"name": a.name, "media_type": a.media_type, "size": a.size} for a in (attachments or [])]       # what was attached, never the bytes
    conn.execute("INSERT INTO assistant_messages(conversation_id, role, content, steps, model, error, followups, attachments) "
                 "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                 (cid, role, content[:20000], jb(steps or []), model, error, [f[:200] for f in (followups or [])][:3], jb(files)))
    conn.execute("UPDATE assistant_conversations SET updated_at=now() WHERE id=%s", (cid,))


class KeyIn(BaseModel):
    api_key: str = Field(min_length=20, max_length=300)


async def check_key(key: str) -> str | None:
    """None when Anthropic accepts the key; otherwise a sentence for the person. A network problem does not block saving."""
    try:
        async with httpx.AsyncClient(timeout=15) as c:
            r = await c.get("https://api.anthropic.com/v1/models", headers={"x-api-key": key, "anthropic-version": "2023-06-01"})
    except httpx.HTTPError:
        return None
    if r.status_code in (401, 403):
        return "Anthropic did not accept this key. Copy it again from the Claude Console (console.anthropic.com > API keys)."
    return None


def _aad(p: Principal) -> str:
    return f"{p.user_id}:anthropic"


def personal_key(conn, st, p: Principal) -> str | None:
    row = q1(conn, "SELECT secret_enc FROM ai_personal_keys WHERE user_id=%s AND provider='anthropic'", (p.user_id,))
    if not row or not vault.available(st.vault_key):
        return None
    try:
        return vault.unseal(st.vault_key, row["secret_enc"], _aad(p))
    except vault.VaultError:
        return None


def register(app: FastAPI) -> None:
    def tx(request: Request):
        return request.app.state.db.tx()

    @app.get("/api/assistant/status")
    def status(request: Request, p: Principal = Depends(principal_dep)):
        """Whether the assistant can answer, and who pays: the person's own key, the company allowance, or nobody yet."""
        st = request.app.state.settings
        with tx(request) as conn:
            row = q1(conn, "SELECT hint, created_at, last_used_at FROM ai_personal_keys WHERE user_id=%s AND provider='anthropic'", (p.user_id,))
            has_personal = bool(row) and personal_key(conn, st, p) is not None
            period = usage.period_now()
            cap = chat.monthly_cap()
            b = q1(conn, "SELECT cap, reserved, spent FROM provider_budgets WHERE provider='anthropic' AND kind='assistant' AND period=%s", (period,))
            left = max(0.0, cap - float(b["reserved"]) - float(b["spent"])) if b else cap
        company = bool(st.anthropic_api_key) and cap > 0
        source = "personal" if has_personal else "company" if company and left > 0 else None
        default = chat.personal_model() if has_personal else chat.company_model(st)
        return {"ready": source is not None, "source": source, "model": default,
                "models": [{"id": k, "name": name, "model": mid} for k, (mid, name) in chat.CHOICES.items()],
                "model_choice": {"allowed": has_personal, "default": chat.choice_of(default)},
                "voice": "server" if st.elevenlabs_api_key else "browser",
                "personal_key": {"saved": bool(row), "usable": has_personal, "hint": row["hint"] if row else None, "saved_at": row["created_at"] if row else None},
                "company": {"configured": company, "tokens_left": left if company else 0, "cap": cap}, "vault_ready": vault.available(st.vault_key),
                "tools": [{"name": t.name, "title": t.title} for t in T.tools_for(request.app, p, "in-app")], "mcp_url": issuer(request) + "/mcp"}

    @app.get("/api/assistant/conversations")
    def conversations(request: Request, q: str | None = None, p: Principal = Depends(principal_dep)):
        """This person's conversations, pinned first, then the most recent; `q` searches titles and messages."""
        with tx(request) as conn:
            like = f"%{(q or '').strip()[:80]}%"
            rows = qa(conn, """
                SELECT c.id::text AS id, c.title, c.pinned, c.created_at, c.updated_at,
                       (SELECT count(*) FROM assistant_messages m WHERE m.conversation_id=c.id) AS messages
                FROM assistant_conversations c WHERE c.user_id=%s
                  AND (%s = '%%%%' OR c.title ILIKE %s OR EXISTS (SELECT 1 FROM assistant_messages m WHERE m.conversation_id=c.id AND m.content ILIKE %s))
                ORDER BY c.pinned DESC, c.updated_at DESC LIMIT 300""", (p.user_id, like, like, like))
        return {"items": rows}

    @app.get("/api/assistant/conversations/{cid}")
    def conversation(cid: str, request: Request, p: Principal = Depends(principal_dep)):
        with tx(request) as conn:
            c = _own(conn, p, cid) if re.fullmatch(r"[0-9a-fA-F-]{36}", cid) else None
            if not c:
                raise HTTPException(404, "No such conversation.")
            msgs = qa(conn, "SELECT role, content, steps, model, error, followups, attachments, created_at FROM assistant_messages WHERE conversation_id=%s ORDER BY id", (cid,))
        return {"id": str(c["id"]), "title": c["title"], "pinned": c["pinned"], "created_at": c["created_at"], "updated_at": c["updated_at"], "messages": msgs}

    @app.patch("/api/assistant/conversations/{cid}")
    def rename(cid: str, body: ConvoPatch, request: Request, p: Principal = Depends(principal_dep)):
        with tx(request) as conn:
            if not re.fullmatch(r"[0-9a-fA-F-]{36}", cid) or not _own(conn, p, cid):
                raise HTTPException(404, "No such conversation.")
            if body.title is not None:
                conn.execute("UPDATE assistant_conversations SET title=%s WHERE id=%s", (re.sub(r"\s+", " ", body.title).strip()[:120] or "Conversation", cid))
            if body.pinned is not None:
                conn.execute("UPDATE assistant_conversations SET pinned=%s WHERE id=%s", (body.pinned, cid))
        return {"ok": True}

    @app.delete("/api/assistant/conversations/{cid}")
    def delete(cid: str, request: Request, p: Principal = Depends(principal_dep)):
        with tx(request) as conn:
            if not re.fullmatch(r"[0-9a-fA-F-]{36}", cid) or not _own(conn, p, cid):
                raise HTTPException(404, "No such conversation.")
            conn.execute("DELETE FROM assistant_conversations WHERE id=%s", (cid,))
        return {"ok": True}

    @app.post("/api/assistant/conversations")
    def import_conversation(body: ImportIn, request: Request, p: Principal = Depends(principal_dep)):
        """Keeps the conversation an older version of the page held in the browser (once, when the page first loads)."""
        first = next((m.content for m in body.messages if m.role == "user"), "Conversation")
        with tx(request) as conn:
            cid = str(conn.execute("INSERT INTO assistant_conversations(user_id, title) VALUES (%s,%s) RETURNING id", (p.user_id, title_from(first))).fetchone()["id"])
            for m in body.messages:
                _save_message(conn, cid, m.role, m.content, steps=m.steps, model=m.model, error=m.error)
        return {"id": cid}

    @app.post("/api/assistant/transcribe")
    async def transcribe(request: Request, p: Principal = Depends(principal_dep)):
        """A recorded question as text, in the language it was spoken. The body is the audio itself (audio/webm, audio/mp4, ...)."""
        st = request.app.state.settings
        if not st.elevenlabs_api_key:
            raise HTTPException(503, "Voice input is not set up yet: an administrator adds ELEVENLABS_API_KEY.")
        kind = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
        if not kind.startswith("audio/"):
            raise HTTPException(415, "Send the recording as audio.")
        audio = await request.body()
        if len(audio) < 500:
            raise HTTPException(400, "The recording is empty. Hold the microphone a little longer.")
        if len(audio) > voice.MAX_BYTES:
            raise HTTPException(413, "The recording is too long.")
        try:
            out = await voice.transcribe(st.elevenlabs_api_key, audio, kind, getattr(request.app.state, "voice_post", None))
        except voice.VoiceError as exc:
            raise HTTPException(502, str(exc)) from exc
        with tx(request) as conn:
            usage.record(conn, provider="elevenlabs", operation="assistant_transcribe", units=out["seconds"], unit="seconds",
                         cost_usd=round(out["seconds"] / 3600 * voice.PRICE_PER_HOUR, 6), cost_basis="estimated",
                         detail={"user_id": p.user_id, "language": out["language"], "bytes": len(audio), "model": voice.model()})
        return {"text": out["text"], "language": out["language"]}

    @app.post("/api/assistant/voice-token")
    async def voice_token(request: Request, p: Principal = Depends(principal_dep)):
        """A single-use token for live dictation: the page streams the microphone straight to the speech service and shows the words as they are said."""
        st = request.app.state.settings
        if not st.elevenlabs_api_key:
            raise HTTPException(503, "Voice input is not set up yet: an administrator adds ELEVENLABS_API_KEY.")
        try:
            return await voice.live_token(st.elevenlabs_api_key, getattr(request.app.state, "voice_token_post", None))
        except voice.VoiceError as exc:
            raise HTTPException(502, str(exc)) from exc

    @app.post("/api/assistant/voice-usage")
    async def voice_usage(body: VoiceUsage, request: Request, p: Principal = Depends(principal_dep)):
        """How many seconds a live dictation ran, for the usage report (an estimate: the page reports it, the speech service bills it)."""
        with tx(request) as conn:
            usage.record(conn, provider="elevenlabs", operation="assistant_live_voice", units=body.seconds, unit="seconds",
                         cost_usd=round(body.seconds / 3600 * voice.PRICE_PER_HOUR, 6), cost_basis="estimated",
                         detail={"user_id": p.user_id, "live": True, "first_ms": body.first_ms, "model": body.model, "retried": body.retried})
        return {"ok": True}

    @app.post("/api/assistant/chat")
    async def ask(body: AskIn, request: Request, p: Principal = Depends(principal_dep)):
        st = request.app.state.settings
        last = body.messages[-1]
        question = last.content if last.role == "user" else ""
        if sum(len(a.data or "") for m in body.messages for a in m.attachments) > CHAT_MAX_BYTES:
            raise HTTPException(413, "The attached files are too large together. Attach fewer or smaller files.")
        with tx(request) as conn:
            mine = personal_key(conn, st, p)
            key = mine or st.anthropic_api_key
            if not key or (not mine and chat.monthly_cap() <= 0):     # refused before anything is stored
                raise HTTPException(503, "The assistant is not set up yet: an administrator adds the company AI key, or you save your own Anthropic key under My connections.")
            if body.conversation_id:
                c = _own(conn, p, body.conversation_id)
                if not c:
                    raise HTTPException(404, "No such conversation.")
                cid, title, created = str(c["id"]), c["title"], False
            else:
                title = title_from(question or "Conversation")
                cid, created = str(conn.execute("INSERT INTO assistant_conversations(user_id, title) VALUES (%s,%s) RETURNING id", (p.user_id, title)).fetchone()["id"]), True
            if question:
                _save_message(conn, cid, "user", question, attachments=last.attachments)
            if mine:
                conn.execute("UPDATE ai_personal_keys SET last_used_at=now() WHERE user_id=%s AND provider='anthropic'", (p.user_id,))
            conn.execute("INSERT INTO product_events(user_id, event, detail) VALUES (%s,'assistant_question',%s)",
                         (p.user_id, jb({"turns": len(body.messages), "chars": len(last.content), "personal_key": bool(mine),
                             "files": [a.media_type for a in last.attachments]})))
        ctx = T.ToolContext(request.app, p, "in-app", issuer(request))
        post = getattr(request.app.state, "assistant_post", None)          # tests put a fake model here

        def keep(content: str, *, steps: list | None = None, model: str | None = None, error: bool = False, followups: list[str] | None = None) -> None:
            with tx(request) as c2:
                _save_message(c2, cid, "assistant", content, steps=steps, model=model, error=error, followups=followups)

        async def events():
            yield json.dumps({"type": "conversation", "id": cid, "title": title, "created": created}, ensure_ascii=False) + "\n"
            steps: list[dict] = []
            answer = None
            followups: list[str] = []
            try:
                async for ev in chat.run(ctx, st, request.app.state.db, [m.model_dump() for m in body.messages], api_key=key, personal=bool(mine),
                                         lang=body.lang, post=post, choice=body.model if mine else None):
                    if ev.get("type") == "tool":
                        steps.append({k: ev.get(k) for k in ("name", "title", "args")})
                    elif ev.get("type") == "answer":
                        answer = ev.get("text") or ""
                        followups = list(ev.get("followups") or [])
                    elif ev.get("type") == "done" and answer is not None:
                        keep(answer, steps=steps, model=ev.get("model"), followups=followups)
                    yield json.dumps(ev, ensure_ascii=False, default=str) + "\n"
            except chat.AssistantError as exc:
                keep(str(exc), steps=steps, error=True)
                yield json.dumps({"type": "error", "message": str(exc)}, ensure_ascii=False) + "\n"
            except Exception:  # noqa: BLE001 - never leak internals into the page
                import logging
                logging.getLogger("ri.assistant").exception("assistant failed")
                keep("Something went wrong while answering. Try again.", steps=steps, error=True)
                yield json.dumps({"type": "error", "message": "Something went wrong while answering. Try again."}) + "\n"
        return StreamingResponse(events(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    @app.put("/api/me/ai-key")
    async def save_key(body: KeyIn, request: Request, p: Principal = Depends(principal_dep)):
        st = request.app.state.settings
        k = body.api_key.strip()
        if not re.fullmatch(r"sk-ant-[A-Za-z0-9_\-]{10,}", k):
            raise HTTPException(400, "That does not look like an Anthropic API key (it starts with sk-ant-).")
        if not vault.available(st.vault_key):
            raise HTTPException(503, "Personal keys are not switched on yet: the server has no key to keep credentials safe (an administrator sets RI_VAULT_KEY).")
        checker = getattr(request.app.state, "assistant_check_key", None) or check_key
        problem = await checker(k)
        if problem:
            raise HTTPException(400, problem)
        sealed = vault.seal(st.vault_key, k, _aad(p))
        with tx(request) as conn:
            conn.execute("INSERT INTO ai_personal_keys(user_id, provider, secret_enc, hint) VALUES (%s,'anthropic',%s,%s) "
                         "ON CONFLICT (user_id, provider) DO UPDATE SET secret_enc=EXCLUDED.secret_enc, hint=EXCLUDED.hint, created_at=now(), last_used_at=NULL",
                         (p.user_id, sealed, "..." + k[-4:]))
            audit(conn, actor=p.email, operation="ai_personal_key_saved", record_type="user", record_id=p.user_id)
        return {"ok": True, "hint": "..." + k[-4:]}

    @app.delete("/api/me/ai-key")
    def remove_key(request: Request, p: Principal = Depends(principal_dep)):
        with tx(request) as conn:
            conn.execute("DELETE FROM ai_personal_keys WHERE user_id=%s AND provider='anthropic'", (p.user_id,))
            audit(conn, actor=p.email, operation="ai_personal_key_removed", record_type="user", record_id=p.user_id)
        return {"ok": True}

