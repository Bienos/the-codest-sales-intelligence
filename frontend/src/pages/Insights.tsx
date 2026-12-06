import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtDate } from "../api";
import { getLanguage, number, tr } from "../locale";
import { Err, PageHeader, Skeleton } from "../components/ui";
import "../styles/insights.css";

/* Insights (backend: ri/insights.py, GET /api/insights; docs/data-review-2026-12-05.md, section 6). One page, four panels: signals,
   campaigns, tenders, competitors. Each has three numbers, one chart and one action. Every number opens the list behind it; every chart is
   one series in navy, so it needs no legend (its title names it), labels its own values and has a table for screen readers. The assistant
   reads the same numbers (its "insights" tool), so the button at the top asks it to read them. */

type Num = { key: string; label: string; value: number | null; unit?: string; state?: string; note?: string; note_tpl?: string;
  note_args?: unknown[]; to: string };
type Bar = { label: string; value: number; detail?: string; replied?: number; leads?: number; key?: string; id?: string };
type Chart = { kind: "columns" | "bars"; title: string; unit: string; labels: "week" | "text" | "name"; bars: Bar[] };
type Panel = { numbers: Num[]; chart: Chart; action: { label: string; to: string; count: number } };
type Data = { as_of: string; signals: Panel; campaigns: Panel; tenders: Panel; competitors: Panel };

const PANELS: { key: keyof Omit<Data, "as_of">; title: string; line: string }[] = [
  { key: "signals", title: "Signals", line: "Who shows a reason to buy now, at our own accounts." },
  { key: "campaigns", title: "Campaigns", line: "What the emails sent in the last 90 days brought back." },
  { key: "tenders", title: "Tenders", line: "Open and planned public tenders for software work in our markets." },
  { key: "competitors", title: "Competitors", line: "Where a rival's contract or trouble opens a door." },
];
const STATE: Record<string, string> = { ok: "Healthy", warn: "Watch this", bad: "Too high" };
const ASK = "Read the Insights numbers for me: what stands out in signals, campaigns, tenders and competitors, and what should I do first?";

const fmt = (v: number | null | undefined, unit?: string) => (v == null ? "–" : unit === "%" ? `${number(v)}%` : number(v));
const week = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(getLanguage() === "pl" ? "pl-PL" : "en-GB", { day: "numeric", month: "short" });
const barLabel = (c: Chart, b: Bar) => (c.labels === "week" ? week(b.label) : c.labels === "text" ? tr(b.label) : b.label);
const said = (c: Chart, b: Bar) => `${barLabel(c, b)}: ${fmt(b.value, c.unit)}${b.leads != null ? ` (${tr("{} of {} leads replied", number(b.replied ?? 0), number(b.leads))})` : ""}`;

function Figure({ n }: { n: Num }) {
  const note = n.note_tpl ? tr(n.note_tpl, ...(n.note_args ?? []).map((a) => (typeof a === "number" ? number(a) : a))) : n.note ? tr(n.note) : "";
  return <Link to={n.to} className="in-num">
    <span className="in-num-v">{fmt(n.value, n.unit)}</span>
    <span className="in-num-l">{tr(n.label)}</span>
    {n.state && n.value != null && <span className={`in-num-s is-${n.state}`}><i aria-hidden="true" />{tr(STATE[n.state] ?? n.state)}</span>}
    {note && <span className="in-num-n">{note}</span>}
  </Link>;
}

/** One series as plain HTML bars: columns over time, or a ranked list of horizontal bars. Values are written on the bars that matter
 *  (every ranked bar; the highest and the latest column), the rest are in each bar's tooltip and in the hidden table. */
function ChartView({ c, id }: { c: Chart; id: string }) {
  const top = Math.max(0, ...c.bars.map((b) => b.value));
  if (!c.bars.length || top === 0) return <figure className="in-chart"><figcaption id={id}>{tr(c.title)}</figcaption>
    <p className="small muted in-chart-none">{tr("Nothing to show here yet.")}</p></figure>;
  const h = (v: number) => (v > 0 ? Math.max(3, (v / top) * 100) : 0);
  const peak = c.bars.findIndex((b) => b.value === top);
  const table = <table className="sr-only"><caption>{tr(c.title)}</caption>
    <tbody>{c.bars.map((b, i) => <tr key={i}><th scope="row">{barLabel(c, b)}</th><td>{said(c, b).slice(barLabel(c, b).length + 2)}</td></tr>)}</tbody></table>;
  return <figure className="in-chart">
    <figcaption id={id}>{tr(c.title)}</figcaption>
    {c.kind === "columns"
      ? <div className="in-cols" aria-hidden="true">
          {c.bars.map((b, i) => <div key={i} className="in-col" title={said(c, b)}>
            <span className="in-col-v">{i === peak || i === c.bars.length - 1 ? fmt(b.value, c.unit) : ""}</span>
            <span className="in-col-track"><i style={{ height: `${h(b.value)}%` }} /></span>
            <span className="in-col-l">{i % 2 === 0 || i === c.bars.length - 1 ? barLabel(c, b) : ""}</span>
          </div>)}
        </div>
      : <ol className="in-bars" aria-hidden="true">
          {c.bars.map((b, i) => <li key={i} title={said(c, b)}>
            <span className="in-bar-l">{barLabel(c, b)}</span>
            <span className="in-bar-track"><i style={{ width: `${h(b.value)}%` }} /></span>
            <span className="in-bar-v">{fmt(b.value, c.unit)}</span>
          </li>)}
        </ol>}
    {table}
  </figure>;
}

function PanelView({ p, title, line, k }: { p: Panel; title: string; line: string; k: string }) {
  const a = p.action;
  return <section className="in-panel" aria-labelledby={`in-${k}`}>
    <header><h2 id={`in-${k}`}>{tr(title)}</h2><p className="small muted">{tr(line)}</p></header>
    <div className="in-nums">{p.numbers.map((n) => <Figure key={n.key} n={n} />)}</div>
    <ChartView c={p.chart} id={`in-${k}-chart`} />
    <footer><Link className="btn primary" to={a.to}>{tr(a.label)}{a.count > 0 ? ` (${number(a.count)})` : ""}</Link></footer>
  </section>;
}

export default function Insights() {
  const [d, setD] = useState<Data | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const load = () => { setErr(null); api<Data>("/api/insights").then(setD).catch(setErr); };
  useEffect(load, []);
  if (err && !d) return <Err e={err} onRetry={load} />;
  return <>
    <PageHeader eyebrow="How we are doing" title="Insights"
      sub={<>{tr("Three numbers, one chart and one next step for each part of the work. Every number opens the list behind it.")}
        {d && <> {tr("As of {}.", fmtDate(d.as_of))}</>}</>}
      right={<Link className="btn" to={`/assistant?ask=${encodeURIComponent(tr(ASK))}`}>{tr("Ask the assistant to read these")}</Link>} />
    {!d ? <Skeleton rows={6} />
      : <div className="in-grid">{PANELS.map((x) => <PanelView key={x.key} k={x.key} p={d[x.key]} title={x.title} line={x.line} />)}</div>}
  </>;
}
