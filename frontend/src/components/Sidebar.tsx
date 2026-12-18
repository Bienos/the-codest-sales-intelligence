import { useEffect, useRef, useState } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import { api, clearToken, forgetSignIn } from "../api";
import { LanguageSwitcher, tr } from "../locale";
import { Brand, lab } from "./ui";

/* The sidebar (design: "Revenue Intelligence redesign" canvas). Every page is one click away, grouped under small headings; counts show what
   is waiting; the bottom shows your account. On a desktop it folds into a strip of icons (remembered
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
  trends: S("M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18M3.6 9h16.8M3.6 15h16.8M12 3c2.6 2.8 3.6 6 3.6 9s-1 6.2-3.6 9M12 3c-2.6 2.8-3.6 6-3.6 9s1 6.2 3.6 9"),
  competitors: S("M3 12a9 9 0 1 0 18 0a9 9 0 1 0-18 0M7 12a5 5 0 1 0 10 0a5 5 0 1 0-10 0M11 12a1 1 0 1 0 2 0a1 1 0 1 0-2 0"),
  search: S("M4 11a7 7 0 1 0 14 0a7 7 0 1 0-14 0M20 20l-4-4"),
  ask: S("M4 5h16v11H9l-5 4zM8 10h.01M12 10h.01M16 10h.01"),
  help: S("M3 12a9 9 0 1 0 18 0a9 9 0 1 0-18 0M9.5 9a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .8-1 1.5V14M12 17.5v.01"),
  fold: S("M4 4v16M18 6l-6 6 6 6"),
  unfold: S("M20 4v16M6 6l6 6-6 6"),
  chevron: S("M9 6l6 6-6 6"),
  alert: S("M12 3 2 20h20zM12 10v4M12 17v.01"),
  admin: S("M12 3l8 3v6c0 4.5-3.4 8-8 9-4.6-1-8-4.5-8-9V6zM9 12l2 2 4-4"),
  plug: S("M9 2v5M15 2v5M6 7h12v4a6 6 0 0 1-12 0zM12 17v5"),
  book: S("M4 4h6a2 2 0 0 1 2 2v14a2 2 0 0 0-2-2H4zM20 4h-6a2 2 0 0 0-2 2v14a2 2 0 0 1 2-2h6z"),
  bulb: S("M9 18h6M10 21h4M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3"),
  globe: S("M3 12a9 9 0 1 0 18 0a9 9 0 1 0-18 0M3 12h18M12 3c2.5 2.7 3.8 5.7 3.8 9s-1.3 6.3-3.8 9c-2.5-2.7-3.8-5.7-3.8-9S9.5 5.7 12 3"),
  out: S("M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10"),
  up: S("M6 15l6-6 6 6"),
};

type Counts = { today: number; signals: number; tenders: number; done?: number; next?: string | null };
type Tab = { to: string; label: string; show: boolean; on: (path: string, search: string) => boolean; count?: number };
export type Section = { key: string; label: string; icon: keyof typeof ICON; tabs: Tab[]; count?: number; urgent?: boolean };
type Me = { email: string; role: string; permissions: string[]; name?: string | null; avatar_url?: string | null };

const starts = (...prefixes: string[]) => (path: string) => prefixes.some((p) => path === p || path.startsWith(p + "/"));
const results = (path: string, search: string) => path === "/campaigns" && new URLSearchParams(search).get("view") === "results";
const COLLAPSED_KEY = "ri_nav_collapsed";
const OPEN_KEY = "ri_nav_open";          // sections unfolded with their arrow, remembered per browser
const REFRESH_MS = 5 * 60_000;

/** The sections in the sidebar (docs/reviews/usability-review-2026-12-05.md, 3.1): four places for a seller (Today, Accounts, Tenders, Competitors), then
 *  Insights and a manager's Reports (campaign results, forecast, clients). Pages edited a few times a year (ICP status, Offer matrix, Proof library) are not in the menu: the Library
 *  (account menu) links to them as the playbook, and each company page links to the proof that fits it.
 *  Champions, Meeting kit, Pilots, All news, Growth board and Renewals (public bodies' contracts; Today shows a rival's contract ending at one of our accounts)
 *  are not in the menu either, and keep their addresses: a champion who moves shows on Today,
 *  Buying signals links to All news, and the assistant reads the same news (its findings tool). Each groups the pages that answer one job; those pages show as tabs at the top of the page
 *  (SectionTabs), and every page keeps its own address, so old links still work. A tab shows only with its permission; a section with no tab
 *  is hidden. Which pages people open is recorded (page_viewed), so pages nobody uses can be folded away later on evidence. */
