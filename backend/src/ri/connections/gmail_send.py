"""Sending the daily brief through a person's own Gmail, over the Gmail API (HTTPS), instead of an SMTP server.

Why: from the hosting platform, a connection to smtp.gmail.com:587 was closed before login ("Connection unexpectedly closed"), while
HTTPS to Google works. The Gmail API's `users.messages.send` needs no mail port and no app password.

The connection is its own provider, `gmail_send`, with exactly one Gmail scope: `gmail.send` (send only: it cannot read, change or delete
mail). It is separate from the read-only `gmail` connection so that neither widens the other. The app uses it for ONE thing: the person's
own daily brief, from their address to their address in the app. Nothing else is ever sent with it."""
from __future__ import annotations

import base64
from email.message import EmailMessage
from typing import Any

import httpx

from .gmail_api import API, GmailClient, GmailConfigError, GmailUnavailable, _pace, _reason

SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send"
SCOPES = ("openid", "email", SEND_SCOPE)


class SendClient(GmailClient):
    """One person's Gmail, send only. Use as a context manager."""

    def __repr__(self) -> str:
        return "SendClient(<hidden>)"

    def send_raw(self, mime: bytes) -> str | None:
        """Send one RFC 822 message; Gmail's message id. Tried once on a server error (a send must not go out twice)."""
        payload = {"raw": base64.urlsafe_b64encode(mime).decode("ascii")}
        for attempt in (1, 2):                      # a second try only after Google refused the access token (nothing was sent)
            _pace()
            self.calls += 1
            try:
                r = self._http.request("POST", f"{API}/messages/send", json=payload,
                                       headers={"Accept": "application/json", "Authorization": f"Bearer {self._token()}"})
            except httpx.TransportError:
                raise GmailUnavailable("Google could not be reached.") from None
            if r.status_code == 401 and attempt == 1:
                self._access = None
                continue
            break
        if r.status_code == 403 and _reason(r) in ("insufficientPermissions", "ACCESS_TOKEN_SCOPE_INSUFFICIENT"):
            raise GmailConfigError("Google did not allow sending from this Gmail. Connect it again and allow sending.", _reason(r))
        if r.status_code >= 500 or r.status_code == 429:
            raise GmailUnavailable("Google could not send the email right now.", str(r.status_code))
        body = self._json(r)
        mid = body.get("id")
        return mid if isinstance(mid, str) else None


class GmailApiSink:
    """A daily-brief sink (send_message) that sends through one person's Gmail. The refresh token lives only in this object."""
    channel = "email"

    def __init__(self, refresh_token: str, client_id: str, client_secret: str, sender: str):
        self._refresh, self._cid, self._secret, self.sender = refresh_token, client_id, client_secret, sender

    def __repr__(self) -> str:
        return f"GmailApiSink({self.sender})"

    def send_message(self, recipient: str, subject: str, text: str, html: str | None = None) -> None:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = f"Sales OS <{self.sender}>", recipient, subject
        msg.set_content(text)
        if html:
            msg.add_alternative(html, subtype="html")
        with SendClient(self._refresh, self._cid, self._secret) as c:
            c.send_raw(msg.as_bytes())


def sink_for(conn: Any, settings: Any, user: dict[str, Any]) -> GmailApiSink | None:
    """The person's own Gmail sender when they connected one and the server can use it; else None."""
    from . import store
    from .. import vault
    if not (getattr(settings, "google_client_id", None) and getattr(settings, "google_client_secret", None)):
        return None
    row = store.get(conn, str(user["id"]), "gmail_send")
    if not row or row["status"] == "disconnected" or not row.get("secret_enc"):
        return None
    try:
        token = store.secret(conn, settings.vault_key, str(user["id"]), "gmail_send")
    except vault.VaultError:
        return None
    if not token:
        return None
    return GmailApiSink(token, settings.google_client_id, settings.google_client_secret, row.get("account_label") or user["email"])
