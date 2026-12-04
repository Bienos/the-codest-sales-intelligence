"""Lemlist outcomes written back to the Global lead database (owner's decision of 4 Dec 2026): off by default, forward only, five columns,
rows re-checked by Contact ID before writing, text written as text. The sheet here is in memory; no network.

All data here is SYNTHETIC (invented names, example.invalid addresses)."""
import json
import re
from datetime import datetime, timezone

import httpx
import jwt
import pytest

from ri.config import Settings
from ri.jobs.handlers import build_handlers
from ri.jobs.queue import JobError
from ri.scheduler import sheet_writeback_step
from ri.sheets import contracts as C
from ri.sheets.client import SCOPE, ConnectorBlocked, GoogleSheetsClient, TabInfo
from ri.sheets.writeback import WRITE_SCOPE, GoogleSheetsWriter, row_changes, run

HEAD = next(ct.headers for ct in C.contracts_for("C") if ct.title == "LEADS")
FORMULA = '=HYPERLINK("https://evil.example.invalid","x")'


def col(h):
    return HEAD.index(h)


def letter_index(s):
    n = 0
    for ch in s:
        n = n * 26 + ord(ch) - 64
    return n - 1


class FakeSheet:
    """The LEADS tab in memory, with the one write call the real writer has. `on_recheck` runs before the third read (the re-check)."""

    def __init__(self, rows, head=HEAD):
        self.grid = [list(head)] + [[r.get(h, "") for h in head] for r in rows]
        self.writes, self.reads, self.on_recheck = [], 0, None

    def get_tabs(self, wb):
        return [TabInfo("1", "LEADS", len(self.grid), len(self.grid[0]), 1), TabInfo("2", "ACCOUNTS", 1, 1, 1)]

    def get_values(self, wb, title, first_row, last_row, last_col):
        self.reads += 1
        if self.reads == 3 and self.on_recheck:
            self.on_recheck(self)
        return [list(r[:last_col]) for r in self.grid[first_row - 1:last_row]]

    def write_cells(self, wb, data, *, as_typed=False):
        self.writes.append((as_typed, data))
        for d in data:
            m = re.fullmatch(r"'LEADS'!([A-Z]+)(\d+)", d["range"])
            self.grid[int(m.group(2)) - 1][letter_index(m.group(1))] = d["values"][0][0]
        return {}

    def row(self, cid):
        r = next(r for r in self.grid[1:] if r[col("Contact ID")] == cid)
        return {h: r[col(h)] for h in ("Campaign", "Outreach status", "Last contacted", "Email status", "Outreach permission")}


def person(conn, cid, *, state=None, status=None, paused=False, campaign="Synthetic Fintech Q4", campaign_status="running", sent=None):
    email = f"{cid.lower()}@synthetic-bank.example.invalid"
    pid = str(conn.execute("insert into people(full_name, work_email) values (%s,%s) returning id", (f"Person {cid}", email)).fetchone()["id"])
    conn.execute("insert into person_sources(person_id, system, external_id, detail) values (%s,'sheets',%s,'{}')", (pid, f"C:{cid}"))
    if state is not None:
        conn.execute("insert into lemlist_campaign_leads(campaign_id, campaign_name, campaign_status, email, person_id, state, status, is_paused) "
                     "values (%s,%s,%s,%s,%s,%s,%s,%s)", (f"cam_{campaign[:12]}", campaign, campaign_status, email, pid, state, status, paused))
    if sent:
        conn.execute("insert into lemlist_activities(id, type, email, campaign_id, campaign_name, person_id, happened_at) values (%s,'emailsSent',%s,%s,%s,%s,%s)",
                     (f"act_{cid}", email, f"cam_{campaign[:12]}", campaign, pid, sent))
    return pid


def at(day):
    return datetime(2026, 12, day, 9, 30, tzinfo=timezone.utc) if day > 0 else datetime(2026, 11, -day, 9, 30, tzinfo=timezone.utc)


