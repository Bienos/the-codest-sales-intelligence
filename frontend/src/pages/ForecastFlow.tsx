import { tr } from "../locale";

/* Pipeline flow and funnel predictions (backend: ri/forecast/outlook.py). Everything is from d.outlook: the stage rates and times in use,
   2,000 simulated runs of the next 90 days, and what actually entered each stage month by month. */

const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const r0 = (v: number) => (v >= 10 ? Math.round(v) : Math.round(v * 10) / 10);
const pc = (v: number | null | undefined) => (v == null ? "–" : `${Math.round(v * 100)}%`);
const range = (a: any) => (Math.round(a.p10) === Math.round(a.p90) ? `${Math.round(a.p50)}` : `${Math.round(a.p10)}–${Math.round(a.p90)}`);

type O = any;
const names = (o: O): string[] => [...o.stages.map((s: any) => s.name), tr("Won")];
const arrivals = (o: O, j: number) => (j < o.stages.length ? o.stages[j].arrivals : o.won.arrivals);

/* ------------------------------------------------------------------ flow: one row per stage, read top to bottom
   Bar: navy is the deals open in the stage now, purple the deals expected to arrive in the next 90 days (most likely value), on one
   scale for every row. Right: the share of decided deals that move on to the next stage. Click two rows to ask about that stretch. */
export function FlowStrip({ o, pair, setPair }: { o: O; pair: [number, number]; setPair: (p: [number, number]) => void }) {
  const st = o.stages as any[];
  const cols = [...st.map((s, i) => ({ i, name: s.name as string, open: s.open as number, arr: s.arrivals.total, days: s.days as number | null, s })),
    { i: st.length, name: tr("Won"), open: 0, arr: o.won.arrivals.total, days: null as number | null, s: null as any }];
  const top = Math.max(1, ...cols.map((c) => c.open + c.arr.p90));
  const inPair = (i: number) => i >= pair[0] && i <= pair[1];
  const pick = (i: number) => setPair(i <= pair[0] ? [i, Math.max(pair[1], i + 1)] : [pair[0], i]);
  const openTotal = st.reduce((t, s) => t + (s.open || 0), 0);
  const won = o.won.arrivals.total;
  return <>
    <p className="ff-sum"><b>{openTotal}</b> {tr("deals open now")} · {tr("about")} <b>{range(won)}</b> {tr("should be won in the next 90 days")}</p>
    <div className="ff-rows" role="group" aria-label={tr("Deals flowing through the funnel stages")}>
      <div className="ff-rhead" aria-hidden="true"><span>{tr("Stage")}</span><span>{tr("Open now")}</span><span /><span>{tr("Coming in 90 days")}</span><span>{tr("Move on")}</span></div>
      {cols.map((c, i) => {
        const s = c.s;
        const last = i === cols.length - 1;
        const trend = s && s.recent != null && s.measured != null && s.recent_decided >= 5 ? s.recent - s.measured : 0;
        const why = s ? (s.interval ? tr("Measured {} of {} decided deals; 8 in 10 chance the true rate is {} to {}. In use: {} (blended with the prior).", pc(s.measured), s.decided, pc(s.interval[0]), pc(s.interval[1]), pc(s.conv))
          : tr("No decided deals yet: the prior {} is in use.", pc(s.prior))) : "";
        return <button key={c.i} type="button" className={`ff-row${inPair(c.i) ? " in" : ""}${c.i === pair[0] || c.i === pair[1] ? " end" : ""}${last ? " won" : ""}`}
          aria-pressed={inPair(c.i)} onClick={() => pick(c.i)}
          aria-label={tr("{}: {} open now, {} expected in the next 90 days. Pick as the start or end of the prediction.", c.name, c.open, range(c.arr))}>
          <span className="ff-r-name"><b>{c.name}</b>{c.days != null && <small>{tr("~{} days here", Math.round(c.days))}</small>}</span>
          <span className="ff-r-open"><b>{last ? "–" : c.open}</b></span>
          <span className="ff-r-bar" aria-hidden="true" style={{ ["--now" as any]: `${last ? 0 : (c.open / top) * 100}%` }}>
            {!last && <i className="now" style={{ width: `${(c.open / top) * 100}%` }} />}
            <i className="exp" style={{ width: `${(c.arr.p50 / top) * 100}%` }} />
          </span>
          <span className="ff-r-exp"><b>+{range(c.arr)}</b></span>
          <span className="ff-r-conv" title={why}>
            {s ? <><b>{pc(s.conv)}</b>{Math.abs(trend) >= 0.05 && <i className={trend > 0 ? "up" : "down"}>{trend > 0 ? "▲" : "▼"} {tr("lately")}</i>}<small>↓ {tr("to {}", cols[i + 1].name)}</small></> : <small>{tr("The goal")}</small>}
          </span>
        </button>;
      })}
    </div>
    <p className="ff-legend"><span><i className="go" />{tr("Deals open in the stage now")}</span><span><i className="exp" />{tr("Deals expected to arrive in the next 90 days (most likely)")}</span>
      <span>{tr("Click two rows to ask about that stretch. The range after + is where 8 in 10 simulated runs fall.")}</span></p>
  </>;
}

