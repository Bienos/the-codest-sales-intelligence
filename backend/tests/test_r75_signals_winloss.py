"""Signal to deal (what followed each kind of buying signal) and win and loss (how far closed deals got and why they were lost).
Names are invented."""
from datetime import timedelta

import pytest

from ri import signal_outcomes as so
from ri.forecast import winloss as wl
from ri.forecast.history import load_funnel
from test_r11_hunters import _org, _signal
from test_r64_forecast import NOW, add_history, api, seed_stages  # noqa: F401  (api is a fixture)

T0 = NOW - timedelta(days=100)


def one(v, cur):
    return float(v)


# ------------------------------------------------------------------ signal to deal
def test_what_followed_each_signal_is_counted_per_company_after_the_signal(conn):
    a = _org(conn, "Synthetic Leeds Bank", "GB", "Bank", 5000, "leeds.example")
    b = _org(conn, "Synthetic Malmo Insurer", "SE", "Insurance", 3000, "malmo.example")
    c = _org(conn, "Synthetic Graz Fintech", "AT", "Fintech", 200, "graz.example")
    _signal(conn, a, "COM-06")
    _signal(conn, b, "COM-06")
    _signal(conn, c, "SRC-01")
    _signal(conn, a, "SRC-01")                                              # one company, two kinds of signal
    conn.execute("update signals set created_at = now() - interval '10 days'")
    conn.execute("insert into crm_organizations(crm_id, name, organization_id) values (1,'Leeds Bank',%s), (2,'Graz Fintech',%s)", (a, c))
    pid = str(conn.execute("insert into people(full_name, work_email) values ('Ann','ann@leeds.example') returning id").fetchone()["id"])
    conn.execute("insert into employment(person_id, organization_id, title) values (%s,%s,'CTO')", (pid, a))
    for i, (typ, days) in enumerate([("emailsSent", 8), ("emailsReplied", 7)]):
        conn.execute("insert into lemlist_activities(id, type, email, person_id, happened_at) values (%s,%s,'ann@leeds.example',%s, now() - make_interval(days => %s))",
                     (f"e{i}", typ, pid, days))
    conn.execute("insert into crm_deals(crm_id, title, crm_org_id, pipeline_id, stage_id, status, add_time) values "
                 "(1,'Leeds core',1,2,7,'won', now() - interval '5 days'), (2,'Leeds old',1,2,7,'lost', now() - interval '200 days'), "
                 "(3,'Graz app',2,2,7,'open', now() - interval '30 days')")                  # Graz: the deal came before the signal
    r = so.outcomes(conn)
    by = {x["rule_id"]: x for x in r["rules"]}
    com = by["COM-06"]
    assert (com["companies"], com["in_crm"], com["contacted"], com["replied"], com["with_deal"], com["deals"], com["won"]) == (2, 1, 1, 1, 1, 1, 1)
    assert com["reply_share"] == 1.0 and com["deal_share"] == 0.5
    src = by["SRC-01"]
    assert (src["companies"], src["in_crm"], src["with_deal"]) == (2, 2, 1)                       # Leeds yes, Graz's deal is older
    assert r["rules"][0]["rule_id"] in ("COM-06", "SRC-01") and (r["companies"], r["in_crm"]) == (3, 2)   # distinct companies


# ------------------------------------------------------------------ win and loss
def lost(conn, deal_id, reason, days_after_start):
    conn.execute("update crm_deals set status='lost', lost_reason=%s, lost_time=%s where crm_id=%s", (reason, T0 + timedelta(days=days_after_start), deal_id))


@pytest.fixture()
def closed(conn):
    seed_stages(conn)
    add_history(conn, 1, [(10, 0), (7, 10), (12, 30)], "won", value=80000)                 # won straight from SQL
    add_history(conn, 2, [(10, 0), (7, 5), (12, 20), (13, 40), (11, 60)], "lost")          # reached Proposal, parked, then lost
    lost(conn, 2, "No budget", 70)
    add_history(conn, 3, [(10, 0)], "lost")                                                # lost at the first stage
    lost(conn, 3, "spam", 3)
    add_history(conn, 4, [(10, 0), (7, 8)], "lost")                                        # lost in Discovery, no reason
    lost(conn, 4, None, 20)
    add_history(conn, 5, [(10, 0), (7, 8), (12, 15)], "lost")
    lost(conn, 5, "Out  ICP", 25)
    return load_funnel(conn, 2, ["Marketing Nurturing"], ["Active Delivery"])


def test_win_loss_reads_how_far_deals_got_from_history_and_groups_reasons(conn, closed):
    w = wl.win_loss(conn, closed, one, months=24, now=NOW)
    assert (w["won"], w["lost"], w["lost_late"]) == (1, 4, 2)                               # deals 2 and 5 reached SQL or later
    assert w["win_rate"] == pytest.approx(1 / 5) and w["sales_win_rate"] == pytest.approx(1 / 3) and w["small_sample"]
    at = {s["name"]: s["lost_here"] for s in w["lost_by_stage"]}
    assert at == {"Webform MQL": 1, "DISCOVERY": 1, "SQL": 1, "Proposal/Shortlist": 1, "Commercials/NDA": 0}   # not "Marketing Nurturing"
    assert w["reason_groups"] == {"fit": 2, "no_reply": 0, "sales": 1, "none": 1}
    assert {r["reason"] for r in w["reasons"]} == {"no budget", "spam", "out icp"}
    rec = {r["crm_id"]: r for r in w["recent"]}
    assert rec[1]["reached_name"] == "Commercials/NDA" and rec[2]["reached_name"] == "Proposal/Shortlist" and rec[2]["group"] == "sales"
    assert w["won_value"] == 80000 and w["median_days_to_win"] == 30 and w["competitors_recorded"] == 0     # won_time is day 30
    assert w["by_owner"][0]["won"] + w["by_owner"][0]["lost"] == 5


def test_win_loss_window_leaves_out_older_closes(conn, closed):
    assert wl.win_loss(conn, closed, one, months=3, now=NOW)["lost"] == 3                    # 3 months back is day 9: days 20, 25, 70 in, day 3 out


def test_reason_groups():
    assert wl.reason_group("No potential") == ("fit", "no potential")
    assert wl.reason_group("chose another partner")[0] == "sales" and wl.reason_group("No response")[0] == "no_reply"
    assert wl.reason_group("  ") == ("none", None)


def test_api_permissions(api):
    c, h = api
    assert c.get("/api/forecast/win-loss", headers=h("bdm")).status_code == 403
    assert c.get("/api/forecast/win-loss?months=12", headers=h("mgr")).json()["months"] == 12
    r = c.get("/api/signals/outcomes", headers=h("bdm"))                                     # counts only: sellers may read it
    assert r.status_code == 200 and r.json()["days"] == 365
    assert c.get("/api/signals/outcomes?days=5", headers=h("bdm")).status_code == 422
