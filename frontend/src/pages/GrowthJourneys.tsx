import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { tr, useLanguage } from "../locale";
import { Err, Skeleton } from "../components/ui";

/* Market map, "Growth journeys" (CI v3 Phase 6.5): rivals' revenue paths from filed accounts only, grouped by their size at the start, with
   the firms that did not grow next to those that did. Opening a firm shows its years and the confirmed moves dated inside the window.
   GET /api/competitors/journeys and /api/competitors/{key}/journey (ri/growth_journeys.py). Order in time is not cause. */

type Firm = { key: string; name: string; cagr: number; from: string; to: string; stale: boolean };
type Cohort = { currency: string; band: string; grew: Firm[]; flat: Firm[]; shrank: Firm[] };
type Row = { key: string; name: string; currency: string; yearsRead: number; class: string | null; why?: string };
type Data = {
  minYears: number; thresholds: { grew: number; shrank: number }; staleYears: number; cohorts: Cohort[]; firms: Row[];
  coverage: { firmsTracked: number; withCompany: number; withFiling: number; withSeries: number; withTrajectory: number };
};
type Point = { periodEnd: string; amount: string; basis: string; restatedTo?: string };
type One = { key: string; name: string; currency: string | null; points: Point[]; class: string | null; cagr?: number | null; why?: string;
  timeline: { date: string; type: string; headline: string; source: string; grade: string }[] };

const CLASSES: [keyof Pick<Cohort, "grew" | "flat" | "shrank">, string][] = [["grew", "Grew"], ["flat", "Flat"], ["shrank", "Shrank"]];
const money = (v: string, cur: string | null) => `${tr("{}m", (Number(v) / 1e6).toLocaleString(undefined, { maximumFractionDigits: 1 }))} ${cur || ""}`.trim();
const yr = (d: string) => d.slice(0, 4);

function Detail({ k }: { k: string }) {
  const [j, setJ] = useState<One | null>(null);
  const [err, setErr] = useState<unknown>(null);
  useEffect(() => { setJ(null); api<One>(`/api/competitors/${k}/journey`).then(setJ, setErr); }, [k]);
  if (err) return <Err e={err} />;
  if (!j) return <Skeleton rows={3} />;
  return <div className="gj-detail">
    <h4 className="ct-h">{j.name}</h4>
    <table className="gj-years"><thead><tr><th scope="col">{tr("Year end")}</th><th scope="col">{tr("Revenue")}</th><th scope="col">{tr("Figure taken from")}</th></tr></thead>
      <tbody>{j.points.map((p) => <tr key={p.periodEnd}><td>{p.periodEnd}</td><td>{money(p.amount, j.currency)}
        {p.restatedTo && <span className="xs muted"> {tr("(a later statement prints {})", money(p.restatedTo, j.currency))}</span>}</td>
        <td className="xs">{tr(p.basis)}</td></tr>)}</tbody></table>
    <p className="small"><b>{tr("Confirmed moves in these years")}</b></p>
    {j.timeline.length === 0 ? <p className="small muted">{tr("No confirmed move is dated inside this window.")}</p>
      : <ul className="gj-tl small">{j.timeline.map((m) => <li key={m.date + m.headline}><span className="rv-date">{m.date}</span> {m.headline}{" "}
        <a href={m.source} target="_blank" rel="noreferrer noopener" className="xs">{tr("source")}</a></li>)}</ul>}
    <p className="xs muted">{tr("These moves happened in the same years as the change in revenue. That does not show they caused it.")}</p>
  </div>;
}

export default function GrowthJourneys() {
  useLanguage();
  const [d, setD] = useState<Data | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [open, setOpen] = useState<string | null>(null);
  useEffect(() => { api<Data>("/api/competitors/journeys").then(setD, setErr); }, []);
  if (err) return <Err e={err} />;
  if (!d) return <Skeleton />;
  const cov = d.coverage;
  const without = d.firms.filter((f) => !f.class);
  return <section className="gj">
    <p className="small muted">{tr("Revenue paths from filed accounts only, grouped by size in the first year. Grew: {}% a year or more; shrank: {}% a year or less; flat in between. A path needs {} years or more between the first and last year read.",
      d.thresholds.grew, d.thresholds.shrank, d.minYears)}</p>
    <p className="small">{tr("Filed accounts read for {} of {} rivals ({} have a company linked). {} have a path long enough to compare.",
      cov.withFiling, cov.firmsTracked, cov.withCompany, cov.withTrajectory)}</p>
    {d.cohorts.length === 0 ? <div className="card"><p>{tr("No rival has a long enough path of filed accounts yet.")}</p>
      <p className="small muted">{tr("Paths appear once filings are read for at least two years apart. Filings are uploaded or fetched on the competitor filings page.")}{" "}
        <Link to="/admin/competitor-filings">{tr("Competitor filings")}</Link></p></div>
      : d.cohorts.map((c) => <div key={c.currency + c.band} className="card gj-cohort">
        <h3 className="ct-h2">{tr("Revenue {} {} in the first year", tr(c.band), c.currency)}</h3>
        <div className="gj-cols">{CLASSES.map(([k, l]) => <div key={k} className={`gj-col gj-${k}`}>
          <h4>{tr(l)} <span className="xs muted">({c[k].length})</span></h4>
          {c[k].length === 0 ? <p className="xs muted">{tr("None")}</p>
            : <ul>{c[k].map((f) => <li key={f.key}><button type="button" className="gj-firm" aria-expanded={open === f.key} onClick={() => setOpen(open === f.key ? null : f.key)}>
              <b>{f.name}</b> <span className="small">{f.cagr > 0 ? "+" : ""}{f.cagr}% {tr("a year")}, {yr(f.from)}–{yr(f.to)}</span></button>
              {f.stale && <span className="xs muted gj-stale">{tr("Nothing read after {}: the record stops there, it does not say why.", yr(f.to))}</span>}
              {open === f.key && <Detail k={f.key} />}</li>)}</ul>}
        </div>)}</div>
      </div>)}
    {without.length > 0 && <details className="gj-without"><summary className="small">{tr("Rivals with filings but no path yet ({})", without.length)}</summary>
      <ul className="small">{without.map((f) => <li key={f.key}>{f.name}: {tr(f.why || "")}</li>)}</ul></details>}
    <p className="xs muted">{tr("Cohorts list firms that stayed flat or shrank as well as those that grew, so the growers are not read alone. Currencies are not converted: each cohort is one currency.")}</p>
  </section>;
}
