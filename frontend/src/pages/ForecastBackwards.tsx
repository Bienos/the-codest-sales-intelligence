import { useState } from "react";
import { fmtDate } from "../api";
import { tr } from "../locale";
import { amount, money, share } from "./revenueFormat";
import { Badge } from "../components/ui";

/* Plan backwards (backend: ri/forecast/backwards.py). Type the clients a quarter needs; read off the deals each stage must see, the
   people outbound has to contact, and by when the first touch must happen. Same rates as the forecast; ranges are 8 in 10. The point
   figures are recomputed here as you type (the same sum as backwards.plan); the ranges scale with the number of clients. */

function sums(b: any, clients: number, conv: number[], rates: number[]) {
  const toWon = conv.map((_, i) => conv.slice(i).reduce((a, c) => a * c, 1));
  const inIdx = b.inbound.entry_index, outIdx = b.outbound.entry_index;
  const inbound = b.inbound.per_month * 3 * (toWon[inIdx] ?? 0);
  const fromIn = Math.min(clients, inbound), gap = Math.max(0, clients - fromIn);
  const perPerson = rates.reduce((a, c) => a * c, 1);
  const outDeals = gap === 0 ? 0 : toWon[outIdx] > 0 ? gap / toWon[outIdx] : Infinity;
  const people = outDeals === 0 ? 0 : perPerson > 0 ? outDeals / perPerson : Infinity;
  return { toWon, inbound, fromIn, gap, outDeals, people, stageDeals: toWon.map((t) => (t > 0 ? clients / t : Infinity)) };
}

const span = (lo: number | null | undefined, hi: number | null | undefined) =>
  lo == null || hi == null || !isFinite(lo) || !isFinite(hi) ? "–" : `${amount(lo, 0)}–${amount(hi, 0)}`;
const small = (v: number | null | undefined) => (v != null && isFinite(v) && v < 0.1 ? `${amount(v * 100)}%` : share(v));
const signedPct = (x: number) => `${x < 0 ? "−" : "+"}${Math.abs(Math.round(x * 100))}%`;

