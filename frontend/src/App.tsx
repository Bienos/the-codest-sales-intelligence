import { Suspense, lazy, useEffect, useRef, useState } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { AUTH_EXPIRED, ApiError, api, clearToken, getToken, keepSessionAlive, trackPageView } from "./api";
import Sidebar, { SectionTabs } from "./components/Sidebar";
import { LanguageSwitcher, tr, useLanguage } from "./locale";
const Today = lazy(() => import("./pages/Today"));
const Accounts = lazy(() => import("./pages/Accounts").then((m) => ({ default: m.Accounts })));
const Account = lazy(() => import("./pages/AccountDetail").then((m) => ({ default: m.Account })));
const Opportunity = lazy(() => import("./pages/Opportunity"));
const Admin = lazy(() => import("./pages/Admin"));
const Guide = lazy(() => import("./pages/Guide"));
import Landing, { Notice } from "./pages/Landing";
const Search = lazy(() => import("./pages/Search"));
const Feed = lazy(() => import("./pages/Feed"));
const LibraryHub = lazy(() => import("./pages/LibraryHub"));
const Knowledge = lazy(() => import("./pages/Knowledge"));
const People = lazy(() => import("./pages/People"));
const Person = lazy(() => import("./pages/Person"));
const Tenders = lazy(() => import("./pages/Tenders"));
const Calendar = lazy(() => import("./pages/Calendar"));
const Connections = lazy(() => import("./pages/Connections"));
const BuyingSignals = lazy(() => import("./pages/BuyingSignals"));
const CampaignDetail = lazy(() => import("./pages/Campaigns").then((m) => ({ default: m.CampaignDetail })));
const CampaignList = lazy(() => import("./pages/Campaigns").then((m) => ({ default: m.CampaignList })));
const NewCampaign = lazy(() => import("./pages/Campaigns").then((m) => ({ default: m.NewCampaign })));
const Forecast = lazy(() => import("./pages/Forecast"));
const PilotList = lazy(() => import("./pages/Pilots").then((m) => ({ default: m.PilotList })));
const PilotForm = lazy(() => import("./pages/Pilots").then((m) => ({ default: m.PilotForm })));
const PilotDetail = lazy(() => import("./pages/Pilots").then((m) => ({ default: m.PilotDetail })));
const MeetingKitList = lazy(() => import("./pages/MeetingKits").then((m) => ({ default: m.MeetingKitList })));
const MeetingKitForm = lazy(() => import("./pages/MeetingKits").then((m) => ({ default: m.MeetingKitForm })));
const MeetingKitDetail = lazy(() => import("./pages/MeetingKits").then((m) => ({ default: m.MeetingKitDetail })));
const Champions = lazy(() => import("./pages/Champions"));
const OfferMatrix = lazy(() => import("./pages/OfferMatrix"));
const ProofLibrary = lazy(() => import("./pages/ProofLibrary"));
const GrowthBoard = lazy(() => import("./pages/GrowthBoard"));
const IcpStatus = lazy(() => import("./pages/IcpStatus"));
const ResearchForm = lazy(() => import("./pages/Research").then((m) => ({ default: m.ResearchForm })));
const ResearchDetail = lazy(() => import("./pages/Research").then((m) => ({ default: m.ResearchDetail })));
const Clients = lazy(() => import("./pages/Clients"));
const Renewals = lazy(() => import("./pages/Renewals"));
const SavedSignals = lazy(() => import("./pages/SavedSignals"));
const Competitors = lazy(() => import("./pages/Competitors"));
const Insights = lazy(() => import("./pages/Insights"));
const MarketTrends = lazy(() => import("./pages/MarketTrends"));
const Geo = lazy(() => import("./pages/geo/Geo"));
const Assistant = lazy(() => import("./pages/Assistant"));
const ConnectAuthorize = lazy(() => import("./pages/ConnectAuthorize"));
import { Err, Skeleton, useScrollHints, Brand } from "./components/ui";

type Me = { email: string; name?: string | null; avatar_url?: string | null; role: string; permissions: string[] };

function emailFromToken(t: string | null): string | undefined {
  try { return JSON.parse(atob((t ?? "").split(".")[1].replace(/-/g, "+").replace(/_/g, "/"))).email; } catch { return undefined; }
}

