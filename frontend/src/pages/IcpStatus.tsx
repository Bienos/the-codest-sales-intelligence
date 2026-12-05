import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtDate, put } from "../api";
import { number, tr } from "../locale";
import { Err, PageHeader, Skeleton } from "../components/ui";
import { StatusBadge } from "../components/IcpBadge";
import "../styles/icp-status.css";

/* ICP status and the 60/40 split (build 16, GP 10, Decision 7; backend ri/icp_status.py, api/icp_status.py). Each segment of the ICP map has
   one status a manager sets. Until Decision 7 nothing is set, and the page says "not decided" rather than guessing. The split counts outbound
   touches (one per company per day) against 60% on the focus-now segments. */

const pct = (r: number | null | undefined) => (r == null ? "–" : `${Math.round(r * 100)}%`);
const VERDICT: Record<string, string> = { on_target: "Close to 60/40.", too_little_focus: "Less than 60% goes to the focus-now segments.", too_much_focus: "More than 60% goes to the focus-now segments; the rest gets less than 40%." };

export default function IcpStatus() {
  const [d, setD] = useState<any>(null);
  const [err, setErr] = useState<unknown>(null);
  const [show, setShow] = useState<string>("");
  const [busy, setBusy] = useState<string | null>(null);
  useEffect(() => { api("/api/icp-status").then(setD).catch(setErr); }, []);
  if (err && !d) return <Err e={err} />;
  if (!d) return <Skeleton rows={5} />;
  const set = async (key: string, status: string, note: string | null) => {
    setBusy(key); setErr(null);
    try { setD(await put(`/api/icp-status/${key}`, { status: status || null, note })); } catch (x) { setErr(x); } finally { setBusy(null); }
  };
  const segs = (d.segments as any[]).filter((s) => !show || (show === "none" ? !s.status : s.status === show));
  const sp = d.split;
  return <>
    <PageHeader eyebrow="Accounts" title="ICP status" sub="Where each segment of the ICP map stands: focus now, build next, research only or strategic track, and how outbound work splits against 60% on the focus-now segments and 40% on the rest." />
    {d.set_count === 0 && <p className="icp-note">{tr("Not decided yet (Decision 7). A sales manager sets each segment's status here; until then no segment is marked.")}</p>}
    <div className="cl-filter" role="group" aria-label={tr("Show segments")}>
      <button type="button" aria-pressed={!show} onClick={() => setShow("")}>{tr("All")}</button>
      {(d.statuses as any[]).map((s) => <button key={s.key} type="button" aria-pressed={show === s.key} onClick={() => setShow(show === s.key ? "" : s.key)}>{tr(s.label)}</button>)}
      <button type="button" aria-pressed={show === "none"} onClick={() => setShow(show === "none" ? "" : "none")}>{tr("Not decided")}</button>
    </div>
    {err ? <Err e={err} /> : null}
    <ul className="icp-list">{segs.map((s) => <li key={s.key} className="icp-card">
      <div className="icp-head"><span className="muted small">{s.number}</span> <b>{tr(s.label)}</b> {s.status ? <StatusBadge status={s.status} /> : <span className="icp-badge is-none">{tr("Not decided")}</span>}
        <Link className="small" to={`/accounts?icp=${s.key}`}>{tr("Companies")}</Link></div>
      <p className="m-0 small">{tr(s.scope)}{s.rule ? <> <span className="muted">{tr(s.rule)}</span></> : null}</p>
      {s.note && <p className="m-0 small icp-why">{s.note}</p>}
      <p className="m-0 small muted">{tr("{} outbound touches in the last {} days", number(s.touches), sp.window_days)}{s.share != null ? ` · ${tr("{} of ICP touches", pct(s.share))}` : ""}
        {s.updated_by ? ` · ${tr("set by {} on {}", s.updated_by, fmtDate(s.updated_at))}` : ""}</p>
      {d.can_set && <label className="icp-set small"><span>{tr("Status")}</span>
        <select value={s.status ?? ""} disabled={busy === s.key} onChange={(e) => set(s.key, e.target.value, s.note)}>
          <option value="">{tr("Not decided")}</option>
          {(d.statuses as any[]).map((x) => <option key={x.key} value={x.key}>{tr(x.label)}</option>)}
        </select></label>}
    </li>)}</ul>
    <section className="icp-split" aria-labelledby="icp-split-h">
      <h2 id="icp-split-h">{tr("Prospecting against 60/40")}</h2>
      <p className="small muted m-0">{tr("We cannot see time, so we count outbound touches: one per company per day, from lemlist and connected mailboxes, in the last {} days.", sp.window_days)}</p>
      {!sp.decided ? <p className="m-0">{tr("Mark at least one segment Focus now to see the split.")} {tr("{} outbound touches on ICP companies so far.", number(sp.touches))}</p> : <>
        <div className="icp-bar" role="img" aria-label={tr("{} on focus-now segments, target 60%", pct(sp.focus_share))}>
          <i style={{ width: `${Math.round((sp.focus_share ?? 0) * 100)}%` }} /><span className="icp-target" style={{ left: "60%" }} /></div>
        <p className="m-0"><b>{pct(sp.focus_share)}</b> {tr("on focus-now segments ({} of {} touches), against 60%.", number(sp.focus), number(sp.touches))} {tr(VERDICT[sp.verdict] ?? "")}</p>
      </>}
      {sp.outside_icp > 0 && <p className="small muted m-0">{tr("{} more touches went to companies outside the ICP and are left out.", number(sp.outside_icp))}</p>}
    </section>
  </>;
}
