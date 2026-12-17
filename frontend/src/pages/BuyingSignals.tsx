import { useEffect, useId, useMemo, useRef, useState } from "react";
import { OfferLine, type Offer } from "../components/OfferLine";
import { Link, useSearchParams } from "react-router-dom";
import { ApiError, api, fmtDate, fmtDateTime, getToken, post, trackSourceOpened } from "../api";
import { counted, getLanguage, number, tr } from "../locale";
import { AccountTier, Empty, Err, Skeleton, safeHref } from "../components/ui";
import type { AccountTierInfo } from "../components/ui";
import { CompanyAvatar, ago, useMedia } from "../components/Findings";
import { ALL_FAMILIES, FAMILIES, FAMILY, ResearchMark, VERDICT_LABEL, VERDICT_MEANS, YOUR_RESEARCH, familyName, familyOf, kindName, signalName } from "../components/Signals";
import type { Verdict } from "../components/Signals";
import { Feedback } from "../components/Feedback";
import { SaveSignal } from "../components/SaveSignal";
import { REGIONS, countryName } from "./targetMarket";
import "../styles/accounts.css";
import "../styles/signals.css";
import "../styles/signals-verdict.css";
import "../styles/signals-v3.css";
import "../styles/signals-new.css";

/** Nav icon: a pulse line. */
export const IconSignals = (p: { className?: string }) => (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="square" strokeLinejoin="miter" aria-hidden="true" className={p.className}>
    <path d="M2 12h4l3-7 5 14 3-7h5" />
  </svg>
);
const Ico = ({ d, className = "bs-ico" }: { d: React.ReactNode; className?: string }) => (
  <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="square" aria-hidden="true">{d}</svg>
);
const IconSearch = () => <Ico d={<><circle cx="10.5" cy="10.5" r="6.5" /><path d="M15.5 15.5l5 5" /></>} />;
const IconPlace = () => <Ico d={<><path d="M12 21s-6.5-6.1-6.5-11a6.5 6.5 0 0113 0c0 4.9-6.5 11-6.5 11z" /><circle cx="12" cy="10" r="2.3" /></>} />;
const IconClock = () => <Ico d={<><circle cx="12" cy="12" r="8.5" /><path d="M12 7.5V12l3 2" /></>} />;
const IconSort = () => <Ico d={<path d="M7 4v16M3.5 16.5L7 20l3.5-3.5M17 20V4M13.5 7.5L17 4l3.5 3.5" />} />;
const IconRefresh = () => <Ico className="bs-ico bs-ico-refresh" d={<><path d="M20 11a8 8 0 10-2.3 5.7" /><path d="M20 4v7h-7" /></>} />;
const IconFilter = () => <Ico d={<path d="M3 5h18M6.5 12h11M10 19h4" />} />;
const Chevron = ({ className = "bs-chev" }: { className?: string }) => <svg className={className} viewBox="0 0 12 12" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><path d="M2.5 4.5L6 8l3.5-3.5" /></svg>;

type Fit = { key: string | null; name: string; reason: string | null; level: "strong" | "possible" | "weak" | null; score: number | null };
/** A person to talk to. The email and LinkedIn are yes or no only: no address reaches the page. */
type Contact = { id: string; name: string; title: string | null; email: boolean; linkedin: boolean };
type Org = { id: string; name: string; country: string | null; region: string; segment: string | null; sector?: string; domain: string | null; logo_url?: string | null;
  list_priority: string | null; list_score: number | null; people: number; people_with_email: number; best_fit?: Fit | null; tier?: AccountTierInfo | null;
  /** Only sent to people who may read contacts: up to three, best title first, and how many there are in all. */
  contacts?: Contact[]; contacts_total?: number;
  /** Set when the platform found this company in the news in the last 30 days (a new company, not from the lead list). */
  discovered_at?: string | null };
type Tender = { deadline: string | null; url: string | null; title: string | null; scope?: string | null; buyer?: string | null; value?: number | null; currency?: string | null;
  value_eur?: number | null; days_left?: number | null; title_en?: string | null; title_pl?: string | null; summary_en?: string | null; summary_pl?: string | null;
  wants?: string[]; wants_pl?: string[]; work_type?: string | null };
/** Until when a signal stays useful (a tender's deadline, else the signal's expiry) and the share of that time left, 1 to 0. */
type Warm = { until: string | null; left: number | null; closes?: boolean };
type Signal = {
  verdict?: Verdict; evidence_grade?: "A" | "B" | "C" | "D"; evidence_note?: string | null; warm?: Warm; check_first?: string[];
  id: string; rule_id: string; strength: number; demand_tier: string; intent: string; event_id: string; event_type: string;
  summary: string; summary_en?: string | null; summary_pl?: string | null; happened: string | null; age_days: number | null; more: number;
  fit?: { level?: string; service?: string; reason?: string } | null;
  /** What to offer on this signal's play (undefined when the server sent none). */
  offer?: Offer;
  /** Why it matters to us in one sentence (and in Polish when the notice has one). */
  why?: string | null; why_pl?: string | null; why_specific?: boolean;
  tender: Tender | null;
  evidence: { quote: string | null; translation: string | null; url: string | null; source: string | null; published_at: string | null; grade?: "official" | "reported" };
  /** "your_research": from the owner's own lead workbooks (which one in ``workbook``; ``label`` is the workbook's own name for the kind,
   *  ``next_step`` its recommended action). A platform signal the research also logged says so in ``also_in_research``. */
  origin?: string; workbook?: string | null; label?: string | null; next_step?: string | null; persona?: string | null; also_in_research?: string | null;
};
type Company = { organization: Org; signals: Signal[]; strength: number; strength_reason: string; kinds: number; families?: string[]; latest: string | null; age_days: number | null;
  verdict?: Verdict; family_counts?: Record<string, number>; warm?: Warm;
  /** Pieces of news in each of the last 13 weeks, oldest first, the last one this week. */
  weeks?: number[];
  /** How hot the company is, 0 to 100, and where the points came from (see HEAT_PARTS). */
  heat?: Heat;
  /** Heat now minus heat in the snapshot of about 14 days ago; d14 is null while there is no snapshot that old, ``new`` when it had no heat then. */
  heat_change?: HeatChange };
type HeatChange = { d14: number | null; since: string | null; before: number | null; new: boolean };
/** A company on a side card of "Who is lighting up". */
type Mover = { organization_id: string; name: string; score: number; d14: number | null; new: boolean; since: string | null; weeks: number[]; rule_id: string | null };
type Cooling = Mover & { reason: "tender_closes" | "window_ends" | "heat_down"; until: string | null; left: number | null; days_left: number | null };
type Recipe = { families: string[]; companies: number; rules: string[]; examples: { organization_id: string; name: string }[] };
type Movers = { rising: Mover[]; cooling: Cooling[]; recipes: Recipe[];
  history: { since: string | null; first: string | null; latest: string | null; change_days: number; cold_within_days: number } };
type HeatPart = "kinds" | "core" | "strength" | "fresh" | "signals";
type Heat = { score: number; parts: Record<HeatPart, number>; families: number; core: number; news: number };
type Kind = { rule_id: string; name: string; group: string | null; strength: number; meaning: string; who_to_contact: string | null; companies: number; fresh: number; latest: string | null };
type Pulse = { days: number; windows: number[]; families: { family: string; d7: number; d30: number; d90: number }[];
  weeks: { start: string; end: string; news: number; companies: number }[]; week: { news: number; companies: number }; companies: number; tenders_soon?: number;
  /** How much of the picture is from your research (counted in it while "Include your research" is on). */
  research?: { news: number; companies: number; week: number } };
type Data = { days: number; sort: string; rule: string; family?: string; verdict?: string; verdicts?: { core: number; test: number }; sector?: string; sectors?: SectorRow[]; companies: Company[]; kinds: Kind[]; all: { companies: number; signals: number }; fresh_days: number;
  totals: { companies: number; signals: number; reachable: number; fresh: number; strong: number; held_back: number; discovered?: number }; best_fit?: boolean; pulse?: Pulse;
  movers?: Movers; research?: { included: boolean; signals: number; companies: number; only: number } };
type Fresh = {
  now: string; tick_minutes: number; sources: { watched: number; checked_24h: number; failing: number; every_hours: [number, number] | null };
  last_checked_at: string | null; next_check_at: string | null; due_next: number; automatic: boolean; worker: boolean; ai_reading: "on" | "paused" | "off";
  running: boolean; in_progress: number; queued: number;
  manual: { at: string; by_me: boolean; jobs: number; done: number; failed: number; in_progress: number; running: boolean;
    /** Every feed this check by hand re-reads, with its state and, once done, what it brought (kept a few hours after the check). */
    feeds?: CheckFeed[]; new?: number; signals?: number } | null;
  cooldown_minutes: number; cooldown_until: string | null; recent_minutes: number; can_refresh: boolean;
  blocked: null | "permission" | "no_sources" | "worker" | "running" | "cooldown"; poll_seconds: number;
  /** True while anything collects: a source, the scans of company websites, careers pages and job boards, or the web search. */
  collecting?: boolean; last_collected_at?: string | null;
  collection?: { active: boolean;
    account_scans: { accounts_scanned_7d: number; accounts_scanned_24h: number; accounts_watched: number; endpoints_watched: number; endpoints_failing: number;
      last_scan_at: string | null; accounts_scanned_today?: number; every_days?: number; empty_every_days?: number;
      page_watch?: { threads: number; running: boolean };
      rotation: { targets_checked: number; targets_total: number; targets_without_website: number; checked_today?: number | null } | null };
    web_search: { searches_this_month: number; last_search_at: string | null; cost_usd_this_month: number } };
};
type View = "list" | "map" | "leaders";
const VIEWS: View[] = ["list", "map", "leaders"];
type SectorRow = { sector: string; companies: number; families: Record<string, number> };

const WINDOWS: [string, string][] = [["30", "Last 30 days"], ["90", "Last 90 days"], ["180", "Last 6 months"], ["365", "Last 12 months"]];
const SORTS: [string, string][] = [["strength", "Strongest first"], ["newest", "Newest first"], ["priority", "Lead list priority"], ["company", "Company A to Z"]];
const SERVER_SORTS = ["strength", "newest", "priority"];
/** Each sortable column and the way it reads first: the strongest, newest, most reachable first; names A to Z. */
const DEFAULT_DIR: Record<string, "asc" | "desc"> = { strength: "desc", newest: "desc", priority: "asc", company: "asc", signal: "asc", region: "asc", email: "desc", fit: "asc" };
const LEVEL: Record<number, string> = { 3: "Strong", 2: "Good", 1: "Possible" };
/** Why a company is rated the way it is, in a few words next to the bars. */
const REASON: Record<string, string> = {
  outside_demand: "They asked for outside help",
  need_likely: "Outside help is likely",
  several: "Several signals at once",
  strong_kind: "One of the strongest signals",
  clear: "A clear sign of new engineering work",
  early: "An early sign worth watching",
};
const reasonOf = (code: string) => (REASON[code] ? tr(REASON[code]) : "");
const REGION_SHORT: Record<string, string> = { uk: "UK", dach: "DACH", nordics: "Nordics", poland: "Poland", europe: "Europe", international: "Elsewhere" };
const PAGE = 40;
/** The pages shown lately in this tab, by sign-in and address: coming back to the page (or to a filter seen before) shows them at once while
 *  the page asks the server again in the background. Memory only, a few entries, gone when the tab closes. */
const KEPT = new Map<string, Data>();
const KEPT_MAX = 12;
function keep(key: string, data: Data) {
  KEPT.delete(key);
  KEPT.set(key, data);
  while (KEPT.size > KEPT_MAX) KEPT.delete(KEPT.keys().next().value as string);
}
const FRESH_DAYS = 14;
const VIEW_KEY = "ri.signals.view";
/** The sectors, in the words and order of the Tenders page: banks first. */
const SECTORS: [string, string][] = [["banks", "Banks"], ["insurers", "Insurers"], ["payments", "Payments and fintech"], ["lending", "Lenders and investors"],
  ["markets", "Central banks and markets"], ["software", "Enterprise software"], ["commerce", "Digital commerce"], ["specialist", "Specialist technology"],
  ["other", "Other sectors"]];
const sectorName = (k: string) => tr(SECTORS.find(([s]) => s === k)?.[1] ?? k);

function storedView(): View {
  try { const v = localStorage.getItem(VIEW_KEY) as View; return VIEWS.includes(v) ? v : "list"; } catch { return "list"; }
}
function storeView(v: View) {
  try { localStorage.setItem(VIEW_KEY, v); } catch { /* storage unavailable: the choice lasts for this visit */ }
}

/** Signal strength as three rising bars, the way a phone shows reception. */
function Bars({ n }: { n: number }) {
  return <span className={`bs-bars is-s${n}`} aria-hidden="true">{[1, 2, 3].map((i) => <i key={i} className={i <= n ? "on" : ""} />)}</span>;
}
const Swatch = ({ ruleId, family }: { ruleId?: string; family?: string }) => <i className={`bs-fam bs-fam-${(family ?? familyOf(ruleId)).toLowerCase()}`} aria-hidden="true" />;

const EVIDENCE_LABEL: Record<string, string> = { A: "Measured in a study", B: "Practitioner guidance", C: "Reasoning only", D: "The purchase itself" };

/** Core or test: how far this kind of signal can be trusted, with what the evidence is on hover and for screen readers. */
function VerdictMark({ v, note }: { v?: Verdict; note?: string | null }) {
  if (!v) return null;
  const means = tr(VERDICT_MEANS[v]);
  return <span className={`bs-verdict is-${v}`} title={note ? `${means} ${note}` : means}>{tr(VERDICT_LABEL[v])}<span className="bs-vh">. {means}</span></span>;
}

