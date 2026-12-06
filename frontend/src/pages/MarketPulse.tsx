import { useState } from "react";
import { Link } from "react-router-dom";
import { getLanguage, number, tr } from "../locale";

/* Market pulse: the live half of Market trends (backend: ri/market_pulse.py, the `pulse` part of GET /api/market-trends). Rival groups from
   the competitor tracker (registry revenue direction, size, open roles, reviews, AI and finance focus, moves), what rivals did in the last
   12 months, who grows and who shrinks, quarterly revenue of US-listed firms read from SEC filings, and demand in our markets from our own
   buying signals. A figure the app cannot know yet (too few firms with a value, no history yet) shows as a dash, never as a guess. */

type Change = { now: number; then: number; firms: number; weeks: number; pct: number | null } | null;
type Segment = {
  key: string; label: string; note: string; firms: number; names: string[];
  revenue: { up: number; flat: number; down: number; known: number };
  headcount_median: number | null; people: number | null; open_roles: number | null; roles_change: Change; reviews_change: Change;
  ai_first: number | null; fs_heavy: number | null; markets: [string, number][]; moves: number; top_moves: [string, number][];
};
type Move = { firm: string; key: string; date: string; type: string; headline: string; so_what: string | null; url: string; impact: number; segment: string };
type Mover = { firm: string; key: string; segment: string; tier: number | null; value: string | null; as_of: string | null; url: string | null; people: number | null };
type Listed = { ticker: string; name: string; key: string | null; quarter_end: string; pct: number; revenue_m: number; url: string; trend: number[] };
type Region = { key: string; label: string; now: number; before: number; pct: number | null };
export type Pulse = {
  listed: Listed[];
  jobs_market: { offers: number; week: string; change_4w: number | null; change_13w: number | null; weeks: number; source: string } | null;
  demand: { days: number; regions: Region[] } | null;
  segments?: Segment[]; focus?: { key: string; label: string; n: number; firms: number; latest: Move[] }[];
  movers?: { up: Mover[]; down: Mover[] }; latest_moves?: Move[]; moves_total?: number; firms_total?: number; history_weeks?: number;
};

const TYPES: Record<string, string> = {
  positioning: "Positioning", offer: "New offer", pricing: "Pricing or model", vertical: "Vertical move", market: "Market entry", ma_buy: "Acquisition made",
  ma_sold: "Acquired or merged", capital: "Ownership or capital", leadership: "Leadership", hiring: "Hiring or cuts", partner: "Partnership or certificate",
  client: "Client win", content: "Content or event", results: "Results", award: "Award or ranking",
};
const SEG_SHORT: Record<string, string> = { pl_house: "PL house", pl_scale: "PL scale", in_pl: "Foreign in PL", eu: "European", us: "US" };

