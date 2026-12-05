"""Build 5 on Today: a past champion seen at a target account leads that company's item, with who should write. People and companies are
invented."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from test_r29_buying_signals import company
from test_r36_today import _brief, world  # noqa: F401 - fixture used by name

from ri import champions as C
from ri.signals.moves import emit_contact_moves

NOW = datetime.now(timezone.utc)


def test_a_past_champion_at_a_target_leads_its_company_on_today_with_who_should_write(world, conn):  # noqa: F811
    client = company(conn, "Acme Insurance", eligibility="Out of scope")
    conn.execute("insert into crm_organizations(crm_id, organization_id, name, owner_id, link_status) values (8801,%s,'Acme Insurance',555,'linked')", (client,))
    pid = str(conn.execute("insert into people(full_name) values ('Liv Berg') returning id").fetchone()["id"])
    conn.execute("insert into crm_persons(crm_id, person_id, name) values (71,%s,'Liv Berg')", (pid,))
    conn.execute("insert into employment(person_id, organization_id, title, observed_at, valid_to) values (%s,%s,'CTO',%s,%s)",
                 (pid, client, NOW - timedelta(days=500), NOW - timedelta(days=20)))
    conn.execute("insert into crm_deals(crm_id, crm_org_id, title, owner_id, status, person_crm_id, won_time) values (9901,8801,'Claims platform',555,'won',71,%s)",
                 (NOW - timedelta(days=300),))
    kestrel = world["o"]["checked"]                                       # Kestrel Pay: a target with a fresh funding signal of its own
    conn.execute("insert into employment(person_id, organization_id, title, observed_at, evidence_url, verification_status) "
                 "values (%s,%s,'Head of Engineering',%s,'https://www.linkedin.com/in/liv-berg','provider_reported')", (pid, kestrel, NOW - timedelta(days=2)))
    # a second past champion joins Tender Bank, whose tender closes in five days: the tender leads, the champion line stays on it
    max_ = str(conn.execute("insert into people(full_name) values ('Max Holm') returning id").fetchone()["id"])
    conn.execute("insert into crm_persons(crm_id, person_id, name) values (72,%s,'Max Holm')", (max_,))
    conn.execute("insert into employment(person_id, organization_id, title, observed_at, valid_to) values (%s,%s,'Head of QA',%s,%s)",
                 (max_, client, NOW - timedelta(days=500), NOW - timedelta(days=20)))
    conn.execute("insert into crm_deals(crm_id, crm_org_id, title, owner_id, status, person_crm_id, won_time) values (9902,8801,'QA',555,'won',72,%s)", (NOW - timedelta(days=90),))
    conn.execute("insert into employment(person_id, organization_id, title, observed_at, evidence_url, verification_status) "
                 "values (%s,%s,'CIO',%s,'https://www.linkedin.com/in/max-holm','provider_reported')", (max_, world["o"]["tender"], NOW - timedelta(days=1)))
    assert C.champion_of(conn, pid)["client"] == "Acme Insurance"
    assert emit_contact_moves(conn, NOW)["move_signals"] == 2
    conn.commit()
    print("DBG", conn.execute("select s.status, s.verification_status sv, s.strength, s.demand_tier, s.expires_at, e.verification_status ev, e.lifecycle_status, e.lane, e.is_historical_replay, coalesce(e.event_at, e.pub_at, s.effective_from) happened, s.evidence_claim_ids from signals s join events e on e.id=s.event_id where s.rule_id='REL-03'").fetchall())
    print("DBG2", conn.execute("select c.status, c.anchor_verified, c.claim_kind, c.object_json, c.source_document_id, c.valid_to from claims c where c.id in (select unnest(evidence_claim_ids) from signals where rule_id='REL-03')").fetchall())
    b = _brief(world)
    [item] = [a for a in b["actions"] + (b["queue"] if isinstance(b["queue"], list) else []) if (a.get("organization") or {}).get("id") == kestrel]
    assert item["rule_id"] == "REL-03" and "championed our work at Acme Insurance" in item["text"]
    assert item["champion"] == {"client": "Acme Insurance", "from": "bdm"}          # the deal owner, who knew them
    assert item["person"]["name"] == "Liv Berg"
    [tender] = [a for a in b["actions"] + (b["queue"] if isinstance(b["queue"], list) else []) if (a.get("organization") or {}).get("id") == world["o"]["tender"]]
    assert tender["kind"] == "tender" and tender["champion"] == {"client": "Acme Insurance", "from": "bdm"}
    # someone who asked not to be contacted is never put on the list
    conn.execute("update people set suppressed=true where id=%s", (pid,))
    conn.commit()
    b = _brief(world)
    assert not [a for a in b["actions"] + (b["queue"] if isinstance(b["queue"], list) else []) if a.get("rule_id") == "REL-03"]