ROWS = [
    {"Contact ID": "L00001", "Outreach status": "Not contacted"},                                                # emailed: Active campaign
    {"Contact ID": "L00002", "Outreach status": "Positive reply", "Last contacted": "21/11/2026", "Campaign": "Synthetic Fintech Q4"},
    {"Contact ID": "L00003", "Outreach status": "Active campaign", "Email status": "Verified", "Campaign": "Synthetic Fintech Q4"},
    {"Contact ID": "L00004", "Outreach status": "Queued", "Campaign": "Synthetic Fintech Q4"},                   # a failed send, not a bounce
    {"Contact ID": "L00005", "Outreach permission": "Review required"},                                         # unsubscribed
    {"Contact ID": "L00006", "Outreach status": "Called twice", "Campaign": "My own label", "Last contacted": "soon"},  # a person's words
    {"Contact ID": "L00007", "Outreach status": "Not contacted"},                                               # paused on purpose
    {"Contact ID": "L00008", "Outreach status": "Not contacted"},                                               # in a draft campaign
    {"Contact ID": "L00009", "Outreach status": "Not contacted"},
    {"Contact ID": "L00009", "Outreach status": "Not contacted"},                                               # the same ID twice: skipped
    {"Contact ID": "L00010", "Outreach status": "Not contacted"},                                               # not in the platform
    {"Contact ID": "L00011", "Outreach status": ""},                                                            # a campaign named like a formula
    {"Contact ID": "L00012", "Outreach status": "Do not contact", "Outreach permission": "Do not contact (existing supplier)"},
]


@pytest.fixture()
def sheet(conn):
    person(conn, "L00001", state="emailsSent", status="inProgress", sent=at(1))
    person(conn, "L00002", state="emailsReplied", status="done", sent=at(-20))
    person(conn, "L00003", state="emailsBounced", status="done", sent=at(-28))
    person(conn, "L00004", state="emailsFailed", status="done")
    person(conn, "L00005", state="emailsUnsubscribed", status="done", sent=at(-25))
    person(conn, "L00006", state="emailsSent", status="inProgress", sent=at(2))
    person(conn, "L00007", state="emailsSent", status="paused", paused=True, sent=at(-27))
    person(conn, "L00008", state="imported", status="review", campaign="Synthetic Draft", campaign_status="draft")
    person(conn, "L00009", state="emailsSent", status="inProgress", sent=at(1))
    person(conn, "L00011", state="imported", status="review", campaign=FORMULA, campaign_status="running")
    person(conn, "L00012", state="emailsUnsubscribed", status="done")
    conn.commit()
    return FakeSheet(ROWS)


def test_a_dry_run_writes_nothing_and_says_what_it_would_write(conn, sheet):
    rep = run(conn, sheet, write=False)
    assert rep["mode"] == "dry_run" and sheet.writes == [] and sheet.reads == 2
    assert rep["duplicate_contact_ids"] == 1 and rep["rows_linked"] == 10
    changed = {e["contact_id"] for e in rep["examples"]}
    assert changed == {"L00001", "L00003", "L00005", "L00007", "L00008", "L00011", "L00012"}
    assert rep["rows_that_would_change"] == 7 and rep["by_status"] == {"Active campaign": 1, "Bounced": 1, "Opted out": 1, "Queued": 2}
    assert not any(h["operation"] == "sheet_writeback" for h in conn.execute("select operation from audit_events"))


