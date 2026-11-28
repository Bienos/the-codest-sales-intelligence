import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { AUTH_EXPIRED, ApiError, api, clearToken, getToken, keepSessionAlive } from "./api";
import { LanguageSwitcher, tr, useLanguage } from "./locale";
import Today from "./pages/Today";
import { Accounts } from "./pages/Accounts";
import { Account } from "./pages/AccountDetail";
import Opportunity from "./pages/Opportunity";
import Admin from "./pages/Admin";
import Guide from "./pages/Guide";
import Landing, { Notice } from "./pages/Landing";
import Search from "./pages/Search";
import Feed from "./pages/Feed";
import LibraryHub from "./pages/LibraryHub";
import Knowledge from "./pages/Knowledge";
import People from "./pages/People";
import Person from "./pages/Person";
import Tenders from "./pages/Tenders";
import Calendar from "./pages/Calendar";
import Connections from "./pages/Connections";
import BuyingSignals from "./pages/BuyingSignals";
import { CampaignDetail, CampaignList, NewCampaign } from "./pages/Campaigns";
import Forecast, { IconForecast } from "./pages/Forecast";
import Clients from "./pages/Clients";
import Renewals from "./pages/Renewals";
import Competitors from "./pages/Competitors";
import Assistant from "./pages/Assistant";
import ConnectAuthorize from "./pages/ConnectAuthorize";
import { Err, Skeleton, lab, useScrollHints, IconAccounts, IconAdmin, IconGuide, IconToday, IconCampaign, IconTender, IconCompetitors, Brand } from "./components/ui";

type Me = { email: string; role: string; permissions: string[] };

/** The sidebar's six sections. Each groups pages that answer one job, shown as tabs at the top of the page; every page keeps its own
 *  address, so old links and bookmarks still work. `show` says who sees a tab (by permission); a section with no visible tab is hidden. */
type SectionTab = { to: string; label: string; show: boolean; on: (path: string, search: string) => boolean };
type Section = { key: string; label: string; Icon: any; tabs: SectionTab[] };
const starts = (...prefixes: string[]) => (path: string) => prefixes.some((p) => path === p || path.startsWith(p + "/"));
function sections(can: (p: string) => boolean): Section[] {
  const results = (path: string, search: string) => path === "/campaigns" && new URLSearchParams(search).get("view") === "results";
  return ([
    { key: "today", label: "Today", Icon: IconToday, tabs: [{ to: "/today", label: "Today", show: can("today.read"), on: starts("/today") }] },
    { key: "accounts", label: "Accounts", Icon: IconAccounts, tabs: [
      { to: "/accounts", label: "Companies", show: can("accounts.read"), on: starts("/accounts", "/opportunities") },
      { to: "/people", label: "People", show: can("contacts.read"), on: starts("/people") },
      { to: "/signals", label: "Buying signals", show: can("accounts.read"), on: starts("/signals") },
      { to: "/feed", label: "All news", show: can("explorer.read"), on: starts("/feed") }] },
    { key: "outreach", label: "Outreach", Icon: IconCampaign, tabs: [
      { to: "/campaigns", label: "Campaigns", show: can("draft.create"), on: (path, search) => starts("/campaigns")(path) && !results(path, search) },
      { to: "/campaigns?view=results", label: "Results", show: can("draft.create"), on: results }] },
    { key: "tenders", label: "Tenders and deadlines", Icon: IconTender, tabs: [
      { to: "/tenders", label: "Open tenders", show: can("today.read") || can("explorer.read"), on: starts("/tenders") },
      { to: "/renewals", label: "Renewals", show: can("accounts.read"), on: starts("/renewals") },
      { to: "/calendar", label: "Deadlines", show: can("accounts.read"), on: starts("/calendar") }] },
    { key: "revenue", label: "Revenue", Icon: IconForecast, tabs: [
      { to: "/forecast", label: "Forecast", show: can("forecast.read"), on: starts("/forecast") },
      { to: "/clients", label: "Clients", show: can("forecast.read"), on: starts("/clients") }] },
    { key: "competitors", label: "Competitors", Icon: IconCompetitors, tabs: [
      { to: "/competitors", label: "Competitors", show: can("competitors.read"), on: starts("/competitors") }] },
  ] as Section[]).map((s) => ({ ...s, tabs: s.tabs.filter((x) => x.show) })).filter((s) => s.tabs.length > 0);
}

