import { Link } from "react-router-dom";
import { getLanguage, number, tr } from "../locale";

/* Market pulse: the live half of Market trends (backend: ri/market_pulse.py, the `pulse` part of GET /api/market-trends). Rival groups from
   the competitor tracker (registry revenue direction, size, open roles, reviews, AI and finance focus, moves), what rivals did in the last
   12 months, who grows and who shrinks, quarterly revenue of US-listed firms read from SEC filings, and demand in our markets from our own
   buying signals. A figure the app cannot know yet (too few firms with a value, no history yet) shows as a dash, never as a guess. */

type Change = { now: number; then: number; firms: number; weeks: number; pct: number | null } | null;
export type Segment = {
  key: string; label: string; note: string; firms: number; names: string[];
  revenue: { up: number; flat: number; down: number; known: number };
  headcount_median: number | null; people: number | null; open_roles: number | null; roles_change: Change; reviews_change: Change;
  ai_first: number | null; fs_heavy: number | null; markets: [string, number][]; moves: number; top_moves: [string, number][];
};
type Move = { firm: string; key: string; date: string; type: string; headline: string; so_what: string | null; url: string; impact: number; segment: string };
type Mover = { firm: string; key: string; segment: string; tier: number | null; value: string | null; as_of: string | null; url: string | null; people: number | null };
type Listed = { ticker: string; name: string; key: string | null; quarter_end: string; pct: number; revenue_m: number; url: string; trend: number[] };
type Region = { key: string; label: string; now: number; before: number; pct: number | null };
type BillingPeriod = { won: number; known: number; fixed: number; share: number | null };
type Skill = { tech: string; ads: number; share: number; share_then: number | null; change_pts: number | null };
type Skills = { as_of: string; sample: number; weeks: number; top: Skill[]; rising: Skill[]; falling: Skill[] };
export type Pulse = {
  listed: Listed[];
  jobs_market: { offers: number; week: string; change_4w: number | null; change_13w: number | null; weeks: number; source: string } | null;
  demand: { days: number; regions: Region[] } | null;
  billing?: { days: number; now: BillingPeriod; before: BillingPeriod } | null;
  skills?: Skills | null;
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
        <Spark values={f.trend} />
      </a>)}
    </div>
    <span className="mk-src">{tr("SEC EDGAR, quarterly reports (10-Q, 10-K)")}. {tr("The small line is growth over the last quarters, oldest first.")}</span>
  </figure>;
}

/** Year-on-year growth over the last quarters as a small line around zero; the latest quarter is the dot. Read out in full for screen readers. */
function Spark({ values }: { values: number[] }) {
  if (values.length < 2) return <span className="mk-spark" />;
  const w = 64, h = 22, lo = Math.min(0, ...values), hi = Math.max(0, ...values), span = hi - lo || 1;
  const x = (i: number) => 3 + (i / (values.length - 1)) * (w - 6), y = (v: number) => 3 + (1 - (v - lo) / span) * (h - 6);
  const last = values[values.length - 1];
  return <svg className="mk-spark" width={w} height={h} viewBox={`0 0 ${w} ${h}`} role="img"
    aria-label={tr("Last {} quarters: {}", values.length, values.map((v) => `${signed(v)}%`).join(", "))}>
    <line x1="0" x2={w} y1={y(0)} y2={y(0)} stroke="#DEE1F2" />
    <polyline className="mk-spark-l" points={values.map((v, i) => `${x(i)},${y(v)}`).join(" ")} fill="none" stroke="#4B55C8" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
    <circle cx={x(values.length - 1)} cy={y(last)} r="3" fill={last < 0 ? "#D2452E" : "#4B55C8"} />
  </svg>;
}

/** Which technologies the open engineering ads name, as a share of the ads our scans read (rival firms' own ads left out). The change is shown
 *  only once a snapshot from about four weeks back exists: until then the page says how much history there is and claims no trend. */