/** Which families of signal a company shows, one square each in the page's family order, with how many signals sit in it. */
function Fingerprint({ counts }: { counts?: Record<string, number> }) {
  if (!counts) return null;
  const said = ALL_FAMILIES.filter((f) => counts[f]).map((f) => `${familyName(f, true)} ${counts[f]}`).join(", ");
  // the six families always, "Other research" only when the company has some
  const shown = ALL_FAMILIES.filter((f) => (FAMILIES as readonly string[]).includes(f) || counts[f]);
  return <span className="bs-fp" role="img" aria-label={tr("Kinds of signal: {}", said)} title={said}>
    {shown.map((f) => <i key={f} className={counts[f] ? `bs-fam-${f.toLowerCase()}` : "is-none"}>{counts[f] ? counts[f] : ""}</i>)}
  </span>;
}

/** How long a company's signals stay useful: a bar that empties as the window runs out, and the date it ends (or the tender's deadline). */
function WarmBar({ w }: { w?: Warm }) {
  if (!w || !w.until || w.left == null) return null;
  const days = daysUntil(w.until);
  const soon = days <= 14;
  const text = w.closes ? closesIn(w.until) : days <= 0 ? tr("Going cold now") : tr("Warm until {}", fmtDate(w.until));
  return <span className={`bs-warm${soon ? " is-soon" : ""}`} title={fmtDate(w.until)}>
    <span className="bs-warm-bar" aria-hidden="true"><i style={{ inlineSize: `${Math.round(Math.max(0.04, w.left) * 100)}%` }} /></span>
    <span className="bs-warm-t">{text}</span>
  </span>;
}

/** The summary often starts with the company's name, which the row already shows next to it. */
function plain(text: string, name: string) {
  const t = (text ?? "").trim();
  if (t.startsWith(name + " ")) {
    const rest = t.slice(name.length + 1);
    if (/^[a-ząćęłńóśźż]/.test(rest)) return rest.charAt(0).toUpperCase() + rest.slice(1);
  }
  return t;
}
const said = (s: { summary: string; summary_en?: string | null; summary_pl?: string | null }, name: string) =>
  plain((getLanguage() === "pl" ? s.summary_pl : s.summary_en) || s.summary, name);

/* ------------------------------------------------------------------------------------------------ what a card says, without saying it twice */

const norm = (t?: string | null) => (t ?? "").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();
/** True when `a` adds nothing to `b`: the same words, or one is inside the other. */
const covers = (a?: string | null, b?: string | null) => { const x = norm(a), y = norm(b); return Boolean(x && y && (x === y || x.includes(y) || y.includes(x))); };
const clip = (t: string, n: number) => (t.length <= n ? t : `${t.slice(0, n).replace(/\s+\S*$/, "")}…`);

/** TED titles read "Country – Category – the buyer's own title": keep the buyer's own title, and the category apart. */
function splitTitle(title?: string | null): { own: string; category: string | null } {
  const parts = (title ?? "").split(" – ").map((p) => p.trim());
  return parts.length >= 3 ? { own: parts.slice(2).join(" – "), category: parts[1] } : { own: (title ?? "").trim(), category: null };
}

/** What happened, in one plain line. For a tender: what is being bought, with a second line from the notice when it has one. */
function describe(s: Pick<Signal, "summary" | "summary_en" | "summary_pl" | "tender">, org: { name: string }): { what: string; more: string | null } {
  const t = s.tender;
  if (!t) return { what: said(s, org.name), more: null };
  const pl = getLanguage() === "pl";
  const what = (pl ? t.title_pl : t.title_en) || splitTitle(t.title).own || said(s, org.name);
  const plain = (pl ? t.summary_pl : t.summary_en) || (t.scope ? clip(t.scope, 220) : null);
  return { what, more: plain && !covers(plain, what) ? plain : null };
}

/** Why it matters to The Codest: the line the server wrote for this event or kind of signal. Nothing when there is none: no outreach opener stands in. */
function whyOf(s: Signal): string | null {
  if (s.why) return getLanguage() === "pl" && s.why_pl ? s.why_pl : tr(s.why);
  return s.fit?.reason && s.fit.level !== "none" ? s.fit.reason : null;
}

const daysUntil = (deadline: string) => Math.ceil((new Date(deadline).getTime() - Date.now()) / 86_400_000);
function closesIn(deadline: string): string {
  const d = daysUntil(deadline);
  return d <= 0 ? tr("Closes today") : d === 1 ? tr("Closes tomorrow") : tr("Closes in {}", counted(d, ["day", "days"], ["dzień", "dni", "dni"]));
}
/** The tender's value as a short figure; in euros (roughly) when the notice is in another currency. */
function worth(t: Tender): string | null {
  if (!t.value) return null;
  const cur = (t.currency ?? "").toUpperCase();
  const fmt = (n: number, currency: string) => new Intl.NumberFormat(getLanguage() === "pl" ? "pl-PL" : "en-GB", { style: "currency", currency, notation: "compact", maximumFractionDigits: 1 }).format(n);
  try {
    if (cur === "EUR") return fmt(t.value, "EUR");
    if (t.value_eur) return tr("about {}", fmt(t.value_eur, "EUR"));
    if (/^[A-Z]{3}$/.test(cur)) return fmt(t.value, cur);
  } catch { /* an unknown currency code: leave the value out rather than guess */ }
  return null;
}

const clock = (v: string | Date) => new Date(v).toLocaleTimeString(getLanguage() === "pl" ? "pl-PL" : "en-GB", { hour: "2-digit", minute: "2-digit" });
/** "just now", "14 min ago", "3 hours ago", then the usual days and weeks. */
function since(v: string | null, now: number): string {
  if (!v) return "";
  const minutes = Math.floor((now - new Date(v).getTime()) / 60_000);
  if (minutes < 1) return tr("just now");
  if (minutes < 60) return tr("{} min ago", minutes);
  if (minutes < 24 * 60) return Math.round(minutes / 60) === 1 ? tr("an hour ago") : tr("{} hours ago", Math.round(minutes / 60));
  return ago(v);
}
/** "~16:30" today, "~Thu 09:05" later in the week, a date after that. */
function when(v: string, now: number): string {
  const d = new Date(v);
  const hours = (d.getTime() - now) / 3_600_000;
  if (hours < 0.03) return tr("in a moment");
  const sameDay = new Date(now).toDateString() === d.toDateString();
  if (sameDay) return `~${clock(d)}`;
  if (hours < 6 * 24) return `~${d.toLocaleDateString(getLanguage() === "pl" ? "pl-PL" : "en-GB", { weekday: "short" })} ${clock(d)}`;
  return fmtDate(v);
}

type FeedGroup = "news" | "vendor" | "regulator" | "tenders" | "jobs" | "blogs";
type CheckFeed = { source_id: string; name: string; group: FeedGroup; state: "waiting" | "reading" | "done" | "failed";
  new: number | null; changed: number | null; signals: number | null; skipped: string | null; error: string | null };

function useNow(ms = 30_000) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => { const t = window.setInterval(() => setNow(Date.now()), ms); return () => window.clearInterval(t); }, [ms]);
  return now;
}

/** How fresh the signals are. Polls quickly while a check runs, slowly otherwise, and tells the page when a check has finished. */
function useFreshness(onFinished: () => void) {
  const [fresh, setFresh] = useState<Fresh | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [kick, setKick] = useState(0);
  const finished = useRef(onFinished);
  finished.current = onFinished;
  const prev = useRef<{ last: string | null; running: boolean } | null>(null);
  const seen = (f: Fresh) => {
    const p = prev.current;
    if (p && ((p.running && !f.running) || (!f.running && f.last_checked_at && f.last_checked_at !== p.last))) finished.current();
    prev.current = { last: f.last_checked_at, running: f.running };
  };
  useEffect(() => {
    let live = true;
    let timer: number | undefined;
    const load = () => {
      if (document.hidden) { timer = window.setTimeout(load, 15_000); return; }
      api<Fresh>("/api/signals/freshness")
        .then((f) => { if (!live) return; seen(f); setFresh(f); setError(null); timer = window.setTimeout(load, Math.max(5, f.poll_seconds) * 1000); })
        .catch((e) => { if (!live) return; setError(e); timer = window.setTimeout(load, 60_000); });
    };
    load();
    const wake = () => { if (!document.hidden) { window.clearTimeout(timer); load(); } };
    document.addEventListener("visibilitychange", wake);
    return () => { live = false; window.clearTimeout(timer); document.removeEventListener("visibilitychange", wake); };
  }, [kick]);      // eslint-disable-line react-hooks/exhaustive-deps
  return { fresh, error, set: (f: Fresh) => { seen(f); setFresh(f); }, restart: () => setKick((k) => k + 1) };
}

