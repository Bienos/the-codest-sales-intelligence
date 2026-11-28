import { useEffect, useState } from "react";
import { api, fmtDateTime } from "../api";
import { tr } from "../locale";

/* Data trust strip (backend: ri/freshness.py, GET /api/data-trust). One dot per feed behind the page, with how old it is. Open it to see
   each feed's promise; administrators also see who fixes it and how. Shows nothing until it has loaded, and nothing on error. */

const ago = (s: number | null) => s == null ? tr("never") : s < 3600 ? tr("{} min ago", Math.max(1, Math.round(s / 60))) : s < 172800 ? tr("{} h ago", Math.round(s / 3600)) : tr("{} days ago", Math.round(s / 86400));
const promise = (s: number) => s < 7200 ? tr("{} min", Math.round(s / 60)) : s < 172800 ? tr("{} h", Math.round(s / 3600)) : tr("{} days", Math.round(s / 86400));
const STATE: Record<string, string> = { ok: "Fresh", late: "Late", failing: "Failing", unknown: "Not set up or not yet run" };

export default function DataTrust({ only }: { only?: string[] }) {
  const [d, setD] = useState<any>(null);
  useEffect(() => { api("/api/data-trust").then(setD).catch(() => setD(null)); }, []);
  if (!d) return null;
  const items = (d.items as any[]).filter((i) => !only || only.includes(i.key) || (d.admin && !i.sellers));
  const shown = items.filter((i) => !only || only.includes(i.key));
  const bad = items.filter((i) => i.state === "late" || i.state === "failing");
  return <details className={`dt-strip dt-${bad.some((i) => i.state === "failing") ? "failing" : bad.length ? "late" : "ok"}`}>
    <summary>
      <span className="dt-title">{bad.length === 1 ? tr("1 feed behind") : bad.length ? tr("{} feeds behind", bad.length) : tr("Data is current")}</span>
      {shown.map((i) => <span key={i.key} className="dt-item"><i className={`dt-dot dt-${i.state}`} aria-hidden="true" />{tr(i.label)} <span className="dt-age">{i.state === "unknown" ? "–" : ago(i.age_s)}</span></span>)}
    </summary>
    <div className="table-wrap" tabIndex={0} role="region" aria-label={tr("How fresh each feed is")}>
      <table className="dt-table"><thead><tr><th>{tr("Feed")}</th><th>{tr("State")}</th><th>{tr("Last good")}</th><th>{tr("Promise")}</th>{d.admin && <th>{tr("If it breaks")}</th>}</tr></thead>
        <tbody>{items.map((i) => <tr key={i.key}><td>{tr(i.label)}</td><td><i className={`dt-dot dt-${i.state}`} aria-hidden="true" /> {tr(STATE[i.state])}</td>
          <td>{"waiting" in i ? (i.waiting ? tr("{} waiting, oldest {}", i.waiting, ago(i.age_s)) : tr("Nothing waiting"))
            : i.last_good_at ? <>{ago(i.age_s)}<br /><small className="muted">{fmtDateTime(i.last_good_at)}</small></> : tr("never")}</td>
          <td>{tr("within {}", promise(i.max_age_s))}</td>
          {d.admin && <td className="small">{i.error && <><b>{i.error}</b><br /></>}{tr(i.fix)}<br /><span className="muted">{tr(i.owner)}</span></td>}</tr>)}</tbody></table>
    </div>
  </details>;
}
