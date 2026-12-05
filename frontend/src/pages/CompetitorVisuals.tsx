import React, { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { tr } from "../locale";

/* Comparison visuals for the competitor tracker. Every number comes from the server's scorecard (ri/competitors.py: scorecard, MEASURES),
   so the ranges, the duel and the grid always agree with each other. Missing values are shown as missing, never as zero. */

type Comp = any;
type Measure = { key: string; label: string; max: number | null; neutral?: boolean; t1: { n: number; min: number | null; max: number | null; median: number | null } };

/** Measures where more is not better or worse, just different: worded "above/below" instead of "ahead/behind". The server marks them
 *  (competitors.py: NEUTRAL); this list is the fallback for an older answer. */
const NEUTRAL_KEYS = new Set(["headcount", "roles", "moves", "rate", "minimum", "airoles"]);
export const isNeutral = (m: { key: string; neutral?: boolean }) => m.neutral ?? NEUTRAL_KEYS.has(m.key);
const NEUTRAL = NEUTRAL_KEYS;
export const SHORT: Record<string, string> = { headcount: "Headcount", reviews: "Clutch reviews", rating: "Clutch rating", fs: "Finance focus", ai: "AI offer",
  markets: "Our markets", proof: "Proof points", regulatory: "Bank-ready certificates", cloud: "AWS tier", rate: "Hourly rate from", minimum: "Minimum project",
  airoles: "AI share of roles", roles: "Open roles", moves: "Moves, 12 months" };
export const HINT: Record<string, string> = { headcount: "People, latest public figure", reviews: "Reviews on Clutch", rating: "Average on Clutch, out of 5",
  fs: "0 to 3, from our rubric", ai: "0 to 3, from our rubric", markets: "UK, DACH, Nordics, Poland", proof: "Security, first step, outcomes, AI badge",
  regulatory: "ISO 27001, SOC 2, ISO 22301, Cyber Essentials, DORA or PCI DSS, as shown on their pages", cloud: "None, Select, Advanced or Premier",
  rate: "Lower end of the Clutch band, US$ an hour", minimum: "Smallest project on Clutch, US$", airoles: "AI or data roles among their open roles",
  roles: "Live on justjoin.it", moves: "Confirmed in the tracker" };
const AWS = ["None shown", "Select", "Advanced", "Premier"];

export function fmtV(key: string, v: number | null | undefined): string {
  if (v == null) return "–";
  if (key === "headcount") return v >= 1000 ? `${(v / 1000).toFixed(v >= 10000 ? 0 : 1)}k` : String(Math.round(v));
  if (key === "rating") return v.toFixed(1);
  if (key === "fs" || key === "ai") return `${v}/3`;
  if (key === "markets" || key === "proof") return `${v}/4`;
  if (key === "regulatory") return `${v}/5`;
  if (key === "cloud") return tr(AWS[v] ?? String(v));
  if (key === "rate") return `$${v}/h`;
  if (key === "minimum") return v >= 1000 ? `$${Math.round(v / 1000)}k` : `$${v}`;
  if (key === "airoles") return `${v}%`;
  return String(Math.round(v * 10) / 10);
}

/** Where a scale starts: zero, except Clutch ratings, which all sit between 4 and 5. */
const FLOOR: Record<string, number> = { rating: 4 };
/** Differences this small count as level: a tenth of a Clutch star is noise. */
const TOL: Record<string, number> = { rating: 0.1 };

function scaleMax(m: Measure, vals: (number | null | undefined)[]): number {
  if (m.max) return m.max;
  const top = Math.max(1, ...vals.filter((v): v is number => typeof v === "number"));
  return top * 1.08;
}
/** 0..1 position of a value on the measure's scale. */
const frac = (key: string, v: number, mx: number) => { const lo = FLOOR[key] ?? 0; return Math.max(0, Math.min(1, (v - lo) / Math.max(1e-9, mx - lo))); };

function verdict(key: string, us: number | null | undefined, med: number | null | undefined, span = 0): { cls: string; text: string } {
  if (us == null || med == null) return { cls: "na", text: tr("No data") };
  const neutral = NEUTRAL.has(key);
  if (Math.abs(us - med) <= Math.max(TOL[key] ?? 0, span * 0.03)) return { cls: "level", text: tr("Level") };       // a hair either side is not a lead
  if (us > med) return { cls: neutral ? "above" : "ahead", text: neutral ? tr("Above") : tr("Ahead") };
  if (us < med) return { cls: neutral ? "below" : "behind", text: neutral ? tr("Below") : tr("Behind") };
  return { cls: "level", text: tr("Level") };
}

/* ------------------------------------------------------------------ where we stand: our value inside the tier 1 range */
const standRows = (d: any): Measure[] => (d.measures || []).filter((m: Measure) => m.key !== "moves");
/** Ahead, level and behind the tier 1 median, counting only measures where more is better. */
const spanOf = (d: any, m: Measure) => scaleMax(m, [...d.competitors.filter((c: Comp) => c.tier === 1).map((c: Comp) => c.score?.[m.key]), d.us.score?.[m.key]]) - (FLOOR[m.key] ?? 0);
export function standTally(d: any): { ahead: number; level: number; behind: number; of: number } {
  const t = { ahead: 0, level: 0, behind: 0, of: 0 };
  standRows(d).filter((m) => !NEUTRAL.has(m.key)).forEach((m) => { const v = verdict(m.key, d.us.score?.[m.key], m.t1.median, spanOf(d, m)).cls as "ahead" | "level" | "behind" | "na"; if (v !== "na") { t[v] += 1; t.of += 1; } });
  return t;
}

/** One strip per measure with every tracked firm on it: grey dots for all firms, darker for tier 1, the tier 1 median as a tick, us in pink and
 *  any firm in focus (a deal's rivals) in navy with its name. It shows the whole spread, so an outlier never hides inside a min-max bar. */
/* One encoding for how sure and how fresh a figure is, used on every chart mark: hollow = our estimate, dashed = older than 18 months. */
const GRADE_L: Record<string, string> = { official: "Official source", reported: "Reported source", estimate: "Our estimate" };
export function evCls(c: Comp, key: string): string {
  const e = c?.score?.ev?.[key]; if (!e) return "";
  return `${e.grade === "estimate" ? " ev-est" : ""}${e.stale ? " ev-old" : ""}`;
}
export function evNote(c: Comp, key: string): string {
  const e = c?.score?.ev?.[key]; if (!e) return "";
  return ` (${tr(GRADE_L[e.grade] || e.grade)}${e.asOf ? `, ${e.asOf}` : ""}${e.stale ? `, ${tr("older than 18 months")}` : ""})`;
}
export const EvKey = () => <span className="cv-evkey"><i className="cv-k ev-est" />{tr("Hollow: our estimate")}<i className="cv-k ev-old" />{tr("Dashed: older than 18 months")}</span>;

export function StandRanges({ d, focus = [] }: { d: any; focus?: string[] }) {
  const rows = standRows(d);
  const firms: Comp[] = d.competitors;
  const tally = standTally(d);
  const foc = new Set(focus);
  return (
    <div className="cv-stand">
      <div className="cv-keys" aria-hidden="true">
        <span><i className="cv-k us" />{tr("The Codest")}</span><span><i className="cv-k firm" />{tr("Tier 1 firm")}</span><span><i className="cv-k other" />{tr("Every other firm")}</span>
        {focus.length > 0 && <span><i className="cv-k focus" />{tr("In focus")}</span>}<span><i className="cv-k med" />{tr("Tier 1 median")}</span><EvKey />
      </div>
      {rows.map((m) => {
        const usV = d.us.score?.[m.key];
        const vals = firms.map((c) => c.score?.[m.key]);
        const mx = scaleMax(m, [...vals, usV]);
        const x = (v: number) => `${frac(m.key, v, mx) * 100}%`;
        const v = verdict(m.key, usV, m.t1.median, mx - (FLOOR[m.key] ?? 0));
        const known = vals.filter((y) => typeof y === "number").length;
        const below = typeof usV === "number" ? vals.filter((y) => typeof y === "number" && y < usV).length : 0;
        const label = tr("{}: The Codest {}, tier 1 median {}, {} of {} firms with data are lower", tr(SHORT[m.key] || m.label), fmtV(m.key, usV), fmtV(m.key, m.t1.median), below, known);
        // firms at the same value stack upwards so each one stays visible
        const seen: Record<string, number> = {};
        const dots = firms.filter((c) => typeof c.score?.[m.key] === "number").sort((a, b) => Number(foc.has(a.key)) - Number(foc.has(b.key)) || b.tier - a.tier).map((c) => {
          const at = fmtV(m.key, c.score[m.key]); const n = (seen[at] = (seen[at] ?? -1) + 1);
          return { c, n: Math.min(n, 5) };
        });
        return (
          <div className={`cv-srow${isNeutral(m) ? " is-size" : ""}`} key={m.key}>
            <div className="cv-sl"><b>{tr(SHORT[m.key] || m.label)}</b><span>{tr(HINT[m.key] || "")}</span></div>
            <div className="cv-track cv-strip" role="img" aria-label={label} title={label}>
              {m.t1.median != null && <i className="med" style={{ left: x(m.t1.median) }} />}
              {dots.map(({ c, n }) => <i key={c.key} className={`dot${c.tier === 1 ? " t1" : ""}${foc.has(c.key) ? " focus" : ""}${evCls(c, m.key)}`} style={{ left: x(c.score[m.key]), bottom: `${4 + n * 4}px` }}
                title={`${c.name}: ${fmtV(m.key, c.score[m.key])}${evNote(c, m.key)}`} />)}
              {dots.filter(({ c }) => foc.has(c.key)).map(({ c }) => <b key={`n-${c.key}`} className="fname" style={{ left: x(c.score[m.key]) }}>{c.name}</b>)}
              {typeof usV === "number" && <><i className={`us${evCls(d.us, m.key)}`} style={{ left: x(usV) }} title={`${d.us.name}: ${fmtV(m.key, usV)}${evNote(d.us, m.key)}`} /><b className={`usv${frac(m.key, usV, mx) > 0.85 ? " edge" : ""}`} style={{ left: x(usV) }}>{fmtV(m.key, usV)}</b></>}
            </div>
            <div className="cv-sv"><span className={`cv-verdict ${v.cls}`}>{v.text}</span><span className="xs muted">{tr("median {}", fmtV(m.key, m.t1.median))}</span></div>
          </div>
        );
      })}
      <p className="xs muted cv-foot">{tr("Against the median of tier 1: ahead on {}, level on {}, behind on {}. Size, price, hiring and moves say how big, how priced and how busy a firm is, not how good: they are shown, not counted.", tally.ahead, tally.level, tally.behind)}</p>
    </div>
  );
}

/** Each measure where more is better, with our verdict against the tier 1 median (used for the briefing's one-line summary). */
export function standVerdicts(d: any): { key: string; label: string; cls: string; us: string; med: string }[] {
  return standRows(d).filter((m) => !NEUTRAL.has(m.key)).map((m) => ({ key: m.key, label: SHORT[m.key] || m.label,
    cls: verdict(m.key, d.us.score?.[m.key], m.t1.median, spanOf(d, m)).cls, us: fmtV(m.key, d.us.score?.[m.key]), med: fmtV(m.key, m.t1.median) }));
}

/** Us against the tier 1 median, one bar per measure: left and pink when we are behind, right and purple when ahead. The bar's length is the
 *  gap as a share of the scale (median to the edge of the scale is half the width). Behind first, so what to fix reads first. */
export function StandGap({ d }: { d: any }) {
  const ORDER: Record<string, number> = { behind: 0, below: 1, level: 2, above: 3, ahead: 4, na: 5 };
  const rows = standRows(d).map((m) => {
    const usV = d.us.score?.[m.key], med = m.t1.median, span = spanOf(d, m);
    const v = verdict(m.key, usV, med, span);
    const gap = usV != null && med != null && span > 0 ? (usV - med) / span : 0;
    return { m, usV, med, v, gap, neutral: NEUTRAL.has(m.key) };
  }).sort((a, b) => Number(a.neutral) - Number(b.neutral) || ORDER[a.v.cls] - ORDER[b.v.cls] || a.gap - b.gap);
  return <div className="cv-gap">
    <div className="cv-gap-keys" aria-hidden="true"><span><i className="behind" />{tr("Behind")}</span><span><i className="ahead" />{tr("Ahead")}</span><span><i className="size" />{tr("Bigger or smaller, not better")}</span><span><i className="med" />{tr("Tier 1 median")}</span></div>
    {rows.map(({ m, usV, med, v, gap, neutral }) => {
      const w = v.cls === "level" || v.cls === "na" ? 0 : Math.max(2, Math.min(50, Math.abs(gap) * 50));
      const label = tr("{}: The Codest {}, tier 1 median {}", tr(SHORT[m.key] || m.label), fmtV(m.key, usV), fmtV(m.key, med));
      return <div className={`cv-gap-row${neutral ? " is-size" : ""}`} key={m.key}>
        <div className="cv-gap-l"><b>{tr(SHORT[m.key] || m.label)}</b><span>{tr("{} against {}", fmtV(m.key, usV), fmtV(m.key, med))}</span></div>
        <div className="cv-gap-track" role="img" aria-label={`${label}: ${v.text}`} title={label}>
          {w > 0 && <i className={`bar ${neutral ? "size" : v.cls}`} style={gap < 0 ? { right: "50%", width: `${w}%` } : { left: "50%", width: `${w}%` }} />}
          {v.cls === "level" && <i className="bar level" />}
          <i className="mid" />
        </div>
        <span className={`cv-verdict ${v.cls}`}>{v.text}</span>
      </div>;
    })}
  </div>;
}

/* ------------------------------------------------------------------ head-to-head duel: us against one rival, measure by measure */
export function Duel({ d, rivalKey, setRival }: { d: any; rivalKey: string; setRival: (k: string) => void }) {
  const rivals: Comp[] = d.competitors.slice().sort((a: Comp, b: Comp) => a.tier - b.tier || b.overlap.total - a.overlap.total);
  const them: Comp = rivals.find((c) => c.key === rivalKey) || rivals[0];
  const us = d.us;
  let usWins = 0, themWins = 0;
  const rows = (d.measures as Measure[]).map((m) => {
    const a = us.score?.[m.key], b = them.score?.[m.key];
    const mx = m.max || Math.max(1, a ?? 0, b ?? 0) * 1.15;
    const neutral = NEUTRAL.has(m.key);
    const lead = a == null || b == null || Math.abs(a - b) <= Math.max(TOL[m.key] ?? 0, (mx - (FLOOR[m.key] ?? 0)) * 0.03) ? "" : a > b ? "us" : "them";
    if (!neutral && lead === "us") usWins += 1;
    if (!neutral && lead === "them") themWins += 1;
    return { m, a, b, mx, lead, neutral };
  });
  const flags = Object.entries(d.proofLabels || {}) as [string, string][];
  return (
    <div className="cv-duel">
      <div className="cv-dhead">
        <div className="cv-side us"><span className="ct-label">{tr("Us")}</span><b>{us.name}</b><span className="cv-tally">{usWins}</span></div>
        <div className="cv-vs"><span>vs</span>
          <select aria-label={tr("Rival to compare with")} value={them.key} onChange={(e) => setRival(e.target.value)}>
            {rivals.map((c) => <option key={c.key} value={c.key}>{c.name} · T{c.tier}</option>)}
          </select></div>
        <div className="cv-side them"><span className="ct-label">{tr("Tier {}", them.tier)} · {tr("overlap {}", them.overlap?.total)}</span><b><Link to={`/competitors/profile/${them.key}`}>{them.name}</Link></b><span className="cv-tally">{themWins}</span></div>
      </div>
      <p className="xs muted cv-dnote">{tr("The big number is how many measures each side leads on. Size, open roles and moves are shown but not counted: bigger is not better.")}</p>
      <div className="cv-drows">
        {rows.map(({ m, a, b, mx, lead, neutral }) => (
          <div className={`cv-drow${neutral ? " neutral" : ""}`} key={m.key}>
            <div className={`cv-dv us${lead === "us" ? " lead" : ""}`}>{fmtV(m.key, a)}</div>
            <div className="cv-dbar us"><i style={{ width: a == null ? 0 : `${Math.max(2, frac(m.key, a, mx) * 100)}%` }} className={a == null ? "none" : ""} /></div>
            <div className="cv-dl">{tr(SHORT[m.key] || m.label)}</div>
            <div className="cv-dbar them"><i style={{ width: b == null ? 0 : `${Math.max(2, frac(m.key, b, mx) * 100)}%` }} className={b == null ? "none" : ""} /></div>
            <div className={`cv-dv them${lead === "them" ? " lead" : ""}`}>{fmtV(m.key, b)}</div>
          </div>
        ))}
      </div>
      <div className="cv-flags">
        {flags.map(([k, label]) => (
          <div className="cv-flag" key={k}>
            <span className={`cv-tick ${us.score?.flags?.[k] ? "on" : ""}`} aria-label={us.score?.flags?.[k] ? tr("Yes") : tr("No")}>{us.score?.flags?.[k] ? "✓" : "–"}</span>
            <span className="cv-fl">{tr(label)}</span>
            <span className={`cv-tick them ${them.score?.flags?.[k] ? "on" : ""}`} aria-label={them.score?.flags?.[k] ? tr("Yes") : tr("No")}>{them.score?.flags?.[k] ? "✓" : "–"}</span>
          </div>
        ))}
      </div>
      {them.quickDismiss && <div className="cv-say"><span className="ct-label">{tr("If the buyer mentions them, say")}</span><p>{them.quickDismiss}</p></div>}
    </div>
  );
}

/* ------------------------------------------------------------------ scorecard grid: every tier 1 firm and us, shaded by value */
export function ScoreGrid({ d, extra = [] }: { d: any; extra?: string[] }) {
  const [sort, setSort] = useState<string>("overlap");
  const ms: Measure[] = d.measures || [];
  const pool: Comp[] = d.competitors.filter((c: Comp) => c.tier === 1 || extra.includes(c.key));
  const all: Comp[] = [d.us, ...d.competitors];
    const rows = useMemo(() => {
    const val = (c: Comp) => (sort === "overlap" ? c.overlap?.total ?? 101 : c.score?.[sort]);
    return [d.us, ...pool.slice().sort((a, b) => (val(b) ?? -1) - (val(a) ?? -1))];
  }, [sort, pool, d.us]);   // eslint-disable-line react-hooks/exhaustive-deps
  // shade by percentile among every tracked firm, so one giant (Endava's headcount) does not wash the column out; measures that are not
  // better or worse are shaded grey, not navy, so darker never reads as "better" there
  const sorted = Object.fromEntries(ms.map((m) => [m.key, all.map((c) => c.score?.[m.key]).filter((v): v is number => typeof v === "number").sort((a, b) => a - b)]));
  const pct = (k: string, v: number) => { const a = sorted[k]; if (!a.length) return 0; const lo = a.filter((x) => x < v).length, eq = a.filter((x) => x === v).length; return (lo + eq / 2) / a.length; };
  const shade = (m: Measure, v: number | null | undefined) => {
    if (v == null) return undefined;
    const t = pct(m.key, v);
    return isNeutral(m) ? { background: `rgba(110, 112, 140, ${0.05 + t * 0.35})`, color: "var(--navy)" }
      : { background: `rgba(13, 18, 76, ${0.06 + t * 0.72})`, color: t > 0.55 ? "var(--white)" : "var(--navy)" };
  };
  return (
    <div className="cv-grid-wrap" tabIndex={0} role="region" aria-label={tr("Scorecard grid")}>
      <table className="cv-grid">
        <thead><tr>
          <th className="nm"><button type="button" className={sort === "overlap" ? "on" : ""} onClick={() => setSort("overlap")}>{tr("Firm · overlap")}</button></th>
          {ms.map((m) => <th key={m.key}><button type="button" className={sort === m.key ? "on" : ""} onClick={() => setSort(m.key)} title={tr(HINT[m.key] || "")}>{tr(SHORT[m.key] || m.label)}</button></th>)}
        </tr></thead>
        <tbody>{rows.map((c) => (
          <tr key={c.key} className={c.tier === 0 ? "us" : ""}>
            <th className="nm">{c.tier === 0 ? <b>{c.name}</b> : <Link to={`/competitors/profile/${c.key}`}>{c.name}</Link>}<span className="xs muted">{c.tier === 0 ? tr("Us") : `T${c.tier} · ${c.overlap?.total}`}</span></th>
            {ms.map((m) => { const v = c.score?.[m.key]; return <td key={m.key} style={shade(m, v)} className={v == null ? "na" : evCls(c, m.key).trim()} title={v == null ? tr("Not found") : tr("{}: higher than {}% of tracked firms", fmtV(m.key, v), Math.round(pct(m.key, v) * 100)) + evNote(c, m.key)}>{fmtV(m.key, v)}</td>; })}
          </tr>
        ))}</tbody>
      </table>
      <p className="xs muted">{tr("Shade is the rank among all {} tracked firms: dark navy means near the top. Grey columns (size, price, hiring, moves) are not better or worse. Click a column to sort. A dash means we did not find it, not zero. Italic: our estimate; faded: older than 18 months.", all.length - 1)}</p>
    </div>
  );
}

/* ------------------------------------------------------------------ momentum: who moved, when, and what kind of move */
const KIND: Record<string, string> = { ma_buy: "grow", funding: "grow", market: "grow", client: "grow", partnership: "grow", hiring: "grow",
  offer: "offer", positioning: "offer", pricing: "offer", content: "offer", award: "offer", leadership: "people", layoffs: "people", ma_sold: "people", other: "people" };
const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export function Momentum({ d, limit = 12 }: { d: any; limit?: number }) {
  const [tip, setTipState] = useState<{ key: string; text: string } | null>(null);
  const a = String(d.asOf || "").match(/^(\d{4})-(\d{2})/);
  if (!a) return null;
  const end = +a[1] * 12 + (+a[2] - 1);
  const months = Array.from({ length: 12 }, (_, i) => end - 11 + i);
  const idx = (date: string) => { const m = String(date).match(/^(\d{4})-(\d{2})/); return m ? +m[1] * 12 + (+m[2] - 1) : null; };
  const firms = d.competitors.map((c: Comp) => ({ c, mv: c.moves.filter((m: any) => { const i = idx(m.date); return i != null && i >= months[0] && i <= end; }) }))
    .filter((x: any) => x.mv.length).sort((x: any, y: any) => (y.mv.reduce((s: number, m: any) => s + m.impact, 0) - x.mv.reduce((s: number, m: any) => s + m.impact, 0)) || x.c.tier - y.c.tier).slice(0, limit);
  if (!firms.length) return <p className="small muted">{tr("No dated moves in the last 12 months.")}</p>;
  return (
    <div className="cv-mom">
      <div className="cv-keys" aria-hidden="true"><span><i className="cv-k k-grow" />{tr("Growth: markets, clients, deals, money")}</span><span><i className="cv-k k-offer" />{tr("Offer and message")}</span>
        <span><i className="cv-k k-people" />{tr("People and ownership")}</span><span>{tr("Bigger mark: higher impact on us")}</span></div>
      <div className="cv-mgrid" style={{ gridTemplateColumns: `minmax(120px, 180px) repeat(12, minmax(22px, 1fr))` }}>
        <span />
        {months.map((m, i) => <span key={m} className={`cv-mh${(11 - i) % 3 ? " cv-mh-minor" : ""}`}>{tr(MON[m % 12])}{m % 12 === 0 ? ` ${Math.floor(m / 12)}` : ""}</span>)}
        {firms.map(({ c, mv }: any) => <Row key={c.key} c={c} mv={mv} months={months} idx={idx} setTip={(text) => setTipState({ key: c.key, text })} tip={tip && tip.key === c.key ? tip.text : ""} />)}
      </div>
      {!tip && <p className="small cv-mtip"><span className="muted">{tr("Point at a mark to read the move.")}</span></p>}
    </div>
  );
}

function Row({ c, mv, months, idx, setTip, tip }: { c: Comp; mv: any[]; months: number[]; idx: (s: string) => number | null; setTip: (s: string) => void; tip: string }) {
  return <>
    <Link className="cv-mn" to={`/competitors/profile/${c.key}`}>{c.name}<span className="xs muted"> T{c.tier}</span></Link>
    {months.map((m) => {
      const here = mv.filter((x) => idx(x.date) === m);
      return <span key={m} className="cv-mc">{here.map((x) => {
        const text = `${c.name}, ${x.date}: ${x.headline}`;
        return <button key={x.id} type="button" className={`cv-mk k-${KIND[x.type] || "people"} i${x.impact}`} aria-label={text} title={text}
          onMouseEnter={() => setTip(text)} onFocus={() => setTip(text)} onClick={() => setTip(text)} />;
      })}</span>;
    })}
    {tip && <p className="small cv-mtip cv-mtip-row" aria-live="polite">{tip}</p>}
  </>;
}

/* ------------------------------------------------------------------ deal focus: us against one rival, every measure as a dumbbell, biggest gap first */
export function DealGaps({ d, them }: { d: any; them: Comp }) {
  const us = d.us;
  const all: Comp[] = [us, ...d.competitors];
  const rows = (d.measures as Measure[]).map((m) => {
    const a = us.score?.[m.key], b = them.score?.[m.key];
    const mx = scaleMax(m, all.map((c) => c.score?.[m.key]));
    const span = mx - (FLOOR[m.key] ?? 0);
    const neutral = isNeutral(m);
    const tie = a == null || b == null || Math.abs(a - b) <= Math.max(TOL[m.key] ?? 0, span * 0.03);
    const lead = a == null || b == null ? "na" : tie ? "level" : a > b ? "us" : "them";
    const gap = a != null && b != null && span > 0 ? Math.abs(a - b) / span : 0;
    return { m, a, b, mx, neutral, lead, gap };
  });
  const rank = (r: (typeof rows)[number]) => (r.neutral ? 4 : r.lead === "them" ? 0 : r.lead === "us" ? 1 : r.lead === "level" ? 2 : 3);
  rows.sort((x, y) => rank(x) - rank(y) || y.gap - x.gap);
  const wins = rows.filter((r) => !r.neutral && r.lead === "us").length, losses = rows.filter((r) => !r.neutral && r.lead === "them").length;
  const reg = Object.entries(d.regulatoryLabels || {}) as [string, string][];
  return <div className="cv-dg">
    <p className="small m-0"><b>{tr("We lead on {}, they lead on {}.", wins, losses)}</b> <span className="muted">{tr("Their leads come first: that is where the buyer will push.")}</span></p>
    <div className="cv-keys" aria-hidden="true"><span><i className="cv-k us" />{us.name}</span><span><i className="cv-k focus" />{them.name}</span><EvKey /></div>
    {rows.map(({ m, a, b, mx, neutral, lead }) => {
      const x = (v: number) => frac(m.key, v, mx) * 100;
      const edge = (p: number) => (p < 8 ? "translateX(-4px)" : p > 92 ? "translateX(calc(-100% + 4px))" : "translateX(-50%)");
      const lo = a != null && b != null ? Math.min(x(a), x(b)) : 0, hi = a != null && b != null ? Math.max(x(a), x(b)) : 0;
      const word = neutral ? (lead === "us" ? tr("We are higher") : lead === "them" ? tr("They are higher") : lead === "level" ? tr("Similar") : tr("No data"))
        : lead === "us" ? tr("We lead") : lead === "them" ? tr("They lead") : lead === "level" ? tr("Level") : tr("No data");
      const label = tr("{}: {} {}, {} {}", tr(SHORT[m.key] || m.label), us.name, fmtV(m.key, a), them.name, fmtV(m.key, b));
      return <div key={m.key} className={`cv-dgr${neutral ? " is-size" : ""}`}>
        <div className="cv-sl"><b>{tr(SHORT[m.key] || m.label)}</b><span>{tr(HINT[m.key] || "")}</span></div>
        <div className="cv-dgt" role="img" aria-label={label} title={label}>
          {a != null && b != null && <i className={`link l-${neutral ? "size" : lead}`} style={{ left: `${lo}%`, width: `${hi - lo}%` }} />}
          {b != null && <i className={`them${evCls(them, m.key)}`} style={{ left: `${x(b)}%` }} title={`${them.name}: ${fmtV(m.key, b)}${evNote(them, m.key)}`} />}
          {a != null && <i className={`us${evCls(us, m.key)}`} style={{ left: `${x(a)}%` }} title={`${us.name}: ${fmtV(m.key, a)}${evNote(us, m.key)}`} />}
          {a != null && <b className="v us" style={{ left: `${x(a)}%`, transform: edge(x(a)) }}>{fmtV(m.key, a)}</b>}
          {b != null && <b className="v them" style={{ left: `${x(b)}%`, transform: edge(x(b)) }}>{fmtV(m.key, b)}</b>}
        </div>
        <span className={`cv-verdict ${neutral ? (lead === "na" ? "na" : "level") : lead === "us" ? "ahead" : lead === "them" ? "behind" : lead === "level" ? "level" : "na"}`}>{word}</span>
      </div>;
    })}
    {reg.length > 0 && <div className="cv-reg">
      <div className="ct-label">{tr("Bank due-diligence file: what each side shows publicly")}</div>
      <div className="cv-reg-g">
        <span />{reg.map(([k, l]) => <span key={k} className="xs muted">{tr(l)}</span>)}
        {[us, them].map((c) => <FragRow key={c.key}><b className="small">{c.name}</b>{reg.map(([k, l]) => <CertTick key={k} c={c} k={k} label={l} />)}</FragRow>)}
      </div>
      <CertKey />
    </div>}
  </div>;
}
const FragRow = ({ children }: { children: React.ReactNode }) => <>{children}</>;

/* One certificate for one firm: filled tick = found valid in the public register; hollow tick = only named on their own pages;
   cross = a person checked the register and it is not there (or has expired); dash = nothing shown. */
export function CertTick({ c, k, label }: { c: Comp; k: string; label: string }) {
  const on = !!c.score?.reg?.[k], basis = c.score?.regBasis?.[k], chk = c.certCheck?.[k];
  const [cls, mark, says] = basis === "register"
    ? on ? ["on reg", "✓", tr("valid in the register (checked {})", chk?.checkedOn)] : ["off reg", "✗", chk?.status === "expired" ? tr("expired in the register") : tr("not found in the register (checked {})", chk?.checkedOn)]
    : basis === "page" ? ["on claim", "✓", tr("named on their own pages, not checked in the register")] : ["", "–", tr("not shown")];
  return <span className={`cv-tick ${cls}`} title={`${tr(label)}: ${says}`} aria-label={`${c.name}, ${tr(label)}: ${says}`}>{mark}</span>;
}
export const CertKey = () => <p className="xs muted cv-certkey"><span className="cv-tick on reg">✓</span>{tr("Valid in the public register")}<span className="cv-tick on claim">✓</span>{tr("Only named on their own pages")}
  <span className="cv-tick off reg">✗</span>{tr("Checked: not in the register")}<span className="cv-tick">–</span>{tr("Not shown")}. {tr("Hover a box for the date of the check.")}</p>;

/* ------------------------------------------------------------------ head-to-head: how often we meet a firm against how often we beat it */
type H2H = { met: number; won: number; lost: number; share: number; win_rate: number | null };
export function ThreatMatrix({ d, byKey }: { d: any; byKey: Record<string, Comp> }) {
  const h = d.headToHead; const min = h.min_decided as number;
  const rows = (Object.entries(h.by_competitor) as [string, H2H][]).filter(([k]) => byKey[k]);
  const decided = rows.filter(([, s]) => s.won + s.lost > 0);
  const undecided = rows.filter(([, s]) => s.won + s.lost === 0);
  const W = 640, H = 380, L = 48, R = 20, T = 30, B = 42;
  const mxShare = Math.max(0.2, ...rows.map(([, s]) => s.share)) * 1.1;
  const x = (v: number) => L + (v / mxShare) * (W - L - R), y = (v: number) => T + (1 - v) * (H - T - B);
  const midX = x(mxShare / 2), midY = y(0.5);
  return <div className="cv-tm">
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={tr("Threat matrix: share of our competitive deals across, our win rate up")}>
      <rect x={L} y={midY} width={midX - L} height={H - B - midY} className="q-rare" />
      <rect x={midX} y={midY} width={W - R - midX} height={H - B - midY} className="q-threat" />
      <text x={W - R - 6} y={H - B - 8} textAnchor="end" className="ql threat">{tr("Met often, rarely beaten: the real threat")}</text>
      <text x={W - R - 6} y={T - 14} textAnchor="end" className="ql">{tr("Met often, usually beaten")}</text>
      <text x={L + 6} y={H - B - 8} className="ql">{tr("Met rarely, hard to beat")}</text>
      <text x={L + 6} y={T - 14} className="ql">{tr("Met rarely, usually beaten")}</text>
      <line x1={L} x2={W - R} y1={midY} y2={midY} className="mid" /><line x1={midX} x2={midX} y1={T} y2={H - B} className="mid" />
      <line x1={L} x2={L} y1={T} y2={H - B} className="ax" /><line x1={L} x2={W - R} y1={H - B} y2={H - B} className="ax" />
      {[0, 0.5, 1].map((v) => <text key={v} x={L - 6} y={y(v) + 4} textAnchor="end" className="tk">{Math.round(v * 100)}%</text>)}
      {[0, mxShare / 2, mxShare].map((v, i) => <text key={i} x={x(v)} y={H - B + 16} textAnchor="middle" className="tk">{Math.round(v * 100)}%</text>)}
      <text x={(L + W - R) / 2} y={H - 6} textAnchor="middle" className="axl">{tr("Share of our competitive deals they appear in")}</text>
      <text transform={`translate(12 ${(T + H - B) / 2}) rotate(-90)`} textAnchor="middle" className="axl">{tr("Our win rate against them")}</text>
      {decided.map(([k, s]) => { const n = s.won + s.lost, ok = n >= min, r = 5 + Math.sqrt(s.met) * 2.2, cx = x(s.share), cy = y(s.won / n);
        const label = tr("{}: met in {} deals, won {} of {} decided", byKey[k].name, s.met, s.won, n);
        return <g key={k} className={ok ? "ok" : "thin"}><title>{label}</title>
          <circle cx={cx} cy={cy} r={r} /><text x={cx > W * 0.68 ? cx - r - 4 : cx + r + 4} y={cy + 4} textAnchor={cx > W * 0.68 ? "end" : "start"} className="nm">{byKey[k].name} <tspan className="n">n={n}</tspan></text></g>; })}
    </svg>
    <p className="xs muted">{tr("Hollow grey rings have fewer than {} decided deals: the position is a hint, not a finding. Circle size is how many deals we met them in.", min)}
      {undecided.length > 0 && " " + tr("Met, no outcome yet: {}.", undecided.map(([k]) => byKey[k].name).join(", "))}</p>
  </div>;
}

export function WinLossUnits({ d, byKey }: { d: any; byKey: Record<string, Comp> }) {
  const rows = (Object.entries(d.headToHead.by_competitor) as [string, H2H][]).filter(([k]) => byKey[k]).sort((a, b) => b[1].met - a[1].met);
  return <div className="cv-wl">
    <div className="cv-keys" aria-hidden="true"><span><i className="cv-u won" />{tr("Won")}</span><span><i className="cv-u lost" />{tr("Lost")}</span><span><i className="cv-u open" />{tr("Open or not known")}</span></div>
    {rows.map(([k, s]) => { const open = Math.max(0, s.met - s.won - s.lost);
      return <div key={k} className="cv-wlr" role="img" aria-label={tr("{}: {} won, {} lost, {} open", byKey[k].name, s.won, s.lost, open)}>
        <b className="small">{byKey[k].name}</b>
        <span className="cv-us">{Array.from({ length: s.won }, (_, i) => <i key={`w${i}`} className="cv-u won" />)}{Array.from({ length: s.lost }, (_, i) => <i key={`l${i}`} className="cv-u lost" />)}{Array.from({ length: open }, (_, i) => <i key={`o${i}`} className="cv-u open" />)}</span>
        <span className="xs muted">{s.won}–{s.lost}{open ? ` · ${tr("{} open", open)}` : ""}</span>
      </div>; })}
  </div>;
}