export function sections(can: (p: string) => boolean, n: Counts | null = null): Section[] {
  return ([
    { key: "today", label: "Today", icon: "today", count: n?.today, urgent: true, tabs: [{ to: "/today", label: "Today", show: can("today.read"), on: starts("/today") }] },
    { key: "accounts", label: "Accounts", icon: "companies", count: n?.signals, tabs: [
      { to: "/accounts", label: "Companies", show: can("accounts.read"), on: starts("/accounts", "/opportunities") },
      { to: "/signals", label: "Buying signals", show: can("accounts.read"), on: starts("/signals"), count: n?.signals },
      { to: "/people", label: "People", show: can("contacts.read"), on: starts("/people") },
      { to: "/campaigns", label: "Campaigns", show: can("draft.create"), on: (p, s) => starts("/campaigns")(p) && !results(p, s) }] },
    { key: "tenders", label: "Tenders", icon: "tenders", count: n?.tenders, tabs: [
      { to: "/tenders", label: "Open tenders", show: can("today.read") || can("explorer.read"), on: starts("/tenders"), count: n?.tenders },
      { to: "/calendar", label: "Deadlines", show: can("accounts.read"), on: starts("/calendar") }] },
    { key: "market", label: "Competitors", icon: "competitors", tabs: [
      { to: "/competitors", label: "Competitors", show: can("competitors.read"), on: starts("/competitors") },
      { to: "/geo", label: "AI search", show: can("geo.read"), on: starts("/geo") }] },
    { key: "trends", label: "Market trends", icon: "trends", tabs: [
      { to: "/market", label: "Market trends", show: can("today.read"), on: starts("/market") }] },
    { key: "insights", label: "Insights", icon: "results", tabs: [
      { to: "/insights", label: "Insights", show: can("today.read"), on: starts("/insights") }] },
    { key: "reports", label: "Reports", icon: "forecast", tabs: [
      { to: "/campaigns?view=results", label: "Campaign results", show: can("draft.create"), on: results },
      { to: "/forecast", label: "Forecast", show: can("forecast.read"), on: starts("/forecast") },
      { to: "/clients", label: "Clients", show: can("forecast.read"), on: starts("/clients") }] },
  ] as Section[]).map((x) => ({ ...x, tabs: x.tabs.filter((t) => t.show) })).filter((x) => x.tabs.length > 0);
}

/** Scrolls each sideways tab row so its open tab is in view (on a phone the rows are wider than the screen). */
export function centreOpenTabs() {
  document.querySelectorAll<HTMLElement>(".section-tabs-in a.active, .ct-tabs a.active").forEach((a) => {
    const row = a.parentElement; if (!row || row.scrollWidth <= row.clientWidth) return;
    row.scrollLeft = Math.max(0, a.offsetLeft - row.offsetLeft - (row.clientWidth - a.offsetWidth) / 2);
  });
}

/** The tabs of the section the page belongs to, above the page itself. Nothing for a one-page section. */
export function SectionTabs({ can }: { can: (p: string) => boolean }) {
  const loc = useLocation();
  const counts = useCounts(false, loc.pathname);
  const s = sections(can, counts).find((x) => x.tabs.some((t) => t.on(loc.pathname, loc.search)));
  useEffect(() => { centreOpenTabs(); }, [loc.pathname, loc.search, s?.key]);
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
 *  them two minutes); Today sends its own count as items are marked, so the number follows the list at once. A tab in the background does not
 *  ask (each answer is worked out from the whole Today brief, a heavy read of the database); it asks again when it comes back into view. */
