import { useEffect, useState } from "react";
import { api, post, upload } from "../api";
import { number, tr } from "../locale";
import { Skeleton } from "../components/ui";

/* Filed accounts (backend: ri/competitor_financials.py, CI v3 Phase 4). Every figure is read from the company's own filed annual statement,
   never estimated; a line the statement does not carry is shown as "not in the statement", never as zero. Polish statements are uploaded by a
   person (the court register's document viewer allows no automated reading); UK accounts come from Companies House. Reads only the database. */

type Fig = { value: string; amount: string; unit: string; periodEnd: string; derived: boolean; ref: string; excerpt?: string | null };
type Check = { check: string; ok: boolean; left?: string; right?: string };
type Filing = {
  id: number; entityId: number; scope: string; layout: string; standard: string; currency: string; unit: string; audit: string;
  status: "valid" | "review" | "superseded" | "rejected"; checks: Check[]; warnings: string[]; supersedes: number | null;
  periodStart: string | null; periodEnd: string; fullYear: boolean; preparedOn: string | null; filedOn: string | null;
  source: { kind: string; ref: string | null; url: string | null }; addedBy: string; review: { by: string | null; note: string | null };
  figures: Record<string, Record<string, Fig>>;
};
type Change = { pct: number | null; why?: string; basis?: string; years?: number; from?: string; to?: string };
type Point = {
  filingId: number; periodStart: string | null; periodEnd: string; fullYear: boolean; figures: Record<string, string>;
  yoy: Record<string, Change>; margins: Record<string, number | null>; restated: Record<string, { asFiled: string; asRestated: string }>;
};
type Entity = { id: number; jurisdiction: "PL" | "GB"; registryId: string; role: "main" | "group"; name: string | null; retired: boolean };
type RegFiling = { from?: string; to?: string; filed?: string; audit?: boolean };
type Fin = {
  entities: Entity[]; filings: Filing[]; register: { krs: string | null; awaitingUpload: RegFiling[] };
  series: { entityId: number; scope: string; currency: string; points: Point[]; cagr: { revenue: Change | null } }[];
};

const STATUS: Record<Filing["status"], string> = { valid: "Counts", review: "Waiting for review", superseded: "Replaced by a later filing", rejected: "Rejected" };
const COLS: [string, string][] = [["revenue", "Net sales"], ["operating_profit", "Operating profit"], ["net_profit", "Net profit"], ["employees_avg", "Average staff"]];
const RDF = "https://ekrs.ms.gov.pl/rdf/pd/search_df";

const LAYOUT: Record<string, string> = { inna: "full statement (annex 1)", mala: "small entity (annex 5)", mikro: "micro entity (annex 4)", skons: "consolidated (group)" };
const VARIANT: Record<string, string> = { RZiSPor: "costs by nature", RZiSKalk: "costs by function" };

/** "PL:inna/RZiSPor" -> "full statement (annex 1), costs by nature"; "GB:accounts-with-accounts-type-small" -> "UK accounts (small)". */
function layout(l: string): string {
  if (l.startsWith("GB:")) return `${tr("UK accounts")} (${l.slice(3).replace(/^accounts-with-accounts-type-/, "").replace(/-/g, " ")})`;
  const [a, v] = l.replace(/^PL:/, "").split("/");
  return [tr(LAYOUT[a] || a), v ? tr(VARIANT[v] || v) : ""].filter(Boolean).join(", ");
}
const unit = (u: string) => (u.startsWith("thousands of ") ? tr("thousands of {}", u.slice(13)) : u);
const amt = (s?: string | null) => (s == null ? null : number(Math.round(Number(s))));
const year = (p: { periodStart: string | null; periodEnd: string; fullYear: boolean }) =>
  p.fullYear && p.periodEnd.endsWith("-12-31") ? `FY${p.periodEnd.slice(0, 4)}` : `${p.periodStart ?? "?"} – ${p.periodEnd}`;
const company = (e?: Entity) => (e ? `${e.jurisdiction === "PL" ? "KRS" : tr("UK company")} ${e.registryId}` : "");

