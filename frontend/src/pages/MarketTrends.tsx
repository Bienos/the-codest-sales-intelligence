import { lazy, Suspense, useEffect, useState, type CSSProperties } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { getLanguage, number, tr } from "../locale";
import { Err, Skeleton } from "../components/ui";
import { signalName } from "../components/Signals";
import { Decisions, Demand, ListedFirms, Markets, RivalFocus, RivalGroups, type Pulse, type Research } from "./MarketPulse";
import "../styles/market-trends.css";

/* Market trends (backend: ri/market_trends.py, GET /api/market-trends). How much banks and insurers spend on technology, where that money
   goes, who wins it, how buyers now pick a supplier, and what our own accounts show. Every published figure names its source and date and
   links to it; the set is checked by hand each quarter. Two parts are live: companies in our accounts with each kind of buying signal in the
   last 90 days, and our Clutch reviews against the closest rivals'. Rival patterns and AI-search visibility, moved here from Competitors,
   sit at the end for people who can read the competitor tracker. Every chart is one measure on one axis, labels its own values, and shows
   the source on hover or focus. */

const Patterns = lazy(() => import("./CompetitorExtras"));
const AiVisibility = lazy(() => import("./AiVisibility"));

type Src = { src?: string; url?: string | null };
type Bar = { label: string; v: number; kind?: "budget" | "services"; tip?: string; url?: string };
type Firm = { name: string; what: string; v: number; tip: string; url: string };
type Report = { topic: string; title: string; finding: string; publisher: string; date: string; access: string; url: string; month?: boolean };
type Data = {
  checked: string; sources_read: number;
  short: { big: string; head: string; body: string; url: string }[];
  tiles: ({ what: string; value: string; change: string; tone: string } & Src)[];
  growth: { title: string; unit: string; src: string; bars: Bar[] };
  split: { title: string; parts: { label: string; v: number; shown: string }[]; note: string } & Src;
  segments: { title: string; unit: string; bars: Bar[] } & Src;
  shifts: ({ tag: string; head: string; body: string; us: string } & Src)[];
  deadlines: { src: string; items: { date: string | null; when: string; what: string; who: string; kind: string; url: string | null }[] };
  firms: { src: string; bars: Firm[]; head: string; body: string; us: string; note_src: string; note_url: string };
  journey: { first_contact: number; before: string; before_more: string; after: string; after_more: string } & Src;
  buyers: ({ v: string; what: string } & Src)[];
  fintech: ({ v: string; what: string; tone: string } & Src)[];
  actions: { key: string; head: string; body: string; to: string | null }[];
  reports: Report[];
  signals: { days: number; companies: number; rules: { rule: string; n: number }[] } | null;
  reviews: { ours: number; rival: string; rival_key: string; theirs: number } | null;
  pulse: Pulse;
  research: Research;
};

const TOPICS: [string, string][] = [["all", "All"], ["money", "Money"], ["spend", "Spending"], ["rivals", "Rivals"], ["buyers", "Buyers"], ["fintech", "Fintech"]];
const ACCESS: Record<string, string> = { free: "Free", abstract: "Summary free", gated: "Form to fill", paywalled: "Paid" };

