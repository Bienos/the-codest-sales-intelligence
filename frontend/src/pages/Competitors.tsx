import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Link, NavLink, useNavigate, useParams } from "react-router-dom";
import { api, patch, post, put } from "../api";
import { tr, useLanguage } from "../locale";
import { Err, Skeleton } from "../components/ui";
import { centreOpenTabs } from "../components/Sidebar";
import "../styles/competitors.css";
import CompetitorClients from "./CompetitorClients";
import CompetitorPressure from "./CompetitorPressure";
import AiVisibility from "./AiVisibility";
import { CertKey, CertTick, DealGaps, Duel, Momentum, ScoreGrid, StandGap, StandRanges, standTally, standVerdicts, ThreatMatrix, WinLossUnits } from "./CompetitorVisuals";

/* Competitor tracker (docs/competitor-tracker.md). Everything here is read from /api/competitors: tiers, overlap scores and pattern counts are
   worked out by the server from the rows, so the page never shows a number the data does not support. Every value shows its source, its date
   and its grade (official, reported or our estimate). */

type Fact = { value?: any; n?: number | null; source?: string; asOf?: string; grade?: string; trend?: string } | null | undefined;
type Move = { id: string; date: string; type: string; headline: string; detail?: string; sowhat?: string; source: string; grade: string; impact: number; status?: string };
type Comp = any;

