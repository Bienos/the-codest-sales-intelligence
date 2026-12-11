import { useEffect, useState } from "react";
import { api } from "../api";
import { tr, useLanguage } from "../locale";
import { Err, Skeleton } from "../components/ui";

/* Market map, "Demand and supply" (CI v3 Phase 6.4): by sector and market, how many of your accounts show a buying signal of their own
   (demand) against how many tracked rivals have a recent case study there (supply), and the cells that may be white space. GET
   /api/competitors/segments (ri/market_segments.py). Database only. White space is always a hypothesis, shown with what weakens it. */

type Demand = { accounts: number; withSignal: number } | null;
type Cell = { region: string; demand: Demand; supply: { rivals: number; cases: number; names: string[] } };
type Row = { sector: string; label: string; cells: Cell[]; services: { service: string; cases: number }[]; ourProof: number };
type Against = { code: string; n?: number; of?: number };
type Ws = { sector: string; label: string; region: string; withSignal: number; accounts: number; rivals: number; rivalNames: string[]; ourProof: number; against: Against[] };
type Data = {
  demandDays: number; caseYears: number; withDemand: boolean; regions: { key: string; label: string }[]; serviceLabels: Record<string, string>;
  rows: Row[]; whiteSpace: Ws[]; coverage: { firmsTracked: number; firmsWithCases: number; cases: number; noCountry: number; noSector: number; undated: number; older: number; sinceYear: number };
};

const MIN_DEMAND = 3;

function against(a: Against): string {
  switch (a.code) {
    case "cases_partial": return tr("We have read case studies from only {} of {} tracked rivals.", a.n, a.of);
    case "cases_no_country": return tr("{} case studies name no client country, so some rivals may work here.", a.n);
    case "no_proof_of_ours": return tr("We have no proof asset of our own in this sector yet.");
    case "signal_not_need": return tr("A buying signal is a reason to look, not a confirmed need for outside engineering.");
    default: return a.code;
  }
}

function cellClass(c: Cell): string {
  const hot = c.demand?.withSignal ?? 0;
  if (hot >= MIN_DEMAND && c.supply.rivals <= 1 && c.region !== "other") return "ms-ws";
  if (hot >= MIN_DEMAND) return "ms-busy";
  if (hot > 0) return "ms-some";
  return c.supply.rivals ? "ms-supply" : "";
}

export default function MarketSegments() {
  useLanguage();
  const [d, setD] = useState<Data | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [allWs, setAllWs] = useState(false);
  useEffect(() => { api<Data>("/api/competitors/segments").then(setD, setErr); }, []);
  if (err) return <Err e={err} />;
  if (!d) return <Skeleton />;
  const used = d.regions.filter((r) => d.rows.some((row) => row.cells.some((c) => c.region === r.key && ((c.demand?.accounts ?? 0) > 0 || c.supply.rivals > 0))));
  const cov = d.coverage;
  const ws = allWs ? d.whiteSpace : d.whiteSpace.slice(0, 4);
  return <section className="ms">
    <p className="small muted">{d.withDemand
      ? tr("Demand: your accounts in the sector and market, and how many show a buying signal of their own in the last {} days. Supply: tracked rivals with a case study there since {}.", d.demandDays, cov.sinceYear)
      : tr("Supply only: tracked rivals with a case study in the sector and market since {}. Demand is shown to roles that can read accounts.", cov.sinceYear)}</p>

    {d.withDemand && <div className="card ms-wscard">
      <h3 className="ct-h2">{tr("Possible white space")}</h3>
      <p className="xs muted">{tr("At least {} of your accounts with a buying signal, and at most one rival with a case study there. A hypothesis to check, not a finding.", MIN_DEMAND)}</p>
      {d.whiteSpace.length === 0 ? <p className="small">{tr("No cell meets the bar yet.")}</p>
        : <ul className="ms-wslist">{ws.map((w) => <li key={w.sector + w.region}>
          <b>{tr(w.label)} · {tr(d.regions.find((r) => r.key === w.region)?.label || w.region)}</b>
          <p className="small">{tr("{} of {} accounts with a signal; rivals with a case study: {}", w.withSignal, w.accounts, w.rivals)}{w.rivalNames.length > 0 && ` (${w.rivalNames.join(", ")})`}</p>
          <p className="xs"><b>{tr("What weakens it:")}</b></p>
          <ul className="xs ms-against">{w.against.map((a) => <li key={a.code}>{against(a)}</li>)}</ul>
        </li>)}</ul>}
      {d.whiteSpace.length > 4 && <button type="button" className="ct-more" aria-expanded={allWs} onClick={() => setAllWs((v) => !v)}>
        {allWs ? tr("Show fewer") : tr("Show all {} cells", d.whiteSpace.length)}</button>}
    </div>}

    {d.rows.length === 0 ? <p className="muted">{tr("No account or case study has a known sector and market yet.")}</p>
      : <div className="ms-scroll" tabIndex={0} role="region" aria-label={tr("Demand and supply by sector and market")}>
        <table className="ms-table">
          <thead><tr><th scope="col">{tr("Sector")}</th>{used.map((r) => <th key={r.key} scope="col">{tr(r.label)}</th>)}</tr></thead>
          <tbody>{d.rows.map((row) => <tr key={row.sector}>
            <th scope="row"><span>{tr(row.label)}</span>
              {row.services.length > 0 && <span className="xs muted ms-svc">{tr("Rivals deliver: {}", row.services.slice(0, 3).map((s) => tr(d.serviceLabels[s.service] || s.service)).join(", "))}</span>}
              <span className="xs muted">{row.ourProof ? tr("Our proof assets: {}", row.ourProof) : tr("No proof asset of ours")}</span></th>
            {used.map((r) => {
              const c = row.cells.find((x) => x.region === r.key)!;
              const label = (d.withDemand ? tr("{} of {} accounts with a signal", c.demand?.withSignal ?? 0, c.demand?.accounts ?? 0) + "; " : "")
                + tr("Rivals with a case study: {}", c.supply.rivals) + (c.supply.names.length ? ` (${c.supply.names.join(", ")})` : "");
              return <td key={r.key} className={cellClass(c)} title={label}>
                {d.withDemand && <span className="ms-d" aria-hidden="true">{c.demand?.accounts ? <><b>{c.demand.withSignal}</b>/{c.demand.accounts}</> : "–"}</span>}
                <span className="ms-s" aria-hidden="true">{tr("Rivals: {}", c.supply.rivals)}</span>
                <span className="sr-only">{label}</span>
              </td>;
            })}
          </tr>)}</tbody>
        </table>
      </div>}
    {d.withDemand && <p className="xs ms-key" aria-hidden="true"><span className="ms-ws">{tr("Possible white space")}</span><span className="ms-busy">{tr("Demand, and two or more rivals")}</span>
      <span className="ms-some">{tr("Some demand")}</span><span className="ms-supply">{tr("Rivals only")}</span></p>}
    <p className="xs muted">{tr("Case studies read: {} from {} of {} tracked rivals. Left out: {} older than {}, {} with no sector; {} with no client country count only toward services. {} undated are kept.",
      cov.cases, cov.firmsWithCases, cov.firmsTracked, cov.older, cov.sinceYear, cov.noSector, cov.noCountry, cov.undated)}</p>
    <p className="xs muted">{tr("A rival with no case study in a cell may still work there. Demand by service is not known yet.")}</p>
  </section>;
}
