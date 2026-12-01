import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent as ReactKeyboardEvent } from "react";
import { createPortal } from "react-dom";
import { Link } from "react-router-dom";
import { api, fmtDate } from "../api";
import { counted, decimal, number, tr, useLanguage } from "../locale";
import { Err, Skeleton } from "../components/ui";
import { Swatch, VerdictMark, shortName } from "../components/SignalMarks";
import type { Verdict } from "../components/SignalMarks";
import "../styles/competitor-pressure.css";

/* Competitors, "Pressure" (design: Rivals.dc.html, Rivals2.dc.html, Compete.dc.html): each rival as a bubble, up by how much pressure it is
   under (its confirmed, sourced trouble of the last 180 days), right by how many of the clients it names on our list show a buying signal
   of their own, sized by how many of its clients are on our list. Top right is worth a call now. GET /api/competitors/pressure
   (ri/competitor_pressure.py). The ranked table under the chart holds the same data for keyboards, screen readers and phones. */

type Part = { kind: string; label: string; points: number; moves: number };
type Ev = { id: string; date: string; age_days: number; kind: string; label: string; move_type: string; headline: string; source: string; grade: string; impact: number; points: number };
type Top = { organization_id: string; name: string; country: string | null; signals: number; signal: { rule_id: string; name: string | null; date: string | null; verdict: Verdict } };
type Q = "call" | "watch" | "steady" | "quiet";
type Item = { key: string; name: string; origin: string; score: number; level: "high" | "some" | "none"; parts: Part[]; evidence: Ev[]; other_moves: number;
  clients: number; with_signal: number; top_clients: Top[]; quadrant: Q; last_trouble: string | null; reason: string; rank: number };
type Data = { as_of: string; window_days: number; high: number; items: Item[]; counts: Record<Q, number> };

const QUAD: Record<Q, [string, string]> = {
  call: ["Worth a call now", "Under pressure, and their clients are moving"],
  watch: ["Watch their clients", "Under pressure; no client of theirs shows a signal yet"],
  steady: ["Clients moving, rival steady", "Offer a specialist gap, not a replacement"],
  quiet: ["Quiet for now", "Nothing to act on yet"],
};
const GRADE: Record<string, string> = { official: "Official", reported: "Reported", estimate: "Estimate" };
const host = (u: string) => { try { return new URL(u).hostname.replace(/^www\./, ""); } catch { return u; } };
const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/** "28 Oct 2026" for a day, "Oct 2026" for a month (as precise as the source). */
function when(d: string): string {
  const m = d.match(/^(\d{4})-(\d{2})(?:-(\d{2}))?$/);
  return m ? (m[3] ? fmtDate(d) : `${tr(MON[+m[2] - 1])} ${m[1]}`) : d;
}

// chart geometry (SVG user units; the SVG scales to its box and scrolls inside it below MIN_W)
const W = 760, H = 460, L = 58, R = 18, T = 18, B = 58;
const PW = W - L - R, PH = H - T - B;
// pressure is drawn between Y0 (100) and Y1 (0), leaving a strip at the top and bottom of the plot for the quadrant names
const Y0 = T + 46, Y1 = T + PH - 26;
const yOf = (p: number) => Y0 + (Y1 - Y0) * (1 - Math.min(100, Math.max(0, p)) / 100);

type Dot = { it: Item; x: number; y: number; r: number; x0: number; x1: number; y0: number; y1: number };

/** Places every rival: y by pressure, x in the left half by clients on our list (none with a signal) or in the right half by clients with a
    signal of their own. Overlapping bubbles are nudged apart, each kept inside its own quadrant, so the reading never changes. */
