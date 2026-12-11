import { useMemo, useState, type CSSProperties, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { getLanguage, number, tr } from "../locale";
import type { Research } from "./MarketPulse";

/* Market trends, the brief and the explorer (backend: ri/market_trends.py TRENDS, NEW, HEADLINE and the research file). The brief is five
   trends, each one claim, one chart, its graded sources and one action; the explorer puts every researched finding on one map and in one
   table. Every figure keeps its source visible (a source chip, not a hover), and the kind of source is a word and an icon, never colour
   alone. Charts animate once when drawn; reduced motion turns that off. */

export type Level = "filing" | "regulator" | "analyst" | "industry" | "survey" | "primary" | "secondary" | "live";
export type TrendSource = { level: Level; title: string; quote: string; publisher: string; date: string | null; access: string; url: string };
export type TrendBar = { label: string; v: number; kind: "budget" | "services"; src: string; url: string };
export type Trend = {
  key: string; topic: string; chart: "bars" | "journey" | "timeline"; big: string; head: string; body: string; unit: string; legend?: boolean;
  bars?: TrendBar[]; first_contact?: number; us: string; to: string; cta: string; sources: TrendSource[];
};
export type NewItem = { what: string; src: string; date: string; url: string };
export type Deadline = { date: string | null; when: string; what: string; who: string; kind: string; url: string | null };

const LEVEL: Record<Level, string> = {
  filing: "Company filing", regulator: "Regulator", analyst: "Analyst report", industry: "Industry body", survey: "Buyer survey", primary: "Primary source", secondary: "Secondary source", live: "Live data",
};
const ACCESS: Record<string, string> = { free: "Free", abstract: "Summary free", gated: "Form to fill", paywalled: "Paid" };

const locale = () => (getLanguage() === "pl" ? "pl-PL" : "en-GB");
/** An ISO day or month as written in the source: a month-only date stays a month. */
export const when = (d: string) => (d.length === 10 ? new Date(`${d}T00:00:00`).toLocaleDateString(locale(), { day: "numeric", month: "short", year: "numeric" })
  : d.length === 7 ? new Date(`${d}-01T00:00:00`).toLocaleDateString(locale(), { month: "short", year: "numeric" }) : d);
const signed = (v: number) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toLocaleString(locale(), { minimumFractionDigits: 1, maximumFractionDigits: 1 })}`;

function LevelIcon({ level }: { level: Level }) {
  const p = { width: 12, height: 12, viewBox: "0 0 12 12", "aria-hidden": true as const, fill: "none", stroke: "currentColor", strokeWidth: 2, strokeLinecap: "round" as const };
  if (level === "filing" || level === "regulator" || level === "primary") return <svg {...p}><path d="M2 6.5 5 9.5 10 3" /></svg>;
  if (level === "secondary") return <svg {...p}><path d="M6 2v5M6 9.6v.4" /></svg>;
  if (level === "live") return <svg {...p} stroke="none" fill="currentColor"><circle cx="6" cy="6" r="3.5" /></svg>;
  return <svg {...p}><circle cx="6" cy="6" r="4" /></svg>;
}

/** Who said it and what kind of source it is, always visible. Linked when there is a page. */
export function SourceChip({ level, children, url }: { level: Level; children?: ReactNode; url?: string | null }) {
  const body = <><LevelIcon level={level} /><span>{tr(LEVEL[level])}</span>{children && <span className="mk-chip-who">· {children}</span>}{url && <span aria-hidden="true">↗</span>}</>;
  return url ? <a className={`mk-chip is-${level}`} href={url} target="_blank" rel="noopener noreferrer">{body}</a> : <span className={`mk-chip is-${level}`}>{body}</span>;
}

export function NewSince({ items, checked }: { items: NewItem[]; checked: string }) {
  if (!items.length) return null;
  return <section className="mk-new" aria-labelledby="mk-h-new">
    <h2 id="mk-h-new">{tr("New since the {} check", when(checked))}</h2>
    <ul>
      {items.map((n) => <li key={n.url + n.what}>{tr(n.what)} <a href={n.url} target="_blank" rel="noopener noreferrer">{tr(n.src)} ↗</a></li>)}
    </ul>
  </section>;
}

const delay = (ms: number) => ({ animationDelay: `${ms}ms` }) as CSSProperties;

function Bars({ t }: { t: Trend }) {
  const bars = t.bars ?? [];
  const max = Math.max(1, ...bars.map((b) => Math.abs(b.v)));
  const neg = bars.some((b) => b.v < 0);
  return <div className={`mk-tb${neg ? " has-neg" : ""}`}>
    {bars.map((b, i) => { const w = { width: `${(Math.abs(b.v) / max) * 100}%`, ...delay(i * 70) };
      return <div key={b.label} className="mk-tb-row">
        <span className="mk-tb-l"><b>{tr(b.label)}</b><a href={b.url} target="_blank" rel="noopener noreferrer">{tr(b.src)} ↗</a></span>
        {neg && <span className="mk-tb-neg">{b.v < 0 && <i style={w} />}</span>}
        <span className="mk-tb-pos">{b.v >= 0 && <i className={`is-${b.kind}`} style={w} />}</span>
        <b className={`mk-tb-v${b.v < 0 ? " is-down" : ""}`}>{signed(b.v)}</b>
      </div>; })}
    {t.legend && <p className="mk-legend"><span><i className="is-budget" />{tr("What clients spend on IT")}</span><span><i className="is-services" />{tr("What IT services firms sell")}</span></p>}
  </div>;
}

function Journey({ at }: { at: number }) {
  const pct = (v: number) => v.toLocaleString(locale(), { maximumFractionDigits: 0 });
  return <div className="mk-tj">
    <div className="mk-tj-bar" role="img" aria-label={tr("First contact with a seller at {}% of the journey", pct(at))}>
      <div className="mk-tj-alone mk-grow" style={{ flex: at }}><span>{tr("Researching alone · {}%", pct(at))}</span></div>
      <div className="mk-tj-mark" aria-hidden="true" />
      <div className="mk-tj-us" style={{ flex: 100 - at }}><span>{tr("With sellers · {}%", pct(100 - at))}</span></div>
    </div>
    <p className="mk-note"><b>{tr("The pink line is the first call.")}</b> {tr("The buyer makes it in 82% of cases, and the favourite they had before it wins about 82% of the time.")}</p>
  </div>;
}

function Timeline({ items }: { items: Deadline[] }) {
  const today = new Date().toISOString().slice(0, 10);
  return <ol className="mk-tt">
    {items.filter((x) => x.kind !== "ongoing").map((x, i) => { const past = !!x.date && x.date < today;
      return <li key={x.when + x.what} className={`is-${x.kind}${past ? " is-past" : ""}`} style={delay(i * 90)}>
        <i aria-hidden="true" />
        <b>{x.date ? when(x.date) : tr(x.when)}{past ? ` · ${tr("date passed")}` : ""}</b>
        <span>{x.url ? <a href={x.url} target="_blank" rel="noopener noreferrer">{tr(x.what)}</a> : tr(x.what)}</span>
        <small>{tr(x.who)}</small>
      </li>; })}
  </ol>;
}

/** The mini chart on a trend card: the first three values, or the shape of the journey or timeline. */
function Mini({ t }: { t: Trend }) {
  const vals: { v: number; cls: string }[] = t.chart === "bars"
    ? (t.bars ?? []).slice(0, 3).map((b) => ({ v: b.v, cls: b.v < 0 ? "is-down" : `is-${b.kind}` }))
    : t.chart === "journey" ? [{ v: t.first_contact ?? 0, cls: "is-budget" }, { v: 100 - (t.first_contact ?? 0), cls: "is-services" }] : [];
  if (!vals.length) return <span className="mk-mini is-dots" aria-hidden="true"><i /><i /><i /><i /></span>;
  const max = Math.max(1, ...vals.map((x) => Math.abs(x.v)));
  return <span className="mk-mini" aria-hidden="true">{vals.map((x, i) => <span key={i}><i className={`mk-grow ${x.cls}`} style={{ width: `${(Math.abs(x.v) / max) * 100}%`, ...delay(150 + i * 60) }} /></span>)}</span>;
}

export function Trends({ trends, deadlines }: { trends: Trend[]; deadlines: Deadline[] }) {
  const [sel, setSel] = useState(trends[0]?.key);
  const t = trends.find((x) => x.key === sel) ?? trends[0];
  if (!t) return null;
  return <section id="trends" className="mk-sec" aria-labelledby="mk-h-trends">
    <div className="mk-h"><h2 id="mk-h-trends">{tr("{} trends that matter now", trends.length)}</h2><span>{tr("Pick one to see its chart and sources")}</span></div>
    <div className="mk-tcards" role="group" aria-label={tr("Trends")}>
      {trends.map((x, i) => <button key={x.key} type="button" className="mk-tcard" aria-pressed={x.key === t.key} onClick={() => setSel(x.key)} style={delay(i * 60)}>
        <span className="mk-k">{tr(x.topic)}</span>
        <b className="mk-tcard-big">{tr(x.big)}</b>
        <span className="mk-tcard-h">{tr(x.head)}</span>
        <Mini t={x} />
        <span className="mk-tcard-src">{x.sources.map((s) => s.publisher).filter((p, j, a) => a.indexOf(p) === j).join(", ")}</span>
      </button>)}
    </div>
    <div className="mk-focus" key={t.key}>
      <figure className="mk-card mk-focus-fig">
        <figcaption>
          <span className="mk-tag">{tr(t.topic)}</span>
          <h3>{tr(t.head)}</h3>
          <p>{tr(t.body)}</p>
          <span className="mk-sub">{tr(t.unit)}</span>
        </figcaption>
        {t.chart === "bars" && <Bars t={t} />}
        {t.chart === "journey" && t.first_contact != null && <Journey at={t.first_contact} />}
        {t.chart === "timeline" && <Timeline items={deadlines} />}
        <div className="mk-do">
          <b>{tr("What we do about it")}</b>
          <span>{tr(t.us)}</span>
          <Link to={t.to}>{tr(t.cta)}</Link>
        </div>
      </figure>
      <aside className="mk-card mk-srcs" aria-label={tr("Sources for this trend")}>
        <h3>{tr("Where this comes from")}</h3>
        {t.sources.map((s) => <div key={s.url + s.title} className="mk-srcs-i">
          <SourceChip level={s.level} />
          <b>{s.title}</b>
          <q>{tr(s.quote)}</q>
          <span className="mk-sub">{s.publisher}{s.date ? ` · ${when(s.date)}` : ""} · {tr(ACCESS[s.access] ?? s.access)}</span>
          <a href={s.url} target="_blank" rel="noopener noreferrer">{tr("Open the source")} ↗</a>
        </div>)}
        <p className="mk-note mk-sub">{tr("Figures are copied from the source, not estimated. Ranges stay ranges.")}</p>
      </aside>
    </div>
  </section>;
}

/* The explorer: every researched finding on a market × topic map and in one table, filtered by market, topic and kind of source. */
const REGIONS = ["PL", "PL_ABROAD", "EU", "US", "GLOBAL"];
const TOPICS: [string, string][] = [["market", "Market"], ["jobs", "Jobs"], ["rates", "Rates"], ["firms", "Firms"], ["ma", "Deals"], ["focus", "Focus"],
  ["pricing", "Pricing"], ["buyers", "Buyers"], ["regulation", "Regulation"], ["finserv", "Financial services"]];
const PAGE = 12;

export function Explorer({ r }: { r: Research }) {
  const [region, setRegion] = useState("all");
  const [topic, setTopic] = useState("all");
  const [trust, setTrust] = useState<"all" | "primary" | "high">("all");
  const [all, setAll] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const pl = getLanguage() === "pl";
  const regionName = (k: string) => { const x = r.regions.find((g) => g.key === k); return x ? (pl ? x.pl.label : x.label) : k; };
  const counts = useMemo(() => {
    const m = new Map<string, number>();
    for (const i of r.items) m.set(`${i.region}|${i.topic}`, (m.get(`${i.region}|${i.topic}`) ?? 0) + 1);
    return m;
  }, [r.items]);
  const most = Math.max(1, ...counts.values());
  const rows = r.items.filter((i) => (region === "all" || i.region === region) && (topic === "all" || i.topic === topic)
    && (trust !== "primary" || !i.secondary) && (trust !== "high" || i.confidence === "high")).sort((a, b) => b.date.localeCompare(a.date));
  const shown = all ? rows : rows.slice(0, PAGE);
  const pick = (rg: string, tp: string) => { const on = region === rg && topic === tp; setRegion(on ? "all" : rg); setTopic(on ? "all" : tp); setAll(false); };
  return <section id="markets" className="mk-sec" aria-labelledby="mk-h-ex">
    <div className="mk-h">
      <div><h2 id="mk-h-ex">{tr("All trends and signals")}</h2>
        <span>{tr("{} findings with sources, checked {}.", r.items.length, when(r.checked))}</span></div>
    </div>
    <figure className="mk-card mk-map">
      <figcaption><b>{tr("Evidence map: findings by market and topic")}</b>
        <span>{tr("Darker means more findings. A dot means we have not researched it yet, not that nothing is happening.")}</span></figcaption>
      <div className="mk-map-scroll">
        <table className="mk-map-t">
          <thead><tr><td />{TOPICS.map(([k, l]) => <th key={k} scope="col">{tr(l)}</th>)}</tr></thead>
          <tbody>
            {REGIONS.filter((k) => r.regions.some((g) => g.key === k)).map((rg) => <tr key={rg}>
              <th scope="row">{regionName(rg)}</th>
              {TOPICS.map(([tp, tl]) => { const n = counts.get(`${rg}|${tp}`) ?? 0, step = n ? Math.min(6, Math.ceil((n / most) * 5) + 1) : 0;
                return <td key={tp}>
                  <button type="button" className={`mk-cell is-s${step}`} disabled={!n} aria-pressed={region === rg && topic === tp}
                    aria-label={tr("{}, {}: {} findings", regionName(rg), tr(tl), n)} onClick={() => pick(rg, tp)}>{n ? number(n) : "·"}</button>
                </td>; })}
            </tr>)}
          </tbody>
        </table>
      </div>
    </figure>
    <div className="mk-filters">
      <div className="mk-topics" role="group" aria-label={tr("Market")}>
        <button type="button" aria-pressed={region === "all"} onClick={() => { setRegion("all"); setTopic("all"); setAll(false); }}>{tr("All markets")} <small>{r.items.length}</small></button>
        {r.regions.map((g) => <button key={g.key} type="button" aria-pressed={region === g.key} onClick={() => { setRegion(g.key); setTopic("all"); setAll(false); }}>
          {pl ? g.pl.label : g.label} <small>{r.items.filter((i) => i.region === g.key).length}</small></button>)}
      </div>
      <div className="mk-topics" role="group" aria-label={tr("Kind of source")}>
        {([["all", "Any source"], ["primary", "Primary sources only"], ["high", "High confidence only"]] as const).map(([k, l]) =>
          <button key={k} type="button" aria-pressed={trust === k} onClick={() => { setTrust(k); setAll(false); }}>{tr(l)}</button>)}
      </div>
      <span className="mk-filters-n" aria-live="polite">{tr("{} findings shown", rows.length)}{topic !== "all" ? ` · ${tr(TOPICS.find(([k]) => k === topic)?.[1] ?? topic)}` : ""}</span>
    </div>
    <div className="mk-card mk-ft">
      <table>
        <thead><tr>
          <th scope="col">{tr("Figure")}</th><th scope="col">{tr("What it measures")}</th><th scope="col">{tr("Market and topic")}</th>
          <th scope="col">{tr("Source")}</th><th scope="col">{tr("Kind of source")}</th>
        </tr></thead>
        <tbody>
          {shown.map((i) => { const isOpen = open === i.id, metric = i.firm && !i.metric.startsWith(i.firm) ? `${i.firm}: ${i.metric}` : i.metric;
            return <tr key={i.id} className={isOpen ? "is-open" : undefined}>
              <th scope="row">{i.value}</th>
              <td>
                <button type="button" className="mk-ft-more" aria-expanded={isOpen} onClick={() => setOpen(isOpen ? null : i.id)}>{metric}</button>
                {isOpen && <div className="mk-ft-body"><p>{pl ? i.pl.statement : i.statement}</p><p className="mk-us">{pl ? i.pl.so_what : i.so_what}</p></div>}
              </td>
              <td>{regionName(i.region)}<small>{tr(TOPICS.find(([k]) => k === i.topic)?.[1] ?? i.topic)} · {i.period}</small></td>
              <td><a href={i.url} target="_blank" rel="noopener noreferrer">{i.publisher} ↗</a><small>{when(i.date)}</small></td>
              <td>
                <SourceChip level={i.secondary ? "secondary" : "primary"} />
                {i.confidence !== "high" && <small className="mk-ft-conf">{tr("medium confidence")}</small>}
              </td>
            </tr>; })}
        </tbody>
      </table>
      {rows.length === 0 && <p className="mk-sub mk-ft-empty">{tr("No findings match these filters.")}</p>}
    </div>
    {rows.length > shown.length && <button type="button" className="mk-showall" onClick={() => setAll(true)}>{tr("Show all {}", rows.length)}</button>}
    <p className="mk-note mk-sub">{tr("Newest first. A secondary source is a news site or analyst note citing the original; confidence is the research file's own rating.")}</p>
  </section>;
}