export function Skills({ p }: { p: Pulse }) {
  const k = p.skills;
  if (!k || k.top.length === 0) return null;
  const max = Math.max(1, ...k.top.map((r) => r.share));
  const pts = (n: number | null) => n == null ? "—" : `${n > 0 ? "+" : n < 0 ? "−" : ""}${Math.abs(n).toFixed(1)} ${tr("pts")}`;
  return <section id="skills" className="mk-card mk-sec-card" aria-labelledby="mk-h-skills">
    <h2 id="mk-h-skills">{tr("Technologies in demand")}</h2>
    <p className="mk-sub">{tr("Share of the {} open engineering ads we read (week {}) that name each technology. Our own scans of company career pages and job boards; rivals' own ads are left out.", number(k.sample), k.as_of)}</p>
    <div className="mk-p-dem">
      {k.top.map((r) => <div key={r.tech} className="mk-p-dem-row" aria-label={tr("{}: {} ads, {}% of ads", r.tech, r.ads, r.share)}>
        <span className="mk-hb-l">{r.tech}</span>
        <span className="mk-p-dem-bars"><i className="is-now" style={{ width: `${(r.share / max) * 100}%` }} /></span>
        <b>{r.share}%</b>
        <span className={r.change_pts == null ? "mk-p-na" : r.change_pts < 0 ? "is-down" : "is-up"}>{pts(r.change_pts)}</span>
      </div>)}
    </div>
    {k.weeks < 5
      ? <p className="mk-note">{tr("No trend yet: {} weekly readings so far. The change against four weeks ago appears once there is one.", k.weeks)}</p>
      : <p className="mk-note">{k.rising.length > 0 && <>{tr("Rising")}: {k.rising.map((r) => r.tech).join(", ")}. </>}{k.falling.length > 0 && <>{tr("Falling")}: {k.falling.map((r) => r.tech).join(", ")}. </>}
        {tr("A technology counts as moving when its share changed by at least a point and a fifth.")}</p>}
  </section>;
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
export type RItem = { id: string; region: string; topic: string; firm: string | null; metric: string; value: string; period: string; statement: string; so_what: string;
  publisher: string; date: string; url: string; access: string; secondary: boolean; confidence: string; pl: { statement: string; so_what: string } };
export type Decision = { key: string; head: string; body: string; us: string; evidence: string[]; pl: { head: string; body: string; us: string } };
export type Research = { checked: string; regions: { key: string; label: string; lede: string; pl: { label: string; lede: string } }[]; decisions: Decision[]; items: RItem[] };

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
          <h3><Link to={`/market?view=decision&d=${d.key}`}>{t.head}</Link></h3>
          <p>{t.body}</p>
          <p className="mk-us">{t.us}</p>
          <Trust items={d.evidence.map((e) => byId[e]).filter(Boolean)} />
          <ul className="mk-p-ev" aria-label={tr("Evidence")}>
            {d.evidence.map((e) => byId[e]).filter(Boolean).map((i) => <li key={i.id}>
              <a href={i.url} target="_blank" rel="noopener noreferrer" title={isPl() ? i.pl.statement : i.statement}>
                {i.firm ? `${i.firm}: ` : ""}{i.value} <small>· {i.publisher}{i.secondary ? ` · ${tr("secondary")}` : ""}</small> ↗</a>
            </li>)}
          </ul>
          <Link className="mk-p-open" to={`/market?view=decision&d=${d.key}`}>{tr("Open the decision")} →</Link>
        </article>; })}
    </div>
  </section>;
}

/** How much a decision rests on: one segment per finding, primary sources first. */
function Trust({ items }: { items: RItem[] }) {
  const primary = items.filter((i) => !i.secondary).length, secondary = items.length - primary;
  const newest = items.map((i) => i.date).sort().pop();
  return <div className="mk-trust">
    <span className="mk-trust-bar" aria-hidden="true">{items.map((i, n) => <i key={i.id} className={n < primary ? "is-p" : "is-s"} />)}</span>
    <span>{tr("{} findings: {} primary, {} secondary", items.length, primary, secondary)}{newest ? ` · ${tr("newest {}", day(newest))}` : ""}</span>
  </div>;
}

const day = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(locale(), { day: "numeric", month: "short", year: "numeric" });
