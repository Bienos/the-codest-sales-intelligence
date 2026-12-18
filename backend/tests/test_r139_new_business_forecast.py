"""The forecast follows the New Business Pipeline (Pipedrive pipeline 10): Won and Lost are not funnel stages, the other eight are."""
from ri.config import Settings
from ri.forecast import service
from ri.forecast.history import load_funnel

STAGES = [(81, "New", 1), (80, "Aware", 2), (79, "Engaged", 3), (78, "Qualified", 4), (73, "Discovery", 5), (74, "Scoping", 6),
          (75, "Validation", 7), (76, "Commitment", 8), (77, "Won", 9), (82, "Lost", 10)]


def test_forecast_pipeline_follows_its_own_setting_then_the_outreach_pipeline():
    assert service.default_pipeline_id({"pipeline_id": None}, Settings(pipedrive_pipeline_id=2, forecast_pipeline_id=10)) == 10
    assert service.default_pipeline_id({"pipeline_id": None}, Settings(pipedrive_pipeline_id=2)) == 2
    assert service.default_pipeline_id({"pipeline_id": 9}, Settings(pipedrive_pipeline_id=2, forecast_pipeline_id=10)) == 9      # saved on the page: wins


def test_funnel_of_the_new_pipeline_keeps_eight_stages(conn):
    for sid, name, order in STAGES:
        conn.execute("INSERT INTO crm_stages(crm_id, pipeline_id, name, order_nr, is_deleted, synced_at) VALUES (%s,10,%s,%s,false,now())", (sid, name, order))
    # a stage of the old pipeline with a clashing name must not leak in
    conn.execute("INSERT INTO crm_stages(crm_id, pipeline_id, name, order_nr, is_deleted, synced_at) VALUES (7,2,'DISCOVERY',3,false,now())")
    conn.commit()
    s = service.DEFAULTS
    f = load_funnel(conn, 10, s["parking_stage_names"], s["won_stage_names"])
    assert [st.name for st in f.stages] == ["New", "Aware", "Engaged", "Qualified", "Discovery", "Scoping", "Validation", "Commitment"]
    assert f.won_ids == {77} and f.parking_ids == {82}