const locale = () => (getLanguage() === "pl" ? "pl-PL" : "en-GB");
const one = (v: number) => v.toLocaleString(locale(), { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const signed = (v: number) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${one(Math.abs(v))}`;
const day = (iso: string, month = false) => new Date(`${iso}T00:00:00`).toLocaleDateString(locale(), month ? { month: "short", year: "numeric" } : { day: "numeric", month: "short", year: "numeric" });
const w = (v: number, max: number) => ({ width: `${Math.max(0, Math.min(100, (Math.abs(v) / max) * 100))}%` }) as CSSProperties;

/** A source line: who said it and when, linked to the page when there is one. */
function Source({ src, url }: Src) {
  if (!src) return null;
  return url ? <a className="mk-src" href={url} target="_blank" rel="noopener noreferrer">{tr(src)} ↗</a> : <span className="mk-src">{tr(src)}</span>;
}

/** One horizontal bar with its label, value and (on hover or focus) where the figure comes from. */
function HBar({ label, value, style, cls, tip, to }: { label: string; value: string; style: CSSProperties; cls?: string; tip?: string; to?: string }) {
  const body = <>
    <span className="mk-hb-l">{label}</span>
    <span className="mk-hb-track"><i className={cls} style={style} /></span>
    <b className="mk-hb-v">{value}</b>
    {tip && <span className="mk-tip" role="tooltip">{tip}</span>}
  </>;
  if (to) return <Link to={to} className="mk-hb is-link" aria-label={`${label}: ${value}${tip ? `. ${tip}` : ""}`}>{body}</Link>;
  return <div className="mk-hb" tabIndex={tip ? 0 : undefined} aria-label={tip ? `${label}: ${value}. ${tip}` : undefined}>{body}</div>;
}

function Money({ d }: { d: Data }) {
  const max = Math.ceil(Math.max(...d.growth.bars.map((b) => b.v)));
  const smax = Math.ceil(Math.max(...d.segments.bars.map((b) => b.v)));
  return <section id="money" className="mk-sec" aria-labelledby="mk-h-money">
    <h2 id="mk-h-money">{tr("The money")}</h2>
    <div className="mk-tiles">
      {d.tiles.map((t) => <div key={t.what} className="mk-tile">
        <span className="mk-k">{tr(t.what)}</span>
        <b className="mk-big">{tr(t.value)}</b>
        <span className={`mk-chg is-${t.tone}`}>{tr(t.change)}</span>
        <Source src={t.src} url={t.url} />
      </div>)}
    </div>
    <div className="mk-two">
      <figure className="mk-card">
        <figcaption>
          <b>{tr(d.growth.title)}</b><span>{tr(d.growth.unit)}</span>
          <span className="mk-legend"><span><i className="is-budget" />{tr("IT budgets")}</span><span><i className="is-services" />{tr("IT services")}</span></span>
        </figcaption>
        <div className="mk-bars is-fill">
          {d.growth.bars.map((b) => <HBar key={b.label} label={tr(b.label)} value={one(b.v)} style={w(b.v, max)} cls={`is-${b.kind}`} tip={b.tip && tr(b.tip)} />)}
        </div>
        <Source src={d.growth.src} />
      </figure>
      <div className="mk-stack">
        <figure className="mk-card">
          <figcaption><b>{tr(d.split.title)}</b></figcaption>
          <div className="mk-split" role="img" aria-label={d.split.parts.map((p) => `${tr(p.label)} ${p.shown}`).join(", ")}>
            {d.split.parts.map((p, i) => <div key={p.label} className={`mk-split-${i}`} style={{ flex: p.v }}><span>{i < 2 && <span className="mk-split-l">{tr(p.label)} · </span>}{p.shown}</span></div>)}
          </div>
          <p className="mk-split-key" aria-hidden="true">{d.split.parts.map((p) => `${tr(p.label)} ${p.shown}`).join(" · ")}</p>
          <p className="mk-note">{tr(d.split.note)}</p>
          <Source src={d.split.src} url={d.split.url} />
        </figure>
        <figure className="mk-card">
          <figcaption><b>{tr(d.segments.title)}</b><span>{tr(d.segments.unit)}</span></figcaption>
          <div className="mk-bars is-narrow">
            {d.segments.bars.map((b) => <HBar key={b.label} label={tr(b.label)} value={one(b.v)} style={w(b.v, smax)} cls="is-budget" />)}
          </div>
          <Source src={d.segments.src} url={d.segments.url} />
        </figure>
      </div>
    </div>
  </section>;
}

function WhereItGoes({ d }: { d: Data }) {
  const today = new Date().toISOString().slice(0, 10);
  return <section id="where" className="mk-sec" aria-labelledby="mk-h-where">
    <h2 id="mk-h-where">{tr("Where the money is going")}</h2>
    <div className="mk-shifts">
      {d.shifts.map((s) => <article key={s.tag} className="mk-card mk-shift">
        <span className="mk-tag">{tr(s.tag)}</span>
        <h3>{tr(s.head)}</h3>
        <p>{tr(s.body)}</p>
        <p className="mk-us">{tr(s.us)}</p>
        <Source src={s.src} url={s.url} />
      </article>)}
    </div>
    <figure className="mk-card mk-deadlines">
      <figcaption><b>{tr("Regulation deadlines that create projects")}</b><Source src={d.deadlines.src} /></figcaption>
      <ol className="mk-tl">
        {d.deadlines.items.map((x) => { const past = !!x.date && x.date < today;
          return <li key={x.when + x.what} className={`is-${x.kind}${past ? " is-past" : ""}`}>
            <span className="mk-dot" aria-hidden="true" />
            <b>{x.date ? day(x.date) : tr(x.when)}{past ? ` · ${tr("date passed")}` : ""}</b>
            <span className="mk-tl-what">{x.url ? <a href={x.url} target="_blank" rel="noopener noreferrer">{tr(x.what)}</a> : tr(x.what)}</span>
            <span className="mk-tl-who">{tr(x.who)}</span>
          </li>; })}
      </ol>
    </figure>
  </section>;
}

function WhoWins({ d }: { d: Data }) {
  const max = Math.ceil(Math.max(...d.firms.bars.map((f) => Math.abs(f.v))));
  return <section id="who" className="mk-sec" aria-labelledby="mk-h-who">
    <div className="mk-h"><h2 id="mk-h-who">{tr("Who is winning it")}</h2><span>{tr("Financial-services revenue growth, latest quarter, year on year (%)")}</span></div>
    <div className="mk-two is-top">
      <figure className="mk-card">
        <div className="mk-div">
          {d.firms.bars.map((f) => <a key={f.name} className="mk-dv" href={f.url} target="_blank" rel="noopener noreferrer"
            aria-label={`${f.name}, ${tr(f.what)}: ${signed(f.v)}%. ${tr(f.tip)}`}>
            <span className="mk-dv-l">{f.name}<small>{tr(f.what)}</small></span>
            <span className="mk-dv-neg">{f.v < 0 && <i style={w(f.v, max)} />}</span>
            <span className="mk-dv-pos">{f.v > 0 && <i style={w(f.v, max)} />}</span>
            <b className={f.v < 0 ? "is-down" : ""}>{signed(f.v)}</b>
            <span className="mk-tip" role="tooltip">{tr(f.tip)}</span>
          </a>)}
        </div>
        <Source src={d.firms.src} />
      </figure>
      <div className="mk-card mk-say">
        <h3>{tr(d.firms.head)}</h3>
        <p>{tr(d.firms.body)}</p>
        <p className="mk-us">{tr(d.firms.us)}</p>
        <Source src={d.firms.note_src} url={d.firms.note_url} />
      </div>
    </div>
    <ListedFirms p={d.pulse} />
  </section>;
}

function Buyers({ d }: { d: Data }) {
  const j = d.journey;
  return <section id="buyers" className="mk-sec" aria-labelledby="mk-h-buy">
    <h2 id="mk-h-buy">{tr("How buyers choose a supplier")}</h2>
    <figure className="mk-card">
      <figcaption><b>{tr("The buyer's journey, start to signature")}</b><Source src={j.src} url={j.url} /></figcaption>
      <div className="mk-journey" role="img" aria-label={tr("First contact with a seller at {}% of the journey", one(j.first_contact))}>
        <div className="mk-j-alone" style={{ flex: j.first_contact }}><span>{tr("On their own")}</span></div>
        <div className="mk-j-mark" aria-hidden="true"><span>{tr("First call · {}%", one(j.first_contact))}</span></div>
        <div className="mk-j-us" style={{ flex: 100 - j.first_contact }}><span>{tr("With sellers")}</span></div>
      </div>
      <div className="mk-j-text">
        <span><b>{tr(j.before)}</b> {tr(j.before_more)}</span>
        <span><b>{tr(j.after)}</b> {tr(j.after_more)}</span>
      </div>
    </figure>
    <div className="mk-stats">
      {d.buyers.map((b) => <div key={b.what} className="mk-stat">
        <b className="mk-big">{tr(b.v)}</b><span>{tr(b.what)}</span><Source src={b.src} url={b.url} />
      </div>)}
    </div>
  </section>;
}

function OurSignals({ s }: { s: NonNullable<Data["signals"]> }) {
  const max = Math.max(1, ...s.rules.map((r) => r.n));
  return <section id="signals" className="mk-card mk-sec-card" aria-labelledby="mk-h-sig">
    <h2 id="mk-h-sig">{tr("What our target companies are doing")}</h2>
    <p className="mk-sub">{tr("Companies in our accounts with each signal in the last {} days. Our own data, live.", s.days)}</p>
    {s.rules.length === 0 ? <p className="mk-sub">{tr("No signals found in the last {} days.", s.days)}</p>
      : <div className="mk-bars">
        {s.rules.map((r) => <HBar key={r.rule} label={signalName(r.rule)} value={number(r.n)} style={w(r.n, max)} cls="is-budget"
          tip={tr("{} companies · rule {} · open the list", number(r.n), r.rule)} to={`/signals?rule=${r.rule}&days=90`} />)}
      </div>}
    <p className="mk-note">{tr("{} companies with at least one signal.", number(s.companies))} <Link to="/signals?days=90">{tr("Open Buying signals")} →</Link></p>
  </section>;
}

function Fintech({ d }: { d: Data }) {
  return <section id="fintech" className="mk-card mk-sec-card" aria-labelledby="mk-h-fin">
    <h2 id="mk-h-fin">{tr("Fintech money: less, and to fewer firms")}</h2>
    <p className="mk-sub">{tr("New funding usually brings a product plan that needs engineers quickly.")}</p>
    <div className="mk-fin">
      {d.fintech.map((f) => <div key={f.what} className={`mk-fin-i is-${f.tone}`}>
        <b className="mk-big">{tr(f.v)}</b><span>{tr(f.what)}</span><Source src={f.src} url={f.url} />
      </div>)}
    </div>
    <p className="mk-note"><b>{tr("Fewer greenfield builds.")}</b> {tr("Better targets: payments firms and AI fintechs with fresh capital, and scaled fintechs.")}</p>
  </section>;
}

function Actions({ d }: { d: Data }) {
  return <section id="actions" className="mk-sec mk-actions" aria-labelledby="mk-h-act">
    <h2 id="mk-h-act">{tr("What this means for us")}</h2>
    <ol>
      {d.actions.map((a, i) => { const rv = a.key === "reviews" && d.reviews;
        return <li key={a.key}>
          <span className="mk-n" aria-hidden="true">{i + 1}</span>
          <span><b>{tr(a.head)}</b> {tr(a.body)}{rv ? ` ${tr("We have {} Clutch reviews; {} has {}.", number(rv.ours), rv.rival, number(rv.theirs))}` : ""}
            {a.to && <> <Link to={a.to}>{tr("Start here")} →</Link></>}</span>
        </li>; })}
    </ol>
  </section>;
}

function Library({ d }: { d: Data }) {
  const [topic, setTopic] = useState("all");
  const rows = d.reports.filter((r) => topic === "all" || r.topic === topic);
  return <section id="reports" className="mk-sec" aria-labelledby="mk-h-lib">
    <div className="mk-h">
      <div><h2 id="mk-h-lib">{tr("Reports library")}</h2>
        <span>{tr("{} sources read; the {} most useful shown. Checked {}.", d.sources_read, d.reports.length, day(d.checked))}</span></div>
      <div className="mk-topics" role="group" aria-label={tr("Topic")}>
        {TOPICS.map(([k, label]) => <button key={k} type="button" aria-pressed={topic === k} onClick={() => setTopic(k)}>{tr(label)}</button>)}
      </div>
    </div>
    <div className="mk-card mk-lib">
      <div className="mk-lib-cols" aria-hidden="true"><span>{tr("Report")}</span><span>{tr("Publisher")}</span><span>{tr("Date")}</span><span>{tr("Access")}</span></div>
      <ul>
        {rows.map((r) => <li key={r.url + r.title}><a href={r.url} target="_blank" rel="noopener noreferrer" className="mk-lib-row">
          <span className="mk-lib-t"><b>{r.title}</b><span>{tr(r.finding)}</span></span>
          <span>{r.publisher}</span>
          <span>{day(r.date, r.month)}</span>
          <span><i className={`mk-acc is-${r.access}`}>{tr(ACCESS[r.access] ?? r.access)}</i></span>
        </a></li>)}
      </ul>
    </div>
  </section>;
}

export default function MarketTrends({ canCompetitors, canGeo = false }: { canCompetitors: boolean; canGeo?: boolean }) {
  const [d, setD] = useState<Data | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const load = () => { setErr(null); api<Data>("/api/market-trends").then(setD).catch(setErr); };
  useEffect(load, []);
  // the old Competitors links (#patterns, #ai-search) land on their section once it has drawn
  useEffect(() => {
    if (!d || !location.hash) return;
    const t = window.setTimeout(() => document.getElementById(location.hash.slice(1))?.scrollIntoView({ block: "start" }), 400);
    return () => window.clearTimeout(t);
  }, [d]);
  if (err && !d) return <Err e={err} onRetry={load} />;
  const jump: [string, string][] = [["short", "The short version"], ["decide", "Decisions"], ["money", "The money"], ["where", "Where it goes"], ["markets", "Market by market"], ["who", "Who wins"], ["rivals", "Rival groups"], ["moves", "What rivals do"],
    ["buyers", "How buyers choose"], ["signals", "Our signals"], ["demand", "Demand"], ["reports", "Reports"], ...(canCompetitors ? [["patterns", "Rival patterns"], ["ai-search", "AI search"]] as [string, string][] : [])];
  return <div className="mk">
    <header className="mk-head">
      <span className="mk-eyebrow">{d ? tr("{} published sources · checked {}", d.sources_read, day(d.checked)) : tr("Published sources")}</span>
      <h1>{tr("Market trends")}</h1>
      <p className="mk-lede">{tr("How much banks and insurers spend on technology, where that money goes, who is winning it, and how buyers now pick a supplier. Every number names its source and date.")}</p>
      <nav className="mk-jump" aria-label={tr("On this page")}>
        {jump.filter(([k]) => (k !== "signals" || d?.signals) && (k !== "demand" || d?.pulse.demand) && (!["rivals", "moves"].includes(k) || d?.pulse.segments)).map(([k, label]) => <a key={k} href={`#${k}`}
          onClick={(e) => { e.preventDefault(); document.getElementById(k)?.scrollIntoView({ behavior: "smooth", block: "start" }); history.replaceState(null, "", `#${k}`); }}>{tr(label)}</a>)}
      </nav>
    </header>
    {!d ? <Skeleton rows={8} /> : <>
      <section id="short" className="mk-short" aria-labelledby="mk-h-short">
        <h2 id="mk-h-short">{tr("The short version")}</h2>
        <div className="mk-short-g">
          {d.short.map((s) => <div key={s.head}>
            <b>{tr(s.big)}</b><span className="mk-short-h">{tr(s.head)}</span><span>{tr(s.body)}</span>
            <a href={s.url} target="_blank" rel="noopener noreferrer" className="mk-src">{tr("Source")} ↗</a>
          </div>)}
        </div>
      </section>
      <Decisions r={d.research} />
      <Money d={d} />
      <WhereItGoes d={d} />
      <Markets r={d.research} />
      <WhoWins d={d} />
      <RivalGroups p={d.pulse} />
      <RivalFocus p={d.pulse} />
      <Buyers d={d} />
      <div className="mk-two is-top">
        {d.signals && <OurSignals s={d.signals} />}
        <Demand p={d.pulse} />
      </div>
      <Fintech d={d} />
      <Actions d={d} />
      <Library d={d} />
      {canCompetitors && <Suspense fallback={<Skeleton rows={4} />}>
        <section id="patterns" className="mk-sec mk-moved" aria-labelledby="mk-h-pat">
          <h2 id="mk-h-pat">{tr("Rival patterns")}</h2>
          <Patterns part="patterns" />
        </section>
        <section id="ai-search" className="mk-sec mk-moved" aria-labelledby="mk-h-ai">
          <h2 id="mk-h-ai">{tr("AI search")}</h2>
          {canGeo ? <p className="small">{tr("AI search is now measured on its own page, across several AI systems with intervals and actions.")} <Link to="/geo/overview">{tr("Open AI search")}</Link></p>
            : <AiVisibility />}
        </section>
      </Suspense>}
    </>}
  </div>;
}