export default function App() {
  useLanguage();
  const [me, setMe] = useState<Me | null>(null);
  const [needLogin, setNeedLogin] = useState(false);
  const [n, setN] = useState(0);
  const [notice, setNotice] = useState<Notice>(null);
  const loc = useLocation();
  useScrollHints();
  useEffect(() => { window.scrollTo(0, 0); }, [loc.pathname]);
  // Which pages people open (backend: ri/page_views.py): one record per page opened, not per click inside it; never blocks the page.
  const viewed = useRef("");
  useEffect(() => {
    if (!me) return;
    const view = new URLSearchParams(loc.search).get("view") ?? "";
    const key = `${loc.pathname}?${view}`;
    if (key === viewed.current) return;
    viewed.current = key;
    trackPageView(loc.pathname, view);
  }, [me, loc.pathname, loc.search]);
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
  if (loc.pathname === "/connect/authorize") return <Suspense fallback={null}><ConnectAuthorize /></Suspense>;
  const can = (p: string) => me.permissions.includes(p);
  const admin = can("admin.sources") || can("sources.read") || can("audit.read") || can("admin.costs") || can("competitors.manage");
  return (
    <div className="shell">
      <Sidebar me={me} can={can} admin={admin} waiting={waiting} onSignOut={() => { setMe(null); setNeedLogin(true); }} />
      <main className="main">
        <SectionTabs can={can} />
        <Suspense fallback={<div className="page"><Skeleton rows={6} label={tr("Loading")} /></div>}>
        <Routes>
          <Route path="/" element={<Navigate to={can("today.read") ? "/today" : "/admin"} replace />} />
          <Route path="/login" element={<Navigate to="/" replace />} />
          <Route path="/today" element={<Today canReview={can("research.request")} canCampaign={can("draft.create")} canNote={can("crm.propose")} />} />
          <Route path="/signals" element={<BuyingSignals canCampaign={can("draft.create")} canPeople={can("contacts.read")} />} />
          <Route path="/signals/saved" element={can("accounts.read") ? <SavedSignals /> : <Navigate to="/" replace />} />
          <Route path="/tenders" element={<div className="page"><Tenders canRefresh={can("admin.sources")} /></div>} />
          <Route path="/calendar" element={<div className="page"><Calendar /></div>} />
          <Route path="/forecast" element={<div className="page">{can("forecast.read") ? <Forecast canManage={can("forecast.manage")} /> : <Navigate to="/" replace />}</div>} />
          <Route path="/clients" element={<div className="page">{can("forecast.read") ? <Clients /> : <Navigate to="/" replace />}</div>} />
          <Route path="/icp-status" element={<div className="page">{can("accounts.read") ? <IcpStatus /> : <Navigate to="/" replace />}</div>} />
          <Route path="/growth" element={<div className="page">{can("accounts.read") ? <GrowthBoard /> : <Navigate to="/" replace />}</div>} />
          <Route path="/competitors" element={<Navigate to="/competitors/rivals" replace />} />
          <Route path="/competitors/:view/:key?" element={<div className="page"><Competitors canCampaign={can("draft.create")} /></div>} />
          <Route path="/geo" element={<Navigate to="/geo/overview" replace />} />
          <Route path="/geo/:view/:id?" element={<div className="page">{can("geo.read") ? <Geo /> : <Navigate to="/" replace />}</div>} />
          <Route path="/people" element={<div className="page"><People /></div>} />
          <Route path="/people/:id" element={<div className="page"><Person key={loc.pathname} canConsent={can("draft.create")} /></div>} />
          <Route path="/campaigns" element={<div className="page"><CampaignList /></div>} />
          <Route path="/campaigns/new" element={<div className="page"><NewCampaign /></div>} />
          <Route path="/campaigns/:id" element={<div className="page"><CampaignDetail key={loc.pathname} canDecide={can("approvals.decide")} /></div>} />
          <Route path="/pilots" element={<div className="page">{can("draft.create") ? <PilotList /> : <Navigate to="/" replace />}</div>} />
          <Route path="/pilots/new" element={<div className="page">{can("draft.create") ? <PilotForm key="new" /> : <Navigate to="/" replace />}</div>} />
          <Route path="/pilots/:id" element={<div className="page">{can("draft.create") ? <PilotDetail key={loc.pathname} /> : <Navigate to="/" replace />}</div>} />
          <Route path="/pilots/:id/edit" element={<div className="page">{can("draft.create") ? <PilotForm key={loc.pathname} /> : <Navigate to="/" replace />}</div>} />
          <Route path="/meetings" element={<div className="page">{can("draft.create") ? <MeetingKitList /> : <Navigate to="/" replace />}</div>} />
          <Route path="/meetings/new" element={<div className="page">{can("draft.create") ? <MeetingKitForm key="new" /> : <Navigate to="/" replace />}</div>} />
          <Route path="/meetings/:id" element={<div className="page">{can("draft.create") ? <MeetingKitDetail key={loc.pathname} /> : <Navigate to="/" replace />}</div>} />
          <Route path="/meetings/:id/edit" element={<div className="page">{can("draft.create") ? <MeetingKitForm key={loc.pathname} /> : <Navigate to="/" replace />}</div>} />
          <Route path="/offer-matrix" element={<div className="page">{can("draft.create") ? <OfferMatrix /> : <Navigate to="/" replace />}</div>} />
          <Route path="/proof" element={<div className="page">{can("draft.create") || can("proof.manage") ? <ProofLibrary /> : <Navigate to="/" replace />}</div>} />
          <Route path="/champions" element={<div className="page">{can("contacts.read") ? <Champions /> : <Navigate to="/" replace />}</div>} />
          <Route path="/research" element={<Navigate to="/accounts" replace />} />
          <Route path="/research/new" element={<div className="page">{can("draft.create") ? <ResearchForm key={loc.pathname + loc.search} /> : <Navigate to="/" replace />}</div>} />
          <Route path="/research/:id" element={<div className="page">{can("draft.create") ? <ResearchDetail key={loc.pathname} /> : <Navigate to="/" replace />}</div>} />
          <Route path="/research/:id/edit" element={<div className="page">{can("draft.create") ? <ResearchForm key={loc.pathname} /> : <Navigate to="/" replace />}</div>} />
          <Route path="/guide" element={<Guide can={can} />} />
          <Route path="/connections" element={<div className="page"><Connections /></div>} />
          <Route path="/assistant/:cid?" element={<div className="page page-wide"><Assistant email={me.email} /></div>} />
          <Route path="/feed" element={<div className="page"><Feed /></div>} />
          <Route path="/insights" element={<div className="page page-wide">{can("today.read") ? <Insights /> : <Navigate to="/" replace />}</div>} />
          <Route path="/market" element={<div className="page page-wide">{can("today.read") ? <MarketTrends canCompetitors={can("competitors.read")} canGeo={can("geo.read")} /> : <Navigate to="/" replace />}</div>} />
          <Route path="/renewals" element={<div className="page"><Renewals canAdd={can("research.request")} /></div>} />
          <Route path="/search" element={<div className="page"><Search /></div>} />
          <Route path="/library" element={<div className="page"><LibraryHub canCampaign={can("draft.create")} playbook={([["/offer-matrix", "Offer matrix", can("draft.create")], ["/proof", "Proof library", can("draft.create") || can("proof.manage")], ["/icp-status", "ICP status", can("accounts.read")]] as [string, string, boolean][]).filter((x) => x[2]).map(([to, label]) => [to, label] as [string, string])} /></div>} />
          <Route path="/knowledge/:doc?" element={<Knowledge />} />
          <Route path="/accounts" element={<div className="page"><Accounts me={me} /></div>} />
          <Route path="/accounts/:id" element={<div className="page"><Account key={loc.pathname} me={me} /></div>} />
          <Route path="/opportunities/:id" element={<div className="page"><Opportunity key={loc.pathname} me={me} /></div>} />
          <Route path="/explorer" element={<Navigate to="/accounts" replace />} />
          <Route path="/admin/*" element={<div className="page"><Admin me={me} waiting={waiting} refreshApprovals={refreshApprovals} /></div>} />
        </Routes>
        </Suspense>
      </main>
    </div>
  );
}