/** The tabs of the section the page belongs to, above the page itself. Nothing for a one-page section. */
function SectionTabs({ s, path, search }: { s: Section | undefined; path: string; search: string }) {
  if (!s || s.tabs.length < 2) return null;
  return <nav className="section-tabs" aria-label={tr(s.label)}>
    <div className="section-tabs-in scroll-x">
      {s.tabs.map((x) => { const on = x.on(path, search);
        return <Link key={x.to} to={x.to} className={on ? "active" : undefined} aria-current={on ? "page" : undefined}>{tr(x.label)}</Link>; })}
    </div>
  </nav>;
}

const IconAssistant = () => <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="square" aria-hidden="true">
  <path d="M4 5h16v11H9l-5 4z" /><path d="M8 10h.01M12 10h.01M16 10h.01" /></svg>;

function emailFromToken(t: string | null): string | undefined {
  try { return JSON.parse(atob((t ?? "").split(".")[1].replace(/-/g, "+").replace(/_/g, "/"))).email; } catch { return undefined; }
}

export default function App() {
  useLanguage();
  const nav = useNavigate();
  const [me, setMe] = useState<Me | null>(null);
  const [needLogin, setNeedLogin] = useState(false);
  const [n, setN] = useState(0);
  const [notice, setNotice] = useState<Notice>(null);
  const [menu, setMenu] = useState(false);
  const loc = useLocation();
  useScrollHints();
  useEffect(() => { window.scrollTo(0, 0); }, [loc.pathname]);
  useEffect(() => { setMenu(false); document.querySelectorAll<HTMLDetailsElement>(".nav details[open]").forEach((d) => { d.open = false; }); }, [loc.key]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        if (window.matchMedia?.("(max-width: 860px)").matches) setMenu(true);
        window.setTimeout(() => document.querySelector<HTMLInputElement>(".navsearch input")?.focus(), 0);
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);
  // The open menu covers the whole phone screen: the page behind it stays still, and Escape closes it.
  useEffect(() => {
    document.documentElement.classList.toggle("nav-open", menu);
    if (!menu) return;
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setMenu(false); };
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("keydown", esc); document.documentElement.classList.remove("nav-open"); };
  }, [menu]);
  const [signInError, setSignInError] = useState<unknown>(null);
  useEffect(() => {
    setSignInError(null);
    api<Me>("/api/me").then((m) => { setMe(m); setNeedLogin(false); setNotice(null); }).catch((e) => {
      if (e instanceof ApiError && (e.status === 401 || e.status === 403)) {
        const t = getToken();
        setNotice(t ? (e.status === 403 ? { kind: "denied", email: emailFromToken(t) } : { kind: "expired" }) : null);
        clearToken(); setNeedLogin(true);
      } else { setNeedLogin(false); setSignInError(e); }
    });
  }, [n]);
  // One sign-in for every tab: signing in or out in another tab is followed here, and a sign-in the server no longer accepts
  // shows the sign-in screen (the page stays where it is, so signing in again brings you straight back to it).
  const needLoginRef = useRef(false);
  needLoginRef.current = needLogin;
  useEffect(() => {
    const ended = () => { setNotice({ kind: "expired" }); setMe(null); setNeedLogin(true); };
    const changed = (e: StorageEvent) => {
      if (e.key !== null && e.key !== "ri_token") return;
      if (e.newValue) { if (needLoginRef.current) setN((v) => v + 1); }
      else { setNotice(null); setMe(null); setNeedLogin(true); }
    };
    window.addEventListener(AUTH_EXPIRED, ended);
    window.addEventListener("storage", changed);
    return () => { window.removeEventListener(AUTH_EXPIRED, ended); window.removeEventListener("storage", changed); };
  }, []);
  const signedIn = me !== null;
  useEffect(() => (signedIn ? keepSessionAlive() : undefined), [signedIn]);
  const [waiting, setWaiting] = useState(0);
  const refreshApprovals = () => {
    if (!me?.permissions.some((p) => p === "approvals.read_own" || p === "approvals.read_all")) {
      setWaiting(0);
      return;
    }
    api<{ items: { status: string }[] }>("/api/approvals")
      .then((d) => setWaiting(d.items.filter((a) => a.status === "pending").length))
      .catch(() => setWaiting(0));
  };
  useEffect(refreshApprovals, [me, loc.pathname]);
  if (needLogin) return <Landing onDone={() => setN(n + 1)} notice={notice} />;
  if (!me) return <div className="shell">
    <div className="nav nav-signing"><div className="nav-top"><div className="brand"><Brand /></div><LanguageSwitcher /></div></div>
    <main className="page">
      <h1>{tr("Signing you in")}</h1>
      {signInError ? <Err e={signInError} onRetry={() => setN((value) => value + 1)} /> : <Skeleton label={tr("Signing you in")} />}
    </main>
  </div>;
  // Claude or ChatGPT sent the person here to approve a connection: a focused page, no navigation around it
  if (loc.pathname === "/connect/authorize") return <ConnectAuthorize />;
  const can = (p: string) => me.permissions.includes(p);
  const all = sections(can);
  const current = all.find((s) => s.tabs.some((x) => x.on(loc.pathname, loc.search)));
  const admin = can("admin.sources") || can("sources.read") || can("audit.read") || can("admin.costs");
  const approver = waiting > 0 && (can("approvals.read_own") || can("approvals.read_all"));
  const sub = (s: Section) => (s.tabs.length > 1 ? s.tabs.map((x) => tr(x.label)).join(" · ") : null);
  return (
    <div className="shell">
      <nav className={`nav${menu ? " open" : ""}`} aria-label={tr("Primary")}>
        <div className="nav-top">
          <div className="brand"><Brand /></div>
          <button className="nav-toggle" aria-expanded={menu} aria-controls="nav-panel" onClick={() => setMenu(!menu)}>
            <svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">{menu ? <path d="M4 4l12 12M16 4L4 16" /> : <path d="M3 5h14M3 10h14M3 15h14" />}</svg>
            <span>{menu ? tr("Close") : "Menu"}</span>
          </button>
        </div>
        <div className="nav-panel" id="nav-panel" onClick={(e) => { if ((e.target as HTMLElement).closest("a")) setMenu(false); }}>
          <div className="nav-find">
            <form className="navsearch" role="search" aria-label={tr("Navigation search")} onSubmit={(e) => { e.preventDefault(); const v = (new FormData(e.currentTarget).get("q") as string || "").trim(); if (v) nav(`/search?q=${encodeURIComponent(v)}`); }}>
              <input name="q" aria-label={tr("Search the workspace")} placeholder={tr("Search")} /><kbd aria-hidden="true">⌘K</kbd></form>
            <NavLink to="/assistant" className={({ isActive }) => `nav-ask${isActive ? " active" : ""}`} aria-label={tr("Ask the assistant")} title={tr("Ask the assistant")}><IconAssistant /><span>{tr("Ask")}</span></NavLink>
          </div>
          {all.map((s) => <div key={s.key} className="nav-sec">
            <NavLink to={s.tabs[0].to} aria-label={tr(s.label)} className={() => `navlink${current?.key === s.key ? " active" : ""}`}
              aria-current={current?.key === s.key ? "page" : undefined}><s.Icon /><span>{tr(s.label)}</span></NavLink>
            {sub(s) && <span className="nav-in" aria-hidden="true">{sub(s)}</span>}
          </div>)}
          <div className="nav-foot">
            <details className="nav-menu">
              <summary><IconGuide /><span>{tr("Help and reference")}</span></summary>
              <div className="nav-menu-list">
                <NavLink to="/library">{tr("Library")}</NavLink>
                <NavLink to="/knowledge">{tr("Knowledge base")}</NavLink>
                <NavLink to="/guide">{tr("How it works")}</NavLink>
              </div>
            </details>
            {admin && <NavLink to={approver ? "/admin/approvals" : "/admin"} className={({ isActive }) => `nav-plain${isActive || loc.pathname.startsWith("/admin") ? " active" : ""}`}>
              <IconAdmin /><span>{tr("Administration")}</span>{approver && <b className="nav-count" title={tr("Approvals ({} waiting)", waiting)}>{waiting}</b>}</NavLink>}
            {!admin && approver && <NavLink to="/admin/approvals" className="nav-plain"><IconAdmin /><span>{tr("Approvals")}</span><b className="nav-count">{waiting}</b></NavLink>}
            <details className="nav-menu nav-me">
              <summary><span className="nav-me-id"><b>{me.email}</b><small>{lab("role", me.role)}</small></span></summary>
              <div className="nav-menu-list">
                <NavLink to="/connections">{tr("My connections")}</NavLink>
                <div className="nav-menu-lang"><span>{tr("Language")}</span><LanguageSwitcher /></div>
                <button type="button" onClick={() => { clearToken(); setMe(null); setNeedLogin(true); }}>{tr("Sign out")}</button>
              </div>
            </details>
          </div>
        </div>
      </nav>
      <main className="main">
        <SectionTabs s={current} path={loc.pathname} search={loc.search} />
        <Routes>
          <Route path="/" element={<Navigate to={can("today.read") ? "/today" : "/admin"} replace />} />
          <Route path="/today" element={<Today canReview={can("research.request")} canCampaign={can("draft.create")} />} />
          <Route path="/signals" element={<BuyingSignals canCampaign={can("draft.create")} canPeople={can("contacts.read")} />} />
          <Route path="/tenders" element={<div className="page"><Tenders canRefresh={can("admin.sources")} /></div>} />
          <Route path="/calendar" element={<div className="page"><Calendar /></div>} />
          <Route path="/forecast" element={<div className="page">{can("forecast.read") ? <Forecast canManage={can("forecast.manage")} /> : <Navigate to="/" replace />}</div>} />
          <Route path="/clients" element={<div className="page">{can("forecast.read") ? <Clients /> : <Navigate to="/" replace />}</div>} />
          <Route path="/competitors" element={<Navigate to="/competitors/briefing" replace />} />
          <Route path="/competitors/:view/:key?" element={<div className="page"><Competitors /></div>} />
          <Route path="/people" element={<div className="page"><People /></div>} />
          <Route path="/people/:id" element={<div className="page"><Person key={loc.pathname} canConsent={can("draft.create")} /></div>} />
          <Route path="/campaigns" element={<div className="page"><CampaignList /></div>} />
          <Route path="/campaigns/new" element={<div className="page"><NewCampaign /></div>} />
          <Route path="/campaigns/:id" element={<div className="page"><CampaignDetail key={loc.pathname} canDecide={can("approvals.decide")} /></div>} />
          <Route path="/guide" element={<Guide can={can} />} />
          <Route path="/connections" element={<div className="page"><Connections /></div>} />
          <Route path="/assistant" element={<div className="page"><Assistant email={me.email} /></div>} />
          <Route path="/feed" element={<div className="page"><Feed /></div>} />
          <Route path="/renewals" element={<div className="page"><Renewals canAdd={can("research.request")} /></div>} />
          <Route path="/search" element={<div className="page"><Search /></div>} />
          <Route path="/library" element={<div className="page"><LibraryHub /></div>} />
          <Route path="/knowledge/:doc?" element={<Knowledge />} />
          <Route path="/accounts" element={<div className="page"><Accounts me={me} /></div>} />
          <Route path="/accounts/:id" element={<div className="page"><Account key={loc.pathname} me={me} /></div>} />
          <Route path="/opportunities/:id" element={<div className="page"><Opportunity key={loc.pathname} me={me} /></div>} />
          <Route path="/explorer" element={<Navigate to="/accounts" replace />} />
          <Route path="/admin/*" element={<div className="page"><Admin me={me} waiting={waiting} refreshApprovals={refreshApprovals} /></div>} />
        </Routes>
      </main>
    </div>
  );
}
