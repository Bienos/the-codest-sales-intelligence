import { useEffect, useState } from "react";
import { api, fmtDate } from "../api";
import { tr } from "../locale";
import { Badge, Err, Skeleton } from "../components/ui";

/* Win and loss (backend: ri/forecast/winloss.py, GET /api/forecast/win-loss). How far closed deals got is read from their stage history,
   so a deal parked before it was marked lost still shows where it really stopped. */

const money = (v: number | null | undefined) => {
  if (v == null || !isFinite(v)) return "–";
  const a = Math.abs(v);
  return a >= 1e6 ? `${(v / 1e6).toFixed(2)}M` : a >= 1e3 ? `${Math.round(v / 1e3)}k` : String(Math.round(v));
};
const pct = (v: number | null | undefined) => (v == null ? "–" : `${Math.round(v * 100)}%`);
const GROUP: Record<string, { label: string; kind: string }> = {
  fit: { label: "Not a fit", kind: "" }, sales: { label: "Sales loss", kind: "warn" }, no_reply: { label: "No response", kind: "" }, none: { label: "No reason given", kind: "bad" },
};

function Split({ rows, first, label, cur }: { rows: any[]; first: string; label: string; cur: string }) {
  return <div className="table-wrap" tabIndex={0} role="region" aria-label={tr(label)}>
    <table className="fc-table fw-table"><thead><tr><th>{tr(first)}</th><th>{tr("Won")}</th><th>{tr("Lost")}</th><th>{tr("Win rate")}</th><th>{tr("From SQL on")}</th><th>{tr("Won value")}</th></tr></thead>
      <tbody>{rows.map((r) => <tr key={r.name}><td>{tr(r.name)}</td><td className="num">{r.won}</td><td className="num">{r.lost}</td><td className="num">{pct(r.win_rate)}</td>
        <td className="num">{pct(r.sales_win_rate)}</td><td className="num">{r.won_value ? `${money(r.won_value)} ${cur}` : "–"}</td></tr>)}</tbody></table>
  </div>;
}

