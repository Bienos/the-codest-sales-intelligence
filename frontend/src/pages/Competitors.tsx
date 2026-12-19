import { FollowRival } from "../components/SavedSearches";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, Navigate, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, patch, post, put } from "../api";
import { tr, useLanguage } from "../locale";
import { Err, Skeleton } from "../components/ui";
import { centreOpenTabs } from "../components/Sidebar";
import "../styles/competitors.css";
import "../styles/competitors-v2.css";
import CompetitorCards from "./CompetitorCards";
import CompetitorClients from "./CompetitorClients";
import CompetitorFinancials from "./CompetitorFinancials";
import { Adverts, EvidenceDrawer, FactHistory } from "./CompetitorHistory";
import CompetitorPressure from "./CompetitorPressure";
import GrowthJourneys from "./GrowthJourneys";
import MarketSegments from "./MarketSegments";
import { CertKey, CertTick, DealGaps, Duel, Momentum, ScoreGrid, StandGap, StandRanges, standTally, standVerdicts, ThreatMatrix, WinLossUnits } from "./CompetitorVisuals";

/* Competitor tracker (docs/product/competitor-tracker.md). Everything here is read from /api/competitors: tiers, overlap scores and pattern counts are
   worked out by the server from the rows, so the page never shows a number the data does not support. Every value shows its source, its date
   and its grade (official, reported or our estimate). */

type Fact = { value?: any; n?: number | null; source?: string; asOf?: string; grade?: string; trend?: string } | null | undefined;
type Move = { id: string; date: string; type: string; headline: string; detail?: string; sowhat?: string; source: string; grade: string; impact: number; status?: string; auto?: boolean };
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
const Grade = ({ g }: { g?: string }) => (g ? <i className={`ct-gr ${g}`} role="img" title={tr(GRADE[g] || g)} aria-label={tr(GRADE[g] || g)} /> : null);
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
type Fresh = { now: string; checks: any[]; shared: any[]; firms: Record<string, any>; refreshing: string[]; review: { waiting: number; oldest: string | null; lastConfirmed: string | null };
  cases: { read: number; named: number; linked: number; lastRead: string | null; paused: string | null }; worker: boolean; canRefresh: boolean; cooldownMinutes: number };

/** Reads the freshness of every check; polls every 8 s while a "Check now" runs (and reloads the tracker when it ends), else every 2 min.
 *  `firm`: the one firm whose detail the page shows (a rival page), or none (the strip needs only the totals, a few KB instead of 100). */
