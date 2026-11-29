import { useEffect, useRef, useState } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import { api, clearToken } from "../api";
import { LanguageSwitcher, tr } from "../locale";
import { Brand, lab } from "./ui";

/* The sidebar (design: "Revenue Intelligence redesign" canvas). Every page is one click away, grouped under small headings; counts show what
   is waiting; the bottom shows whether the data feeds are current, then your account. On a desktop it folds into a strip of icons (remembered
   per browser); on a phone it is a top bar with a Menu button that opens the same list full screen. */

const S = (d: string) => function Icon() {
  return <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={d} /></svg>;
};
const ICON = {
  today: S("M3 5h18v16H3zM3 10h18M8 3v4M16 3v4"),
  companies: S("M4 21V4h10v17M14 9h6v12M2 21h20M7.5 8h3M7.5 12h3M7.5 16h3"),
  people: S("M5.5 8a3.5 3.5 0 1 0 7 0a3.5 3.5 0 1 0-7 0M2.5 20c.8-3.6 3.4-5.5 6.5-5.5s5.7 1.9 6.5 5.5M16 4.8a3.5 3.5 0 0 1 0 6.4M18.5 14.8c1.6.8 2.6 2.5 3 5.2"),
  signals: S("M13 2 4 14h7l-1 8 9-12h-7z"),
  news: S("M4 4h13v16H6a2 2 0 0 1-2-2zM17 8h3v10a2 2 0 0 1-2 2h-1M8 8h5M8 12h5M8 16h3"),
  campaigns: S("M3 9.5v5h4l7 4.5v-14L7 9.5zM18 8.5a5 5 0 0 1 0 7"),
  results: S("M3 21h18M6 18v-6M11 18V6M16 18v-9M21 18V9"),
  tenders: S("M6 2h9l5 5v15H6zM14 2v6h6M9 13h8M9 17h6"),
  renewals: S("M20 11a8 8 0 1 0-2.3 5.7M20 5v6h-6"),
  deadlines: S("M4 13a8 8 0 1 0 16 0a8 8 0 1 0-16 0M12 9v4l3 2M9 2h6"),
  forecast: S("M3 17l6-6 4 4 8-8M15 7h6v6"),
  clients: S("M3 7h18v13H3zM9 7V4h6v3M3 12h18"),
  competitors: S("M3 12a9 9 0 1 0 18 0a9 9 0 1 0-18 0M7 12a5 5 0 1 0 10 0a5 5 0 1 0-10 0M11 12a1 1 0 1 0 2 0a1 1 0 1 0-2 0"),
  search: S("M4 11a7 7 0 1 0 14 0a7 7 0 1 0-14 0M20 20l-4-4"),
  ask: S("M4 5h16v11H9l-5 4zM8 10h.01M12 10h.01M16 10h.01"),
  help: S("M3 12a9 9 0 1 0 18 0a9 9 0 1 0-18 0M9.5 9a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .8-1 1.5V14M12 17.5v.01"),
  fold: S("M4 4v16M18 6l-6 6 6 6"),
  unfold: S("M20 4v16M6 6l6 6-6 6"),
  chevron: S("M9 6l6 6-6 6"),
};

type Counts = { today: number; signals: number; tenders: number; done?: number; next?: string | null };
type Tab = { to: string; label: string; show: boolean; on: (path: string, search: string) => boolean; count?: number };
export type Section = { key: string; label: string; icon: keyof typeof ICON; tabs: Tab[]; count?: number; urgent?: boolean };
type Me = { email: string; role: string; permissions: string[] };

const starts = (...prefixes: string[]) => (path: string) => prefixes.some((p) => path === p || path.startsWith(p + "/"));
const results = (path: string, search: string) => path === "/campaigns" && new URLSearchParams(search).get("view") === "results";
const COLLAPSED_KEY = "ri_nav_collapsed";
const REFRESH_MS = 5 * 60_000;

/** The six sections in the sidebar. Each groups the pages that answer one job; those pages show as tabs at the top of the page
 *  (SectionTabs), and every page keeps its own address. A tab shows only with its permission; a section with no tab is hidden. */
