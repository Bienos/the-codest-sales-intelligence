import { useEffect, useRef, useState } from "react";
import { setToken, signedInBefore, startSession } from "../api";
import { LanguageSwitcher, getLanguage, tr, useLanguage } from "../locale";

/** The Codest's official logo, unchanged; on this light page it is shown black (styled in landing.css), as thecodest.co does on white. */
const CodestLogo = ({ className }: { className: string }) => <img className={className} src="/brand/logo-white.svg" alt="The Codest" width={144} height={36} />;

export type Notice = { kind: "denied" | "expired"; email?: string } | null;
declare global { interface Window { google?: any } }

type Cfg = { google_client_id?: string | null; env?: string; allowed_domain?: string | null } | null;

/* Sign-in: Google renders its own button into every `.g-slot` on the page (hero and closing band).
   In development, without a Google client id, a signed development token can be pasted instead. */
function useGoogleButtons(cfg: Cfg, onDone: () => void, setErr: (e: string) => void, setSigning: (b: boolean) => void, notice: Notice, panel: boolean) {
  const locale = useLanguage();
  const initialized = useRef<string>();
  const [ready, setReady] = useState(false);
  useEffect(() => {
    if (!cfg?.google_client_id) return;
    let active = true;
    const render = () => {
      if (!active) return;
      if (initialized.current !== cfg.google_client_id) {
        window.google.accounts.id.initialize({ client_id: cfg.google_client_id, ...(cfg.allowed_domain ? { hd: cfg.allowed_domain } : {}), ux_mode: "popup", itp_support: true,
          auto_select: true, cancel_on_tap_outside: false, use_fedcm_for_prompt: true,
          callback: async (r: any) => { setSigning(true); setToken(r.credential); await startSession(); onDone(); } });
        initialized.current = cfg.google_client_id ?? undefined;
        // Someone who has signed in on this browser before (and did not sign out) is signed straight back in by Google, without a click,
        // when their session ends; anyone else sees Google's one-tap card. Not after "this account has no access", or it would loop.
        if (notice?.kind !== "denied" && (signedInBefore() || notice?.kind === "expired")) window.google.accounts.id.prompt();
      }
      document.querySelectorAll<HTMLElement>(".lp .lp-g-slot").forEach((slot) => {
        slot.replaceChildren();
        const width = Math.max(200, Math.min(360, Math.floor(slot.clientWidth || 280)));     // never wider than the space it has, or Google's button is cut
        window.google.accounts.id.renderButton(slot, { theme: slot.dataset.theme || "filled_black", size: "large", text: "continue_with", shape: "pill", logo_alignment: "left", width, locale });
      });
      setReady(true);
    };
    let t = 0;
    const onResize = () => { clearTimeout(t); t = window.setTimeout(() => { if (window.google?.accounts?.id) render(); }, 250); };
    window.addEventListener("resize", onResize);
    if (window.google?.accounts?.id) { render(); return () => { active = false; window.removeEventListener("resize", onResize); }; }
    const script = document.createElement("script");
    script.src = "https://accounts.google.com/gsi/client";
    script.async = true;
    script.onload = render;
    script.onerror = () => { if (active) setErr(tr("Google Sign-In could not be loaded.")); };
    document.head.appendChild(script);
    return () => { active = false; window.removeEventListener("resize", onResize); script.remove(); };
  }, [cfg, locale, panel]);         // the sign-in panel has a slot of its own: draw the button into it when it opens
  return ready;
}

