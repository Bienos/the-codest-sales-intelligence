import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtDate } from "../api";
import { tr } from "../locale";
import { Badge, Err, Skeleton, Tabs } from "../components/ui";

/* Renewals (backend: ri/renewals.py, GET /api/renewals and /api/renewals/incumbents). Public IT contracts from TED award notices, when they
   probably end, and who holds them now. */

const COUNTRY: Record<string, string> = { GB: "UK", DE: "Germany", AT: "Austria", CH: "Switzerland", SE: "Sweden", DK: "Denmark", NO: "Norway", FI: "Finland", PL: "Poland" };
const SIZE: Record<string, string> = { sme: "small or medium company", large: "large company" };
const endMonth = (d?: string | null) => (d ? fmtDate(d) : tr("unknown"));
const when = (m: number) => (m <= 0 ? tr("ends within a month") : m === 1 ? tr("about 1 month left") : tr("about {} months left", m));

export const IconRenewals = () => <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><path d="M20 11a8 8 0 1 0-2.3 5.7" /><path d="M20 5v6h-6" /></svg>;

export default function Renewals({ canAdd }: { canAdd: boolean }) {
  const [tab, setTab] = useState<"ending" | "winners">("ending");
  const [months, setMonths] = useState(12); const [country, setCountry] = useState(""); const [q, setQ] = useState(""); const [stated, setStated] = useState(false);
  const [retry, setRetry] = useState(0);
  const [loaded, setLoaded] = useState<{ tab: string; data: any } | null>(null); const [err, setErr] = useState<unknown>(null);
  const d = loaded && loaded.tab === tab ? loaded.data : null;           // data from the other tab is never drawn with this tab's layout
  useEffect(() => {
    const request = new AbortController();
    setErr(null); setLoaded(null);
    const p = new URLSearchParams(); if (country) p.set("country", country);
    const path = tab === "ending" ? (p.set("months", String(months)), q.trim() && p.set("q", q.trim()), stated && p.set("stated_only", "true"), `/api/renewals?${p}`) : `/api/renewals/incumbents?${p}`;
    const t = setTimeout(() => api(path, { signal: request.signal }).then((data) => setLoaded({ tab, data })).catch((error) => { if (!request.signal.aborted) setErr(error); }), q ? 300 : 0);
    return () => { clearTimeout(t); request.abort(); };
  }, [tab, months, country, q, stated, retry]);
  return (
    <>
      <div className="page-head"><div className="eyebrow">{tr("Work that comes round again")}</div><h1>{tr("Renewals")}</h1></div>
      <p className="small muted mt-0 measure">{tr("Public bodies award IT contracts for a fixed term, then usually buy again. Each card is an official award notice with the supplier who won. We add the contract length in the notice to the date the notice was sent to estimate when it ends. If the notice gives no length, we assume 3 years and label the date as an estimate. Source: TED, the EU's official tenders journal.")}</p>
      <Tabs label={tr("What to show")} items={[{ key: "ending", label: tr("Contracts ending") }, { key: "winners", label: tr("Current suppliers") }]} value={tab} onChange={(k) => setTab(k as "ending" | "winners")}>
      <div className="feedbar">
        {tab === "ending" && <input id="rn-q" aria-label={tr("Search buyer, subject or supplier")} placeholder={tr("Search buyer, subject or supplier")} value={q} onChange={(e) => setQ(e.target.value)} />}
        <select id="rn-country" aria-label={tr("Country")} value={country} onChange={(e) => setCountry(e.target.value)}><option value="">{tr("All our markets")}</option>{Object.entries(COUNTRY).map(([k, v]) => <option key={k} value={k}>{tr(v)}</option>)}</select>
        {tab === "ending" && <select id="rn-months" aria-label={tr("Ending within")} value={months} onChange={(e) => setMonths(Number(e.target.value))}>{[6, 12, 18, 24, 36].map((m) => <option key={m} value={m}>{tr("Ending within {} months", m)}</option>)}</select>}
        {tab === "ending" && <label className="small"><input id="rn-stated" type="checkbox" checked={stated} onChange={(e) => setStated(e.target.checked)} /> {tr("Only contracts with a stated length")}</label>}
      </div>
      <div className="first-results">
      {err ? <Err e={err} onRetry={() => setRetry((n) => n + 1)} /> : !d ? <Skeleton /> : tab === "ending" ? (
        <>
          <p className="small muted">{d.items.length === 0 ? (d.contracts_known > 0 ? tr("No contracts match these filters.") : "") : d.items.length === 1 ? tr("1 contract, ending soonest first.") : tr("{} contracts, ending soonest first.", d.items.length)}
            {" "}{d.contracts_known > 0 && tr("We hold {} IT contract awards since {}.", d.contracts_known.toLocaleString(), fmtDate(d.records_since))}</p>
          {d.contracts_known > 0 && d.items.length === 0 && <div className="empty">{tr("Try a longer time window or clear the country filter.")}</div>}
          {d.contracts_known === 0 && <div className="empty">{tr("We are still loading the contract history. It fills in over the next few hours, so check back later.")}</div>}
          <div className="stack">{d.items.map((r: any) => (
            <article key={r.notice_id} className="card">
              <h2 className="mt-2 mb-1 h-sub">{r.buyer_org_id ? <Link to={`/accounts/${r.buyer_org_id}`}>{r.buyer_name}</Link> : r.buyer_name ?? tr("Buyer not named in the notice")}</h2>
              <div className="row"><Badge kind={r.months_left <= 6 ? "warn" : "info"}>{when(r.months_left)}</Badge><Badge>{tr(COUNTRY[r.buyer_country] ?? r.buyer_country)}</Badge>
                {r.on_lists && <Badge kind="ok">On your lists</Badge>}<Badge kind={r.end_basis === "stated" ? "" : "warn"}>{r.end_basis === "stated" ? tr("Ends about {}", endMonth(r.expected_end)) : tr("Ends about {} (estimated)", endMonth(r.expected_end))}</Badge></div>
              <p className="mt-0 mb-2">{(r.title ?? "").replace(/^[^–]+ – [^–]+ – /, "")}</p>
              <p className="small muted m-0"><b>{tr("Current supplier:")}</b> {r.winners.length ? r.winners.join(", ") : tr("not named in the notice")}{r.winner_size ? ` (${tr(SIZE[r.winner_size] ?? r.winner_size)})` : ""}</p>
              <p className="small muted mt-1 mb-0">{tr("Notice sent {}", fmtDate(r.awarded_on))} · <a href={r.official_url} target="_blank" rel="noreferrer noopener">{tr("official notice")} ↗</a></p>
              {canAdd && r.buyer_name && !r.buyer_org_id && <Link className="btn mt-2" to={`/accounts?add=1&name=${encodeURIComponent(r.buyer_name)}`}>{tr("Add as account")}</Link>}
            </article>))}</div>
        </>
      ) : (
        <>
          <p className="small muted">{tr("Who won the most public IT contracts in our markets over the last three years. A supplier with many wins is a strong incumbent, and often a competitor or a partner worth knowing.")}</p>
          <div className="card table-wrap" tabIndex={0} role="region" aria-label={tr("Current suppliers")}><table className="cards"><thead><tr><th>{tr("Supplier")}</th><th>{tr("Contracts won")}</th><th>{tr("Countries")}</th><th>{tr("Latest win")}</th></tr></thead><tbody>
            {d.items.map((r: any) => <tr key={r.supplier}><td data-label={tr("Supplier")}>{r.supplier}{r.size && <div className="small muted">{tr(SIZE[r.size] ?? r.size)}</div>}</td><td data-label={tr("Contracts won")}>{r.awards}</td>
              <td className="small" data-label={tr("Countries")}>{r.countries.map((c: string) => tr(COUNTRY[c] ?? c)).join(", ")}</td><td className="small" data-label={tr("Latest win")}>{fmtDate(r.latest)}</td></tr>)}
            {d.items.length === 0 && <tr><td colSpan={4} className="muted">{tr("No suppliers yet. The contract history is still loading.")}</td></tr>}</tbody></table></div>
        </>
      )}
      </div>
      </Tabs>
    </>
  );
}
