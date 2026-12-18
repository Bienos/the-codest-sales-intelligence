"""Email over an HTTP API (Resend), with the server's SMTP as a fallback sender.

SMTP from the scheduler failed with SMTPServerDisconnected on the competitor digest (14 Dec 2026) while the daily brief, sent over the
Gmail API (HTTPS), arrived. An HTTP API has no long-lived connection to drop and returns a message id we can record. Configure with
RESEND_API_KEY and a verified sender domain (RI_EMAIL_FROM, else RI_SMTP_FROM). Nothing here reads or writes the database."""
from __future__ import annotations

import logging
import os
from typing import Any

import httpx

from ..config import read_secret

log = logging.getLogger(__name__)
RESEND_URL = "https://api.resend.com/emails"
TIMEOUT_S = 20


class EmailSendError(RuntimeError):
    pass


class ResendSink:
    """Plain text plus optional HTML through the Resend API. ``send_message`` returns the provider's message id."""
    channel = "email"

    def __init__(self, api_key: str, sender: str, subject: str = "Competitor digest", transport: httpx.BaseTransport | None = None):
        self.api_key, self.sender, self.subject, self.transport = api_key, sender, subject, transport

    def send(self, recipient: str, text: str) -> str:
        return self.send_message(recipient, self.subject, text)

    def send_message(self, recipient: str, subject: str, text: str, html: str | None = None) -> str:
        body: dict[str, Any] = {"from": self.sender, "to": [recipient], "subject": subject, "text": text}
        if html:
            body["html"] = html
        with httpx.Client(timeout=TIMEOUT_S, transport=self.transport) as c:
            r = c.post(RESEND_URL, json=body, headers={"Authorization": f"Bearer {self.api_key}"})
        if r.status_code >= 300:
            raise EmailSendError(f"email API answered {r.status_code}: {r.text[:200]}")
        mid = (r.json() or {}).get("id")
        if not mid:
            raise EmailSendError("email API accepted the request but returned no message id")
        return str(mid)


class FallbackSink:
    """Tries each sender in order; the first that accepts the message wins. Raises the last error when all fail."""
    channel = "email"

    def __init__(self, *sinks: Any):
        self.sinks = [s for s in sinks if s is not None]

    def send(self, recipient: str, text: str) -> Any:
        return self._each(lambda s: s.send(recipient, text))

    def send_message(self, recipient: str, subject: str, text: str, html: str | None = None) -> Any:
        return self._each(lambda s: s.send_message(recipient, subject, text, html))

    def _each(self, fn: Any) -> Any:
        last: Exception | None = None
        for s in self.sinks:
            try:
                return fn(s)
            except Exception as exc:  # noqa: BLE001 - try the next sender; the last error is raised
                log.warning("email sender %s failed (%s), trying the next", type(s).__name__, type(exc).__name__)
                last = exc
        raise last or EmailSendError("no email sender is configured")


def api_sink(subject: str) -> ResendSink | None:
    key = read_secret("RESEND_API_KEY")
    sender = os.environ.get("RI_EMAIL_FROM") or os.environ.get("RI_SMTP_FROM")
    return ResendSink(key, sender, subject) if key and sender else None


def ping_heartbeat(url: str | None = None, transport: httpx.BaseTransport | None = None) -> bool:
    """Tell the outside dead-man's switch (RI_DIGEST_HEARTBEAT_URL, e.g. a Healthchecks.io check) that a digest was accepted for delivery.
    Called only after a sender accepted the message, so a silent day raises an alert from outside the worker. Never raises."""
    url = url or os.environ.get("RI_DIGEST_HEARTBEAT_URL")
    if not url:
        return False
    try:
        with httpx.Client(timeout=5, transport=transport) as c:
            return c.get(url).status_code < 300
    except Exception:  # noqa: BLE001 - a heartbeat must never stop sending
        return False