const ORIGIN: Record<string, string> = { PL: "Poland", UA: "Ukraine", EU: "Rest of Europe", US: "US-headquartered" };
const TIER: Record<number, string> = { 0: "Us", 1: "Tier 1 · direct", 2: "Tier 2 · adjacent", 3: "Tier 3 · reference" };
const MARKETS = ["UK", "DACH", "Nordics", "PL", "US"];
const GRADE: Record<string, string> = { official: "Official", reported: "Reported", estimate: "Estimate" };
const OFFERS: Record<string, string> = { staff: "Staff augmentation", team: "Team extension / dedicated teams", product: "Product development with delivery responsibility", ai: "AI services" };
const ROLE: Record<string, string> = { incumbent: "Incumbent supplier", shortlisted: "Shortlisted with us", won_against: "We won against them", lost_to: "We lost to them", unknown: "Met, outcome unknown" };
const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function monthsOld(d: string | undefined, asOf: string): number | null {
  const m = String(d || "").match(/^(\d{4})(?:-(\d{2}))?/); const a = String(asOf || "").match(/^(\d{4})-(\d{2})/);
  if (!m || !a) return null;
  return (+a[1] - +m[1]) * 12 + (+a[2] - (m[2] ? +m[2] : 1));
}
function fmtD(d?: string | null): string {
  const m = String(d || "").match(/^(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?/);
  if (!m) return d || "";
  return (m[3] ? +m[3] + " " : "") + (m[2] ? tr(MON[+m[2] - 1]) + " " : "") + m[1];
}
function host(u?: string) { try { return new URL(u || "").hostname.replace(/^www\./, ""); } catch { return ""; } }

function moverText(c: Comp): string {
  const m = c.mover; if (!m) return "";
  const bits = [m.tierFrom != null ? tr("tier {} to tier {}", m.tierFrom, c.tier) : "", m.overlap ? tr("overlap {}{}", m.overlap > 0 ? "+" : "", m.overlap) : "", m.from ? tr("moved on the map") : ""].filter(Boolean);
  return tr("Since {}: {}", m.since, bits.join(", "));
}
const MoverChip = ({ c }: { c: Comp }) => (c.mover ? <span className="ct-chip ct-mover" title={moverText(c)}>{tr("Moved")} <span className="xs">· {moverText(c)}</span></span> : null);
const Grade = ({ g }: { g?: string }) => (g ? <i className={`ct-gr ${g}`} title={tr(GRADE[g] || g)} aria-label={tr(GRADE[g] || g)} /> : null);
function Src({ f, asOf }: { f: any; asOf: string }) {
  if (!f) return null;
  const old = f.asOf ? (monthsOld(f.asOf, asOf) ?? 0) > 18 : false;
  return <span className="ct-src"><Grade g={f.grade} />{f.source && <a href={f.source} target="_blank" rel="noopener noreferrer">{host(f.source)}</a>}
    {f.asOf && <span className={`ct-age${old ? " stale" : ""}`} title={old ? tr("Older than 18 months: check before use") : tr("Date of the source")}>{fmtD(f.asOf)}</span>}</span>;
}
const Val = ({ f }: { f: Fact }) => (f && f.value != null && f.value !== "" ? <>{String(f.value)}</> : <span className="muted">{tr("Not found")}</span>);
const Dot = ({ c }: { c: Comp }) => <i className={`ct-dot o-${c.origin}`} title={tr(ORIGIN[c.origin] || c.origin)} />;
const Meter = ({ n, max = 3 }: { n: number; max?: number }) => <span className="ct-meter" role="img" aria-label={tr("{} of {}", n, max)}>{Array.from({ length: max }, (_, i) => <i key={i} className={i < n ? "on" : ""} />)}</span>;
function Imp({ n }: { n: number }) { const t = n === 3 ? "High" : n === 2 ? "Medium" : "Low"; return <span className={`ct-imp i${n}`} title={tr("Impact on The Codest: {}", tr(t))}>{n === 3 ? "▲▲" : n === 2 ? "▲" : "·"} {tr(t)}</span>; }
function Markets({ c }: { c: Comp }) { const m = new Set(c.markets || []); return <span className="ct-mk">{MARKETS.map((k) => <span key={k} className={m.has(k) ? "on" : ""}>{k}</span>)}</span>; }
const Chips = ({ a }: { a?: string[] }) => (a && a.length ? <span className="ct-chips">{a.map((x, i) => <span key={i} className="ct-chip">{x}</span>)}</span> : <p className="small muted">{tr("Not found")}</p>);
const TierChip = ({ c }: { c: Comp }) => <span className={`ct-chip t${c.tier}`}>{tr(TIER[c.tier] || "")}</span>;

/* ------------------------------------------------------------------ freshness (GET /api/competitors/freshness, ri/competitor_freshness.py) */
/** "12 min ago", "5 h ago", "3 days ago": how long since a collector looked. */
function since(iso?: string | null): string {
  if (!iso) return tr("never");
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (isNaN(s)) return "";
  return s < 3600 ? tr("{} min ago", Math.max(1, Math.round(s / 60))) : s < 172800 ? tr("{} h ago", Math.round(s / 3600)) : tr("{} days ago", Math.round(s / 86400));
}
type Fresh = { now: string; checks: any[]; shared: any[]; firms: Record<string, any>; review: { waiting: number; oldest: string | null; lastConfirmed: string | null };
  cases: { read: number; named: number; linked: number; lastRead: string | null; paused: string | null }; worker: boolean; canRefresh: boolean; cooldownMinutes: number };

/** Reads the freshness of every check; polls every 8 s while a "Check now" runs (and reloads the tracker when it ends), else every 2 min. */
function useFresh(onFinished: () => void): [Fresh | null, () => void] {
  const [f, setF] = useState<Fresh | null>(null);
  const [n, setN] = useState(0);
  const running = f ? Object.values(f.firms).some((x: any) => x.refreshing) : false;
  useEffect(() => {
    let live = true;
    const load = () => api<Fresh>("/api/competitors/freshness").then((x) => {
      if (!live) return;
      setF((prev) => { const was = prev && Object.values(prev.firms).some((y: any) => y.refreshing); const now = Object.values(x.firms).some((y: any) => y.refreshing);
        if (was && !now) onFinished(); return x; });
    }).catch(() => undefined);
    load();
    const t = setInterval(load, running ? 8000 : 120000);
    return () => { live = false; clearInterval(t); };
  }, [n, running]);   // eslint-disable-line react-hooks/exhaustive-deps
  return [f, () => setN((x) => x + 1)];
}

function FreshStrip({ f, manage }: { f: Fresh | null; manage?: boolean }) {
  if (!f) return null;
  const newest = f.checks.map((c) => c.newest).filter(Boolean).sort().pop() as string | undefined;
  const late = f.checks.reduce((s, c) => s + c.late, 0) + f.shared.filter((x) => x.late).length;
  const errors = f.checks.reduce((s, c) => s + c.errors, 0) + f.shared.filter((x) => x.error).length;
  const state = !newest || (Date.now() - new Date(newest).getTime()) > 3 * 86400000 ? "failing" : late || errors ? "late" : "ok";
  const every = (d: (number | null)[] | number) => Array.isArray(d)
    ? d.map((x, i) => x ? `T${i + 1} ${x === 1 ? tr("daily") : x === 7 ? tr("weekly") : x === 14 ? tr("every 2 weeks") : tr("monthly")}` : null).filter(Boolean).join(" · ")
    : d === 1 ? tr("daily") : d === 7 ? tr("weekly") : tr("monthly");
  return <details className={`ct-fresh ${state}`}>
    <summary><i className="dot" aria-hidden="true" />
      <span><b>{tr("Checked automatically")}</b> · {tr("last check {}", since(newest))}</span>
      {late > 0 && <span className="warn">{tr("Late checks: {}", late)}</span>}
      {errors > 0 && <span className="warn">{tr("Failed on the last try: {}", errors)}</span>}
      {f.cases.read > 0 && <span>{tr("Case studies read: {}", f.cases.read)}</span>}
      {f.review.waiting > 0 && <span className="warn">{manage ? <Link to="/competitors/review">{tr("Waiting for review: {}", f.review.waiting)}</Link> : tr("Waiting for review: {}", f.review.waiting)}</span>}
      <span className="more">{tr("Details")}</span>
    </summary>
    <p className="xs muted">{tr("Facts with a date (headcount, revenue, homepage headline) show the date of their source. Collectors re-check every firm on the schedule below; what they find about moves waits for a reviewer before it shows here, so a long review queue means this page is behind what was collected.")}</p>
    <table className="ct-data"><thead><tr><th>{tr("Check")}</th><th>{tr("How often")}</th><th>{tr("Last run")}</th><th>{tr("Oldest firm")}</th><th>{tr("Firms")}</th><th>{tr("Late or failed")}</th></tr></thead><tbody>
      {f.checks.map((c) => <tr key={c.key}><td><b>{tr(c.label)}</b><br /><span className="xs muted">{tr(c.what)}</span></td><td className="small">{every(c.everyDays)}</td>
        <td className="small">{since(c.newest)}</td><td className="small">{c.oldest ? since(c.oldest) : "–"}</td><td className="small">{c.covered} / {c.firms}</td>
        <td className="small">{c.late || c.errors ? <span className="ct-warn">{[c.late ? tr("{} late", c.late) : "", c.errors ? tr("{} failed", c.errors) : ""].filter(Boolean).join(", ")}</span> : "–"}</td></tr>)}
      {f.shared.map((c) => <tr key={c.key}><td><b>{tr(c.label)}</b><br /><span className="xs muted">{tr(c.what)}</span></td><td className="small">{every(c.everyDays)}</td>
        <td className="small">{since(c.at)}</td><td className="small">{tr("all firms at once")}</td><td className="small">–</td>
        <td className="small">{c.late || c.error ? <span className="ct-warn">{c.error || tr("late")}</span> : "–"}</td></tr>)}
    </tbody></table>
    {f.cases.paused && <p className="xs muted">{f.cases.paused === "no_ai_budget" ? tr("Case studies are not read: no AI budget is set on the worker.") : tr("Case-study reading is paused: the last 30% of this month's AI budget is kept for people's own research.")}</p>}
  </details>;
}

/** On a profile: when this firm was last looked at, what is late, and "Check now". */
function FreshBadge({ c, f, refresh }: { c: Comp; f: Fresh | null; refresh: () => void }) {
  const [busy, setBusy] = useState(false); const [msg, setMsg] = useState("");
  const x = f?.firms[c.key];
  if (!x) return null;
  const running = !!x.refreshing;
  const state = running ? "is-run" : x.errors.length ? "is-err" : x.late.length ? "is-late" : x.checkedAt ? "is-ok" : "is-wait";
  const check = () => { setBusy(true); setMsg(""); post(`/api/competitors/${c.key}/refresh`).then(() => { setMsg(tr("Checking every source for this firm. This takes a minute or two.")); refresh(); })
    .catch((e) => setMsg(errText(e))).finally(() => setBusy(false)); };
  const label = (k: string) => tr(CHECKS.find(([key]) => key === k)?.[1] || k);
  return <div className={`ct-fbadge ${state}`} role="status">
    <i className="dot" aria-hidden="true" />
    <span>{running ? tr("Checking now…") : x.checkedAt ? tr("Checked {}", since(x.checkedAt)) : tr("Not checked yet")}</span>
    {!running && x.late.length > 0 && <span className="xs" title={x.late.map(label).join(", ")}>{tr("{} late: {}", x.late.length, x.late.map(label).join(", "))}</span>}
    {!running && x.errors.length > 0 && <span className="xs" title={x.errors.map(label).join(", ")}>{tr("last try failed: {}", x.errors.map(label).join(", "))}</span>}
    {f?.canRefresh && <button type="button" className="ct-check-now" disabled={busy || running || !!x.cooldownUntil || !f.worker} onClick={check}
      title={!f.worker ? tr("The background worker is not running") : x.cooldownUntil ? tr("Checked by hand less than {} minutes ago", f.cooldownMinutes) : tr("Run every check for this firm now")}>
      {running ? tr("Checking…") : tr("Check now")}</button>}
    {msg && <span className="xs">{msg}</span>}
  </div>;
}

export default function Competitors({ canCampaign = false }: { canCampaign?: boolean }) {
  const { view = "rivals", key } = useParams();
  const [d, setD] = useState<any>(null);
  const [err, setErr] = useState<unknown>(null);
  const [n, setN] = useState(0);
  const reload = () => setN((x) => x + 1);
  const [fresh, refreshFresh] = useFresh(reload);
  const lang = useLanguage();          // the text is translated on the server; switching language fetches it again
  useEffect(() => { setErr(null); api(`/api/competitors?lang=${lang}`).then(setD).catch(setErr); }, [n, lang]);
  useEffect(() => { centreOpenTabs(); }, [view, d]);
  if (err) return <Err e={err} onRetry={reload} />;
  if (!d) return <Skeleton rows={6} />;
  if (d.empty) return <div className="empty"><b>{tr("No competitors loaded yet")}</b>{tr("The research seed loads when the server starts (ri seed). Ask an administrator to run it.")}</div>;
  const all: Comp[] = [d.us, ...d.competitors];
  const byKey: Record<string, Comp> = Object.fromEntries(all.map((c) => [c.key, c]));
  const current = view === "profile" ? "profiles" : view;
  const extra: [string, string][] = [["method", "Method"], ...(d.can?.manage ? [["review", d.waiting ? tr("Review ({})", d.waiting) : "Review"] as [string, string]] : [])];
  const tab = ([k, l]: [string, string]) => <NavLink key={k} to={`/competitors/${k}`} className={() => (k === current ? "active" : "")} aria-current={k === current ? "page" : undefined}>{tr(l)}</NavLink>;
  const ctx = { d, all, byKey, reload, asOf: d.asOf as string, fresh, refreshFresh };
  const sellerTab = ([k, l]: [string, string]) => { const on = k === current || (k === "rivals" && current === "rival");
    return <Link key={k} to={`/competitors/${k}`} className={on ? "active" : undefined} aria-current={on ? "page" : undefined}>{tr(l)}</Link>; };
  if (["rivals", "rival", "changed", "clients"].includes(current)) {
    const rival = current === "rival" && key ? byKey[key] : null;
    return (
      <div className="ct ct-seller">
        <div className="ct-shead">
          <div><h1>{tr("Competitors")}</h1>
            <p className="small muted">{tr("Who we meet in deals, what to say against each, and what they changed lately.")}</p></div>
          <Link to="/competitors/briefing" className="small ct-analysis">{tr("Analysis")} →</Link>
        </div>
        <nav className="ct-stabs" aria-label={tr("Views")}>{SELLER.map(sellerTab)}</nav>
        {current === "rivals" && <Rivals {...ctx} />}
        {current === "rival" && (rival && rival.tier !== 0 ? <Battlecard c={rival} asOf={ctx.asOf} />
          : <div className="empty"><b>{tr("No such firm")}</b><Link to="/competitors/rivals">{tr("All rivals")}</Link></div>)}
        {current === "changed" && <WhatChanged {...ctx} />}
        {current === "clients" && <CompetitorClients canCampaign={canCampaign} />}
      </div>
    );
  }
  return (
    <div className="ct">
      <p className="small mt-0"><Link to="/competitors/rivals">← {tr("Rivals")}</Link></p>
      <div className="page-head">
        <div className="eyebrow">{tr("Competitors")}</div>
        <h1>{tr("Competitor analysis")}</h1>
        <p className="sub">{d.lede}</p>
        <div className="ct-meta">
          <span><b>{tr("Profiles as of {}", fmtD(d.asOf))}</b> · {tr("{} companies", d.competitors.length)} · {tr("{} dated moves", d.competitors.reduce((s: number, c: Comp) => s + c.moves.length, 0))}</span>
          <span className="ct-legend">
            <span><i className="ct-gr official" />{tr("Official: their own site or filing")}</span>
            <span><i className="ct-gr reported" />{tr("Reported: press, rankings, review sites")}</span>
            <span><i className="ct-gr estimate" />{tr("Estimate: our judgement")}</span>
            <span className="ct-age stale">{tr("older than 18 months")}</span>
          </span>
          <details className="ct-legend-d"><summary>{tr("Where the data comes from")}</summary>
          <span className="ct-legend ct-legend-in">
            <span><i className="ct-gr official" />{tr("Official: their own site or filing")}</span>
            <span><i className="ct-gr reported" />{tr("Reported: press, rankings, review sites")}</span>
            <span><i className="ct-gr estimate" />{tr("Estimate: our judgement")}</span>
            <span className="ct-age stale">{tr("older than 18 months")}</span>
          </span>
          </details>
        </div>
      </div>
      <FreshStrip f={fresh} manage={d.can?.manage} />
      <nav className="ct-tabs ct-atabs" aria-label={tr("Analysis views")}>
        {[...ANALYSIS.filter(([k]) => k !== "method"), ...extra].map(tab)}
      </nav>
      {current === "deal" && <DealFocus {...ctx} picked={key} />}
      {current === "briefing" && <Briefing {...ctx} />}
      {current === "landscape" && <Landscape {...ctx} />}
      {current === "compare" && <Compare {...ctx} />}
      {current === "profiles" && <Profiles {...ctx} selected={key} />}
      {current === "moves" && <Moves {...ctx} />}
      {current === "patterns" && <Patterns {...ctx} />}
      {current === "head-to-head" && <HeadToHead {...ctx} />}
      {current === "pressure" && <CompetitorPressure />}
      {current === "ai-search" && <AiVisibility />}
      {current === "method" && <Method {...ctx} />}
      {current === "review" && d.can?.manage && <Review {...ctx} />}
      <p className="ct-foot small muted">{tr("Research seed from public sources ({}): company sites, registry filings, ITwiz BEST100, Clutch, press and buyer studies. Scores, tiers and map placements are judgements and are labelled as such.", fmtD(d.seedAsOf))}</p>
    </div>
  );
}

type Ctx = { d: any; all: Comp[]; byKey: Record<string, Comp>; reload: () => void; asOf: string; fresh?: Fresh | null; refreshFresh?: () => void };
const ProfileLink = ({ c, children }: { c: Comp; children?: ReactNode }) => <Link to={`/competitors/profile/${c.key}`}>{children ?? c.name}</Link>;

/* ------------------------------------------------------------------ Rivals: the seller's view (docs/usability-review-2026-12-05.md, 3.4)
   Three tabs instead of thirteen: Rivals (one row per firm we meet, each opening a one-screen battlecard), What changed (dated moves of the
   last three months) and Their clients. The other views are analysis for whoever owns positioning, behind one link. */
const SELLER: [string, string][] = [["rivals", "Rivals"], ["changed", "What changed"], ["clients", "Their clients"]];
const ANALYSIS: [string, string][] = [["briefing", "Briefing"], ["profiles", "Profiles"], ["deal", "Deal focus"], ["head-to-head", "Head-to-head"],
  ["landscape", "Landscape"], ["compare", "Compare"], ["patterns", "Patterns"], ["moves", "All moves"], ["ai-search", "AI search"], ["pressure", "Pressure"], ["method", "Method"]];
const CHANGED_MONTHS = 3;
const newest = (a: Move, b: Move) => String(b.date).localeCompare(String(a.date));
const byOverlap = (a: Comp, b: Comp) => (b.overlap?.total ?? 0) - (a.overlap?.total ?? 0) || a.name.localeCompare(b.name);
function recordLine(h: any): string | null {
  if (!h || !h.met) return null;
  return h.win_rate == null ? tr("Met in {} deals: {} won, {} lost.", h.met, h.won, h.lost)
    : tr("Met in {} deals: {} won, {} lost, win rate {}%.", h.met, h.won, h.lost, Math.round(h.win_rate * 100));
}

function Rivals({ d }: Ctx) {
  const [more, setMore] = useState(false);
  const t1 = d.competitors.filter((c: Comp) => c.tier === 1).sort(byOverlap);
  const t2 = d.competitors.filter((c: Comp) => c.tier === 2).sort(byOverlap);
  const row = (c: Comp) => {
    const m: Move | undefined = c.moves.slice().sort(newest)[0];
    const rec = recordLine(c.h2h);
    const o = c.overlap?.total ?? null;
    return <li key={c.key}><Link to={`/competitors/rival/${c.key}`} className="rv-row">
      <span className="rv-name"><b>{c.name}</b><span className="rv-one">{c.oneLiner}</span></span>
      <span className="rv-olap" title={o == null ? undefined : tr("Overlap with us: {} of 100", o)}><b>{o ?? "–"}</b>
        <span className="rv-olap-bar" aria-hidden="true"><i style={{ width: `${o ?? 0}%` }} /></span></span>
      <span className="rv-last">{m ? <><span className="rv-date">{fmtD(m.date)}</span> {m.headline}</> : <span className="muted">{tr("No dated move yet")}</span>}</span>
      <span className="rv-rec">{rec ?? <span className="muted">{tr("Not in a recorded deal yet")}</span>}</span>
    </Link></li>;
  };
  return <section className="rv">
    <div className="rv-cols" aria-hidden="true"><span>{tr("Firm")}</span><span>{tr("Overlap")}</span><span>{tr("Latest move")}</span><span>{tr("Our record")}</span></div>
    <ul className="rv-list" aria-label={tr("Firms we meet most often")}>{t1.map(row)}</ul>
    {t2.length > 0 && <>
      <button type="button" className="ct-more" aria-expanded={more} onClick={() => setMore((v) => !v)}>
        {more ? tr("Hide the firms we meet less often") : tr("Show {} firms we meet less often", t2.length)}</button>
      {more && <ul className="rv-list" aria-label={tr("Firms we meet less often")}>{t2.map(row)}</ul>}</>}
  </section>;
}

/** One rival on one screen: what to say, how we win, what to ask, their strong and weak points, our record and their latest moves. */
function Battlecard({ c, asOf }: { c: Comp; asOf: string }) {
  const three = (a?: string[]) => (a && a.length ? <ul className="ct-ul">{a.slice(0, 3).map((x, i) => <li key={i}>{x}</li>)}</ul>
    : <p className="small muted">{tr("Not enough evidence yet.")}</p>);
  const moves: Move[] = c.moves.slice().sort(newest).slice(0, 3);
  return <article className="bc">
    <header className="bc-head">
      <div>
        <Link to="/competitors/rivals" className="small">← {tr("All rivals")}</Link>
        <h2>{tr("Against {}", c.name)}</h2>
        <p className="bc-one">{c.oneLiner}</p>
        <p className="small muted">{c.url && <><a href={c.url} target="_blank" rel="noopener noreferrer">{host(c.url)}</a> · </>}{tr(TIER[c.tier] || "")}
          {c.overlap && <> · {tr("overlap {} of 100", c.overlap.total)}</>}</p>
      </div>
      <div className="bc-actions"><button type="button" className="btn" onClick={() => window.print()}>{tr("Print")}</button>
        <Link className="btn" to={`/competitors/profile/${c.key}`}>{tr("Full profile")}</Link></div>
    </header>
    {c.quickDismiss && <div className="bc-say"><div className="ct-label">{tr("If the buyer mentions them, say")}</div><p>{c.quickDismiss}</p></div>}
    <div className="bc-grid">
      <section><h3>{tr("How we win")}</h3>{three(c.howWeWin)}</section>
      <section><h3>{tr("Ask the buyer")}</h3>{three(c.questions)}</section>
      <section><h3>{tr("Why buyers pick them")}</h3>{three(c.strengths)}</section>
      <section><h3>{tr("Where they are weaker")}</h3>{three(c.weaknesses)}</section>
    </div>
    <div className="bc-grid bc-low">
      <section><h3>{tr("Our record against them")}</h3><p className="small">{recordLine(c.h2h) ?? tr("No Pipedrive deal names them yet.")}</p></section>
      <section><h3>{tr("Latest moves")}</h3>{moves.length ? <ul className="bc-moves">{moves.map((m) => <li key={m.id}>
        <span className="rv-date">{fmtD(m.date)}</span> {m.headline} <Src f={{ source: m.source, grade: m.grade }} asOf={asOf} /></li>)}</ul>
        : <p className="small muted">{tr("No dated move yet")}</p>}</section>
    </div>
    <p className="ct-note">{tr("Internal draft for sellers. Before any of this reaches a prospect, check it against the brand claims register: only cleared claims, no client names, no unapproved numbers.")}</p>
  </article>;
}

/** Dated moves of the firms we meet, last three months, newest first; small moves only on request. */
function WhatChanged({ d, asOf }: Ctx) {
  const [small, setSmall] = useState(false);
  const today = new Date().toISOString().slice(0, 10);
  const recent = d.competitors.filter((c: Comp) => c.tier === 1 || c.tier === 2)
    .flatMap((c: Comp) => c.moves.map((m: Move) => ({ ...m, c })))
    .filter((m: any) => (monthsOld(m.date, today) ?? 99) <= CHANGED_MONTHS);
  const shown = recent.filter((m: any) => small || m.impact >= 2).sort(newest);
  const hidden = recent.length - recent.filter((m: any) => m.impact >= 2).length;
  return <section className="wc">
    {shown.length === 0 ? <p className="muted">{tr("Nothing important changed in the last three months.")}</p>
      : <ul className="wc-list">{shown.map((m: any) => <li key={m.id} className={m.impact === 3 ? "is-high" : undefined}>
        <span className="rv-date">{fmtD(m.date)}</span>
        <div><Link to={`/competitors/rival/${m.c.key}`}><b>{m.c.name}</b></Link>{m.impact === 3 && <span className="wc-high">{tr("High impact")}</span>}
          <p className="wc-what">{m.headline}</p>{m.sowhat && <p className="small"><b>{tr("So what:")}</b> {m.sowhat}</p>}
          <Src f={{ source: m.source, grade: m.grade }} asOf={asOf} /></div></li>)}</ul>}
    {hidden > 0 && <button type="button" className="ct-more" aria-expanded={small} onClick={() => setSmall((v) => !v)}>
      {small ? tr("Hide small moves") : tr("Show {} small moves too", hidden)}</button>}
  </section>;
}

/* ------------------------------------------------------------------ Briefing */
const TREND: Record<string, [string, string]> = { up: ["▲", "Growing"], down: ["▼", "Shrinking"], flat: ["■", "Flat"] };
function Trend({ t, quiet }: { t?: string; quiet?: boolean }) { const x = t ? TREND[t] : null; return x ? <span className={`ct-trend ${t}`}>{x[0]} {tr(x[1])}</span> : quiet ? null : <span className="ct-trend none">{tr("Not known")}</span>; }
function Overlap({ o, big }: { o: any; big?: boolean }) {
  if (!o) return null;
  const parts: [string, number, number, string][] = [["k1", o.buyers, 30, "Same buyers"], ["k2", o.selling, 30, "Same way of selling"], ["k3", o.markets, 20, "Same markets"], ["k4", o.size, 20, "Similar size"]];
  const label = tr("Overlap {} of 100", o.total) + ": " + parts.map(([, v, m, l]) => `${tr(l)} ${v}/${m}`).join(", ");
  return <span className={`ct-olap${big ? " big" : ""}`} role="img" aria-label={label} title={label}>
    <span className="bar">{parts.map(([k, v]) => <i key={k} className={k} style={{ width: `${v}%` }} />)}</span>
    {big && <span className="parts">{parts.map(([k, v, m, l]) => <span key={k}><i className={`ct-dot ${k}`} />{tr(l)} <b>{v}</b>/{m}</span>)}</span>}
  </span>;
}

function Briefing({ d, asOf }: Ctx) {
  const [open, setOpen] = useState<number | null>(null);
  const [ranges, setRanges] = useState(false);
  const [allMoves, setAllMoves] = useState(false);
  const [allIns, setAllIns] = useState(false);
  const moves12 = d.competitors.flatMap((c: Comp) => c.moves.map((m: Move) => ({ ...m, c }))).filter((m: any) => (monthsOld(m.date, asOf) ?? 99) <= 12);
  const recent = moves12.slice().sort((a: any, b: any) => b.impact - a.impact || String(b.date).localeCompare(String(a.date))).slice(0, 6);
  const t1 = d.competitors.filter((c: Comp) => c.tier === 1).sort((a: Comp, b: Comp) => b.overlap.total - a.overlap.total);
  const tiers = [1, 2, 3].map((t) => d.competitors.filter((c: Comp) => c.tier === t).length);
  const stand = standTally(d);
  const verdicts = standVerdicts(d);
  const named = (cls: string) => verdicts.filter((v) => v.cls === cls).map((v) => (cls === "level" ? tr(v.label) : tr("{} ({} against {})", tr(v.label), v.us, v.med)));
  const summary = ["ahead", "level", "behind"].map((cls) => ({ cls, n: named(cls) })).filter((x) => x.n.length);
  // high-impact moves in each of the last four quarters (oldest first)
  const quarters = [3, 2, 1, 0].map((q) => moves12.filter((m: any) => m.impact === 3 && Math.floor((monthsOld(m.date, asOf) ?? 99) / 3) === q).length);
  const qTop = Math.max(1, ...quarters);
  const rival = t1[0];
  const movers = d.competitors.filter((c: Comp) => c.mover).sort((a: Comp, b: Comp) => a.tier - b.tier);
  return (
    <section className="ct-view">
      {summary.length > 0 && <p className="ct-verdict-line">{summary.map((x) => <span key={x.cls} className={`v-${x.cls}`}>
        {x.cls === "ahead" ? tr("Ahead on {}.", x.n.join(", ")) : x.cls === "level" ? tr("Level on {}.", x.n.join(", ")) : tr("Behind on {}.", x.n.join(", "))} </span>)}</p>}
      {movers.length > 0 && <div className="card ct-movers"><h3 className="ct-h">{tr("Who moved since last quarter")}</h3>
        <ul className="ct-ul small">{movers.map((c: Comp) => <li key={c.key}><ProfileLink c={c} />: {moverText(c)}</li>)}</ul>
        <p className="xs muted">{tr("Against the stored snapshot of an earlier quarter: a tier change, an overlap change of 10 or more, or a clear move on the map. The Landscape map draws the trail.")}</p></div>}
      <div className="ct-kpis ct-kpis2">
        <div className="ct-kpi2"><span className="ct-label">{tr("Firms tracked")}</span><b>{d.competitors.length}</b>
          <span className="ct-split" role="img" aria-label={tr("{} in tier 1, {} in tier 2, {} in tier 3", tiers[0], tiers[1], tiers[2])}>
            {tiers.map((n, i) => n > 0 && <i key={i} className={`t${i + 1}`} style={{ flex: n }} />)}</span>
          <span className="xs">{tr("{} tier 1 · {} tier 2 · {} tier 3", tiers[0], tiers[1], tiers[2])}</span></div>
        <div className="ct-kpi2"><span className="ct-label">{tr("Where we stand on {} quality measures", stand.of)}</span>
          <span className="ct-tally2"><span className="behind">{stand.behind}</span><span className="level">{stand.level}</span><span className="ahead">{stand.ahead}</span></span>
          <span className="ct-split" role="img" aria-label={tr("{} behind, {} level, {} ahead", stand.behind, stand.level, stand.ahead)}>
            {stand.behind > 0 && <i className="behind" style={{ flex: stand.behind }} />}{stand.level > 0 && <i className="level" style={{ flex: stand.level }} />}{stand.ahead > 0 && <i className="ahead" style={{ flex: stand.ahead }} />}</span>
          <span className="xs">{tr("behind · level · ahead of tier 1; size, price and hiring are shown, not counted")}</span></div>
        <div className="ct-kpi2"><span className="ct-label">{tr("High-impact moves")}</span><b>{moves12.filter((m: any) => m.impact === 3).length}</b>
          <span className="ct-qbars" role="img" aria-label={tr("By quarter, oldest first: {}", quarters.join(", "))}>{quarters.map((n, i) => <i key={i} className={i === 3 ? "now" : ""} style={{ height: `${Math.max(4, (n / qTop) * 100)}%` }} />)}</span>
          <span className="xs">{tr("in the last 12 months, by quarter")}</span></div>
        {rival && <Link className="ct-kpi2 ct-rival" to={`/competitors/profile/${rival.key}`}>
          <svg viewBox="0 0 64 64" width="72" height="72" aria-hidden="true"><circle cx="32" cy="32" r="26" className="ring-bg" /><circle cx="32" cy="32" r="26" className="ring" strokeDasharray={`${(rival.overlap.total / 100) * 163.4} 163.4`} transform="rotate(-90 32 32)" />
            <text x="32" y="38" textAnchor="middle">{rival.overlap.total}</text></svg>
          <span><span className="ct-label">{tr("Closest rival")}</span><b className="nm">{rival.name}</b><span className="xs">{tr("overlap {} of 100", rival.overlap.total)}</span></span>
        </Link>}
      </div>

      <div className="card ct-card2"><div className="ct-row spread"><h3 className="ct-h2">{tr("Us against the tier 1 median")}</h3><Link className="small" to="/competitors/compare">{tr("Go head to head")}</Link></div>
        <p className="xs muted">{tr("Bar length is how far we are from the median of the {} direct competitors. What we are behind on comes first: that is what to fix. Grey rows (size, price, hiring) are not better or worse.", t1.length)}</p>
        <StandGap d={d} />
        <button type="button" className="ct-more" aria-expanded={ranges} onClick={() => setRanges((v) => !v)}>{ranges ? tr("Hide every firm's value") : tr("Show every firm's value")}</button>
        {ranges && <StandRanges d={d} />}
      </div>

      <div className="ct-stack">
        <div className="card ct-card2"><div className="ct-row spread"><h3 className="ct-h2">{tr("Who meets us in a deal")}</h3><Link className="small" to="/competitors/compare">{tr("Compare side by side")}</Link></div>
          <div className="ct-olap-keys" aria-hidden="true"><span><i className="k1" />{tr("Same buyers")}</span><span><i className="k2" />{tr("Same way of selling")}</span><span><i className="k3" />{tr("Same markets")}</span><span><i className="k4" />{tr("Similar size")}</span></div>
          <ol className="ct-rank">{t1.map((c: Comp, i: number) => <li key={c.key}>
            <span className={`rk${i === 0 ? " top" : ""}`}>{i + 1}</span>
            <span className="who"><ProfileLink c={c} /><span className="xs muted">{c.archetype}</span></span>
            <Overlap o={c.overlap} />
            <b className="sc">{c.overlap.total}</b>
            <Trend t={c.revenue?.trend} quiet />
          </li>)}</ol>
        </div>
        <div className="card ct-card2"><div className="ct-row spread"><h3 className="ct-h2">{tr("Who is moving")}</h3><Link className="small" to="/competitors/moves">{tr("All moves")}</Link></div>
          <p className="xs muted">{tr("Every confirmed move in the last 12 months, by month. The firms at the top changed the most.")}</p>
          <Momentum d={d} limit={8} />
        </div>
      </div>

      <div className="card ct-card2"><div className="ct-row spread"><h3 className="ct-h2">{tr("Biggest moves, and what they mean for us")}</h3><Link className="small" to="/competitors/moves">{tr("All moves")}</Link></div>
        <div className={`ct-mcards${allMoves ? "" : " ct-clip"}`}>{recent.map((m: any) => <article key={m.id} className={`ct-mcard imp${m.impact}`}>
          <div className="ct-row spread"><ProfileLink c={m.c}><b>{m.c.name}</b></ProfileLink><span className="xs muted">{fmtD(m.date)}</span></div>
          <p className="what">{m.headline}</p>
          {m.sowhat && <p className="so"><b>{tr("For us:")}</b> {m.sowhat}</p>}
          <Src f={{ source: m.source, grade: m.grade }} asOf={asOf} />
        </article>)}</div>
        {recent.length > 3 && <button type="button" className="ct-more ct-more-ph" aria-expanded={allMoves} onClick={() => setAllMoves((v) => !v)}>{allMoves ? tr("Show fewer") : tr("Show {} more", recent.length - 3)}</button>}
      </div>

      <div className="card ct-card2"><h3 className="ct-h2">{tr("What the evidence says")}</h3>
        <div className={`ct-insights${allIns ? "" : " ct-clip"}`}>{d.briefing.map((x: any, i: number) => <article key={i} className="ct-ins">
          <div className="ct-ins-h"><span className="n">{i + 1}</span><h4>{x.title}</h4></div>
          <p className="ct-ins-act"><b>{tr("For us:")}</b> {x.action}</p>
          <button type="button" className="ct-more" aria-expanded={open === i} onClick={() => setOpen(open === i ? null : i)}>{open === i ? tr("Hide the evidence") : tr("Show the evidence")}</button>
          {open === i && <p className="small ct-ins-ev">{x.text}</p>}
        </article>)}</div>
        {d.briefing.length > 3 && <button type="button" className="ct-more ct-more-ph" aria-expanded={allIns} onClick={() => setAllIns((v) => !v)}>{allIns ? tr("Show fewer") : tr("Show {} more", d.briefing.length - 3)}</button>}
      </div>
    </section>
  );
}

function MoveRow({ m, c, asOf, types }: { m: Move; c?: Comp; asOf: string; types?: Record<string, any> }) {
  return <div className={`ct-mv imp${m.impact}`}><span className="when">{fmtD(m.date)}</span><div className="body">
    <div className="ct-row">{c && <><Dot c={c} /><ProfileLink c={c}><b>{c.name}</b></ProfileLink></>}<Imp n={m.impact} />{types && <span className="ct-chip">{tr(types[m.type]?.label || m.type)}</span>}</div>
    <div className="what">{m.headline}</div>
    {m.sowhat && <p className="ct-so"><b>{tr("So what:")}</b> {m.sowhat}</p>}
    {m.detail && <details className="ct-det"><summary>{tr("Details")}</summary><p className="small">{m.detail}</p></details>}
    <Src f={{ source: m.source, grade: m.grade }} asOf={asOf} />
  </div></div>;
}

/* ------------------------------------------------------------------ Landscape */
function Landscape({ d, all, asOf }: Ctx) {
  const nav = useNavigate();
  const [tier, setTier] = useState("all"); const [origin, setOrigin] = useState("all"); const [names, setNames] = useState(false);
  const [tip, setTip] = useState<{ c: Comp; x: number; y: number } | null>(null);
  const W = 760, H = 520, L = 58, R = 24, T = 30, B = 58, pw = W - L - R, ph = H - T - B;
  const X = (v: number) => L + (v / 10) * pw, Y = (v: number) => T + ph - (v / 10) * ph;
  const vis = (c: Comp) => c.tier === 0 || ((tier === "all" || String(c.tier) === tier) && (origin === "all" || c.origin === origin));
  const rad = (c: Comp) => { const n = c.headcount?.n || 150; return n < 250 ? 5 : n < 1000 ? 7 : n < 5000 ? 9.5 : 12; };
  const pts = useMemo(() => {
    const sorted = all.slice().sort((a, b) => (a.tier === 0 ? -1 : b.tier === 0 ? 1 : (b.headcount?.n || 0) - (a.headcount?.n || 0)));
    const placed: { x: number; y: number; r: number }[] = [];
    const steps = [[0, 0], [1, 0], [-1, 0], [0, -1], [0, 1], [1, -1], [-1, 1], [1, 1], [-1, -1], [2, 0], [-2, 0]];
    return sorted.map((c) => {
      const r = c.tier === 0 ? rad(c) + 5 : rad(c);
      const x0 = X(c.pos?.x ?? 5), y0 = Y(c.pos?.y ?? 5);
      let at = { x: x0, y: y0 };
      for (const [dx, dy] of steps) { const x = x0 + dx * (r + 6), y = y0 + dy * (r + 6); if (placed.every((p) => Math.hypot(p.x - x, p.y - y) >= p.r + r + 3)) { at = { x, y }; break; } }
      placed.push({ ...at, r });
      return { c, ...at, r: rad(c) };
    });
  }, [all]);   // eslint-disable-line react-hooks/exhaustive-deps
  const ov = d.competitors.slice().sort((a: Comp, b: Comp) => b.overlap.total - a.overlap.total).slice(0, 12);
  const Seg = ({ v, set, opts }: { v: string; set: (s: string) => void; opts: [string, string][] }) =>
    <span className="ct-seg">{opts.map(([k, l]) => <button key={k} type="button" aria-pressed={v === k} onClick={() => set(k)}>{tr(l)}</button>)}</span>;
  return (
    <section className="ct-view">
      <p className="sub">{tr("Where each firm sits on the two choices that matter most in our deals: how specialised it is in financial services, and whether it sells people by the month or takes responsibility for an outcome. Hover or focus a mark for the reason.")}</p>
      <div className="ct-filters"><span className="ct-label">{tr("Show")}</span>
        <Seg v={tier} set={setTier} opts={[["all", "All"], ["1", "Tier 1"], ["2", "Tier 2"], ["3", "Tier 3"]]} />
        <Seg v={origin} set={setOrigin} opts={[["all", "All origins"], ["PL", "Poland"], ["UA", "Ukraine"], ["EU", "Rest of Europe"], ["US", "US-headquartered"]]} />
        <label className="small"><input type="checkbox" checked={names} onChange={(e) => setNames(e.target.checked)} /> {tr("Name every firm shown")}</label></div>
      <div className="card">
        <h3 className="ct-h">{tr("Positioning map")}</h3>
        <div className="ct-keys"><span><i className="ct-dot o-PL" />{tr("Poland")}</span><span><i className="ct-dot o-UA" />{tr("Ukraine")}</span><span><i className="ct-dot o-EU" />{tr("Rest of Europe")}</span><span><i className="ct-dot o-US" />{tr("US-headquartered, delivers from Europe")}</span>
          <span><i className="ct-us" />The Codest</span><span>{tr("Mark size: headcount (under 250, 250 to 999, 1,000 to 4,999, 5,000+)")}</span>
          {d.competitors.some((c: Comp) => c.mover?.from) && <span><i className="ct-ghost" />{tr("Dashed ring: where it sat last quarter")}</span>}</div>
        <p className="xs muted ct-maphint">{tr("Swipe sideways to see the whole map, or open it as a table below.")}</p>
        <div className="ct-chart"><div className="inner">
          <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={tr("Positioning map of tracked competitors")}>
            {[0, 2.5, 5, 7.5, 10].map((i) => <g key={i}><line className="grid" x1={X(i)} x2={X(i)} y1={T} y2={T + ph} /><line className="grid" x1={L} x2={L + pw} y1={Y(i)} y2={Y(i)} /></g>)}
            <rect className="zone" x={X(6.5)} y={Y(10)} width={X(10) - X(6.5)} height={Y(5) - Y(10)} /><text className="zl" x={X(6.6)} y={Y(10) + 14}>{tr("Specialist")}</text><text className="zl" x={X(6.6)} y={Y(10) + 27}>{tr("and owns delivery")}</text>
            <text className="qc" x={X(0.15)} y={Y(10) + 14}>{tr("Generalists selling outcomes")}</text>
            <text className="qc" x={X(0.15)} y={Y(0) - 8}>{tr("Generalists selling people")}</text>
            <text className="qc" x={X(9.85)} y={Y(0) - 8} textAnchor="end">{tr("Specialists selling people")}</text>
            <line className="axis" x1={L} x2={L + pw} y1={T + ph} y2={T + ph} /><line className="axis" x1={L} x2={L} y1={T} y2={T + ph} />
            <text x={L} y={T + ph + 20}>{tr("Generalist")}</text><text x={L + pw} y={T + ph + 20} textAnchor="end">{tr("Financial-services specialist")}</text>
            <text x={L + pw / 2} y={T + ph + 44} textAnchor="middle" className="ql">{tr("Who they sell to →")}</text>
            <text transform={`translate(16 ${T + ph / 2}) rotate(-90)`} textAnchor="middle" className="ql">{tr("What they sell →")}</text>
            <text x={L - 8} y={T + ph} textAnchor="end">{tr("People")}</text><text x={L - 8} y={T + 10} textAnchor="end">{tr("Outcomes")}</text>
            {pts.filter(({ c }) => c.mover?.from && vis(c)).map(({ c, x, y, r }) => { const fx = X(c.mover.from.x), fy = Y(c.mover.from.y);
              return <g key={`tr-${c.key}`} className="trail"><title>{`${c.name}: ${moverText(c)}`}</title><line x1={fx} y1={fy} x2={x} y2={y} /><circle cx={fx} cy={fy} r={r} /></g>; })}
            {pts.map(({ c, x, y, r }) => { const f = vis(c) ? "" : " fade"; const fill = `var(--ct-${String(c.origin).toLowerCase()})`;
              return <g key={c.key} className={f}>
                {c.tier === 0 ? <><circle className="ring" cx={x} cy={y} r={r + 5} /><circle className="pt" cx={x} cy={y} r={r} fill="var(--pink)" /></>
                  : c.origin === "PL" ? <rect className="pt" x={x - r} y={y - r} width={2 * r} height={2 * r} fill={fill} />
                  : c.origin === "UA" ? <rect className="pt" x={x - r} y={y - r} width={2 * r} height={2 * r} fill={fill} transform={`rotate(45 ${x} ${y})`} />
                  : c.origin === "US" ? <polygon className="pt" points={`${x},${y - r * 1.25} ${x + r * 1.2},${y + r * 0.85} ${x - r * 1.2},${y + r * 0.85}`} fill={fill} />
                  : <circle className="pt" cx={x} cy={y} r={r} fill={fill} />}
                <circle className="hit" cx={x} cy={y} r={Math.max(13, r + 4)} tabIndex={0} role="img" aria-label={c.name} onMouseEnter={() => setTip({ c, x, y })} onFocus={() => setTip({ c, x, y })}
                  onMouseLeave={() => setTip(null)} onBlur={() => setTip(null)} onClick={() => c.tier !== 0 && nav(`/competitors/profile/${c.key}`)} onKeyDown={(e) => { if (e.key === "Enter" && c.tier !== 0) nav(`/competitors/profile/${c.key}`); }} />
              </g>; })}
            {pts.filter(({ c }) => ((c.tier === 1 || names || c.mover?.from) && vis(c)) || c.tier === 0).map(({ c, x, y, r }) => { const right = x > W - R - 150; const dx = (c.tier === 0 ? r + 9 : r + 5);
              return <text key={c.key} className={`nm${c.tier === 0 ? " us" : ""}${c.tier > 1 ? " minor" : ""}`} x={right ? x - dx : x + dx} y={y + 4} textAnchor={right ? "end" : "start"}>{c.name}</text>; })}
          </svg>
          {tip && <div className="ct-tip" style={{ left: `${(tip.x / W) * 100}%`, top: `${(tip.y / H) * 100}%` }}><b>{tip.c.name}</b>{tr(ORIGIN[tip.c.origin])} · {tr(TIER[tip.c.tier])}<br />
            {tr("Financial services {}/10 · Outcomes {}/10", tip.c.pos?.x, tip.c.pos?.y)}<br />{tip.c.headcount?.value || tr("Headcount not found")}<br /><span className="muted">{tip.c.pos?.why}</span></div>}
        </div></div>
        <details className="ct-tbl"><summary>{tr("Show as table")}</summary><div className="ct-scroll"><table className="ct-data"><thead><tr><th>{tr("Company")}</th><th>{tr("Origin")}</th><th>{tr("Tier")}</th><th>{tr("FS focus (0–10)")}</th><th>{tr("Outcome (0–10)")}</th><th>{tr("Headcount")}</th><th>{tr("Why placed here")}</th></tr></thead><tbody>
          {all.map((c) => <tr key={c.key} className={c.tier === 0 ? "us" : ""}><td>{c.tier === 0 ? c.name : <ProfileLink c={c} />}</td><td>{tr(ORIGIN[c.origin])}</td><td>{c.tier === 0 ? tr("Us") : c.tier}</td><td className="num">{c.pos?.x}</td><td className="num">{c.pos?.y}</td><td>{c.headcount?.value}</td><td className="small">{c.pos?.why}</td></tr>)}
        </tbody></table></div></details>
      </div>
      <div className="ct-g2">
        <div className="card"><h3 className="ct-h">{tr("Who overlaps with us most")}</h3>
          <p className="xs muted">{tr("Score out of 100: same buyers (30), same way of selling (30), same markets (20), similar size (20). It says who is likely to meet us in a deal, not who is better.")}</p>
          <div className="ct-keys"><span><i className="ct-dot k1" />{tr("Same buyers")}</span><span><i className="ct-dot k2" />{tr("Same way of selling")}</span><span><i className="ct-dot k3" />{tr("Same markets")}</span><span><i className="ct-dot k4" />{tr("Similar size")}</span></div>
          {ov.map((c: Comp) => { const o = c.overlap; return <div key={c.key} className="ct-ovr"><ProfileLink c={c}><Dot c={c} /> {c.name}</ProfileLink>
            <span className="bar" role="img" aria-label={tr("Same buyers {} of 30, same way of selling {} of 30, same markets {} of 20, similar size {} of 20", o.buyers, o.selling, o.markets, o.size)}>
              <i className="k1" style={{ width: `${o.buyers}%` }} /><i className="k2" style={{ width: `${o.selling}%` }} /><i className="k3" style={{ width: `${o.markets}%` }} /><i className="k4" style={{ width: `${o.size}%` }} /></span>
            <b className="num">{o.total}</b></div>; })}
        </div>
        <div className="card"><h3 className="ct-h">{tr("Reading the map")}</h3><div className="ct-notes">{d.landscapeNotes.map((t: string, i: number) => { const cut = t.indexOf(". "); const head = cut > 0 ? t.slice(0, cut + 1) : t, rest = cut > 0 ? t.slice(cut + 2) : "";
          return <div key={i} className="ct-note-i"><span className="n">{i + 1}</span><p className="small m-0"><b>{head}</b> {rest}</p></div>; })}</div></div>
      </div>
      <div className="card"><h3 className="ct-h">{tr("What the buyer can do instead of hiring any of us")}</h3>
        <div className="ct-g4">{d.alternatives.map((a: any) => <div key={a.name} className="ct-alt"><b>{a.name}</b><p className="small">{a.evidence}</p><Src f={{ source: a.source }} asOf={asOf} /></div>)}</div>
      </div>
    </section>
  );
}

/* ------------------------------------------------------------------ Compare */
function Compare({ d, byKey, asOf }: Ctx) {
  const [pick, setPick] = useState<string[]>(d.defaultCompare || []);
  const closest = d.competitors.slice().sort((a: Comp, b: Comp) => b.overlap.total - a.overlap.total)[0];
  const [rival, setRival] = useState<string>(closest?.key || "");
  const [same, setSame] = useState(false); const [full, setFull] = useState(false);
  const cols: Comp[] = [d.us, ...pick.map((k) => byKey[k]).filter(Boolean)];
  const cell = (f: Fact) => <div className="ct-cell"><span className="v"><Val f={f} /></span><Src f={f} asOf={asOf} /></div>;
  const list = (a?: string[]) => (a && a.length ? <span className="small">{a.join(", ")}</span> : <span className="muted">{tr("Not found")}</span>);
  // [label, render, raw value for "same in every column"]
  const rows: [string, (c: Comp) => ReactNode, ((c: Comp) => string)?][] = [
    ["Origin and HQ", (c) => <><Dot c={c} /> {c.hq}</>], ["Founded", (c) => c.founded, (c) => String(c.founded ?? "")], ["Ownership", (c) => cell(c.ownership)], ["Headcount", (c) => cell(c.headcount)],
    ["Revenue", (c) => cell(c.revenue)], ["Homepage headline", (c) => <div className="ct-cell"><span className="q">{c.hero?.value ? `“${c.hero.value}”` : tr("Not found")}</span><Src f={c.hero} asOf={asOf} /></div>],
    ["In one line", (c) => <span className="small">{c.oneLiner}</span>], ["Archetype", (c) => c.archetype, (c) => String(c.archetype ?? "")],
    ["What they sell", (c) => <span className="small">{(c.offers || []).map((o: string) => tr(OFFERS[o])).join("; ") || tr("Not found")}</span>, (c) => (c.offers || []).slice().sort().join(",")],
    ["Engagement models", (c) => list(c.models), (c) => (c.models || []).slice().sort().join(",")],
    ["AI in the offer", (c) => <div className="ct-cell"><Meter n={c.ai?.score ?? 0} /><span className="small">{c.ai?.value}</span><Src f={c.ai} asOf={asOf} /></div>],
    ["Financial services", (c) => <div className="ct-cell"><Meter n={c.fs?.score ?? 0} /><span className="small">{c.fs?.note}</span><Src f={c.fs} asOf={asOf} /></div>],
    ["Markets", (c) => <Markets c={c} />, (c) => (c.markets || []).slice().sort().join(",")],
    ["Clutch", (c) => (c.clutch ? <div className="ct-cell"><span className="v">{tr("{} from {} reviews", c.clutch.rating ?? "–", c.clutch.reviews ?? "–")}</span><span className="xs muted">{c.clutch.rate}{c.clutch.min ? ` · min ${c.clutch.min}` : ""}{c.clutch.latest ? ` · ${tr("last review")} ${fmtD(c.clutch.latest)}` : ""}</span><Src f={c.clutch} asOf={asOf} /></div> : <span className="muted">{tr("Not found")}</span>)],
    ["Certifications and partners", (c) => list(c.certs), (c) => (c.certs || []).join(",")], ["Named clients", (c) => list(c.clients)],
    ["Open roles on justjoin.it", (c) => (c.jobs ? cell(c.jobs) : <span className="muted">{tr("Not counted")}</span>)],
    ["Where we meet them", (c) => (c.tier === 0 ? "–" : <span className="small">{tr("{} accounts · {} public awards", c.presence.accounts, c.presence.awards)}</span>)],
    ["Latest moves", (c) => (c.moves.length ? c.moves.slice(0, 3).map((m: Move) => <div key={m.id} className="small"><span className="ct-age">{fmtD(m.date)}</span> {m.headline}</div>) : <span className="muted">{tr("None recorded")}</span>)],
  ];
  const isSame = (r: (typeof rows)[number]) => !!r[2] && cols.length > 1 && cols.every((c) => r[2]!(c) === r[2]!(cols[0]));
  const shown = rows.filter((r) => same || !isSame(r));
  const hidden = rows.length - shown.length;
  const groups: Record<string, string> = { "Origin and HQ": "Scale", "Homepage headline": "Positioning", "What they sell": "Offer", "Financial services": "Focus", Clutch: "Proof and price", "Open roles on justjoin.it": "Momentum" };
  // headline numbers: one row per measure, a bar per firm scaled to the best value in the row
  const num = (v: any) => (v == null || v === "" || isNaN(Number(v)) ? null : Number(v));
  const metrics: [string, (c: Comp) => number | null, (v: number) => string, number?][] = [
    ["Overlap with us", (c) => (c.tier === 0 ? null : num(c.overlap?.total)), (v) => String(v), 100],
    ["Headcount", (c) => num(c.headcount?.n), (v) => v.toLocaleString()],
    ["Clutch rating", (c) => num(c.clutch?.rating), (v) => v.toFixed(1), 5],
    ["Clutch reviews", (c) => num(c.clutch?.reviews), (v) => String(v)],
    ["Financial-services focus", (c) => num(c.fs?.score), (v) => `${v}/3`, 3],
    ["AI in the offer", (c) => num(c.ai?.score), (v) => `${v}/3`, 3],
    ["Our four markets covered", (c) => num(c.score?.markets), (v) => `${v}/4`, 4],
    ["Bank-ready certificates", (c) => num(c.score?.regulatory), (v) => `${v}/5`, 5],
    ["Hourly rate from (Clutch)", (c) => num(c.score?.rate), (v) => `$${v}`],
    ["Minimum project (Clutch)", (c) => num(c.score?.minimum), (v) => `$${v.toLocaleString()}`],
    ["Open roles", (c) => num(c.jobs?.n), (v) => String(v)],
  ];
  return (
    <section className="ct-view">
      <p className="sub">{tr("Three ways to compare: one rival head to head, every direct competitor on one grid, and the full evidence field by field with its sources.")}</p>
      <div className="card"><h3 className="ct-h">{tr("Head to head")}</h3><Duel d={d} rivalKey={rival} setRival={setRival} /></div>
      <div className="card"><h3 className="ct-h">{tr("Scorecard: us and tier 1")}</h3><ScoreGrid d={d} extra={pick} /></div>
      <h3 className="ct-h">{tr("Field by field, with sources")}</h3>
      <p className="small muted m-0">{tr("Pick up to four firms you meet in a deal. Each value shows where it came from and how old it is.")}</p>
      <div className="card"><div className="ct-label">{tr("Compare with ({} of 4)", pick.length)}</div><div className="ct-picker">
        {d.competitors.slice().sort((a: Comp, b: Comp) => a.tier - b.tier || a.name.localeCompare(b.name)).map((c: Comp) => { const on = pick.includes(c.key);
          return <button key={c.key} type="button" aria-pressed={on} disabled={!on && pick.length >= 4} onClick={() => setPick(on ? pick.filter((k) => k !== c.key) : [...pick, c.key])}><Dot c={c} />{c.name}</button>; })}
      </div></div>
      <div className="card"><h3 className="ct-h">{tr("Headline numbers")}</h3>
        <p className="xs muted">{tr("Each bar is scaled to the highest value in its row. Hover a bar for the exact value; an empty cell means the fact was not found.")}</p>
        <div className="ct-scroll"><div className="ct-nums" style={{ gridTemplateColumns: `minmax(150px, 1.1fr) repeat(${cols.length}, minmax(110px, 1fr))` }}>
          <span />{cols.map((c) => <span key={c.key} className={`hd${c.tier === 0 ? " us" : ""}`}>{c.name}</span>)}
          {metrics.map(([label, get, fmt, cap]) => { const vals = cols.map(get); const max = cap ?? Math.max(1, ...vals.map((v) => v ?? 0));
            return <FragmentCells key={label}><span className="lb">{tr(label)}</span>{cols.map((c, i) => { const v = vals[i];
              return <span key={c.key} className={`cl${c.tier === 0 ? " us" : ""}`} title={v == null ? tr("Not found") : `${c.name}: ${fmt(v)}`}>
                {v == null ? <span className="muted xs">–</span> : <><span className="tr"><i style={{ width: `${Math.max(2, (v / max) * 100)}%` }} /></span><b>{fmt(v)}</b></>}</span>; })}</FragmentCells>; })}
        </div></div>
      </div>
      <div className="ct-row ct-cmpctl">
        <label className="small"><input type="checkbox" checked={same} onChange={(e) => setSame(e.target.checked)} /> {tr("Show rows that are the same for everyone")}{!same && hidden > 0 ? ` (${tr("{} hidden", hidden)})` : ""}</label>
        <label className="small"><input type="checkbox" checked={full} onChange={(e) => setFull(e.target.checked)} /> {tr("Full descriptions")}</label>
      </div>
      <div className="card flush"><div className="ct-scroll"><table className={`ct-cmp${full ? "" : " clamp"}`}><thead><tr><th className="rowh" />{cols.map((c) => <th key={c.key} className={c.tier === 0 ? "us" : ""}>{c.name}<div className="xs muted">{tr(TIER[c.tier])}</div></th>)}</tr></thead><tbody>
        {shown.map(([label, fn]) => <FragmentRows key={label} group={groups[label]} n={cols.length + 1}><tr><th className="rowh">{tr(label)}</th>{cols.map((c) => <td key={c.key} className={c.tier === 0 ? "us" : ""}>{fn(c)}</td>)}</tr></FragmentRows>)}
      </tbody></table></div></div>
    </section>
  );
}
const FragmentCells = ({ children }: { children: ReactNode }) => <>{children}</>;
const FragmentRows = ({ group, n, children }: { group?: string; n: number; children: ReactNode }) => <>{group && <tr className="grp"><th colSpan={n}>{tr(group)}</th></tr>}{children}</>;

const SOURCE_LABEL: Record<string, string> = { "collector:news": "Exa news", "collector:gdelt": "GDELT news", "collector:awards": "Public tenders won",
  "collector:homepage": "Homepage headlines", "collector:sitemap": "New pages on their sites", "collector:feed": "Their blogs and news", "collector:clutch": "Clutch",
  "collector:careers": "Job ads", "collector:jobs": "justjoin.it", "collector:krs": "Polish register", "collector:companies_house": "Companies House",
  "collector:aws": "AWS partner finder", "collector:partners": "Vendor partner pages" };
const srcLabel = (s: string) => tr(SOURCE_LABEL[s] || s);

/* ------------------------------------------------------------------ how one firm is tracked */
const CHECKS: [string, string, (c: Comp) => boolean][] = [
  ["homepage", "Homepage headline", (c) => !!c.url], ["sitemap", "New pages on their site", (c) => !!c.url], ["feed", "Their blog and news feed", (c) => !!c.url],
  ["gdelt", "News coverage (GDELT)", (c) => c.tier !== 3], ["news", "News search (Exa)", (c) => c.tier !== 3], ["clutch", "Clutch rating and reviews", (c) => !!c.track?.clutchUid],
  ["careers", "Their job system and NoFluffJobs", (c) => !!(c.track?.ats?.slug || c.track?.nfj)], ["krs", "Polish register (KRS)", (c) => !!c.track?.krs?.length],
  ["ch", "UK Companies House", (c) => !!c.track?.ukCompany], ["aws", "AWS partner finder", (c) => !!c.url],
  ["cases", "Case studies read", (c) => !!c.url],
];
/* ------------------------------------------------------------------ certificates: what a bank's risk review will ask for, checked in the register */
function Certificates({ c, d, reload }: { c: Comp; d: any; reload: () => void }) {
  const reg = Object.entries(d.regulatoryLabels || {}) as [string, string][];
  const [edit, setEdit] = useState<string | null>(null); const [busy, setBusy] = useState(false); const [msg, setMsg] = useState("");
  const [f, setF] = useState({ status: "valid", cert_no: "", cert_body: "", expires_on: "", note: "" });
  const open = (k: string) => { setEdit(edit === k ? null : k); setMsg(""); const x = c.certCheck?.[k];
    setF({ status: x?.status === "expired" ? "valid" : x?.status || "valid", cert_no: x?.certNo || "", cert_body: x?.body || "", expires_on: x?.expires || "", note: x?.note || "" }); };
  const save = (k: string) => { setBusy(true); setMsg("");
    put(`/api/competitors/${c.key}/certificates/${k}`, { ...f, cert_no: f.cert_no || null, cert_body: f.cert_body || null, expires_on: f.expires_on || null, note: f.note || null })
      .then(() => { setEdit(null); reload(); }).catch((e) => setMsg(String(e?.message || e))).finally(() => setBusy(false)); };
  return <div className="card"><h3 className="ct-h">{tr("Certificates a bank will ask for")}</h3>
    <p className="xs muted">{tr("What their pages claim is a start. Before quoting it to a buyer, check the public register and record what it shows: a register result replaces the claim everywhere on this page.")}</p>
    <div className="ct-certs">{reg.map(([k, l]) => { const x = c.certCheck?.[k], link = d.certRegisters?.[k];
      return <div key={k} className="ct-cert">
        <CertTick c={c} k={k} label={l} /><b className="small">{tr(l)}</b>
        <span className="xs muted">{x ? (x.status === "not_found" ? tr("Not in the register · checked {} by {}", x.checkedOn, x.by)
          : tr("{} · {} · {} · checked {} by {}", x.status === "expired" ? tr("Expired") : tr("Valid"), x.certNo || "–", x.body || "–", x.checkedOn, x.by) + (x.expires ? ` · ${tr("expires {}", x.expires)}` : ""))
          : link ? tr("Not checked in the register yet") : tr("No public register: ask the firm for the report")}</span>
        <span className="ct-row">{link && <a className="small" href={link.replace("{q}", encodeURIComponent(c.name))} target="_blank" rel="noopener noreferrer">{tr("Search the register")}</a>}
          {d.can?.manage && <button type="button" className="ct-addbtn" aria-expanded={edit === k} onClick={() => open(k)}>{edit === k ? tr("Cancel") : tr("Record a check")}</button>}</span>
        {edit === k && <div className="ct-row ct-cert-f">
          <select aria-label={tr("What the register shows")} value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>
            <option value="valid">{tr("Valid certificate")}</option><option value="not_found">{tr("Not in the register")}</option><option value="expired">{tr("Expired")}</option></select>
          {f.status !== "not_found" && <><input aria-label={tr("Certificate number")} placeholder={tr("Certificate number")} value={f.cert_no} maxLength={80} onChange={(e) => setF({ ...f, cert_no: e.target.value })} />
            <input aria-label={tr("Issued by")} placeholder={tr("Issued by")} value={f.cert_body} maxLength={120} onChange={(e) => setF({ ...f, cert_body: e.target.value })} />
            <label className="xs">{tr("Expires")} <input type="date" value={f.expires_on} onChange={(e) => setF({ ...f, expires_on: e.target.value })} /></label></>}
          <input aria-label={tr("Note")} placeholder={tr("Note, e.g. the scope or the legal entity")} value={f.note} maxLength={300} onChange={(e) => setF({ ...f, note: e.target.value })} />
          <button type="button" disabled={busy || (f.status === "valid" && !(f.cert_no && f.cert_body))} onClick={() => save(k)}>{tr("Save")}</button>
          {msg && <span className="small err">{msg}</span>}</div>}
      </div>; })}</div>
    <CertKey />
  </div>;
}

function Tracking({ c }: { c: Comp }) {
  return <details className="card ct-track"><summary><h3 className="ct-h">{tr("How we track this firm")}</h3></summary>
    <p className="xs muted">{tr("Checks run on their own schedule (weekly or monthly). Anything they find waits on the Review tab until someone confirms it.")}</p>
    <ul className="ct-checks">{CHECKS.map(([k, label, set]) => { const w = c.watch?.[k]; const on = set(c);
      const state = !on ? "off" : !w?.at ? "wait" : w.error ? "err" : "ok";
      return <li key={k} className={state}><i /><b>{tr(label)}</b><span className="xs muted">{state === "off" ? tr("Not set up for this firm") : state === "wait" ? tr("Not run yet")
        : state === "err" ? tr("Last try {} failed: {}", fmtD(w.at.slice(0, 10)), w.error) : tr("Last checked {}", fmtD(w.at.slice(0, 10)))}</span></li>; })}</ul>
    <p className="xs muted">{tr("Also checked for every firm at once: public tenders they win in the EU, Poland and the UK; vendor partner pages; open roles on justjoin.it.")}</p>
  </details>;
}

/* ------------------------------------------------------------------ Profiles */
function Profiles({ d, byKey, reload, asOf, selected, fresh, refreshFresh }: Ctx & { selected?: string }) {
  const nav = useNavigate();
  const [q, setQ] = useState(""); const [tier, setTier] = useState("all");
  const c = (selected && byKey[selected]) || d.competitors.slice().sort((a: Comp, b: Comp) => b.overlap.total - a.overlap.total)[0];
  const list = d.competitors.filter((x: Comp) => (tier === "all" || String(x.tier) === tier) && (!q || x.name.toLowerCase().includes(q.toLowerCase())))
    .sort((a: Comp, b: Comp) => a.tier - b.tier || a.name.localeCompare(b.name));
  return (
    <section className="ct-view">
      <div className="ct-prof">
        <div className="ct-stack">
          <div className="ct-filters"><input type="search" aria-label={tr("Find a company")} placeholder={tr("Find a company")} value={q} onChange={(e) => setQ(e.target.value)} />
            <span className="ct-seg">{["all", "1", "2", "3"].map((t) => <button key={t} type="button" aria-pressed={tier === t} onClick={() => setTier(t)}>{t === "all" ? tr("All") : "T" + t}</button>)}</span></div>
          <div className="ct-plist">{[d.us, ...list].map((x: Comp) => <button key={x.key} type="button" aria-current={x.key === c.key} onClick={() => nav(`/competitors/profile/${x.key}`)}>
            <Dot c={x} /><span className="pn">{x.name}</span><span className="xs muted">{x.tier === 0 ? tr("Us") : "T" + x.tier}</span><span className="pm">{x.archetype}</span></button>)}</div>
          {d.can?.manage && <AddFirm reload={reload} />}
        </div>
        <Profile key={c.key} c={c} d={d} asOf={asOf} reload={reload} fresh={fresh ?? null} refreshFresh={refreshFresh ?? (() => undefined)} />
      </div>
    </section>
  );
}

function Profile({ c, d, asOf, reload, fresh, refreshFresh }: { c: Comp; d: any; asOf: string; reload: () => void; fresh: Fresh | null; refreshFresh: () => void }) {
  const [pres, setPres] = useState<any>(null);
  useEffect(() => { if (c.tier !== 0) api(`/api/competitors/${c.key}/presence`).then(setPres).catch(() => setPres({ error: true })); }, [c.key, c.tier]);
  const fact = (label: string, f: Fact) => <div className="ct-fact"><span className="ct-label">{tr(label)}</span><span className="fv"><Val f={f} /></span><Src f={f} asOf={asOf} /></div>;
  const ul = (a?: string[]) => (a && a.length ? <ul className="ct-ul small">{a.map((x, i) => <li key={i}>{x}</li>)}</ul> : <p className="small muted">{tr("Not enough evidence yet.")}</p>);
  const hasCard = c.tier === 1 || [c.strengths, c.weaknesses, c.howWeWin, c.questions].some((a) => a && a.length);
  const h = c.h2h;
  return (
    <div className="ct-stack">
      <div className="card">
        <div className="ct-phead"><div>
          <div className="ct-row">{c.tier === 0 ? <span className="ct-chip">{tr("Us")}</span> : <TierChip c={c} />}<span className="ct-chip dim"><Dot c={c} /> {tr(ORIGIN[c.origin])}</span>{c.archetype && <span className="ct-chip dim">{c.archetype}</span>}<MoverChip c={c} /></div>
          <h2>{c.name}</h2>
          <p className="small"><a href={c.url} target="_blank" rel="noopener noreferrer">{host(c.url)}</a> · {c.hq}{c.founded ? ` · ${tr("founded")} ${c.founded}` : ""}</p>
        </div>{c.overlap && <div className="ct-score"><span className="ct-label">{tr("Overlap with us")}</span><b>{c.overlap.total}</b><span className="xs muted">{tr("out of 100")}</span>{c.history && <Spark h={c.history} />}</div>}</div>
        {c.tier !== 0 && <FreshBadge c={c} f={fresh} refresh={refreshFresh} />}
        {c.overlap && <Overlap o={c.overlap} big />}
        <p className="ct-one">{c.oneLiner}</p>
        {c.relevance && <p className="small muted">{c.relevance}</p>}
        {c.tierWhy && <details className="ct-det"><summary>{tr("Why this tier")}</summary><p className="small">{c.tierWhy}</p></details>}
        {c.edited_by && <p className="xs muted">{tr("Last changed by {}", c.edited_by)}</p>}
        {c.hero?.value && <div className="mt-2"><div className="ct-label">{tr("Homepage headline, word for word")}</div><blockquote className="ct-hero">“{c.hero.value}”</blockquote><Src f={c.hero} asOf={asOf} /></div>}
      </div>
      <div className="ct-facts">{fact("Ownership", c.ownership)}{fact("Headcount", c.headcount)}{fact("Revenue", c.revenue)}
        {fact("Clutch", c.clutch ? { value: `${c.clutch.rating ?? "–"} · ${tr("{} reviews", c.clutch.reviews ?? "–")}${c.reviewsGained ? ` (${tr("{}{} since {}", c.reviewsGained.n >= 0 ? "+" : "", c.reviewsGained.n, c.reviewsGained.since)})` : ""} · ${c.clutch.rate || ""}`, source: c.clutch.source, asOf: c.clutch.asOf, grade: c.clutch.grade } : null)}
        {fact("Open roles on justjoin.it", c.jobs || { value: tr("Not counted") })}
        {c.roleMix && fact("Roles on their own job system", c.roleMix)}{c.aws && fact("AWS partner", c.aws)}</div>
      {c.tier !== 0 && <Tracking c={c} />}
      {c.tier !== 0 && <Certificates c={c} d={d} reload={reload} />}
      {d.can?.manage && c.tier !== 0 && <EditFacts c={c} reload={reload} />}
      {c.tier !== 0 && hasCard && <div className="card"><h3 className="ct-h">{tr("Battlecard")}</h3>
        {c.quickDismiss && <div className="ct-kill"><div className="ct-label">{tr("If the buyer mentions them, say")}</div><p>{c.quickDismiss}</p></div>}
        <div className="ct-bc4">
          <div className="q pick"><div className="ct-label">{tr("Why buyers pick them")}</div>{ul(c.strengths)}</div><div className="q weak"><div className="ct-label">{tr("Where they are weaker")}</div>{ul(c.weaknesses)}</div>
          <div className="q win"><div className="ct-label">{tr("How we compete")}</div>{ul(c.howWeWin)}</div><div className="q ask"><div className="ct-label">{tr("Questions to ask the buyer")}</div>{ul(c.questions)}</div>
        </div>
        <div className="ct-label mt-2">{tr("Track record against them")}</div>
        <p className="small">{!h ? tr("No Pipedrive deal names them yet. Record it on the Head-to-head tab.") : h.win_rate == null
          ? tr("Met in {} deals: {} won, {} lost. A win rate shows after {} decided deals.", h.met, h.won, h.lost, d.headToHead.min_decided)
          : tr("Met in {} deals: {} won, {} lost, win rate {}%.", h.met, h.won, h.lost, Math.round(h.win_rate * 100))}</p>
        <p className="ct-note">{tr("Internal draft for sellers. Before any of this reaches a prospect, check it against the brand claims register: only cleared claims, no client names, no unapproved numbers.")}</p>
      </div>}
      <div className="ct-g2">
        <div className="card"><h3 className="ct-h">{tr("Offer")}</h3>
          <div className="ct-label">{tr("Services")}</div><Chips a={c.services} />
          <div className="ct-label">{tr("Engagement models")}</div><Chips a={c.models} />
          {c.entryOffer && <><div className="ct-label">{tr("First step they sell")}</div><p className="small">{c.entryOffer}</p></>}
          <div className="ct-label">{tr("AI")} <Meter n={c.ai?.score ?? 0} /></div><p className="small">{c.ai?.value || tr("Not found")}</p><Src f={c.ai} asOf={asOf} /></div>
        <div className="card"><h3 className="ct-h">{tr("Focus")}</h3>
          <div className="ct-label">{tr("Financial services")} <Meter n={c.fs?.score ?? 0} /></div><p className="small">{c.fs?.note || tr("Not found")}</p><Src f={c.fs} asOf={asOf} />
          <div className="ct-label mt-2">{tr("Markets")}</div><Markets c={c} />{c.offices && <p className="small">{c.offices}</p>}
          <div className="ct-label">{tr("Named clients")}</div><Chips a={c.clients} />
          <div className="ct-label">{tr("Certifications and partners")}</div><Chips a={c.certs} /></div>
      </div>
      {c.tier !== 0 && <WhatTheyBuild c={c} />}
      {c.tier !== 0 && <div className="card"><h3 className="ct-h">{tr("Where we meet them")}</h3>
        {!pres ? <Skeleton rows={2} /> : pres.error ? <p className="small muted">{tr("Could not load this list.")}</p> : <>
          <p className="xs muted">{tr("Accounts you can see where account research names them as a supplier, and public IT contracts they won (TED award notices).")}</p>
          {pres.accounts.length === 0 && pres.awards.length === 0 && <p className="small muted">{tr("Not seen at any of your accounts or in public contract awards yet. This fills in as account research runs.")}</p>}
          {pres.accounts.length > 0 && <table className="ct-data"><thead><tr><th>{tr("Account")}</th><th>{tr("Relationship")}</th><th>{tr("Evidence")}</th></tr></thead><tbody>
            {pres.accounts.map((a: any) => <tr key={a.organization_id}><td><Link to={`/accounts/${a.organization_id}`}>{a.name}</Link></td><td className="small">{a.relationship}{a.role ? ` · ${a.role}` : ""}</td>
              <td className="small">{a.quote ? <q>{a.quote}</q> : null} {a.source && <a href={a.source} target="_blank" rel="noopener noreferrer">{host(a.source)}</a>} {a.date && <span className="ct-age">{fmtD(a.date)}</span>}</td></tr>)}</tbody></table>}
          {pres.awards.length > 0 && <table className="ct-data mt-2"><thead><tr><th>{tr("Public award")}</th><th>{tr("Awarded")}</th><th>{tr("Expected end")}</th></tr></thead><tbody>
            {pres.awards.slice(0, 20).map((a: any) => <tr key={a.notice_id}><td className="small">{a.url ? <a href={a.url} target="_blank" rel="noopener noreferrer">{a.buyer}</a> : a.buyer} ({a.country})</td><td className="small">{fmtD(a.awarded_on)}</td>
              <td className="small">{fmtD(a.expected_end)}{a.end_basis === "assumed" ? ` (${tr("estimate")})` : ""}</td></tr>)}</tbody></table>}
        </>}
      </div>}
      <div className="card"><h3 className="ct-h">{tr("Moves")}</h3>
        {c.moves.length ? c.moves.map((m: Move) => <MoveRow key={m.id} m={m} asOf={asOf} types={d.moveTypes} />) : <p className="small muted">{tr("No dated moves found in the last 18 months.")}</p>}
        {c.tier !== 0 && <SuggestMove c={c} d={d} reload={reload} />}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ What they build (ri/competitor_cases.py) */
const ENGAGE: Record<string, string> = { team_extension: "Team extension", dedicated_team: "Dedicated team", fixed_scope: "Fixed-scope project", consulting: "Consulting" };
const Counts = ({ a, fmt }: { a?: { name: string; n: number }[]; fmt?: (s: string) => string }) => (a && a.length
  ? <span className="ct-chips">{a.map((x) => <span key={x.name} className="ct-chip">{fmt ? fmt(x.name) : x.name}<span className="ct-n">{x.n}</span></span>)}</span>
  : <p className="small muted">{tr("None named on their pages")}</p>);

function WhatTheyBuild({ c }: { c: Comp }) {
  const s = c.cases;
  const [open, setOpen] = useState(false);
  const [list, setList] = useState<any>(null);
  useEffect(() => { if (open && !list) api(`/api/competitors/${c.key}/cases`).then(setList).catch(() => setList({ error: true })); }, [open, c.key]);   // eslint-disable-line react-hooks/exhaustive-deps
  return <div className="card ct-build"><h3 className="ct-h">{tr("What they build, for whom, in which stack")}</h3>
    {!s ? <p className="small muted">{tr("No case study read yet. Their case-study pages are read by AI weekly (tier 1) to monthly (tier 3); press Check now to read them today.")}</p> : <>
      <p className="xs muted">{tr("From {} case studies on their own site ({} name the client, {} in financial services), read by AI; last read {}. Every item links to its page; names and technologies not on the page are dropped.", s.n, s.named, s.finance, since(s.lastRead))}</p>
      <div className="ct-g2">
        <div><div className="ct-label">{tr("Programming languages")}</div><Counts a={s.languages} />
          <div className="ct-label">{tr("Technologies and platforms")}</div><Counts a={s.technologies} /></div>
        <div><div className="ct-label">{tr("Client industries")}</div><Counts a={s.industries} />
          <div className="ct-label">{tr("Client countries")}</div><Counts a={s.countries} />
          {s.engagements?.length > 0 && <><div className="ct-label">{tr("How they engage")}</div><Counts a={s.engagements} fmt={(e) => tr(ENGAGE[e] || e)} /></>}</div>
      </div>
      {s.clients?.length > 0 && <><div className="ct-label">{tr("Named clients")}{s.ourAccounts ? ` · ${tr("our accounts: {}", s.ourAccounts)}` : ""}</div>
        <span className="ct-chips">{s.clients.map((x: any) => <span key={x.url} className={`ct-chip${x.account ? " ours" : ""}`}>
          {x.account ? <Link to={`/accounts/${x.account.id}`} title={tr("One of our accounts: it already buys outsourced engineering")}>{x.name}</Link> : <a href={x.url} target="_blank" rel="noopener noreferrer">{x.name}</a>}
          {x.finance && <span className="ct-n">FS</span>}</span>)}</span></>}
      <details className="ct-det" onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}><summary>{tr("Every case study")}</summary>
        {!list ? <Skeleton rows={2} /> : list.error ? <p className="small muted">{tr("Could not load this list.")}</p> :
          <div className="ct-cases">{list.cases.map((x: any) => <div key={x.id} className="ct-case">
            <div className="ct-row"><b>{x.client || x.described || tr("Client not named")}</b>
              {x.industry && <span className="ct-chip dim">{x.industry}</span>}{x.country && <span className="ct-chip dim">{x.country}</span>}{x.year && <span className="ct-chip dim">{x.year}</span>}
              {x.ongoing && <span className="ct-chip" title={tr("The page says the work still continues: a second-supplier play, not a displacement")}>{tr("Ongoing")}</span>}
              {x.account && <Link className="ct-chip ours" to={`/accounts/${x.account.id}`}>{tr("Our account")}</Link>}
              <span className={`ct-conf ${x.confidence}`} title={tr("Score {} of 10: client named +3, page dated +2, team size, duration and what was built +1 each, a quote found on the page +1; over two years old caps it at 4.", x.score ?? 0)}>
                {tr(x.confidence === "high" ? "High confidence" : x.confidence === "medium" ? "Medium confidence" : "Low confidence")}</span></div>
            {x.built && <p className="small">{x.built}</p>}
            {(x.languages.length > 0 || x.technologies.length > 0) && <p className="xs">{[...x.languages, ...x.technologies].join(" · ")}</p>}
            {(x.teamSize || x.months || x.engagement !== "unknown") && <p className="xs muted">{[x.engagement !== "unknown" ? tr(ENGAGE[x.engagement] || x.engagement) : "", x.teamSize ? tr("{} people", x.teamSize) : "", x.months ? tr("{} months", x.months) : ""].filter(Boolean).join(" · ")}</p>}
            {x.outcomes.length > 0 && <ul className="ct-ul xs">{x.outcomes.map((o: string, i: number) => <li key={i}>{o}</li>)}</ul>}
            <span className="ct-src"><Grade g="official" /><a href={x.url} target="_blank" rel="noopener noreferrer">{host(x.url)}</a>{x.published && <span className="ct-age">{tr("published {}", fmtD(x.published))}</span>}<span className="ct-age">{tr("read {}", since(x.readAt))}</span></span>
          </div>)}
          {list.left > 0 && <p className="xs muted">{tr("{} more case-study pages on their site are read over the next days.", list.left)}</p>}</div>}
      </details>
    </>}
  </div>;
}

function Form({ title, children, onSubmit, busy, msg }: { title: string; children: ReactNode; onSubmit: () => void; busy: boolean; msg: string }) {
  return <details className="ct-form"><summary>{tr(title)}</summary>
    <form onSubmit={(e) => { e.preventDefault(); onSubmit(); }}>{children}<div className="ct-row"><button type="submit" disabled={busy}>{tr("Save")}</button>{msg && <span className="small" role="status">{msg}</span>}</div></form>
  </details>;
}
const errText = (e: any) => String(e?.message || e);

function SuggestMove({ c, d, reload }: { c: Comp; d: any; reload: () => void }) {
  const [f, setF] = useState<any>({ date: "", type: "offer", headline: "", source: "", grade: "official", impact: 2, sowhat: "", confirm: false });
  const [busy, setBusy] = useState(false); const [msg, setMsg] = useState("");
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const save = () => { setBusy(true); setMsg(""); post(`/api/competitors/${c.key}/moves`, { ...f, impact: Number(f.impact), sowhat: f.sowhat || null })
    .then((r: any) => { setMsg(r.status === "confirmed" ? tr("Saved and shown.") : tr("Saved. It shows once a reviewer confirms it.")); reload(); }).catch((e) => setMsg(errText(e))).finally(() => setBusy(false)); };
  return <Form title={d.can?.manage ? "Add a move" : "Suggest a move"} onSubmit={save} busy={busy} msg={msg}>
    <div className="ct-fgrid">
      <label>{tr("Date (YYYY, YYYY-MM or YYYY-MM-DD)")}<input required pattern="\d{4}(-\d{2}(-\d{2})?)?" value={f.date} onChange={set("date")} /></label>
      <label>{tr("Type")}<select value={f.type} onChange={set("type")}>{Object.entries(d.moveTypes).map(([k, v]: any) => <option key={k} value={k}>{tr(v.label)}</option>)}</select></label>
      <label className="wide">{tr("What happened")}<input required minLength={5} maxLength={300} value={f.headline} onChange={set("headline")} /></label>
      <label className="wide">{tr("Source link")}<input required type="url" pattern="https://.*" value={f.source} onChange={set("source")} /></label>
      <label>{tr("Grade")}<select value={f.grade} onChange={set("grade")}>{Object.keys(GRADE).map((g) => <option key={g} value={g}>{tr(GRADE[g])}</option>)}</select></label>
      <label>{tr("Impact on us")}<select value={f.impact} onChange={set("impact")}><option value={3}>{tr("High")}</option><option value={2}>{tr("Medium")}</option><option value={1}>{tr("Low")}</option></select></label>
      <label className="wide">{tr("So what for us (needed for medium and high)")}<input maxLength={1000} value={f.sowhat} onChange={set("sowhat")} /></label>
      {d.can?.manage && <label className="check"><input type="checkbox" checked={f.confirm} onChange={set("confirm")} /> {tr("Confirm now (skip review)")}</label>}
    </div>
  </Form>;
}

function EditFacts({ c, reload }: { c: Comp; reload: () => void }) {
  const fields: [string, string][] = [["headcount", "Headcount"], ["revenue", "Revenue"], ["hero", "Homepage headline"], ["jobs", "Open roles"], ["ownership", "Ownership"]];
  const [field, setField] = useState("headcount");
  const cur = c[field] || {};
  const [f, setF] = useState<any>({});
  useEffect(() => { setF({ value: cur.value ?? "", n: cur.n ?? "", source: cur.source ?? "", asOf: "", grade: cur.grade || "official", trend: cur.trend ?? "" }); }, [field, c.key]);   // eslint-disable-line react-hooks/exhaustive-deps
  const [busy, setBusy] = useState(false); const [msg, setMsg] = useState("");
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.value });
  const save = () => {
    const body: any = { value: f.value, source: f.source, asOf: f.asOf, grade: f.grade };
    if (field === "headcount" || field === "jobs") body.n = f.n === "" ? null : Number(f.n);
    if (field === "revenue" && f.trend) body.trend = f.trend;
    setBusy(true); setMsg("");
    patch(`/api/competitors/${c.key}`, { [field]: body }).then(() => { setMsg(tr("Saved.")); reload(); }).catch((e) => setMsg(errText(e))).finally(() => setBusy(false));
  };
  return <Form title="Update a fact" onSubmit={save} busy={busy} msg={msg}>
    <div className="ct-fgrid">
      <label>{tr("Fact")}<select value={field} onChange={(e) => setField(e.target.value)}>{fields.map(([k, l]) => <option key={k} value={k}>{tr(l)}</option>)}</select></label>
      <label className="wide">{tr("Value, as the source says it")}<input required value={f.value ?? ""} onChange={set("value")} /></label>
      {(field === "headcount" || field === "jobs") && <label>{tr("Number")}<input type="number" min={0} value={f.n ?? ""} onChange={set("n")} /></label>}
      {field === "revenue" && <label>{tr("Trend")}<select value={f.trend ?? ""} onChange={set("trend")}><option value="">–</option><option value="up">{tr("Growing")}</option><option value="flat">{tr("Flat")}</option><option value="down">{tr("Shrinking")}</option></select></label>}
      <label className="wide">{tr("Source link")}<input required type="url" pattern="https://.*" value={f.source ?? ""} onChange={set("source")} /></label>
      <label>{tr("Date of the source")}<input required placeholder="2026-12" pattern="\d{4}(-\d{2}(-\d{2})?)?" value={f.asOf ?? ""} onChange={set("asOf")} /></label>
      <label>{tr("Grade")}<select value={f.grade} onChange={set("grade")}>{Object.keys(GRADE).map((g) => <option key={g} value={g}>{tr(GRADE[g])}</option>)}</select></label>
    </div>
  </Form>;
}