export default function BuyingSignals({ canCampaign = false, canPeople = false }: { canCampaign?: boolean; canPeople?: boolean }) {
  const [params, setParams] = useSearchParams();
  const days = WINDOWS.some(([k]) => k === params.get("days")) ? params.get("days")! : "90";
  const region = REGIONS.some(([k]) => k === params.get("region")) ? params.get("region")! : "";
  const rule = /^[A-Z]{3}-\d{2}$/.test(params.get("rule") ?? "") ? params.get("rule")! : "";
  const family = (FAMILIES as readonly string[]).includes(params.get("family") ?? "") ? params.get("family")! : "";
  const sort = Object.prototype.hasOwnProperty.call(DEFAULT_DIR, params.get("sort") ?? "") ? params.get("sort")! : "strength";
  const dir: "asc" | "desc" = params.get("dir") === "asc" || params.get("dir") === "desc" ? params.get("dir") as "asc" | "desc" : DEFAULT_DIR[sort];
  const q = params.get("q") ?? "";
  const sector = SECTORS.some(([k]) => k === params.get("sector")) ? params.get("sector")! : "";
  /** Only companies the platform found in the news in the last 30 days. */
  const discovered = params.get("discovered") === "30" ? "30" : "";
  /** Core signals only, unless the address says otherwise: the kinds of signal with good evidence lead the list (rules/signal_verdicts.yaml). */
  const coreOnly = params.get("evidence") !== "all";
  /** Your research (the owner's own lead workbooks) is part of the list unless the address says research=off. */
  const withResearch = params.get("research") !== "off";
  const urlView = params.get("view");
  const phone = useMedia("(max-width: 760px)");
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [view, setView] = useState<View>(() => VIEWS.includes(urlView as View) ? urlView as View : urlView ? "list" : storedView());
  const [search, setSearch] = useState(q);
  const serverSort = SERVER_SORTS.includes(sort) ? sort : "strength";
  const query = new URLSearchParams(Object.entries({ days: days === "90" ? "" : days, region, rule, family, sector, q, sort: serverSort === "strength" ? "" : serverSort,
    verdict: coreOnly ? "core" : "", discovered, research: withResearch ? "" : "false" })
    .filter(([, v]) => v)).toString();
  const [state, setState] = useState<{ query: string; data?: Data; error?: unknown } | null>(null);
  const [revision, setRevision] = useState(0);
  const [limit, setLimit] = useState(PAGE);
  const [updated, setUpdated] = useState<number | null>(null);
  const freshness = useFreshness(() => { setRevision((n) => n + 1); setUpdated(Date.now()); });
  const seenRevision = useRef(revision);
  useEffect(() => {
    const request = new AbortController();
    // A finished check (or "Try again") asks the server to read again rather than reuse its copy from the last two minutes.
    const again = seenRevision.current !== revision;
    seenRevision.current = revision;
    const key = `${getToken() ?? ""}|${query}`;
    const kept = again ? undefined : KEPT.get(key);
    if (kept) setState({ query, data: kept });
    api<Data>(`/api/buying-signals?${[query, again ? "fresh=true" : ""].filter(Boolean).join("&")}`, { signal: request.signal })
      .then((data) => { if (!request.signal.aborted) { keep(key, data); setState({ query, data }); } })
      .catch((error) => { if (!request.signal.aborted) setState((s) => ({ query, data: s?.data, error })); });
    return () => request.abort();
  }, [query, revision]);
  useEffect(() => { setLimit(PAGE); }, [query]);
  const update = (changes: Record<string, string>) => {
    const next = new URLSearchParams(params);
    for (const [key, value] of Object.entries(changes)) { if (value) next.set(key, value); else next.delete(key); }
    setParams(next, { replace: true });
  };
  const chooseView = (v: View) => { setView(v); storeView(v); if (params.has("view")) update({ view: "" }); };
  /** A circle on the map: the companies in that sector with that family of signal, as a list. */
  const pickCell = (s: string, f: string) => {
    update({ sector: s, family: f, rule: "" });
    chooseView("list");
    window.setTimeout(() => document.getElementById("bs-results")?.scrollIntoView({ behavior: "smooth", block: "start" }), 0);
  };
  const sortBy = (key: string) => {
    const nextDir = key === sort ? (dir === "asc" ? "desc" : "asc") : DEFAULT_DIR[key];
    update({ sort: key === "strength" ? "" : key, dir: nextDir === DEFAULT_DIR[key] ? "" : nextDir });
  };
  // Search as you type, a moment after the last key.
  const latest = useRef(q);
  latest.current = q;
  useEffect(() => {
    const value = search.trim();
    if (value === latest.current) return;
    const timer = window.setTimeout(() => update({ q: value }), 350);
    return () => window.clearTimeout(timer);
  }, [search]);     // eslint-disable-line react-hooks/exhaustive-deps

  const data = state?.data;
  const error = state?.query === query ? state.error : undefined;
  const loading = state?.query !== query;
  const filtered = Boolean(q || region || rule || family || sector || discovered || days !== "90");
  const clear = () => { setSearch(""); update({ q: "", region: "", rule: "", family: "", sector: "", days: "", discovered: "" }); };
  const windowLabel = tr(WINDOWS.find(([k]) => k === days)?.[1] ?? "Last 90 days").toLowerCase();
  const t = data?.totals;
  const kinds = useMemo(() => new Map((data?.kinds ?? []).map((k) => [k.rule_id, k])), [data]);
  const companies = useMemo(() => sorted(data?.companies ?? [], sort, dir, serverSort, kinds), [data, sort, dir, serverSort, kinds]);
  const shown = companies.slice(0, limit);
  /** "Who is lighting up": the same companies (and filters), hottest first. */
  const leaders = useMemo(() => [...(data?.companies ?? [])].sort(byHeat), [data]);
  const listed = view === "leaders" ? leaders.length : companies.length;
  // the campaign builder selects on the platform's rules: "Other research" is no ingredient
  const campaignRules = (rule && !rule.startsWith("RES") ? rule : "") || (data?.kinds ?? []).filter((k) => (!family || k.rule_id.startsWith(family)) && !k.rule_id.startsWith("RES")).map((k) => k.rule_id).join(",");
  const title = tr("Buying signals").split(" ");
  // what is switched on, in a few words, for the folded filter panel on a phone
  const activeFilters = [region ? tr(REGIONS.find(([k]) => k === region)?.[1] ?? "") : "", days !== "90" ? tr(WINDOWS.find(([k]) => k === days)?.[1] ?? "") : "",
    rule ? signalName(rule, kinds.get(rule)?.name) : family ? familyName(family) : "", sector ? sectorName(sector) : "", discovered ? tr("Found in the last 30 days") : "", sort !== "strength" ? tr(SORTS.find(([k]) => k === sort)?.[1] ?? "Sorted by a column") : ""].filter(Boolean);

  return <div className="page bs-page bs-v3">
    <header className="bs-head">
      <div className="bs-head-text">
        <p className="bs-k">{tr("Accounts")} · {tr("Buying signals")}</p>
        <h1>{title.slice(0, -1).join(" ")} <em>{title[title.length - 1]}</em></h1>
        <p className="bs-lede">{tr("Companies where something happened recently that usually means they need engineering help. Each one is checked against its source and graded by how well it predicts buying.")}</p>
      </div>
      <Freshness state={freshness} updated={updated} />
    </header>

    <nav className="bs-pills" aria-label={tr("Buying signals views")}>
      <button type="button" className={view === "list" ? "on" : ""} aria-pressed={view === "list"} onClick={() => chooseView("list")}>{tr("Companies")}</button>
      <button type="button" className={view === "map" ? "on" : ""} aria-pressed={view === "map"} onClick={() => chooseView("map")}>{tr("Sector map")}</button>
      <button type="button" className={view === "leaders" ? "on" : ""} aria-pressed={view === "leaders"} onClick={() => chooseView("leaders")}>{tr("Who is lighting up")}</button>
      <Link to="/library?tab=signals">{tr("Signal library")}</Link>
      <Link to="/competitors/clients">{tr("Competitors' clients")}</Link>
    </nav>

    {data?.pulse ? <SignalPulse pulse={data.pulse} family={family} onFamily={(f) => update({ family: f === family ? "" : f, rule: "" })} />
      : !data && !error ? <div className="bs-pulse2 is-empty" aria-hidden="true" /> : null}

    <section className="bs-tools" aria-label={tr("Search and filter")}>
      <form className={`bs-bar${filtersOpen ? " is-open" : ""}`} role="search" onSubmit={(e) => { e.preventDefault(); update({ q: search.trim() }); }}>
        <label className="bs-ctl bs-ctl-q"><span className="bs-vh">{tr("Search")}</span><IconSearch />
          <input type="search" maxLength={120} placeholder={tr("Search a company or what happened")} value={search} onChange={(e) => setSearch(e.target.value)} /></label>
        <button type="button" className="bs-filter-btn" aria-expanded={filtersOpen} aria-controls="bs-filters" onClick={() => setFiltersOpen((o) => !o)}>
          <IconFilter /><span className="bs-filter-t"><b>{tr("Filters")}</b>{activeFilters.length > 0
            ? <span className="bs-filter-on">{activeFilters.join(" · ")}</span> : <span>{tr("All regions")} · {windowLabel}</span>}</span>
          {activeFilters.length > 0 && <span className="bs-filter-n" aria-label={tr("{} filters on", activeFilters.length)}>{activeFilters.length}</span>}
          <Chevron className="bs-chev-t" /></button>
        <div className="bs-filters" id="bs-filters">
          <label className="bs-ctl"><span className="bs-vh">{tr("Region")}</span><IconPlace />
            <select value={region} onChange={(e) => update({ region: e.target.value })}>
              <option value="">{tr("All regions")}</option>{REGIONS.map(([k, label]) => <option key={k} value={k}>{tr(label)}</option>)}
            </select><Chevron /></label>
          <label className="bs-ctl"><span className="bs-vh">{tr("Time window")}</span><IconClock />
            <select value={days} onChange={(e) => update({ days: e.target.value === "90" ? "" : e.target.value })}>
              {WINDOWS.map(([k, label]) => <option key={k} value={k}>{tr(label)}</option>)}
            </select><Chevron /></label>
          <label className="bs-ctl bs-ctl-sort"><span className="bs-vh">{tr("Sort")}</span><IconSort />
            <select value={SORTS.some(([k]) => k === sort) ? sort : ""} onChange={(e) => update({ sort: e.target.value === "strength" ? "" : e.target.value, dir: "" })}>
              {!SORTS.some(([k]) => k === sort) && <option value="">{tr("Sorted by a column")}</option>}
              {SORTS.map(([k, label]) => <option key={k} value={k}>{tr(label)}</option>)}
            </select><Chevron /></label>
        </div>
      </form>
      <label className="bs-core" title={tr(VERDICT_MEANS.core)}>
        <input type="checkbox" role="switch" checked={coreOnly} onChange={() => update({ evidence: coreOnly ? "all" : "" })} />
        <span><b>{tr("Core signals only")}</b>
          {data?.verdicts && <span className="bs-core-n">{coreOnly
            ? (data.verdicts.test > 0 ? tr("{} more with test signals", number(data.verdicts.test)) : tr("nothing hidden"))
            : tr("{} with a core signal", number(data.verdicts.core))}</span>}</span>
      </label>
      <label className="bs-core" title={tr("Buying signals from your own lead workbooks (Leads Master List, Global lead database, Tier 1 research), marked “Your research”. The platform has not checked them.")}>
        <input type="checkbox" role="switch" checked={withResearch} onChange={() => update({ research: withResearch ? "off" : "" })} />
        <span><b>{tr("Include your research")}</b>
          {data?.research && withResearch && <span className="bs-core-n">{data.research.only > 0
            ? tr("{} only in your research", counted(data.research.only, ["company", "companies"], ["firma", "firmy", "firm"]))
            : tr("{} from your workbooks", counted(data.research.signals, ["signal", "signals"], ["sygnał", "sygnały", "sygnałów"]))}</span>}</span>
      </label>
    </section>

    <div className="bs-resultbar" id="bs-results">
      <p className="bs-count" role="status" aria-live="polite">
        {t ? <>
          <span><b>{counted(t.companies, ["company", "companies"], ["firma", "firmy", "firm"])}</b> {tr("with a signal in the {}", windowLabel)}</span>
          {t.fresh > 0 && <span className="bs-fresh"><i className="bs-new" aria-hidden="true" />{tr("{} with news in the last two weeks", number(t.fresh))}</span>}
        </> : <span>{tr("Loading buying signals")}</span>}
        {family && !rule && <button type="button" className="bs-chip" onClick={() => update({ family: "" })} aria-label={tr("Remove filter: {}", familyName(family))}>
          <Swatch family={family} />{familyName(family)}<span aria-hidden="true">×</span></button>}
        {rule && <button type="button" className="bs-chip" onClick={() => update({ rule: "" })} aria-label={tr("Remove filter: {}", signalName(rule, kinds.get(rule)?.name))}>
          <Swatch ruleId={rule} />{signalName(rule, kinds.get(rule)?.name)}<span aria-hidden="true">×</span></button>}
        {sector && <button type="button" className="bs-chip" onClick={() => update({ sector: "" })} aria-label={tr("Remove filter: {}", sectorName(sector))}>
          {sectorName(sector)}<span aria-hidden="true">×</span></button>}
        <DiscoveredFilter on={Boolean(discovered)} n={t?.discovered ?? 0} onToggle={() => update({ discovered: discovered ? "" : "30" })} />
        {filtered && Boolean(data) && <button type="button" className="linkish" onClick={clear}>{tr("Clear filters")}</button>}
      </p>
    </div>

    {error ? <Err e={error} onRetry={() => setRevision((n) => n + 1)} /> : null}
    {!data && !error && <Skeleton rows={4} label={tr("Loading buying signals")} />}
    {data && data.companies.length === 0 && coreOnly && (data.verdicts?.test ?? 0) > 0 && <Empty title={tr("No core signals in the {}", windowLabel)}>
      <p>{tr("{} with test signals only. These are plausible but not yet proven to lead to buying.", counted(data.verdicts!.test, ["company", "companies"], ["firma", "firmy", "firm"]))}</p>
      <p className="bs-empty-links"><button type="button" className="linkish" onClick={() => update({ evidence: "all" })}>{tr("Show test signals too")}</button></p>
    </Empty>}
    {data && data.companies.length === 0 && !(coreOnly && (data.verdicts?.test ?? 0) > 0) && (data.all.companies === 0 && !q && !region
      ? <Empty title={tr("No strong signals in the {}", windowLabel)}>
          <p>{tr("Nothing at companies on your list points to a need right now. New signals appear here as sources are read and checked.")}</p>
          <p className="bs-empty-links">{days !== "365" && <button type="button" className="linkish" onClick={() => update({ days: "365" })}>{tr("Look at the last 12 months")}</button>}
            <Link to="/feed">{tr("See all findings")}</Link><Link to="/tenders">{tr("Open tenders")}</Link></p>
        </Empty>
      : <Empty title={tr("No company matches these filters")}>
          <p>{q ? tr("Nothing matches “{}”. Check the spelling, or search for a company name or a word from the news.", q) : tr("Try another region or kind of signal, or a longer time window.")}</p>
          <p className="bs-empty-links"><button type="button" className="linkish" onClick={clear}>{tr("Clear filters")}</button>
            {days !== "365" && <button type="button" className="linkish" onClick={() => update({ days: "365" })}>{tr("Look at the last 12 months")}</button>}</p>
        </Empty>)}

    {data && companies.length > 0 && <div className={`bs-results${loading ? " is-loading" : ""}`} aria-busy={loading}>
      {view === "map" && <SectorMap rows={data.sectors ?? []} sector={sector} family={family} windowLabel={windowLabel} onPick={pickCell} />}
      {view === "list" && !phone && <CompanyTable companies={shown} kinds={kinds} sort={sort} dir={dir} onSort={sortBy} canPeople={canPeople} canCampaign={canCampaign} focus={rule || family} />}
      {view === "list" && phone && <ul className="bs-cards" aria-label={tr("Companies with a buying signal")}>
        {shown.map((c) => <SignalCard key={c.organization.id} c={c} kinds={kinds} canPeople={canPeople} canCampaign={canCampaign} />)}
      </ul>}
      {view === "leaders" && <NewInList companies={leaders.slice(0, limit)} />}
      {view === "leaders" && <Leaders companies={leaders.slice(0, limit)} kinds={kinds} movers={data.movers} canCampaign={canCampaign} />}
      {view !== "map" && listed > limit && <div className="bs-more">
        <button type="button" onClick={() => setLimit((n) => n + PAGE)}>{tr("Show {} more", number(Math.min(PAGE, listed - limit)))}</button>
        <span className="small muted">{tr("{} of {}", number(limit), number(listed))}</span>
      </div>}
    </div>}

    <HowItWorks />

    {data && canCampaign && data.companies.length > 0 && <section className="bs-cta" aria-labelledby="bs-cta-h">
      <div>
        <h2 id="bs-cta-h">{tr("Ready to reach out to these companies?")}</h2>
        <p>{tr("Pick signals that must be true together, and the campaign builder finds the people and drafts the messages for approval.")}</p>
      </div>
      <Link className="bs-cta-go" to={`/campaigns/new?rules=${campaignRules}`}>{tr("Build a campaign")} →</Link>
    </section>}
    {data && t!.held_back > 0 && <p className="bs-end small muted">{tr("{} with a signal here are held back because a reason to stop or wait was also found, such as a hiring freeze or an exclusive supplier.",
      counted(t!.held_back, ["company", "companies"], ["firma", "firmy", "firm"]))}</p>}
  </div>;
}

/** "New": a company the platform found in the news in the last 30 days (not from the lead list), with the day it was found. */
function NewMark({ org }: { org: Org }) {
  if (!org.discovered_at) return null;
  return <span className="bs-newco" title={tr("Found by the platform in the news on {}", fmtDate(org.discovered_at))}>{tr("New")}
    <span className="bs-vh">. {tr("Found by the platform in the news on {}", fmtDate(org.discovered_at))}</span></span>;
}

/** The result bar's "Found in the last 30 days" filter: a button with the count while it is off, a removable chip while it is on. */
function DiscoveredFilter({ on, n, onToggle }: { on: boolean; n: number; onToggle: () => void }) {
  if (on) {
    return <button type="button" className="bs-chip" onClick={onToggle} aria-label={tr("Remove filter: {}", tr("Found in the last 30 days"))}>
      <span className="bs-newco" aria-hidden="true">{tr("New")}</span>{tr("Found in the last 30 days")}<span aria-hidden="true">×</span></button>;
  }
  if (n <= 0) return null;
  return <button type="button" className="bs-newco-filter linkish" onClick={onToggle}>
    <span className="bs-newco" aria-hidden="true">{tr("New")}</span>{tr("{} found in the last 30 days", counted(n, ["new company", "new companies"], ["nowa firma", "nowe firmy", "nowych firm"]))}</button>;
}