let shared: Counts | null = null;                 // the last counts read, shared by the sidebar and the page tabs
const share = (c: Counts) => { shared = c; window.dispatchEvent(new CustomEvent("ri:nav-counts", { detail: c })); };
function useCounts(enabled: boolean, path: string): Counts | null {
  const [n, setN] = useState<Counts | null>(shared);
  const last = useRef(0);
  useEffect(() => {
    if (!enabled) return;
    let retry = 0, timer = 0;
    // {"pending": true}: the server had no counts kept and is reading them in the background; ask again soon (a few times at most).
    const read = () => { last.current = Date.now(); api<Counts & { pending?: boolean }>("/api/nav/counts").then((c) => {
      if (c.pending) { if (retry++ < 6) timer = window.setTimeout(read, 10_000); return; }
      retry = 0; share(c);
    }).catch(() => undefined); };
    const tick = () => { if (document.visibilityState !== "hidden") read(); };
    const back = () => { if (document.visibilityState === "visible" && Date.now() - last.current > REFRESH_MS) read(); };
    if (Date.now() - last.current > 60_000) tick();
    const t = window.setInterval(tick, REFRESH_MS);
    document.addEventListener("visibilitychange", back);
    return () => { window.clearInterval(t); window.clearTimeout(timer); document.removeEventListener("visibilitychange", back); };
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

export default function Sidebar({ me, can, admin, waiting, onSignOut }: { me: Me; can: (p: string) => boolean; admin: boolean; waiting: number; onSignOut: () => void }) {
  const loc = useLocation();
  const nav = useNavigate();
  const [menu, setMenu] = useState(false);
  const [rail, setRail] = useState(() => { try { return localStorage.getItem(COLLAPSED_KEY) === "1"; } catch { return false; } });
  const counts = useCounts(can("today.read"), loc.pathname);
  const all = sections(can, counts);
  // Each section with more than one page has an arrow that unfolds its pages, so they can be reached without opening the section first.
  // The section you are in is always unfolded; it can be folded away until you leave it.
  const [unfolded, setUnfolded] = useState<string[]>(() => { try { return JSON.parse(localStorage.getItem(OPEN_KEY) || "[]"); } catch { return []; } });
  const [folded, setFolded] = useState<string | null>(null);
  useEffect(() => { try { localStorage.setItem(OPEN_KEY, JSON.stringify(unfolded)); } catch { /* this visit only */ } }, [unfolded]);
  useEffect(() => { setFolded(null); }, [loc.pathname]);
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

  // the account row: the name and photo from the person's Google account (saved at each Google sign-in), else the address and initials
  const who = me.name?.trim() || me.email;
  const initials = (me.name?.trim() ? me.name.trim().split(/\s+/) : me.email.split("@")[0].split(/[._-]+/)).filter(Boolean).slice(0, 2).map((s) => s[0]).join("").toUpperCase() || "?";
  const [photoFailed, setPhotoFailed] = useState(false);
  useEffect(() => { setPhotoFailed(false); }, [me.avatar_url]);
  return (
    <nav className={`nav snav${menu ? " open" : ""}${rail ? " is-rail" : ""}`} aria-label={tr("Primary")}>
      <div className="nav-top snav-top">
        <Link to="/" className="snav-brand" aria-label={tr("Home")}><Brand /><img className="snav-mark" src="/brand/mark.png" alt="" width={28} height={21} aria-hidden="true" /></Link>
        <button type="button" className="snav-fold" onClick={() => setRail((v) => !v)} aria-label={rail ? tr("Expand the menu") : tr("Collapse the menu")}
          title={rail ? tr("Expand the menu") : tr("Collapse the menu")} aria-pressed={rail}>{rail ? <ICON.unfold /> : <ICON.fold />}</button>
        <button className="nav-toggle" aria-expanded={menu} aria-controls="nav-panel" onClick={() => setMenu(!menu)}>
          <svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">{menu ? <path d="M4 4l12 12M16 4L4 16" /> : <path d="M3 5h14M3 10h14M3 15h14" />}</svg>
          <span>{menu ? tr("Close") : tr("Menu")}</span>
        </button>
      </div>
      <div className="nav-panel snav-panel" id="nav-panel" onClick={(e) => { if ((e.target as HTMLElement).closest("a")) setMenu(false); }}>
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
            const many = x.tabs.length > 1;
            const open = many && (on ? folded !== x.key : unfolded.includes(x.key));
            const toggle = () => {
              if (on) setFolded(open ? x.key : null);
              else setUnfolded((list) => (open ? list.filter((k) => k !== x.key) : [...list, x.key]));
            };
            return <div key={x.key} className={`snav-sec${many ? " has-tree" : ""}${open ? " is-open" : ""}`}>
              <div className="snav-row">
                <Link to={x.tabs[0].to} className={`snav-link${on ? " active" : ""}`} aria-current={on && !many ? "page" : undefined}
                  title={rail ? (n > 0 ? `${tr(x.label)} (${n})` : tr(x.label)) : undefined}>
                  <span className="snav-tile" aria-hidden="true"><Icon /></span><span className="snav-text">{tr(x.label)}</span>
                  {n > 0 && <span className={`snav-count${x.urgent ? " is-urgent" : ""}`}><span className="sr-only">, </span>{n > 99 ? "99+" : n}<span className="sr-only"> {tr(x.urgent ? "to do" : "new")}</span></span>}
                </Link>
                {many && !rail && <button type="button" className="snav-exp" onClick={toggle} aria-expanded={open} aria-controls={`snav-tree-${x.key}`}
                  aria-label={tr("More pages in {}", tr(x.label))} title={tr("More pages in {}", tr(x.label))}><ICON.chevron /></button>}
              </div>
              {open && !rail && <div className="snav-tree" id={`snav-tree-${x.key}`}>
                {x.tabs.map((t) => { const here = t.on(loc.pathname, loc.search);
                  return <Link key={t.to} to={t.to} className={here ? "active" : undefined} aria-current={here ? "page" : undefined}>{tr(t.label)}
                    {(t.count ?? 0) > 0 && <b>{t.count}</b>}</Link>; })}
              </div>}
            </div>;
          })}
        </div>
        <div className="snav-foot">
          {approver && <NavLink to="/admin/approvals" className="snav-link snav-approvals" title={rail ? tr("Approvals ({} waiting)", waiting) : undefined}>
            <ICON.ask /><span className="snav-text">{tr("Approvals")}</span><span className="snav-count is-urgent">{waiting}</span></NavLink>}
          <div className="snav-me-row">
            <details className="snav-me">
              <summary aria-label={rail ? `${who}, ${lab("role", me.role)}` : undefined} title={me.email}>
                <span className="snav-avatar" aria-hidden="true">{me.avatar_url && !photoFailed
                  ? <img src={me.avatar_url} alt="" width={32} height={32} referrerPolicy="no-referrer" onError={() => setPhotoFailed(true)} /> : initials}</span>
                <span className="snav-me-id snav-text"><b>{who}</b><small>{lab("role", me.role)}</small></span>
                <span className="snav-me-chev snav-text" aria-hidden="true"><ICON.up /></span>
              </summary>
              <div className="snav-menu">
                <div className="snav-menu-me"><b>{who}</b>{who !== me.email && <small>{me.email}</small>}</div>
                {admin && <NavLink to="/admin"><ICON.admin />{tr("Administration")}</NavLink>}
                <NavLink to="/connections"><ICON.plug />{tr("My connections")}</NavLink>
                <NavLink to="/library"><ICON.book />{tr("Library")}</NavLink>
                <NavLink to="/knowledge"><ICON.bulb />{tr("Knowledge base")}</NavLink>
                <div className="snav-lang"><span><ICON.globe />{tr("Language")}</span><LanguageSwitcher /></div>
                <button type="button" className="snav-out" onClick={() => { clearToken(); forgetSignIn(); try { window.google?.accounts?.id?.disableAutoSelect(); } catch { /* Google script not loaded */ } onSignOut(); }}><ICON.out />{tr("Sign out")}</button>
              </div>
            </details>
            <NavLink to="/guide" className="snav-help" aria-label={tr("How it works")} title={tr("How it works")}><ICON.help /></NavLink>
          </div>
        </div>
      </div>
    </nav>
  );
}