function AddFirm({ reload }: { reload: () => void }) {
  const nav = useNavigate();
  const [f, setF] = useState({ name: "", origin: "PL", url: "" }); const [busy, setBusy] = useState(false); const [msg, setMsg] = useState("");
  const save = () => { setBusy(true); setMsg(""); post("/api/competitors", f).then((r: any) => { reload(); nav(`/competitors/profile/${r.key}`); }).catch((e) => setMsg(errText(e))).finally(() => setBusy(false)); };
  return <Form title="Track a new firm" onSubmit={save} busy={busy} msg={msg}>
    <div className="ct-fgrid">
      <label className="wide">{tr("Name")}<input required minLength={2} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
      <label>{tr("Origin")}<select value={f.origin} onChange={(e) => setF({ ...f, origin: e.target.value })}>{Object.entries(ORIGIN).map(([k, v]) => <option key={k} value={k}>{tr(v)}</option>)}</select></label>
      <label className="wide">{tr("Website")}<input required type="url" pattern="https://.*" value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} /></label>
    </div>
  </Form>;
}

/* ------------------------------------------------------------------ Moves */
function Moves({ d, asOf }: Ctx) {
  const [imp, setImp] = useState(0); const [tier, setTier] = useState("all"); const [type, setType] = useState("all");
  const allMoves = d.competitors.flatMap((c: Comp) => c.moves.map((m: Move) => ({ ...m, c })));
  const types = [...new Set(allMoves.map((m: any) => m.type))] as string[];
  const shown = allMoves.filter((m: any) => m.impact >= imp && (tier === "all" || String(m.c.tier) === tier) && (type === "all" || m.type === type))
    .sort((a: any, b: any) => String(b.date).localeCompare(String(a.date)));
  return (
    <section className="ct-view">
      <p className="sub">{tr("Dated things competitors did, each with its source. Impact is about The Codest: high means it changes how we compete for banks, insurers and fintechs in our four markets. Anyone can suggest a move from a profile; a reviewer confirms it.")}</p>
      <div className="card"><h3 className="ct-h">{tr("Who is moving")}</h3><Momentum d={d} limit={20} /></div>
      <div className="ct-filters">
        <span className="ct-label">{tr("Impact")}</span><span className="ct-seg">{[[0, "Any"], [2, "Medium and high"], [3, "High only"]].map(([v, l]) => <button key={v} type="button" aria-pressed={imp === v} onClick={() => setImp(v as number)}>{tr(l as string)}</button>)}</span>
        <span className="ct-label">{tr("Tier")}</span><span className="ct-seg">{["all", "1", "2", "3"].map((t) => <button key={t} type="button" aria-pressed={tier === t} onClick={() => setTier(t)}>{t === "all" ? tr("All") : t}</button>)}</span>
        <select aria-label={tr("Type of move")} value={type} onChange={(e) => setType(e.target.value)}><option value="all">{tr("Every type of move")}</option>{types.map((t) => <option key={t} value={t}>{tr(d.moveTypes[t]?.label || t)}</option>)}</select>
        <span className="small muted">{tr("{} moves", shown.length)}</span>
      </div>
      <div className="card">{shown.length ? shown.map((m: any) => <MoveRow key={m.id} m={m} c={m.c} asOf={asOf} types={d.moveTypes} />) : <p className="muted">{tr("No moves match these filters.")}</p>}</div>
    </section>
  );
}