export function sections(can: (p: string) => boolean, n: Counts | null = null): Section[] {
  return ([
    { key: "today", label: "Today", icon: "today", count: n?.today, urgent: true, tabs: [{ to: "/today", label: "Today", show: can("today.read"), on: starts("/today") }] },
    { key: "accounts", label: "Accounts", icon: "companies", count: n?.signals, tabs: [
      { to: "/accounts", label: "Companies", show: can("accounts.read"), on: starts("/accounts", "/opportunities") },
      { to: "/people", label: "People", show: can("contacts.read"), on: starts("/people") },
      { to: "/signals", label: "Buying signals", show: can("accounts.read"), on: starts("/signals"), count: n?.signals },
      { to: "/feed", label: "All news", show: can("explorer.read"), on: starts("/feed") }] },
    { key: "outreach", label: "Outreach", icon: "campaigns", tabs: [
      { to: "/campaigns", label: "Campaigns", show: can("draft.create"), on: (p, s) => starts("/campaigns")(p) && !results(p, s) },
      { to: "/campaigns?view=results", label: "Results", show: can("draft.create"), on: results }] },
    { key: "tenders", label: "Tenders and deadlines", icon: "tenders", count: n?.tenders, tabs: [
      { to: "/tenders", label: "Open tenders", show: can("today.read") || can("explorer.read"), on: starts("/tenders"), count: n?.tenders },
      { to: "/renewals", label: "Renewals", show: can("accounts.read"), on: starts("/renewals") },
      { to: "/calendar", label: "Deadlines", show: can("accounts.read"), on: starts("/calendar") }] },
    { key: "revenue", label: "Revenue", icon: "forecast", tabs: [
      { to: "/forecast", label: "Forecast", show: can("forecast.read"), on: starts("/forecast") },
      { to: "/clients", label: "Clients", show: can("forecast.read"), on: starts("/clients") }] },
    { key: "competitors", label: "Competitors", icon: "competitors", tabs: [
      { to: "/competitors", label: "Competitors", show: can("competitors.read"), on: starts("/competitors") }] },
  ] as Section[]).map((x) => ({ ...x, tabs: x.tabs.filter((t) => t.show) })).filter((x) => x.tabs.length > 0);
}

/** The tabs of the section the page belongs to, above the page itself. Nothing for a one-page section. */
export function SectionTabs({ can }: { can: (p: string) => boolean }) {
  const loc = useLocation();
  const counts = useCounts(false, loc.pathname);
  const s = sections(can, counts).find((x) => x.tabs.some((t) => t.on(loc.pathname, loc.search)));
  if (!s || s.tabs.length < 2) return null;
  return <nav className="section-tabs" aria-label={tr(s.label)}>
    <div className="section-tabs-in scroll-x">
      {s.tabs.map((t) => { const on = t.on(loc.pathname, loc.search);
        return <Link key={t.to} to={t.to} className={on ? "active" : undefined} aria-current={on ? "page" : undefined}>{tr(t.label)}
          {(t.count ?? 0) > 0 && <span className="section-tab-n">{t.count}</span>}</Link>; })}
    </div>
  </nav>;
}

/** Counts beside Today, Buying signals and Open tenders. Read on sign-in, then every five minutes and when the page changes (the server keeps
 *  them two minutes); Today sends its own count as items are marked, so the number follows the list at once. */
