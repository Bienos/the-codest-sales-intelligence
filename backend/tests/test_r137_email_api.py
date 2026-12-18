"""HTTP email sender (Resend) with SMTP fallback, and the dead-man's switch ping."""
import httpx
import pytest

from ri.notify.email_api import EmailSendError, FallbackSink, ResendSink, ping_heartbeat


def _transport(status: int, body: dict, seen: list):
    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(status, json=body)
    return httpx.MockTransport(handler)


def test_resend_returns_the_message_id_and_sends_text_and_html():
    seen: list = []
    sink = ResendSink("k", "Sales OS <os@example.test>", transport=_transport(200, {"id": "m-1"}, seen))
    assert sink.send_message("a@example.test", "Your day", "text", "<p>html</p>") == "m-1"
    body = seen[0].read().decode()
    assert seen[0].headers["authorization"] == "Bearer k" and '"html"' in body and '"to":["a@example.test"]' in body.replace(" ", "")


def test_resend_refusal_raises_so_the_fallback_runs():
    seen: list = []
    api = ResendSink("k", "os@example.test", transport=_transport(422, {"message": "domain not verified"}, seen))
    with pytest.raises(EmailSendError):
        api.send_message("a@example.test", "s", "t")

    class Smtp:
        sent: list = []

        def send_message(self, to, subject, text, html=None):
            self.sent.append(to)
            return None
    smtp = Smtp()
    FallbackSink(api, smtp).send_message("a@example.test", "s", "t")
    assert smtp.sent == ["a@example.test"]


def test_heartbeat_is_quiet_without_a_url_and_never_raises():
    assert ping_heartbeat(None) is False

    def boom(req):
        raise httpx.ConnectError("down")
    assert ping_heartbeat("https://hc.example.test/ping/x", transport=httpx.MockTransport(boom)) is False
    seen: list = []
    assert ping_heartbeat("https://hc.example.test/ping/x", transport=_transport(200, {}, seen)) is True and len(seen) == 1