function layout(items: Item[], high: number): { dots: Dot[]; maxSig: number; maxCl: number; splitY: number } {
  const maxCl = Math.max(1, ...items.map((i) => i.clients));
  const maxSig = Math.max(1, ...items.map((i) => i.with_signal));
  const splitY = yOf(high);
  const mid = L + PW / 2;
  const dots: Dot[] = items.map((it) => {
    const r = it.clients ? 8 + 15 * Math.sqrt(it.clients / maxCl) : 6;
    const x = it.with_signal
      ? mid + PW * (0.08 + 0.38 * (maxSig > 1 ? (it.with_signal - 1) / (maxSig - 1) : 0))
      : L + PW * (0.06 + 0.36 * (it.clients / maxCl));
    const y = yOf(it.score);
    const hi = it.score >= high;
    return { it, x, y, r, x0: (it.with_signal ? mid : L) + r + 2, x1: (it.with_signal ? L + PW : mid) - r - 2,
      y0: (hi ? T + 40 : splitY) + r + 2, y1: (hi ? splitY : T + PH - 20) - r - 2 };
  });
  for (let pass = 0; pass < 240; pass++) {
    let moved = false;
    for (let a = 0; a < dots.length; a++) for (let b = a + 1; b < dots.length; b++) {
      const p = dots[a], q = dots[b];
      let dx = q.x - p.x, dy = q.y - p.y;
      const need = p.r + q.r + 3, dist = Math.hypot(dx, dy);
      if (dist >= need) continue;
      if (dist < 0.01) { dx = (b % 2 ? 1 : -1) * 0.6; dy = 0.8; }
      const n = Math.hypot(dx, dy), push = (need - dist) / 2 + 0.2;
      p.x -= (dx / n) * push; p.y -= (dy / n) * push; q.x += (dx / n) * push; q.y += (dy / n) * push;
      moved = true;
    }
    for (const d of dots) { d.x = Math.min(Math.max(d.x, d.x0), Math.max(d.x0, d.x1)); d.y = Math.min(Math.max(d.y, d.y0), Math.max(d.y0, d.y1)); }
    if (!moved) break;
  }
  return { dots, maxSig, maxCl, splitY };
}

export default function CompetitorPressure() {
  const lang = useLanguage();
  const [d, setD] = useState<Data | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [n, setN] = useState(0);
  const [open, setOpen] = useState<string | null>(null);
  const opener = useRef<HTMLElement | null>(null);
  useEffect(() => { setErr(null); api<Data>(`/api/competitors/pressure?lang=${lang}`).then(setD).catch(setErr); }, [n, lang]);
  const lay = useMemo(() => (d ? layout(d.items, d.high) : null), [d]);
  if (err) return <Err e={err} onRetry={() => setN((x) => x + 1)} />;
  if (!d || !lay) return <Skeleton rows={6} />;
  const pick = (key: string, el: HTMLElement | null) => { opener.current = el; setOpen(key); };
  const close = () => { setOpen(null); requestAnimationFrame(() => opener.current?.focus()); };
  const sel = d.items.find((i) => i.key === open) || null;
  // the table names the weightiest trouble (the panel lists every move, newest first)
  const main = (i: Item) => i.evidence.reduce<Ev | null>((m, e) => (!m || e.points > m.points ? e : m), null);
  const under = d.items.filter((i) => i.score >= d.high).length;
  const naming = d.items.filter((i) => i.clients > 0).length;
  return <section className="ct-view pr" aria-labelledby="pr-h">
    <div className="pr-intro">
      <h2 id="pr-h">{tr("Rivals under pressure, and their clients")}</h2>
      <p className="sub">{tr("A rival in trouble (layoffs, losses, a change at the top, failed delivery, a sale) makes its clients look around. When those clients are on our list and already show a buying signal of their own, it is worth a call now.")}</p>
      <p className="pr-links"><Link to="/competitors/clients">{tr("All their clients on our list")} →</Link></p>
    </div>
    <div className="pr-kpis" role="list">
      <div role="listitem" className={d.counts.call ? "is-hot" : ""}><span className="ct-label">{tr("Worth a call now")}</span><b>{number(d.counts.call)}</b>
        <span className="xs muted">{tr("rivals under pressure whose clients show a signal")}</span></div>
      <div role="listitem"><span className="ct-label">{tr("Under pressure")}</span><b>{number(under)}</b>
        <span className="xs muted">{tr("pressure {} or more, last {} days", d.high, d.window_days)}</span></div>
      <div role="listitem"><span className="ct-label">{tr("Naming our accounts")}</span><b>{number(naming)}</b>
        <span className="xs muted">{tr("rivals with a client on our list")}</span></div>
    </div>

    {d.items.length === 0 ? <div className="empty"><b>{tr("No rival under pressure or naming one of your accounts")}</b>{tr("Pressure comes from confirmed moves; clients from the case studies rivals publish. Both are checked automatically.")}</div> : <>
      <div className="card pr-chart-card">
        <div className="pr-chart-head">
          <h3 className="ct-h">{tr("Where to look first")}</h3>
          <span className="xs muted">{tr("Each bubble is a rival; bigger means more of its clients are on our list. Pick one for the evidence.")}</span>
        </div>
        <div className="pr-box" tabIndex={-1}>
          <Chart d={d} lay={lay} sel={open} onPick={pick} />
        </div>
        <p className="xs muted pr-axis-note"><span className="pr-key" aria-hidden="true" />{tr("Hollow and unnamed: none of their clients is on our list (named in the table).")}</p>
        <p className="xs muted pr-axis-note">{tr("Up: pressure from the rival's confirmed trouble in the last {} days (0 to 100). Right: their clients on our list that show a buying signal of their own; left of the middle line none do yet, and the bubble sits further right the more of their clients are on our list.", d.window_days)}</p>
      </div>

      <div className="card flush pr-table-card">
        <h3 className="ct-h pr-th">{tr("Ranked")}</h3>
        <div className="pr-tbox"><table className="pr-table">
          <caption className="sr-only">{tr("Rivals ranked: worth a call now first, then by pressure")}</caption>
          <thead><tr><th scope="col">#</th><th scope="col">{tr("Rival")}</th><th scope="col">{tr("Pressure")}</th><th scope="col">{tr("Main trouble")}</th>
            <th scope="col">{tr("Their clients on our list")}</th><th scope="col">{tr("With a signal of their own")}</th><th scope="col">{tr("Top clients")}</th></tr></thead>
          <tbody>{d.items.map((i) => <tr key={i.key} className={`q-${i.quadrant}`}>
            <td data-label="#" className="pr-rank">{i.rank}</td>
            <th scope="row" data-label={tr("Rival")}>
              <button type="button" className="linkish pr-name" onClick={(e) => pick(i.key, e.currentTarget)}
                aria-label={tr("{}: show the evidence and clients", i.name)}>{i.name}</button>
              <span className={`pr-q q-${i.quadrant}`}>{tr(QUAD[i.quadrant][0])}</span>
            </th>
            <td data-label={tr("Pressure")}><span className="pr-score"><b>{i.score}</b><span className="pr-meter" aria-hidden="true"><i style={{ inlineSize: `${i.score}%` }} /></span></span></td>
            <td data-label={tr("Main trouble")}>{main(i) ? <span className="small">{main(i)!.label} · {when(main(i)!.date)}
              {i.evidence.length > 1 && <span className="muted"> {tr("+{} more", i.evidence.length - 1)}</span>}</span> : <span className="small muted">{tr("No trouble recorded")}</span>}</td>
            <td data-label={tr("Their clients on our list")}>{number(i.clients)}</td>
            <td data-label={tr("With a signal of their own")}>{i.with_signal ? <b>{number(i.with_signal)}</b> : <span className="muted">0</span>}</td>
            <td data-label={tr("Top clients")}>{i.top_clients.length ? <span className="pr-tops">{i.top_clients.map((t) =>
              <Link key={t.organization_id} to={`/accounts/${t.organization_id}`}>{t.name}</Link>)}</span> : <span className="muted">–</span>}</td>
          </tr>)}</tbody>
        </table></div>
      </div>
    </>}
    <p className="cc-never pr-never" role="note"><b>{tr("Never in a message")}:</b> {tr("that they are a rival's client, or anything about the rival or its trouble. Lead with their own news and our fit.")}</p>
    <p className="xs muted">{tr("Pressure uses only confirmed moves with a source, weighted by kind, impact, grade and age; a rival with none says so. Client names are each rival's own claims from its case studies. Signals are the client's own, live and checked.")}</p>
    {sel && <Panel it={sel} high={d.high} windowDays={d.window_days} onClose={close} />}
  </section>;
}

