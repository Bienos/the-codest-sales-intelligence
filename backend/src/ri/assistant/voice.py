"""The assistant's voice input: a short recording becomes text, in whatever language the person spoke (ElevenLabs Scribe detects it).

The browser's own speech recognition has to be told the language before anyone speaks, so a person who keeps the app in English and
speaks Polish got English nonsense. The page records the question, posts the audio here, and puts the text in the question box to be
checked before sending. The audio is passed through and never stored; only its length and the detected language are counted.

Configured with ELEVENLABS_API_KEY (a key with speech-to-text access). Without it the page falls back to the browser's recognition."""
from __future__ import annotations

import os
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

API = "https://api.elevenlabs.io/v1/speech-to-text"
MAX_BYTES = 20_000_000          # about 20 minutes of compressed speech; a question is seconds long
PRICE_PER_HOUR = 0.40           # list price of Scribe, for the usage report (an estimate: plans differ)
LANGS = {"pol": "pl", "eng": "en"}

Poster = Callable[[str, bytes, str], Awaitable[dict[str, Any]]]     # (api key, audio, content type) -> response JSON; replaced in tests


class VoiceError(Exception):
    """Something a person can read."""


def model() -> str:
    return os.environ.get("RI_STT_MODEL") or "scribe_v2"


async def default_post(key: str, audio: bytes, content_type: str) -> dict[str, Any]:
    ext = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "m4a", "audio/mpeg": "mp3", "audio/wav": "wav", "audio/x-wav": "wav"}.get(content_type, "webm")
    async with httpx.AsyncClient(timeout=60) as c:
        r = await c.post(API, headers={"xi-api-key": key},
                         data={"model_id": model(), "tag_audio_events": "false", "no_verbatim": "true", "timestamps_granularity": "word"},
                         files={"file": (f"question.{ext}", audio, content_type)})
    if r.status_code in (401, 403):
        raise VoiceError("The speech service refused the key. An administrator should check ELEVENLABS_API_KEY.")
    if r.status_code == 429:
        raise VoiceError("The speech service is busy. Try again in a moment.")
    if r.status_code >= 400:
        import logging
        logging.getLogger("ri.assistant").warning("speech to text failed (%s): %s", r.status_code, r.text[:300])
        raise VoiceError("Your recording could not be turned into text. Try again, or type the question.")
    return r.json()


LIVE_MODEL = "scribe_v2_realtime"
LIVE_SECONDS = 130              # a live session closes itself after this long (the page stops at 2 minutes)
TokenPoster = Callable[[str], Awaitable[dict[str, Any]]]


async def default_token_post(key: str) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=15) as c:
        r = await c.post("https://api.elevenlabs.io/v1/single-use-token/realtime_scribe", headers={"xi-api-key": key},
                         params={"max_session_duration_seconds": LIVE_SECONDS})
    if r.status_code in (401, 403):
        raise VoiceError("The speech service refused the key. An administrator should check ELEVENLABS_API_KEY.")
    if r.status_code >= 400:
        raise VoiceError("Live voice input is not available right now. Try again, or type the question.")
    return r.json()


async def live_token(key: str, post: TokenPoster | None = None) -> dict[str, Any]:
    """A single-use token the page opens its live speech connection with (15 minutes to use, one session). The key itself never leaves the server."""
    data = await (post or default_token_post)(key)
    token = str(data.get("token") or "")
    if not token:
        raise VoiceError("Live voice input is not available right now. Try again, or type the question.")
    return {"token": token, "model": os.environ.get("RI_STT_LIVE_MODEL") or LIVE_MODEL, "max_seconds": LIVE_SECONDS}


async def transcribe(key: str, audio: bytes, content_type: str, post: Poster | None = None) -> dict[str, Any]:
    """{text, language (pl/en/other ISO code), seconds}."""
    data = await (post or default_post)(key, audio, content_type)
    words = data.get("words") or []
    seconds = max((float(w.get("end") or 0) for w in words), default=0.0)
    code = str(data.get("language_code") or "")
    return {"text": str(data.get("text") or "").strip(), "language": LANGS.get(code, code[:2] if len(code) == 3 else code), "seconds": round(seconds, 1)}
