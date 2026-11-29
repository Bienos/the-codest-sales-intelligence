import { decimal, number, tr } from "../locale";

/* Pipeline flow and funnel predictions (backend: ri/forecast/outlook.py). Everything is from d.outlook: the stage rates and times in use,
   2,000 simulated runs of the next 90 days, and what actually entered each stage month by month. */

const r0 = (v: number) => (v >= 10 ? number(Math.round(v)) : Number.isInteger(Math.round(v * 10) / 10) ? number(Math.round(v * 10) / 10) : decimal(v, 1));
const pc = (v: number | null | undefined) => (v == null ? "–" : `${Math.round(v * 100)}%`);
const range = (a: any) => (Math.round(a.p10) === Math.round(a.p90) ? `${Math.round(a.p50)}` : `${Math.round(a.p10)}–${Math.round(a.p90)}`);

type O = any;
const names = (o: O): string[] => [...o.stages.map((s: any) => s.name), tr("Won")];
const arrivals = (o: O, j: number) => (j < o.stages.length ? o.stages[j].arrivals : o.won.arrivals);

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