let shared: Counts | null = null;                 // the last counts read, shared by the sidebar and the page tabs
const share = (c: Counts) => { shared = c; window.dispatchEvent(new CustomEvent("ri:nav-counts", { detail: c })); };
function useCounts(enabled: boolean, path: string): Counts | null {
  const [n, setN] = useState<Counts | null>(shared);
  const last = useRef(0);
  useEffect(() => {
    if (!enabled) return;
    const read = () => { last.current = Date.now(); api<Counts>("/api/nav/counts").then(share).catch(() => undefined); };
    if (Date.now() - last.current > 60_000) read();
    const t = window.setInterval(read, REFRESH_MS);
    return () => window.clearInterval(t);
  }, [enabled, path]);
  useEffect(() => {
    const got = (e: Event) => setN((e as CustomEvent<Counts>).detail);
    const left = (e: Event) => { const v = (e as CustomEvent<number>).detail; if (shared && shared.today !== v) share({ ...shared, today: v }); };
    window.addEventListener("ri:nav-counts", got);
    if (enabled) window.addEventListener("ri:today-left", left);
    return () => { window.removeEventListener("ri:nav-counts", got); window.removeEventListener("ri:today-left", left); };
  }, [enabled]);
  return n;
}

type Feed = { key: string; label: string; state: string; age_s: number | null };
const ago = (s: number | null) => (s == null ? tr("never") : s < 3600 ? tr("{} min ago", Math.max(1, Math.round(s / 60))) : s < 172800 ? tr("{} h ago", Math.round(s / 3600)) : tr("{} days ago", Math.round(s / 86400)));
const STATE: Record<string, string> = { ok: "Fresh", late: "Late", failing: "Failing", unknown: "Not set up" };

/** Whether the feeds behind the pages are current (GET /api/data-trust), as one line; opening it lists each feed. */
function Feeds({ rail, admin }: { rail: boolean; admin: boolean }) {
  const [items, setItems] = useState<Feed[] | null>(null);
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const read = () => api<{ items: Feed[] }>("/api/data-trust").then((d) => setItems(d.items)).catch(() => setItems(null));
    read();
    const t = window.setInterval(read, REFRESH_MS);
    return () => window.clearInterval(t);
  }, []);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", away); document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, [open]);
  if (!items) return null;
  const bad = items.filter((i) => i.state === "late" || i.state === "failing");
  const state = bad.some((i) => i.state === "failing") ? "failing" : bad.length ? "late" : "ok";
  const text = bad.length === 1 ? tr("1 feed behind") : bad.length ? tr("{} feeds behind", bad.length) : tr("Data is current");
  const fresh = items.filter((i) => i.state === "ok").length;
  return <div className="snav-feeds" ref={box}>
    <button type="button" className={`snav-feeds-btn snav-${state}`} aria-expanded={open} aria-controls="snav-feeds-list" onClick={() => setOpen((v) => !v)}
      aria-label={`${tr("Data pulse")}: ${text}`} title={rail ? text : undefined}>
      <span className="snav-pulse-h snav-text"><span className="snav-kicker">{tr("Data pulse")}</span><b>{tr("{} of {} fresh", fresh, items.length)}</b></span>
      <span className="snav-pulse" aria-hidden="true">{items.map((i) => <i key={i.key} className={`snav-dot-${i.state}`} />)}</span>
      {bad.length > 0 && <span className="snav-pulse-s snav-text">{bad.slice(0, 2).map((i) => tr(i.label)).join(", ")}{bad.length > 2 ? ` +${bad.length - 2}` : ""}</span>}
    </button>
    {open && <div className="snav-pop" id="snav-feeds-list" role="region" aria-label={tr("How fresh each feed is")}>
      <ul>{items.map((i) => <li key={i.key}><i className={`snav-dot snav-dot-${i.state}`} aria-hidden="true" /><span>{tr(i.label)}</span>
        <small>{i.state === "unknown" ? tr(STATE.unknown) : i.state === "ok" ? ago(i.age_s) : `${tr(STATE[i.state])}, ${ago(i.age_s)}`}</small></li>)}</ul>
      {admin && <Link to="/admin/data-health" onClick={() => setOpen(false)}>{tr("Open data health")}</Link>}
    </div>}
  </div>;
}