/* ------------------------------------------------------------------ Patterns */
const SR: Record<string, number> = { strong: 0, emerging: 1, weak: 2 };
function Patterns({ d, asOf }: Ctx) {
  const bw = d.bellwethers as any[];
  const max = Math.max(1, ...bw.map((b) => Math.abs(b.growth)));
  const W = 640, rowH = 34, L = 170, R = 70, mid = L + (W - L - R) / 2, half = (W - L - R) / 2, H = bw.length * rowH + 30;
  const BANDS = ["$25–49/hr", "$50–99/hr", "$100–149/hr", "$150–199/hr"];
  const bandOf = (c: Comp) => { const m = String(c.clutch?.rate || "").match(/\$(\d+)/); if (!m) return "Not shown"; const n = +m[1]; return n < 50 ? BANDS[0] : n < 100 ? BANDS[1] : n < 150 ? BANDS[2] : BANDS[3]; };
  const bands = [...BANDS, "Not shown"].map((b) => ({ b, names: d.competitors.filter((c: Comp) => bandOf(c) === b).map((c: Comp) => c.name) }));
  const bmax = Math.max(1, ...bands.map((x) => x.names.length));
  return (
    <section className="ct-view">
      <p className="sub">{tr("What the market is doing, written as hypotheses we can check. Each indicator is counted live across the {} tracked firms.", d.competitors.length)}</p>
      <div className="card"><h3 className="ct-h">{tr("Market temperature: listed bellwethers")}</h3>
        <p className="xs muted">{tr("Year-on-year revenue growth in the latest reported period. Large listed firms report first, so they show demand before private Polish firms do.")}</p>
        <div className="ct-scroll"><svg className="ct-bw" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={tr("Revenue growth of listed bellwethers")}>
          <line className="axis" x1={mid} x2={mid} y1={6} y2={H - 22} />
          {bw.map((b, i) => { const y = 10 + i * rowH, w = (Math.abs(b.growth) / max) * half, x = b.growth >= 0 ? mid : mid - w;
            return <g key={b.name}><text x={L - 10} y={y + 14} textAnchor="end" className="nm">{b.name}</text><rect x={x} y={y + 3} width={Math.max(1, w)} height={16} className={b.growth >= 0 ? "pos" : "neg"}><title>{`${b.name}: ${b.growth}% (${b.period})`}</title></rect>
              <text x={b.growth >= 0 ? x + w + 6 : x - 6} y={y + 15} textAnchor={b.growth >= 0 ? "start" : "end"}>{b.growth > 0 ? "+" : ""}{b.growth}%</text></g>; })}
          <text x={mid} y={H - 6} textAnchor="middle">0%</text>
        </svg></div>
        <details className="ct-tbl"><summary>{tr("Show as table")}</summary><table className="ct-data"><thead><tr><th>{tr("Company")}</th><th>{tr("Period")}</th><th>{tr("Growth")}</th><th>{tr("Note and source")}</th></tr></thead><tbody>
          {bw.map((b) => <tr key={b.name}><td>{b.name}</td><td>{b.period}</td><td className="num">{b.growth > 0 ? "+" : ""}{b.growth}%</td><td className="small">{b.note} <a href={b.source} target="_blank" rel="noopener noreferrer">{host(b.source)}</a></td></tr>)}</tbody></table></details>
      </div>
      <div className="card"><h3 className="ct-h">{tr("Signals we are tracking")}</h3>
        <p className="xs muted">{tr("Strongest evidence first. The bar shows how many of the tracked firms show the signal. Open a row for the evidence and what to watch.")}</p>
        <div className="ct-sigs">{d.patterns.slice().sort((a: any, b: any) => (SR[a.strength] ?? 9) - (SR[b.strength] ?? 9) || ((b.indicator?.count || 0) / (b.indicator?.of || 1)) - ((a.indicator?.count || 0) / (a.indicator?.of || 1))).map((p: any) => {
          const ind = p.indicator || {}; const pc = ind.of ? Math.round((ind.count / ind.of) * 100) : 0;
          return <details key={p.title} className={`ct-sig ${p.strength}`}><summary>
            <span className="t"><b>{p.title}</b><span className={`ct-strength ${p.strength}`}>{tr(({ strong: "Strong evidence", emerging: "Emerging", weak: "Weak signal" } as any)[p.strength] || p.strength)}</span></span>
            {ind.of ? <span className="ind"><span className="ct-bar" role="img" aria-label={tr("{} of {}", ind.count, ind.of)}><i style={{ width: `${pc}%` }} /></span><b className="small num">{tr("{} of {}", ind.count, ind.of)}</b></span> : <span />}
            <span className="act small"><b>{tr("For us:")}</b> {p.meaning}</span>
          </summary>
            <div className="ct-sig-body">
              <p className="stmt">{p.statement}</p>
              {ind.label && <p className="small"><b>{ind.label}</b>{ind.names ? `: ${ind.names.join(", ")}` : ""}</p>}
              <ul className="ct-ul small">{p.evidence.map((e: any, i: number) => <li key={i}>{e.text} {e.source && <a className="xs" href={e.source} target="_blank" rel="noopener noreferrer">{host(e.source)}</a>}</li>)}</ul>
              <p className="xs muted"><b>{tr("Watch:")}</b> {p.watch}</p>
            </div></details>; })}</div>
      </div>
      <div className="ct-g3">
        <div className="card"><h3 className="ct-h">{tr("What buyers say")}</h3><ul className="ct-ul small">{d.buyers.map((b: any, i: number) => <li key={i}>{b.text} <a className="xs" href={b.source} target="_blank" rel="noopener noreferrer">{host(b.source)}</a></li>)}</ul></div>
        <div className="card"><h3 className="ct-h">{tr("Price")}</h3><p className="xs muted">{tr("Hourly band each tracked firm lists on Clutch (hover a row for the names), then public rate benchmarks.")}</p>
          {bands.map((x) => <div key={x.b} className="ct-band" title={x.names.join(", ")}><span className="small">{tr(x.b)}{bandOf(d.us) === x.b ? ` · ${tr("us")}` : ""}</span><span className="track"><i style={{ width: `${(x.names.length / bmax) * 100}%` }} className={x.b === "Not shown" ? "none" : ""} /></span><b className="small num">{x.names.length}</b></div>)}
          <ul className="ct-ul small mt-2">{d.rates.map((r: any, i: number) => <li key={i}>{r.text} <a className="xs" href={r.source} target="_blank" rel="noopener noreferrer">{host(r.source)}</a></li>)}</ul></div>
        <div className="card"><h3 className="ct-h">{tr("Deals in the market")}</h3>{d.deals.slice().sort((a: any, b: any) => b.date.localeCompare(a.date)).map((x: any, i: number) =>
          <div key={i} className="ct-mv"><span className="when">{fmtD(x.date)}</span><div className="small">{x.text} <Src f={{ source: x.source }} asOf={asOf} /></div></div>)}</div>
      </div>
    </section>
  );
}

