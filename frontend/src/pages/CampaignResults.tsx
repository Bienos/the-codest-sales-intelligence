import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtDate } from "../api";
import { number, tr } from "../locale";
import { Badge, Empty, Err, Skeleton } from "../components/ui";

/* Every Lemlist campaign side by side, whoever made it (backend: ri/campaign_results.py, GET /api/campaign-results).
   People, not events: a lead is someone sent at least one email; a reply is a person who replied. Opens are left out: privacy proxies
   open emails by themselves. The split by sender is shown to managers only. */

const rate = (v: number | null | undefined) => (v == null ? "–" : `${(v * 100).toFixed(1)}%`);
type Group = "campaign" | "step" | "sender";
const MIN_LEADS = 20;      // below this a reply rate is mostly chance: such rows go last and do not set the bars' scale

/** Reply rate as a bar and a percentage; the counts are in the tooltip. `top` is the best rate in the table, so the bars compare. */
function Reply({ r, top }: { r: any; top: number }) {
  const w = top > 0 && r.reply_rate ? Math.min(100, Math.max(3, (r.reply_rate / top) * 100)) : 0;
  return <span className="cr-rate" title={tr("{} of {} leads replied", r.replied, r.leads)}>
    <span className="cr-bar" aria-hidden="true"><i style={{ width: `${w}%` }} /></span><b>{rate(r.reply_rate)}</b></span>;
}

/** The bounce rate, coloured by how much it hurts delivery (amber 2 to 5%, red over 5%) instead of a warning on every row. */
function Bounce({ r }: { r: any }) {
  return <span className={`cr-bounce is-${r.bounce || "ok"}`} title={tr("{} bounced", r.bounced)}>{rate(r.bounce_rate)}</span>;
}

/** Reply rate per email in the sequence: shows which follow-up earns its place. */
function StepChart({ steps }: { steps: any[] }) {
  const shown = steps.filter((s) => s.step != null && s.leads > 0);
  if (shown.length < 2) return null;
  const top = Math.max(...shown.map((s) => s.reply_rate || 0));
  return <figure className="cr-steps">
    <figcaption className="fc-h3">{tr("Reply rate by email in the sequence")}</figcaption>
    <div className="cr-steps-bars" role="img" aria-label={shown.map((s) => `${tr("Email {}", s.step)}: ${rate(s.reply_rate)}`).join(", ")}>
      {shown.map((s) => <div key={s.step}><b>{rate(s.reply_rate)}</b><i style={{ height: `${top ? Math.max(4, (s.reply_rate / top) * 100) : 0}%` }} /><span>{tr("Email {}", s.step)}</span></div>)}
    </div>
  </figure>;
}