/** Above "Who is lighting up": which of the listed companies are new (kept apart so the leaders view itself is unchanged). */
function NewInList({ companies }: { companies: Company[] }) {
  const fresh = companies.map((c, i) => ({ c, rank: i + 1 })).filter(({ c }) => c.organization.discovered_at);
  if (fresh.length === 0) return null;
  return <p className="bs-newco-list small"><span className="bs-newco">{tr("New")}</span>{tr("New in this list:")}{" "}
    {fresh.map(({ c, rank }, i) => <span key={c.organization.id}>{i > 0 && ", "}<Link to={`/accounts/${c.organization.id}?story=1`}>{c.organization.name}</Link>{" "}
      <span className="muted">({tr("No. {}", rank)})</span></span>)}</p>;
}

/** Client-side order for the columns the server does not sort by, and the reverse direction for those it does. */
function sorted(list: Company[], sort: string, dir: "asc" | "desc", serverSort: string, kinds: Map<string, Kind>): Company[] {
  const out = [...list];
  const name = (c: Company) => c.organization.name.toLocaleLowerCase();
  const by: Record<string, (a: Company, b: Company) => number> = {
    company: (a, b) => name(a).localeCompare(name(b)),
    signal: (a, b) => signalName(a.signals[0].rule_id, kinds.get(a.signals[0].rule_id)?.name).localeCompare(signalName(b.signals[0].rule_id, kinds.get(b.signals[0].rule_id)?.name)) || name(a).localeCompare(name(b)),
    region: (a, b) => (REGION_SHORT[a.organization.region] ?? "~").localeCompare(REGION_SHORT[b.organization.region] ?? "~") || b.strength - a.strength || name(a).localeCompare(name(b)),
    email: (a, b) => a.organization.people_with_email - b.organization.people_with_email || a.strength - b.strength,
    fit: (a, b) => (a.organization.best_fit?.name ?? "~").localeCompare(b.organization.best_fit?.name ?? "~") || b.strength - a.strength,
  };
  if (by[sort]) {
    out.sort(by[sort]);
    return dir === "desc" ? out.reverse() : out;
  }
  // strength, newest and priority come in order from the server; a column click can turn them round
  return sort === serverSort && dir !== DEFAULT_DIR[sort] ? out.reverse() : out;
}

/* ------------------------------------------------------------------------------------------------ heading: rules and freshness */

function HowItWorks() {
  return <section className="bs-how3" aria-labelledby="bs-how-h">
    <h2 id="bs-how-h" className="bs-sec">{tr("How companies get on this")} <em>{tr("list")}</em></h2>
    <div className="bs-how3-g">
      <div><span className="bs-verdict is-core">{tr("Core")}</span><b>{tr("Counts towards the ranking")}</b><p>{tr(VERDICT_MEANS.core)}</p></div>
      <div><span className="bs-verdict is-test">{tr("To test")}</span><b>{tr("Shown, not yet trusted")}</b><p>{tr(VERDICT_MEANS.test)} {tr("Switch off “Core signals only” to see them.")}</p></div>
      <div><Fingerprint counts={{ SRC: 1, PRG: 2, COM: 1 }} /><b>{tr("Kinds of signal")}</b><p>{tr("One square per family of signal, with the count. Two or more kinds at once is a stronger reason to call.")}</p></div>
      <div><span className="bs-warm"><span className="bs-warm-bar" aria-hidden="true"><i style={{ inlineSize: "60%" }} /></span></span><b>{tr("Stays warm")}</b><p>{tr("Until a tender's deadline, or until the signal's window ends. Pink means 14 days or less.")}</p></div>
      <div><span className="bs-grade is-official"><i aria-hidden="true" />{tr("Official source")}</span><b>{tr("Checked against the source")}</b><p>{tr("Official: their own site, a filing or a notice. Reported: press or a third party. Context-only news stays in")} <Link to="/feed">{tr("All findings")}</Link>.</p></div>
      <div><ResearchMark /><b>{tr("Your research")}</b><p>{tr("Signals from your own lead workbooks, shown once: a story the platform also found stays on its checked signal. They stay warm for 90 days, or until a deadline they give. Switch off “Include your research” to hide them.")}</p></div>
    </div>
  </section>;
}
/** When the sources were last checked, when the next automatic check is due, and a button to check now (with its limits explained). */
function Freshness({ state, updated }: { state: ReturnType<typeof useFreshness>; updated: number | null }) {
  const now = useNow();
  const { fresh: f, error } = state;
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const started = useRef(false);
  const noteId = useId();
  const running = Boolean(f?.running);
  useEffect(() => { if (!running && started.current) { started.current = false; setNote(null); } }, [running]);      // the "checking now" note goes when the check is done
  if (!f) return <aside className="bs-fresh-box" aria-label={tr("How fresh the signals are")}>
    <p className="bs-fresh-line">{error ? tr("Could not read when sources were last checked.") : tr("Reading when sources were last checked")}</p></aside>;

  const manual = f.manual?.running ? f.manual : null;
  const healthy = f.automatic && f.worker;
  const live = f.sources.watched > 0 || Boolean(f.collecting);
  const dot = !live ? "off" : f.running ? "run" : healthy ? "ok" : "warn";
  const lastAt = f.last_checked_at ?? f.last_collected_at ?? null;
  const press = async () => {
    setBusy(true); setNote(null); started.current = false;
    try {
      const r = await post<{ queued: number; skipped: { recent: number; queued: number; limit: number }; freshness: Fresh }>("/api/signals/refresh");
      state.set(r.freshness);
      state.restart();
      started.current = r.queued > 0 && r.freshness.running;
      setNote(r.queued ? tr("Re-reading {} news, tender and job feeds now. The list updates by itself when they are done. Company websites and careers pages are not part of this: they are checked every day, and Check pages now on Accounts checks a list of them at once.", number(r.queued))
        : tr("Every feed was read in the last {} minutes or is already being read. Nothing to add.", f.recent_minutes));
    } catch (e) {
      state.restart();
      setNote(e instanceof ApiError && (e.status === 409 || e.status === 429) ? null : tr("Could not start a check. Try again in a minute."));
    } finally { setBusy(false); }
  };

  let status: React.ReactNode;
  if (manual) status = <>{tr("Re-reading news, tender and job feeds")} · <b>{tr("{} of {} done", number(manual.done), number(manual.jobs))}</b></>;
  else if (f.running) status = <>{tr("Re-reading news, tender and job feeds")}</>;
  else if (lastAt) status = <>{tr("Last checked")} <b><time dateTime={lastAt} title={fmtDateTime(lastAt)}>{since(lastAt, now)}</time></b></>;
  else status = <>{live ? tr("Not checked yet") : tr("No sources switched on yet")}</>;
  const next = !f.running && f.next_check_at ? <> · {tr("next automatic check")} <b><time dateTime={f.next_check_at} title={fmtDateTime(f.next_check_at)}>{when(f.next_check_at, now)}</time></b></> : null;

  const reason = f.blocked === "no_sources" && !live ? tr("New signals appear once an administrator switches sources on in Administration.")
    : f.blocked === "worker" ? tr("Checks are paused: the background worker is not running. Automatic checks start again by themselves when it is back.")
    : f.blocked === "cooldown" && f.cooldown_until ? tr("Checked by hand at {}. You can check again at {}: at most once every {} minutes, so the sources are not overloaded.",
      clock(f.manual?.at ?? f.cooldown_until), clock(f.cooldown_until), f.cooldown_minutes)
    : !f.automatic && f.sources.watched ? tr("Automatic checks are not running right now. You can still check by hand.")
    : null;
  const cadence = f.sources.every_hours ? (f.sources.every_hours[0] === f.sources.every_hours[1]
    ? tr("{} sources, each checked automatically every {} hours.", number(f.sources.watched), f.sources.every_hours[0])
    : tr("{} sources, each checked automatically every {} to {} hours.", number(f.sources.watched), f.sources.every_hours[0], f.sources.every_hours[1])) : null;
  const scans = f.collection?.account_scans;
  const rot = scans?.rotation;
  const daily = (scans?.every_days ?? 1) <= 1;
  const today = scans?.accounts_scanned_today ?? scans?.accounts_scanned_24h ?? 0;
  const coverage = scans && (scans.accounts_watched || rot) ? [
    daily ? tr("Company websites, careers pages and job boards: every watched company is checked daily, {} pages at {} companies; {} checked today.",
      number(scans.endpoints_watched), number(scans.accounts_watched), number(today))
      : tr("Company websites, careers pages and job boards: every watched company is checked every {} days, {} pages at {} companies; {} checked today.",
        scans.every_days, number(scans.endpoints_watched), number(scans.accounts_watched), number(today)),
    rot && rot.targets_checked < rot.targets_total ? tr("{} of {} watched companies have had their first check.", number(rot.targets_checked), number(rot.targets_total)) : "",
    f.collection!.web_search.searches_this_month ? tr("{} web searches this month.", number(f.collection!.web_search.searches_this_month)) : "",
  ].filter(Boolean).join(" ") : null;
  const ai = live && f.ai_reading === "paused" ? tr("This month’s AI reading budget is used up: new articles are collected and read when it renews.") : null;

  return <aside className={`bs-fresh-box is-${dot}`} aria-label={tr("How fresh the signals are")}>
    <p className="bs-fresh-line" role="status" aria-live="polite"><i className="bs-dot" aria-hidden="true" /><span>{status}{next}</span></p>
    {manual && <span className="bs-progress" role="progressbar" aria-label={tr("Feeds re-read")} aria-valuemin={0} aria-valuemax={manual.jobs} aria-valuenow={manual.done}>
      <i style={{ inlineSize: `${manual.jobs ? Math.max(4, (manual.done / manual.jobs) * 100) : 0}%` }} /></span>}
    {f.manual?.feeds?.length && (manual || f.cooldown_until) ? <CheckFeeds manual={f.manual} /> : null}
    {coverage && <p className="bs-fresh-sub">{coverage}</p>}
    {cadence && <p className="bs-fresh-sub">{cadence}{updated && now - updated < 10 * 60_000 ? ` ${tr("List updated at {}.", clock(new Date(updated)))}` : ""}</p>}
    {f.blocked !== "permission" && f.blocked !== "no_sources" && <div className="bs-fresh-act">
      <button type="button" className="bs-refresh" onClick={press} disabled={busy || !f.can_refresh} aria-describedby={reason || note ? noteId : undefined}>
        <IconRefresh />{busy ? tr("Starting") : manual ? tr("Re-reading") : tr("Refresh now")}</button>
    </div>}
    {(reason || note || ai) && <p className="bs-fresh-note" id={noteId}>{note ?? reason}{ai && <span>{(note ?? reason) ? " " : ""}{ai}</span>}</p>}
  </aside>;
}

const FEED_GROUPS: [FeedGroup, string][] = [["news", "News feeds"], ["vendor", "Vendor newsrooms"], ["regulator", "Regulators"], ["tenders", "Tenders"],
  ["jobs", "Job boards"], ["blogs", "Company blogs"]];
const FEED_STATE: Record<CheckFeed["state"], string> = { waiting: "waiting", reading: "reading", done: "done", failed: "failed" };

function feedResult(x: CheckFeed) {
  if (x.state !== "done") return tr(FEED_STATE[x.state]);
  if (x.skipped) return tr("skipped");
  const found = (x.new ?? 0) + (x.changed ?? 0);
  if (!found && !x.signals) return tr("nothing new");
  return [found ? counted(found, ["new item", "new items"], ["nowy wpis", "nowe wpisy", "nowych wpisów"]) : "",
    x.signals ? counted(x.signals, ["signal", "signals"], ["sygnał", "sygnały", "sygnałów"]) : ""].filter(Boolean).join(" · ");
}

/** The feeds of a check by hand, grouped by kind, each with its state and, once read, what it brought. Folded by default: one line. */
function CheckFeeds({ manual }: { manual: NonNullable<Fresh["manual"]> }) {
  const feeds = manual.feeds ?? [];
  const found = feeds.reduce((n, x) => n + (x.new ?? 0) + (x.changed ?? 0), 0);
  const signals = manual.signals ?? 0;
  const summary = manual.running ? tr("Feeds in this check: {}", number(feeds.length))
    : tr("Check by hand done: {} and {} from {} feeds", counted(found, ["new item", "new items"], ["nowy wpis", "nowe wpisy", "nowych wpisów"]),
      counted(signals, ["signal", "signals"], ["sygnał", "sygnały", "sygnałów"]), number(feeds.length));
  return <details className="bs-feeds">
    <summary>{summary}</summary>
    <div className="bs-feeds-body">
      {FEED_GROUPS.map(([g, label]) => {
        const rows = feeds.filter((x) => x.group === g);
        if (!rows.length) return null;
        const done = rows.filter((x) => x.state === "done" || x.state === "failed").length;
        return <section key={g} className="bs-feeds-g" aria-label={tr(label)}>
          <h3 className="bs-feeds-h">{tr(label)} <span>{tr("{} of {} done", number(done), number(rows.length))}</span></h3>
          <ul>{rows.map((x) => <li key={x.source_id} className={`is-${x.state}`}>
            <span className="bs-feed-n" title={x.name}>{x.name}</span>
            <span className="bs-feed-s">{feedResult(x)}</span>
          </li>)}</ul>
        </section>;
      })}
    </div>
  </details>;
}

/* ------------------------------------------------------------------------------------------------ the pulse at the top */

