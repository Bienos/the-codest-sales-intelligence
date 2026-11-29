import { useEffect, useRef, useState } from "react";
import { tr } from "../locale";

/* Landing page pieces that show the product itself. Every number and company here is made up and labelled as an example:
   the page is public, so it never shows real pipeline, client or contact data. */

const still = () => typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Plays only while on screen, so off-screen loops cost nothing. */
function useOnScreen<T extends Element>(threshold = 0.25) {
  const ref = useRef<T>(null);
  const [on, setOn] = useState(false);
  useEffect(() => {
    const el = ref.current; if (!el || !("IntersectionObserver" in window)) { setOn(true); return; }
    const io = new IntersectionObserver((es) => setOn(es[0].isIntersecting), { threshold });
    io.observe(el); return () => io.disconnect();
  }, [threshold]);
  return [ref, on] as const;
}

/* ------------------------------------------------------------------ hero: the product, live */
const DAY = [
  { co: "Example Bank AG", why: "Replied to your email", tag: "Reply" },
  { co: "Example Pay AS", why: "Tender closes Friday", tag: "Tender" },
  { co: "Example Insurance plc", why: "New CTO started this week", tag: "Signal" },
];

export function HeroScene() {
  const [ref, on] = useOnScreen<HTMLDivElement>(0.1);
  const [done, setDone] = useState(still() ? 2 : 0);
  useEffect(() => {
    if (still() || !on) return;
    const t = setTimeout(() => setDone((d) => (d + 1) % 4), done === 3 ? 2600 : 1700);
    return () => clearTimeout(t);
  }, [done, on]);
  const total = 5, dn = Math.min(done, 3) + 1, ring = 2 * Math.PI * 22;
  return (
    <div className="hs" ref={ref} data-live={on && !still()} role="img"
      aria-label={tr("The product with example data: today's list ticking off, a signal checked against its quote, the funnel and a competitor ranking.")}>
      <span className="hs-tag" aria-hidden="true">{tr("Example data")}</span>
      <div className="hs-card hs-today" aria-hidden="true">
        <div className="hs-head">
          <div><small>{tr("Today")}</small><b>{tr("Good morning")}</b></div>
          <svg width="56" height="56" viewBox="0 0 56 56"><circle cx="28" cy="28" r="22" fill="none" stroke="#EEF0F8" strokeWidth="6" />
            <circle cx="28" cy="28" r="22" fill="none" stroke="#F2096E" strokeWidth="6" strokeDasharray={`${(dn / total) * ring} ${ring}`} transform="rotate(-90 28 28)" className="hs-ring" />
            <text x="28" y="33" textAnchor="middle" className="hs-ringt">{dn}/{total}</text></svg>
        </div>
        {DAY.map((d, i) => <div key={d.co} className={`hs-row${i < done ? " done" : ""}${i === done ? " now" : ""}`}>
          <i className="hs-box" /><div><b>{d.co}</b><span>{tr(d.why)}</span></div><em className={`hs-chip hs-${d.tag.toLowerCase()}`}>{tr(d.tag)}</em>
        </div>)}
      </div>
      <div className="hs-card hs-signal" aria-hidden="true">
        <small>{tr("Buying signal")} · {tr("Core banking replacement")}</small>
        <p><mark>{tr("“The bank has selected a vendor to replace its core banking platform.”")}</mark></p>
        <div className="hs-sigfoot"><span className="hs-ok">{tr("Quote found")}</span><span>{tr("Press release, bank's own site")}</span></div>
      </div>
      <div className="hs-card hs-funnel" aria-hidden="true">
        <small>{tr("Open in the funnel now")}</small>
        <div className="hs-fn">{[100, 72, 48, 30, 18].map((w, i) => <span key={i} style={{ ["--w" as any]: `${w}%`, ["--d" as any]: `${i * 90}ms` }}><em>{[42, 30, 20, 12, 7][i]}</em></span>)}</div>
      </div>
      <div className="hs-card hs-comp" aria-hidden="true">
        <small>{tr("Competitors")} · {tr("share of voice")}</small>
        {[["Example Rival A", 86], ["The Codest", 64], ["Example Rival B", 41]].map(([n, v]) => <div key={n} className={`hs-bar${n === "The Codest" ? " us" : ""}`}>
          <span>{n}</span><i style={{ ["--w" as any]: `${v}%` }} /></div>)}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ what you can do */
const FEATURES: { k: string; t: string; d: string; pts: string[]; viz: JSX.Element }[] = [
  { k: "today", t: "Today", d: "Who to contact today, and why. One short list, most urgent first.",
    pts: ["Replies waiting and tenders closing", "Fresh signals at your accounts", "Mark it done and the next one comes up"],
    viz: <div className="fv-today">{[1, 1, 0, 0].map((d, i) => <span key={i} className={d ? "d" : ""} />)}</div> },
  { k: "accounts", t: "Accounts and buying signals", d: "Banks, insurers and payment firms you sell to, with what changed at each one.",
    pts: ["Every signal tied to a quote on the source", "People and roles at each account", "News counted once, not ten times"],
    viz: <div className="fv-sig"><i /><i /><i className="hot" /><i /><i /><i className="hot" /><i /><i /><i /></div> },
  { k: "outreach", t: "Outreach campaigns and results", d: "Turn a signal into a campaign, then see who opened, replied and met.",
    pts: ["One contact per person, verified emails", "Drafts wait for a second person", "Replies and meetings by campaign"],
    viz: <div className="fv-bars">{[90, 62, 34, 18].map((h, i) => <span key={i} style={{ height: `${h}%` }} />)}</div> },
  { k: "tenders", t: "Tenders, renewals and deadlines", d: "Public tenders and contract renewals on one calendar, so nothing closes unseen.",
    pts: ["Deadlines for the next two weeks", "Renewals before they go to market", "From notice to bid decision"],
    viz: <div className="fv-cal">{Array.from({ length: 14 }, (_, i) => <span key={i} className={i === 4 ? "due" : i === 9 ? "soon" : ""} />)}</div> },
  { k: "forecast", t: "Forecast and clients", d: "What is open, what was won and where deals stop, from Pipedrive.",
    pts: ["Facts first: open deals, wins, measured leaks", "A forecast clearly marked as one", "Client book with renewals and revenue"],
    viz: <svg className="fv-fc" viewBox="0 0 120 50"><path d="M0 44 L20 38 L40 40 L60 26 L80 30" /><path className="f" d="M80 30 L100 20 L120 14" /><circle cx="80" cy="30" r="3" /></svg> },
  { k: "competitors", t: "Competitors", d: "Who else shows up at your accounts, what they say, and where we stand.",
    pts: ["Share of voice and recent moves", "Where we are ahead and behind", "Briefing for the next pitch"],
    viz: <div className="fv-comp">{[80, 56, 38].map((w, i) => <span key={i} style={{ width: `${w}%` }} className={i === 1 ? "us" : ""} />)}</div> },
];

export function Features() {
  return (
    <div className="ft">
      {FEATURES.map((f, i) => (
        <article key={f.k} className={`ft-card ft-${f.k}`}>
          <div className="ft-top"><span className="ft-n">{String(i + 1).padStart(2, "0")}</span><div className="ft-viz" aria-hidden="true">{f.viz}</div></div>
          <h3>{tr(f.t)}</h3>
          <p>{tr(f.d)}</p>
          <ul>{f.pts.map((p) => <li key={p}>{tr(p)}</li>)}</ul>
        </article>
      ))}
    </div>
  );
}

/* ------------------------------------------------------------------ product showcase: the real layout, example data */
const NAV = ["Today", "Accounts", "Outreach", "Tenders and deadlines", "Revenue", "Competitors"];
const SCREENS = [
  { k: "today", nav: 0, t: "Today", d: "The day starts with a short list: replies first, then deadlines, then the strongest fresh news." },
  { k: "forecast", nav: 4, t: "Forecast", d: "Open deals and wins as they are in Pipedrive, the steps where deals are lost, and a forecast that says it is one." },
  { k: "competitors", nav: 5, t: "Competitors", d: "Who shows up at our accounts, how often, and where we are ahead or behind." },
];
const WAIT = 6500;

function ScreenToday() {
  return <div className="sc-body">
    <div className="sc-h"><small>{tr("Sunday 29 November")}</small><b>{tr("Good morning")}</b></div>
    <div className="sc-tiles">{[["To do today", "5"], ["Replies waiting", "2"], ["Tenders closing", "1"], ["Done today", "3"]].map(([l, v], i) =>
      <div key={l} className={i === 0 ? "first" : ""}><small>{tr(l)}</small><b>{v}</b></div>)}</div>
    <div className="sc-cols">
      <div className="sc-list">{DAY.map((d, i) => <div key={d.co} className={i === 0 ? "on" : ""}><i /><div><b>{d.co}</b><span>{tr(d.why)}</span></div><em className={`hs-chip hs-${d.tag.toLowerCase()}`}>{tr(d.tag)}</em></div>)}</div>
      <div className="sc-cal"><small>{tr("Tender deadlines, next two weeks")}</small><div>{Array.from({ length: 14 }, (_, i) => <span key={i} className={i === 5 ? "due" : ""}>{(i + 29) % 31 || 31}</span>)}</div></div>
    </div>
  </div>;
}
function ScreenForecast() {
  const st: [string, number][] = [["MQL", 42], ["Discovery", 30], ["SQL", 20], ["Proposal", 12], ["Won", 7]];
  return <div className="sc-body">
    <div className="sc-h"><small>{tr("Revenue")}</small><b>{tr("Forecast")}</b></div>
    <div className="sc-tiles">{[["Won in the last 12 months", "14"], ["Open in the funnel now", "104"], ["Biggest leak, from history", "48%"], ["Reached SQL this month", "6"]].map(([l, v], i) =>
      <div key={l} className={i === 0 ? "first navy" : i === 2 ? "warn" : ""}><small>{tr(l)}</small><b>{v}</b></div>)}</div>
    <div className="sc-funnel">{st.map(([n, v], i) => <div key={n} style={{ ["--h" as any]: `${(v / 42) * 100}%` }} className={i === st.length - 1 ? "won" : ""}><small>{n}</small><b>{v}</b><span /></div>)}</div>
  </div>;
}
function ScreenCompetitors() {
  return <div className="sc-body">
    <div className="sc-h"><small>{tr("Competitors")}</small><b>{tr("Briefing")}</b></div>
    <div className="sc-verdict">{tr("Example Rival A is mentioned most at our accounts this quarter. We lead on fintech delivery, trail on public sector.")}</div>
    <div className="sc-rank">{[["Example Rival A", 86, "▲ 12"], ["The Codest", 64, "▲ 5"], ["Example Rival B", 41, "▼ 3"], ["Example Rival C", 22, "–"]].map(([n, v, d], i) =>
      <div key={n as string} className={n === "The Codest" ? "us" : ""}><span className="r">{i + 1}</span><span className="n">{n}</span><i><em style={{ width: `${v}%` }} /></i><span className="d">{d}</span></div>)}</div>
  </div>;
}

export function Showcase() {
  const [ref, on] = useOnScreen<HTMLDivElement>(0.3);
  const [i, setI] = useState(0);
  const [auto, setAuto] = useState(!still());
  useEffect(() => {
    if (!auto || !on) return;
    const t = setTimeout(() => setI((x) => (x + 1) % SCREENS.length), WAIT);
    return () => clearTimeout(t);
  }, [i, auto, on]);
  const s = SCREENS[i];
  return (
    <div className="sh" ref={ref}>
      <div className="sh-tabs" role="tablist" aria-label={tr("Screens")}>
        {SCREENS.map((x, k) => <button key={x.k} role="tab" aria-selected={k === i} className={k === i ? "on" : ""} style={{ ["--dur" as any]: `${WAIT}ms` }}
          data-run={auto && on && k === i} onClick={() => { setAuto(false); setI(k); }}>
          <b>{tr(x.t)}</b><small>{tr(x.d)}</small></button>)}
      </div>
      <div className="sh-frame" role="tabpanel" aria-label={tr("{} screen with example data", tr(s.t))}>
        <div className="sh-chrome" aria-hidden="true"><i /><i /><i /><span>revenue-intelligence · {tr(s.t).toLowerCase()}</span><em>{tr("Example data")}</em></div>
        <div className="sh-app" aria-hidden="true">
          <nav className="sh-nav"><div className="sh-logo">THE C<span>0</span>DEST</div>
            {NAV.map((n, k) => <span key={n} className={k === s.nav ? "on" : ""}><i />{tr(n)}</span>)}</nav>
          <div className="sh-main" key={s.k}>{s.k === "today" ? <ScreenToday /> : s.k === "forecast" ? <ScreenForecast /> : <ScreenCompetitors />}</div>
        </div>
      </div>
    </div>
  );
}
