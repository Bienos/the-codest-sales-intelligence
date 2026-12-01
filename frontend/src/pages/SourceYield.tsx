import { counted, number, tr } from "../locale";
import { useEffect, useState } from "react";
import { api } from "../api";
import { humanize } from "../components/ui";
import { Dot, FAMILY, Status } from "./Library";

/** Dollars as the app writes them elsewhere: cents under $10, whole dollars above. */
const usd = (n: number) => `$${n < 10 ? n.toFixed(2) : number(Math.round(n))}`;
const SHOWN = 12;

/** One plain status per source: live, paused automatically for bringing nothing (with its reason), paused, or having problems. */
const state = (s: any): [Dot, string] => s.auto_paused ? ["warn", "Paused automatically"] : s.status === "paused" ? ["", "Paused"]
  : s.status === "active" ? ["ok", "Live"] : s.status === "degraded" ? ["bad", "Having problems"] : ["", humanize(s.status)];

/** Library, Sources: what each source read, what reading it cost, the verified buying signals it brought and the cost of one signal, most
 *  expensive signal first. A news or regulator feed that cost AI money for 60 days and brought nothing is paused by itself; an
 *  administrator can switch it on again here. Above it, one line on how collection spends this month. */
export default function SourceYield() {
  const [days, setDays] = useState<30 | 90>(30);
  const [d, setD] = useState<any>(null); const [err, setErr] = useState(false);
  const [all, setAll] = useState(false); const [busy, setBusy] = useState<string | null>(null); const [msg, setMsg] = useState<string | null>(null);
  const load = () => api(`/api/library/source-yield?days=${days}`).then((r) => { setD(r); setErr(false); }).catch(() => setErr(true));
  useEffect(() => { load(); }, [days]);      // eslint-disable-line react-hooks/exhaustive-deps
  if (err) return null;                      // the source list below still works without these figures
  if (!d) return <section className="syield" aria-busy="true"><h3>{tr("What each source costs and brings")}</h3></section>;
  const items = (d.items as any[]).filter((s) => s.read || s.ai_calls || s.cost_usd || s.signals || s.status === "paused");
  const shown = all ? items : items.slice(0, SHOWN);
  const m = d.this_month;
  const resume = (s: any) => {
    setBusy(s.source_id); setMsg(null);
    api(`/api/admin/sources/${encodeURIComponent(s.source_id)}/resume`, { method: "POST" })
      .then(() => { setMsg(tr("{} is switched on again.", s.name)); load(); })
      .catch((e: any) => setMsg(e?.message ?? tr("It could not be switched on.")))
      .finally(() => setBusy(null));
  };
  return (
    <section className="syield" aria-labelledby="sy-h">
      <div className="syield-head">
        <h3 id="sy-h">{tr("What each source costs and brings")}</h3>
        <div className="sd-seg" role="group" aria-label={tr("Period")}>
          {([30, 90] as const).map((n) => <button key={n} type="button" aria-pressed={days === n} onClick={() => setDays(n)}>{tr("{} days", n)}</button>)}
        </div>
      </div>
      <p className="small muted mt-0">{tr("Pages and items read, what the AI reading cost, the verified buying signals each source brought and what one signal cost. A news or regulator feed that costs AI money for {} days and brings no verified signal is paused by itself.", number(d.pause_rule.window_days))}</p>
      {m && (m.skipped_free > 0 || m.ai_calls > 0) && <p className="syield-month">
        <b>{tr("How collection spends this month")}</b>{": "}
        {tr("{} set aside for free before any AI read ({} named none of our accounts); {} read by the AI in {} for {}.",
          counted(m.skipped_free, ["item", "items"], ["pozycja", "pozycje", "pozycji"]), number(m.skipped_no_account),
          counted(m.ai_items, ["item", "items"], ["pozycja", "pozycje", "pozycji"]), counted(m.ai_calls, ["call", "calls"], ["wywołanie", "wywołania", "wywołań"]), usd(m.ai_cost_usd))}
      </p>}
      {msg && <p className="small" role="status">{msg}</p>}
      <div className="syield-wrap" tabIndex={0} role="region" aria-label={tr("What each source costs and brings")}>
        <table className="lso-table syield-table">
          <thead><tr><th>{tr("Source")}</th><th>{tr("Kind")}</th><th className="num">{tr("Read")}</th><th className="num">{tr("AI cost")}</th>
            <th className="num">{tr("Signals")}</th><th className="num">{tr("Cost per signal")}</th><th>{tr("Status")}</th></tr></thead>
          <tbody>{shown.map((s) => (
            <tr key={s.source_id}>
              <td><b>{s.name}</b>{s.skipped_free > 0 && <><br /><small className="muted">{tr("{} skipped for free", number(s.skipped_free))}</small></>}</td>
              <td>{tr(FAMILY[s.family] ?? humanize(s.family))}</td>
              <td className="num">{number(s.read)}</td>
              <td className="num">{s.cost_usd > 0 ? usd(s.cost_usd) : <span className="muted">{tr("Free")}</span>}</td>
              <td className="num">{number(s.signals)}</td>
              <td className="num">{s.cost_per_signal != null ? usd(s.cost_per_signal) : s.cost_usd > 0 ? <span className="syield-none">{tr("No signal yet")}</span> : <span className="muted">-</span>}</td>
              <td><Status s={state(s)} />
                {s.status === "paused" && s.pause_reason && <div className="small muted syield-why" title={s.pause_reason}>{s.pause_reason}</div>}
                {s.status === "paused" && d.can_resume && <button type="button" className="ghost syield-on" disabled={busy === s.source_id} onClick={() => resume(s)}>{tr("Switch on again")}</button>}
              </td>
            </tr>))}
          </tbody>
        </table>
      </div>
      {items.length > SHOWN && <button type="button" className="linkish" onClick={() => setAll(!all)}>{all ? tr("Show fewer") : tr("Show all {} sources", number(items.length))}</button>}
      {items.length === 0 && <p className="small muted">{tr("Nothing read in this period yet.")}</p>}
    </section>
  );
}
