import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { number, tr } from "../locale";
import { Err, Skeleton } from "../components/ui";
import "../styles/market-live.css";

/* The Market page's charts (backend: ri/market_live.py, GET /api/market/live), under "The market right now" (MarketNow.tsx, the words).
   Built only from what we collected: no search, no model call. Where things move (12-week charts), then tenders, the pipeline and competitors.
   Each chart is one measure, labels its own values, and grows in once on load (no motion when the reader asks for reduced motion). */

type Trend = { key: string; label: string; means: string; weeks: string[]; points: number[]; last_week: number; week_before: number;
  change: number | null; avg4: number; this_week_so_far: number; moving: boolean };
type Move = { id: string; competitor: string; type: string; headline: string; so_what: string | null; url: string | null; confirmed: boolean; date: string };
type Comp = { total: number; busiest: { key: string; name: string; n: number; main: string | null }[]; kinds: { kind: string; n: number }[]; latest: Move[] };
type Pipe = { pipeline_id: number | null; name: string | null; open: number; no_value: number; stages: { id: number; name: string; n: number; value: number }[];
  week: { new: number; moved: number; won: number; lost: number }; quiet: { id: number; title: string; stage: string | null; value: number; currency: string | null; days: number | null }[] };
type Live = { as_of: string; trends: Trend[]; tenders: { country: string; n: number; banks: number }[]; competitors: Comp | null; pipeline: Pipe | null };

const pct = (c: number | null) => (c === null ? tr("new") : `${c > 0 ? "▲" : c < 0 ? "▼" : ""} ${Math.abs(Math.round(c * 100))}%`);
const tone = (c: number | null) => (c === null ? "" : c > 0 ? "is-up" : c < 0 ? "is-down" : "");
const wk = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });

/** 12 weekly columns; the last full week is the strong one, the running week is hatched (it is not over yet). */
function Columns({ t }: { t: Trend }) {
  const max = Math.max(1, ...t.points);
  const n = t.points.length;
  return <svg className="ml-cols" viewBox={`0 0 ${n * 14} 60`} role="img" aria-label={tr("{}: last 12 weeks, {} last week", t.label, t.last_week)} preserveAspectRatio="none">
    {t.points.map((v, i) => {
      const h = Math.max(v ? 3 : 1, (v / max) * 56);
      const cls = i === n - 1 ? "is-run" : i === n - 2 ? "is-last" : "";
      return <rect key={i} className={cls} x={i * 14 + 2} y={60 - h} width={10} height={h} style={{ animationDelay: `${i * 30}ms` }}>
        <title>{`${wk(t.weeks[i])}: ${v}${i === n - 1 ? ` (${tr("week so far")})` : ""}`}</title></rect>;
    })}
  </svg>;
}

function TrendGrid({ trends }: { trends: Trend[] }) {
  return <section className="ml-sec" aria-labelledby="ml-h-trends">
    <div className="ml-h"><h2 id="ml-h-trends">{tr("Where things are moving")}</h2><span>{tr("Last 12 weeks · last full week against the one before")}</span></div>
    <div className="ml-grid">
      {trends.map((t) => <article key={t.key} className={`ml-card${t.moving ? " is-moving" : ""}`}>
        <header><h3>{tr(t.label)}</h3><span className={`ml-chg ${tone(t.change)}`}>{pct(t.change)}</span></header>
        <div className="ml-big"><b>{number(t.last_week)}</b><span>{tr("last week · 4-week average {}", t.avg4)}</span></div>
        <Columns t={t} />
        <p>{tr(t.means)}</p>
      </article>)}
    </div>
  </section>;
}

function Tenders({ rows }: { rows: Live["tenders"] }) {
  if (!rows.length) return null;
  const max = Math.max(...rows.map((r) => r.n));
  return <section className="ml-sec ml-half" aria-labelledby="ml-h-tend">
    <div className="ml-h"><h2 id="ml-h-tend">{tr("Tenders in our sectors")}</h2><span>{tr("Last 30 days, by country")}</span></div>
    <div className="ml-bars">
      {rows.map((r) => <div key={r.country} className="ml-bar">
        <span className="ml-bar-l">{r.country}</span>
        <span className="ml-bar-t"><i style={{ width: `${(r.n / max) * 100}%` }} /><i className="is-banks" style={{ width: `${(r.banks / max) * 100}%` }} /></span>
        <b>{r.n}</b>
      </div>)}
    </div>
    <p className="ml-legend"><i /> {tr("all ICP tenders")} <i className="is-banks" /> {tr("from banks")} · <Link to="/tenders">{tr("Open tenders")} →</Link></p>
  </section>;
}