/** The picture at the top: is anything new this week, which kinds of signal are busy, and the one signal to look at first. */
function SignalPulse({ pulse, family, onFamily }: { pulse: Pulse; family: string; onFamily: (f: string) => void }) {
  const max = Math.max(1, ...pulse.families.map((f) => f.d90));
  if (!pulse.companies) return <section className="bs-pulse2 is-quiet" aria-labelledby="bs-pulse-h">
    <h2 id="bs-pulse-h" className="bs-k">{tr("Signal pulse")}</h2>
    <p>{tr("No buying signal in the last {} days yet. Once sources are checked, this shows what is new each week and which kinds of signal are busy.", pulse.days)}</p>
  </section>;
  const news90 = pulse.weeks.reduce((n, w) => n + w.news, 0);
  const tenders = pulse.tenders_soon ?? 0;
  return <section className="bs-pulse2" aria-labelledby="bs-pulse-h">
    <h2 id="bs-pulse-h" className="bs-vh">{tr("Signal pulse")}</h2>
    <div className="bs-p-hero">
      <p className="bs-k">{tr("New this week")}</p>
      <b className="bs-p-big">{number(pulse.week.news)}</b>
      <p>{tr("{} at {}.", pulse.week.news === 1 ? tr("piece of news") : tr("pieces of news"), counted(pulse.week.companies, ["company", "companies"], ["firmie", "firmach", "firmach"]))}{" "}
        {tr("{} at {} in the last 90 days", counted(news90, ["piece of news", "pieces of news"], ["wiadomość", "wiadomości", "wiadomości"]), counted(pulse.companies, ["company", "companies"], ["firmie", "firmach", "firmach"]))}
        {tenders > 0 ? <>{", "}{tr("and {} close in the next 15 days.", counted(tenders, ["tender", "tenders"], ["przetarg", "przetargi", "przetargów"]))}</> : "."}</p>
    </div>

    <div className="bs-pulse-fam">
      <div className="bs-fam-head">
        <p className="bs-k">{tr("Companies by kind of signal · pick one to filter")}</p>
        <p className="bs-fam-keys" aria-hidden="true"><span><i className="w7" />{tr("7 days")}</span><span><i className="w30" />{tr("30 days")}</span><span><i className="w90" />{tr("90 days")}</span></p>
      </div>
      <ul className="bs-fam-rows" aria-label={tr("Companies by kind of signal. Pick one to see only those companies.")}>
        {pulse.families.map((f) => {
          const on = family === f.family;
          const label = tr("{}: {} in the last 7 days, {} in 30 days, {} in 90 days", familyName(f.family), number(f.d7), number(f.d30), number(f.d90));
          return <li key={f.family}>
            <button type="button" className={`bs-famrow${f.d90 ? "" : " is-zero"}`} aria-pressed={on} disabled={!f.d90 && !on} onClick={() => onFamily(f.family)}
              aria-label={label} title={tr(FAMILY[f.family]?.meaning ?? "")}>
              <span className="bs-famrow-n"><Swatch family={f.family} />{familyName(f.family, true)}</span>
              <span className="bs-meter" aria-hidden="true">
                {f.d90 > 0 && <i className="w90" style={{ inlineSize: `${(f.d90 / max) * 100}%` }} />}
                {f.d30 > 0 && <i className="w30" style={{ inlineSize: `${(f.d30 / max) * 100}%` }} />}
                {f.d7 > 0 && <i className="w7" style={{ inlineSize: `${(f.d7 / max) * 100}%` }} />}
              </span>
              <span className="bs-famrow-v" aria-hidden="true"><b>{number(f.d7)}</b><span>{number(f.d30)}</span><span>{number(f.d90)}</span></span>
            </button>
          </li>;
        })}
      </ul>
    </div>

    <div className="bs-p-weeks">
      <p className="bs-k">{pulse.research?.news ? tr("Signals per week") : tr("Verified signals per week")}</p>
      <WeekColumns weeks={pulse.weeks} />
      {(pulse.research?.news ?? 0) > 0 && <p className="bs-p-note small muted">{tr("Includes {} from your research, at {}.",
        counted(pulse.research!.news, ["signal", "signals"], ["sygnał", "sygnały", "sygnałów"]), counted(pulse.research!.companies, ["company", "companies"], ["firmie", "firmach", "firmach"]))}</p>}
    </div>
  </section>;
}
/** Pieces of news per week for the last 13 weeks; this week in navy, the rest lighter. Hover, focus and arrow keys read each week. */
function WeekColumns({ weeks }: { weeks: Pulse["weeks"] }) {
  const [hot, setHot] = useState<number | null>(null);
  const max = Math.max(1, ...weeks.map((w) => w.news));
  const W = 260, H = 84, slot = W / weeks.length, bar = Math.min(12, slot - 4);
  const peak = weeks.reduce((best, w, i) => (w.news > weeks[best].news ? i : best), 0);
  const label = (w: Pulse["weeks"][number], i: number) => tr("{}: {} at {}", i === weeks.length - 1 ? tr("This week") : tr("Week of {}", fmtDate(w.start)),
    w.news === 1 ? tr("1 piece of news") : tr("{} pieces of news", number(w.news)), counted(w.companies, ["company", "companies"], ["firmie", "firmach", "firmach"]));
  const total = weeks.reduce((n, w) => n + w.news, 0);
  return <div className="bs-weeks">
    <svg viewBox={`0 0 ${W} ${H + 14}`} role="img" tabIndex={0}
      aria-label={tr("News per week for the last 13 weeks: {} in all, {} this week. Use the arrow keys to read each week.", number(total), number(weeks[weeks.length - 1]?.news ?? 0))}
      onKeyDown={(e) => {
        if (e.key === "ArrowRight" || e.key === "ArrowLeft") { e.preventDefault(); setHot((h) => Math.max(0, Math.min(weeks.length - 1, (h ?? weeks.length) + (e.key === "ArrowRight" ? 1 : -1)))); }
        if (e.key === "Escape") setHot(null);
      }} onBlur={() => setHot(null)} onPointerLeave={() => setHot(null)}>
      <line x1="0" x2={W} y1={H + 0.5} y2={H + 0.5} className="bs-axis" />
      {weeks.map((w, i) => {
        const h = w.news ? Math.max(3, (w.news / max) * (H - 14)) : 0;
        const x = i * slot + (slot - bar) / 2;
        return <g key={i} className={`bs-wk${i === weeks.length - 1 ? " is-now" : ""}${hot === i ? " is-hot" : ""}`} onPointerEnter={() => setHot(i)}>
          <rect className="bs-wk-hit" x={i * slot} y="0" width={slot} height={H + 14} />
          {h > 0 && <rect className="bs-wk-bar" x={x} y={H - h} width={bar} height={h} />}
          {(i === peak && w.news > 0 && i !== weeks.length - 1) || (i === weeks.length - 1 && w.news > 0)
            ? <text x={x + bar / 2} y={H - h - 4} textAnchor="middle" className="bs-wk-v">{number(w.news)}</text> : null}
        </g>;
      })}
    </svg>
    <p className="bs-weeks-axis" aria-hidden="true"><span>{tr("13 weeks ago")}</span><span>{tr("This week")}</span></p>
    <p className="bs-weeks-tip" aria-live="polite">{hot != null ? label(weeks[hot], hot) : ""}</p>
    <div className="bs-vh"><table><caption>{tr("News per week")}</caption><thead><tr><th scope="col">{tr("Week")}</th><th scope="col">{tr("News")}</th><th scope="col">{tr("Companies")}</th></tr></thead>
      <tbody>{weeks.map((w, i) => <tr key={i}><td>{i === weeks.length - 1 ? tr("This week") : tr("Week of {}", fmtDate(w.start))}</td><td>{w.news}</td><td>{w.companies}</td></tr>)}</tbody></table></div>
  </div>;
}

/* ------------------------------------------------------------------------------------------------ the table */

function SortHead({ k, label, sort, dir, onSort, className }: { k: string; label: string; sort: string; dir: "asc" | "desc"; onSort: (k: string) => void; className?: string }) {
  const on = sort === k;
  return <th scope="col" className={className} aria-sort={on ? (dir === "asc" ? "ascending" : "descending") : "none"}>
    <button type="button" className={`bs-th${on ? " on" : ""}`} onClick={() => onSort(k)}>{tr(label)}
      <svg className={`bs-sorti${on ? ` ${dir}` : ""}`} viewBox="0 0 10 12" aria-hidden="true"><path d="M5 1L8.5 5h-7zM5 11L1.5 7h7z" /></svg></button>
  </th>;
}

function CompanyTable({ companies, kinds, sort, dir, onSort, canPeople, canCampaign, focus }: {
  companies: Company[]; kinds: Map<string, Kind>; sort: string; dir: "asc" | "desc"; onSort: (k: string) => void; canPeople: boolean; canCampaign: boolean; focus: string;
}) {
  const ref = useRef<HTMLTableElement>(null);
  const move = (e: React.KeyboardEvent<HTMLButtonElement>) => {
    const keys = ["ArrowDown", "ArrowUp", "Home", "End"];
    if (!keys.includes(e.key) || !ref.current) return;
    const all = Array.from(ref.current.querySelectorAll<HTMLButtonElement>(".bs-toggle"));
    const i = all.indexOf(e.currentTarget);
    const next = e.key === "Home" ? 0 : e.key === "End" ? all.length - 1 : i + (e.key === "ArrowDown" ? 1 : -1);
    if (all[next]) { e.preventDefault(); all[next].focus(); }
  };
  return <section className="bs-tbl" aria-label={tr("Companies with a buying signal")}>
    <table ref={ref} className="bs-t3">
      <caption className="bs-vh">{tr("Companies with a buying signal. Open a row for the evidence, the people and what to do next.")}</caption>
      <thead><tr>
        <SortHead k="company" label="Company" sort={sort} dir={dir} onSort={onSort} className="c-co" />
        <SortHead k="newest" label="Signals" sort={sort} dir={dir} onSort={onSort} className="c-sigs" />
        <th scope="col" className="c-kinds">{tr("Kinds")}</th>
        <th scope="col" className="c-warm">{tr("Stays warm")}</th>
        <SortHead k="strength" label="Verdict" sort={sort} dir={dir} onSort={onSort} className="c-v" />
        <th scope="col" className="c-x"><span className="bs-vh">{tr("Details")}</span></th>
      </tr></thead>
      {companies.map((c) => <CompanyRow key={c.organization.id} c={c} kinds={kinds} canPeople={canPeople} canCampaign={canCampaign} focus={focus} onKey={move} />)}
    </table>
  </section>;
}

const shortDay = (v: string | null) => (v ? new Date(v).toLocaleDateString(getLanguage() === "pl" ? "pl-PL" : "en-GB", { day: "numeric", month: "short" }) : "");

function CompanyRow({ c, kinds, canPeople, canCampaign, focus, onKey }: {
  c: Company; kinds: Map<string, Kind>; canPeople: boolean; canCampaign: boolean; focus: string; onKey: (e: React.KeyboardEvent<HTMLButtonElement>) => void;
}) {
  const [open, setOpen] = useState(false);
  const panel = useId();
  const org = c.organization;
  const top = c.signals[0];
  const fresh = c.age_days != null && c.age_days <= FRESH_DAYS;
  const meta = [countryName(org.country) ?? tr("Country unknown"), org.sector && org.sector !== "other" ? sectorName(org.sector) : null].filter(Boolean).join(" · ");
  const toggle = (e: React.MouseEvent) => { if (!(e.target as HTMLElement).closest("a,button")) setOpen((o) => !o); };
  const chips = c.signals.slice(0, 3);
  return <tbody className={`bs-tb${open ? " is-open" : ""}`}>
    <tr className="bs-tr" onClick={toggle}>
      <td className="c-co">
        <div className="bs-co-line">
          <CompanyAvatar name={org.name} small logo={org.logo_url} />
          <div className="bs-co-text">
            <Link className="bs-co-name" to={`/accounts/${org.id}?event=${top.event_id}`}>{org.name}</Link> <AccountTier t={org.tier} /><NewMark org={org} />
            <span className="bs-co-sub">{fresh && <span className="bs-vh">{tr("News in the last two weeks")}. </span>}{meta}
              {org.list_priority && /^P[123]$/.test(org.list_priority) && <span className={`acc-p acc-${org.list_priority.toLowerCase()}`} title={tr("Lead list priority {}", org.list_priority)}>{org.list_priority}</span>}</span>
          </div>
        </div>
      </td>
      <td className="c-sigs">
        <span className="bs-sigs">{chips.map((s) => <span key={s.id} className="bs-sigchip" title={describe(s, org).what}>
          <Swatch ruleId={s.rule_id} />{kindName(s, kinds.get(s.rule_id)?.name)}{s.origin === YOUR_RESEARCH && <ResearchMark workbook={s.workbook} className="is-small" />}
          <small> · {s.tender?.deadline ? closesIn(s.tender.deadline) : shortDay(s.happened) || tr("Date unknown")}</small></span>)}
          {c.signals.length > chips.length && <span className="bs-sigchip is-more">{tr("+{} more", c.signals.length - chips.length)}</span>}</span>
      </td>
      <td className="c-kinds"><Fingerprint counts={c.family_counts} /></td>
      <td className="c-warm">{c.warm?.until ? <WarmBar w={c.warm} /> : <span className="bs-warm-none">{tr("No end date")}</span>}</td>
      <td className="c-v"><VerdictMark v={c.verdict} note={(c.signals.find((s) => s.verdict === c.verdict) ?? top).evidence_note} /></td>
      <td className="c-x"><button type="button" className="bs-toggle" aria-expanded={open} aria-controls={panel} onClick={() => setOpen(!open)} onKeyDown={onKey}
        aria-label={open ? tr("Hide details for {}", org.name) : tr("Show details for {}", org.name)}><Chevron className="bs-chev-t" /></button></td>
    </tr>
    <tr className="bs-detail" id={panel} hidden={!open}>
      <td colSpan={6}>{open && <CompanyDetail c={c} kinds={kinds} canPeople={canPeople} canCampaign={canCampaign} focus={focus} />}</td>
    </tr>
  </tbody>;
}

