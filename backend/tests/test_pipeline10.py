"""Synthetic webhook + HTTP tests. No credentials, CRM or delivery network."""
import copy
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from ri.crm import pipeline10 as p

SINCE = "2026-12-01T00:00:00Z"


class Failure(Exception):
    pass


def webhook(action="change", previous=None, **changes):
    return {"meta": {"host": p.HOST, "entity": "deal", "entity_id": "42", "timestamp": "2026-12-12T12:00:00Z",
                     "action": action, "correlation_id": "abc"},
            "data": {"id": 42, "org_id": 7, "owner_id": 9, "person_id": 1, "pipeline_id": 10, "stage_id": 79,
                     "title": "Project", "status": "open", **changes}, "previous": previous}


class HTTP:
    def __init__(self):
        self.sent = []
        self.code = 200

    def get(self, url, params, headers):
        assert url.startswith("https://" + p.HOST + "/api/")
        data = {"deals/42": {"custom_fields": {p.FIELDS["Lead source"][0]: 94}},
                "users/9": {"name": "Owner"}, "organizations/7": {"name": "Demo", "custom_fields": {p.FIELDS["ICP tier"][0]: 81}},
                "persons/1": {"name": "Test", "job_title": "CTO"}, "v2/deals": [{"id": 42}, {"id": 44}],
                "v1/notes": [{"content": "Stage reason: pilot requested. Buying signals: Hiring."}],
                "42/mailMessages": [{"data": {"from_flag": 0, "snippet": "Please schedule a call"}}],
                "v2/activities": []}["/".join(url.split("/")[-2:])]
        return SimpleNamespace(status_code=200, json=lambda: {"success": True, "data": data})

    def post(self, url, headers, json):
        self.sent.append(json["text"])
        return SimpleNamespace(status_code=self.code, headers={"Retry-After": "123"})


class TestAlerts(unittest.TestCase):
    def setUp(self):
        self.http = HTTP()
        self.jobs = {}
        self.env = {"RI_P10_SINCE": SINCE, "PIPEDRIVE_API_TOKEN": "fixture", "PIPEDRIVE_DOMAIN": "thecodestltd",
                    "RI_P10_MODE": "relay", "RI_P10_CONFIRMED": "relay", "RI_P10_URL": "https://example.invalid",
                    "RI_P10_RELAY_TOKEN": "fixture"}

        def enqueue(conn, kind, payload, idempotency_key):
            self.jobs.setdefault(idempotency_key, payload)
        self.enterContext(patch.dict(sys.modules, {"ri.jobs.queue": SimpleNamespace(JobError=Failure, enqueue=enqueue)}))
        self.enterContext(patch.dict("os.environ", {"RI_P10_SINCE": SINCE}))

    def run_event(self, body):
        original = copy.deepcopy(body)
        for attempt in range(3):
            retry = copy.deepcopy(body)
            retry["meta"]["attempt"] = attempt
            p.schedule(None, retry, "fixture")
        for payload in self.jobs.values():
            p.execute(self.http, payload, body, self.env)
        self.assertEqual(original, body)
        self.assertEqual(len(self.http.sent), 1)
        return self.http.sent[0]

    def test_create(self):
        msg = self.run_event(webhook("create"))
        for part in ("NEW ACCOUNT | Demo", "Referral", "Test — CTO", "Hiring", "Not scheduled", "multiple open",
                     "3 buying roles", "Please schedule", "https://thecodestltd.pipedrive.com/deal/42"):
            self.assertIn(part, msg)

    def test_move(self):
        self.assertIn("Aware → Engaged", self.run_event(webhook(previous={"stage_id": 80})))

    def test_backward(self):
        self.assertIn("Discovery → Engaged", self.run_event(webhook(previous={"stage_id": 73})))

    def test_transfer(self):
        self.assertIn("PIPELINE TRANSFER", self.run_event(webhook(previous={"pipeline_id": 2, "stage_id": 7})))

    def test_lost(self):
        msg = self.run_event(webhook(previous={"status": "open", "stage_id": 73}, stage_id=82, status="lost"))
        self.assertIn("DEAL LOST", msg)
        self.assertIn("Lost at Discovery", msg)
        self.assertIn("missing loss reason", msg)

    def test_status_only(self):
        self.assertIn("Reason · Not now", self.run_event(webhook(previous={"status": "open"}, status="lost", lost_reason="Not now")))

    def test_stage_only(self):
        self.assertIn("STAGE UPDATE", self.run_event(webhook(previous={"stage_id": 73}, stage_id=82)))

    def test_ignore(self):
        for body in (webhook(previous={"title": "Other"}), webhook(previous={"stage_id": 79}),
                     webhook("create", pipeline_id=3), webhook(previous={"pipeline_id": 10}, pipeline_id=2),
                     webhook(previous={"status": "lost"}, status="lost"), webhook("delete")):
            p.schedule(None, body, "fixture")
        for k, v in (("entity", "note"), ("host", "other"), ("timestamp", "2020-01-01T00:00:00Z")):
            body = webhook("create")
            body["meta"][k] = v
            p.schedule(None, body, "fixture")
        self.assertFalse(self.jobs)

    def test_preview(self):
        b = webhook("create")
        p.schedule(None, b, "fixture")
        self.env.pop("RI_P10_MODE")
        self.assertTrue(p.execute(self.http, next(iter(self.jobs.values())), b, self.env)["preview"])
        self.assertFalse(self.http.sent)

    def test_rate_limit(self):
        self.http.code = 429
        with self.assertRaises(Failure) as err:
            self.run_event(webhook("create"))
        self.assertEqual(err.exception.args[1:], ("rate_limited", 123))

    def test_ai_cannot_add_claims(self):
        self.assertEqual(p.select_context(["a", "b", "c"], lambda _: ["budget approved"]), "a. b. c.")


def test_postgres_inbox_to_queue(conn, monkeypatch):
    from ri.crm.pipedrive import receive_webhook

    monkeypatch.setenv("RI_P10_SINCE", SINCE)
    body = webhook(previous={"stage_id": 80})
    key, created = receive_webhook(conn, body)
    assert created and receive_webhook(conn, body) == (key, False)
    body["meta"]["webhook_id"] = "second"
    receive_webhook(conn, body)
    event = p.classify(body, SINCE)
    rows = conn.execute("SELECT payload FROM jobs WHERE kind='pipeline10_alert' AND idempotency_key=%s",
                        ("p10:" + event["key"],)).fetchall()
    assert [row["payload"]["inbox"] for row in rows] == [key]