/* ------------------------------------------------------------------ Head-to-head */
function HeadToHead({ d, byKey, reload }: Ctx) {
  const h = d.headToHead;
  const rows = Object.entries(h.by_competitor as Record<string, any>).filter(([k]) => byKey[k]).sort((a, b) => b[1].met - a[1].met);
  return (
    <section className="ct-view">
      <p className="sub">{tr("Where we actually meet each competitor, and how often we win. Won and lost follow the deal's status in Pipedrive. A win rate shows once {} deals against a firm are decided.", h.min_decided)}</p>
      {h.kpis && (h.kpis.overall.won + h.kpis.overall.lost > 0 || h.deals > 0) && <CompeteKpis k={h.kpis} min={h.min_decided} />}
      {rows.length === 0 ? <div className="card ct-steps-card"><h3 className="ct-h">{tr("No deal names a competitor yet")}</h3>
        <ol className="ct-steps">
          <li><b>{tr("Name the competitor on a deal")}</b><span className="small">{tr("Below, or in a Pipedrive deal field once an administrator connects it (RI_PIPEDRIVE_COMPETITOR_FIELD).")}</span></li>
          <li><b>{tr("Mark who won")}</b><span className="small">{tr("Won and lost come from the deal's status in Pipedrive; add why we lost when we did.")}</span></li>
          <li><b>{tr("See your win rate against them")}</b><span className="small">{tr("After {} decided deals against a firm, its win rate and threat index appear here.", h.min_decided)}</span></li>
        </ol></div> : <>
        <div className="ct-two">
          <div className="card"><h3 className="ct-h">{tr("Who actually threatens us")}</h3><ThreatMatrix d={d} byKey={byKey} /></div>
          <div className="card"><h3 className="ct-h">{tr("Every deal, one square")}</h3><p className="xs muted">{tr("Sorted by how often we meet them. Counts, not percentages, so a small sample looks small.")}</p><WinLossUnits d={d} byKey={byKey} /></div>
        </div>
        <div className="card flush"><div className="ct-scroll"><table className="ct-data"><thead><tr><th>{tr("Competitor")}</th><th>{tr("Deals met")}</th><th>{tr("Share of our deals")}</th><th>{tr("Won")}</th><th>{tr("Lost")}</th><th>{tr("Win rate")}</th><th>{tr("Threat index")}</th><th>{tr("Top lost reason")}</th><th>{tr("At your accounts")}</th><th>{tr("Public awards")}</th></tr></thead><tbody>
          {rows.map(([k, s]) => { const c = byKey[k]; return <tr key={k}><td><ProfileLink c={c} /></td><td className="num">{s.met}</td><td className="num">{Math.round(s.share * 100)}%</td><td className="num">{s.won}</td><td className="num">{s.lost}</td>
            <td className="num">{s.win_rate == null ? <span className="muted">{tr("Too few")}</span> : `${Math.round(s.win_rate * 100)}%`}</td><td className="num">{s.threat ?? "–"}</td><td>{s.top_lost_reason || "–"}</td><td className="num">{c.presence.accounts}</td><td className="num">{c.presence.awards}</td></tr>; })}
        </tbody></table></div></div></>}
      <p className="xs muted">{tr("Threat index is a firm's share of our competitive deals divided by our win rate against it: a firm we meet often and beat rarely scores high. Once there is enough data, tier 1 should follow this index.")}</p>
      {d.can?.record && <RecordDeals d={d} reload={reload} />}
    </section>
  );
}