function SignIn({ cfg, ready, err, signing, notice, onDone, theme }: {
  cfg: Cfg; ready: boolean; err: string; signing: boolean; notice?: Notice; onDone: () => void; theme: "filled_black" | "outline";
}) {
  const [t, setT] = useState("");
  const [slow, setSlow] = useState(false);
  useEffect(() => { const timer = setTimeout(() => setSlow(true), 6000); return () => clearTimeout(timer); }, []);
  return (
    <div className="lp-si">
      {notice?.kind === "denied" && <div className="lp-si-msg lp-err" role="alert"><b>{notice.email ?? tr("This Google account")}{" " + tr("has not been given access.")}</b><br />{tr("Sign in with your The Codest work Google account. If you have more than one Google account, choose the work one. If it still does not let you in, ask an administrator.")}</div>}
      {notice?.kind === "expired" && <div className="lp-si-msg lp-ok" role="status">{tr("Your session ended. Sign in again to continue.")}</div>}
      {cfg?.google_client_id ? <>
          <div className="lp-g-slot" data-theme={theme} aria-busy={!ready} />
          {!ready && !err && <div className="lp-si-wait" role="status">{tr("Loading Google sign-in")}</div>}
          {signing && <div className="lp-si-msg lp-ok" role="status">{tr("Signing you in")}</div>}
          {!ready && slow && !err && <p className="lp-si-wait">{tr("If the Google button does not appear, allow pop-ups and third-party sign-in for this site, or try another browser.")}</p>}
        </> :
        cfg && cfg.env !== "production" ? <form className="lp-si-dev" onSubmit={(e) => { e.preventDefault(); setToken(t); onDone(); }}>
            <input aria-label={tr("Development token")} type="password" value={t} onChange={(e) => setT(e.target.value)} placeholder={tr("Development token")} />
            <button type="submit">{tr("Continue")}</button>
          </form> :
        cfg ? <div className="lp-si-msg lp-err">{tr("Sign-in is not configured. An administrator must set RI_GOOGLE_CLIENT_ID.")}</div> : <span className="lp-si-wait">{tr("Loading")}</span>}
      {err && <div className="lp-si-msg lp-err" role="alert">{tr(err)}</div>}
    </div>
  );
}

const GATES = [
  { k: "01 · Proof", s: "quote at the source", h: ["First, ", "proof."], p: "Every signal carries a sentence, word for word, from the source page. Rumours, reprints and guesses drop out before anyone sees them.", n: "1 403", u: ["of 4 812 events", "have a quote"] },
  { k: "02 · Context", s: "one programme", h: ["One company, ", "one", " story."], p: "A system replacement, hiring and a tender at the same bank are one programme, not three separate alerts.", n: "212", u: ["programmes", "at clients"] },
  { k: "03 · Selection", s: "seven gates", h: ["Seven questions before anything ", "reaches you."], p: "Is it proven? Are they looking for an outside team? Is it our league? Only what passes them all lands on your list.", n: "64", u: ["passed", "every gate"] },
];