function Chart({ d, lay, sel, onPick }: { d: Data; lay: ReturnType<typeof layout>; sel: string | null; onPick: (k: string, el: HTMLElement | null) => void }) {
  const mid = L + PW / 2, { splitY, maxSig } = lay;
  const ticks = maxSig <= 6 ? Array.from({ length: maxSig }, (_, i) => i + 1) : [1, Math.round((1 + maxSig) / 2), maxSig];
  const xOf = (s: number) => mid + PW * (0.08 + 0.38 * (maxSig > 1 ? (s - 1) / (maxSig - 1) : 0));
  const key = (e: ReactKeyboardEvent<SVGGElement>, k: string) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onPick(k, e.currentTarget as unknown as HTMLElement); } };
  // in rank order, so Tab walks the bubbles as the table ranks them (each quadrant keeps its own bubbles, so none hides another's)
  const order = [...lay.dots].sort((a, b) => a.it.rank - b.it.rank);
  return <svg className="pr-svg" viewBox={`0 0 ${W} ${H}`} role="group" aria-label={tr("Pressure chart: {} rivals. The ranked table below has the same data.", d.items.length)}>
    <defs>
      <linearGradient id="pr-hot" x1="0" x2="1" y1="1" y2="0"><stop offset="0" stopColor="#FFE3F0" /><stop offset="1" stopColor="#F6E9FF" /></linearGradient>
    </defs>
    <g aria-hidden="true">
      <rect className="pr-zone hot" x={mid} y={T} width={PW / 2} height={splitY - T} rx="14" />
      <rect className="pr-zone" x={L} y={T} width={PW / 2} height={splitY - T} rx="14" />
      <rect className="pr-zone" x={mid} y={splitY} width={PW / 2} height={T + PH - splitY} rx="14" />
      <rect className="pr-zone" x={L} y={splitY} width={PW / 2} height={T + PH - splitY} rx="14" />
      <line className="pr-split" x1={L} x2={L + PW} y1={splitY} y2={splitY} />
      <line className="pr-split" x1={mid} x2={mid} y1={T} y2={T + PH} />
      <text className="pr-ql hot" x={L + PW - 12} y={T + 22} textAnchor="end">{tr(QUAD.call[0])}</text>
      <text className="pr-qs" x={L + PW - 12} y={T + 38} textAnchor="end">{tr(QUAD.call[1])}</text>
      <text className="pr-ql" x={L + 12} y={T + 22}>{tr(QUAD.watch[0])}</text>
      <text className="pr-ql" x={L + PW - 12} y={T + PH - 8} textAnchor="end">{tr(QUAD.steady[0])}</text>
      <text className="pr-ql" x={L + 12} y={T + PH - 8}>{tr(QUAD.quiet[0])}</text>
      {[0, 50, 100].map((v) => <text key={v} className="pr-tick" x={L - 8} y={yOf(v) + 4} textAnchor="end">{v}</text>)}
      <text className="pr-tick hi" x={L - 8} y={splitY + 4} textAnchor="end">{d.high}</text>
      <text className="pr-tick" x={L + PW / 4} y={T + PH + 18} textAnchor="middle">{tr("none yet")}</text>
      {ticks.map((t) => <text key={t} className="pr-tick" x={xOf(t)} y={T + PH + 18} textAnchor="middle">{t}</text>)}
      <text className="pr-ax" x={L + PW} y={H - 10} textAnchor="end">{tr("Their clients on our list with a signal of their own")} →</text>
      <text className="pr-ax" transform={`translate(16 ${T + PH}) rotate(-90)`}>{tr("Pressure on the rival")} →</text>
    </g>
    {order.map((p) => {
      const i = d.items.indexOf(p.it);
      const right = p.x > L + PW - 130;
      const label = tr("{}: pressure {} of 100; {} on our list, {} with a signal of their own. {}", p.it.name, p.it.score,
        counted(p.it.clients, ["client", "clients"], ["klient", "klientów", "klientów"]), number(p.it.with_signal), tr(QUAD[p.it.quadrant][0]));
      return <g key={p.it.key} className={`pr-b q-${p.it.quadrant}${sel === p.it.key ? " on" : ""}${p.it.clients ? "" : " none"}`} role="button" tabIndex={0}
        aria-label={label} aria-haspopup="dialog" onClick={(e) => onPick(p.it.key, e.currentTarget as unknown as HTMLElement)} onKeyDown={(e) => key(e, p.it.key)}
        style={{ ["--d" as string]: `${Math.min(i, 20) * 45}ms` }}>
        <g className="pr-pop" style={{ transformOrigin: `${p.x}px ${p.y}px` }}>
          {p.it.quadrant === "call" && <circle className="pr-pulse" cx={p.x} cy={p.y} r={p.r} />}
          <circle className="pr-ring" cx={p.x} cy={p.y} r={p.r + 5} />
          <circle className="pr-dot" cx={p.x} cy={p.y} r={p.r} />
          {p.it.with_signal > 0 && <text className="pr-n" x={p.x} y={p.y + 4} textAnchor="middle" aria-hidden="true">{p.it.with_signal}</text>}
          {(p.it.clients > 0 || p.it.score >= d.high) && <text className="pr-lab" x={right ? p.x - p.r - 6 : p.x + p.r + 6} y={p.y + 4} textAnchor={right ? "end" : "start"} aria-hidden="true">{p.it.name}</text>}
        </g>
      </g>;
    })}
  </svg>;
}