const locale = () => (getLanguage() === "pl" ? "pl-PL" : "en-GB");
const one = (v: number) => v.toLocaleString(locale(), { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const signed = (v: number) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${one(Math.abs(v))}`;
const pct = (v: number | null) => (v == null ? "—" : `${v}%`);
const when = (d: string) => (d.length === 10 ? new Date(`${d}T00:00:00`).toLocaleDateString(locale(), { day: "numeric", month: "short", year: "numeric" })
  : d.length === 7 ? new Date(`${d}-01T00:00:00`).toLocaleDateString(locale(), { month: "short", year: "numeric" }) : d);

function Delta({ c, unit }: { c: Change; unit: string }) {
  if (!c || c.pct == null) return null;
  return <span className={c.pct < 0 ? "is-down" : c.pct > 0 ? "is-up" : ""} title={`${tr(unit)}: ${tr("{} now, {} {} weeks ago, across {} firms", number(c.now), number(c.then), c.weeks, c.firms)}`}>
    {signed(c.pct)}% <small>{tr("in {} wk", c.weeks)}</small></span>;
}

/** Growing / flat / shrinking firms in a group, by their last registry or filed revenue. */
function Direction({ r, firms }: { r: Segment["revenue"]; firms: number }) {
  const unknown = firms - r.known;
  const parts: [string, number, string][] = [["up", r.up, "growing"], ["flat", r.flat, "flat"], ["down", r.down, "shrinking"], ["unknown", unknown, "not known"]];
  return <div className="mk-p-dir">
    <div className="mk-p-dir-bar" role="img" aria-label={parts.map(([, n, l]) => `${n} ${tr(l)}`).join(", ")}>
      {parts.filter(([, n]) => n > 0).map(([k, n]) => <i key={k} className={`is-${k}`} style={{ flex: n }} />)}
    </div>
    <span className="mk-p-dir-key">{parts.filter(([k, n]) => n > 0 && k !== "unknown").map(([k, n, l]) => <span key={k} className={`is-${k}`}>{n} {tr(l)}</span>)}
      {unknown > 0 && <span className="is-unknown">{tr("{} not known", unknown)}</span>}</span>
  </div>;
}

export function RivalGroups({ p }: { p: Pulse }) {
  if (!p.segments?.length) return null;
  return <section id="rivals" className="mk-sec" aria-labelledby="mk-h-rivals">
    <div className="mk-h">
      <h2 id="mk-h-rivals">{tr("How rival groups are doing")}</h2>
      <span>{tr("{} tracked firms, from the competitor tracker: registry revenue, size, open roles, reviews and moves. Live.", p.firms_total ?? 0)}</span>
    </div>
    <div className="mk-p-groups">
      {p.segments.map((s) => <article key={s.key} className="mk-card mk-p-group">
        <header><h3>{tr(s.label)}</h3><span className="mk-k">{tr("{} firms", s.firms)}</span></header>
        <p className="mk-sub">{tr(s.note)}</p>
        <Direction r={s.revenue} firms={s.firms} />
        <dl className="mk-p-facts">
          <div><dt>{tr("Typical size")}</dt><dd>{s.headcount_median == null ? "—" : tr("{} people", number(s.headcount_median))}</dd></div>
          <div><dt>{tr("Open roles")}</dt><dd>{s.open_roles == null ? "—" : number(s.open_roles)} <Delta c={s.roles_change} unit="Open roles" /></dd></div>
          <div><dt>{tr("AI-first")}</dt><dd>{pct(s.ai_first)}</dd></div>
          <div><dt>{tr("Finance-heavy")}</dt><dd>{pct(s.fs_heavy)}</dd></div>
          <div><dt>{tr("Clutch reviews")}</dt><dd>{s.reviews_change ? <Delta c={s.reviews_change} unit="Clutch reviews" /> : <span className="mk-p-na" title={tr("Needs a few weeks of history")}>—</span>}</dd></div>
          <div><dt>{tr("Sell to")}</dt><dd>{s.markets.map(([m, n]) => `${m} ${n}`).join(" · ") || "—"}</dd></div>
        </dl>
        <p className="mk-note"><b>{tr("{} moves in 12 months", s.moves)}</b>{s.top_moves.length > 0 && <>: {s.top_moves.map(([t, n]) => `${tr(TYPES[t] ?? t)} ${n}`).join(", ")}</>}</p>
        <p className="mk-p-names">{s.names.join(", ")}{s.firms > s.names.length ? ` +${s.firms - s.names.length}` : ""}</p>
      </article>)}
    </div>
    {p.movers && <div className="mk-two is-top">
      <MoverList title="Growing" rows={p.movers.up} tone="up" />
      <MoverList title="Shrinking" rows={p.movers.down} tone="down" />
    </div>}
    {p.jobs_market && <p className="mk-note mk-p-jobs"><b>{tr("IT hiring in Poland: {} active offers on justjoin.it", number(p.jobs_market.offers))}</b>
      {" "}{p.jobs_market.change_13w != null ? tr("({}% in 13 weeks)", signed(p.jobs_market.change_13w)) : p.jobs_market.change_4w != null ? tr("({}% in 4 weeks)", signed(p.jobs_market.change_4w))
        : tr("(the trend shows after a few weekly readings)")}{" "}
      <span className="mk-sub">{tr("Fewer offers usually means cheaper hiring for buyers and more firms bidding for the same projects.")}</span></p>}
    {(p.history_weeks ?? 0) < 4 && <p className="mk-note">{tr("Open-role and review trends need four weekly readings; {} stored so far. The weekly market pulse adds one each week.", p.history_weeks ?? 0)}</p>}
  </section>;
}

function MoverList({ title, rows, tone }: { title: string; rows: Mover[]; tone: string }) {
  return <figure className={`mk-card mk-p-movers is-${tone}`}>
    <figcaption><b>{tr(title)} · {rows.length}</b><span>{tr("Last registry or filed revenue; closest rivals first")}</span></figcaption>
    <ul>
      {rows.slice(0, 12).map((m) => <li key={m.key}>
        <Link to={`/competitors/rival/${m.key}`} className="mk-p-firm">{m.firm}</Link>
        <span className="mk-p-seg">{tr(SEG_SHORT[m.segment] ?? m.segment)}</span>
        <span className="mk-p-val">{m.value ? tr(m.value) : "—"}</span>
        {m.url && <a className="mk-src" href={m.url} target="_blank" rel="noopener noreferrer" aria-label={tr("Source for {}", m.firm)}>↗</a>}
      </li>)}
    </ul>
    {rows.length > 12 && <Link className="mk-note" to="/competitors/rivals">{tr("All {} in Competitors", rows.length)} →</Link>}
  </figure>;
}

export function RivalFocus({ p }: { p: Pulse }) {
  if (!p.focus) return null;
  const max = Math.max(1, ...p.focus.map((f) => f.n));
  return <section id="moves" className="mk-sec" aria-labelledby="mk-h-moves">
    <div className="mk-h">
      <h2 id="mk-h-moves">{tr("What rivals are doing")}</h2>
      <span>{tr("{} confirmed moves in the last 12 months, by kind", p.moves_total ?? 0)}</span>
    </div>
    <div className="mk-two is-top">
      <figure className="mk-card">
        <figcaption><b>{tr("Where rivals put their effort")}</b><span>{tr("Moves · firms")}</span></figcaption>
        <div className="mk-bars is-wide-v">
          {p.focus.map((f) => <div key={f.key} className="mk-hb" tabIndex={0}
            aria-label={`${tr(f.label)}: ${f.n}. ${f.latest.map((m) => `${m.firm}: ${m.headline}`).join("; ")}`}>
            <span className="mk-hb-l">{tr(f.label)}</span>
            <span className="mk-hb-track"><i className="is-services" style={{ width: `${(f.n / max) * 100}%` }} /></span>
            <b className="mk-hb-v">{number(f.n)} · {number(f.firms)}</b>
            {f.latest.length > 0 && <span className="mk-tip is-wrap" role="tooltip">{f.latest.map((m) => `${m.firm}: ${m.headline}`).join(" · ")}</span>}
          </div>)}
        </div>
        <span className="mk-src">{tr("Competitor tracker, confirmed moves only")}</span>
      </figure>
      <figure className="mk-card mk-p-latest">
        <figcaption><b>{tr("Moves that matter to us")}</b><Link to="/competitors/changed">{tr("All moves")} →</Link></figcaption>
        <ol>
          {(p.latest_moves ?? []).map((m) => <li key={m.key + m.date + m.headline} className={`is-i${m.impact}`}>
            <span className="mk-k">{when(m.date)} · {tr(TYPES[m.type] ?? m.type)}</span>
            <span><Link to={`/competitors/rival/${m.key}`}><b>{m.firm}</b></Link> {m.headline}</span>
            {m.so_what && <span className="mk-p-so">{m.so_what}</span>}
            <a className="mk-src" href={m.url} target="_blank" rel="noopener noreferrer">{tr("Source")} ↗</a>
          </li>)}
        </ol>
      </figure>
    </div>
  </section>;
}

export function ListedFirms({ p }: { p: Pulse }) {
  if (!p.listed.length) return null;
  const max = Math.ceil(Math.max(1, ...p.listed.map((f) => Math.abs(f.pct))));
  return <figure className="mk-card">
    <figcaption><b>{tr("US-listed IT services firms, all revenue")}</b><span>{tr("Latest quarter, year on year (%). Read from SEC filings each quarter, by itself.")}</span></figcaption>
    <div className="mk-div">
      {p.listed.map((f) => <a key={f.ticker} className="mk-dv" href={f.url} target="_blank" rel="noopener noreferrer"
        aria-label={`${f.name}: ${signed(f.pct)}%. ${tr("Quarter to {}", f.quarter_end)}`}>
        <span className="mk-dv-l">{f.name}<small>{tr("to {} · ${}m", when(f.quarter_end), number(Math.round(f.revenue_m)))}</small></span>
        <span className="mk-dv-neg">{f.pct < 0 && <i style={{ width: `${(Math.abs(f.pct) / max) * 100}%` }} />}</span>
        <span className="mk-dv-pos">{f.pct > 0 && <i style={{ width: `${(f.pct / max) * 100}%` }} />}</span>
        <b className={f.pct < 0 ? "is-down" : ""}>{signed(f.pct)}</b>
        {f.trend.length > 1 && <span className="mk-tip is-wrap" role="tooltip">{tr("Last {} quarters: {}", f.trend.length, f.trend.map((v) => `${signed(v)}%`).join(" → "))}</span>}
      </a>)}
    </div>
    <span className="mk-src">{tr("SEC EDGAR, quarterly reports (10-Q, 10-K)")}</span>
  </figure>;
}

export function Demand({ p }: { p: Pulse }) {
  if (!p.demand) return null;
  const rs = p.demand.regions;
  const max = Math.max(1, ...rs.map((r) => Math.max(r.now, r.before)));
  return <section id="demand" className="mk-card mk-sec-card" aria-labelledby="mk-h-dem">
    <h2 id="mk-h-dem">{tr("Demand in our markets")}</h2>
    <p className="mk-sub">{tr("Companies in our accounts with a buying signal: last {} days against the {} before. Our own data, live.", p.demand.days, p.demand.days)}</p>
    <div className="mk-p-dem">
      {rs.map((r) => <div key={r.key} className="mk-p-dem-row" aria-label={tr("{}: {} now, {} before", tr(r.label), r.now, r.before)}>
        <span className="mk-hb-l">{tr(r.label)}</span>
        <span className="mk-p-dem-bars">
          <i className="is-before" style={{ width: `${(r.before / max) * 100}%` }} />
          <i className="is-now" style={{ width: `${(r.now / max) * 100}%` }} />
        </span>
        <b>{number(r.now)}</b>
        <span className={r.pct == null ? "mk-p-na" : r.pct < 0 ? "is-down" : "is-up"}>{r.pct == null ? "—" : `${r.pct > 0 ? "+" : r.pct < 0 ? "−" : ""}${Math.abs(r.pct)}%`}</span>
      </div>)}
    </div>
    <p className="mk-note"><span className="mk-legend"><span><i className="is-budget" />{tr("Last {} days", p.demand.days)}</span><span><i className="is-before" />{tr("The {} before", p.demand.days)}</span></span></p>
  </section>;
}

/* Research by market (backend: rules/market_research.json via ri/market_trends.py `research`). Each finding is a published figure with its
   source and date, in both languages, plus what it means for us; the decisions above it name the findings they rest on. */
type RItem = { id: string; region: string; topic: string; firm: string | null; metric: string; value: string; period: string; statement: string; so_what: string;
  publisher: string; date: string; url: string; access: string; secondary: boolean; confidence: string; pl: { statement: string; so_what: string } };
type Decision = { key: string; head: string; body: string; us: string; evidence: string[]; pl: { head: string; body: string; us: string } };
export type Research = { checked: string; regions: { key: string; label: string; lede: string; pl: { label: string; lede: string } }[]; decisions: Decision[]; items: RItem[] };

const TOPIC: Record<string, string> = { market: "Market", jobs: "Jobs", rates: "Rates", firms: "Firms", ma: "Deals", focus: "Focus", pricing: "Pricing",
  buyers: "Buyers", regulation: "Regulation", finserv: "Financial services" };
const isPl = () => getLanguage() === "pl";

export function Decisions({ r }: { r: Research }) {
  const byId = Object.fromEntries(r.items.map((i) => [i.id, i]));
  return <section id="decide" className="mk-sec" aria-labelledby="mk-h-decide">
    <div className="mk-h"><h2 id="mk-h-decide">{tr("Decisions the market points to")}</h2>
      <span>{tr("Each rests on the findings linked under it. Read them before you agree.")}</span></div>
    <div className="mk-p-decisions">
      {r.decisions.map((d, n) => { const t = isPl() ? d.pl : d;
        return <article key={d.key} className="mk-card mk-p-decision">
          <span className="mk-n" aria-hidden="true">{n + 1}</span>
          <h3>{t.head}</h3>
          <p>{t.body}</p>
          <p className="mk-us">{t.us}</p>
          <ul className="mk-p-ev" aria-label={tr("Evidence")}>
            {d.evidence.map((e) => byId[e]).filter(Boolean).map((i) => <li key={i.id}>
              <a href={i.url} target="_blank" rel="noopener noreferrer" title={isPl() ? i.pl.statement : i.statement}>
                {i.firm ? `${i.firm}: ` : ""}{i.value} <small>· {i.publisher}</small> ↗</a>
            </li>)}
          </ul>
        </article>; })}
    </div>
  </section>;
}

export function Markets({ r }: { r: Research }) {
  const [region, setRegion] = useState(r.regions[0]?.key ?? "PL");
  const [topic, setTopic] = useState("all");
  const inRegion = r.items.filter((i) => i.region === region);
  const topics = [...new Set(inRegion.map((i) => i.topic))];
  const rows = inRegion.filter((i) => topic === "all" || i.topic === topic);
  const reg = r.regions.find((x) => x.key === region);
  return <section id="markets" className="mk-sec" aria-labelledby="mk-h-markets">
    <div className="mk-h">
      <div><h2 id="mk-h-markets">{tr("Market by market")}</h2>
        <span>{tr("{} findings with sources, checked {}. How firms sell, grow, shrink and what they focus on.", r.items.length, day(r.checked))}</span></div>
      <div className="mk-topics" role="group" aria-label={tr("Market")}>
        {r.regions.map((x) => <button key={x.key} type="button" aria-pressed={region === x.key} onClick={() => { setRegion(x.key); setTopic("all"); }}>
          {isPl() ? x.pl.label : x.label} <small>{r.items.filter((i) => i.region === x.key).length}</small></button>)}
      </div>
    </div>
    {reg && <p className="mk-sub">{isPl() ? reg.pl.lede : reg.lede}</p>}
    <div className="mk-topics is-small" role="group" aria-label={tr("Topic")}>
      <button type="button" aria-pressed={topic === "all"} onClick={() => setTopic("all")}>{tr("All")}</button>
      {topics.map((t) => <button key={t} type="button" aria-pressed={topic === t} onClick={() => setTopic(t)}>{tr(TOPIC[t] ?? t)}</button>)}
    </div>
    <div className="mk-p-findings">
      {rows.map((i) => <article key={i.id} className="mk-card mk-p-finding">
        <span className="mk-k">{tr(TOPIC[i.topic] ?? i.topic)}{i.firm ? ` · ${i.firm}` : ""} · {i.period}</span>
        <b className="mk-p-fig">{i.value}</b>
        <p>{isPl() ? i.pl.statement : i.statement}</p>
        <p className="mk-us">{isPl() ? i.pl.so_what : i.so_what}</p>
        <a className="mk-src" href={i.url} target="_blank" rel="noopener noreferrer">
          {i.publisher}, {day(i.date)}{i.secondary ? ` · ${tr("secondary source")}` : ""}{i.confidence === "medium" ? ` · ${tr("medium confidence")}` : ""} ↗</a>
      </article>)}
    </div>
  </section>;
}

const day = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(locale(), { day: "numeric", month: "short", year: "numeric" });