export function WinLoss({ pipedriveUrl }: { pipedriveUrl?: string | null }) {
  const [months, setMonths] = useState(24);
  const [d, setD] = useState<any>(null);
  const [err, setErr] = useState<unknown>(null);
  useEffect(() => { setErr(null); setD(null); api(`/api/forecast/win-loss?months=${months}`).then(setD).catch(setErr); }, [months]);
  if (err && !d) return <Err e={err} />;
  const top = d ? Math.max(1, ...d.lost_by_stage.map((s: any) => s.lost_here)) : 1;
  return <>
    <div className="row spread end fw-head">
      <p className="small muted m-0">{tr("Deals marked won or lost in Pipedrive. How far a lost deal got comes from its stage history, so parking it before closing does not hide where it stopped.")}</p>
      <label className="small">{tr("Period")} <select id="wl-months" value={months} onChange={(e) => setMonths(Number(e.target.value))}>
        {[6, 12, 24, 36].map((n) => <option key={n} value={n}>{tr("Last {} months", n)}</option>)}</select></label>
    </div>
    {!d ? <Skeleton rows={6} /> : <>
      {d.small_sample && <div className="callout fc-warn"><p className="m-0">{tr("Only {} deals were won or lost after reaching {} in this period. Treat the rates as a rough guide, not a measurement.", d.won + d.lost_late, d.sql_stage)}</p></div>}
      <div className="wl-tiles">
        <div className="fc-tile"><div className="fc-label">{tr("Won")}</div><div className="fc-val">{d.won}</div><div className="fc-note">{d.won_value ? tr("{} {} in total", money(d.won_value), d.currency) : tr("no value recorded")}{d.won_without_value ? ` · ${tr("{} without a value", d.won_without_value)}` : ""}</div></div>
        <div className="fc-tile"><div className="fc-label">{tr("Lost")}</div><div className="fc-val">{d.lost}</div><div className="fc-note">{tr("{} after reaching {}", d.lost_late, d.sql_stage)}</div></div>
        <div className="fc-tile"><div className="fc-label">{tr("Win rate from {} on", d.sql_stage)}</div><div className="fc-val">{pct(d.sales_win_rate)}</div><div className="fc-note">{tr("{} of {} decided deals", d.won, d.won + d.lost_late)}</div></div>
        <div className="fc-tile"><div className="fc-label">{tr("Win rate, all closed deals")}</div><div className="fc-val">{pct(d.win_rate)}</div><div className="fc-note">{tr("includes early qualification losses")}</div></div>
        <div className="fc-tile"><div className="fc-label">{tr("Typical time")}</div><div className="fc-val">{d.median_days_to_win ?? "–"} <small>{tr("days to win")}</small></div><div className="fc-note">{tr("{} days to lose", d.median_days_to_lose ?? "–")}</div></div>
      </div>

      <h3 className="fc-h3">{tr("Where lost deals stopped")}</h3>
      <div className="rv-checks">{d.lost_by_stage.map((s: any) => <div key={s.name} className="rv-check"><span>{s.name}</span>
        <span className="fc-src-bar" aria-hidden="true"><i style={{ width: `${(s.lost_here / top) * 100}%` }} /></span><b>{s.lost_here}</b><small className="muted">{tr("lost")}</small></div>)}</div>
      {d.lost_stage_unknown > 0 && <p className="small muted">{tr("{} lost deals have no stage history, so where they stopped is not known.", d.lost_stage_unknown)}</p>}

      <h3 className="fc-h3">{tr("Why deals were lost")}</h3>
      <p className="rv-chips">{Object.entries(d.reason_groups).filter(([, n]) => (n as number) > 0).map(([g, n]) => <Badge key={g} kind={GROUP[g].kind}>{`${tr(GROUP[g].label)}: ${n}`}</Badge>)}</p>
      {d.reasons.length > 0 && <ul className="fc-aging">{d.reasons.map((r: any) => <li key={r.reason}><b>{r.reason}</b>
        <span className="small muted">{r.n === 1 ? tr("1 deal") : tr("{} deals", r.n)}{r.late ? ` · ${tr("{} after {}", r.late, d.sql_stage)}` : ""} · {tr(GROUP[r.group].label)}</span></li>)}</ul>}
      {d.reason_groups.none > 0 && <p className="small">{tr("{} lost deals have no reason. A fixed list of lost reasons in Pipedrive (Forecast, Data quality, How to make Pipedrive ask for these) makes this section reliable.", d.reason_groups.none)}</p>}

      <h3 className="fc-h3">{tr("By lead source")}</h3>
      <Split rows={d.by_source} first="Source" label="Won and lost by lead source" cur={d.currency} />
      <h3 className="fc-h3">{tr("By owner")}</h3>
      <Split rows={d.by_owner} first="Owner" label="Won and lost by owner" cur={d.currency} />
      <p className="small muted">{d.competitors_recorded ? tr("{} competitors recorded on these deals: see Competitors, Head-to-head.", d.competitors_recorded)
        : tr("No competitor is recorded on any of these deals, so who we lose to cannot be shown yet.")}</p>

      <h3 className="fc-h3">{tr("Recently closed")}</h3>
      <ul className="fc-aging">{d.recent.map((r: any) => <li key={r.crm_id}>
        <b>{pipedriveUrl ? <a href={`${pipedriveUrl}/deal/${r.crm_id}`} target="_blank" rel="noreferrer">{r.title}</a> : r.title}{r.org ? ` · ${r.org}` : ""}</b>
        <span className="small muted">{r.closed ? fmtDate(r.closed) : ""}{r.reached_name ? ` · ${tr("got to {}", r.reached_name)}` : ""}{r.days != null ? ` · ${tr("{} days", r.days)}` : ""}{r.value ? ` · ${money(r.value)} ${d.currency}` : ""}{r.owner ? ` · ${r.owner}` : ""}</span>
        <span className="rv-chips"><Badge kind={r.status === "won" ? "ok" : GROUP[r.group]?.kind}>{r.status === "won" ? "Won" : r.reason_clean ? `${tr("Lost")}: ${r.reason_clean}` : tr("Lost, no reason")}</Badge></span></li>)}</ul>
    </>}
  </>;
}