/** "Your day": how far through today's list you are, as a ring, and who is next. Links to Today. */
function YourDay({ n, rail }: { n: Counts; rail: boolean }) {
  const done = n.done ?? 0, total = done + n.today;
  if (total === 0) return null;
  const c = 2 * Math.PI * 26, part = (done / total) * c;
  const label = tr("Your day: {} of {} done", done, total);
  return <Link to="/today" className="snav-day" aria-label={label} title={rail ? label : undefined}>
    <svg viewBox="0 0 64 64" aria-hidden="true"><circle cx="32" cy="32" r="26" className="bg" /><circle cx="32" cy="32" r="26" className="fg" strokeDasharray={`${part} ${c}`} transform="rotate(-90 32 32)" />
      <text x="32" y="37" textAnchor="middle">{done}/{total}</text></svg>
    <span className="snav-text snav-day-t">
      <span className="snav-kicker">{tr("Your day")}</span>
      <b>{n.today === 0 ? tr("All done") : n.next ? tr("{} left · next: {}", n.today, n.next) : tr("{} left", n.today)}</b>
      <span className="snav-day-bar" aria-hidden="true">{Array.from({ length: Math.min(total, 10) }, (_, i) => <i key={i} className={i < done ? "on" : ""} />)}</span>
    </span>
  </Link>;
}