/** One signal's evidence in an opened row: what it is, what happened, the words on the page, and where it was read. */
function Evidence({ s, org, kind }: { s: Signal; org: Org; kind?: Kind }) {
  const d = describe(s, org);
  const language = getLanguage();
  const href = safeHref(s.tender?.url ?? s.evidence.url);
  let host = "";
  try { host = href ? new URL(href).hostname.replace(/^www\./, "") : ""; } catch { host = ""; }
  const quote = s.evidence.quote && !covers(s.evidence.quote, d.what) ? s.evidence.quote : null;
  const translation = language === "en" && quote && s.evidence.translation && !covers(s.evidence.translation, quote) ? s.evidence.translation : null;
  const published = s.evidence.published_at ?? s.happened;
  return <li className="bs-ev3">
    <Swatch ruleId={s.rule_id} />
    <div>
      <p className="bs-ev3-h"><b>{kindName(s, kind?.name)}</b><VerdictMark v={s.verdict} note={s.evidence_note} />
        {s.origin === YOUR_RESEARCH && <ResearchMark workbook={s.workbook} />}
        {s.happened && <time dateTime={s.happened} title={fmtDate(s.happened)}>{ago(s.happened)}</time>}</p>
      <p className="bs-ev3-t">{d.what}</p>
      {s.origin === YOUR_RESEARCH && s.next_step && <p className="yr-next"><b>{tr("Recommended action")}</b>{s.next_step}</p>}
      {s.tender && <TenderFacts t={s.tender} />}
      {quote && <q className="bs-ev3-q">{quote}</q>}
      {translation && <p className="bs-ev3-tr">{tr("English translation")}: “{translation}”</p>}
      <p className="bs-ev3-src">
        {s.evidence.grade && <span className={`bs-grade is-${s.evidence.grade}`} title={s.evidence.grade === "official"
          ? tr("Official: their own site, a filing or a notice") : tr("Reported: press or a third party")}><i aria-hidden="true" />{s.evidence.grade === "official" ? tr("Official source") : tr("Reported source")}</span>}
        {href && <a href={href} target="_blank" rel="noreferrer noopener" onClick={() => trackSourceOpened({ organization_id: org.id, where: "evidence" })}>{host || tr("Open the source")} ↗</a>}
        {published && <span>{fmtDate(published)}</span>}
        {s.origin === YOUR_RESEARCH && s.workbook && <span>{tr("From {}", s.workbook)}</span>}
        {s.also_in_research && <span className="yr-also">{tr("Also in your research ({})", s.also_in_research)}</span>}
        {s.more > 0 && <span>{tr("and {} earlier", number(s.more))}</span>}
      </p>
    </div>
  </li>;
}

/** Everything about one company, in an opened row: the evidence for every signal on the left; why it matters, what to check first, the
 *  people and the next step on the right. */
/* ------------------------------------------------------------------------------------------------ the pieces of a card and of an opened row */

/** A tender's own facts: when it closes and what it is worth. Only what the notice states. */
function TenderFacts({ t }: { t: Tender }) {
  const value = worth(t);
  if (!t.deadline && !value) return null;
  const soon = t.deadline ? daysUntil(t.deadline) <= 14 : false;
  return <p className="bs-facts">
    {t.deadline && <span className={`bs-fact${soon ? " is-soon" : ""}`}><b>{closesIn(t.deadline)}</b><span>{fmtDate(t.deadline)}</span></span>}
    {value && <span className="bs-fact"><b>{value}</b><span>{tr("contract value")}</span></span>}
  </p>;
}

/** The people to talk to, named, with their role and whether we have an email and a LinkedIn page; or one clear next step when nobody is on file. */
function People({ org, canPeople, limit = 2 }: { org: Org; canPeople: boolean; limit?: number }) {
  const list = org.contacts;
  const more = Math.max(0, (org.contacts_total ?? 0) - Math.min(limit, list?.length ?? 0));
  const company = `/accounts/${org.id}?tab=people`;
  if (list && list.length > 0) return <div className="bs-ppl">
    <p className="bs-lab">{tr("Who to talk to")}</p>
    <ul>{list.slice(0, limit).map((p) => <li key={p.id}>
      <Link className="bs-pp-who" to={`/people/${p.id}`}><span className="bs-pp-n">{p.name}</span>{p.title && <span className="bs-pp-r">{p.title}</span>}</Link>
      <span className="bs-pp-c"><span className={p.email ? "on" : ""}>{p.email ? tr("Email ✓") : tr("No email")}</span>{p.linkedin && <span className="on">LinkedIn</span>}</span>
    </li>)}</ul>
    {more > 0 && <Link className="bs-pp-more" to={company}>{tr("{} more at this company", number(more))}</Link>}
  </div>;
  if (list) return <div className="bs-ppl is-none">
    <p className="bs-lab">{tr("Who to talk to")}</p>
    <p className="bs-pp-none"><span>{tr("No contacts yet")}</span><Link to={company}>{tr("Find people with Exa")} →</Link></p>
  </div>;
  // an older answer, or someone who may not see names: the counts, as before
  if (!canPeople || !org.people) return null;
  return <div className="bs-ppl"><p className="bs-lab">{tr("Who to talk to")}</p>
    <p className="bs-pp-none"><span>{tr("{}, {} with email", counted(org.people, ["person", "people"], ["osoba", "osoby", "osób"]), number(org.people_with_email))}</span>
      <Link to={`/people?q=${encodeURIComponent(org.name)}`}>{tr("See the people")} →</Link></p></div>;
}

/** The source behind one signal, and only what the card does not already say: the quote is left out when it repeats a line that is shown. */
function Source({ s, org, shown }: { s: Signal; org: Org; shown: (string | null | undefined)[] }) {
  const language = getLanguage();
  const href = safeHref(s.tender?.url ?? s.evidence.url);
  const published = s.evidence.published_at ?? s.happened;
  const quote = s.evidence.quote && !shown.some((t) => covers(s.evidence.quote, t)) ? s.evidence.quote : null;
  const translation = language === "en" && quote && s.evidence.translation && !covers(s.evidence.translation, quote) ? s.evidence.translation : null;
  const where = s.evidence.source || (s.tender ? tr("Official notice") : null);
  return <div className="bs-evi">
    <p className="bs-lab">{tr("Source")}</p>
    {quote && <blockquote>“{quote}”{translation && <span>{tr("English translation")}: “{translation}”</span>}</blockquote>}
    <p className="bs-evi-src">
      {href && <a href={href} target="_blank" rel="noreferrer noopener" onClick={() => trackSourceOpened({ organization_id: org.id, where: "evidence" })}>{tr("Open the source")} ↗</a>}
      <span className="bs-evi-meta">
        {s.evidence.grade && <span className={`bs-grade is-${s.evidence.grade}`} title={s.evidence.grade === "official"
          ? tr("Official: their own site, a filing or a notice") : tr("Reported: press or a third party")}><i aria-hidden="true" />{s.evidence.grade === "official" ? tr("Official source") : tr("Reported source")}</span>}
        {where && <span>{where}</span>}
        {published && <span>{tr("published {}", fmtDate(published))}</span>}
        <span>{s.origin === YOUR_RESEARCH ? (s.workbook ? tr("From your research: {}. Not checked by the platform.", s.workbook) : tr("From your research. Not checked by the platform."))
          : s.tender ? tr("Confirmed by the official notice") : tr("Checked against the original page")}</span>
        {s.also_in_research && <span className="yr-also">{tr("Also in your research ({})", s.also_in_research)}</span>}
        {s.more > 0 && <span>{tr("and {} earlier", number(s.more))}</span>}
      </span>
    </p>
  </div>;
}

/** One signal at a company. With `full` it says what it is, when, what happened and why it matters; without, only the source (the card already says the rest). */
function SignalBlock({ s, org, kind, full }: { s: Signal; org: Org; kind?: Kind; full: boolean }) {
  const d = describe(s, org);
  const fresh = s.age_days != null && s.age_days <= FRESH_DAYS;
  const why = whyOf(s);
  const wants = (getLanguage() === "pl" && s.tender?.wants_pl?.length ? s.tender.wants_pl : s.tender?.wants) ?? [];
  return <li className="bs-sd">
    {full && <>
      <p className="bs-sd-k"><Swatch ruleId={s.rule_id} /><b>{kindName(s, kind?.name)}</b><VerdictMark v={s.verdict} note={s.evidence_note} />
        {s.origin === YOUR_RESEARCH && <ResearchMark workbook={s.workbook} />}
        <time className={fresh ? "is-fresh" : ""} dateTime={s.happened ?? undefined}>{fresh && <i className="bs-new" aria-hidden="true" />}{ago(s.happened) || tr("Date unknown")}</time></p>
      <p className="bs-sd-t">{d.what}</p>
      {d.more && <p className="bs-sd-scope">{d.more}</p>}
      {s.tender && <TenderFacts t={s.tender} />}
      {wants.length > 0 && <ul className="bs-wants" aria-label={tr("What the buyer asks for")}>{wants.slice(0, 4).map((w) => <li key={w}>{w}</li>)}</ul>}
      {why && <p className="bs-sd-why"><b>{tr("Why it matters")}</b> {why}</p>}
      <OfferLine o={s.offer} />
      {s.evidence_note && <p className="bs-sd-proof"><b>{tr("Evidence for this kind of signal")}</b> {s.evidence_grade && EVIDENCE_LABEL[s.evidence_grade] ? `${tr(EVIDENCE_LABEL[s.evidence_grade])}. ` : ""}{tr(s.evidence_note)}</p>}
      <WarmBar w={s.warm} />
    </>}
    <Source s={s} org={org} shown={[d.what, d.more, s.summary, s.tender?.title]} />
    {full && <><Feedback itemKey={`signal:${org.id}:${s.id}`} shownOn="signals" /><SaveSignal itemKey={`signal:${org.id}:${s.id}`} /></>}
  </li>;
}

/** Everything about one company, in an opened row: the evidence for every signal on the left; why it matters, what to check first, the
 *  people and the next step on the right. */
function CompanyDetail({ c, kinds, canPeople, canCampaign, focus }: { c: Company; kinds: Map<string, Kind>; canPeople: boolean; canCampaign: boolean; focus: string }) {
  const org = c.organization;
  const top = c.signals[0];
  const why = whyOf(top);
  const check = Array.from(new Set(c.signals.flatMap((s) => s.check_first ?? []))).slice(0, 3);
  const rules = focus && /^[A-Z]{3}-\d{2}$/.test(focus) && !focus.startsWith("RES") ? focus : (c.signals.find((s) => !s.rule_id.startsWith("RES")) ?? top).rule_id;
  return <div className="bs-det3">
    <div className="bs-det3-ev">
      <p className="bs-k">{c.signals.some((s) => s.origin === YOUR_RESEARCH)
        ? tr("Evidence · checked against the original page, or from your research") : tr("Evidence · checked against the original page")}</p>
      <ol>{c.signals.map((s) => <Evidence key={s.id} s={s} org={org} kind={kinds.get(s.rule_id)} />)}</ol>
    </div>
    <div className="bs-det3-side">
      {(why || top.offer !== undefined) && <div className="bs-box is-offer">{why && <><p className="bs-k">{tr("Why it matters to us")}</p><p>{why}</p></>}
        {org.best_fit && <p className="bs-box-fit">{tr("Best fit")}: <b>{tr(org.best_fit.name)}</b></p>}
        <OfferLine o={top.offer} /></div>}
      {check.length > 0 && <div className="bs-box"><p className="bs-k">{tr("Check first")}</p><ul>{check.map((q) => <li key={q}>{tr(q)}</li>)}</ul></div>}
      <div className="bs-box"><People org={org} canPeople={canPeople} limit={3} /></div>
      <p className="bs-det3-act">
        <Link className="bs-btn is-main" to={`/accounts/${org.id}?event=${top.event_id}`}>{tr("Open company")}</Link>
        {canCampaign && <Link className="bs-btn" to={`/campaigns/new?rules=${rules}`}>{tr("Start a campaign")}</Link>}
      </p>
      <Feedback itemKey={`signal:${org.id}:${top.id}`} shownOn="signals" />
      <SaveSignal itemKey={`signal:${org.id}:${top.id}`} />
    </div>
  </div>;
}

/* ------------------------------------------------------------------------------------------------ cards (a phone) and the sector map */

/** One company as a card, read top to bottom: who (and its tier), what happened, how strong and how recent, why it matters to us, then the
 *  next step (a named person, or how to find one) and one action. The evidence opens underneath and adds only the source. */