function CompeteKpis({ k, min }: { k: any; min: number }) {
  const pc = (v: number | null) => (v == null ? null : `${Math.round(v * 100)}%`);
  const c = k.competitive, o = k.overall;
  const gap = c.win_rate != null && o.win_rate != null ? Math.round((c.win_rate - o.win_rate) * 100) : null;
  return <div className="ct-kpis ct-kpis2">
    <div className="ct-kpi2"><span className="ct-label">{tr("Deals with a named competitor")}</span><b>{c.deals}</b>
      <span className="xs">{tr("{} won · {} lost · the rest open", c.won, c.lost)}</span></div>
    <div className="ct-kpi2"><span className="ct-label">{tr("Win rate when a rival is named")}</span><b>{pc(c.win_rate) ?? "–"}</b>
      <span className="xs">{c.win_rate == null ? tr("Shows after {} decided deals", min) : o.win_rate == null ? tr("Overall win rate not known yet")
        : tr("{} overall: {} points {}", pc(o.win_rate), Math.abs(gap ?? 0), (gap ?? 0) < 0 ? tr("lower with a rival") : tr("higher with a rival"))}</span></div>
    <div className="ct-kpi2"><span className="ct-label">{tr("Decided deals that name a competitor")}</span><b>{pc(k.named_share) ?? "–"}</b>
      <span className="xs">{o.won + o.lost === 0 ? tr("No won or lost deal has come from Pipedrive yet.") : tr("Of {} won or lost deals in Pipedrive. Below about 60%, the figures here describe the deals someone recorded, not the market.", o.won + o.lost)}</span></div>
  </div>;
}