export default function Sidebar({ me, can, admin, waiting, onSignOut }: { me: Me; can: (p: string) => boolean; admin: boolean; waiting: number; onSignOut: () => void }) {
  const loc = useLocation();
  const nav = useNavigate();
  const [menu, setMenu] = useState(false);
  const [rail, setRail] = useState(() => { try { return localStorage.getItem(COLLAPSED_KEY) === "1"; } catch { return false; } });
  const counts = useCounts(can("today.read"), loc.pathname);
  const all = sections(can, counts);
  const approver = waiting > 0 && (can("approvals.read_own") || can("approvals.read_all"));

  useEffect(() => { setMenu(false); document.querySelectorAll<HTMLDetailsElement>(".snav details[open]").forEach((d) => { d.open = false; }); }, [loc.key]);
  useEffect(() => {
    document.documentElement.classList.toggle("nav-rail", rail);
    try { localStorage.setItem(COLLAPSED_KEY, rail ? "1" : "0"); } catch { /* this visit only */ }
  }, [rail]);
  // ⌘K / Ctrl+K: the search field (it unfolds the strip, or opens the menu on a phone)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        if (window.matchMedia?.("(max-width: 860px)").matches) setMenu(true); else setRail(false);
        window.setTimeout(() => document.querySelector<HTMLInputElement>(".snav-search input")?.focus(), 0);
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);
  // the open phone menu covers the screen: the page behind stays still, and Escape closes it
  useEffect(() => {
    document.documentElement.classList.toggle("nav-open", menu);
    if (!menu) return;
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setMenu(false); };
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("keydown", esc); document.documentElement.classList.remove("nav-open"); };
  }, [menu]);

  const initials = me.email.split("@")[0].split(/[._-]+/).filter(Boolean).slice(0, 2).map((s) => s[0]).join("").toUpperCase() || "?";
  return (
    <nav className={`nav snav${menu ? " open" : ""}${rail ? " is-rail" : ""}`} aria-label={tr("Primary")}>
      <div className="nav-top snav-top">
        <Link to="/" className="snav-brand" aria-label={tr("Home")}><Brand /><span className="snav-mark" aria-hidden="true">C0</span></Link>
        <button type="button" className="snav-fold" onClick={() => setRail((v) => !v)} aria-label={rail ? tr("Expand the menu") : tr("Collapse the menu")}
          title={rail ? tr("Expand the menu") : tr("Collapse the menu")} aria-pressed={rail}>{rail ? <ICON.unfold /> : <ICON.fold />}</button>
        <button className="nav-toggle" aria-expanded={menu} aria-controls="nav-panel" onClick={() => setMenu(!menu)}>
          <svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">{menu ? <path d="M4 4l12 12M16 4L4 16" /> : <path d="M3 5h14M3 10h14M3 15h14" />}</svg>
          <span>{menu ? tr("Close") : tr("Menu")}</span>
        </button>
      </div>
      <div className="nav-panel snav-panel" id="nav-panel" onClick={(e) => { if ((e.target as HTMLElement).closest("a")) setMenu(false); }}>
        {can("today.read") && counts && <YourDay n={counts} rail={rail} />}
        <div className="snav-find">
          <form className="snav-search" role="search" aria-label={tr("Navigation search")}
            onSubmit={(e) => { e.preventDefault(); const v = String(new FormData(e.currentTarget).get("q") || "").trim(); if (v) nav(`/search?q=${encodeURIComponent(v)}`); }}>
            <button type="button" className="snav-search-ico" tabIndex={-1} aria-hidden="true" onClick={() => { setRail(false); window.setTimeout(() => document.querySelector<HTMLInputElement>(".snav-search input")?.focus(), 0); }}><ICON.search /></button>
            <input name="q" aria-label={tr("Search the workspace")} placeholder={tr("Search")} /><kbd aria-hidden="true">⌘K</kbd>
          </form>
          <NavLink to="/assistant" className={({ isActive }) => `snav-ask${isActive ? " active" : ""}`} aria-label={tr("Ask the assistant")} title={tr("Ask the assistant")}>
            <ICON.ask /><span className="snav-text">{tr("Ask")}</span></NavLink>
        </div>
        <div className="snav-groups">
          {all.map((x) => {
            const on = x.tabs.some((t) => t.on(loc.pathname, loc.search));
            const Icon = ICON[x.icon];
            const n = x.count ?? 0;
            return <div key={x.key} className="snav-sec">
              <Link to={x.tabs[0].to} className={`snav-link${on ? " active" : ""}`} aria-current={on && x.tabs.length < 2 ? "page" : undefined}
                title={rail ? (n > 0 ? `${tr(x.label)} (${n})` : tr(x.label)) : undefined}>
                <span className="snav-tile" aria-hidden="true"><Icon /></span><span className="snav-text">{tr(x.label)}</span>
                {n > 0 && <span className={`snav-count${x.urgent ? " is-urgent" : ""}`}><span className="sr-only">, </span>{n > 99 ? "99+" : n}<span className="sr-only"> {tr(x.urgent ? "to do" : "new")}</span></span>}
              </Link>
              {on && x.tabs.length > 1 && !rail && <div className="snav-tree">
                {x.tabs.map((t) => { const here = t.on(loc.pathname, loc.search);
                  return <Link key={t.to} to={t.to} className={here ? "active" : undefined} aria-current={here ? "page" : undefined}>{tr(t.label)}
                    {(t.count ?? 0) > 0 && <b>{t.count}</b>}</Link>; })}
              </div>}
            </div>;
          })}
        </div>
        <div className="snav-foot">
          <Feeds rail={rail} admin={admin} />
          {approver && <NavLink to="/admin/approvals" className="snav-link snav-approvals" title={rail ? tr("Approvals ({} waiting)", waiting) : undefined}>
            <ICON.ask /><span className="snav-text">{tr("Approvals")}</span><span className="snav-count is-urgent">{waiting}</span></NavLink>}
          <div className="snav-me-row">
            <details className="snav-me">
              <summary aria-label={rail ? `${me.email}, ${lab("role", me.role)}` : undefined}>
                <span className="snav-avatar" aria-hidden="true">{initials}</span>
                <span className="snav-me-id snav-text"><b>{me.email}</b><small>{lab("role", me.role)}</small></span>
              </summary>
              <div className="snav-menu">
                {admin && <NavLink to="/admin">{tr("Administration")}</NavLink>}
                <NavLink to="/connections">{tr("My connections")}</NavLink>
                <NavLink to="/library">{tr("Library")}</NavLink>
                <NavLink to="/knowledge">{tr("Knowledge base")}</NavLink>
                <div className="snav-lang"><span>{tr("Language")}</span><LanguageSwitcher /></div>
                <button type="button" onClick={() => { clearToken(); onSignOut(); }}>{tr("Sign out")}</button>
              </div>
            </details>
            <NavLink to="/guide" className="snav-help" aria-label={tr("How it works")} title={tr("How it works")}><ICON.help /></NavLink>
          </div>
        </div>
      </div>
    </nav>
  );
}