function SignalCard({ c, kinds, canPeople, canCampaign }: { c: Company; kinds: Map<string, Kind>; canPeople: boolean; canCampaign: boolean }) {
  const [open, setOpen] = useState(false);
  const panel = useId();
  const org = c.organization;
  const top = c.signals[0];
  const others = c.signals.slice(1);
  const kind = kinds.get(top.rule_id);
  const fresh = top.age_days != null && top.age_days <= FRESH_DAYS;
  const d = describe(top, org);
  const why = whyOf(top);
  const reason = reasonOf(c.strength_reason);
  const level = tr(LEVEL[c.strength] ?? "Good");
  const place = [countryName(org.country), org.segment].filter(Boolean).join(" · ");
  const link = `/accounts/${org.id}?event=${top.event_id}`;
  const otherNames = Array.from(new Set(others.map((s) => kindName(s, kinds.get(s.rule_id)?.name))));
  return <li className={`bs-card bs-c4 is-s${c.strength}`}>
    <header className="bs-c4-h">
      <Link className="bs-c4-co" to={link} aria-label={tr("Open company {}", org.name)}>
        <CompanyAvatar name={org.name} logo={org.logo_url} />
        <span className="bs-c4-id">
          <span className="bs-c4-name">{org.name}<NewMark org={org} /></span>
          <span className="bs-c4-sub"><span>{place || tr("Country unknown")}</span>
            {org.list_priority && /^P[123]$/.test(org.list_priority) && <span className={`acc-p acc-${org.list_priority.toLowerCase()}`} title={tr("Lead list priority {}", org.list_priority)}>{org.list_priority}</span>}</span>
        </span>
      </Link>
    </header>

    <p className="bs-c4-kind"><Swatch ruleId={top.rule_id} /><span>{kindName(top, kind?.name)}</span>{top.origin === YOUR_RESEARCH && <ResearchMark workbook={top.workbook} />}
      <span className="bs-c4-ev"><VerdictMark v={c.verdict} note={(c.signals.find((s) => s.verdict === c.verdict) ?? top).evidence_note} /><Fingerprint counts={c.family_counts} /></span></p>
    <p className="bs-c4-t">{d.what}</p>
    {d.more && <p className="bs-c4-m">{d.more}</p>}

    <p className="bs-c4-meta">
      <span className={`bs-c4-pill bs-c4-lvl is-s${c.strength}`} title={reason || undefined}><Bars n={c.strength} /><b>{level}</b>{reason && <span className="bs-vh">. {reason}</span>}</span>
      <time className={`bs-c4-pill${fresh ? " is-fresh" : ""}`} dateTime={top.happened ?? undefined} title={top.happened ? fmtDate(top.happened) : undefined}>
        {fresh && <i className="bs-new" aria-hidden="true" />}{ago(top.happened) || tr("Date unknown")}</time>
      {top.tender?.deadline && <span className={`bs-c4-pill${daysUntil(top.tender.deadline) <= 14 ? " is-soon" : ""}`} title={fmtDate(top.tender.deadline)}>{closesIn(top.tender.deadline)}</span>}
      {top.tender && worth(top.tender) && <span className="bs-c4-pill">{worth(top.tender)}</span>}
      <AccountTier t={org.tier} />
    </p>
    {!c.warm?.closes && <WarmBar w={c.warm} />}

    {why && <p className="bs-c4-why"><b>{tr("Why it matters")}</b> {why}</p>}
    <OfferLine o={top.offer} className="bs-c4-offer" />
    {(org.best_fit || otherNames.length > 0) && <p className="bs-c4-tags">
      {org.best_fit && <span className="bs-c4-tag is-fit" title={org.best_fit.reason ?? undefined}><span>{tr("Best fit")}</span> <b>{tr(org.best_fit.name)}</b></span>}
      {otherNames.length > 0 && <span className="bs-c4-tag" title={otherNames.join(" · ")}><span>{tr("Also")}</span> <b>{otherNames.slice(0, 2).join(" · ")}</b>{otherNames.length > 2 && ` ${tr("+{} more", otherNames.length - 2)}`}</span>}
    </p>}

    <NextStep org={org} kind={kind} canPeople={canPeople} />
    <footer className="bs-card-f">
      <Link className="bs-btn is-main" to={link}>{tr("Open company")}</Link>
      <button type="button" className="bs-btn" aria-expanded={open} aria-controls={panel} onClick={() => setOpen(!open)}>{tr("Evidence")}<Chevron className="bs-chev-t" /></button>
    </footer>
    <div className="bs-card-x" id={panel} hidden={!open}>{open && <>
      <ol className="bs-dt-sigs">
        <SignalBlock s={top} org={org} kind={kind} full={false} />
        {others.length > 0 && <li className="bs-also-h"><p className="bs-lab">{tr("Also at this company")}</p></li>}
        {others.map((s) => <SignalBlock key={s.id} s={s} org={org} kind={kinds.get(s.rule_id)} full />)}
      </ol>
      {canCampaign && org.people_with_email > 0 && !top.rule_id.startsWith("RES") && <p className="bs-card-camp"><Link to={`/campaigns/new?rules=${top.rule_id}`}>{tr("Start a campaign with this signal")} →</Link></p>}
    </>}</div>
  </li>;
}

/** A card's next step in one line: the best person to write to, or how to find one. */
function NextStep({ org, kind, canPeople }: { org: Org; kind?: Kind; canPeople: boolean }) {
  const list = org.contacts;
  const company = `/accounts/${org.id}?tab=people`;
  let body: React.ReactNode = null;
  if (list && list.length > 0) {
    const p = list[0];
    const more = Math.max(0, (org.contacts_total ?? list.length) - 1);
    body = <>
      <Link className="bs-c4-who" to={`/people/${p.id}`}><b>{p.name}</b>{p.title && <span>{p.title}</span>}</Link>
      <span className="bs-c4-reach">
        <span className={p.email ? "on" : ""}>{p.email ? tr("Email ✓") : tr("No email")}</span>
        {p.linkedin && <span className="on">LinkedIn</span>}
        {more > 0 && <Link to={company}>{tr("+{} more", more)}</Link>}
      </span>
    </>;
  } else if (list) {
    body = <>
      <span className="bs-c4-who is-none">{kind?.who_to_contact ? tr("Look for: {}", tr(kind.who_to_contact)) : tr("No contacts yet")}</span>
      <Link className="bs-c4-find" to={company}>{tr("Find people with Exa")} →</Link>
    </>;
  } else if (canPeople && org.people) {
    body = <>
      <span className="bs-c4-who is-none">{tr("{}, {} with email", counted(org.people, ["person", "people"], ["osoba", "osoby", "osób"]), number(org.people_with_email))}</span>
      <Link className="bs-c4-find" to={`/people?q=${encodeURIComponent(org.name)}`}>{tr("See the people")} →</Link>
    </>;
  } else if (kind?.who_to_contact) {
    body = <span className="bs-c4-who is-none">{tr("Look for: {}", tr(kind.who_to_contact))}</span>;
  }
  if (!body) return null;
  return <div className="bs-c4-next"><p className="bs-lab">{tr("Next step")}</p><div className="bs-c4-next-b">{body}</div></div>;
}

/** Sector by family of signal: one circle per cell, bigger with more companies. A click opens those companies as a list. */
function SectorMap({ rows, sector, family, windowLabel, onPick }: { rows: SectorRow[]; sector: string; family: string; windowLabel: string;
  onPick: (sector: string, family: string) => void }) {
  const fams = ALL_FAMILIES.filter((f) => rows.some((r) => r.families[f]));
  const max = Math.max(1, ...rows.flatMap((r) => fams.map((f) => r.families[f] ?? 0)));
  let best: { r: SectorRow; f: string; n: number } | null = null;
  for (const r of rows) for (const f of fams) { const n = r.families[f] ?? 0; if (n > (best?.n ?? 0)) best = { r, f, n }; }
  return <section className="bs-map" aria-labelledby="bs-map-h">
    <div className="bs-map-head">
      <h2 id="bs-map-h" className="bs-sec">{tr("Sector")} × <em>{tr("kind of signal")}</em></h2>
      <p>{tr("{} · the bigger the circle, the more companies", windowLabel.charAt(0).toUpperCase() + windowLabel.slice(1))}</p>
    </div>
    {rows.length === 0 ? <p className="bs-map-empty">{tr("No company to place on the map with these filters.")}</p> : <>
      <div className="bs-map-scroll" tabIndex={0} role="region" aria-label={tr("Sector map")}>
        <table className="bs-map-t">
          <caption className="bs-vh">{tr("Companies with a buying signal, by sector and kind of signal. Each number is a count of companies; pick one to list them.")}</caption>
          <thead><tr><th scope="col"><span className="bs-vh">{tr("Sector")}</span></th>
            {fams.map((f) => <th key={f} scope="col"><Swatch family={f} /><span>{familyName(f, true)}</span></th>)}
            <th scope="col" className="bs-map-tot">{tr("Companies")}</th></tr></thead>
          <tbody>{rows.map((r, ri) => <tr key={r.sector} className={sector === r.sector ? "is-on" : ""}>
            <th scope="row">{sectorName(r.sector)}</th>
            {fams.map((f, fi) => {
              const n = r.families[f] ?? 0;
              const size = Math.round(28 + 26 * Math.sqrt(n / max));
              const on = sector === r.sector && family === f;
              return <td key={f}>{n > 0
                ? <button type="button" className={`bs-map-dot bs-fam bs-fam-${f.toLowerCase()}${on ? " is-on" : ""}`}
                    style={{ inlineSize: size, blockSize: size, "--d": ri + fi } as React.CSSProperties} onClick={() => onPick(r.sector, f)}
                    aria-label={tr("{}, {}: {}. Show them", sectorName(r.sector), familyName(f), counted(n, ["company", "companies"], ["firma", "firmy", "firm"]))}>{number(n)}</button>
                : <span className="bs-map-none" aria-hidden="true" />}</td>;
            })}
            <td className="bs-map-tot">{number(r.companies)}</td>
          </tr>)}</tbody>
        </table>
      </div>
      <p className="bs-map-note">{best && <><b>{tr("Reading it")}:</b> {tr("the biggest group is {} with {}: {}.", sectorName(best.r.sector).toLowerCase(), familyName(best.f, true).toLowerCase(),
        counted(best.n, ["company", "companies"], ["firma", "firmy", "firm"]))} </>}
        {tr("A company with two kinds of signal counts in both columns. The map follows the region, search, time window and “Core signals only”.")}</p>
    </>}
  </section>;
}

/* ------------------------------------------------------------------------------------------------ who is lighting up */

/** Where a company's heat comes from: each part, the most it can add, and what it measures (the server's HEAT_WEIGHTS). */
const HEAT_PARTS: [HeatPart, string, number, string][] = [
  ["kinds", "Kinds of signal", 35, "Different families of signal at once, the best sign there is. Full at four."],
  ["core", "Core signals", 20, "Kinds of signal proven to lead to buying. Full at two."],
  ["strength", "Strength", 18, "The strongest signal. An open tender or a call for outside help counts as the strongest."],
  ["fresh", "Freshness", 15, "How new the newest signal is. It halves every 30 days."],
  ["signals", "Number of signals", 12, "Pieces of news. Full at six."],
];
const heatOf = (c: Company) => c.heat?.score ?? 0;
function byHeat(a: Company, b: Company) {
  return heatOf(b) - heatOf(a) || (b.heat?.families ?? 0) - (a.heat?.families ?? 0) || (b.latest ?? "").localeCompare(a.latest ?? "")
    || a.organization.name.localeCompare(b.organization.name);
}
/** The points behind a heat score, in words, for the tooltip and screen readers. */
const heatSaid = (h: Heat) => tr("Heat {} of 100: {}", h.score, HEAT_PARTS.map(([k, label]) => `${tr(label)} ${Math.round(h.parts[k] ?? 0)}`).join(", "));
/** Why a company is hot, in a few words: how many kinds, how many core, how new. */
function heatReason(c: Company): string {
  const h = c.heat;
  const fams = h?.families ?? c.families?.length ?? 0;
  return [counted(fams, ["kind of signal", "kinds of signal"], ["rodzaj sygnału", "rodzaje sygnałów", "rodzajów sygnałów"]),
    h?.core ? tr("{} core", number(h.core)) : null,
    c.latest ? tr("newest {}", ago(c.latest)) : null].filter(Boolean).join(" · ");
}

/** The heat score as a ring that fills to the score. */
function HeatRing({ h, big = false, d = 0 }: { h?: Heat; big?: boolean; d?: number }) {
  const score = h?.score ?? 0;
  const size = big ? 96 : 48, r = big ? 40 : 19, w = big ? 7 : 4;
  const length = 2 * Math.PI * r;
  return <span className={`bs-ring${big ? " is-big" : ""}`} title={h ? heatSaid(h) : undefined} style={{ "--d": d } as React.CSSProperties}>
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden="true">
      <circle className="bs-ring-tr" cx={size / 2} cy={size / 2} r={r} strokeWidth={w} />
      <circle className="bs-ring-v" cx={size / 2} cy={size / 2} r={r} strokeWidth={w} style={{ strokeDasharray: `${((score / 100) * length).toFixed(1)} ${length.toFixed(1)}` }} />
    </svg>
    <b aria-hidden="true">{score}</b>
    <span className="bs-vh">{h ? heatSaid(h) : tr("Heat {} of 100", score)}</span>
  </span>;
}

/** News per week for the last 13 weeks, one cell each, darker with more; this week on the right, marked. */
function HeatStrip({ weeks }: { weeks?: number[] }) {
  if (!weeks?.length) return null;
  const total = weeks.reduce((n, w) => n + w, 0);
  const now = weeks[weeks.length - 1];
  const level = (n: number) => (n <= 0 ? 0 : n === 1 ? 1 : n === 2 ? 2 : n <= 4 ? 3 : 4);
  const start = (i: number) => new Date(Date.now() - (weeks.length - i) * 7 * 86_400_000).toISOString();
  return <span className="bs-strip" role="img"
    aria-label={tr("{} in the last 13 weeks, {} this week", counted(total, ["piece of news", "pieces of news"], ["wiadomość", "wiadomości", "wiadomości"]), number(now))}>
    {weeks.map((n, i) => <i key={i} className={`l${level(n)}${i === weeks.length - 1 ? " is-now" : ""}`}
      title={`${i === weeks.length - 1 ? tr("This week") : tr("Week of {}", fmtDate(start(i)))}: ${number(n)}`} />)}
  </span>;
}

/** The one signal to read first: the strongest, newest one, with what happened in a line. */
function TopSignal({ c, kinds, long = false }: { c: Company; kinds: Map<string, Kind>; long?: boolean }) {
  const s = c.signals[0];
  if (!s) return null;
  const what = describe(s, c.organization).what;
  return <span className="bs-lead-sig">
    <span className="bs-lead-sig-k"><Swatch ruleId={s.rule_id} /><b>{kindName(s, kinds.get(s.rule_id)?.name)}</b>{s.origin === YOUR_RESEARCH && <ResearchMark workbook={s.workbook} className="is-small" />}
      {s.happened && <time dateTime={s.happened} title={fmtDate(s.happened)}>{ago(s.happened)}</time>}</span>
    <span className="bs-lead-sig-t" title={what}>{clip(what, long ? 160 : 90)}</span>
  </span>;
}

/** The change in heat over 14 days next to a ring: green up, muted down, "new" when the company had no heat then. Nothing while there is
 * no snapshot that old (the side cards say when changes start to show). */