function Pct({ c }: { c?: Change }) {
  if (!c) return null;
  if (c.pct == null) return <span className="xs muted" title={c.why ? tr(c.why) : undefined} aria-label={c.why ? tr(c.why) : undefined}>–</span>;
  return <span className="xs" title={c.basis ? tr("Basis: {}", tr(c.basis)) : undefined}>{c.pct > 0 ? "+" : ""}{number(c.pct)}%</span>;
}

export default function CompetitorFinancials({ firm, canManage }: { firm: string; canManage: boolean }) {
  const [d, setD] = useState<Fin | { error: true } | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string; filing?: any } | null>(null);
  const load = () => api<Fin>(`/api/competitors/${firm}/financials`).then(setD).catch(() => setD({ error: true }));
  useEffect(() => { setD(null); setMsg(null); void load(); }, [firm]);   // eslint-disable-line react-hooks/exhaustive-deps

  const send = async (file?: File | null) => {
    if (!file) return;
    setBusy(true); setMsg(null);
    try {
      const r = await upload(`/api/competitors/${firm}/financials/upload`, file);
      setMsg({ ok: r.status === "valid", filing: r, text: r.duplicate ? tr("This statement was already read.")
        : r.status === "valid" ? tr("Read: {} figures, every sum adds up.", r.figures) : tr("Read, but it waits for review: {}", [...(r.checks || []).filter((c: Check) => !c.ok).map((c: Check) => c.check), ...(r.warnings || [])].join("; ")
          || tr("see the checks below")) });
      await load();
    } catch (e: any) { setMsg({ ok: false, text: e?.message || tr("Could not read this file.") }); }
    setBusy(false);
  };
  const decide = async (id: number, action: "accept" | "reject") => {
    const note = action === "reject" ? window.prompt(tr("Why is this filing rejected?")) : null;
    if (action === "reject" && note === null) return;
    setBusy(true);
    try { await post(`/api/competitors/financials/${id}/review`, { action, note: note || null }); await load(); }
    catch (e: any) { setMsg({ ok: false, text: e?.message || tr("Could not save the review.") }); }
    setBusy(false);
  };

  if (!d) return <div className="card"><h3 className="ct-h">{tr("Filed accounts")}</h3><Skeleton rows={2} /></div>;
  if ("error" in d) return <div className="card"><h3 className="ct-h">{tr("Filed accounts")}</h3><p className="small muted">{tr("Could not load the filed accounts.")}</p></div>;
  const ents = Object.fromEntries(d.entities.map((e) => [e.id, e]));
  const live = d.entities.filter((e) => !e.retired);
  return <div className="card ct-fin">
    <h3 className="ct-h">{tr("Filed accounts")}</h3>
    <p className="xs muted">{tr("Figures from the company's own filed annual statements, line by line. Nothing is estimated: a line the statement does not have stays empty. Change on the year is shown only between two full years of the same company and scope.")}</p>
    {live.length === 0 ? <p className="small muted">{tr("No registered company is recorded for this firm. Add its KRS or Companies House number to its profile.")}</p>
      : <div className="ct-chips">{live.map((e) => <span key={e.id} className={`ct-chip${e.role === "main" ? " t2" : " dim"}`}>
          {company(e)} · {e.role === "main" ? tr("their own company") : tr("group company")}</span>)}</div>}

    {d.series.map((s) => <div key={`${s.entityId}-${s.scope}-${s.currency}`} className="ct-scroll">
      <div className="ct-label">{company(ents[s.entityId])} · {tr(s.scope)} · {s.currency}
        {s.cagr.revenue?.pct != null && (s.cagr.revenue.years ?? 0) >= 2 && <span className="xs muted"> · {tr("net sales grew {}% a year over {} years", number(s.cagr.revenue.pct), s.cagr.revenue.years)}</span>}</div>
      <table className="ct-data"><thead><tr><th>{tr("Year")}</th>{COLS.map(([k, l]) => <th key={k}>{tr(l)}</th>)}</tr></thead><tbody>
        {[...s.points].reverse().map((p) => <tr key={p.filingId}><td className="small">{year(p)}</td>
          {COLS.map(([k]) => { const v = amt(p.figures[k]); const r = p.restated[k];
            return <td key={k} className="small">{v == null ? <span className="xs muted">{tr("not in the statement")}</span> : <><span className="num">{v}</span> <Pct c={p.yoy[k]} /></>}
              {p.margins[k] != null && <div className="xs muted">{tr("{}% of net sales", number(p.margins[k] as number))}</div>}
              {r && <div className="xs muted">{tr("year before restated: {} (filed as {})", amt(r.asRestated), amt(r.asFiled))}</div>}</td>; })}</tr>)}
      </tbody></table></div>)}

    {d.register.awaitingUpload.length > 0 && <div>
      <div className="ct-label">{tr("Filed with the court register, not read yet")}</div>
      <ul className="small">{d.register.awaitingUpload.map((g) => <li key={`${g.from}-${g.to}`}>
        {g.from} – {g.to}{g.filed ? ` · ${tr("filed {}", g.filed)}` : ""}{g.audit ? ` · ${tr("auditor's report filed")}` : ""}</li>)}</ul>
      <p className="xs muted">{tr("Download the structured statement (the XML file, not the PDF) from the register's document search for KRS {}, then upload it here.", d.register.krs)}{" "}
        <a href={RDF} target="_blank" rel="noopener noreferrer">{tr("Open the register's document search")}</a></p>
    </div>}

    {canManage && live.some((e) => e.jurisdiction === "PL") && <div className="ct-row">
      <label className="small">{tr("Upload a Polish annual statement (XML, signed XML or ZIP, up to 20 MB)")}{" "}
        <input type="file" accept=".xml,.xades,.zip,application/xml,application/zip" disabled={busy}
          onChange={(e) => { void send(e.target.files?.[0]); e.target.value = ""; }} /></label>
      {busy && <span className="xs muted">{tr("Reading…")}</span>}
    </div>}
    {msg && <p className={`small${msg.ok ? "" : " err"}`} role="status">{msg.text}</p>}

    {d.filings.length > 0 && <details className="ct-det"><summary>{tr("Every filing read ({})", d.filings.length)}</summary>
      {d.filings.map((f) => { const bad = f.checks.filter((c) => !c.ok);
        return <div key={f.id} className="ct-fin-f">
          <div className="ct-row spread"><b className="small">{year(f)} · {tr(f.scope)} · {company(ents[f.entityId])}</b>
            <span className={`ct-chip${f.status === "valid" ? " t2" : " dim"}`}>{tr(STATUS[f.status])}</span></div>
          <p className="xs muted">{[layout(f.layout), unit(f.unit), f.filedOn ? tr("filed {}", f.filedOn) : tr("filing date unknown"),
            f.audit === "audit_report_filed" ? tr("auditor's report filed") : tr("audit unknown"),
            f.source.kind === "upload" ? tr("uploaded by {} ({})", f.addedBy, f.source.ref) : tr("from Companies House")].join(" · ")}
            {f.source.url && <>{" · "}<a href={f.source.url} target="_blank" rel="noopener noreferrer">{tr("register")}</a></>}</p>
          <p className="xs">{bad.length === 0 ? tr("All {} sums add up.", f.checks.length)
            : tr("{} of {} sums do not add up: {}", bad.length, f.checks.length, bad.map((c) => `${c.check} (${c.left} ≠ ${c.right})`).join("; "))}</p>
          {f.warnings.length > 0 && <p className="xs muted">{f.warnings.join(" · ")}</p>}
          {f.review.by && <p className="xs muted">{tr("Reviewed by {}", f.review.by)}{f.review.note ? `: ${f.review.note}` : ""}</p>}
          {canManage && (f.status === "review" || f.status === "valid") && <div className="ct-row">
            {f.status === "review" && <button type="button" className="ct-addbtn" disabled={busy} onClick={() => void decide(f.id, "accept")}>{tr("Accept")}</button>}
            <button type="button" className="ct-addbtn" disabled={busy} onClick={() => void decide(f.id, "reject")}>{tr("Reject")}</button></div>}
        </div>; })}
    </details>}
  </div>;
}