function Spark({ h }: { h: { quarter: string; overlap: number | null }[] }) {
  const pts = h.filter((x) => x.overlap != null);
  if (pts.length < 2) return null;
  const vs = pts.map((p) => p.overlap as number), lo = Math.min(...vs) - 5, hi = Math.max(...vs) + 5;
  const W = 120, H = 28, x = (i: number) => 4 + (i / (pts.length - 1)) * (W - 8), y = (v: number) => H - 4 - ((v - lo) / (hi - lo)) * (H - 8);
  const last = pts[pts.length - 1], first = pts[0];
  return <span className="ct-spark" title={pts.map((p) => `${p.quarter}: ${p.overlap}`).join(" · ")}>
    <svg viewBox={`0 0 ${W} ${H}`} width={W} height={H} role="img" aria-label={tr("Overlap by quarter, {} to {}: {} to {}", first.quarter, last.quarter, first.overlap, last.overlap)}>
      <polyline points={pts.map((p, i) => `${x(i)},${y(p.overlap as number)}`).join(" ")} /><circle cx={x(pts.length - 1)} cy={y(last.overlap as number)} r={2.5} /></svg>
    <span className="xs muted">{tr("{} quarters", pts.length)} · {first.overlap}→{last.overlap}</span></span>;
}

function RecordDeals({ d, reload }: { d: any; reload: () => void }) {
  const [q, setQ] = useState(""); const [items, setItems] = useState<any[] | null>(null); const [err, setErr] = useState<unknown>(null); const [n, setN] = useState(0);
  const [st, setSt] = useState("open"); const [limit, setLimit] = useState(15); const [edit, setEdit] = useState<number | null>(null);
  const [p, setP0] = useState({ competitor: "", role: "unknown", reason: "" });
  useEffect(() => { const t = setTimeout(() => api(`/api/competitors/deals${q ? `?q=${encodeURIComponent(q)}` : ""}`).then((r) => setItems(r.items)).catch(setErr), q ? 300 : 0); return () => clearTimeout(t); }, [q, n]);
  const opts = d.competitors.slice().sort((a: Comp, b: Comp) => a.name.localeCompare(b.name));
  const setP = (k: string, v: string) => setP0({ ...p, [k]: v });
  const open = (id: number) => { setEdit(edit === id ? null : id); setP0({ competitor: "", role: "unknown", reason: "" }); };
  const save = (id: number) => { if (!p.competitor) return; put(`/api/competitors/deals/${id}`, { competitor: p.competitor, role: p.role || "unknown", reason: p.reason || null }).then(() => { setEdit(null); setN((x) => x + 1); reload(); }).catch(setErr); };
  const remove = (id: number, k: string) => api(`/api/competitors/deals/${id}/${k}`, { method: "DELETE" }).then(() => { setN((x) => x + 1); reload(); }).catch(setErr);
  const count = (s: string) => (items || []).filter((x) => s === "all" || x.status === s).length;
  const list = (items || []).filter((x) => st === "all" || x.status === st);
  const named = (items || []).filter((x) => x.competitors.length).length;
  const STATUS: [string, string][] = [["open", "Open deals"], ["won", "Won deals"], ["lost", "Lost deals"], ["all", "All deals"]];
  return (
    <div className="card"><div className="ct-row spread"><h3 className="ct-h">{tr("Record who we met on a deal")}</h3>{items && <span className="small muted">{tr("{} of {} deals name a competitor", named, items.length)}</span>}</div>
      <p className="xs muted">{tr("Your deals from Pipedrive. Name every competitor the buyer mentioned; mark who won when you know.")}</p>
      <div className="ct-filters">
        <span className="ct-seg">{STATUS.map(([k, l]) => <button key={k} type="button" aria-pressed={st === k} onClick={() => { setSt(k); setLimit(15); }}>{tr(l)} <span className="muted">{items ? count(k) : ""}</span></button>)}</span>
        <input type="search" aria-label={tr("Find a deal")} placeholder={tr("Find a deal")} value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      {err ? <Err e={err} /> : !items ? <Skeleton rows={2} /> : list.length === 0 ? <p className="small muted">{tr("No deals here.")}</p> : <>
        <div className="ct-deals">{list.slice(0, limit).map((x) => <div key={x.id} className="ct-deal">
          <div className="ct-deal-h">
            <span className={`ct-st ${x.status || ""}`}>{tr(({ open: "Deal open", won: "Deal won", lost: "Deal lost" } as any)[x.status] || x.status || "")}</span>
            <span className="tt"><b>{x.title}</b>{x.stage && <span className="xs muted"> · {x.stage}</span>}</span>
            <span className="ct-chips m-0">{x.competitors.map((k: string) => <span key={k} className="ct-chip">{d.competitors.find((c: Comp) => c.key === k)?.name || k} <button type="button" className="ct-x" aria-label={tr("Remove")} onClick={() => remove(x.id, k)}>×</button></span>)}</span>
            <button type="button" className="ct-addbtn" aria-expanded={edit === x.id} onClick={() => open(x.id)}>{edit === x.id ? tr("Cancel") : tr("Add a competitor")}</button>
          </div>
          {edit === x.id && <div className="ct-row ct-deal-f">
            <select aria-label={tr("Competitor")} value={p.competitor} onChange={(e) => setP("competitor", e.target.value)}><option value="">{tr("Choose a firm")}</option>{opts.map((c: Comp) => <option key={c.key} value={c.key}>{c.name}</option>)}</select>
            <select aria-label={tr("Role")} value={p.role} onChange={(e) => setP("role", e.target.value)}>{Object.entries(ROLE).map(([k, v]) => <option key={k} value={k}>{tr(v)}</option>)}</select>
            {p.role === "lost_to" && <input aria-label={tr("Why we lost")} placeholder={tr("Why we lost")} value={p.reason} onChange={(e) => setP("reason", e.target.value)} maxLength={300} />}
            <button type="button" disabled={!p.competitor} onClick={() => save(x.id)}>{tr("Save")}</button>
          </div>}
        </div>)}</div>
        {list.length > limit && <button type="button" className="secondary mt-2" onClick={() => setLimit(limit + 15)}>{tr("Show {} more", Math.min(15, list.length - limit))}</button>}
      </>}
    </div>
  );
}