def test_writes_move_forward_only_and_touch_five_columns(conn, sheet):
    rep = run(conn, sheet, write=True)
    assert rep["mode"] == "written" and rep["rows_changed"] == 7 and rep["skipped_moved_rows"] == 0
    assert sheet.row("L00001") == {"Campaign": "Synthetic Fintech Q4", "Outreach status": "Active campaign", "Last contacted": "2026-12-01",
                                   "Email status": "", "Outreach permission": ""}
    assert sheet.row("L00002") == {**sheet.row("L00002"), "Outreach status": "Positive reply", "Last contacted": "21/11/2026"}   # a person's grade stays
    assert sheet.row("L00003")["Outreach status"] == "Bounced" and sheet.row("L00003")["Email status"] == "Invalid"
    assert sheet.row("L00004") == {"Campaign": "Synthetic Fintech Q4", "Outreach status": "Queued", "Last contacted": "", "Email status": "",
                                   "Outreach permission": ""}
    assert sheet.row("L00005")["Outreach status"] == "Opted out" and sheet.row("L00005")["Outreach permission"] == "Do not contact"
    assert sheet.row("L00006") == {"Campaign": "My own label", "Outreach status": "Called twice", "Last contacted": "soon", "Email status": "",
                                   "Outreach permission": ""}
    assert sheet.row("L00007")["Outreach status"] == "Not contacted" and sheet.row("L00007")["Last contacted"] == "2026-11-27"
    assert sheet.row("L00008")["Outreach status"] == "Queued" and sheet.row("L00008")["Campaign"] == "Synthetic Draft"
    assert [r[col("Outreach status")] for r in sheet.grid[1:] if r[0] == "L00009"] == ["Not contacted", "Not contacted"]
    # a status a person typed that is not one of ours ("Do not contact") stays; the permission already says no, so it stays too
    assert sheet.row("L00012")["Outreach status"] == "Do not contact" and sheet.row("L00012")["Outreach permission"] == "Do not contact (existing supplier)"
    # text as text (the formula-like campaign name is plain text), the date as a date
    raw = [d for typed, data in sheet.writes if not typed for d in data]
    typed = [d for is_typed, data in sheet.writes if is_typed for d in data]
    assert {d["values"][0][0] for d in typed} == {"2026-12-01", "2026-11-28", "2026-11-25", "2026-11-27"}
    assert FORMULA in {d["values"][0][0] for d in raw} and all(not d["values"][0][0].startswith("20") for d in raw)
    assert all(re.fullmatch(r"'LEADS'![A-Z]+\d+", d["range"]) for d in raw + typed)
    assert conn.execute("select count(*) as c from audit_events where operation='sheet_writeback'").fetchone()["c"] == 1
    # nothing left to say: a second run writes nothing
    again = run(conn, sheet, write=True)
    assert again["rows_changed"] == 0 and len(sheet.writes) == 2


def test_rows_that_moved_before_the_write_are_skipped(conn, sheet):
    def sort_rows(s):          # someone sorts the tab between the read and the write: L00001 and L00003 swap places
        i1 = next(i for i, r in enumerate(s.grid) if r[0] == "L00001")
        i3 = next(i for i, r in enumerate(s.grid) if r[0] == "L00003")
        s.grid[i1], s.grid[i3] = s.grid[i3], s.grid[i1]
    sheet.on_recheck = sort_rows
    rep = run(conn, sheet, write=True)
    assert rep["skipped_moved_rows"] == 2 and rep["rows_changed"] == 5
    assert sheet.row("L00001")["Outreach status"] == "Not contacted" and sheet.row("L00003")["Outreach status"] == "Active campaign"
    assert run(conn, sheet, write=True)["rows_changed"] == 2          # found at their new rows next time


def test_a_cap_leaves_the_rest_for_the_next_run_and_a_changed_header_pauses(conn, sheet):
    rep = run(conn, sheet, write=True, max_cells=4)
    assert rep["cells"] <= 4 and rep["left_for_next_run"] > 0
    drifted = FakeSheet(ROWS, head=tuple("Status" if h == "Outreach status" else h for h in HEAD))
    rep = run(conn, drifted, write=True)
    assert rep["status"] == "paused_schema_drift" and rep["missing"] == ["Outreach status"] and drifted.writes == []


def test_row_rules():
    m = {"state": "in_sequence", "step": 2, "campaign": "C1", "lemlist_state": "emailsSent"}
    assert row_changes({"Outreach status": "Replied", "Campaign": "C0"}, m, None) == {}                    # never backwards
    assert row_changes({"Outreach status": "", "Campaign": "C0"}, m, None) == {"Outreach status": "Active campaign", "Campaign": "C1"}
    assert row_changes({"Outreach status": "Meeting booked", "Campaign": "C1"}, {**m, "state": "unsubscribed"}, None) == {"Outreach permission": "Do not contact"}
    assert row_changes({"Outreach status": "Not contacted", "Campaign": ""}, {**m, "state": "paused"}, None) == {"Campaign": "C1"}      # no status
    when = datetime(2026, 12, 3, tzinfo=timezone.utc)
    assert row_changes({"Last contacted": "2026-12-03"}, None, when) == {}
    assert row_changes({"Last contacted": "12/04/2026"}, None, when) == {}                  # 12 Apr or 4 Dec: 4 Dec is later, so left alone
    assert row_changes({"Last contacted": "02/12/2026"}, None, when) == {"Last contacted": "2026-12-03"}     # 2 Dec or 12 Feb: both earlier
    assert row_changes({"Last contacted": "soon"}, None, when) == {}                        # not a date: a person's note
    assert row_changes({"Last contacted": ""}, None, when) == {"Last contacted": "2026-12-03"}


