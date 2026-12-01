import { fmtDate } from "../api";
import { tr } from "../locale";
import "../styles/lemlist.css";

/** A person's place in Lemlist, as the API sends it (`lemlist` on people, account people and the person profile's outreach). */
export type LemlistCampaign = { campaign_id: string; campaign: string | null; campaign_status: string | null; state: string; step: number | null;
  added_at: string | null; last_at: string | null };
export type Lemlist = { state: string; campaign: string | null; campaign_status: string | null; step: number | null; last_at: string | null; count: number;
  campaigns: LemlistCampaign[] };

/** What each state means to a seller. "Not yet sent": in a running campaign, no email has gone out yet. */
export const LEMLIST_STATE: Record<string, string> = {
  in_sequence: "In sequence", not_sent: "Not yet sent", paused: "Lead paused", campaign_paused: "Paused campaign", campaign_draft: "Draft campaign",
  campaign_ended: "Campaign ended", done: "Sequence finished", replied: "Replied", interested: "Interested", not_interested: "Not interested",
  bounced: "Bounced", unsubscribed: "Unsubscribed",
};
const TONE: Record<string, string> = { replied: "ok", interested: "ok", in_sequence: "info", not_sent: "info", not_interested: "warn", paused: "warn",
  campaign_paused: "warn", campaign_draft: "off", campaign_ended: "off", done: "off", bounced: "bad", unsubscribed: "bad" };

export function lemlistLabel(state: string, step?: number | null): string {
  const label = tr(LEMLIST_STATE[state] ?? state);
  return step && ["in_sequence", "paused", "campaign_paused", "done"].includes(state) ? tr("{} · step {}", label, step) : label;
}

/** One line: the state that matters most, the campaign it is in (and how many more), and the last activity. */
export function LemlistLine({ l, short = false }: { l: Lemlist; short?: boolean }) {
  const more = l.count > 1 ? tr("+{} more", l.count - 1) : null;
  const title = l.campaigns.map((c) => `${c.campaign ?? ""}: ${lemlistLabel(c.state, c.step)}`).join("\n");
  return <span className="lem-line" title={title}>
    <i className={`lem-dot ${TONE[l.state] ?? ""}`} aria-hidden="true" />
    <span className="lem-k">{tr("Lemlist")}</span>
    <b>{lemlistLabel(l.state, l.step)}</b>
    {!short && l.campaign && <span className="lem-c">{l.campaign}{more && <small> {more}</small>}</span>}
    {short && more && <small>{more}</small>}
    {l.last_at && <span className="lem-when">{fmtDate(l.last_at)}</span>}
  </span>;
}

/** Every campaign a person is in, for the person page. */
export function LemlistCampaigns({ l }: { l: Lemlist | null | undefined }) {
  if (!l) return <p className="small m-0">{tr("Not in any Lemlist campaign.")}</p>;
  return <ul className="lem-list">{l.campaigns.map((c) => <li key={c.campaign_id}>
    <span className="lem-name">{c.campaign ?? c.campaign_id}</span>
    <span className={`lem-state ${TONE[c.state] ?? ""}`}><i className={`lem-dot ${TONE[c.state] ?? ""}`} aria-hidden="true" />{lemlistLabel(c.state, c.step)}</span>
    <span className="lem-when">{c.last_at ? tr("Last activity {}", fmtDate(c.last_at)) : c.added_at ? tr("Added {}", fmtDate(c.added_at)) : ""}</span>
  </li>)}</ul>;
}
