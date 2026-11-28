"""Signal to deal: for each kind of buying signal, what followed at the companies that showed it (Library, Signals).

For every rule, over signals first seen in the window: how many companies showed it, how many of them are linked to Pipedrive, at how many
we then wrote to someone (Lemlist, after the company's first signal of that kind), at how many someone replied, and how many Pipedrive
deals were created there afterwards and how many of those were won. Counts, never money, so sellers can see them.

"Afterwards" is not "because of": a company with a signal may have been in talks already. The numbers show which signals are followed by
conversations and deals, which is what tuning the rules needs; the seller answers (Was this useful?) sit next to them."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from .db import Conn, qa


def outcomes(conn: Conn, *, days: int = 365, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    rows = qa(conn, """
        WITH first_sig AS (
            SELECT rule_id, organization_id, min(created_at) AS t FROM signals
            WHERE organization_id IS NOT NULL AND rule_id IS NOT NULL AND created_at >= %(since)s GROUP BY 1, 2),
        crm AS (SELECT organization_id, array_agg(crm_id) AS orgs FROM crm_organizations WHERE organization_id IS NOT NULL GROUP BY 1),
        mail AS (
            SELECT e.organization_id, a.type, a.happened_at
            FROM lemlist_activities a
            JOIN people p ON p.id = a.person_id OR (a.person_id IS NULL AND lower(p.work_email) = lower(a.email))
            JOIN employment e ON e.person_id = p.id AND e.valid_to IS NULL
            WHERE a.type IN ('emailsSent', 'emailsReplied', 'linkedinReplied'))
        SELECT s.rule_id,
               count(*) AS companies,
               count(*) FILTER (WHERE c.organization_id IS NOT NULL) AS in_crm,
               count(*) FILTER (WHERE EXISTS (SELECT 1 FROM mail m WHERE m.organization_id = s.organization_id AND m.type = 'emailsSent' AND m.happened_at >= s.t)) AS contacted,
               count(*) FILTER (WHERE EXISTS (SELECT 1 FROM mail m WHERE m.organization_id = s.organization_id AND m.type <> 'emailsSent' AND m.happened_at >= s.t)) AS replied,
               count(*) FILTER (WHERE EXISTS (SELECT 1 FROM crm_deals d WHERE d.crm_org_id = ANY(c.orgs) AND d.add_time >= s.t)) AS with_deal,
               coalesce(sum((SELECT count(*) FROM crm_deals d WHERE d.crm_org_id = ANY(c.orgs) AND d.add_time >= s.t)), 0) AS deals,
               coalesce(sum((SELECT count(*) FROM crm_deals d WHERE d.crm_org_id = ANY(c.orgs) AND d.add_time >= s.t AND d.status = 'won')), 0) AS won
        FROM first_sig s LEFT JOIN crm c ON c.organization_id = s.organization_id
        GROUP BY 1""", {"since": since})
    names = {r["id"]: r["signal"] for r in qa(conn, "SELECT id, signal FROM legacy_signals")}
    out = []
    for r in rows:
        n = int(r["companies"])
        item = {"rule_id": r["rule_id"], "name": names.get(r["rule_id"]), **{k: int(r[k] or 0) for k in ("companies", "in_crm", "contacted", "replied", "with_deal", "deals", "won")}}
        item["reply_share"] = (item["replied"] / item["contacted"]) if item["contacted"] else None
        item["deal_share"] = (item["with_deal"] / n) if n else None
        out.append(item)
    out.sort(key=lambda x: (-x["with_deal"], -x["replied"], -x["companies"], x["rule_id"]))
    d = qa(conn, """SELECT count(DISTINCT s.organization_id) AS companies, count(DISTINCT s.organization_id) FILTER (WHERE c.organization_id IS NOT NULL) AS in_crm
                    FROM signals s LEFT JOIN crm_organizations c ON c.organization_id = s.organization_id
                    WHERE s.organization_id IS NOT NULL AND s.created_at >= %s""", (since,))[0]
    companies, in_crm = int(d["companies"] or 0), int(d["in_crm"] or 0)      # distinct companies: one company can show several kinds of signal
    return {"as_of": now.isoformat(), "days": days, "rules": out, "companies": companies, "in_crm": in_crm,
            "linked_share": (in_crm / companies) if companies else None}
