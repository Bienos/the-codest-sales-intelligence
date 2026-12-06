"""ICP status badges and the 60/40 split (build 16 of docs/plans/playbooks-into-the-platform-2026-12-05.md; GP 10, Decision 7).

Each of the five ICP segments (``ri.icp.SEGMENTS``) gets one status a manager sets: focus now, build next, research only or strategic
track. Until Decision 7 is taken nothing is set, and every page says "not decided" instead of guessing from the map's priorities.

The split: GP 10 puts 60% of prospecting time on the focus-now segments and 40% on the rest. We cannot see time, so we count the nearest
thing we hold: outbound touches in the last WINDOW_DAYS days, one per company per day (a lemlist email or LinkedIn step, or an outbound
email or meeting from a connected mailbox), each given its company's ICP segment. Touches on companies outside the ICP are shown apart
and left out of the split.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from .db import Conn, qa
from .icp import ICP_SEGMENTS, SEGMENTS

STATUSES = ("focus_now", "build_next", "research_only", "strategic")
STATUS_LABEL = {"focus_now": "Focus now", "build_next": "Build next", "research_only": "Research only", "strategic": "Strategic track"}
TARGET_FOCUS = 0.60            # GP 10: 60% of prospecting on the focus-now segments, 40% on the rest
WINDOW_DAYS = 30
NOTE_MAX = 300


def statuses(conn: Conn) -> dict[str, dict[str, Any]]:
    return {r["segment"]: r for r in qa(conn, "SELECT * FROM icp_segment_status")}


def touches(conn: Conn, now: datetime, days: int = WINDOW_DAYS) -> dict[str, int]:
    """Outbound touches per ICP segment ('other' for everything else), one per company per day."""
    from .journey import SENT_TYPES
    rows = qa(conn, """
        WITH t AS (
          SELECT e.organization_id, la.happened_at::date AS day FROM lemlist_activities la
            JOIN employment e ON e.person_id = la.person_id AND e.valid_to IS NULL
            WHERE la.type = ANY(%(sent)s) AND la.happened_at > %(since)s AND la.happened_at <= %(now)s
          UNION
          SELECT coalesce(ci.organization_id, e.organization_id), ci.occurred_at::date FROM contact_interactions ci
            LEFT JOIN employment e ON e.person_id = ci.person_id AND e.valid_to IS NULL
            WHERE ci.occurred_at > %(since)s AND ci.occurred_at <= %(now)s AND (ci.direction IN ('out', 'both') OR ci.channel = 'meeting'))
        SELECT coalesce(o.icp_segment, 'other') AS seg, count(*) AS n FROM t JOIN organizations o ON o.id = t.organization_id
        WHERE t.organization_id IS NOT NULL GROUP BY 1""", {"sent": list(SENT_TYPES), "since": now - timedelta(days=days), "now": now})
    out = {k: 0 for k in (*ICP_SEGMENTS, "other")}
    for r in rows:
        out[r["seg"] if r["seg"] in ICP_SEGMENTS else "other"] += int(r["n"])
    return out


def board(conn: Conn, now: datetime | None = None, *, split: bool = True) -> dict[str, Any]:
    """Every segment with its status (or none), its touches in the window, and the split against 60/40 (without `split`: statuses only)."""
    now = now or datetime.now(timezone.utc)
    st = statuses(conn)
    t = touches(conn, now) if split else {k: 0 for k in (*ICP_SEGMENTS, "other")}
    icp_total = sum(t[k] for k in ICP_SEGMENTS)
    segs = []
    for k in ICP_SEGMENTS:
        s, row = SEGMENTS[k], st.get(k)
        segs.append({"key": k, "number": s.number, "label": s.label, "priority": s.priority, "scope": s.scope, "rule": s.rule,
                     "status": row["status"] if row else None, "note": row["note"] if row else None,
                     "updated_by": row["updated_by"] if row else None, "updated_at": row["updated_at"].isoformat() if row else None,
                     "touches": t[k], "share": round(t[k] / icp_total, 3) if icp_total else None})
    focus = [x["key"] for x in segs if x["status"] == "focus_now"]
    on_focus = sum(t[k] for k in focus)
    split = {"window_days": WINDOW_DAYS, "target_focus": TARGET_FOCUS, "touches": icp_total, "outside_icp": t["other"], "decided": bool(focus),
             "focus": on_focus, "rest": icp_total - on_focus, "focus_share": round(on_focus / icp_total, 3) if (focus and icp_total) else None}
    if split["focus_share"] is not None:
        gap = split["focus_share"] - TARGET_FOCUS
        split["verdict"] = "on_target" if abs(gap) <= 0.05 else ("too_little_focus" if gap < 0 else "too_much_focus")
    return {"as_of": now.isoformat(), "segments": segs, "split": split, "statuses": [{"key": k, "label": STATUS_LABEL[k]} for k in STATUSES],
            "set_count": len(st)}


def segment_status_map(conn: Conn) -> dict[str, str]:
    """segment -> status, for badges on other pages."""
    return {k: v["status"] for k, v in statuses(conn).items()}