export function PlanBackwards({ b }: { b: any }) {
  const [clients, setClients] = useState(String(b.default_clients));
  const firstOpen = Math.max(0, b.quarters.findIndex((q: any) => !q.late));
  const [qi, setQi] = useState(firstOpen);
  const n = Math.max(0, Number(clients) || 0);
  const st = b.stages as any[];
  const conv = st.map((s) => s.conv);
  const rates = (b.outbound.rates as any[]).map((r) => r.used);
  const base = sums(b, n, conv, rates);
  const q = b.quarters[qi];
  const outIdx = b.outbound.entry_index, inIdx = b.inbound.entry_index;
  const thinLabel = b.prior_strength > 0 ? tr("mostly the prior") : tr("under {} deals", b.thin_below);
  const inQ = b.inbound.clients_per_quarter;
  const ppc = b.outbound.people_per_client;
  const peopleLo = ppc.low == null ? null : Math.max(0, n - (inQ.high ?? 0)) * ppc.low;
  const peopleHi = ppc.high == null ? null : Math.max(0, n - (inQ.low ?? 0)) * ppc.high;
  const rateName: Record<string, string> = { reply_rate: tr("Reply rate"), positive_share: tr("Positive share of replies"), deal_from_positive: tr("Positive reply becomes a deal") };

  const levers = [
    ...st.map((s, i) => ({ key: `st${i}`, label: i + 1 < st.length ? tr("{} to {}", s.name, st[i + 1].name) : tr("{} to won", s.name), now: s.conv as number })),
    ...(b.outbound.rates as any[]).map((r) => ({ key: r.key as string, label: rateName[r.key] || r.key, now: r.used as number })),
  ];
  const [lever, setLever] = useState(`st${st.length - 1}`);
  const lv = levers.find((l) => l.key === lever) ?? levers[0];
  const suggest = (now: number) => String(Math.round(Math.min(100, now * 110) * 10) / 10);
  const [to, setTo] = useState(lv ? suggest(lv.now) : "");
  const toRate = Math.min(1, Math.max(0, (Number(to) || 0) / 100));
  const moved = lv && lv.key.startsWith("st")
    ? sums(b, n, conv.map((c, j) => (`st${j}` === lv.key ? toRate : c)), rates)
    : sums(b, n, conv, (b.outbound.rates as any[]).map((r, j) => (r.key === lv?.key ? toRate : rates[j])));
  const change = base.people > 0 && isFinite(base.people) && isFinite(moved.people) ? moved.people / base.people - 1 : null;
  const tooWide = peopleLo != null && peopleHi != null && peopleLo > 0 && peopleHi / peopleLo > 10;

  return (
    <div className="fb">
      <p className="small muted mt-0">{tr("The forecast run in reverse: start from the clients a quarter needs and work back to the deals each stage must see and the people outbound has to contact. Same rates as the forecast. Ranges: 8 in 10 chance, from how many deals each rate rests on.")}</p>
      <div className="ff-pick">
        <label><span className="ct-lab">{tr("Clients needed")}</span>
          <input id="fb-clients" type="number" min="0" step="1" inputMode="numeric" value={clients} onChange={(e) => setClients(e.target.value)} /></label>
        <label><span className="ct-lab">{tr("Quarter")}</span>
          <select value={qi} onChange={(e) => setQi(+e.target.value)}>{b.quarters.map((x: any, i: number) => <option key={x.label} value={i}>{x.label}</option>)}</select></label>
      </div>

      <div className="fc-kv mt-2">
        <span><b>{amount(base.fromIn)}</b> {tr("from inbound at its current pace")}</span>
        <span><b>{amount(base.gap)}</b> {tr("left for outbound")}</span>
        <span><b>{isFinite(base.people) ? amount(base.people, 0) : "–"}</b> {tr("people to contact")} <span className="muted">({tooWide ? tr("range too wide to use: the rates rest on few deals") : span(peopleLo, peopleHi)})</span></span>
        {b.deal_value > 0 && <span><b>{money(n * b.deal_value)}</b> {tr("worth at the average deal ({})", b.currency)}</span>}
      </div>

      <h3 className="fc-h3">{tr("Start by")}</h3>
      {q && <p className="small mt-0">
        {tr("At the usual pace a deal takes about {} days from {} to won, so outbound's first touches for {} belong between {} and {} at the latest.", Math.round(b.outbound.cycle_days), b.outbound.entry_name, q.label, fmtDate(q.outbound_from), fmtDate(q.outbound_by))}
        {inIdx !== outIdx && <> {tr("Inbound deals have to be in {} by {}.", b.inbound.entry_name, fmtDate(q.inbound_by))}</>}
        {q.late && <> <Badge kind="warn">{tr("Too late for the usual pace")}</Badge></>}</p>}

      <h3 className="fc-h3">{tr("What each stage must see")}</h3>
      <div className="table-wrap" tabIndex={0} role="region" aria-label={tr("Deals each stage must see")}>
        <table className="fc-table"><thead><tr><th>{tr("Stage")}</th><th>{tr("Deals that must reach it")}</th><th>{tr("8 in 10 range")}</th>
          <th>{tr("Rate in use")}</th><th>{tr("Rate range")}</th><th>{tr("Deals behind the rate")}</th></tr></thead>
          <tbody>
            <tr><td><b>{tr("Won")}</b></td><td>{amount(n)}</td><td /><td /><td /><td /></tr>
            {[...st].reverse().map((s) => <tr key={s.id}>
              <td><b>{s.name}</b>{s.index < outIdx && <><br /><small className="muted">{tr("inbound only: outbound starts at {}", b.outbound.entry_name)}</small></>}</td>
              <td>{isFinite(base.stageDeals[s.index]) ? amount(base.stageDeals[s.index]) : "–"}</td>
              <td>{span(s.per_client.low == null ? null : n * s.per_client.low, s.per_client.high == null ? null : n * s.per_client.high)}</td>
              <td>{share(s.conv)}</td><td>{share(s.conv_range.low)}–{share(s.conv_range.high)}</td>
              <td>{s.decided}{s.thin && <> <Badge kind="warn">{thinLabel}</Badge></>}</td>
            </tr>)}
          </tbody></table>
      </div>

      <h3 className="fc-h3">{tr("Before the pipeline")}</h3>
      <div className="table-wrap" tabIndex={0} role="region" aria-label={tr("Outbound rates")}>
        <table className="fc-table"><thead><tr><th>{tr("Outbound step")}</th><th>{tr("Rate in use")}</th><th>{tr("Rate range")}</th><th>{tr("Behind the rate")}</th></tr></thead>
          <tbody>{(b.outbound.rates as any[]).map((r) => <tr key={r.key}><td>{rateName[r.key] || r.key}</td><td>{small(r.used)}</td>
            <td>{small(r.range.low)}–{small(r.range.high)}</td><td>{r.n}{r.thin && <> <Badge kind="warn">{thinLabel}</Badge></>}</td></tr>)}</tbody></table>
      </div>
      <p className="small muted">{tr("{} deals into {} need about {} people contacted: one deal for every {} people. Inbound brings about {} deals a month into {}.",
        amount(base.outDeals), b.outbound.entry_name, isFinite(base.people) ? amount(base.people, 0) : "–", amount(b.outbound.people_per_deal.point, 0), amount(b.inbound.per_month), b.inbound.entry_name)}</p>

      <h3 className="fc-h3">{tr("Levers: rates before volume")}</h3>
      {lv && <div className="ff-pick">
        <label><span className="ct-lab">{tr("Rate to move")}</span>
          <select value={lv.key} onChange={(e) => { const x = levers.find((l) => l.key === e.target.value); setLever(e.target.value); if (x) setTo(suggest(x.now)); }}>
            {levers.map((l) => <option key={l.key} value={l.key}>{l.label} ({small(l.now)})</option>)}</select></label>
        <label><span className="ct-lab">{tr("New rate, %")}</span>
          <input id="fb-lever" type="number" min="0" max="100" step="0.1" inputMode="decimal" value={to} onChange={(e) => setTo(e.target.value)} /></label>
      </div>}
      {lv && <div className="fc-kv mt-2">
        <span><b>{isFinite(moved.people) ? amount(moved.people, 0) : "–"}</b> {tr("people to contact instead of {}", isFinite(base.people) ? amount(base.people, 0) : "–")}</span>
        <span><b>{change == null ? "–" : signedPct(change)}</b> {tr("outbound volume")}</span>
        <span><b>{isFinite(moved.stageDeals[0]) ? amount(moved.stageDeals[0]) : "–"}</b> {tr("deals into {} instead of {}", st[0]?.name, isFinite(base.stageDeals[0]) ? amount(base.stageDeals[0]) : "–")}</span>
      </div>}
      <p className="small muted">{tr("In a chain of rates the same relative gain at any step cuts the volume by the same share. What differs is how hard each gain is to get and how much room a step has left: a narrow entry offer lifts the win rate, a tighter list lifts the reply rate.")}</p>

      <h3 className="fc-h3">{tr("Ours against the decks")} <Badge kind="warn">{tr("external, not ours")}</Badge></h3>
      <div className="table-wrap" tabIndex={0} role="region" aria-label={tr("Our rates against the decks' benchmarks")}>
        <table className="fc-table"><thead><tr><th>{tr("Step")}</th><th>{tr("Ours")}</th><th>{tr("Decks")}</th><th>{tr("Deals behind ours")}</th></tr></thead>
          <tbody>{(b.benchmarks.compare as any[]).map((c) => <tr key={c.key}><td>{c.label}<br /><small className="muted">{tr("decks: {}", tr(c.decks_label))}</small></td>
            <td>{small(c.ours)}</td><td>{small(c.decks)}</td><td>{c.decided}</td></tr>)}</tbody></table>
      </div>
      <p className="small muted">{tr("Benchmarks from the sales decks (other firms' figures) are shown for comparison only and never enter our rates. Where ours is well below, that step is where the work is.")}</p>
      <p className="small muted">{tr("Left out on purpose: deals already open (see the outlook above) and the luck of a single quarter on top of the rate ranges.")}</p>
    </div>
  );
}
