import { useState, type CSSProperties } from "react";
import { Link } from "react-router-dom";
import { getLanguage, number, tr } from "../locale";
import { SourceChip, when } from "./MarketBrief";
import type { Pulse, RItem, Research } from "./MarketPulse";

/* One decision on its own page (/market?view=decision&d=key; backend: the research file's decisions and ri/market_trends.py DECISION_PAGES).
   How sure we are (findings, primary against secondary, markets, newest date), when the evidence was published, each finding with its
   source and what it means for us, the decision with one place to act on it, and the live signals in our own data that would confirm or
   weaken it. A signal the reader may not see, or that has no reading yet, says so; it never shows as zero. */

export type DecisionPage = { to: string; cta: string; watch: string[] };

const isPl = () => getLanguage() === "pl";
const signed = (v: number) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toLocaleString(isPl() ? "pl-PL" : "en-GB", { maximumFractionDigits: 1 })}`;
const ts = (iso: string) => new Date(`${iso.length === 7 ? `${iso}-01` : iso}T00:00:00`).getTime();

/** How sure we are: one segment per finding (primary first), with who said it and how fresh it is, in words. */
function Sure({ items, regions }: { items: RItem[]; regions: Research["regions"] }) {
  const primary = items.filter((i) => !i.secondary), secondary = items.filter((i) => i.secondary);
  const high = items.filter((i) => i.confidence === "high").length;
  const newest = items.map((i) => i.date).sort().pop();
  const label = (k: string) => { const r = regions.find((x) => x.key === k); return r ? (isPl() ? r.pl.label : r.label) : k; };
  const markets = [...new Set(items.map((i) => i.region))].map(label);
  const who = (xs: RItem[]) => [...new Set(xs.map((i) => i.publisher))].join(", ");
  return <aside className="mk-card mk-d-sure" aria-labelledby="mk-h-sure">
    <h2 id="mk-h-sure">{tr("How sure are we?")}</h2>
    <span className="mk-d-sure-bar" role="img" aria-label={tr("{} findings: {} primary, {} secondary", items.length, primary.length, secondary.length)}>
      {[...primary, ...secondary].map((i, n) => <i key={i.id} className={i.secondary ? "is-s" : "is-p"} style={{ animationDelay: `${n * 60}ms` }} />)}
    </span>
    <p><b>{tr("{} findings", items.length)}</b> {tr("from {}.", markets.join(", "))}{" "}
      {primary.length > 0 && <>{tr("{} primary ({})", primary.length, who(primary))}{secondary.length ? ", " : ". "}</>}
      {secondary.length > 0 && <>{tr("{} secondary ({}). ", secondary.length, who(secondary))}</>}
      {high === items.length ? tr("All rated high confidence by the research file.") : tr("{} of {} rated high confidence by the research file.", high, items.length)}
      {newest ? ` ${tr("Newest: {}.", when(newest))}` : ""}</p>
  </aside>;
}

/** When the evidence was published: one dot per finding on a date line, primary filled, secondary hollow. A dot opens its finding. */
function Dates({ items, open, onOpen }: { items: RItem[]; open: string | null; onOpen: (id: string) => void }) {
  const t = items.map((i) => ts(i.date));
  const lo = Math.min(...t), hi = Math.max(...t), span = hi - lo || 1;
  const x = (v: number) => (items.length === 1 || hi === lo ? 50 : 4 + ((v - lo) / span) * 92);
  const rows: number[] = [];                                   // stack findings published close together so dots never hide each other
  const placed = items.map((i, n) => { const px = x(t[n]); let row = 0; while (rows[row] != null && px - rows[row] < 4) row++; rows[row] = px; return { i, px, row }; });
  const depth = Math.max(1, ...placed.map((p) => p.row + 1));
  return <figure className="mk-card mk-d-dates">
    <figcaption><b>{tr("When the evidence was published")}</b><span>{tr("One dot per finding. Filled: primary source. Hollow: secondary.")}</span></figcaption>
    <div className="mk-d-line" style={{ height: 26 + depth * 22 } as CSSProperties}>
      {placed.map(({ i, px, row }, n) => <button key={i.id} type="button" className={`mk-d-dot${i.secondary ? " is-s" : ""}${open === i.id ? " is-on" : ""}`}
        style={{ left: `${px}%`, top: 4 + row * 22, animationDelay: `${n * 70}ms` }} onClick={() => onOpen(i.id)}
        aria-label={`${i.value}: ${isPl() ? i.pl.statement : i.metric}. ${i.publisher}, ${when(i.date)}`} title={`${i.value} · ${i.publisher}, ${when(i.date)}`} />)}
      <span className="mk-d-axis" style={{ top: 14 + depth * 22 }}><span>{when(items[t.indexOf(lo)].date)}</span><span>{when(items[t.indexOf(hi)].date)}</span></span>
    </div>
  </figure>;
}

/** One live signal from the pulse, in words, with where it comes from. Unknown or not visible is said, never drawn as zero. */
function Signal({ k, p }: { k: string; p: Pulse }) {
  const [kind, arg] = k.split(":");
  let head = "", value: string | null = null, note = "", src = "", to: string | null = null;
  if (kind === "moves") {
    const f = p.focus?.find((x) => x.key === arg);
    head = f ? f.label : "Rival moves"; src = "competitor tracker"; to = "/competitors/changed";
    if (!p.focus) note = "Needs access to the competitor tracker.";
    else if (f) { value = tr("{} in 12 months", number(f.n)); note = f.latest[0] ? `${tr("Latest")}: ${f.latest[0].firm}, ${f.latest[0].headline}` : tr("{} firms", f.firms); }
  } else if (kind === "billing") {
    head = "Fixed-price share of won deals"; src = "CRM, billing model field"; to = "/forecast";
    const b = p.billing;
    if (!b) note = "Shown to sales managers and admins.";
    else if (b.now.known === 0) note = tr("No won deal in 12 months has a billing model filled in yet.");
    else if (b.now.share == null) note = tr("Too few won deals with a billing model in 12 months ({} of {}).", b.now.known, b.now.won);
    else { value = `${b.now.share}%`; note = b.before.share == null ? tr("{} of {} won deals with a billing model, last 12 months", b.now.fixed, b.now.known)
      : tr("{}% the 12 months before", b.before.share); }
  } else if (kind === "jobs") {
    head = "IT job offers in Poland"; src = "justjoin.it, weekly";
    const j = p.jobs_market;
    if (!j) note = "No weekly reading yet.";
    else { value = number(j.offers); note = j.change_13w != null ? tr("{}% in 13 weeks", signed(j.change_13w)) : j.change_4w != null ? tr("{}% in 4 weeks", signed(j.change_4w)) : tr("The trend shows after a few weekly readings."); }
  } else if (kind === "demand") {
    const r = p.demand?.regions.find((x) => x.key === arg);
    head = tr("Demand in {}", tr(r?.label ?? arg)); src = "our buying signals"; to = "/signals?days=90";
    if (!p.demand) note = "Needs access to accounts.";
    else if (r) { value = tr("{} companies", number(r.now)); note = r.pct == null ? tr("{} the 90 days before; too few for a trend", r.before) : tr("{}% against the 90 days before", signed(r.pct)); }
  } else if (kind === "listed") {
    head = "US-listed IT services revenue"; src = "SEC filings, quarterly";
    if (!p.listed.length) note = "No quarter read yet.";
    else { const v = p.listed.map((f) => f.pct).sort((a, b) => a - b), mid = v[Math.floor(v.length / 2)];
      value = `${signed(mid)}%`; note = tr("Median of {} firms, latest quarter, year on year. Lowest {}%, highest {}%.", v.length, signed(v[0]), signed(v[v.length - 1])); }
  } else if (kind === "ai_first" || kind === "fs_heavy") {
    head = kind === "ai_first" ? "Rivals that lead with AI" : "Rivals heavy in financial services"; src = "competitor tracker"; to = "/competitors/rivals";
    const segs = (p.segments ?? []).filter((s) => s[kind] != null);
    if (!p.segments) note = "Needs access to the competitor tracker.";
    else if (!segs.length) note = "Too few firms with a known value yet.";
    else note = segs.map((s) => `${tr(s.label)} ${s[kind]}%`).join(" · ");
  }
  const body = <>
    <b>{tr(head)}</b>
    {value ? <span className="mk-d-sig-v">{value}</span> : <span className="mk-d-sig-v is-na">{tr("Not known yet")}</span>}
    {note && <span className="mk-d-sig-n">{tr(note)}</span>}
    <SourceChip level="live">{tr(src)}</SourceChip>
  </>;
  return to ? <Link to={to} className="mk-d-sig">{body}</Link> : <div className="mk-d-sig">{body}</div>;
}

export function Decision({ r, p, pages, dkey, onAll }: { r: Research; p: Pulse; pages: Record<string, DecisionPage>; dkey: string; onAll: () => void }) {
  const i = Math.max(0, r.decisions.findIndex((d) => d.key === dkey));
  const d = r.decisions[i], page = pages[d.key];
  const byId = Object.fromEntries(r.items.map((x) => [x.id, x]));
  const items = d.evidence.map((e) => byId[e]).filter(Boolean) as RItem[];
  const [open, setOpen] = useState<string | null>(items[0]?.id ?? null);
  const t = isPl() ? d.pl : d;
  const prev = r.decisions[i - 1], next = r.decisions[i + 1];
  const to = (k: string) => `/market?view=decision&d=${k}`;
  return <div className="mk-d">
    <nav className="mk-crumbs" aria-label={tr("Breadcrumb")}>
      <a href="/market?view=all" onClick={(e) => { e.preventDefault(); onAll(); }}>{tr("All trends and signals")}</a>
      <span aria-hidden="true">/</span><span>{tr("Decision {} of {}", i + 1, r.decisions.length)}</span>
    </nav>
    <header className="mk-d-head">
      <div>
        <h2>{t.head}</h2>
        <p>{t.body}</p>
      </div>
      <Sure items={items} regions={r.regions} />
    </header>
    <Dates items={items} open={open} onOpen={(id) => { setOpen(id); document.getElementById(`mk-ev-${id}`)?.scrollIntoView({ behavior: "smooth", block: "nearest" }); }} />
    <section className="mk-sec" aria-labelledby="mk-h-chain">
      <h2 id="mk-h-chain">{tr("From evidence to action")}</h2>
      <div className="mk-d-chain">
        <ol className="mk-d-ev">
          {items.map((x) => { const on = open === x.id, s = isPl() ? x.pl : x;
            return <li key={x.id} id={`mk-ev-${x.id}`} className={on ? "is-on" : ""}>
              <button type="button" aria-expanded={on} onClick={() => setOpen(on ? null : x.id)}>
                <b className="mk-d-ev-v">{x.value}</b>
                <span className="mk-d-ev-m">{x.firm && !x.metric.startsWith(x.firm) ? `${x.firm}: ` : ""}{x.metric}<small>{x.period}</small></span>
                <SourceChip level={x.secondary ? "secondary" : "primary"} />
              </button>
              {on && <div className="mk-d-ev-more">
                <p>{s.statement}</p>
                <p className="mk-us"><b>{tr("For us:")}</b> {s.so_what}</p>
                <a href={x.url} target="_blank" rel="noopener noreferrer">{x.publisher}, {when(x.date)} · {tr("read it")} ↗</a>
              </div>}
            </li>; })}
        </ol>
        <svg className="mk-d-join" viewBox="0 0 40 100" preserveAspectRatio="none" aria-hidden="true">
          <path d="M4 10 C30 10 20 50 36 50 M4 90 C30 90 20 50 36 50 M4 50 H36" fill="none" stroke="#9BA3D9" strokeWidth="2" vectorEffect="non-scaling-stroke" />
        </svg>
        <div className="mk-d-act">
          <span className="mk-k">{tr("Decision {} of {}", i + 1, r.decisions.length)}</span>
          <b>{t.head}</b>
          <p>{t.us}</p>
          {page && <Link className="mk-d-cta" to={page.to}>{tr(page.cta)}</Link>}
        </div>
      </div>
    </section>
    {page && <section className="mk-card mk-sec-card mk-d-watch" aria-labelledby="mk-h-watch">
      <h2 id="mk-h-watch">{tr("Watch in our own data")}</h2>
      <p className="mk-sub">{tr("Live signals that would confirm or weaken this decision.")}</p>
      <div className="mk-d-sigs">{page.watch.map((k) => <Signal key={k} k={k} p={p} />)}</div>
    </section>}
    <nav className="mk-d-pn" aria-label={tr("Other decisions")}>
      {prev ? <Link to={to(prev.key)}>← {isPl() ? prev.pl.head : prev.head}</Link> : <span />}
      {next ? <Link to={to(next.key)}>{isPl() ? next.pl.head : next.head} →</Link> : <span />}
    </nav>
  </div>;
}
