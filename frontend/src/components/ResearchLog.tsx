import { useEffect, useId, useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtDate } from "../api";
import { tr } from "../locale";
import { Badge } from "./ui";
import "../styles/research.css";

/* Research conversations on a person's or a company's page, with "Log a conversation" (pages/Research.tsx has the log and the roll-up). */

export const GROUP: Record<string, string> = { banks: "Banks", enterprises: "Enterprises", scale_ups: "Scale-ups" };
export const KIND: Record<string, string> = { market: "Market research", win: "Win interview", loss: "Loss interview", pilot: "Before a pilot" };
export const CHANNEL: Record<string, string> = { linkedin: "LinkedIn", call: "Phone or video call", email: "Email", meeting: "Meeting" };
export const STATUS: Record<string, string> = { held: "Held", planned: "Planned, not held yet", declined: "Declined to talk" };
export const APPROVAL: Record<string, string> = { pending: "waiting for approval", approved: "approved, not written yet", executing: "being written",
  executed: "written to Pipedrive", rejected: "rejected", expired: "expired", failed: "failed" };
export const TAG: Record<string, string> = { pain: "Pain", choosing: "How they choose", value_anchor: "Value anchor", gap: "Gap in the market",
  objection: "Objection", trigger: "Trigger", competitor: "Competitor named" };
export const MARKET: Record<string, string> = { uk: "UK", dach: "DACH", nordics: "Nordics", poland: "Poland", us: "US" };

export function ConvList({ items, hide }: { items: any[]; hide?: "person" | "company" }) {
  return <ul className="rs-convs">{items.map((x: any) => <li key={x.id}>
    <Link to={`/research/${x.id}`}><b>{tr(x.script)}</b></Link>
    <span className="small muted">{[hide === "company" ? null : x.company, hide === "person" ? null : x.person, tr(CHANNEL[x.channel] ?? x.channel),
      x.status === "held" ? fmtDate(x.held_at) : tr(STATUS[x.status]), x.answers === 1 ? tr("1 answer") : tr("{} answers", x.answers)].filter(Boolean).join(" · ")}</span>
    {x.sent_to_pipedrive && <Badge kind="info">{tr("Sent to Pipedrive")}</Badge>}
  </li>)}</ul>;
}

export function ResearchLog({ scope, id, name }: { scope: "person" | "org"; id: string; name: string }) {
  const [items, setItems] = useState<any[] | null>(null);
  const hid = useId();
  useEffect(() => {
    const c = new AbortController();
    setItems(null);
    api(`/api/research/conversations?${scope}=${encodeURIComponent(id)}&limit=20`, { signal: c.signal }).then((d) => setItems(d.items)).catch(() => setItems([]));
    return () => c.abort();
  }, [scope, id]);
  if (items === null) return null;
  return <section className="ac-panel rs-panel" aria-labelledby={hid}>
    <div className="rs-panel-head"><div><h2 id={hid}>{tr("Research conversations")}</h2>
      <p className="ac-purpose">{scope === "person" ? tr("What {} told us about their challenges, how they choose and what would be worth paying for.", name)
        : tr("What people at {} told us about their challenges, how they choose and what would be worth paying for.", name)}</p></div>
      <Link className="btn" to={`/research/new?${scope}=${encodeURIComponent(id)}`}>{tr("Log a conversation")}</Link></div>
    {items.length === 0 ? <p className="small muted m-0">{tr("None logged yet.")}</p> : <ConvList items={items} hide={scope === "person" ? "person" : "company"} />}
  </section>;
}