function HeatDelta({ hc, long = false }: { hc?: HeatChange; long?: boolean }) {
  if (!hc || hc.d14 == null) return null;
  const since = hc.since ? tr("compared with {}", fmtDate(hc.since)) : "";
  if (hc.new) return <span className="bs-delta is-new" title={since}>{tr("new")}<span className="bs-vh">: {tr("no heat 14 days ago")}</span></span>;
  const n = hc.d14;
  const said = n > 0 ? tr("Heat up {} in 14 days", number(n)) : n < 0 ? tr("Heat down {} in 14 days", number(-n)) : tr("Heat unchanged in 14 days");
  return <span className={`bs-delta${n > 0 ? " is-up" : n < 0 ? " is-down" : ""}`} title={`${said}${since ? ` (${since})` : ""}`}>
    <span aria-hidden="true">{n > 0 ? `+${number(n)}` : n < 0 ? `−${number(-n)}` : "±0"}{long ? ` ${tr("in 14 days")}` : ""}</span>
    <span className="bs-vh">{said}</span>
  </span>;
}

/** Accounts ranked by heat: the top three large, the rest as a ranked list, and beside it (under it on narrower screens) who is rising,
 * who is going cold and the recipes seen most. Each company opens its signal story. */
function Leaders({ companies, kinds, movers, canCampaign }: { companies: Company[]; kinds: Map<string, Kind>; movers?: Movers; canCampaign: boolean }) {
  const [legend, setLegend] = useState(false);
  const legendId = useId();
  const top = companies.slice(0, 3);
  const rest = companies.slice(3);
  const story = (c: Company) => `/accounts/${c.organization.id}?story=1`;
  const meta = (c: Company) => [countryName(c.organization.country) ?? tr("Country unknown"), c.organization.sector && c.organization.sector !== "other" ? sectorName(c.organization.sector) : null]
    .filter(Boolean).join(" · ");
  return <section className="bs-lead" aria-labelledby="bs-lead-h">
    <svg width="0" height="0" className="bs-lead-defs" aria-hidden="true"><defs><linearGradient id="bs-heat-grad" x1="0" x2="1" y1="0" y2="1">
      <stop offset="0" stopColor="#B87DFF" /><stop offset="1" stopColor="#F2096E" /></linearGradient></defs></svg>
    <div className="bs-lead-head">
      <div>
        <h2 id="bs-lead-h" className="bs-sec">{(() => { const w = tr("Who is lighting up").split(" "); return <>{w.slice(0, -1).join(" ")} <em>{w[w.length - 1]}</em></>; })()}</h2>
        <p>{tr("Companies ranked by heat: how many kinds of signal they show at once, how proven and strong those signals are, how fresh, and how many. Several kinds at once is the best sign there is.")}</p>
      </div>
      <button type="button" className="bs-lead-how" aria-expanded={legend} aria-controls={legendId} onClick={() => setLegend((o) => !o)}>
        {tr("How heat is scored")}<Chevron className="bs-chev-t" /></button>
    </div>
    <div className="bs-lead-legend" id={legendId} hidden={!legend}>
      <dl>{HEAT_PARTS.map(([k, label, most, means]) => <div key={k}><dt><b>{tr(label)}</b><span>{tr("up to {}", most)}</span></dt><dd>{tr(means)}</dd></div>)}</dl>
      <p className="bs-lead-key"><span>{tr("News per week")}:</span>{[0, 1, 2, 3, 4].map((l) => <span key={l}><i className={`l${l}`} aria-hidden="true" />{["0", "1", "2", "3–4", "5+"][l]}</span>)}
        <span><i className="l2 is-now" aria-hidden="true" />{tr("this week")}</span></p>
      <p>{tr("Each part adds up to 100. A company's heat drops by itself when nothing new happens. The list follows the region, search, time window, kind, sector and “Core signals only”.")}</p>
      <p>{tr("Heat is stored once a day, so each company shows how much it rose or fell in the last 14 days, or “new” when it had no heat then.")}</p>
    </div>

    <ol className="bs-lead-top" aria-label={tr("The three hottest companies")}>
      {top.map((c, i) => <li key={c.organization.id} className={`bs-lead-pc${i === 0 ? " is-hero" : ""}`} style={{ "--d": i } as React.CSSProperties}>
        <div className="bs-lead-pc-top">
          <div className="bs-lead-pc-id">
            <span className="bs-lead-rk">{tr("No. {}", i + 1)}</span>
            <h3><Link to={story(c)}>{c.organization.name}</Link></h3>
            <span className="bs-lead-meta">{meta(c)}</span>
          </div>
          <span className="bs-lead-ringbox"><HeatRing h={c.heat} big d={i} /><HeatDelta hc={c.heat_change} long /></span>
        </div>
        <p className="bs-lead-why">{heatReason(c)}</p>
        <TopSignal c={c} kinds={kinds} long />
        <div className="bs-lead-row"><Fingerprint counts={c.family_counts} /><HeatStrip weeks={c.weeks} /></div>
        <div className="bs-lead-row"><VerdictMark v={c.verdict} note={(c.signals.find((s) => s.verdict === c.verdict) ?? c.signals[0])?.evidence_note} />
          <Link className="bs-lead-go" to={story(c)} aria-label={tr("Open the signal story of {}", c.organization.name)}>{tr("Open story")} →</Link></div>
      </li>)}
    </ol>

    <div className={`bs-lead-body${rest.length ? "" : " is-solo"}`}>
      {rest.length > 0 && <div className="bs-lead-box" role="region" aria-label={tr("The rest of the list")} tabIndex={0}>
        <div className="bs-lead-in">
          <div className="bs-lead-r is-head" aria-hidden="true">
            <span>#</span><span /><span>{tr("Company")}</span><span>{tr("Heat")}</span><span>{tr("Kinds")}</span><span>{tr("Last 13 weeks")}</span><span>{tr("Strongest signal")}</span><span>{tr("Verdict")}</span><span />
          </div>
          <ol className="bs-lead-list" start={4}>
            {rest.map((c, i) => <li key={c.organization.id} className="bs-lead-r" style={{ "--d": Math.min(i, 12) } as React.CSSProperties}>
              <span className="bs-lead-n"><span className="bs-vh">{tr("Rank")} </span>{i + 4}</span>
              <span className="bs-lead-av"><CompanyAvatar name={c.organization.name} small logo={c.organization.logo_url} /></span>
              <span className="bs-lead-nm"><Link className="bs-lead-link" to={story(c)}>{c.organization.name}</Link><span>{meta(c)}</span></span>
              <span className="bs-lead-heat"><HeatRing h={c.heat} d={i + 3} /><HeatDelta hc={c.heat_change} /></span>
              <span className="bs-lead-fp"><Fingerprint counts={c.family_counts} /></span>
              <span className="bs-lead-st"><HeatStrip weeks={c.weeks} /></span>
              <TopSignal c={c} kinds={kinds} />
              <span className="bs-lead-v"><VerdictMark v={c.verdict} note={(c.signals.find((s) => s.verdict === c.verdict) ?? c.signals[0])?.evidence_note} /></span>
              <Chevron className="bs-lead-chev" />
              <span className="bs-lead-why">{heatReason(c)}</span>
            </li>)}
          </ol>
        </div>
      </div>}
      {movers && <LeadSide movers={movers} kinds={kinds} canCampaign={canCampaign} />}
    </div>
  </section>;
}

/** A card title with the last word in italics, the way every card title on the page is set. */
const cardTitle = (text: string) => { const w = tr(text).split(" "); return <>{w.slice(0, -1).join(" ")} <em>{w[w.length - 1]}</em></>; };
const storyOf = (id: string) => `/accounts/${id}?story=1`;

/** What the side cards say while the history is too short to compare: when it started, and from when changes show. */
function historyNote(h: Movers["history"]): string {
  if (!h.first) return tr("Heat history starts today; changes show after the first days.");
  const from = new Date(new Date(h.first).getTime() + h.change_days * 86_400_000).toISOString();
  return tr("Heat history started on {}; changes over 14 days show from {}.", fmtDate(h.first), fmtDate(from));
}

/** The three side cards of "Who is lighting up": rising fastest, going cold, recipes seen most. They follow the list's filters. */
function LeadSide({ movers, kinds, canCampaign }: { movers: Movers; kinds: Map<string, Kind>; canCampaign: boolean }) {
  const h = movers.history;
  const kindName = (r: string | null) => (r ? signalName(r, kinds.get(r)?.name) : "");
  const maxRecipe = Math.max(1, ...movers.recipes.map((r) => r.companies));
  return <aside className="bs-side" aria-label={tr("Who is rising, who is going cold, and the recipes seen most")}>
    <section className="bs-side-card" style={{ "--d": 4 } as React.CSSProperties} aria-labelledby="bs-rise-h">
      <h3 id="bs-rise-h" className="bs-sec">{cardTitle("Rising fastest")}</h3>
      <p className="bs-side-sub">{tr("Change in heat over 14 days.")}</p>
      {!h.since ? <p className="bs-side-empty">{historyNote(h)}</p>
        : movers.rising.length === 0 ? <p className="bs-side-empty">{tr("No company here rose in heat over the last 14 days.")}</p>
        : <ul className="bs-side-list">{movers.rising.map((m, i) => <li key={m.organization_id} className="bs-rs" style={{ "--d": i } as React.CSSProperties}>
            <span className="bs-rs-id"><Link to={storyOf(m.organization_id)}>{m.name}</Link><span>{kindName(m.rule_id)}</span></span>
            <Spark weeks={m.weeks} d={i} />
            <span className="bs-delta is-up">{m.new
              ? <>{tr("new")}<span className="bs-vh">: {tr("no heat 14 days ago")}, {tr("heat now {}", m.score)}</span></>
              : <><span aria-hidden="true">+{number(m.d14 ?? 0)}</span><span className="bs-vh">{tr("Heat up {} in 14 days", number(m.d14 ?? 0))}, {tr("heat now {}", m.score)}</span></>}</span>
          </li>)}</ul>}
    </section>

    <section className="bs-side-card" style={{ "--d": 5 } as React.CSSProperties} aria-labelledby="bs-cold-h">
      <h3 id="bs-cold-h" className="bs-sec">{cardTitle("Going cold")}</h3>
      <p className="bs-side-sub">{tr("A signal's warm window ends within three weeks, or heat is falling. Act, or let it go.")}</p>
      {movers.cooling.length === 0 ? <p className="bs-side-empty">{tr("Nothing here goes cold in the next three weeks.")}{!h.since ? ` ${historyNote(h)}` : ""}</p>
        : <ul className="bs-side-list">{movers.cooling.map((m, i) => {
            const what = m.reason === "heat_down" ? tr("heat down {} in 14 days", number(-(m.d14 ?? 0)))
              : m.reason === "tender_closes" ? tr("tender closes {}", shortDay(m.until))
              : tr("{}: warm window ends {}", kindName(m.rule_id), shortDay(m.until));
            const chip = m.reason === "heat_down" ? `−${number(-(m.d14 ?? 0))}`
              : m.days_left === 0 ? tr("today") : counted(m.days_left ?? 0, ["day", "days"], ["dzień", "dni", "dni"]);
            return <li key={m.organization_id} className="bs-cold" style={{ "--d": i } as React.CSSProperties}>
              <span className="bs-cold-id"><Link to={storyOf(m.organization_id)}>{m.name}</Link><span>{what}</span></span>
              <span className={`bs-cold-chip${m.reason === "heat_down" ? " is-down" : ""}`} aria-hidden="true">{chip}</span>
              {m.reason !== "heat_down" && m.left != null
                && <span className="bs-cold-left" aria-hidden="true"><i style={{ "--w": Math.max(0.04, m.left) } as React.CSSProperties} /></span>}
              {m.until && <span className="bs-vh">{tr("Goes cold on {}", fmtDate(m.until))}</span>}
            </li>;
          })}</ul>}
    </section>

    <section className="bs-side-card" style={{ "--d": 6 } as React.CSSProperties} aria-labelledby="bs-recipe-h">
      <h3 id="bs-recipe-h" className="bs-sec">{cardTitle("Recipes seen most")}</h3>
      <p className="bs-side-sub">{tr("Kinds of signal that showed up together at one company. Each one is a ready campaign.")}</p>
      {movers.recipes.length === 0 ? <p className="bs-side-empty">{tr("No company here shows two kinds of signal at once yet.")}</p>
        : <ul className="bs-side-list">{movers.recipes.map((r, i) => {
            const name = r.families.map((f) => familyName(f, true)).join(" + ");
            const who = r.examples.map((e) => e.name).join(", ");
            const body = <>
              <span className="bs-cb-stack" aria-hidden="true">{r.families.map((f) => <Swatch key={f} family={f} />)}</span>
              <span className="bs-cb-name">{name}<small>{who}{r.companies > r.examples.length ? ` ${tr("and {} more", number(r.companies - r.examples.length))}` : ""}</small></span>
              <b aria-hidden="true">{number(r.companies)}</b>
              <span className="bs-cb-bar" aria-hidden="true"><i style={{ "--w": r.companies / maxRecipe } as React.CSSProperties} /></span>
              <span className="bs-vh">{counted(r.companies, ["company", "companies"], ["firma", "firmy", "firm"])}</span>
            </>;
            return <li key={r.families.join("+")} style={{ "--d": i } as React.CSSProperties}>
              {canCampaign
                ? <Link className="bs-cb" to={`/campaigns/new?all=${r.rules.join(",")}`}>{body}<span className="bs-cb-go">{tr("Build a campaign from this recipe")} →</span></Link>
                : <div className="bs-cb">{body}</div>}
            </li>;
          })}</ul>}
    </section>
  </aside>;
}

/** A tiny line of the news per week over the last 13 weeks, drawn in when it appears. */
function Spark({ weeks, d = 0 }: { weeks: number[]; d?: number }) {
  if (!weeks.length) return <span className="bs-spark" aria-hidden="true" />;
  const max = Math.max(1, ...weeks);
  const pts = weeks.map((v, k) => `${((k * 88) / Math.max(1, weeks.length - 1) + 1).toFixed(1)},${(25 - (v / max) * 21).toFixed(1)}`).join(" ");
  return <svg className="bs-spark" viewBox="0 0 90 28" aria-hidden="true" style={{ "--d": d } as React.CSSProperties}>
    <polyline points={pts} fill="none" pathLength={1} />
  </svg>;
}
