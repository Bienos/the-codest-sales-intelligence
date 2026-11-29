import { useMemo, useRef, useState } from "react";
import { tr } from "../locale";
import { Predictor } from "./ForecastFlow";

/* The pipeline section of Forecast (backend: ri/forecast/outlook.py, d.outlook). Four answers first (what we should win, what is open, the
   biggest leak, what reaches the chosen stage next), then the deals flowing through the stages, the monthly trend for one stage, and where
   deals are lost. "Per 100 deals" chains the rates in use from the first stage; "Real deals" uses deals open now plus the median arrivals
   in the next 90 days. */

type O = any;
const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const pc = (v: number | null | undefined) => (v == null ? "–" : `${Math.round(v * 100)}%`);
const rng = (a: any) => (Math.round(a.p10) === Math.round(a.p90) ? `${Math.round(a.p50)}` : `${Math.round(a.p10)}–${Math.round(a.p90)}`);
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

/* ------------------------------------------------------------------ the four answers */
function Tiles({ o, stage }: { o: O; stage: number }) {
  const st = o.stages as any[];
  const won = o.won.arrivals.total;
  const open = st.reduce((t, s) => t + (s.open || 0), 0);
  const most = st.reduce((m, s) => (s.open > (m?.open ?? -1) ? s : m), null as any);
  const leakI = st.reduce((w, s, i) => (s.conv < st[w].conv ? i : w), 0);
  const leak = st[leakI], leakTrend = trendOf(leak);
  const next = leakI + 1 < st.length ? short(st[leakI + 1].name) : tr("Won");
  const arr = stage < st.length ? st[stage].arrivals : o.won.arrivals;
  const counts: number[] = o.actuals.counts[stage] || [];
  const full = counts.slice(0, -1);
  const avg = full.length ? full.reduce((a, b) => a + b, 0) / full.length : 0;
  const next30 = arr.by_window[0];
  const stageName = stage < st.length ? short(st[stage].name) : tr("Won");
  // micro charts
  const g = (v: number, r: number) => { const a = Math.PI * (1 - Math.min(1, v / Math.max(10, Math.ceil(won.p90 * 1.4))) ); return [60 + r * Math.cos(a), 62 - r * Math.sin(a)]; };
  const [ax, ay] = g(won.p10, 46), [bx, by] = g(won.p90, 46), [nx, ny] = g(won.p50, 46);
  const scaleMax = Math.max(10, Math.ceil(won.p90 * 1.4));
  const sparkVals = [...counts, next30.p50], sTop = Math.max(1, ...sparkVals), sStep = 200 / Math.max(1, sparkVals.length - 1);
  const sp = sparkVals.map((v, i) => [i * sStep, 36 - (v / sTop) * 32]);
  const colors = ["#9A9DC2", "#0D124C", "#5C619E", "#B87DFF", "#E4D3FF", "#FFB3AB"];
  let sx = 0;
  return (
    <div className="pl-tiles">
      <div className="pl-tile pl-answer">
        <span className="pl-lab">{tr("We should win in the next 90 days")}</span>
        <span className="pl-big">{Math.round(won.p50)}<small>{Math.round(won.p50) === 1 ? tr("deal") : tr("deals")}</small></span>
        <svg viewBox="0 0 120 72" width="132" height="79" role="img" aria-label={tr("Likely {} to {}, most likely {}", Math.round(won.p10), Math.round(won.p90), Math.round(won.p50))}>
          <defs><linearGradient id="plDial" x1="0" x2="1"><stop offset="0" stopColor="#B87DFF" /><stop offset="1" stopColor="#FF5C9D" /></linearGradient></defs>
          <path d="M14 62 A46 46 0 0 1 106 62" fill="none" stroke="rgba(255,255,255,.14)" strokeWidth="10" />
          {won.p90 > won.p10 && <path d={`M${ax} ${ay} A46 46 0 0 1 ${bx} ${by}`} fill="none" stroke="url(#plDial)" strokeWidth="10" />}
          <circle cx={nx} cy={ny} r="6" fill="#FFFFFF" />
          <text x="14" y="72" textAnchor="middle" className="pl-dial-t">0</text><text x="106" y="72" textAnchor="middle" className="pl-dial-t">{scaleMax}</text>
        </svg>
        <span className="pl-sub">{tr("Likely between {} and {}. 8 in 10 simulated quarters land there.", Math.round(won.p10), Math.round(won.p90))}</span>
      </div>
      <div className="pl-tile">
        <span className="pl-lab">{tr("In the funnel now")}</span>
        <span className="pl-big">{open}<small>{tr("open")}</small></span>
        <div className="pl-micro">
          {open > 0 && <svg viewBox="0 0 200 30" width="100%" height="30" role="img" aria-label={st.map((s) => `${s.name} ${s.open}`).join(", ")}>
            {st.map((s, i) => { if (!s.open) return null; const w = (s.open / open) * 200 - 2; const r = <g key={i}><rect x={sx} y="2" width={Math.max(1, w)} height="14" fill={colors[i % colors.length]} />{w > 22 && <text x={sx + 3} y="28" className="pl-mini-t">{s.open}</text>}</g>; sx += w + 2; return r; })}
          </svg>}
          {most && most.open > 0 && <span className="pl-sub">{tr("{} of them waiting in {}", most.open, short(most.name))}</span>}
        </div>
      </div>
      <div className="pl-tile pl-warn">
        <span className="pl-lab">{tr("Biggest leak")}</span>
        <span className="pl-big pl-pink">{Math.round((1 - leak.conv) * 100)}%<small>{tr("lost")}</small></span>
        <div className="pl-micro">
          <span className="pl-sub">{tr("between {} and {}", short(leak.name), next)}</span>
          {leakTrend && <span className={`pl-sub pl-${leakTrend}`}>{leakTrend === "up" ? `▲ ${tr("improving lately")}` : `▼ ${tr("worse lately")}`}</span>}
        </div>
      </div>
      <div className="pl-tile">
        <span className="pl-lab">{tr("Into {}, next 30 days", stageName)}</span>
        <span className="pl-big">{Math.round(next30.p50)}<small>{Math.round(next30.p50) === 1 ? tr("deal") : tr("deals")}</small></span>
        <div className="pl-micro">
          <svg viewBox="0 0 200 40" width="100%" height="40" role="img" aria-label={tr("Average {} a month, {} expected in the next 30 days", Math.round(avg * 10) / 10, Math.round(next30.p50))}>
            <polyline points={sp.slice(0, -1).map((p) => p.join(",")).join(" ")} fill="none" stroke="#0D124C" strokeWidth="2" />
            <polyline points={sp.slice(-2).map((p) => p.join(",")).join(" ")} fill="none" stroke="#F2096E" strokeWidth="2.5" strokeDasharray="4 3" />
            <circle cx={sp[sp.length - 1][0] - 3} cy={Math.min(36, sp[sp.length - 1][1] + 3)} r="4" fill="#F2096E" />
          </svg>
          <span className="pl-sub">{tr("vs about {} a month so far", Math.round(avg * 10) / 10)}</span>
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ the flow: a centred funnel */
function Flow({ o, mode }: { o: O; mode: "100" | "real" }) {
  const st = o.stages as any[];
  const won = o.won.arrivals.total;
  const real = mode === "real";
  const vals = useMemo(() => {
    if (real) return [...st.map((s) => (s.open || 0) + s.arrivals.total.p50), won.p50];
    const c = [100]; st.forEach((s) => c.push(c[c.length - 1] * s.conv)); return c;
  }, [real, st, won.p50]);
  const leakI = st.reduce((w, s, i) => (s.conv < st[w].conv ? i : w), 0);
  const [hover, setHover] = useState<number | null>(null);
  const [tip, setTip] = useState<{ x: number; y: number } | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const n = vals.length, NW = 26, X0 = 74, X1 = 1080, H = 210, CY = 214;
  const top = Math.max(1, ...vals), sc = H / top;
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
      <svg className={`pl-chart${hover != null ? " dim" : ""}`} viewBox="0 0 1180 400" role="group" aria-label={tr("Deals flowing through the funnel stages")}>
        <defs>
          <linearGradient id="plBar" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="#2A3079" /><stop offset=".5" stopColor="#0D124C" /><stop offset="1" stopColor="#2A3079" /></linearGradient>
          <linearGradient id="plLost" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="#FFD3CE" /><stop offset="1" stopColor="#FFB3AB" /></linearGradient>
          <linearGradient id="plBand" x1="0" x2="1"><stop offset="0" stopColor="#3B4190" stopOpacity=".92" /><stop offset="1" stopColor="#B87DFF" stopOpacity=".78" /></linearGradient>
          <linearGradient id="plWon" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="#FF8DBA" /><stop offset="1" stopColor="#F2096E" /></linearGradient>
          <filter id="plGlow" x="-40%" y="-40%" width="180%" height="180%"><feGaussianBlur stdDeviation="4" result="b" /><feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge></filter>
        </defs>
        <line x1={X0 - 20} x2={X1 + NW + 20} y1={CY} y2={CY} stroke="#EEF0F8" strokeDasharray="2 4" />
        {st.map((s, i) => {
          const h0 = vals[i] * sc, keep = h0 * s.conv, h1 = Math.max(3, vals[i + 1] * sc);
          const x0 = x(i) + NW, x1 = x(i + 1), m = (x0 + x1) / 2, k2 = Math.max(1.5, keep / 2), n2 = h1 / 2, worst = i === leakI;
          const on = hover == null || hover === i || hover === i + 1;
          return <g key={`b${i}`} className="pl-flow" opacity={on ? 1 : 0.25}>
            <path d={`M${x0} ${CY - k2} C${m} ${CY - k2} ${m} ${CY - n2} ${x1} ${CY - n2} L${x1} ${CY + n2} C${m} ${CY + n2} ${m} ${CY + k2} ${x0} ${CY + k2} Z`} fill="url(#plBand)" />
            <rect x={m - 29} y={CY - 13} width="58" height="26" rx="13" fill="#FFFFFF" stroke={worst ? "#FF584D" : "rgba(13,18,76,.25)"} strokeWidth={worst ? 2 : 1} />
            <text x={m} y={CY + 5} textAnchor="middle" className={`pl-n13${worst ? " pl-pinkf" : ""}`}>{pc(s.conv)}</text>
          </g>;
        })}
        {vals.map((v, i) => {
          const isWon = i === n - 1, s = st[i], worst = i === leakI;
          const hh = Math.max(4, v * sc), keep = isWon ? hh : hh * s.conv, lostH = (hh - keep) / 2;
          const label = isWon ? tr("Won: {} in the next 90 days", rng(won)) : tr("{}: {} open now, {} coming in 90 days, {} move on", s.name, s.open, rng(s.arrivals.total), pc(s.conv));
          const lostN = isWon ? 0 : real ? Math.round(v * (1 - s.conv)) : Math.round(v - vals[i + 1]);
          const ly = Math.max(CY + hh / 2 + 22, CY + 30);
          return <g key={`n${i}`} className="pl-node" tabIndex={0} role="button" aria-label={label}
            onMouseMove={(e) => place(e, i)} onMouseLeave={leave} onFocus={(e) => place(e, i)} onBlur={leave}>
            <rect x={x(i) - 30} y="6" width={NW + 60} height="380" fill="transparent" />
            {!isWon && <>
              <rect x={x(i)} y={CY - hh / 2} width={NW} height={lostH} rx="2" fill={worst ? "#FF584D" : "url(#plLost)"} filter={worst ? "url(#plGlow)" : undefined} />
              <rect x={x(i)} y={CY + keep / 2} width={NW} height={lostH} rx="2" fill={worst ? "#FF584D" : "url(#plLost)"} filter={worst ? "url(#plGlow)" : undefined} />
            </>}
            <rect className="pl-nb" x={x(i)} y={CY - keep / 2} width={NW} height={keep} rx="2" fill={isWon ? "url(#plWon)" : "url(#plBar)"} filter={isWon ? "url(#plGlow)" : undefined} />
            <text x={x(i) + NW / 2} y="24" textAnchor="middle" className="pl-name">{isWon ? tr("Won") : short(s.name)}</text>
            <text x={x(i) + NW / 2} y="56" textAnchor="middle" className={`pl-n28${isWon ? " pl-pinkf" : ""}`}>{Math.round(v)}</text>
            <text x={x(i) + NW / 2} y="74" textAnchor="middle" className="pl-small">{isWon ? tr("{} in 90 days", rng(won)) : real ? tr("{} open + {} coming", s.open, rng(s.arrivals.total)) : tr("{} open now", s.open)}</text>
            {!isWon && <>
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
          <b>+{rng(hs.arrivals.total)}</b> <span className="m">{tr("coming in 90 days")}</span><br />
          <b>{pc(hs.conv)}</b> <span className="m">{tr("move on")}{trendOf(hs) ? ` · ${trendOf(hs) === "up" ? tr("▲ better lately") : tr("▼ worse lately")}` : ""}</span>
          {hs.days != null && <><br /><span className="m">{tr("about {} days in this stage", Math.round(hs.days))}</span></>}
        </> : <><span className="t">{tr("Won")}</span><b>{rng(won)}</b> <span className="m">{tr("in the next 90 days, most likely {}", Math.round(won.p50))}</span></>}
      </div>}
    </div>
  );
}

/* ------------------------------------------------------------------ the monthly trend for one stage */
function Trend({ o, stage, setStage }: { o: O; stage: number; setStage: (i: number) => void }) {
  const st = o.stages as any[];
  const names = [...st.map((s) => short(s.name)), tr("Won")];
  const counts: number[] = o.actuals.counts[stage] || [];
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
    <div className="pl-chartbox">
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
        <text x={X0} y={y(avg) - 7} className="pl-avg">{tr("usual: about {} a month", Math.round(avg * 10) / 10)}</text>
        {months.map((m, i) => <text key={m} x={X0 + i * step} y="260" textAnchor="middle" className="pl-axis">{lab(m)}</text>)}
        {[tr("+30 d"), tr("+60 d"), tr("+90 d")].map((m, k) => <text key={m} x={X0 + (nA + k) * step} y="260" textAnchor="middle" className="pl-axis pl-pinkf">{m}</text>)}
      </svg>
    </div>
    {jump >= 3 && <div className="pl-flag"><b>!</b><span>{tr("The next 30 days expect about {} into {}, against about {} a month so far. Check the rates under Assumptions before planning on it.", Math.round(proj[0].p50), names[stage], Math.round(avg * 10) / 10)}</span></div>}
  </>;
}

/* ------------------------------------------------------------------ where we lose deals */
function Leaks({ o }: { o: O }) {
  const st = o.stages as any[];
  const rows = st.map((s, i) => ({ step: `${short(s.name)} → ${i + 1 < st.length ? short(st[i + 1].name) : tr("Won")}`, lost: Math.round((1 - s.conv) * 100), tr: trendOf(s) }))
    .sort((a, b) => b.lost - a.lost);
  const top = Math.max(1, ...rows.map((r) => r.lost));
  return <div className="pl-leaks">
    {rows.map((r, k) => <div key={r.step} className={`pl-leak${k === 0 ? " worst" : ""}`}>
      <span className="nm">{r.step}</span><span className="pc">{r.lost}%</span>
      <div className="track"><span style={{ width: `${(r.lost / top) * 100}%` }} /></div>
      <div className="tr">{r.tr ? <span className={`pl-${r.tr}`}>{r.tr === "up" ? tr("▲ improving lately") : tr("▼ worse lately")}</span> : <span />}{k === 0 && <small>{tr("biggest leak")}</small>}</div>
    </div>)}
  </div>;
}

export default function PipelineSection({ o }: { o: O }) {
  const [mode, setMode] = useState<"100" | "real">("100");
  const [stage, setStage] = useState<number>(o.pair?.to ?? 2);
  const [pair, setPair] = useState<[number, number]>([o.pair.from, o.pair.to]);
  return (
    <section className="pl" aria-labelledby="pl-h">
      <div className="pl-bar">
        <div><div className="eyebrow">{tr("Pipeline")}</div><h2 id="pl-h">{tr("What comes through, and where it leaks")}</h2></div>
        <div className="pl-seg" role="group" aria-label={tr("Show the flow as")}>
          <button type="button" aria-pressed={mode === "100"} onClick={() => setMode("100")}>{tr("Per 100 deals")}</button>
          <button type="button" aria-pressed={mode === "real"} onClick={() => setMode("real")}>{tr("Real deals")}</button>
        </div>
      </div>
      <Tiles o={o} stage={stage} />
      <div className="pl-panel">
        <div className="pl-phead"><div><h3>{tr("How deals move through the stages")}</h3>
          <p>{mode === "100" ? tr("Follow 100 deals from the first stage. The navy core moves on; the coral ends are lost at that step. Hover or focus a stage for its real numbers.")
            : tr("Deals passing through each stage in the next 90 days: open now plus the most likely arrivals. The coral ends are deals that stop there.")}</p></div>
          <div className="pl-keys"><span><i className="k-go" />{tr("Moving on")}</span><span><i className="k-lost" />{tr("Lost at that step")}</span><span><i className="k-won" />{tr("Won")}</span></div></div>
        <Flow o={o} mode={mode} />
      </div>
      <div className="pl-row">
        <div className="pl-panel">
          <div className="pl-phead"><div><h3>{tr("Deals reaching a stage, month by month")}</h3><p>{tr("The pink shade is where 8 in 10 simulated runs fall.")}</p></div>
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