export default function Landing({ onDone, notice }: { onDone: () => void; notice: Notice }) {
  const lang = useLanguage();
  const shot = lang === "pl" ? "-pl" : "";            // the real-screen card shows the app in the page's language
  const [cfg, setCfg] = useState<Cfg>(null);
  const [err, setErr] = useState("");
  const [signing, setSigning] = useState(false);
  useEffect(() => { fetch("/api/config").then((r) => r.json()).then(setCfg).catch(() => setErr(tr("Cannot reach the server."))); }, []);
  // The sign-in panel: opened by the Sign in button (on a phone too), and open straight away on the shared address /login (or #signin),
  // or when a session has just ended, so nobody has to scroll to find Google's button.
  const [panel, setPanel] = useState(() => window.location.pathname === "/login" || window.location.hash === "#signin" || notice !== null);
  const ready = useGoogleButtons(cfg, onDone, setErr, setSigning, notice, panel);
  const panelRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!panel) return;
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setPanel(false); };
    document.addEventListener("keydown", esc);
    panelRef.current?.focus();
    return () => document.removeEventListener("keydown", esc);
  }, [panel]);
  const root = useRef<HTMLDivElement>(null);
  const mark = useRef<HTMLCanvasElement>(null);
  // The story's graphics load after the page has painted, so the headline is never waiting for them. Started again when the
  // language changes, so the labels drawn on the globe follow it.
  useEffect(() => {
    let stop = () => {}, live = true;
    import("./landingScene").then(({ startScene, startMark }) => {
      if (!live || !root.current) return;
      const a = startScene(root.current), b = startMark(mark.current); stop = () => { a(); b(); };
    }).catch((e) => console.error("landing scene", e));
    return () => { live = false; stop(); };
  }, [lang]);
  const [scrolled, setScrolled] = useState(false);
  useEffect(() => { const on = () => setScrolled(window.scrollY > 8); on(); window.addEventListener("scroll", on, { passive: true }); return () => window.removeEventListener("scroll", on); }, []);
  const sign = { cfg, ready, err, signing, onDone };
  return (
    <div className="lp" ref={root}>
      <div className="lp-sky" aria-hidden="true" />
      <header className={`lp-nav lp-gut${scrolled ? " lp-scrolled" : ""}`}>
        <div className="lp-logo"><CodestLogo className="lp-logo-img" /><small>Revenue Intelligence</small></div>
        <div className="lp-nav-r"><LanguageSwitcher /><button type="button" className="lp-pill" onClick={() => setPanel(true)} aria-haspopup="dialog" aria-expanded={panel}><span className="lp-dot" />{tr("Sign in")}</button></div>
      </header>
      <nav className="lp-prog" id="lp-prog" aria-hidden="true">{["Signals", "Proof", "Context", "Selection", "Action"].map((l, i) => <i key={l} className={i ? undefined : "lp-on"} data-l={`0${i} · ${tr(l)}`} />)}</nav>

      <div className="lp-scrolly" id="lp-scrolly">
        <div className="lp-field" aria-hidden="true">
          <div className="lp-legend"><span><i className="lp-lg-t" />{tr("TENDERS")} <b data-n="318">318</b></span><span><i className="lp-lg-h" />{tr("HIRING")} <b data-n="1204">1 204</b></span><span><i className="lp-lg-f" />{tr("FUNDING")} <b data-n="96">96</b></span><span><i className="lp-lg-l" />{tr("LEADERSHIP")} <b data-n="41">41</b></span></div>
        </div>
        <div className="lp-chapters">
          <section className="lp-ch lp-hero lp-gut" id="signin">
            <span className="lp-mono"><span className="lp-caret" aria-hidden="true">&gt;<i>_</i></span>The Codest Revenue Intelligence</span>
            <h1 className="lp-serif">{getLanguage() === "pl" ? <>{"Każdy nowy projekt zaczyna się od sygnału."}<br /><em>Nie przegap żadnego.</em></> : <>{"Every new project starts with a signal."}<br /><em>Don't miss one.</em></>}</h1>
            <p>{tr("Tenders, hiring, vendor changes and fresh funding at banks, insurers and fintechs across the UK, DACH, the Nordics and Poland. Every day, checked at the source, with a ready reason to call.")}</p>
            <SignIn {...sign} notice={notice} theme="filled_black" />
            <div className="lp-note">{tr("For everyone at The Codest: sign in with your work Google account.")}</div>
            <div className="lp-feed" aria-label={tr("Example signals")}>
              <div><i /><span><b>Example Bank AG</b> {tr("selected a core banking vendor")}</span><em>NEWSROOM</em></div>
              <div><i /><span><b>Example Insurance SE</b> {tr("appointed a new CTO")}</span><em>LEADERSHIP</em></div>
            </div>
          </section>
          {GATES.map((g, i) => (
            <section key={g.k} className={`lp-ch ${i % 2 ? "lp-r" : "lp-l"} lp-gut`}>
              <div className="lp-card">
                <div className="lp-mono"><span>{tr(g.k)}</span><span>{tr(g.s)}</span></div>
                <h2 className="lp-serif">{tr(g.h[0])}<em>{tr(g.h[1])}</em>{g.h[2] ? tr(g.h[2]) : null}</h2>
                <p>{tr(g.p)}</p>
                <div className="lp-stat"><b>{g.n}</b><span>{tr(g.u[0])}<br />{tr(g.u[1])}</span></div>
              </div>
            </section>
          ))}
          <section className="lp-ch lp-r lp-gut">
            <div className="lp-card">
              <div className="lp-mono"><span>{tr("04 · Action")}</span><span>{tr("this morning")}</span></div>
              <h2 className="lp-serif">{tr("One move.")} <em>{tr("One reason.")}</em></h2>
              <p>{tr("Instead of a hundred-line list: one concrete next step, an email, a meeting or an offer, with a reason and a quote. A second person approves before anything goes out.")}</p>
              <div className="lp-next"><small>{tr("Next step · example")}</small><b>{tr("Propose a migration team, Example Bank AG")}</b><span>{tr("Reason: the bank selected a new core vendor. Quote from the bank's site, 2 days ago.")}</span></div>
            </div>
          </section>
        </div>
      </div>

      <section className="lp-bento-sec lp-gut">
        <div className="lp-sec-h lp-rv"><span className="lp-mono">{tr("What you can do")}</span><h2 className="lp-serif">{tr("From the first signal")} <em>{tr("to the signature.")}</em></h2><p>{tr("Six places where the sales team spends its day. Each one shows facts, not hunches.")}</p></div>
        <div className="lp-bento lp-bx2">
          <article className="lp-b lp-w4 lp-dark lp-rv" style={{ ["--i" as any]: 0 }}><span className="lp-mono">01 · Today</span>
            <div className="lp-fv lp-fv-today" data-act="today"><div className="lp-on"><i /><u style={{ ["--h" as any]: "#1F5C8F" }}>EB</u><b>Example Bank AG</b><em>{tr("reply")}</em></div><div><i /><u style={{ ["--h" as any]: "#0E7490" }}>EP</u><b>Example Pay AS</b><em>{tr("tender · Fri")}</em></div><div><i /><u style={{ ["--h" as any]: "#6A3FC9" }}>EI</u><b>Example Insurance</b><em>{tr("new CTO")}</em></div></div>
            <h3 className="lp-serif">{tr("Your day")} <em>{tr("in one list")}</em></h3><p>{tr("In the morning you see what matters most: who replied, which deadline is closing and which new signal is strongest.")}</p></article>
          <article className="lp-b lp-w2 lp-rv" style={{ ["--i" as any]: 1 }}><span className="lp-mono">{tr("02 · Accounts")}</span>
            <div className="lp-fv lp-fv-acc" data-act="acc"><div><u style={{ ["--h" as any]: "#1F5C8F" }}>EB</u><b>Example Bank AG</b><small>2 d</small><span className="lp-t lp-p">{tr("Tender")}</span></div><div><u style={{ ["--h" as any]: "#0E7490" }}>EP</u><b>Example Pay AS</b><small>5 d</small><span className="lp-t lp-f">{tr("Funding")}</span></div><div><u style={{ ["--h" as any]: "#B8402F" }}>EF</u><b>Example Fintech</b><small data-new={tr("just now")}>9 d</small><span className="lp-t lp-r">{tr("Hiring")}</span></div></div>
            <h3 className="lp-serif">{getLanguage() === "pl" ? <>Kto <em>właśnie</em> kupuje</> : <>Who is buying <em>right now</em></>}</h3><p>{tr("What changed at each client. Always with a quote from the source.")}</p></article>
          <article className="lp-b lp-w2 lp-rv" style={{ ["--i" as any]: 0 }}><span className="lp-mono">{tr("03 · Campaigns")}</span>
            <div className="lp-fv lp-fv-fun">
              <div style={{ ["--w" as any]: "100%" }}><span>{tr("Sent")}</span><b data-n="120">120</b></div><div style={{ ["--w" as any]: "62%" }}><span>{tr("Opened")}</span><b data-n="74">74</b></div>
              <div style={{ ["--w" as any]: "30%" }}><span>{tr("Replies")}</span><b data-n="18">18</b></div><div className="lp-pk" style={{ ["--w" as any]: "26%" }}><span>{tr("Meetings")}</span><b data-n="6">6</b></div></div>
            <h3 className="lp-serif">{tr("Messages that")} <em>{tr("have a reason")}</em></h3><p>{tr("A signal turns into a campaign. You see opens, replies and meetings.")}</p></article>
          <article className="lp-b lp-w2 lp-rv" style={{ ["--i" as any]: 1 }}><span className="lp-mono">{tr("04 · Deadlines")}</span>
            <div className="lp-fv lp-fv-cal">
              <div className="lp-dn">{["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => <span key={d}>{tr(d)}</span>)}</div>
              <div className="lp-dd">{Array.from({ length: 14 }, (_, i) => i + 1).map((d) => <span key={d} style={{ ["--i" as any]: d }} className={d === 4 ? "lp-due" : d === 12 ? "lp-soon" : d % 7 === 6 || d % 7 === 0 ? "lp-we" : ""}>{d}{d === 4 && <em className="lp-pop">{tr("Tender · Example Agency")}<br /><small>{tr("closes Thu 12:00")}</small></em>}</span>)}</div>
              <small><i className="lp-due" />{tr("tender · Example Agency")} <i className="lp-soon" />{tr("renewal")}</small></div>
            <h3 className="lp-serif">{tr("No tender")} <em>{tr("slips past")}</em></h3><p>{tr("Tenders and contract renewals in one calendar.")}</p></article>
          <article className="lp-b lp-w2 lp-rv" style={{ ["--i" as any]: 2 }}><span className="lp-mono">05 · Revenue</span>
            <div className="lp-fv lp-fv-line" data-act="line"><svg viewBox="0 0 300 110" preserveAspectRatio="none" aria-hidden="true"><defs><linearGradient id="lp-lg" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="#B87DFF" stopOpacity=".45" /><stop offset="1" stopColor="#B87DFF" stopOpacity="0" /></linearGradient></defs>
              <path className="lp-ar" d="M0 92 C40 88 60 74 100 76 S160 56 190 50 L190 110 L0 110Z" fill="url(#lp-lg)" />
              <path className="lp-ln" pathLength={1} d="M0 92 C40 88 60 74 100 76 S160 56 190 50" fill="none" stroke="#0D124C" strokeWidth="2.5" vectorEffect="non-scaling-stroke" />
              <path className="lp-fc" d="M190 50 C230 40 260 30 300 22" fill="none" stroke="#F2096E" strokeWidth="2.5" strokeDasharray="6 6" vectorEffect="non-scaling-stroke" />
              <line x1="190" x2="190" y1="10" y2="110" stroke="#0D124C" strokeOpacity=".2" vectorEffect="non-scaling-stroke" /></svg>
              <span className="lp-lb lp-l1">{tr("facts")}</span><span className="lp-lb lp-l2">{tr("today")}</span><span className="lp-lb lp-l3">{tr("forecast")}</span><span className="lp-rd" aria-hidden="true"><i /><b /></span></div>
            <h3 className="lp-serif">{tr("Facts from the funnel,")} <em>{tr("forecast apart")}</em></h3><p>{tr("Open deals, wins and losses from Pipedrive, plus the client book.")}</p></article>
          <article className="lp-b lp-w6 lp-rv" style={{ ["--i" as any]: 0 }}><span className="lp-mono">{tr("06 · Market")}</span>
            <div className="lp-fv lp-fv-comp" data-act="comp" data-a={tr("last quarter")} data-b={tr("this quarter")}>
              <div style={{ ["--w" as any]: "86%" }} data-v="86 72"><span>Example Rival A</span><i /><b data-n="86">86</b></div>
              <div className="lp-us" style={{ ["--w" as any]: "64%" }} data-v="64 91"><span>The Codest</span><i /><b data-n="64">64</b></div>
              <div style={{ ["--w" as any]: "41%" }} data-v="41 38"><span>Example Rival B</span><i /><b data-n="41">41</b></div></div>
            <div className="lp-b-txt"><h3 className="lp-serif">{tr("Where we")} <em>{tr("win")}</em>{tr(", and where we don't")}</h3><p>{tr("Who else shows up at our clients, how often, and where we are ahead.")}</p></div></article>
          <article className="lp-b lp-w6 lp-shot lp-rv" style={{ ["--i" as any]: 0 }}><span className="lp-mono">{tr("07 · The real screen")}</span>
            <div className="lp-b-txt"><h3 className="lp-serif">{tr("This is")} <em>{tr("Today")}</em></h3><p>{tr("The screen everyone opens in the morning, shown here with example companies.")}</p></div>
            <figure className="lp-frame"><div className="lp-frame-bar" aria-hidden="true"><i /><i /><i /><span>{tr("Revenue Intelligence")} · {tr("Today")}</span></div>
              <img src={`/landing/today${shot}-1200.webp`} srcSet={`/landing/today${shot}-1200.webp 1200w, /landing/today${shot}-2400.webp 2400w`} sizes="(max-width: 1260px) 92vw, 1180px" width={1200} height={750} loading="lazy" decoding="async"
                alt={tr("The Today screen with example data: tender deadlines for the next two weeks, what is new, and today's list of who to contact.")} /></figure></article>
        </div>
      </section>

      <section className="lp-end lp-gut"><div className="lp-end-in"><div className="lp-end-copy">
        <h2 className="lp-serif">{tr("Your next move")} <em>{tr("is already waiting.")}</em></h2>
        <SignIn {...sign} theme="outline" />
        <div className="lp-note">{tr("Internal tool of The Codest. Sign in with your work Google account.")}</div>
      </div><div className="lp-mk"><canvas ref={mark} aria-hidden="true" /><span className="lp-mono lp-mk-c">{tr("every signal ends at one place")}</span></div></div></section>

      {panel && <div className="lp-panel-bg" onClick={(e) => { if (e.target === e.currentTarget) setPanel(false); }}>
        <div className="lp-panel" role="dialog" aria-modal="true" aria-labelledby="lp-panel-h" tabIndex={-1} ref={panelRef}>
          <button type="button" className="lp-panel-x" onClick={() => setPanel(false)} aria-label={tr("Close")}>
            <svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><path d="M5 5l10 10M15 5L5 15" /></svg></button>
          <CodestLogo className="lp-panel-logo" />
          <h2 id="lp-panel-h" className="lp-serif">{tr("Sign in to")} <em>Revenue Intelligence</em></h2>
          <p>{tr("Use your The Codest Google account. You stay signed in on this device.")}</p>
          <SignIn {...sign} notice={notice} theme="filled_black" />
          <div className="lp-note">{tr("For everyone at The Codest: sign in with your work Google account.")}</div>
        </div>
      </div>}
      <footer className="lp-gut"><span>© The Codest Revenue Intelligence</span><span>{tr("Numbers and companies shown are examples")}</span></footer>
    </div>
  );
}