/* ------------------------------------------------------------------ the predictor: from one stage to another */
export function Predictor({ o, pair, setPair }: { o: O; pair: [number, number]; setPair: (p: [number, number]) => void }) {
  const nm = names(o);
  const [a, b] = pair;
  const r = o.reach[a]?.[b];
  const from = o.stages[a];
  if (!r || !from) return null;
  const inTen = r.p * 10;
  const fromOpen = from.open * r.p;
  const arr = arrivals(o, b);
  const lo = (o.stages[a].interval && a + 1 === b) ? o.stages[a].interval : null;
  return (
    <div className="ff-pred">
      <p className="ff-q">{tr("Of the deals that reach a stage, how many go on to a later one?")}</p>
      <div className="ff-pick">
        <label><span className="ct-lab">{tr("From")}</span><select value={a} onChange={(e) => { const x = +e.target.value; setPair([x, Math.max(b, x + 1)]); }}>
          {o.stages.map((s: any, i: number) => <option key={s.id} value={i}>{s.name}</option>)}</select></label>
        <span className="ff-to">→</span>
        <label><span className="ct-lab">{tr("To")}</span><select value={b} onChange={(e) => setPair([a, +e.target.value])}>
          {nm.map((n, i) => (i > a ? <option key={i} value={i}>{n}</option> : null))}</select></label>
      </div>
      <div className="ff-big">
        <div className="ff-ten" role="img" aria-label={tr("{} in 10", r0(inTen))}>
          {Array.from({ length: 10 }, (_, i) => <i key={i}><b style={{ width: `${Math.max(0, Math.min(1, inTen - i)) * 100}%` }} /></i>)}
        </div>
        <p className="ff-say"><b>{r0(inTen)} {tr("in 10")}</b> {tr("deals that reach {} go on to reach {}, usually within about {} days.", nm[a], nm[b], Math.round(r.days))}
          {lo && <span className="muted"> {tr("Measured rate {}; 8 in 10 chance the true rate is {} to {}.", pc(o.stages[a].measured), pc(lo[0]), pc(lo[1]))}</span>}</p>
      </div>
      <div className="ff-facts">
        <div><span className="ct-lab">{tr("From today's deals")}</span><b>{r0(fromOpen)}</b><small>{tr("of the {} open in {} should reach {}", from.open, nm[a], nm[b])}</small></div>
        <div><span className="ct-lab">{tr("Arriving in {}", nm[b])}</span><b>{range(arr.total)}</b><small>{tr("in the next 90 days, most likely {}", Math.round(arr.total.p50))}</small></div>
      </div>
      <div className="ff-wins" aria-label={tr("Arrivals by 30-day window")}>
        {arr.by_window.map((w: any, i: number) => {
          const top = Math.max(1, ...arr.by_window.map((x: any) => x.p90));
          return <div key={i} className="ff-win"><span className="ct-lab">{i === 0 ? tr("Next 30 days") : tr("Days {}–{}", i * 30 + 1, (i + 1) * 30)}</span>
            <span className="ff-wbar"><i className="rng" style={{ left: `${(w.p10 / top) * 100}%`, width: `${Math.max(1, ((w.p90 - w.p10) / top) * 100)}%` }} /><i className="mid" style={{ left: `${(w.p50 / top) * 100}%` }} /></span>
            <b>{range(w)}</b></div>;
        })}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ months: what entered a stage, and what the model expects next */
export function ArrivalsChart({ o, stage, setStage }: { o: O; stage: number; setStage: (i: number) => void }) {
  const nm = names(o);
  const act = o.actuals;
  const counts: number[] = act.counts[stage] || [];
  const proj = arrivals(o, stage).by_window as any[];
  const n = counts.length, slots = n + proj.length;
  const raw = Math.max(1, ...counts, ...proj.map((p) => p.p90));
  const stepOf = (v: number) => { const e = Math.pow(10, Math.floor(Math.log10(v))); const f = v / e; return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * e; };
  const step = Math.max(1, stepOf(raw / 4)), top = Math.ceil(raw / step) * step;        // axis ends on a round number
  const ticks: number[] = []; for (let v = step; v <= top + 1e-9; v += step) ticks.push(v);
  const H = 190, W = 100 / slots;
  const label = (iso: string) => { const [y, m] = iso.split("-").map(Number); return `${tr(MON[m - 1])}${m === 1 ? ` ${String(y).slice(2)}` : ""}`; };
  const avg = counts.length > 1 ? counts.slice(0, -1).reduce((s, x) => s + x, 0) / (counts.length - 1) : 0;
  return (
    <div className="ff-months">
      <div className="ff-mhead">
        <div className="ff-tabs" role="tablist" aria-label={tr("Stage")}>
          {nm.map((x, i) => <button key={i} type="button" role="tab" aria-selected={i === stage} className={i === stage ? "on" : ""} onClick={() => setStage(i)}>{x}</button>)}
        </div>
        <span className="small muted">{tr("Average {} a month over the last 11 full months", r0(avg))}</span>
      </div>
      <div className="ff-chart" style={{ height: H + 34 }}>
        {ticks.map((v) => <span key={v} className="ff-grid" style={{ bottom: 24 + (v / top) * H }}><em>{v}</em></span>)}
        {avg > 0 && <span className="ff-avg" style={{ bottom: 24 + (avg / top) * H }}><em>{tr("average {}", r0(avg))}</em></span>}
        {counts.map((c, i) => {
          const cur = i === n - 1;
          return <div key={i} className={`ff-col${cur ? " cur" : ""}`} style={{ left: `${i * W}%`, width: `${W}%` }} title={cur ? tr("{} so far this month", c) : String(c)}>
            <i style={{ height: (c / top) * H }}><b>{c}</b></i><span>{label(act.months[i])}</span></div>;
        })}
        {proj.map((p, k) => (
          <div key={`p${k}`} className="ff-col proj" style={{ left: `${(n + k) * W}%`, width: `${W}%` }} title={tr("Expected {} (8 in 10 runs: {} to {})", Math.round(p.p50), Math.round(p.p10), Math.round(p.p90))}>
            <i style={{ height: (p.p50 / top) * H }}><b style={{ top: -17 - ((p.p90 - p.p50) / top) * H }}>{Math.round(p.p50)}</b></i>
            <s style={{ bottom: 24 + (p.p10 / top) * H, height: Math.max(2, ((p.p90 - p.p10) / top) * H) }} />
            <span>{k === 0 ? tr("+30 d") : k === 1 ? tr("+60 d") : tr("+90 d")}</span></div>
        ))}
        <span className="ff-now-line" style={{ left: `${n * W}%` }}><em>{tr("today")}</em></span>
      </div>
      <div className="ff-mkeys"><span><i className="a" />{tr("Entered {} (first time)", nm[stage])}</span><span><i className="c" />{tr("This month so far")}</span><span><i className="p" />{tr("Expected per 30 days, with the range 8 in 10 runs fall in")}</span><span><i className="v" />{tr("Average of the last full months")}</span></div>
      <p className="xs muted">{tr("If the bars to the right of today keep landing well above or below the recent months, the rates or the new-deal inputs under Assumptions need a look.")}</p>
    </div>
  );
}