# ------------------------------------------------------------------------------------------------ the switch, the job, the writer
def test_off_by_default_and_hourly_at_half_past_when_on(conn):
    half_past = datetime(2026, 12, 4, 10, 31, tzinfo=timezone.utc)
    assert sheet_writeback_step(conn, Settings(), half_past) == {}
    on = Settings(sheet_writes_enabled=True)
    assert sheet_writeback_step(conn, on, half_past) == {"sheet_writeback_skipped": "not set: GOOGLE_SERVICE_ACCOUNT_JSON"}
    on = Settings(sheet_writes_enabled=True, google_service_account_json="{}")
    assert sheet_writeback_step(conn, on, datetime(2026, 12, 4, 10, 5, tzinfo=timezone.utc)) == {}
    assert "sheet_writeback_job" in sheet_writeback_step(conn, on, half_past)
    assert sheet_writeback_step(conn, on, half_past) == {}                                   # once an hour
    assert conn.execute("select count(*) as c from jobs where kind='sheet_writeback'").fetchone()["c"] == 1


def test_the_job_is_blocked_without_a_service_account(conn, monkeypatch):
    for k in ("GOOGLE_SERVICE_ACCOUNT_JSON", "GOOGLE_APPLICATION_CREDENTIALS"):
        monkeypatch.delenv(k, raising=False)
    handler = build_handlers(connector_factory=lambda sid: None)["sheet_writeback"]
    with pytest.raises(JobError) as e:
        handler(conn, {"id": "x", "payload": {"by": "test"}})
    assert e.value.error_class == "access_denied"


def test_only_the_writer_asks_google_for_write_access():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    pem = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    key = json.dumps({"client_email": "sa@synthetic.example.invalid", "private_key": pem, "token_uri": "https://oauth2.example.invalid/token"})
    seen = {"scopes": [], "bodies": [], "status": 200}

    def handle(req: httpx.Request) -> httpx.Response:
        if req.url.host == "oauth2.example.invalid":
            assertion = dict(x.split("=", 1) for x in req.content.decode().split("&"))["assertion"]
            seen["scopes"].append(jwt.decode(assertion, options={"verify_signature": False})["scope"])
            return httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
        seen["bodies"].append((str(req.url), json.loads(req.content)))
        return httpx.Response(seen["status"], json={"totalUpdatedCells": 1})

    http = httpx.Client(transport=httpx.MockTransport(handle))
    GoogleSheetsClient(None, credentials_json=key, http=http)._bearer()
    w = GoogleSheetsWriter(None, credentials_json=key, http=http)
    w.write_cells("wb1", [{"range": "'LEADS'!B2", "values": [["Queued"]]}])
    w.write_cells("wb1", [{"range": "'LEADS'!C2", "values": [["2026-12-04"]]}], as_typed=True)
    assert seen["scopes"] == [SCOPE, WRITE_SCOPE] and SCOPE.endswith("spreadsheets.readonly")
    assert [(u.split("/spreadsheets/")[-1], b["valueInputOption"]) for u, b in seen["bodies"]] == [("wb1/values:batchUpdate", "RAW"),
                                                                                                   ("wb1/values:batchUpdate", "USER_ENTERED")]
    seen["status"] = 403
    with pytest.raises(ConnectorBlocked, match="Editor"):
        w.write_cells("wb1", [{"range": "'LEADS'!B2", "values": [["Queued"]]}])
    assert not hasattr(GoogleSheetsClient, "write_cells")