/* ------------------------------------------------------------------ Deal focus: one deal, the rivals in it, and only what matters against them */
function DealFocus({ d, byKey, asOf, picked }: Ctx & { picked?: string }) {
  const nav = useNavigate();
  const keys = String(picked || "").split(",").filter((k) => byKey[k] && byKey[k].tier !== 0).slice(0, 3);
  const [deals, setDeals] = useState<any[] | null>(null); const [q, setQ] = useState("");
  useEffect(() => { if (!d.can?.record) return; const t = setTimeout(() => api(`/api/competitors/deals${q ? `?q=${encodeURIComponent(q)}` : ""}`).then((r) => setDeals(r.items)).catch(() => setDeals([])), q ? 300 : 0); return () => clearTimeout(t); }, [q, d.can?.record]);
  const go = (ks: string[]) => nav(`/competitors/deal${ks.length ? `/${ks.join(",")}` : ""}`);
  const add = (k: string) => { if (k && !keys.includes(k)) go([...keys, k].slice(0, 3)); };
  const opts = d.competitors.slice().sort((a: Comp, b: Comp) => a.tier - b.tier || a.name.localeCompare(b.name));
  const withRivals = (deals || []).filter((x) => x.status === "open" && x.competitors.length);
  const ul = (a?: string[]) => (a && a.length ? <ul className="ct-ul small">{a.map((x, i) => <li key={i}>{x}</li>)}</ul> : <p className="small muted">{tr("Not enough evidence yet.")}</p>);
  return (
    <div className="ct-stack">
      <div className="card">
        <h3 className="ct-h">{tr("Who is in this deal?")}</h3>
        <p className="small muted">{tr("Pick up to three firms the buyer is also talking to. The page then shows only what matters against them: where they beat us, what to say, what to ask. The link keeps the choice, so you can send it to a colleague or print it.")}</p>
        <div className="ct-deal-pick">
          {keys.map((k) => <span key={k} className="ct-chip">{byKey[k].name} <button type="button" className="ct-x" aria-label={tr("Remove")} onClick={() => go(keys.filter((x) => x !== k))}>×</button></span>)}
          {keys.length < 3 && <select aria-label={tr("Add a firm")} value="" onChange={(e) => add(e.target.value)}>
            <option value="">{keys.length ? tr("Add another firm") : tr("Choose a firm")}</option>
            {[1, 2, 3].map((t) => <optgroup key={t} label={tr(TIER[t])}>{opts.filter((c: Comp) => c.tier === t && !keys.includes(c.key)).map((c: Comp) => <option key={c.key} value={c.key}>{c.name}</option>)}</optgroup>)}
          </select>}
          {keys.length > 0 && <button type="button" className="secondary" onClick={() => window.print()}>{tr("Print")}</button>}
        </div>
        {d.can?.record && <div className="mt-2">
          <div className="ct-row spread"><span className="ct-label">{tr("Or start from an open Pipedrive deal that names a competitor")}</span>
            <input type="search" aria-label={tr("Find a deal")} placeholder={tr("Find a deal")} value={q} onChange={(e) => setQ(e.target.value)} /></div>
          {!deals ? <Skeleton rows={1} /> : withRivals.length === 0 ? <p className="xs muted">{tr("No open deal names a competitor yet. Record them on the Head-to-head tab.")}</p>
            : <div className="ct-chips">{withRivals.slice(0, 12).map((x) => <button key={x.id} type="button" className="ct-chip" onClick={() => go(x.competitors.filter((k: string) => byKey[k]).slice(0, 3))}>
              <b>{x.title}</b> <span className="muted">· {x.competitors.map((k: string) => byKey[k]?.name || k).join(", ")}</span></button>)}</div>}
        </div>}
      </div>
      {keys.length === 0 ? <div className="empty"><b>{tr("Choose a firm to start")}</b>{tr("Tier 1 firms come first in the list: they are the ones we meet most often.")}</div> : <>
        {keys.map((k) => { const c = byKey[k]; const h = c.h2h;
          return <div key={k} className="card ct-focus-card">
            <div>
              <div className="ct-row spread"><h3 className="ct-h m-0"><ProfileLink c={c}>{tr("Us against {}", c.name)}</ProfileLink></h3><TierChip c={c} /></div>
              <p className="small">{c.oneLiner}</p>
              <DealGaps d={d} them={c} />
            </div>
            <div className="ct-focus-say">
              {c.quickDismiss && <div className="ct-kill"><div className="ct-label">{tr("If the buyer mentions them, say")}</div><p>{c.quickDismiss}</p></div>}
              <div><div className="ct-label">{tr("How we compete")}</div>{ul(c.howWeWin)}</div>
              <div><div className="ct-label">{tr("Questions to ask the buyer")}</div>{ul(c.questions)}</div>
              <div><div className="ct-label">{tr("Where they are weaker")}</div>{ul(c.weaknesses)}</div>
              <div><div className="ct-label">{tr("Track record against them")}</div>
                <p className="small">{!h ? tr("No Pipedrive deal names them yet.") : h.win_rate == null
                  ? tr("Met in {} deals: {} won, {} lost. A win rate shows after {} decided deals.", h.met, h.won, h.lost, d.headToHead.min_decided)
                  : tr("Met in {} deals: {} won, {} lost, win rate {}%.", h.met, h.won, h.lost, Math.round(h.win_rate * 100))}</p></div>
              <p className="ct-note">{tr("Internal draft for sellers. Before any of this reaches a prospect, check it against the brand claims register.")}</p>
            </div>
          </div>; })}
        <div className="card"><h3 className="ct-h">{tr("The same firms against the whole market")}</h3>
          <p className="small muted">{tr("Every grey dot is one tracked firm; the named dots are the firms in this deal. Profiles as of {}.", fmtD(asOf))}</p>
          <StandRanges d={d} focus={keys} /></div>
      </>}
    </div>
  );
}

/* ------------------------------------------------------------------ Review (competitors.manage) */
function Review({ d, reload }: Ctx) {
  const [items, setItems] = useState<any[] | null>(null); const [err, setErr] = useState<unknown>(null); const [n, setN] = useState(0);
  const [sw, setSw] = useState<Record<string, string>>({}); const [msg, setMsg] = useState<Record<string, string>>({});
  const [bySource, setBySource] = useState<{ source: string; n: number }[]>([]);
  useEffect(() => { api("/api/competitors/moves/waiting").then((r) => { setItems(r.items); setBySource(r.bySource || []); }).catch(setErr); }, [n]);
  const dismissAll = (source: string, count: number) => {
    if (!window.confirm(tr("Dismiss all {} waiting items from {}? Confirmed moves are not touched.", count, srcLabel(source)))) return;
    post("/api/competitors/moves/dismiss", { source }).then(() => { setN((x) => x + 1); reload(); }).catch((e) => setMsg({ ...msg, _bulk: errText(e) }));
  };
  const act = (m: any, status: string) => post(`/api/competitors/moves/${m.id}/review`, { status, sowhat: sw[m.id] ?? m.sowhat ?? null })
    .then(() => { setN((x) => x + 1); reload(); }).catch((e) => setMsg({ ...msg, [m.id]: errText(e) }));
  return (
    <section className="ct-view">
      <p className="sub">{tr("Moves suggested by sellers or found by collection wait here. Confirm what is true and matters, with a “So what” for medium and high impact; dismiss the rest.")}</p>
      <p className="small muted">{tr("Automatic checks, last run:")} {[["tenders", "Polish and UK tenders"], ["awards", "public awards"], ["jobs", "justjoin.it roles"], ["careers", "job systems"], ["homepage", "homepage headlines"],
        ["sitemap", "new site pages"], ["feed", "own blogs"], ["gdelt", "GDELT news"], ["news", "Exa news"], ["clutch", "Clutch"], ["krs", "Polish register"], ["ch", "Companies House"],
        ["aws", "AWS partner finder"], ["partners", "vendor partner pages"]].map(([k, l]) => {
        const w = d.watch?.[k]; return <span key={k} className="ct-chip dim">{tr(l)}: {w?.last_run ? fmtD(w.last_run.slice(0, 10)) : tr("not yet")}{w?.errors ? ` · ${tr("{} failed", w.errors)}` : ""}</span>; })}</p>
      {bySource.length > 0 && <div className="card ct-bulk"><div className="ct-label">{tr("Waiting, by where it came from")}</div>
        <ul>{bySource.map((b) => <li key={b.source}><b>{b.n}</b><span>{srcLabel(b.source)}</span>
          {b.n > 1 && <button type="button" className="linkish" onClick={() => dismissAll(b.source, b.n)}>{tr("Dismiss all {}", b.n)}</button>}</li>)}</ul>
        {msg._bulk && <p className="small err">{msg._bulk}</p>}
        <p className="xs muted">{tr("The list below shows the newest 200. Clear a backlog from one source in one go; anything worth keeping, confirm first.")}</p></div>}
      {err ? <Err e={err} /> : !items ? <Skeleton /> : items.length === 0 ? <div className="empty"><b>{tr("Nothing waiting")}</b>{tr("New suggestions appear here.")}</div> :
        <div className="card">{items.map((m) => <div key={m.id} className="ct-mv"><span className="when">{fmtD(m.date)}</span><div>
          <div className="ct-row"><b>{m.name}</b><Imp n={m.impact} /><span className="ct-chip">{tr(d.moveTypes[m.type]?.label || m.type)}</span><span className="xs muted">{tr("from {}", m.added_by)}</span></div>
          <div className="what">{m.headline}</div><Src f={{ source: m.source, grade: m.grade }} asOf={d.asOf} />
          <label className="small ct-block">{tr("So what for us")}<input value={sw[m.id] ?? m.sowhat ?? ""} onChange={(e) => setSw({ ...sw, [m.id]: e.target.value })} maxLength={1000} /></label>
          <div className="ct-row"><button type="button" onClick={() => act(m, "confirmed")}>{tr("Confirm")}</button><button type="button" className="secondary" onClick={() => act(m, "dismissed")}>{tr("Dismiss")}</button>{msg[m.id] && <span className="small" role="alert">{msg[m.id]}</span>}</div>
        </div></div>)}</div>}
    </section>
  );
}

/* ------------------------------------------------------------------ Method */
function Method({ d }: Ctx) {
  const M = d.method || {};
  const rub = (rows?: string[][]) => <table className="ct-rub"><tbody>{(rows || []).map((r, i) => <tr key={i}><td>{r[0]}</td><td>{r[1]}</td></tr>)}</tbody></table>;
  const lst = (rows?: string[]) => <ul className="ct-ul small">{(rows || []).map((r, i) => <li key={i}>{r}</li>)}</ul>;
  const sections: [string, string, ReactNode][] = [
    ["Questions this tracker answers", "What leaders, sales and marketing use it for", rub(M.questions)],
    ["Tiers", "Who counts as direct, adjacent or reference", rub(M.tiers)],
    ["Evidence grades and freshness", "Official, reported, estimate; flagged after 18 months", lst(M.grades)],
    ["Financial-services focus (0–3)", "How the specialisation score is given", rub(M.fs)],
    ["What they sell: people or outcomes", "How firms are placed on the map's vertical axis", rub(M.model)],
    ["AI in the offer (0–3)", "How the AI score is given", rub(M.ai)],
    ["Move impact", "When a move counts as high, medium or low for us", rub(M.impact)],
    ["Overlap with us (0–100)", "The four parts of the overlap score", lst(M.overlap)],
    ["Cadence and owners", "What is checked weekly, monthly, quarterly, and by whom", rub(M.cadence)],
    ["How the data is collected", "Automated checks and what is done by hand", rub(M.collection)],
    ["Rules we keep", "Public sources only; no pretexting; companies, not people", lst(M.ethics)],
  ];
  return (
    <section className="ct-view">
      <p className="sub">{tr("How companies are chosen, scored and kept current, so anyone can check a number or challenge a placement.")}</p>
      <div className="ct-kpis">
        <div className="ct-kpi"><span className="ct-label">{tr("Three tiers")}</span><span className="small">{tr("Tier 1: the seven firms most likely to meet us. Tier 2: adjacent. Tier 3: reference.")}</span></div>
        <div className="ct-kpi"><span className="ct-label">{tr("Three grades")}</span><span className="small ct-gl"><span><i className="ct-gr official" />{tr("Official")}</span><span><i className="ct-gr reported" />{tr("Reported")}</span><span><i className="ct-gr estimate" />{tr("Estimate")}</span></span></div>
        <div className="ct-kpi"><span className="ct-label">{tr("Overlap score")}</span><span className="small">{tr("Same buyers 30, same way of selling 30, same markets 20, similar size 20.")}</span></div>
        <div className="ct-kpi"><span className="ct-label">{tr("Kept current")}</span><span className="small">{tr("Tier 1 weekly, tier 2 monthly, the whole list quarterly. A person confirms every automated finding.")}</span></div>
      </div>
      <div className="card ct-acc">{sections.map(([t, hint, body], i) => <details key={t} open={i === 0}><summary><b>{tr(t)}</b><span className="xs muted">{tr(hint)}</span></summary><div className="ct-acc-b">{body}</div></details>)}
        <details><summary><b>{tr("Sources used in the seed")}</b><span className="xs muted">{tr("Where the starting data came from")}</span></summary><div className="ct-acc-b"><p className="small">{M.sourcesNote}</p></div></details>
      </div>
    </section>
  );
}
