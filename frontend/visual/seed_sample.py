"""Invented sample data for the UI checks (frontend/visual/check.mjs). Run against a throwaway database only.

Usage: DATABASE_URL=... python frontend/visual/seed_sample.py   (from the repository root, after `ri.cli migrate` and `ri.cli seed`)
"""
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend" / "tests"))
import psycopg  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402
from test_r4_crm_notify import mk_user  # noqa: E402
from test_r29_buying_signals import company, event, person  # noqa: E402
from test_r36_today import TODAY, _fmt, list_signal  # noqa: E402

from ri.scoring import recompute_scores  # noqa: E402
from ri.signals.baseline import import_baseline  # noqa: E402
from ri.signals.persist import sync_rule_versions  # noqa: E402
from ri.sources.registry import seed_registry  # noqa: E402

conn = psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row)
import_baseline(conn); sync_rule_versions(conn); seed_registry(conn)
mk_user(conn, "ui-check@thecodest.co", "admin", 555)
o = {"tender": company(conn, "Nordbank Group", segment="Banking", priority="P2", score=60),
     "p1": company(conn, "Helvetia Assurance with a Rather Long Company Name AG", country="DE", segment="Insurance", priority="P1", score=90),
     "p2": company(conn, "Baltic Payments", segment="Banking", priority="P2", score=70),
     "checked": company(conn, "Kestrel Pay", priority="P3", score=40),
     "p4": company(conn, "Vistula Bank", segment="Banking", priority="P1", score=85)}
list_signal(conn, o["tender"], "S1", f"Nordbank Group opened RFx 101 for engineering suppliers; submissions close {_fmt(TODAY + timedelta(days=5))} 12:00.",
            status="Open notice — eligibility review", days_ago=6, opener="Your RFx 101 closes soon. Can The Codest apply?", who="IT Procurement")
list_signal(conn, o["p1"], "S2", "Helvetia Assurance is hiring ten engineers for its new claims platform.", days_ago=2, who="Head of Claims IT")
list_signal(conn, o["p2"], "S4", "Baltic Payments starts a payments modernisation programme.", days_ago=1, strength="Medium")
list_signal(conn, o["p4"], "S9", "Vistula Bank selected a vendor to replace its core banking platform.", days_ago=1, who="CTO")
event(conn, o["checked"], "Kestrel Pay", "funding", days=3)
person(conn, o["p1"], "Ada Clarke", "ada@helvetia.example"); person(conn, o["p1"], "Cat Lind"); person(conn, o["p4"], "Marek Wiśniewski", "marek@vistula.example")
recompute_scores(conn, datetime.now(timezone.utc))
conn.commit()
print("sample data ready")
