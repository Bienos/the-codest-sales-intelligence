import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { plural, tr } from "../locale";
import { amount, money } from "./revenueFormat";
import { Predictor } from "./ForecastFlow";

/* The pipeline section of Forecast (backend: ri/forecast/outlook.py, d.outlook). Four answers first (what we should win, what is open, the
   biggest leak, what reaches the chosen stage next), then the deals flowing through the stages, the monthly trend for one stage, and where
   deals are lost. "Per 100 deals" chains the rates in use from the first stage; "Real deals" uses deals open now plus the median arrivals
   in the next 90 days. */

type O = any;
const dealsWord = (n: number) => plural(n, ["deal", "deals"], ["szansa", "szanse", "szans"]);
const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const pc = (v: number | null | undefined) => (v == null ? "–" : `${Math.round(v * 100)}%`);
const short = (name: string) => name.split(/\s*\/\s*/)[0];
const trendOf = (s: any): "up" | "down" | null => {
  if (!s || s.recent == null || s.measured == null || (s.recent_decided ?? 0) < 5) return null;
  const d = s.recent - s.measured;
  return d >= 0.05 ? "up" : d <= -0.05 ? "down" : null;
};
const smooth = (pts: number[][], floor: number) => {
  let d = `M${pts[0][0]} ${pts[0][1]}`;
  for (let i = 0; i < pts.length - 1; i++) {
    const p0 = pts[i - 1] || pts[i], p1 = pts[i], p2 = pts[i + 1], p3 = pts[i + 2] || p2;
    d += ` C${p1[0] + (p2[0] - p0[0]) / 6} ${Math.min(floor, p1[1] + (p2[1] - p0[1]) / 6)} ${p2[0] - (p3[0] - p1[0]) / 6} ${Math.min(floor, p2[1] - (p3[1] - p1[1]) / 6)} ${p2[0]} ${p2[1]}`;
  }
  return d;
};
/** A round axis: a step of 1, 2, 5, 10, 20, 50… that gives three to five ticks, and a top that is a whole number of steps. */
const niceAxis = (v: number) => { const raw = Math.max(1, v) / 4, e = Math.pow(10, Math.floor(Math.log10(raw))), f = raw / e;
  const step = Math.max(1, (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * e); const top = Math.max(step * 2, Math.ceil(v / step) * step);
  const ticks: number[] = []; for (let t = 0; t <= top + 1e-9; t += step) ticks.push(t); return { top, ticks }; };

/* ------------------------------------------------------------------ the four facts (no forecast here: that lives in the monthly chart) */
/** A stage's measured share that moves on, from decided deals in Pipedrive history; null when too few deals were decided to say. */
const measuredOf = (s: any) => (s && s.measured != null && (s.decided ?? 0) >= 3 ? s.measured : null);

function Spark({ vals, label }: { vals: number[]; label: string }) {
  if (vals.length < 2) return null;
  const top = Math.max(1, ...vals), step = 200 / (vals.length - 1);
  const pts = vals.map((v, i) => [i * step, 34 - (v / top) * 30]);
  const last = pts[pts.length - 1];
  return <svg viewBox="0 0 200 40" width="100%" height="40" role="img" aria-label={label}>
    <polyline points={pts.map((p) => p.join(",")).join(" ")} fill="none" stroke="#0D124C" strokeWidth="2" />
    <circle cx={last[0] - 3} cy={Math.min(36, last[1])} r="4" fill="#F2096E" />
  </svg>;
}

function Tiles({ o, stage, won, year }: { o: O; stage: number; won: { n: number; value: number }; year: number }) {
  const st = o.stages as any[];
  const open = st.reduce((t, s) => t + (s.open || 0), 0);
  const most = st.reduce((m, s) => (s.open > (m?.open ?? -1) ? s : m), null as any);
  const wonMonthly: number[] = o.actuals.counts[st.length] || [];
  const won12 = wonMonthly.reduce((a, b) => a + b, 0);
  // biggest leak from history; if no stage has enough decided deals, say so instead of guessing
  const measured = st.map((s, i) => ({ i, m: measuredOf(s), s })).filter((x) => x.m != null);
  const leak = measured.length ? measured.reduce((w, x) => (x.m! < w.m! ? x : w)) : null;
  const next = leak ? (leak.i + 1 < st.length ? short(st[leak.i + 1].name) : tr("Won")) : "";
  const leakTrend = leak ? trendOf(leak.s) : null;
  const counts: number[] = o.actuals.counts[stage] || [];
  const thisMonth = counts[counts.length - 1] ?? 0, lastMonth = counts[counts.length - 2] ?? 0;
  const full = counts.slice(0, -1), avg = full.length ? full.reduce((a, b) => a + b, 0) / full.length : 0;
  const stageName = stage < st.length ? short(st[stage].name) : tr("Won");
  const colors = ["#9A9DC2", "#0D124C", "#5C619E", "#B87DFF", "#E4D3FF", "#FFB3AB"];
  let sx = 0;
  return (
    <div className="pl-tiles">
      <div className="pl-tile pl-answer">
        <span className="pl-lab">{tr("Won in the last 12 months")}</span>
        <span className="pl-big">{won12}<small>{dealsWord(won12)}</small></span>
        <div className="pl-ans-spark">{wonMonthly.length > 1 && <svg viewBox="0 0 200 34" width="100%" height="34" role="img" aria-label={tr("Wins by month: {}", wonMonthly.join(", "))}>
          {wonMonthly.map((v, i) => { const t = Math.max(1, ...wonMonthly), w = 200 / wonMonthly.length; const h = Math.max(2, (v / t) * 30);
            return <rect key={i} x={i * w + 1} y={32 - h} width={w - 3} height={h} fill={i === wonMonthly.length - 1 ? "#FF5C9D" : "rgba(255,255,255,.55)"} />; })}
        </svg>}</div>
        <span className="pl-sub">{won.n > 0 ? tr("{} won in {} so far, {} in value", won.n, year, money(won.value)) : tr("Closed won in Pipedrive, month by month")}</span>
      </div>
      <div className="pl-tile">
        <span className="pl-lab">{tr("Open in the funnel now")}</span>
        <span className="pl-big">{open}<small>{dealsWord(open)}</small></span>
        <div className="pl-micro">
          {open > 0 && <svg viewBox="0 0 200 30" width="100%" height="30" role="img" aria-label={st.map((s) => `${s.name} ${s.open}`).join(", ")}>
            {st.map((s, i) => { if (!s.open) return null; const w = (s.open / open) * 200 - 2; const r = <g key={i}><rect x={sx} y="2" width={Math.max(1, w)} height="14" fill={colors[i % colors.length]} />{w > 22 && <text x={sx + 3} y="28" className="pl-mini-t">{s.open}</text>}</g>; sx += w + 2; return r; })}
          </svg>}
          {most && most.open > 0 && <span className="pl-sub">{tr("{} of them in {}", most.open, short(most.name))}</span>}
        </div>
      </div>
      <div className={`pl-tile${leak ? " pl-warn" : ""}`}>
        <span className="pl-lab">{tr("Biggest leak, from history")}</span>
        {leak ? <>
          <span className="pl-big pl-pink">{Math.round((1 - leak.m!) * 100)}%<small>{tr("lost")}</small></span>
          <div className="pl-micro">
            <span className="pl-sub">{tr("between {} and {}, {} decided deals", short(leak.s.name), next, leak.s.decided)}</span>
            {leakTrend && <span className={`pl-sub pl-${leakTrend}`}>{leakTrend === "up" ? `▲ ${tr("improving lately")}` : `▼ ${tr("worse lately")}`}</span>}
          </div>
        </> : <span className="pl-sub">{tr("Not enough decided deals yet to measure a step. Each step needs at least 3.")}</span>}
      </div>
      <div className="pl-tile">
        <span className="pl-lab">{tr("Reached {} this month", stageName)}</span>
        <span className="pl-big">{thisMonth}<small>{dealsWord(thisMonth)}</small></span>
        <div className="pl-micro">
          <Spark vals={counts} label={tr("Deals reaching {} by month: {}", stageName, counts.join(", "))} />
          <span className="pl-sub">{tr("Last month {} · usually {} a month", lastMonth, amount(avg))}</span>
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ the flow: a centred funnel */
function Flow({ o, mode }: { o: O; mode: "100" | "now" }) {
  const st = o.stages as any[];
  const wonNow = { n: ((o.actuals.counts[st.length] || []) as number[]).reduce((a, b) => a + b, 0) };
  const real = mode === "now";
  const vals = useMemo(() => {
    if (real) return [...st.map((s) => s.open || 0), wonNow.n];
    const c = [100]; st.forEach((s) => c.push(c[c.length - 1] * s.conv)); return c;
  }, [real, st, wonNow.n]);
  const rateOf = (s: any) => (real ? measuredOf(s) : s.conv);
  const leakI = st.reduce((w, s, i) => (rateOf(s) != null && (w < 0 || rateOf(s)! < rateOf(st[w])!) ? i : w), -1);
  const [hover, setHover] = useState<number | null>(null);
  const [tip, setTip] = useState<{ x: number; y: number } | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const n = vals.length, NW = 26, X0 = 74, X1 = 1080, H = 210, CY = 214;
  // "Deals now": open counts set the scale; wins over 12 months are a different kind of number, so they sit beside the funnel
  const top = Math.max(1, ...(real ? vals.slice(0, -1) : vals)), sc = H / top;
  const x = (i: number) => X0 + (i * (X1 - X0)) / (n - 1);
  const place = (e: React.MouseEvent | React.FocusEvent, i: number) => {
    const r = box.current?.getBoundingClientRect();
    if (!r) return;
    const p = "clientX" in e ? [e.clientX - r.left, e.clientY - r.top] : [(x(i) / 1180) * r.width, 60];
    setHover(i); setTip({ x: Math.min(r.width - 200, Math.max(0, p[0] + 14)), y: Math.max(0, p[1] - 10) });
  };
  const leave = () => { setHover(null); setTip(null); };
  const hs = hover != null && hover < st.length ? st[hover] : null;
  return (
    <div className="pl-chartbox" ref={box}>
      <svg className={`pl-chart pl-flowsvg${hover != null ? " dim" : ""}`} viewBox={`0 0 1180 ${real ? 340 : 400}`} role="group" aria-label={tr("Deals flowing through the funnel stages")}>
        <defs>
          <linearGradient id="plBar" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="#2A3079" /><stop offset=".5" stopColor="#0D124C" /><stop offset="1" stopColor="#2A3079" /></linearGradient>
          <linearGradient id="plLost" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="#FFD3CE" /><stop offset="1" stopColor="#FFB3AB" /></linearGradient>
          <linearGradient id="plBand" x1="0" x2="1"><stop offset="0" stopColor="#3B4190" stopOpacity=".92" /><stop offset="1" stopColor="#B87DFF" stopOpacity=".78" /></linearGradient>
          <linearGradient id="plWon" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="#FF8DBA" /><stop offset="1" stopColor="#F2096E" /></linearGradient>
          <filter id="plGlow" x="-40%" y="-40%" width="180%" height="180%"><feGaussianBlur stdDeviation="4" result="b" /><feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge></filter>
        </defs>
        <line x1={X0 - 20} x2={X1 + NW + 20} y1={CY} y2={CY} stroke="#EEF0F8" strokeDasharray="2 4" />
        {st.map((s, i) => {
          const rate = real ? measuredOf(s) : s.conv;
          const h0 = Math.max(4, vals[i] * sc), keep = real ? h0 : h0 * s.conv, h1 = Math.max(3, vals[i + 1] * sc);
          const x0 = x(i) + NW, x1 = x(i + 1), m = (x0 + x1) / 2, k2 = Math.max(1.5, keep / 2), n2 = h1 / 2, worst = i === leakI;
          const on = hover == null || hover === i || hover === i + 1;
          if (real && i === st.length - 1) return <g key={`b${i}`} opacity={on ? 1 : 0.25}>
            <line x1={x0 + 6} x2={x1 - 6} y1={CY} y2={CY} stroke="#B87DFF" strokeWidth="2" strokeDasharray="4 5" />
            <rect x={m - 29} y={CY - 13} width="58" height="26" rx="13" fill="#FFFFFF" stroke={worst ? "#FF584D" : "rgba(13,18,76,.25)"} strokeWidth={worst ? 2 : 1} />
            <text x={m} y={CY + 5} textAnchor="middle" className={`pl-n13${worst ? " pl-pinkf" : ""}`}>{rate == null ? "–" : pc(rate)}</text>
          </g>;
          return <g key={`b${i}`} className="pl-flow" opacity={on ? 1 : 0.25}>
            <path d={`M${x0} ${CY - k2} C${m} ${CY - k2} ${m} ${CY - n2} ${x1} ${CY - n2} L${x1} ${CY + n2} C${m} ${CY + n2} ${m} ${CY + k2} ${x0} ${CY + k2} Z`} fill="url(#plBand)" />
            <rect x={m - 29} y={CY - 13} width="58" height="26" rx="13" fill="#FFFFFF" stroke={worst ? "#FF584D" : "rgba(13,18,76,.25)"} strokeWidth={worst ? 2 : 1} />
            <text x={m} y={CY + 5} textAnchor="middle" className={`pl-n13${worst ? " pl-pinkf" : ""}`}>{rate == null ? "–" : pc(rate)}</text>
          </g>;
        })}
        {vals.map((v, i) => {
          const isWon = i === n - 1, s = st[i], worst = i === leakI;
          const hh = real && isWon ? 40 : Math.max(4, v * sc), keep = isWon || real ? hh : hh * s.conv, lostH = (hh - keep) / 2;
          const label = isWon ? (real ? tr("Won in the last 12 months: {}", wonNow.n) : tr("Won: {} of 100", Math.round(v))) : tr("{}: {} open now, {} move on historically", s.name, s.open, measuredOf(s) == null ? tr("not yet measured") : pc(measuredOf(s)));
          const lostN = isWon || real ? 0 : Math.round(v - vals[i + 1]);
          const ly = Math.max(CY + hh / 2 + 22, CY + 30);
          return <g key={`n${i}`} className="pl-node" tabIndex={0} role="button" aria-label={label}
            onMouseMove={(e) => place(e, i)} onMouseLeave={leave} onFocus={(e) => place(e, i)} onBlur={leave}>
            <rect x={x(i) - 30} y="6" width={NW + 60} height="380" fill="transparent" />
            {!isWon && !real && <>
              <rect x={x(i)} y={CY - hh / 2} width={NW} height={lostH} rx="2" fill={worst ? "#FF584D" : "url(#plLost)"} filter={worst ? "url(#plGlow)" : undefined} />
              <rect x={x(i)} y={CY + keep / 2} width={NW} height={lostH} rx="2" fill={worst ? "#FF584D" : "url(#plLost)"} filter={worst ? "url(#plGlow)" : undefined} />
            </>}
            <rect className="pl-nb" x={x(i)} y={CY - keep / 2} width={NW} height={keep} rx="2" fill={isWon ? "url(#plWon)" : "url(#plBar)"} filter={isWon ? "url(#plGlow)" : undefined} />
            <text x={x(i) + NW / 2} y="24" textAnchor="middle" className="pl-name">{isWon ? tr("Won") : short(s.name)}</text>
            <text x={x(i) + NW / 2} y="56" textAnchor="middle" className={`pl-n28${isWon ? " pl-pinkf" : ""}`}>{Math.round(v)}</text>
            <text x={x(i) + NW / 2} y="74" textAnchor="middle" className="pl-small">{isWon ? (real ? tr("last 12 months") : tr("of 100")) : real ? (s.open === 1 ? tr("deal open") : tr("deals open")) : tr("{} open now", s.open)}</text>
            {!isWon && !real && <>
              <text x={x(i) + NW / 2} y={ly} textAnchor="middle" className={`pl-n15 ${worst ? "pl-pinkf" : "pl-lostf"}`}>−{lostN}</text>
              <text x={x(i) + NW / 2} y={ly + 16} textAnchor="middle" className={`pl-small${worst ? " pl-pinkf pl-bold" : ""}`}>{worst ? tr("biggest leak") : tr("lost")}</text>
            </>}
          </g>;
        })}
      </svg>
      {tip && hover != null && <div className="pl-tip" style={{ left: tip.x, top: tip.y }} role="status">
        {hs ? <>
          <span className="t">{hs.name}</span>
          <b>{hs.open}</b> <span className="m">{tr("open now")}</span><br />
          {measuredOf(hs) != null ? <><b>{pc(measuredOf(hs))}</b> <span className="m">{tr("moved on, of {} decided deals", hs.decided)}{trendOf(hs) ? ` · ${trendOf(hs) === "up" ? tr("▲ better lately") : tr("▼ worse lately")}` : ""}</span></>
            : <span className="m">{tr("Too few decided deals to measure this step yet")}</span>}
          {hs.days != null && <><br /><span className="m">{tr("about {} days in this stage", Math.round(hs.days))}</span></>}
        </> : <><span className="t">{tr("Won")}</span><b>{wonNow.n}</b> <span className="m">{tr("won in the last 12 months")}</span></>}
      </div>}
    </div>
  );
}

/* ------------------------------------------------------------------ the same flow on a phone: a funnel read top to bottom */
/** The wide funnel cannot be read at phone width, so a phone gets the stages as rows: each stage's deals as a centred bar (the rows
 *  narrow like a funnel), and between two stages the share that moves on, with the biggest leak marked. */
function FlowList({ o, mode }: { o: O; mode: "100" | "now" }) {
  const st = o.stages as any[];
  const real = mode === "now";
  const won12 = ((o.actuals.counts[st.length] || []) as number[]).reduce((a, b) => a + b, 0);
  const vals = real ? [...st.map((s) => s.open || 0), won12] : st.reduce((c: number[], s) => [...c, c[c.length - 1] * s.conv], [100]);
  const rateOf = (s: any) => (real ? measuredOf(s) : s.conv);
  const leakI = st.reduce((w, s, i) => (rateOf(s) != null && (w < 0 || rateOf(s)! < rateOf(st[w])!) ? i : w), -1);
  const top = Math.max(1, ...(real ? vals.slice(0, -1) : vals));
  return (
    <ol className="pl-flist" aria-label={tr("Deals flowing through the funnel stages")}>
      {vals.map((v, i) => {
        const isWon = i === vals.length - 1, s = st[i];
        const w = Math.max(6, Math.min(100, (v / top) * 100));
        const rate = !isWon ? rateOf(s) : null, worst = i === leakI;
        const lost = !isWon && !real ? Math.round(v - vals[i + 1]) : 0;
        return <li key={i} className={isWon ? "is-won" : undefined}>
          <div className="pl-fstage">
            <span className="nm">{isWon ? tr("Won") : short(s.name)}</span>
            <b>{amount(Math.round(v))}</b>
            <small>{isWon ? (real ? tr("last 12 months") : tr("of 100")) : real ? (s.open === 1 ? tr("deal open") : tr("deals open")) : tr("{} open now", s.open)}</small>
          </div>
          <div className="pl-fbar" aria-hidden="true"><i style={{ width: `${w}%` }} /></div>
          {!isWon && <div className={`pl-fstep${worst ? " worst" : ""}`}>
            <span className="pill">{rate == null ? "–" : pc(rate)}</span>
            <span>{rate == null ? tr("Too few decided deals to measure this step yet") : real ? tr("moved on, of {} decided deals", s.decided) : tr("move on")}
              {lost > 0 && <> · <span className="lost">−{lost} {tr("lost")}</span></>}{worst && <> · <b>{tr("biggest leak")}</b></>}</span>
          </div>}
        </li>;
      })}
    </ol>
  );
}

/* ------------------------------------------------------------------ the monthly trend for one stage */
function Trend({ o, stage, setStage }: { o: O; stage: number; setStage: (i: number) => void }) {
  const st = o.stages as any[];
  const names = [...st.map((s) => short(s.name)), tr("Won")];
  const counts: number[] = o.actuals.counts[stage] || [];
  // on a narrow screen the chart scrolls sideways: start at the right end, where the latest months and the forecast are
  const scroller = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => { const el = scroller.current; if (el && el.scrollWidth > el.clientWidth) el.scrollLeft = el.scrollWidth; }, [stage]);
  const months: string[] = o.actuals.months || [];
  const proj = (stage < st.length ? st[stage].arrivals : o.won.arrivals).by_window as any[];
  const nA = counts.length, nS = nA + proj.length;
  const { top: MAX, ticks } = niceAxis(Math.max(1, ...counts, ...proj.map((p) => p.p90)));
  const X0 = 40, X1 = 736, step = (X1 - X0) / Math.max(1, nS - 1), YB = 236, YT = 18;
  const y = (v: number) => YB - (v / MAX) * (YB - YT);
  const full = counts.slice(0, -1), avg = full.length ? full.reduce((a, b) => a + b, 0) / full.length : 0;
  const P = counts.map((v, i) => [X0 + i * step, y(v)]);
  const last = P[nA - 1] || [X0, YB];
  const F = [last, ...proj.map((p, k) => [X0 + (nA + k) * step, y(p.p50)])];
  const band = [last, ...proj.map((p, k) => [X0 + (nA + k) * step, y(p.p90)]), ...proj.map((p, k) => [X0 + (nA + k) * step, y(p.p10)]).reverse()];
  const tx = last[0] + step / 2;
  const lab = (iso: string) => { const [yy, m] = iso.split("-").map(Number); return `${tr(MON[m - 1])}${m === 1 ? ` ${String(yy).slice(2)}` : ""}`; };
  const jump = proj[0] && avg > 0 ? proj[0].p50 / avg : 0;
  return <>
    <div className="pl-stages" role="tablist" aria-label={tr("Stage")}>
      {names.map((x, i) => <button key={i} type="button" role="tab" aria-selected={i === stage} onClick={() => setStage(i)}>{x}</button>)}
    </div>
    <div className="pl-chartbox pl-trendbox" ref={scroller}>
      <svg className="pl-chart pl-trend" viewBox="0 0 760 280" role="img" aria-label={tr("Deals entering {} by month, and the forecast for the next three 30-day windows", names[stage])}>
        <defs>
          <linearGradient id="plArea" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="#5C619E" stopOpacity=".28" /><stop offset="1" stopColor="#5C619E" stopOpacity="0" /></linearGradient>
          <linearGradient id="plFan" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="#F2096E" stopOpacity=".3" /><stop offset="1" stopColor="#F2096E" stopOpacity=".05" /></linearGradient>
        </defs>
        <rect x={tx} y="8" width={X1 + 16 - tx} height={YB - 8} fill="#FFF5F9" />
        {ticks.map((v) => <g key={v}><line x1={X0 - 6} x2={X1 + 16} y1={y(v)} y2={y(v)} stroke="#EEF0F8" /><text x={X0 - 14} y={y(v) + 4} textAnchor="end" className="pl-axis">{v}</text></g>)}
        <line x1={X0 - 6} x2={X1 + 16} y1={y(avg)} y2={y(avg)} stroke="#B87DFF" strokeWidth="1.5" strokeDasharray="5 4" />
        {P.length > 1 && <>
          <path d={`${smooth(P, YB)} L${last[0]} ${YB} L${P[0][0]} ${YB} Z`} fill="url(#plArea)" />
          <path d={smooth(P, YB)} fill="none" stroke="#0D124C" strokeWidth="2.5" />
        </>}
        <polygon points={band.map((p) => p.join(",")).join(" ")} fill="url(#plFan)" />
        <path d={smooth(F, YB)} fill="none" stroke="#F2096E" strokeWidth="3" strokeDasharray="6 5" />
        {P.map(([px, py], i) => <g key={i}><circle cx={px} cy={py} r="4" fill="#FFFFFF" stroke="#0D124C" strokeWidth="2.5" />{counts[i] > 0 && <text x={px} y={py - 10} textAnchor="middle" className="pl-n11">{counts[i]}</text>}</g>)}
        {F.slice(1).map(([px, py], k) => <g key={k}><circle cx={px} cy={py} r="5" fill="#FFFFFF" stroke="#F2096E" strokeWidth="3" /><text x={px} y={py - 10} textAnchor="middle" className="pl-n12 pl-pinkf">{Math.round(proj[k].p50)}</text></g>)}
        <text x={tx + 8} y="24" className="pl-tag">{tr("FORECAST")}</text>
        <text x={X0} y={y(avg) - 7} className="pl-avg">{tr("usual: about {} a month", amount(avg))}</text>
        {months.map((m, i) => <text key={m} x={X0 + i * step} y="260" textAnchor="middle" className="pl-axis">{lab(m)}</text>)}
        {[tr("+30 d"), tr("+60 d"), tr("+90 d")].map((m, k) => <text key={m} x={X0 + (nA + k) * step} y="260" textAnchor="middle" className="pl-axis pl-pinkf">{m}</text>)}
      </svg>
    </div>
    {jump >= 3 && <div className="pl-flag"><b>!</b><span>{tr("The next 30 days expect about {} into {}, against about {} a month so far. Check the rates under Assumptions before planning on it.", Math.round(proj[0].p50), names[stage], amount(avg))}</span></div>}
  </>;
}

/* ------------------------------------------------------------------ where we lose deals */
function Leaks({ o }: { o: O }) {
  const st = o.stages as any[];
  const rows = st.map((s, i) => ({ step: `${short(s.name)} → ${i + 1 < st.length ? short(st[i + 1].name) : tr("Won")}`, m: measuredOf(s), n: s.decided ?? 0, tr: trendOf(s) }))
    .filter((r) => r.m != null).map((r) => ({ ...r, lost: Math.round((1 - r.m!) * 100) }))
    .sort((a, b) => b.lost - a.lost);
  if (!rows.length) return <p className="pl-sub">{tr("Not enough decided deals yet to measure the steps.")}</p>;
  const top = Math.max(1, ...rows.map((r) => r.lost));
  return <div className="pl-leaks">
    {rows.map((r, k) => <div key={r.step} className={`pl-leak${k === 0 ? " worst" : ""}`}>
      <span className="nm">{r.step}</span><span className="pc">{r.lost}%<small> {tr("of {}", r.n)}</small></span>
      <div className="track"><span style={{ width: `${(r.lost / top) * 100}%` }} /></div>
      <div className="tr">{r.tr ? <span className={`pl-${r.tr}`}>{r.tr === "up" ? tr("▲ improving lately") : tr("▼ worse lately")}</span> : <span />}{k === 0 && <small>{tr("biggest leak")}</small>}</div>
    </div>)}
  </div>;
}

export default function PipelineSection({ o, won, year }: { o: O; won: { n: number; value: number }; year: number }) {
  const [mode, setMode] = useState<"100" | "now">("now");
  const [stage, setStage] = useState<number>(o.pair?.to ?? 2);
  const [pair, setPair] = useState<[number, number]>([o.pair.from, o.pair.to]);
  return (
    <section className="pl" aria-labelledby="pl-h">
      <div className="pl-bar">
        <div><div className="eyebrow">{tr("Pipeline")}</div><h2 id="pl-h">{tr("What comes through, and where it leaks")}</h2></div>
        <div className="pl-seg" role="group" aria-label={tr("Show the flow as")}>
          <button type="button" aria-pressed={mode === "now"} onClick={() => setMode("now")}>{tr("Deals now")}</button>
          <button type="button" aria-pressed={mode === "100"} onClick={() => setMode("100")}>{tr("Per 100 deals")}</button>
        </div>
      </div>
      <Tiles o={o} stage={stage} won={won} year={year} />
      <div className="pl-panel">
        <div className="pl-phead"><div><h3>{tr("How deals move through the stages")}</h3>
          <p>{mode === "100" ? tr("Follow 100 deals from the first stage at the rates the model uses. The navy core moves on; the coral ends are lost at that step.")
            : tr("Deals open in each stage in Pipedrive right now. On the bands: the share that moved on, measured from decided deals.")}</p></div>
          <div className="pl-keys"><span><i className="k-go" />{mode === "now" ? tr("Open now") : tr("Moving on")}</span>{mode === "100" && <span><i className="k-lost" />{tr("Lost at that step")}</span>}<span><i className="k-won" />{tr("Won")}</span></div></div>
        <Flow o={o} mode={mode} />
        <FlowList o={o} mode={mode} />
      </div>
      <div className="pl-row">
        <div className="pl-panel">
          <div className="pl-phead"><div><h3>{tr("Deals reaching a stage, month by month")}</h3><p>{tr("Navy: what happened. Pink, to the right of today: the forecast, with the range 8 in 10 simulated runs fall in.")}</p></div>
            <div className="pl-keys"><span><i className="k-act" />{tr("Entered")}</span><span><i className="k-won" />{tr("Forecast")}</span><span><i className="k-avg" />{tr("Usual month")}</span></div></div>
          <Trend o={o} stage={stage} setStage={setStage} />
        </div>
        <div className="pl-panel">
          <div className="pl-phead"><div><h3>{tr("Where we lose deals")}</h3><p>{tr("Share of decided deals that stop at each step.")}</p></div></div>
          <Leaks o={o} />
          <details className="pl-ask">
            <summary>{tr("Ask the funnel: from one stage to another")}</summary>
            <Predictor o={o} pair={pair} setPair={setPair} />
          </details>
        </div>
      </div>
    </section>
  );
}