function useFresh(onFinished: () => void, firm?: string): [Fresh | null, () => void] {
  const [f, setF] = useState<Fresh | null>(null);
  const [n, setN] = useState(0);
  const running = !!f?.refreshing?.length;
  useEffect(() => {
    let live = true;
    const load = () => api<Fresh>(`/api/competitors/freshness?firms=${encodeURIComponent(firm || "none")}`).then((x) => {
      if (!live) return;
      setF((prev) => { if (prev?.refreshing?.length && !x.refreshing.length) onFinished(); return x; });
    }).catch(() => undefined);
    load();
    const t = setInterval(load, running ? 8000 : 120000);
    return () => { live = false; clearInterval(t); };
  }, [n, running, firm]);   // eslint-disable-line react-hooks/exhaustive-deps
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
      {f.review.waiting > 0 && <span className="warn">{tr("Waiting for review: {}", f.review.waiting)}</span>}
      <span className="more">{tr("Details")}</span>
    </summary>
    {/* a link inside the summary would be a control inside a control: it lives here, the first thing the opened panel shows */}
    {manage && f.review.waiting > 0 && <p className="small"><Link to="/admin/competitor-moves">{tr("Review the moves waiting: {}", f.review.waiting)}</Link></p>}
    <p className="xs muted">{tr("Facts with a date (headcount, revenue, homepage headline) show the date of their source. Collectors re-check every firm on the schedule below; what they find about moves waits for a reviewer before it shows here, so a long review queue means this page is behind what was collected.")}</p>
    <p className="xs muted">{tr("Times are of the last successful read. A check that failed is retried after a pause and stays late until it works; an incomplete read (part of the source did not load) never counts as a job cut or a removal.")}</p>
    <table className="ct-data"><thead><tr><th>{tr("Check")}</th><th>{tr("How often")}</th><th>{tr("Last success")}</th><th>{tr("Oldest firm")}</th><th>{tr("Firms")}</th><th>{tr("Late or failed")}</th></tr></thead><tbody>
      {f.checks.map((c) => <tr key={c.key}><td><b>{tr(c.label)}</b><br /><span className="xs muted">{tr(c.what)}</span></td><td className="small">{every(c.everyDays)}</td>
        <td className="small">{since(c.newest)}</td><td className="small">{c.oldest ? since(c.oldest) : "–"}</td><td className="small">{c.covered} / {c.firms}</td>
        <td className="small">{c.late || c.errors || c.partial ? <span className="ct-warn">{[c.late ? tr("{} late", c.late) : "", c.failing ? tr("{} failed", c.failing) : "",
          c.partial ? tr("{} incomplete", c.partial) : ""].filter(Boolean).join(", ") || tr("{} failed", c.errors)}</span> : "–"}</td></tr>)}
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

/** Old addresses (the thirteen analysis tabs) and where each now lives. */
const MOVED: Record<string, string> = {
  briefing: "/competitors/map?mode=stand", profiles: "/competitors/rivals?tab=all", landscape: "/competitors/map", compare: "/competitors/map?mode=compare",
  pressure: "/competitors/map?mode=pressure", moves: "/competitors/changed?period=all", "head-to-head": "/competitors/deals?mode=record",
  patterns: "/market#patterns", "ai-search": "/market#ai-search", method: "/admin/competitor-method", review: "/admin/competitor-moves",
};

/** Loads the tracker (GET /api/competitors, about 500 KB for 84 firms). Shared by this page, Market trends and the admin pages.
 *  `view` asks for what one view reads (?view=changed|map|deals|patterns|method|review: the same build, each firm cut to the fields that
 *  view uses; 50 to 340 KB); data loaded for another view counts as not loaded, so a view never renders with fields it lacks.
 *  `enabled` false: nothing is fetched until it turns true (a reload asked for meanwhile is done then); data already loaded is kept. */
export function useCompetitors(enabled = true, view?: string): { d: any; err: unknown; reload: () => void } {
  const [d, setD] = useState<any>(null);
  const [err, setErr] = useState<unknown>(null);
  const [n, setN] = useState(0);
  const [got, setGot] = useState("");
  const asked = useRef("");            // the latest request: an older answer arriving after it is dropped
  const lang = useLanguage();          // the text is translated on the server; switching language fetches it again
  useEffect(() => {
    const want = `${lang}:${n}:${view ?? ""}`;
    if (!enabled || got === want) return;
    setErr(null);
    asked.current = want;
    api(`/api/competitors?lang=${lang}${view ? `&view=${view}` : ""}`)
      .then((x) => { if (asked.current === want) { setD(x); setGot(want); } })
      .catch((e) => { if (asked.current === want) setErr(e); });
  }, [n, lang, enabled, view]);   // eslint-disable-line react-hooks/exhaustive-deps
  const fits = d != null && (d.empty || (d.view ?? undefined) === view);
  return { d: fits ? d : null, err, reload: () => setN((x) => x + 1) };
}

/** The precomputed overview (GET /api/competitors/overview, a few KB, never built on a read): counts, the moves that change something for
 *  us, the closest firms' Clutch prices and what this person may do. `status` is "building" before the first build and "outdated" while a
 *  copy from an earlier formula waits for its rebuild (a tick after a deploy); the page then reads the whole tracker instead. */
function useOverview(enabled: boolean): { o: any; err: unknown; reload: () => void } {
  const [o, setO] = useState<any>(null);
  const [err, setErr] = useState<unknown>(null);
  const [n, setN] = useState(0);
  const lang = useLanguage();
  useEffect(() => { if (!enabled) return; setErr(null); api(`/api/competitors/overview?lang=${lang}`).then(setO).catch(setErr); }, [n, lang, enabled]);
  return { o, err, reload: () => setN((x) => x + 1) };
}

/** One rival's page (GET /api/competitors/{key}/page, about 13 KB): the tracker's entry for the firm, ours, and the few lists the page reads,
 *  from the same build as the whole tracker. Data for another firm or language counts as not loaded, so a page never shows the last firm. */
function useRival(key: string | undefined, enabled: boolean): { d: any; err: unknown; reload: () => void } {
  const [got, setGot] = useState<{ want: string; d: any } | null>(null);
  const [err, setErr] = useState<{ want: string; e: unknown } | null>(null);
  const [n, setN] = useState(0);
  const lang = useLanguage();
  const want = `${key}:${lang}`;
  useEffect(() => {
    if (!enabled || !key) return;
    setErr(null);
    api(`/api/competitors/${encodeURIComponent(key)}/page?lang=${lang}`).then((d) => setGot({ want, d })).catch((e) => setErr({ want, e }));
  }, [key, lang, n, enabled]);   // eslint-disable-line react-hooks/exhaustive-deps
  return { d: got?.want === want ? got.d : null, err: err?.want === want ? err.e : null, reload: () => setN((x) => x + 1) };
}

/** Views that read only the precomputed overview and list (and a rival's page, its own endpoint). The others read the tracker cut to what
 *  they use (SLICED); a lite view falls back to the whole tracker only while the overview is not built. */
const LITE = new Set(["rivals", "clients"]);
const SLICED = new Set(["changed", "map", "deals"]);

export default function Competitors({ canCampaign = false }: { canCampaign?: boolean }) {
  const { view = "rivals", key } = useParams();
  const isRival = view === "rival";
  const ov = useOverview(!isRival);
  const rv = useRival(key, isRival);
  const built = ov.o?.status === "ready" && ov.o.overview;
  // The whole tracker only where a view needs it, or while the overview is not built yet (the first minutes after a deploy) or failed.
  const needFull = !isRival && (!LITE.has(view) || !!ov.err || (ov.o != null && !built));
  const { d, err, reload } = useCompetitors(needFull, SLICED.has(view) ? view : undefined);
  // After a change, everything reloads: a tracker already fetched is fetched again the next time a view needs it.
  const reloadAll = () => { ov.reload(); reload(); rv.reload(); };
  const [fresh, refreshFresh] = useFresh(reloadAll, isRival ? key : undefined);
  useEffect(() => { centreOpenTabs(); }, [view, d, ov.o]);
  if (view === "profile") return <Navigate to={key ? `/competitors/rival/${key}?tab=facts` : "/competitors/rivals?tab=all"} replace />;
  if (view === "deal") return <Navigate to={key ? `/competitors/deals/${key}` : "/competitors/deals"} replace />;
  if (MOVED[view]) return <Navigate to={MOVED[view]} replace />;
  if (!["rivals", "rival", "changed", "clients", "deals", "map"].includes(view)) return <Navigate to="/competitors/rivals" replace />;
  let head: { firms: number; moves: number; matter: number; seedAsOf?: string; manage: boolean };
  let home: Home;
  let ctx: Ctx | null = null;
  if (isRival) {
    const none = <div className="ct ct-seller"><div className="empty"><b>{tr("No such firm")}</b><Link to="/competitors/rivals">{tr("All rivals")}</Link></div></div>;
    if (rv.err) return (rv.err as { status?: number }).status === 404 ? none : <Err e={rv.err} onRetry={rv.reload} />;
    if (!rv.d) return <Skeleton rows={6} />;
    const all: Comp[] = [rv.d.us, ...rv.d.competitors];
    const c = all.find((x) => x.key === key);
    if (!c) return none;
    return <div className="ct ct-seller"><RivalPage c={c} d={rv.d} all={all} byKey={Object.fromEntries(all.map((x) => [x.key, x]))} reload={reloadAll}
      asOf={rv.d.asOf as string} fresh={fresh} refreshFresh={refreshFresh} /></div>;
  }
  if (needFull) {
    if (err) return <Err e={err} onRetry={reload} />;
    if (!d) return <Skeleton rows={6} />;
    if (d.empty) return <div className="empty"><b>{tr("No competitors loaded yet")}</b>{tr("The research seed loads when the server starts (ri seed). Ask an administrator to run it.")}</div>;
    const all: Comp[] = [d.us, ...d.competitors];
    const byKey: Record<string, Comp> = Object.fromEntries(all.map((c) => [c.key, c]));
    ctx = { d, all, byKey, reload, asOf: d.asOf as string, fresh, refreshFresh };
    home = homeFromTracker(d);
    head = { firms: home.firms, moves: d.competitors.reduce((n: number, c: Comp) => n + c.moves.length, 0), matter: home.matter, seedAsOf: d.seedAsOf, manage: home.canManage };
  } else {
    if (!ov.o) return <Skeleton rows={6} />;
    home = homeFromOverview(ov.o);
    head = { firms: home.firms, moves: ov.o.overview.moves.total, matter: home.matter, seedAsOf: ov.o.overview.seedAsOf, manage: home.canManage };
  }
  const sellerTab = ([k, l]: [string, string]) => <Link key={k} to={`/competitors/${k}`} className={k === view ? "active" : undefined} aria-current={k === view ? "page" : undefined}>{tr(l)}</Link>;
  return (
    <div className="ct ct-seller">
      <div className="ct-shead">
        <div><h1>{tr("Competitors")}</h1>
          <p className="ct-lede">{tr("We track {} rivals and have recorded {} of their moves.", head.firms, head.moves)}{" "}
            <b>{tr("Only the {} that change something for us are shown first;", head.matter)}</b>{" "}{tr("homepage edits and press mentions stay in the archive.")}</p></div>
        <Link to="/market" className="ct-analysis">{tr("Market trends")} →</Link>
      </div>
      <nav className="ct-stabs" aria-label={tr("Views")}>{SELLER.map(sellerTab)}</nav>
      {view === "rivals" && <RivalsHome home={home} reload={reloadAll} />}
      {view === "changed" && ctx && <WhatChanged {...ctx} />}
      {view === "clients" && <CompetitorClients canCampaign={canCampaign} />}
      {view === "deals" && ctx && <InDeals {...ctx} picked={key} />}
      {view === "map" && ctx && <MarketMap {...ctx} />}
      {(view === "rivals" || view === "map") && <FreshStrip f={fresh} manage={head.manage} />}
      <p className="ct-foot small muted">{tr("Research seed from public sources ({}): company sites, registry filings, ITwiz BEST100, Clutch, press and buyer studies. Scores, tiers and map placements are judgements and are labelled as such.", fmtD(head.seedAsOf))}</p>
    </div>
  );
}

export type Ctx = { d: any; all: Comp[]; byKey: Record<string, Comp>; reload: () => void; asOf: string; fresh?: Fresh | null; refreshFresh?: () => void };
const ProfileLink = ({ c, children }: { c: Comp; children?: ReactNode }) => <Link to={`/competitors/rival/${c.key}`}>{children ?? c.name}</Link>;

/* ------------------------------------------------------------------ the seller's views (docs/reviews/usability-review-2026-12-05.md, 3.4)
   Five tabs: Rivals (what changed that matters, who we meet, the price check, our record), What changed, Their clients, In our deals
   (one deal's rivals, and the record of who we met) and Market map (positions, side by side, pressure, where we stand). Each rival opens
   one page with tabs: battlecard, facts, moves, their clients, our record. */
const SELLER: [string, string][] = [["rivals", "Rivals"], ["changed", "What changed"], ["clients", "Their clients"], ["deals", "In our deals"], ["map", "Market map"]];
const CHANGED_MONTHS = 3;
const MATTERS = 2;                       // a move of medium or high impact changes something for us
const newest = (a: Move, b: Move) => String(b.date).localeCompare(String(a.date));
/** The smallest project a firm takes, from Clutch ("$25,000+"), as a number; null when Clutch has no figure. */
function minOf(s?: string | null): number | null {
  const m = String(s ?? "").match(/\$\s?([\d,]+)/);
  return m ? Number(m[1].replace(/,/g, "")) : null;
}
const minJob = (c: Comp): number | null => minOf(c?.clutch?.min);
const usd = (n: number | null) => (n == null ? "–" : n >= 1000 ? `$${Math.round(n / 1000)}k` : `$${n}`);
const known = (f: any) => Boolean(f && f.value != null && f.value !== "" && !/^(not found|add from)/i.test(String(f.value)));
/** Headcount in a few characters ("250+", "~200") for tables and figures; the sourced sentence stays in Facts. */
function people(c: Comp): string {
  if (!known(c.headcount)) return "–";
  const v = String(c.headcount.value).trim();
  const m = v.match(/\d{1,3}(?:,\d{3})*(?:\s?[-–]\s?\d{1,3}(?:,\d{3})*|\+)?/);
  if (m && (m.index ?? 99) < 25) return (/^(about|around|nearly|just over|over|roughly|ok\.|około|ponad|prawie)/i.test(v) ? "~" : "") + m[0].replace(/\s/g, "");
  return c.headcount.n ? `~${c.headcount.n.toLocaleString()}` : "–";
}
const city = (hq?: string) => String(hq || "").split(/[,(]| with /)[0].trim();
/** Revenue direction in a few words: "↓ revenue −14%" when the source gives a percentage, else the direction alone. */
function trendLine(c: Comp): { text: string; dir: string } {
  const t = c.revenue?.trend;
  const pct = String(c.revenue?.value ?? "").match(/\b(up|down)\s+(?:about\s+)?(\d+(?:\.\d+)?)\s?%/i);
  if (pct) return pct[1].toLowerCase() === "up" ? { text: tr("↑ revenue +{}%", pct[2]), dir: "up" } : { text: tr("↓ revenue −{}%", pct[2]), dir: "down" };
  if (t === "up") return { text: tr("↑ revenue growing"), dir: "up" };
  if (t === "down") return { text: tr("↓ revenue falling"), dir: "down" };
  if (t === "flat") return { text: tr("→ revenue flat"), dir: "flat" };
  return { text: tr("trend unknown"), dir: "none" };
}
/** What a seller can do about a move, by its kind: a rival in trouble means their clients; a price change means the price; the rest, the battlecard. */
function moveAction(m: { type: string }, key: string): { label: string; to: string } {
  if (["leadership", "capital", "ma_sold", "hiring"].includes(m.type)) return { label: tr("See their clients we could reach"), to: `/competitors/rival/${key}?tab=clients` };
  if (m.type === "pricing" || m.type === "results") return { label: tr("Compare their price and size with ours"), to: `/competitors/rival/${key}?tab=facts` };
  return { label: tr("Open the battlecard"), to: `/competitors/rival/${key}` };
}

/* ------------------------------------------------------------------ the Competitors home
   Read from the precomputed overview and the paginated list (GET /api/competitors/overview, /list, /record; ri/competitor_readmodel.py), so
   the landing view does not fetch the whole tracker. Before the first build after a deploy it is filled from the tracker instead. */
type Row = { key: string; name: string; tier: number; overlap?: number | null; hq?: string | null; oneLiner?: string | null; headcount?: any; revenue?: any;
  clutch?: { rating?: number; reviews?: number; min?: string; rate?: string } | null; latestMatter?: { date: string; headline: string } | null };
type ForUs = { id: string; competitor: string; competitorName: string; date: string; type: string; headline: string; sowhat: string; impact: number };
type Price = { us: { min?: string; rate?: string }; firms: { key: string; name: string; tier: number; min?: string; rate?: string }[] };
type OurRec = { byCompetitor: Record<string, { met: number; won: number; lost: number; win_rate: number | null }>; names: Record<string, string>; can?: { record?: boolean } };
type Home = { firms: number; matter: number; forUs: ForUs[]; moveTypes: Record<string, { label: string }>; price: Price; canManage: boolean;
  rows?: Row[]; record?: OurRec };                    // both only when filled from the tracker; else loaded page by page

const rowOf = (c: Comp): Row => ({ key: c.key, name: c.name, tier: c.tier, overlap: c.overlap?.total, hq: c.hq, oneLiner: c.oneLiner, headcount: c.headcount,
  revenue: c.revenue, clutch: c.clutch, latestMatter: c.moves.filter((m: Move) => m.impact >= MATTERS).sort(newest)[0] ?? null });

/** A row of the precomputed list (ri/competitor_readmodel.py `_item`) in the same shape. */
const rowOfItem = (i: any): Row => ({ key: i.key, name: i.name, tier: i.tier, overlap: i.overlap, hq: i.hq, oneLiner: i.oneLiner, headcount: i.headcount,
  revenue: i.revenue, clutch: i.clutch, latestMatter: i.moves?.latestMatter ?? null });

function homeFromTracker(d: any): Home {
  const moves = d.competitors.flatMap((c: Comp) => c.moves.map((m: Move) => ({ ...m, competitor: c.key, competitorName: c.name })));
  const close = d.competitors.filter((c: Comp) => c.tier === 1 || c.tier === 2);
  return {
    firms: d.competitors.length, matter: moves.filter((m: Move) => m.impact >= MATTERS).length,
    forUs: moves.filter((m: Move) => m.impact >= MATTERS && m.sowhat).sort(newest).slice(0, 3), moveTypes: d.moveTypes || {},
    price: { us: { min: d.us.clutch?.min, rate: d.us.clutch?.rate }, firms: close.map((c: Comp) => ({ key: c.key, name: c.name, tier: c.tier, min: c.clutch?.min, rate: c.clutch?.rate })) },
    canManage: !!d.can?.manage, rows: d.competitors.map(rowOf),
    record: { byCompetitor: d.headToHead?.by_competitor || {}, names: Object.fromEntries(d.competitors.map((c: Comp) => [c.key, c.name])), can: d.can },
  };
}
function homeFromOverview(o: any): Home {
  const x = o.overview;
  return { firms: x.firms, matter: x.moves.matter, forUs: x.forUs || [], moveTypes: x.moveTypes || {}, price: x.price || { us: {}, firms: [] }, canManage: !!o.can?.manage };
}

const PAGE = 50;
/** One tab of rivals, tier then closest overlap first: from the tracker when it is loaded, else from the list endpoint, PAGE at a time. */
function useRows(tab: "closest" | "next" | "all", home: Home): { rows: Row[] | null; total: number; more: (() => void) | null; err: unknown } {
  const lang = useLanguage();
  const [st, setSt] = useState<{ rows: Row[] | null; total: number; next: string | null; err: unknown }>({ rows: null, total: 0, next: null, err: null });
  const tier = tab === "closest" ? 1 : tab === "next" ? 2 : null;
  const load = (cursor: string | null) => api<{ items: any[]; total: number; nextCursor: string | null }>(`/api/competitors/list?sort=overlap&limit=${PAGE}&lang=${lang}`
    + `${tier ? `&tier=${tier}` : ""}${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ""}`)
    .then((r) => setSt((x) => ({ rows: [...(cursor ? x.rows ?? [] : []), ...r.items.map(rowOfItem)], total: r.total, next: r.nextCursor, err: null })))
    .catch((e) => setSt((x) => ({ ...x, err: e })));
  useEffect(() => { if (home.rows) return; setSt({ rows: null, total: 0, next: null, err: null }); void load(null); }, [tab, lang, !home.rows]);   // eslint-disable-line react-hooks/exhaustive-deps
  if (home.rows) {
    const rows = home.rows.filter((c) => !tier || c.tier === tier)
      .sort((a, b) => a.tier - b.tier || (b.overlap ?? 0) - (a.overlap ?? 0) || a.name.toLowerCase().localeCompare(b.name.toLowerCase()) || a.key.localeCompare(b.key));
    return { rows, total: rows.length, more: null, err: null };
  }
  return { rows: st.rows, total: st.total, more: st.next ? () => void load(st.next) : null, err: st.err };
}

/** The Competitors home: the moves that change something for us, who we meet most, the price check and our record against them. */
function RivalsHome({ home, reload }: { home: Home; reload: () => void }) {
  const [params, setParams] = useSearchParams();
  const tab = (params.get("tab") as "closest" | "next" | "all") || "closest";
  const { rows, total, more, err } = useRows(tab, home);
  const TABS: [string, string][] = [["closest", tr("Closest")], ["next", tr("Next closest")], ["all", tr("All {}", home.firms)]];
  const row = (c: Row) => {
    const m = c.latestMatter;
    const t = trendLine(c);
    const cl = c.clutch || {};
    return <li key={c.key}><Link to={`/competitors/rival/${c.key}`} className="rh-row">
      <span className="rh-c rh-name"><b>{c.name}</b><span>{city(c.hq ?? undefined)}{tab === "all" && c.tier ? ` · T${c.tier}` : ""}</span></span>
      <span className="rh-c rh-wins"><span className="rh-one">{c.oneLiner}</span>{m && <span className="rh-latest">{m.headline} · {fmtD(m.date)}</span>}</span>
      <span className="rh-c rh-size"><b title={known(c.headcount) ? String(c.headcount.value) : undefined}>{people(c)}</b><span className={`rh-trend ${t.dir}`}>{t.text}</span></span>
      <span className="rh-c rh-clutch"><b>{cl.rating ?? "–"}</b><span>{cl.reviews ? tr("{} reviews", cl.reviews) : tr("no reviews")}</span></span>
      <span className="rh-c rh-min"><b>{usd(minOf(cl.min))}</b><span className="rh-mlabel">{tr("smallest job")}</span></span>
    </Link></li>;
  };
  return <>
    <section className="rh-moves" aria-labelledby="rh-moves-h">
      <div className="rh-h"><h2 id="rh-moves-h">{tr("What changed, and what it means for us")}</h2>
        <Link to="/competitors/changed?period=all">{tr("All {} moves that matter", home.matter)} →</Link></div>
      {home.forUs.length === 0 ? <p className="muted">{tr("No move with an impact on us has been confirmed yet.")}</p>
        : <div className="rh-cards">{home.forUs.map((m) => { const act = moveAction(m, m.competitor); return <article key={m.id} className={`rh-card imp${m.impact}`}>
          <p className="rh-card-top"><span className="rh-type">{tr(home.moveTypes[m.type]?.label || m.type)}</span><Link to={`/competitors/rival/${m.competitor}`}><b>{m.competitorName}</b></Link>
            <span className="rh-when">{fmtD(m.date)}</span></p>
          <h3>{m.headline}</h3>
          <div className="rh-forus"><span>{tr("For us")}</span><p>{m.sowhat}</p></div>
          <Link className="rh-act" to={act.to}>{act.label} →</Link>
        </article>; })}</div>}
    </section>
    <div className="rh-grid">
      <section className="rh-rivals" aria-labelledby="rh-rivals-h">
        <div className="rh-h"><h2 id="rh-rivals-h">{tr("Who we meet most")}</h2>
          <div className="rh-tabs" role="group" aria-label={tr("Which rivals")}>{TABS.map(([k, l]) => <button key={k} type="button" aria-pressed={tab === k}
            onClick={() => setParams(k === "closest" ? {} : { tab: k }, { replace: true })}>{l}</button>)}</div></div>
        <div className="rh-table">
          <div className="rh-cols" aria-hidden="true"><span>{tr("Rival")}</span><span>{tr("Where they win")}</span><span>{tr("Size")}</span><span>{tr("Clutch")}</span><span>{tr("Smallest job")}</span></div>
          {err && !rows ? <p className="small muted">{tr("Could not load the rivals.")}</p> : !rows ? <Skeleton rows={4} />
            : <ul className="rh-list" aria-label={tr("Rivals")}>{rows.map(row)}</ul>}
          {rows && more && <button type="button" className="ct-addbtn rh-more-btn" onClick={more}>{tr("Show more ({} of {})", rows.length, total)}</button>}
          <p className="rh-foot">{tr("Each row opens the rival page: battlecard, facts with sources, moves, their clients and our record.")}</p>
        </div>
        {tab === "all" && home.canManage && <AddFirm reload={reload} />}
      </section>
      <aside className="rh-side">
        <PriceCheck price={home.price} />
        <OurRecord rec={home.record} />
      </aside>
    </div>
  </>;
}

/** Price check: the smallest project the closest rivals take on Clutch, as columns; our own column marked. */
function PriceCheck({ price }: { price: Price }) {
  const priced = price.firms.map((f) => ({ name: f.name, v: minOf(f.min) })).filter((x) => x.v != null) as { name: string; v: number }[];
  const ours = minOf(price.us.min);
  if (priced.length < 3) return null;
  const cap = 100_000;
  const bins = [...new Set([...priced.map((x) => Math.min(x.v, cap)), ...(ours != null ? [Math.min(ours, cap)] : [])])].sort((a, b) => a - b);
  const cols = bins.map((b) => ({ b, who: priced.filter((x) => Math.min(x.v, cap) === b).map((x) => x.name), us: ours != null && Math.min(ours, cap) === b }));
  const top = Math.max(...cols.map((x) => x.who.length), 1);
  const above = ours == null ? 0 : priced.filter((x) => x.v > ours).length;
  const perHour = (r?: string) => String(r ?? "").replace(/\/hr?$/, "");          // "$50–99/hr" (or "/h" in Polish) -> "$50–99"
  const ourRate = perHour(price.us.rate);
  const sameRate = ourRate ? price.firms.filter((f) => perHour(f.rate) === ourRate).length : 0;
  const label = (b: number) => (b >= cap ? `${usd(cap)}+` : usd(b));
  return <section className="rh-box" aria-labelledby="rh-price-h">
    <h2 id="rh-price-h">{tr("Price check")}</h2>
    <p className="rh-note">{tr("Smallest project the {} closest rivals take, from Clutch.", priced.length)}{sameRate > 0 && <> {tr("{} of them charge {} an hour, as we do.", sameRate, ourRate)}</>}</p>
    <div className="pc-plot" role="img" aria-label={cols.map((x) => tr("{}: {} rivals", label(x.b), x.who.length) + (x.us ? ` (${tr("us")})` : "")).join(", ")}>
      {cols.map((x) => <div key={x.b} className={`pc-col${x.us ? " is-us" : ""}`} tabIndex={0} role="img" aria-label={`${label(x.b)}: ${x.who.join(", ") || tr("no rival")}${x.us ? `, ${tr("and us")}` : ""}`}>
        <span className="pc-n">{x.who.length}</span>
        <i style={{ height: `${Math.max(3, (x.who.length / top) * 100)}%` }} />
        <span className="pc-tip" role="tooltip">{x.who.length ? x.who.join(", ") : tr("No rival")}{x.us ? ` · ${tr("and us")}` : ""}</span>
      </div>)}
    </div>
    <div className="pc-axis" aria-hidden="true">{cols.map((x) => <span key={x.b} className={x.us ? "is-us" : undefined}>{label(x.b)}{x.us && <small>{tr("us")}</small>}</span>)}</div>
    {ours != null && <p className="rh-say"><b>{tr("We start at {}.", usd(ours))}</b> {tr("{} of them only take larger projects: a small first project is our easiest way in.", above)}</p>}
  </section>;
}

/** Our record against them: wins and losses by rival once deals name them; until then, the one step that starts it. `rec` absent: loaded here
 *  (GET /api/competitors/record, counts only). */
function OurRecord({ rec: given }: { rec?: OurRec }) {
  const [got, setGot] = useState<OurRec | null>(null);
  useEffect(() => { if (!given) api<OurRec>("/api/competitors/record").then(setGot).catch(() => setGot({ byCompetitor: {}, names: {} })); }, [given]);
  const rec = given ?? got;
  if (!rec) return <section className="rh-box"><h2>{tr("Our record against them")}</h2><Skeleton rows={2} /></section>;
  const rows = Object.entries(rec.byCompetitor).filter(([k]) => rec.names[k]).sort((a, b) => b[1].met - a[1].met).slice(0, 6);
  return <section className="rh-box" aria-labelledby="rh-rec-h">
    <h2 id="rh-rec-h">{tr("Our record against them")}</h2>
    {rows.length === 0 ? <>
      <p className="rh-note">{tr("No deal names a rival yet, so we cannot say who we beat. One step per deal (“who else is in this?”) turns this into win rates by rival.")}</p>
      {rec.can?.record && <Link className="btn rh-cta" to="/competitors/deals?mode=record">{tr("Name rivals in open deals")}</Link>}
    </> : <>
      <ul className="rh-rec">{rows.map(([k, x]) => <li key={k}><Link to={`/competitors/rival/${k}?tab=record`}>{rec.names[k]}</Link>
        <span>{tr("{} won · {} lost", x.won, x.lost)}{x.win_rate != null ? ` · ${Math.round(x.win_rate * 100)}%` : ""}</span></li>)}</ul>
      <Link className="rh-more" to="/competitors/deals?mode=record">{tr("Record and results")} →</Link>
    </>}
  </section>;
}

/* ------------------------------------------------------------------ the rival page: one firm, five tabs */
type RivalTab = "card" | "facts" | "moves" | "clients" | "record";
function RivalPage({ c, d, asOf, reload, fresh, refreshFresh }: Ctx & { c: Comp }) {
  const [params, setParams] = useSearchParams();
  const us = d.us;
  const isUs = c.tier === 0;
  const tab: RivalTab = isUs ? "facts" : ((params.get("tab") as RivalTab) || "card");
  const moves: Move[] = c.moves.slice().sort(newest);
  const TABS: [RivalTab, string][] = [["card", tr("Battlecard")], ["facts", tr("Facts")], ["moves", tr("Moves · {}", moves.length)],
    ["clients", c.clients?.length ? tr("Their clients · {}", c.clients.length) : tr("Their clients")], ["record", tr("Our record")]];
  const ratio = c.headcount?.n && us.headcount?.n ? c.headcount.n / us.headcount.n : null;
  const size = ratio == null ? "" : ratio >= 1.8 ? tr("{} times us", Math.round(ratio)) : ratio <= 0.6 ? tr("smaller than us") : tr("about our size");
  const t = trendLine(c);
  const rev = known(c.revenue) ? String(c.revenue.value).split(/\s\(|;/)[0] : tr("Not published");
  const chips = [city(c.hq), tr(TIER[c.tier] || ""), (c.markets || []).join(" · "), ...(c.certs || []).slice(0, 2)].filter(Boolean) as string[];
  return <article className="rp">
    <Link to="/competitors/rivals" className="rp-back">← {tr("Competitors")}</Link>
    {!isUs && <FollowRival firm={c.key} name={c.name} />}
    <header className="rp-head">
      <div className="rp-id">
        <span className="rp-eyebrow">{isUs ? tr("Us") : tr("Rival")}{c.archetype ? ` · ${c.archetype}` : ""}</span>
        <h1>{c.name}</h1>
        <p className="rp-one">{c.oneLiner}</p>
        <ul className="rp-chips">{chips.map((x) => <li key={x}>{x}</li>)}<li><a href={c.url} target="_blank" rel="noopener noreferrer">{host(c.url)} ↗</a></li>
          {!isUs && <li><Link to={`/competitors/map?mode=compare&firms=${c.key}`}>{tr("Compare side by side")}</Link></li>}</ul>
      </div>
      <dl className="rp-figs">
        <div><dt>{tr("People")}</dt><dd><b title={known(c.headcount) ? String(c.headcount.value) : undefined}>{people(c)}</b><span>{isUs ? "" : size}</span></dd></div>
        <div><dt>{tr("Revenue")}</dt><dd><b>{rev}</b><span className={`rh-trend ${t.dir}`}>{t.dir === "none" ? "" : t.text}</span></dd></div>
        <div><dt>{tr("Smallest job")}</dt><dd><b>{usd(minJob(c))}</b><span>{isUs ? tr("on Clutch") : tr("ours: {}", usd(minJob(us)))}</span></dd></div>
      </dl>
    </header>
    {!isUs && <nav className="rp-tabs" aria-label={tr("Rival sections")}>
      {TABS.map(([k, l]) => <Link key={k} to={`?tab=${k}`} replace className={tab === k ? "active" : undefined} aria-current={tab === k ? "page" : undefined}
        onClick={(e) => { e.preventDefault(); setParams(k === "card" ? {} : { tab: k }, { replace: true }); }}>{l}</Link>)}
    </nav>}
    {tab === "card" && <RivalCard c={c} />}
    {tab === "facts" && <RivalFacts c={c} d={d} asOf={asOf} reload={reload} fresh={fresh ?? null} refreshFresh={refreshFresh ?? (() => undefined)} />}
    {tab === "moves" && <CompetitorCards firm={c.key} title="Cards about this firm" />}
    {tab === "moves" && <section className="rp-sec">
      {moves.length === 0 ? <p className="muted">{tr("No dated moves found in the last 18 months.")}</p>
        : <ol className="rp-tl">{moves.map((m) => <li key={m.id} className={`imp${m.impact}`}>
          <span className="rp-tl-when">{fmtD(m.date)}</span><i aria-hidden="true" />
          <div><p className="rp-tl-h"><b>{m.headline}</b> <Imp n={m.impact} /> <span className="ct-chip">{tr(d.moveTypes[m.type]?.label || m.type)}</span>
            {m.auto && <span className="ct-chip ct-auto" title={tr("Published by a fixed rule from an official source; nobody has reviewed it yet")}>{tr("Automatic · not reviewed")}</span>}</p>
            {m.sowhat && <p className="rp-tl-so"><span>{tr("For us:")}</span> {m.sowhat}</p>}
            {m.detail && <details className="ct-det"><summary>{tr("Details")}</summary><p className="small">{m.detail}</p></details>}
            <Src f={{ source: m.source, grade: m.grade }} asOf={asOf} /></div>
        </li>)}</ol>}
      <SuggestMove c={c} d={d} reload={reload} />
    </section>}
    {tab === "clients" && <RivalClients c={c} />}
    {tab === "record" && <section className="rp-sec">{c.h2h?.met
      ? <div className="rp-rec">
          <div><span>{tr("Deals met")}</span><b>{c.h2h.met}</b></div><div><span>{tr("Won")}</span><b>{c.h2h.won}</b></div><div><span>{tr("Lost")}</span><b>{c.h2h.lost}</b></div>
          <div><span>{tr("Win rate")}</span><b>{c.h2h.win_rate == null ? "–" : `${Math.round(c.h2h.win_rate * 100)}%`}</b>
            {c.h2h.win_rate == null && <small>{tr("Shows after {} decided deals", d.headToHead?.min_decided ?? 5)}</small>}</div>
        </div>
      : <div className="rp-empty"><h2>{tr("No deals against {} recorded yet", c.name)}</h2>
          <p>{tr("Once deals name the rivals we meet, this tab shows wins and losses against them and the reasons buyers gave.")}</p>
          {d.can?.record && <Link className="btn" to="/competitors/deals?mode=record">{tr("Name rivals in open deals")}</Link>}</div>}
    </section>}
  </article>;
}

/** The battlecard: what to say, how we win, what to leave with the buyer, where they are strong and weak. */
function RivalCard({ c }: { c: Comp }) {
  const list = (a: string[] | undefined, quote = false) => (a && a.length ? <ul className="ct-ul">{a.map((x, i) => <li key={i}>{quote ? `“${x}”` : x}</li>)}</ul>
    : <p className="small muted">{tr("Not enough evidence yet.")}</p>);
  return <section className="rp-sec rp-card">
    {c.quickDismiss && <div className="bc-say"><div className="ct-label">{tr("If the buyer mentions them, say")}</div><p>{c.quickDismiss}</p></div>}
    <div className="rp-card-grid">
      <section className="q-win"><h2>{tr("How we win")}</h2>{c.howWeWin?.length ? <ol className="ct-ul">{c.howWeWin.map((x: string, i: number) => <li key={i}>{x}</li>)}</ol> : list(c.howWeWin)}</section>
      <section className="q-ask"><h2>{tr("Questions to leave with the buyer")}</h2>{list(c.questions, true)}</section>
      <section className="q-strong"><h2>{tr("Where they are strong")}</h2>{list(c.strengths)}</section>
      <section className="q-weak"><h2>{tr("Weak spots")}</h2>{list(c.weaknesses)}</section>
    </div>
    <div className="rp-card-foot">
      <p className="ct-note">{tr("Internal draft for sellers. Before any of this reaches a prospect, check it against the brand claims register: only cleared claims, no client names, no unapproved numbers.")}</p>
      <button type="button" className="btn" onClick={() => window.print()}>{tr("Print")}</button>
    </div>
  </section>;
}

/** Facts: every value with its grade, source and date; then how the firm overlaps with us, what it sells, and how it is tracked. */
function RivalFacts({ c, d, asOf, reload, fresh, refreshFresh }: { c: Comp; d: any; asOf: string; reload: () => void; fresh: Fresh | null; refreshFresh: () => void }) {
  const cl = c.clutch;
  const rows: [string, any][] = [
    ["People", c.headcount], ["Revenue", c.revenue], ["Ownership", c.ownership],
    ["Price", cl ? { value: [cl.rate, minJob(c) != null ? tr("smallest project {}", usd(minJob(c))) : null].filter(Boolean).join("; ") || null, source: cl.source, asOf: cl.asOf, grade: cl.grade } : null],
    ["Reviews", cl ? { value: cl.rating != null ? tr("{} from {} reviews", cl.rating, cl.reviews ?? 0) + (c.reviewsGained ? ` (${tr("{}{} since {}", c.reviewsGained.n >= 0 ? "+" : "", c.reviewsGained.n, c.reviewsGained.since)})` : "") : null,
      source: cl.source, asOf: cl.asOf, grade: cl.grade } : null],
    ["AI offer", c.ai], ["Finance", c.fs ? { ...c.fs, value: c.fs.note } : null], ["Homepage headline", c.hero?.value ? { ...c.hero, value: `“${c.hero.value}”` } : null],
    ["Open roles on justjoin.it", c.jobs], ...(c.roleMix ? [["Roles on their own job system", c.roleMix] as [string, any]] : []), ...(c.aws ? [["AWS partner", c.aws] as [string, any]] : []),
  ];
  return <section className="rp-sec">
    {c.tier !== 0 && <FreshBadge c={c} f={fresh} refresh={refreshFresh} />}
    <dl className="rp-facts">{rows.map(([k, f]) => <div key={k}>
      <dt>{tr(k)}</dt><dd className="fv"><Val f={f} /></dd><dd className="fs"><Src f={f} asOf={asOf} /></dd>
    </div>)}
      <div><dt>{tr("Founded")}</dt><dd className="fv">{c.founded || <span className="muted">{tr("Not found")}</span>}</dd><dd className="fs" /></div>
      <div><dt>{tr("Offices")}</dt><dd className="fv">{c.offices || c.hq || <span className="muted">{tr("Not found")}</span>}</dd><dd className="fs" /></div>
    </dl>
    <p className="xs muted rp-legend"><span><i className="ct-gr official" />{tr("Official: their own site or filing")}</span>
      <span><i className="ct-gr reported" />{tr("Reported: press, rankings, review sites")}</span><span><i className="ct-gr estimate" />{tr("Estimate: our judgement")}</span>
      <span className="ct-age stale">{tr("older than 18 months")}</span></p>
    {c.tier !== 0 && <CompetitorFinancials firm={c.key} canManage={!!d.can?.manage} />}
    {c.tier !== 0 && <FactHistory firm={c.key} />}
    {c.tier !== 0 && <Adverts firm={c.key} />}
    {c.overlap && <div className="card"><div className="ct-row spread"><h3 className="ct-h">{tr("Overlap with us")}</h3>{c.history && <Spark h={c.history} />}</div>
      <Overlap o={c.overlap} big />{c.relevance && <p className="small muted">{c.relevance}</p>}
      {c.tierWhy && <details className="ct-det"><summary>{tr("Why this tier")}</summary><p className="small">{c.tierWhy}</p></details>}<MoverChip c={c} /></div>}
    <div className="ct-g2">
      <div className="card"><h3 className="ct-h">{tr("Offer")}</h3>
        <div className="ct-label">{tr("Services")}</div><Chips a={c.services} />
        <div className="ct-label">{tr("Engagement models")}</div><Chips a={c.models} />
        {c.entryOffer && <><div className="ct-label">{tr("First step they sell")}</div><p className="small">{c.entryOffer}</p></>}
        <div className="ct-label">{tr("AI")} <Meter n={c.ai?.score ?? 0} /></div></div>
      <div className="card"><h3 className="ct-h">{tr("Focus")}</h3>
        <div className="ct-label">{tr("Financial services")} <Meter n={c.fs?.score ?? 0} /></div>
        <div className="ct-label mt-2">{tr("Markets")}</div><Markets c={c} />
        <div className="ct-label">{tr("Certifications and partners")}</div><Chips a={c.certs} /></div>
    </div>
    {c.tier !== 0 && <Tracking c={c} />}
    {c.tier !== 0 && <Certificates c={c} d={d} reload={reload} />}
    {d.can?.manage && c.tier !== 0 && <EditFacts c={c} reload={reload} />}
    {c.edited_by && <p className="xs muted">{tr("Last changed by {}", c.edited_by)}</p>}
  </section>;
}

/** Their clients: who they name in public, what they build for them, and where we meet them (our accounts, public contracts). */
function RivalClients({ c }: { c: Comp }) {
  const [pres, setPres] = useState<any>(null);
  useEffect(() => { api(`/api/competitors/${c.key}/presence`).then(setPres).catch(() => setPres({ error: true })); }, [c.key]);
  return <section className="rp-sec">
    <p className="rp-intro">{tr("Clients they name in public. A client of theirs we already know is the warmest way in.")}</p>
    {c.clients?.length ? <ul className="rp-clients">{c.clients.map((x: string) => <li key={x}>{x}</li>)}</ul> : <p className="small muted">{tr("They name no clients in public.")}</p>}
    <div className="card"><h3 className="ct-h">{tr("Where we meet them")}</h3>
      {!pres ? <Skeleton rows={2} /> : pres.error ? <p className="small muted">{tr("Could not load this list.")}</p> : <>
        <p className="xs muted">{tr("Accounts you can see where account research names them as a supplier, and public IT contracts they won (TED award notices).")}</p>
        {pres.accounts.length === 0 && pres.awards.length === 0 && <p className="small muted">{tr("Not seen at any of your accounts or in public contract awards yet. This fills in as account research runs.")}</p>}
        {pres.accounts.length > 0 && <div className="ct-scroll"><table className="ct-data"><thead><tr><th>{tr("Account")}</th><th>{tr("Relationship")}</th><th>{tr("Evidence")}</th></tr></thead><tbody>
          {pres.accounts.map((a: any) => <tr key={a.organization_id}><td><Link to={`/accounts/${a.organization_id}`}>{a.name}</Link></td><td className="small">{a.relationship}{a.role ? ` · ${a.role}` : ""}</td>
            <td className="small">{a.quote ? <q>{a.quote}</q> : null} {a.source && <a href={a.source} target="_blank" rel="noopener noreferrer">{host(a.source)}</a>} {a.date && <span className="ct-age">{fmtD(a.date)}</span>}</td></tr>)}</tbody></table></div>}
        {pres.awards.length > 0 && <div className="ct-scroll"><table className="ct-data mt-2"><thead><tr><th>{tr("Public award")}</th><th>{tr("Awarded")}</th><th>{tr("Expected end")}</th></tr></thead><tbody>
          {pres.awards.slice(0, 20).map((a: any) => <tr key={a.notice_id}><td className="small">{a.url ? <a href={a.url} target="_blank" rel="noopener noreferrer">{a.buyer}</a> : a.buyer} ({a.country})</td><td className="small">{fmtD(a.awarded_on)}</td>
            <td className="small">{fmtD(a.expected_end)}{a.end_basis === "assumed" ? ` (${tr("estimate")})` : ""}</td></tr>)}</tbody></table></div>}
      </>}
    </div>
    <WhatTheyBuild c={c} />
    <Axes c={c} />
  </section>;
}

/** What changed: dated moves, newest first. The last three months by default; every move on request; small moves only when asked. */
function WhatChanged({ d, asOf }: Ctx) {
  const [params, setParams] = useSearchParams();
  const allTime = params.get("period") === "all";
  const [small, setSmall] = useState(false);
  const today = new Date().toISOString().slice(0, 10);
  const pool = d.competitors.flatMap((c: Comp) => c.moves.map((m: Move) => ({ ...m, c })))
    .filter((m: any) => allTime || ((m.c.tier === 1 || m.c.tier === 2) && (monthsOld(m.date, today) ?? 99) <= CHANGED_MONTHS));
  const shown = pool.filter((m: any) => small || m.impact >= MATTERS).sort(newest);
  const hidden = pool.length - pool.filter((m: any) => m.impact >= MATTERS).length;
  return <section className="wc">
    <CompetitorCards />
    <div className="rh-tabs wc-period" role="group" aria-label={tr("Period")}>
      <button type="button" aria-pressed={!allTime} onClick={() => setParams({}, { replace: true })}>{tr("Last three months, closest rivals")}</button>
      <button type="button" aria-pressed={allTime} onClick={() => setParams({ period: "all" }, { replace: true })}>{tr("Every rival, every date")}</button>
    </div>
    {allTime && <div className="card"><h3 className="ct-h">{tr("Who is moving")}</h3><Momentum d={d} limit={12} /></div>}
    {shown.length === 0 ? <p className="muted">{tr("Nothing important changed in the last three months.")}</p>
      : <ul className="wc-list">{shown.map((m: any) => <li key={m.id} className={m.impact === 3 ? "is-high" : undefined}>
        <span className="rv-date">{fmtD(m.date)}</span>
        <div><Link to={`/competitors/rival/${m.c.key}`}><b>{m.c.name}</b></Link>{m.impact === 3 && <span className="wc-high">{tr("High impact")}</span>}
          <span className="ct-chip">{tr(d.moveTypes[m.type]?.label || m.type)}</span>
          <p className="wc-what">{m.headline}</p>{m.sowhat && <p className="small"><b>{tr("For us:")}</b> {m.sowhat}</p>}
          <Src f={{ source: m.source, grade: m.grade }} asOf={asOf} /></div></li>)}</ul>}
    {hidden > 0 && <button type="button" className="ct-more" aria-expanded={small} onClick={() => setSmall((v) => !v)}>
      {small ? tr("Hide small moves") : tr("Show {} small moves too", hidden)}</button>}
  </section>;
}

/** Market map: one place for the analysis views. Positions (the map), side by side, who is under pressure, and where we stand. */
const MAP_MODES: [string, string][] = [["positions", "Positions"], ["compare", "Side by side"], ["pressure", "Under pressure"], ["segments", "Demand and supply"], ["journeys", "Growth journeys"], ["stand", "Where we stand"]];
function MarketMap(ctx: Ctx) {
  const [params, setParams] = useSearchParams();
  const mode = MAP_MODES.some(([k]) => k === params.get("mode")) ? params.get("mode")! : "positions";
  return <section>
    <div className="rh-tabs mm-modes" role="group" aria-label={tr("Map view")}>{MAP_MODES.map(([k, l]) => <button key={k} type="button" aria-pressed={mode === k}
      onClick={() => setParams(k === "positions" ? {} : { mode: k }, { replace: true })}>{tr(l)}</button>)}</div>
    {mode === "positions" && <Landscape {...ctx} />}
    {mode === "compare" && <Compare {...ctx} />}
    {mode === "pressure" && <CompetitorPressure />}
    {mode === "segments" && <MarketSegments />}
    {mode === "journeys" && <GrowthJourneys />}
    {mode === "stand" && <Briefing {...ctx} />}
  </section>;
}

/** In our deals: one deal and the rivals in it, or the record of who we met in which deal and how it ended. */
function InDeals(ctx: Ctx & { picked?: string }) {
  const [params, setParams] = useSearchParams();
  const mode = params.get("mode") === "record" ? "record" : "deal";
  return <section>
    <div className="rh-tabs mm-modes" role="group" aria-label={tr("Deals view")}>
      <button type="button" aria-pressed={mode === "deal"} onClick={() => setParams({}, { replace: true })}>{tr("One deal")}</button>
      <button type="button" aria-pressed={mode === "record"} onClick={() => setParams({ mode: "record" }, { replace: true })}>{tr("Record and results")}</button>
    </div>
    {mode === "deal" ? <DealFocus {...ctx} /> : <HeadToHead {...ctx} />}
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
        {rival && <Link className="ct-kpi2 ct-rival" to={`/competitors/rival/${rival.key}`}>
          <svg viewBox="0 0 64 64" width="72" height="72" aria-hidden="true"><circle cx="32" cy="32" r="26" className="ring-bg" /><circle cx="32" cy="32" r="26" className="ring" strokeDasharray={`${(rival.overlap.total / 100) * 163.4} 163.4`} transform="rotate(-90 32 32)" />
            <text x="32" y="38" textAnchor="middle">{rival.overlap.total}</text></svg>
          <span><span className="ct-label">{tr("Closest rival")}</span><b className="nm">{rival.name}</b><span className="xs">{tr("overlap {} of 100", rival.overlap.total)}</span></span>
        </Link>}
      </div>

      <div className="card ct-card2"><div className="ct-row spread"><h3 className="ct-h2">{tr("Us against the tier 1 median")}</h3><Link className="small" to="/competitors/map?mode=compare">{tr("Go head to head")}</Link></div>
        <p className="xs muted">{tr("Bar length is how far we are from the median of the {} direct competitors. What we are behind on comes first: that is what to fix. Grey rows (size, price, hiring) are not better or worse.", t1.length)}</p>
        <StandGap d={d} />
        <button type="button" className="ct-more" aria-expanded={ranges} onClick={() => setRanges((v) => !v)}>{ranges ? tr("Hide every firm's value") : tr("Show every firm's value")}</button>
        {ranges && <StandRanges d={d} />}
      </div>

      <div className="ct-stack">
        <div className="card ct-card2"><div className="ct-row spread"><h3 className="ct-h2">{tr("Who meets us in a deal")}</h3><Link className="small" to="/competitors/map?mode=compare">{tr("Compare side by side")}</Link></div>
          <div className="ct-olap-keys" aria-hidden="true"><span><i className="k1" />{tr("Same buyers")}</span><span><i className="k2" />{tr("Same way of selling")}</span><span><i className="k3" />{tr("Same markets")}</span><span><i className="k4" />{tr("Similar size")}</span></div>
          <ol className="ct-rank">{t1.map((c: Comp, i: number) => <li key={c.key}>
            <span className={`rk${i === 0 ? " top" : ""}`}>{i + 1}</span>
            <span className="who"><ProfileLink c={c} /><span className="xs muted">{c.archetype}</span></span>
            <Overlap o={c.overlap} />
            <b className="sc">{c.overlap.total}</b>
            <Trend t={c.revenue?.trend} quiet />
          </li>)}</ol>
        </div>
        <div className="card ct-card2"><div className="ct-row spread"><h3 className="ct-h2">{tr("Who is moving")}</h3><Link className="small" to="/competitors/changed?period=all">{tr("All moves")}</Link></div>
          <p className="xs muted">{tr("Every confirmed move in the last 12 months, by month. The firms at the top changed the most.")}</p>
          <Momentum d={d} limit={8} />
        </div>
      </div>

      <div className="card ct-card2"><div className="ct-row spread"><h3 className="ct-h2">{tr("Biggest moves, and what they mean for us")}</h3><Link className="small" to="/competitors/changed?period=all">{tr("All moves")}</Link></div>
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
          <svg viewBox={`0 0 ${W} ${H}`} role="group" aria-label={tr("Positioning map of tracked competitors")}>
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
                <circle className="hit" cx={x} cy={y} r={Math.max(13, r + 4)} tabIndex={0} role={c.tier !== 0 ? "link" : "img"} aria-label={c.tier !== 0 ? tr("{}: open their page", c.name) : c.name} onMouseEnter={() => setTip({ c, x, y })} onFocus={() => setTip({ c, x, y })}
                  onMouseLeave={() => setTip(null)} onBlur={() => setTip(null)} onClick={() => c.tier !== 0 && nav(`/competitors/rival/${c.key}`)} onKeyDown={(e) => { if (e.key === "Enter" && c.tier !== 0) nav(`/competitors/rival/${c.key}`); }} />
              </g>; })}
            {pts.filter(({ c }) => ((c.tier === 1 || names || c.mover?.from) && vis(c)) || c.tier === 0).map(({ c, x, y, r }) => { const right = x > W - R - 150; const dx = (c.tier === 0 ? r + 9 : r + 5);
              return <text key={c.key} className={`nm${c.tier === 0 ? " us" : ""}${c.tier > 1 ? " minor" : ""}`} x={right ? x - dx : x + dx} y={y + 4} textAnchor={right ? "end" : "start"}>{c.name}</text>; })}
          </svg>
          {tip && <div className="ct-tip" style={{ left: `${(tip.x / W) * 100}%`, top: `${(tip.y / H) * 100}%` }}><b>{tip.c.name}</b>{tr(ORIGIN[tip.c.origin])} · {tr(TIER[tip.c.tier])}<br />
            {tr("Financial services {}/10 · Outcomes {}/10", tip.c.pos?.x, tip.c.pos?.y)}<br />{tip.c.headcount?.value || tr("Headcount not found")}<br /><span className="muted">{tip.c.pos?.why}</span></div>}
        </div></div>
        <details className="ct-tbl"><summary>{tr("Show as table")}</summary><div className="ct-scroll"><table className="ct-data"><thead><tr><th>{tr("Company")}</th><th>{tr("Origin")}</th><th>{tr("Tier")}</th><th>{tr("FS focus (0–10)")}</th><th>{tr("Outcome (0–10)")}</th><th>{tr("Headcount")}</th><th>{tr("Why placed here")}</th></tr></thead><tbody>
          {all.map((c) => <tr key={c.key} className={c.tier === 0 ? "us" : ""}><td className="ct-firm">{c.tier === 0 ? c.name : <ProfileLink c={c} />}</td><td>{tr(ORIGIN[c.origin])}</td><td>{c.tier === 0 ? tr("Us") : c.tier}</td><td className="num">{c.pos?.x}</td><td className="num">{c.pos?.y}</td><td>{c.headcount?.value}</td><td className="small">{c.pos?.why}</td></tr>)}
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
  // the firms picked live in the address (?firms=a,b), so a comparison can be shared and a rival's page can open one with that firm in it
  const [params, setParams] = useSearchParams();
  const fromUrl = (params.get("firms") || "").split(",").filter((k) => byKey[k] && byKey[k].tier !== 0).slice(0, 4);
  const pick: string[] = params.has("firms") ? fromUrl : (d.defaultCompare || []);
  const setPick = (next: string[]) => { const p = new URLSearchParams(params); p.set("firms", next.join(",")); setParams(p, { replace: true }); };
  const closest = d.competitors.slice().sort((a: Comp, b: Comp) => b.overlap.total - a.overlap.total)[0];
  const [rival, setRival] = useState<string>(closest?.key || "");
  const [same, setSame] = useState(false); const [full, setFull] = useState(false);
  const cols: Comp[] = [d.us, ...pick.map((k) => byKey[k]).filter(Boolean)];
  // pred: the observation predicate behind the value, so its dated readings open in a drawer beside it (rivals only; our own facts are not read)
  const cell = (f: Fact, c?: Comp, pred?: string) => <div className="ct-cell"><span className="v"><Val f={f} /></span><Src f={f} asOf={asOf} />
    {c && pred && c.tier !== 0 && <EvidenceDrawer firm={c.key} name={c.name} predicate={pred} />}</div>;
  const list = (a?: string[]) => (a && a.length ? <span className="small">{a.join(", ")}</span> : <span className="muted">{tr("Not found")}</span>);
  // [label, render, raw value for "same in every column"]
  const rows: [string, (c: Comp) => ReactNode, ((c: Comp) => string)?][] = [
    ["Origin and HQ", (c) => <><Dot c={c} /> {c.hq}</>], ["Founded", (c) => c.founded, (c) => String(c.founded ?? "")], ["Ownership", (c) => cell(c.ownership, c, "ownership")], ["Headcount", (c) => cell(c.headcount, c, "headcount")],
    ["Revenue", (c) => cell(c.revenue, c, "revenue")], ["Homepage headline", (c) => <div className="ct-cell"><span className="q">{c.hero?.value ? `“${c.hero.value}”` : tr("Not found")}</span><Src f={c.hero} asOf={asOf} />
      {c.tier !== 0 && <EvidenceDrawer firm={c.key} name={c.name} predicate="hero" />}</div>],
    ["In one line", (c) => <span className="small">{c.oneLiner}</span>], ["Archetype", (c) => c.archetype, (c) => String(c.archetype ?? "")],
    ["What they sell", (c) => <span className="small">{(c.offers || []).map((o: string) => tr(OFFERS[o])).join("; ") || tr("Not found")}</span>, (c) => (c.offers || []).slice().sort().join(",")],
    ["Engagement models", (c) => list(c.models), (c) => (c.models || []).slice().sort().join(",")],
    ["AI in the offer", (c) => <div className="ct-cell"><Meter n={c.ai?.score ?? 0} /><span className="small">{c.ai?.value}</span><Src f={c.ai} asOf={asOf} /></div>],
    ["Financial services", (c) => <div className="ct-cell"><Meter n={c.fs?.score ?? 0} /><span className="small">{c.fs?.note}</span><Src f={c.fs} asOf={asOf} /></div>],
    ["Markets", (c) => <Markets c={c} />, (c) => (c.markets || []).slice().sort().join(",")],
    ["Clutch", (c) => (c.clutch ? <div className="ct-cell"><span className="v">{tr("{} from {} reviews", c.clutch.rating ?? "–", c.clutch.reviews ?? "–")}</span><span className="xs muted">{c.clutch.rate}{c.clutch.min ? ` · min ${c.clutch.min}` : ""}{c.clutch.latest ? ` · ${tr("last review")} ${fmtD(c.clutch.latest)}` : ""}</span><Src f={c.clutch} asOf={asOf} /></div> : <span className="muted">{tr("Not found")}</span>)],
    ["Certifications and partners", (c) => list(c.certs), (c) => (c.certs || []).join(",")], ["Named clients", (c) => list(c.clients)],
    ["Open roles on justjoin.it", (c) => (c.jobs ? cell(c.jobs, c, "jobs.open") : <span className="muted">{tr("Not counted")}</span>)],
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

/* ------------------------------------------------------------------ What they build (ri/competitor_cases.py) */
const ENGAGE: Record<string, string> = { team_extension: "Team extension", dedicated_team: "Dedicated team", fixed_scope: "Fixed-scope project", consulting: "Consulting" };
const Counts = ({ a, fmt }: { a?: { name: string; n: number }[]; fmt?: (s: string) => string }) => (a && a.length
  ? <span className="ct-chips">{a.map((x) => <span key={x.name} className="ct-chip">{fmt ? fmt(x.name) : x.name}<span className="ct-n">{x.n}</span></span>)}</span>
  : <p className="small muted">{tr("None named on their pages")}</p>);

const AXES: [string, string, string][] = [
  ["overlap", "Overlap", "Who they sell to, how, where and at what size, from the profile; only the parts we know count."],
  ["momentum", "Momentum", "Confirmed changes in the last 90 days that show activity (offer, clients, partners, hiring, markets, awards). Not news volume."],
  ["capability", "Capability evidence", "Case studies we read (named clients, financial services), security certificates and AI partner badges. A case study we did not find is not a weakness."],
  ["pressure", "Commercial pressure", "Cuts, investigations, delivery trouble, leadership and ownership changes in the last 180 days, weighted by grade and age. Not a diagnosis of distress."],
  ["coverage", "Data coverage", "How much of this firm's source plan was checked successfully. How much we know, not how good they are."],
  ["threat", "Competitive threat", ""], ["opportunity", "Opportunity", ""],
];

function Axes({ c }: { c: Comp }) {
  const [open, setOpen] = useState(false);
  const [a, setA] = useState<any>(null);
  useEffect(() => { if (open && !a) api(`/api/competitors/${c.key}/axes`).then(setA).catch(() => setA({ error: true })); }, [open, c.key]);   // eslint-disable-line react-hooks/exhaustive-deps
  return <details className="card ct-det" onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}>
    <summary className="ct-h">{tr("Scores, one per question")}</summary>
    <p className="xs muted">{tr("Separate scores, not one ranking. Weights are stated heuristics, not yet checked against our deals. A blank score means we do not know enough, never zero.")}</p>
    {!a ? (open ? <Skeleton rows={3} /> : null) : a.error ? <p className="small muted">{tr("Not worked out yet for this firm.")}</p> :
      <ul className="ct-axes">{AXES.map(([k, label, help]) => { const x = a[k] || {}; return <li key={k}>
        <b>{tr(label)}</b> <span className="ct-n">{x.value ?? "–"}</span>
        {help && <span className="xs muted"> {tr(help)}</span>}
        {x.note && <span className="xs muted"> {tr(x.note)}</span>}
        {x.unknown?.length > 0 && <span className="xs muted"> {tr("Unknown: {}", x.unknown.join(", "))}</span>}
        {x.inputs && Object.keys(x.inputs).length > 0 && <details className="xs"><summary>{tr("Inputs")}</summary><pre className="xs">{JSON.stringify(x.inputs, null, 1)}</pre></details>}
      </li>; })}</ul>}
    {a && !a.error && <p className="xs muted">{tr("Formula {}, worked out {}", a.version, since(a.computedAt))}</p>}
  </details>;
}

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
              {x.listing === "delisted" && <span className="ct-chip dim" title={tr("The firm's site no longer lists this page. That does not mean the work or the relationship ended.")}>{tr("No longer listed since {}", fmtD(x.delistedAt))}</span>}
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
  const save = () => { setBusy(true); setMsg(""); post("/api/competitors", f).then((r: any) => { reload(); nav(`/competitors/rival/${r.key}`); }).catch((e) => setMsg(errText(e))).finally(() => setBusy(false)); };
  return <Form title="Track a new firm" onSubmit={save} busy={busy} msg={msg}>
    <div className="ct-fgrid">
      <label className="wide">{tr("Name")}<input required minLength={2} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
      <label>{tr("Origin")}<select value={f.origin} onChange={(e) => setF({ ...f, origin: e.target.value })}>{Object.entries(ORIGIN).map(([k, v]) => <option key={k} value={k}>{tr(v)}</option>)}</select></label>
      <label className="wide">{tr("Website")}<input required type="url" pattern="https://.*" value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} /></label>
    </div>
  </Form>;
}

/* ------------------------------------------------------------------ Patterns */
const SR: Record<string, number> = { strong: 0, emerging: 1, weak: 2 };
export function Patterns({ d, asOf }: Ctx) {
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
  const go = (ks: string[]) => nav(`/competitors/deals${ks.length ? `/${ks.join(",")}` : ""}`);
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
          {!deals ? <Skeleton rows={1} /> : withRivals.length === 0 ? <p className="xs muted">{tr("No open deal names a competitor yet. Record them under Record and results.")}</p>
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
export function Review({ d, reload }: Ctx) {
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
export function Method({ d }: Ctx) {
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