/** The side panel: a dialog that keeps focus inside, closes on Escape or outside, and gives focus back to the bubble or row that opened it. */
function Panel({ it, high, windowDays, onClose }: { it: Item; high: number; windowDays: number; onClose: () => void }) {
  const id = useId();
  const box = useRef<HTMLDivElement>(null);
  const closeBtn = useRef<HTMLButtonElement>(null);
  useEffect(() => { closeBtn.current?.focus(); }, [it.key]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.preventDefault(); onClose(); return; }
      if (e.key !== "Tab" || !box.current) return;
      const f = Array.from(box.current.querySelectorAll<HTMLElement>("a[href], button:not([disabled])"));
      if (!f.length) return;
      if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
      else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
    };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, [onClose]);
  const maxPart = Math.max(1, ...it.parts.map((p) => p.points));
  return createPortal(<div className="pr-scrim" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
    <div ref={box} className={`pr-panel q-${it.quadrant}`} role="dialog" aria-modal="true" aria-labelledby={`${id}-h`}>
      <div className="pr-p-head">
        <div>
          <p className="eyebrow">{tr(QUAD[it.quadrant][0])}</p>
          <h3 id={`${id}-h`}>{it.name}</h3>
        </div>
        <button ref={closeBtn} type="button" className="pr-x" onClick={onClose} aria-label={tr("Close")}>×</button>
      </div>
      <div className="pr-p-body">
        <div className="pr-p-score">
          <span className={`pr-big lvl-${it.level}`}><b>{it.score}</b><span>{tr("of 100 pressure")}</span></span>
          <p className="small">{it.reason}</p>
        </div>

        <section aria-labelledby={`${id}-ev`}>
          <h4 id={`${id}-ev`} className="ct-label">{tr("What happened to the rival")}</h4>
          {it.evidence.length === 0 ? <p className="small muted">{tr("No trouble recorded in the last {} days.", windowDays)}{it.other_moves > 0 ? " " +
            tr("Other confirmed moves in that time: {}; none of them is trouble.", number(it.other_moves)) : ""}</p> : <>
            <ul className="pr-parts">{it.parts.map((p) => <li key={p.kind}>
              <span className="small">{p.label}{p.moves > 1 ? ` · ${number(p.moves)}` : ""}</span>
              <span className="pr-bar" aria-hidden="true"><i style={{ inlineSize: `${(p.points / maxPart) * 100}%` }} /></span>
              <span className="xs muted">{tr("{} pts", Math.round(p.points))}</span>
            </li>)}</ul>
            <ol className="pr-ev">{it.evidence.map((e) => <li key={e.id}>
              <div className="pr-ev-top"><span className="pr-kind">{e.label}</span><span className="xs muted">{when(e.date)}</span></div>
              <p className="small">{e.headline}</p>
              <span className="pr-src"><i className={`ct-gr ${e.grade}`} aria-hidden="true" />{tr(GRADE[e.grade] || e.grade)} ·{" "}
                <a href={e.source} target="_blank" rel="noopener noreferrer" aria-label={tr("Source: {} (opens in a new tab)", host(e.source))}>{host(e.source)} ↗</a>
                <span className="xs muted"> · {tr("{} pts", decimal(e.points))}</span></span>
            </li>)}</ol>
            {it.other_moves > 0 && <p className="xs muted">{tr("Other confirmed moves in that time: {}; none of them is trouble.", number(it.other_moves))}</p>}
          </>}
          {it.score > 0 && it.score < high && <p className="xs muted">{tr("Below {}: some pressure, not yet enough to call it trouble.", high)}</p>}
        </section>

        <section aria-labelledby={`${id}-cl`}>
          <h4 id={`${id}-cl`} className="ct-label">{tr("Their clients on our list")}</h4>
          <p className="small">{it.clients ? tr("{} of {} show a buying signal of their own.", number(it.with_signal), number(it.clients)) : tr("None of the clients they name is on your list.")}</p>
          {it.top_clients.length > 0 && <ul className="pr-cl">{it.top_clients.map((t) => <li key={t.organization_id}>
            <Link to={`/accounts/${t.organization_id}`} className="pr-cl-name">{t.name}</Link>
            {t.country && <span className="xs muted">{t.country}</span>}
            <span className="sgm-chip"><Swatch ruleId={t.signal.rule_id} /><span>{shortName(t.signal.rule_id, t.signal.name)}</span><VerdictMark v={t.signal.verdict} />
              {t.signal.date && <span className="xs muted">{fmtDate(t.signal.date)}</span>}</span>
            {t.signals > 1 && <span className="xs muted">{tr("+{} more", t.signals - 1)}</span>}
          </li>)}</ul>}
          <div className="pr-p-links">
            <Link to="/competitors/clients">{tr("All their clients on our list")} →</Link>
            <Link to={`/competitors/profile/${it.key}`}>{tr("Profile of {}", it.name)} →</Link>
          </div>
        </section>
        <p className="cc-never" role="note"><b>{tr("Never in a message")}:</b> {tr("that they are a rival's client, or anything about the rival or its trouble. Lead with their own news and our fit.")}</p>
      </div>
    </div>
  </div>, document.body);
}