export function CampaignResults() {
  const [days, setDays] = useState(90);
  const [group, setGroup] = useState<Group>("campaign");
  const [d, setD] = useState<any>(null);
  const [err, setErr] = useState<unknown>(null);
  useEffect(() => { setErr(null); api(`/api/campaign-results?days=${days}`).then(setD).catch(setErr); }, [days]);
  if (err && !d) return <Err e={err} />;
  if (!d) return <Skeleton rows={4} />;
  const t = d.total;
  const raw: any[] = group === "step" ? d.steps : group === "sender" && d.senders ? d.senders : d.campaigns;
  const big = (r: any) => r.leads >= MIN_LEADS;
  const rows = group === "step" ? raw : [...raw].sort((a, b) => Number(big(b)) - Number(big(a)) || (b.reply_rate ?? -1) - (a.reply_rate ?? -1));
  const top = Math.max(0, ...(rows.some(big) ? rows.filter(big) : rows).map((r) => r.reply_rate || 0));
  // a column that is zero on every row says nothing: hide it and say so once under the table
  const cols = { interested: rows.some((r) => r.interested > 0), unsubscribed: rows.some((r) => r.unsubscribed > 0), deals: d.campaigns.some((c: any) => c.deals > 0) };
  const hidden = [!cols.interested && tr("interested"), !cols.unsubscribed && tr("opted out"), group === "campaign" && !cols.deals && tr("deals that followed")].filter(Boolean) as string[];
  const label = (r: any) => group === "campaign"
    ? <><b>{r.name}</b>{r.draft && <> <Badge>{"Draft in Lemlist"}</Badge></>}<br /><small className="muted">{r.first_sent ? tr("since {}", fmtDate(r.first_sent)) : ""}
        {r.signal_campaign && <> · <Link to={`/campaigns/${r.signal_campaign.id}`}>{tr("from a signal campaign")}</Link></>}</small></>
    : group === "step" ? (r.step == null ? <span className="muted">{tr("Step not recorded")}</span> : tr("Email {}", r.step))
      : (r.email ? (r.name || r.email) : <span className="muted">{tr("Sender not recorded")}</span>);
  return <>
    <div className="row spread end cr-head">
      <p className="small muted m-0">{tr("Every Lemlist campaign, made here or in Lemlist. People are counted once: a lead is someone sent an email, a reply is a person who replied. Opens are left out because privacy tools open emails by themselves.")}</p>
      <label className="small">{tr("Period")} <select id="cr-days" value={days} onChange={(e) => setDays(Number(e.target.value))}>
        {[30, 90, 180, 365].map((n) => <option key={n} value={n}>{tr("Last {} days", n)}</option>)}</select></label>
    </div>
    {d.campaigns.length === 0 ? <Empty title="No Lemlist activity yet">{tr("Results appear here within the hour after the first emails go out.")}</Empty> : <>
      <div className="cr-tiles">
        <div className="fc-tile"><div className="fc-label">{tr("Leads")}</div><div className="fc-val">{number(t.leads)}</div><div className="fc-note">{tr("in {} campaigns", d.campaigns.length)}</div></div>
        <div className="fc-tile"><div className="fc-label">{tr("Replied")}</div><div className="fc-val">{rate(t.reply_rate)}</div><div className="fc-note">{tr("{} people", t.replied)}</div></div>
        <div className="fc-tile"><div className="fc-label">{tr("Bounced")}</div><div className="fc-val">{rate(t.bounce_rate)}</div><div className="fc-note">{t.bounce === "ok" ? tr("under 2%: fine") : tr("over 2% hurts delivery for every campaign on the same mailboxes")}</div></div>
        <div className="fc-tile"><div className="fc-label">{tr("Deals that followed")}</div><div className="fc-val">{d.deals_total}</div><div className="fc-note">{tr("created in Pipedrive at a contacted company after its first email")}</div></div>
      </div>
      {t.bounce === "bad" && <div className="callout fc-warn"><p className="m-0">{tr("Over 5% of emails bounced. That hurts delivery for every campaign on the same mailboxes: check the lists before the next send.")}</p></div>}
      <div className="cr-body">
        <div className="cr-main">
          <div className="row spread cr-group">
            <div className="cr-seg" role="group" aria-label={tr("Group the results by")}>
              {(["campaign", "step", ...(d.senders ? ["sender"] : [])] as Group[]).map((k) => <button key={k} type="button" aria-pressed={group === k} onClick={() => setGroup(k)}>
                {tr(k === "campaign" ? "By campaign" : k === "step" ? "By email step" : "By sender")}</button>)}
            </div>
          </div>
          <div className="table-wrap" tabIndex={0} role="region" aria-label={tr("Campaign results")}>
            <table className="fc-table cr-table"><thead><tr>
              <th>{tr(group === "campaign" ? "Campaign" : group === "step" ? "Email" : "Sender")}</th><th className="num">{tr("Leads")}</th><th>{tr("Reply rate")}</th>
              <th className="num">{tr("Bounced")}</th>{cols.interested && <th className="num">{tr("Interested")}</th>}{cols.unsubscribed && <th className="num">{tr("Opted out")}</th>}
              {group === "campaign" && cols.deals && <th className="num">{tr("Deals that followed")}</th>}</tr></thead>
              <tbody>{rows.map((r: any, i: number) => <tr key={i}>
                <td>{label(r)}</td><td className="num">{number(r.leads)}{!big(r) && <><br /><small className="muted">{tr("too few to compare")}</small></>}</td><td><Reply r={r} top={top} /></td><td className="num"><Bounce r={r} /></td>
                {cols.interested && <td className="num">{r.interested}</td>}{cols.unsubscribed && <td className="num">{r.unsubscribed}</td>}
                {group === "campaign" && cols.deals && <td className="num">{r.deals}{r.won > 0 && <> <span className="muted">({tr("{} won", r.won)})</span></>}</td>}
              </tr>)}</tbody>
              <tfoot><tr><td>{tr("All campaigns")}</td><td className="num">{number(t.leads)}</td><td><Reply r={t} top={top} /></td><td className="num"><Bounce r={t} /></td>
                {cols.interested && <td className="num">{t.interested}</td>}{cols.unsubscribed && <td className="num">{t.unsubscribed}</td>}
                {group === "campaign" && cols.deals && <td className="num">{d.deals_total}</td>}</tr></tfoot>
            </table>
          </div>
          {hidden.length > 0 && <p className="small muted">{tr("Not shown because none were recorded in this period: {}.", hidden.join(", "))}</p>}
          {group === "sender" && <p className="small muted">{tr("Shown to managers only. Lemlist does not name the sender on every event, so some activity has no sender.")}</p>}
        </div>
        <StepChart steps={d.steps} />
      </div>
    </>}
    <p className="small muted">{tr("As of {}. Lemlist activity is read every hour.", fmtDate(d.as_of))}</p>
  </>;
}
