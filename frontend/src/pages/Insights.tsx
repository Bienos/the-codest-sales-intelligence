import { useEffect, useState, type CSSProperties, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { api, fmtDate } from "../api";
import { getLanguage, number, tr } from "../locale";
import { Err, PageHeader, Skeleton } from "../components/ui";
import "../styles/insights.css";

/* Insights (backend: ri/insights.py, GET /api/insights; docs/reviews/data-review-2026-12-05.md, section 6).
   First the few things worth reading (highlights), then four panels: signals, campaigns, tenders, competitors. Each has three numbers, one
   chart and one action. A number shows how it moved against the period before and a small graph of what is behind it: the weeks gone by
   (a line), the weeks or months ahead (columns), its share of a whole (a meter) or where a rate sits against its limits (a gauge). Every
   number opens the list behind it. Every chart is one series in navy, so it needs no legend (its title names it); it labels its own values,
   shows each value on hover and has a table for screen readers. Numbers count up and marks grow in once, unless the reader asked for
   less motion. The assistant reads the same numbers (its "insights" tool), so the button at the top asks it to read them. */

type Change = { value: number; unit: "%" | "pt"; vs: string; prev: number; better: boolean | null };
type Num = { key: string; label: string; value: number | null; unit?: string; state?: string; note?: string; note_tpl?: string;
  note_args?: unknown[]; to: string; change?: Change | null; spark?: number[]; spark_kind?: "line" | "columns"; spark_label?: string;
  of?: number; limits?: [number, number] };
type Bar = { label: string; value: number; detail?: string; replied?: number; leads?: number; key?: string; id?: string };
type Chart = { kind: "columns" | "bars"; title: string; unit: string; labels: "week" | "text" | "name"; bars: Bar[];
  ref?: { value: number | null; label: string } | null };
type Panel = { numbers: Num[]; chart: Chart; action: { label: string; to: string; count: number } };
type Highlight = { key: string; tone: "warn" | "up" | "down" | "info"; to: string; text: string; tpl: string; args: unknown[] };
type Data = { as_of: string; signals: Panel; campaigns: Panel; tenders: Panel; competitors: Panel; highlights?: Highlight[] };
type PanelKey = "signals" | "campaigns" | "tenders" | "competitors";

const PANELS: { key: PanelKey; title: string; line: string; to: string }[] = [
  { key: "signals", title: "Signals", line: "Who shows a reason to buy now, at our own accounts.", to: "/signals" },
  { key: "campaigns", title: "Campaigns", line: "What the emails sent in the last 90 days brought back.", to: "/campaigns?view=results" },
  { key: "tenders", title: "Tenders", line: "Open and planned public tenders for software work in our markets.", to: "/tenders" },
  { key: "competitors", title: "Competitors", line: "Where a rival's contract or trouble opens a door.", to: "/competitors" },
];
const STATE: Record<string, string> = { ok: "Healthy", warn: "Watch this", bad: "Too high" };
const ASK = "Read the Insights numbers for me: what stands out in signals, campaigns, tenders and competitors, and what should I do first?";

const calm = () => typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
const decimals = (v: number) => (Number.isInteger(v) ? 0 : 1);
const fmt = (v: number | null | undefined, unit?: string) => (v == null ? "–" : unit === "%" ? `${number(v)}%` : number(v));
const week = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(getLanguage() === "pl" ? "pl-PL" : "en-GB", { day: "numeric", month: "short" });
const barLabel = (c: Chart, b: Bar) => (c.labels === "week" ? week(b.label) : c.labels === "text" ? tr(b.label) : b.label);
const said = (c: Chart, b: Bar) => `${fmt(b.value, c.unit)}${b.leads != null ? ` (${tr("{} of {} leads replied", number(b.replied ?? 0), number(b.leads))})` : ""}`;
const args = (a: unknown[] = []) => a.map((x) => (typeof x === "number" ? number(x) : x));

/** Counts from zero up to `to` once, in about 0.9 s, easing out; jumps straight there when the reader asked for less motion. */
function useCountUp(to: number | null) {
  const [v, setV] = useState<number | null>(to == null || calm() ? to : 0);
  useEffect(() => {
    if (to == null || calm()) { setV(to); return; }
    const d = decimals(to), t0 = performance.now(), ms = 900;
    let raf = 0;
    const step = (t: number) => {
      const k = Math.min(1, (t - t0) / ms), e = 1 - Math.pow(1 - k, 3);
      setV(k >= 1 ? to : +(to * e).toFixed(d));
      if (k < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [to]);
  return v;
}

/* ------------------------------------------------------------------ small graphs inside a number */

function Spark({ n }: { n: Num }) {
  const s = n.spark ?? [];
  const top = Math.max(0, ...s);
  if (s.length < 2 || top === 0) return null;
  const label = n.spark_label ? tr(n.spark_label) : "";
  const tip = s.map((v) => number(v)).join(" · ");
  if (n.spark_kind === "columns") {
    return <span className="in-mini" title={`${label}: ${tip}`}>
      <span className="in-mini-cols" aria-hidden="true">
        {s.map((v, i) => <i key={i} style={{ height: `${v > 0 ? Math.max(8, (v / top) * 100) : 0}%`, "--i": i } as CSSProperties} />)}
      </span>
      {label && <span className="in-mini-l">{label}</span>}
    </span>;
  }
  const x = (i: number) => (i / (s.length - 1)) * 100;
  const y = (v: number) => 26 - (v / top) * 22;
  const pts = s.map((v, i) => `${x(i)},${y(v)}`).join(" ");
  const last = s[s.length - 1];
  return <span className="in-mini" title={`${label}: ${tip}`}>
    <span className="in-spark" aria-hidden="true">
      <svg viewBox="0 0 100 28" preserveAspectRatio="none">
        <polygon className="in-spark-area" points={`0,28 ${pts} 100,28`} />
        <polyline className="in-spark-line" points={pts} vectorEffect="non-scaling-stroke" />
      </svg>
      <i className="in-spark-dot" style={{ left: "100%", top: `${(y(last) / 28) * 100}%` }} />
    </span>
    {label && <span className="in-mini-l">{label}</span>}
  </span>;
}

function Meter({ n }: { n: Num }) {
  if (n.of == null || n.of <= 0 || n.value == null) return null;
  const pct = Math.min(100, Math.round((n.value / n.of) * 100));
  return <span className="in-mini">
    <span className="in-meter" aria-hidden="true"><i style={{ width: `${pct}%` }} /></span>
    <span className="in-mini-l">{tr("{}% of {}", number(pct), number(n.of))}</span>
  </span>;
}

/** Where a rate sits against its warning and bad levels: three zones, the limits marked, a navy marker at the value. */
function Gauge({ n }: { n: Num }) {
  if (!n.limits || n.value == null) return null;
  const [warn, bad] = n.limits;
  const max = Math.max(bad * 1.4, n.value * 1.15);
  const at = (v: number) => `${Math.min(100, (v / max) * 100)}%`;
  return <span className="in-mini">
    <span className="in-gauge" aria-hidden="true">
      <span className="z ok" style={{ width: at(warn) }} />
      <span className="z warn" style={{ left: at(warn), width: `calc(${at(bad)} - ${at(warn)})` }} />
      <span className="z bad" style={{ left: at(bad), right: 0 }} />
      <b className="mark" style={{ left: at(n.value) }} />
      <span className="lim" style={{ left: at(warn) }}>{number(warn)}%</span>
      <span className="lim" style={{ left: at(bad) }}>{number(bad)}%</span>
    </span>
  </span>;
}

function ChangeChip({ c }: { c: Change }) {
  const dir = c.value > 0 ? "up" : c.value < 0 ? "down" : "flat";
  const tone = c.better == null ? "flat" : c.better ? "good" : "bad";
  const amount = c.unit === "pt" ? tr("{} pts", number(Math.abs(c.value))) : `${number(Math.abs(c.value))}%`;
  return <span className={`in-chg is-${tone}`} title={tr("Before: {}", c.unit === "pt" ? `${number(c.prev)}%` : number(c.prev))}>
    <span className={`in-chg-a is-${dir}`} aria-hidden="true" />
    <b>{dir === "up" ? "+" : dir === "down" ? "−" : ""}{amount}</b>
    <span>{tr("vs {}", tr(c.vs))}</span>
  </span>;
}

function Figure({ n }: { n: Num }) {
  const v = useCountUp(n.value);
  const note = n.note_tpl ? tr(n.note_tpl, ...args(n.note_args)) : n.note ? tr(n.note) : "";
  const graph = n.limits ? <Gauge n={n} /> : n.spark ? <Spark n={n} /> : n.of != null ? <Meter n={n} /> : null;
  return <Link to={n.to} className="in-num">
    <span className="in-num-v">{fmt(v, n.unit)}</span>
    <span className="in-num-l">{tr(n.label)}</span>
    {n.change && <ChangeChip c={n.change} />}
    {n.state && n.value != null && <span className={`in-num-s is-${n.state}`}><i aria-hidden="true" />{tr(STATE[n.state] ?? n.state)}</span>}
    {note && <span className="in-num-n">{note}</span>}
    {graph}
  </Link>;
}

/* ------------------------------------------------------------------ the panel's chart */

/** One series as plain HTML: columns over time, or a ranked list of horizontal bars. Values are written on the marks that matter (every
 *  ranked bar; the highest and the latest column) and on hover for the rest; a dashed line marks the reference (the average week, or
 *  the rate across all campaigns); the hidden table carries every value. */
function ChartView({ c, id }: { c: Chart; id: string }) {
  const top = Math.max(0, ...c.bars.map((b) => b.value), c.ref?.value ?? 0);
  if (!c.bars.length || top === 0) return <figure className="in-chart"><figcaption id={id}>{tr(c.title)}</figcaption>
    <p className="small muted in-chart-none">{tr("Nothing to show here yet.")}</p></figure>;
  const scale = c.kind === "columns" ? top * 1.15 : top;          // room above the highest column for its label
  const h = (v: number) => (v > 0 ? Math.max(2, (v / scale) * 100) : 0);
  const peak = c.bars.findIndex((b) => b.value === Math.max(...c.bars.map((x) => x.value)));
  const ref = c.ref && c.ref.value != null && c.ref.value > 0 ? c.ref : null;
  const table = <table className="sr-only"><caption>{tr(c.title)}</caption>
    <tbody>{c.bars.map((b, i) => <tr key={i}><th scope="row">{barLabel(c, b)}</th><td>{said(c, b)}</td></tr>)}
      {ref && <tr><th scope="row">{tr(ref.label)}</th><td>{fmt(ref.value, c.unit)}</td></tr>}</tbody></table>;
  return <figure className="in-chart">
    <figcaption id={id}>{tr(c.title)}</figcaption>
    {c.kind === "columns"
      ? <div className="in-plot" aria-hidden="true">
          {ref && <span className="in-ref-h" style={{ bottom: `${h(ref.value!)}%` }} />}
          <div className="in-cols">
            {c.bars.map((b, i) => {
              const last = i === c.bars.length - 1;
              return <div key={i} className={`in-col${last ? " is-last" : ""}`} style={{ "--i": i } as CSSProperties}>
                <span className="in-col-bar" style={{ height: `${h(b.value)}%` }}>
                  {(i === peak || last) && <span className="in-col-v">{fmt(b.value, c.unit)}</span>}
                </span>
                <span className="in-tip"><b>{fmt(b.value, c.unit)}</b> {tr("week of {}", barLabel(c, b))}</span>
                <span className="in-col-l">{i % 2 === 0 || last ? barLabel(c, b) : ""}</span>
              </div>;
            })}
          </div>
        </div>
      : <ol className="in-bars" aria-hidden="true">
          {c.bars.map((b, i) => <li key={i} style={{ "--i": i } as CSSProperties}>
            <span className="in-bar-l" title={barLabel(c, b)}>{barLabel(c, b)}</span>
            <span className="in-bar-track">
              <i style={{ width: `${h(b.value)}%` }} />
              {ref && <span className="in-ref-v" style={{ left: `${h(ref.value!)}%` }} />}
              <span className="in-tip">{said(c, b)}</span>
            </span>
            <span className="in-bar-v">{fmt(b.value, c.unit)}</span>
          </li>)}
        </ol>}
    {ref && <p className={`in-ref-key${c.kind === "columns" ? " is-h" : ""}`}><i aria-hidden="true" />{tr(ref.label)}: {fmt(ref.value, c.unit)}</p>}
    {table}
  </figure>;
}

/* ------------------------------------------------------------------ icons, highlights, panels */

const ICON: Record<PanelKey | Highlight["tone"], ReactNode> = {
  signals: <path d="M2 12h4l3-8 6 16 3-8h4" />,
  campaigns: <><rect x="3" y="5" width="18" height="14" /><path d="m3 7 9 6 9-6" /></>,
  tenders: <><path d="M6 2h9l5 5v15H6z" /><path d="M14 2v6h6M9 13h8M9 17h6" /></>,
  competitors: <><circle cx="12" cy="12" r="9" /><circle cx="12" cy="12" r="5" /><circle cx="12" cy="12" r="1.5" /></>,
  warn: <><path d="M12 3 2 20h20z" /><path d="M12 10v4M12 17v.5" /></>,
  up: <path d="M4 16l6-6 4 4 6-7M14 7h6v6" />,
  down: <path d="M4 8l6 6 4-4 6 7M14 17h6v-6" />,
  info: <><circle cx="12" cy="12" r="9" /><path d="M12 11v6M12 7.5v.5" /></>,
};
const Icon = ({ k }: { k: keyof typeof ICON }) =>
  <svg className="in-ico" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="square">{ICON[k]}</svg>;

function Highlights({ items }: { items: Highlight[] }) {
  if (!items.length) return null;
  return <section className="in-hl" aria-labelledby="in-hl-h">
    <h2 id="in-hl-h">{tr("What stands out")}</h2>
    <ol>
      {items.map((h, i) => <li key={h.key} style={{ "--i": i } as CSSProperties}>
        <Link to={h.to} className={`in-hl-i is-${h.tone}`}>
          <span className="in-hl-ic"><Icon k={h.tone} /></span>
          <span className="in-hl-t">{tr(h.tpl, ...args(h.args))}</span>
          <span className="in-hl-go" aria-hidden="true">→</span>
        </Link>
      </li>)}
    </ol>
  </section>;
}

function PanelView({ p, x, i }: { p: Panel; x: (typeof PANELS)[number]; i: number }) {
  const a = p.action;
  return <section className="in-panel" aria-labelledby={`in-${x.key}`} style={{ "--i": i } as CSSProperties}>
    <header>
      <span className="in-panel-ic"><Icon k={x.key} /></span>
      <div><h2 id={`in-${x.key}`}>{tr(x.title)}</h2><p className="small muted">{tr(x.line)}</p></div>
      <Link className="in-panel-go" to={x.to}>{tr("Open")} →</Link>
    </header>
    <div className="in-nums">{p.numbers.map((n) => <Figure key={n.key} n={n} />)}</div>
    <ChartView c={p.chart} id={`in-${x.key}-chart`} />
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
      sub={<>{tr("What stands out first, then three numbers, a trend and one next step for each part of the work. Every number opens the list behind it.")}
        {d && <> {tr("As of {}.", fmtDate(d.as_of))}</>}</>}
      right={<Link className="btn" to={`/assistant?ask=${encodeURIComponent(tr(ASK))}`}>{tr("Ask the assistant to read these")}</Link>} />
    {!d ? <Skeleton rows={6} />
      : <div className="in-page">
          <Highlights items={d.highlights ?? []} />
          <div className="in-grid">{PANELS.map((x, i) => <PanelView key={x.key} x={x} i={i} p={d[x.key]} />)}</div>
        </div>}
  </>;
}