function Competitors({ c }: { c: Comp }) {
  const max = Math.max(1, ...c.busiest.map((b) => b.n));
  return <section className="ml-sec" aria-labelledby="ml-h-comp">
    <div className="ml-h"><h2 id="ml-h-comp">{tr("What competitors are doing")}</h2><span>{tr("{} moves in 30 days", c.total)}</span></div>
    <div className="ml-two">
      <div>
        <h3>{tr("Busiest")}</h3>
        <div className="ml-bars">
          {c.busiest.map((b) => <Link key={b.key} to={`/competitors/rival/${b.key}`} className="ml-bar is-link">
            <span className="ml-bar-l">{b.name}</span>
            <span className="ml-bar-t"><i className="is-comp" style={{ width: `${(b.n / max) * 100}%` }} /></span>
            <b>{b.n}</b>
          </Link>)}
        </div>
        <div className="ml-kinds">{c.kinds.slice(0, 8).map((k) => <span key={k.kind}>{tr(k.kind)} <b>{k.n}</b></span>)}</div>
      </div>
      <ol className="ml-timeline">
        {c.latest.map((m) => <li key={m.id}>
          <time>{m.date}</time>
          <div>
            <p><span className="ml-tag">{tr(m.type)}</span>{!m.confirmed && <span className="ml-tag is-unrev">{tr("unreviewed")}</span>} <b>{m.competitor}</b> {m.headline}</p>
            {m.so_what && <p className="ml-so">{tr("So what")}: {m.so_what}</p>}
            {m.url && <a href={m.url} target="_blank" rel="noopener noreferrer" className="ml-src">{tr("Source")} ↗</a>}
          </div>
        </li>)}
      </ol>
    </div>
    <p className="ml-more"><Link to="/competitors/changed?period=all">{tr("All competitor moves")} →</Link></p>
  </section>;
}

function Pipeline({ p }: { p: Pipe }) {
  if (p.pipeline_id === null) return null;
  const max = Math.max(1, ...p.stages.map((s) => s.n));
  return <section className="ml-sec ml-half" aria-labelledby="ml-h-pipe">
    <div className="ml-h"><h2 id="ml-h-pipe">{tr("Your pipeline")}</h2><span>{p.name ?? tr("Forecast pipeline")} · {tr("{} open deals", p.open)}</span></div>
    <div className="ml-tiles">
      {([["new", "New"], ["moved", "Moved stage"], ["won", "Won"], ["lost", "Lost"]] as const).map(([k, l]) =>
        <div key={k} className={`ml-tile is-${k}`}><b>{number(p.week[k])}</b><span>{tr(l)} {tr("this week")}</span></div>)}
    </div>
    <div className="ml-bars is-funnel">
      {p.stages.map((s) => <div key={s.id} className="ml-bar">
        <span className="ml-bar-l">{s.name}</span>
        <span className="ml-bar-t"><i className="is-pipe" style={{ width: `${(s.n / max) * 100}%` }} /></span>
        <b>{s.n}</b>
      </div>)}
    </div>
    {p.no_value > 0 && <p className="ml-note">{tr("{} open deals have no value in Pipedrive, so the forecast uses the default deal value for them.", p.no_value)}</p>}
    {p.quiet.length > 0 && <>
      <h3>{tr("Gone quiet")}</h3>
      <ul className="ml-quiet">{p.quiet.map((d) => <li key={d.id}><b>{d.title}</b><span>{d.stage ?? ""} · {tr("{} days without a move", d.days ?? "?")}</span></li>)}</ul>
    </>}
    <p className="ml-more"><Link to="/forecast">{tr("Open the forecast")} →</Link></p>
  </section>;
}

export default function MarketLive() {
  const [d, setD] = useState<Live | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const load = () => { setErr(null); api<Live>("/api/market/live").then(setD).catch(setErr); };
  useEffect(load, []);
  if (err && !d) return <Err e={err} onRetry={load} />;
  if (!d) return <Skeleton rows={8} />;
  return <div className="ml">
    <TrendGrid trends={d.trends} />
    <div className="ml-pair">
      <Tenders rows={d.tenders} />
      {d.pipeline && <Pipeline p={d.pipeline} />}
    </div>
    {d.competitors && <Competitors c={d.competitors} />}
    <p className="ml-foot">{tr("Counted from the sources we read, updated as they are read. No web search or AI call is made to show this page.")}</p>
  </div>;
}
