import { useEffect, useMemo, useState, type ChangeEvent } from "react";
import { Link } from "react-router-dom";
import { api, post, put } from "../api";
import { number, tr } from "../locale";
import { Err, Skeleton } from "../components/ui";
import "../styles/competitors.css";
import "../styles/competitors-v2.css";

/* The competitor tracker's operations in Administration (CI v3 Phases 2–4). Each part reads its own small endpoint, never the whole tracker:
   - filings:  annual statements filed with the court register but not uploaded, filings waiting for review, and one figure across firms
               (ri/competitor_financials.py);
   - identity: each rival's link to its company in the company graph (ri/competitor_identity.py);
   - sources:  which source each check has for each firm, and switching one off with a reason (ri/competitor_sourceplan.py). */

const rival = (key: string, tab = "facts") => `/competitors/rival/${key}?tab=${tab}`;
const day = (s?: string | null) => (s ? s.slice(0, 10) : "–");
const amount = (s?: string | null) => (s == null ? "–" : number(Math.round(Number(s))));
const RDF = "https://ekrs.ms.gov.pl/rdf/pd/search_df";

function useLoad<T>(path: string): { d: T | null; err: unknown; reload: () => void } {
  const [d, setD] = useState<T | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [n, setN] = useState(0);
  useEffect(() => { setErr(null); api<T>(path).then(setD).catch(setErr); }, [path, n]);
  return { d, err, reload: () => setN((x) => x + 1) };
}

export default function CompetitorOps({ part, canManage = false }: { part: "filings" | "identity" | "sources"; canManage?: boolean }) {
  return <div className="ct">
    {part === "filings" && <Filings />}
    {part === "identity" && <Identity />}
    {part === "sources" && <Sources canManage={canManage} />}
  </div>;
}

/* ------------------------------------------------------------------ filings */
type Queue = {
  awaitingUpload: { key: string; name: string; krs: string; periodStart: string | null; periodEnd: string; filedOn: string | null; auditReportFiled: boolean }[];
  total: number;
  inReview: { filingId: number; key: string; name: string; jurisdiction: string; registryId: string; periodStart: string | null; periodEnd: string; scope: string;
    failedChecks: number; warnings: string[]; addedBy: string; addedAt: string }[];
  uk: { companies: number; apiKey: boolean; note: string | null };
};
const PEER_METRICS: [string, string][] = [["revenue", "Net sales"], ["operating_profit", "Operating profit"], ["net_profit", "Net profit"],
  ["total_assets", "Total assets"], ["equity", "Equity"], ["employees_avg", "Average staff"]];

function Filings() {
  const { d, err, reload } = useLoad<Queue>("/api/competitors/financials/queue?limit=200");
  if (err) return <Err e={err} onRetry={reload} />;
  if (!d) return <Skeleton rows={4} />;
  const inReview = d.inReview ?? [];
  return <>
    <div className="card"><h3 className="ct-h">{tr("Filings waiting for review ({})", inReview.length)}</h3>
      <p className="xs muted">{tr("Read, but a sum did not add up, the period is not twelve months, or they are group accounts. Their figures count only once someone accepts them on the firm's page.")}</p>
      {inReview.length === 0 ? <p className="small muted">{tr("Nothing waiting.")}</p>
        : <div className="ct-scroll"><table className="ct-data"><thead><tr><th>{tr("Firm")}</th><th>{tr("Registered company")}</th><th>{tr("Period")}</th><th>{tr("Why it waits")}</th><th>{tr("Added")}</th></tr></thead>
          <tbody>{inReview.map((f) => <tr key={f.filingId}>
            <td><Link to={rival(f.key)}>{f.name}</Link></td><td className="small">{f.jurisdiction === "PL" ? "KRS" : tr("UK company")} {f.registryId} · {tr(f.scope)}</td>
            <td className="small ct-nw">{day(f.periodStart)} – {day(f.periodEnd)}</td>
            <td className="small">{[f.failedChecks ? tr("{} sums do not add up", f.failedChecks) : "", ...f.warnings].filter(Boolean).join(" · ") || "–"}</td>
            <td className="small ct-nw">{day(f.addedAt)} · {f.addedBy}</td></tr>)}</tbody></table></div>}
    </div>

    <div className="card"><h3 className="ct-h">{tr("Filed with the court register, not uploaded ({})", d.total)}</h3>
      <p className="xs muted">{tr("Statements the register lists for a firm's own company that nobody has uploaded. The register allows no automated download: open its document search, download the XML file (not the PDF) and upload it on the firm's page.")}{" "}
        <a href={RDF} target="_blank" rel="noopener noreferrer">{tr("Open the register's document search")}</a></p>
      {d.awaitingUpload.length === 0 ? <p className="small muted">{tr("Every statement the register lists has been read, or the register has not been checked yet.")}</p>
        : <div className="ct-scroll"><table className="ct-data"><thead><tr><th>{tr("Firm")}</th><th>KRS</th><th>{tr("Period")}</th><th>{tr("Filed")}</th><th>{tr("Auditor's report")}</th></tr></thead>
          <tbody>{d.awaitingUpload.map((a) => <tr key={`${a.key}-${a.periodEnd}`}>
            <td><Link to={rival(a.key)}>{a.name}</Link></td><td className="small">{a.krs}</td><td className="small ct-nw">{day(a.periodStart)} – {day(a.periodEnd)}</td>
            <td className="small ct-nw">{day(a.filedOn)}</td><td className="small">{a.auditReportFiled ? tr("filed") : tr("not listed")}</td></tr>)}</tbody></table></div>}
      {!d.uk.apiKey && d.uk.companies > 0 && <p className="xs muted">{tr("{} UK companies are recorded; their accounts are read only once COMPANIES_HOUSE_API_KEY is set.", d.uk.companies)}</p>}
    </div>
    <Peers />
  </>;
}

type PeerOut = {
  label: string; unit: string; year: number; distribution: { n: number; min: string; q1: string; median: string; q3: string; max: string } | null;
  items: { key: string; name: string; amount: string; periodEnd: string }[]; excluded: Record<string, number>;
  coverage: { withFigure: number; firmsWithCompanyInRegister: number }; method: string;
  internal?: { comparable: boolean; why: string[]; below: { peers: number; of: number } | null; period: string } | null;
};

function Peers() {
  const [q, setQ] = useState({ metric: "revenue", year: String(new Date().getFullYear() - 1), scope: "standalone", currency: "PLN" });
  const path = `/api/competitors/financials/peers?${new URLSearchParams(q).toString()}`;
  const { d, err, reload } = useLoad<PeerOut>(path);
  const years = useMemo(() => Array.from({ length: 6 }, (_, i) => String(new Date().getFullYear() - 1 - i)), []);
  const set = (k: keyof typeof q) => (e: ChangeEvent<HTMLSelectElement>) => setQ({ ...q, [k]: e.target.value });
  return <div className="card"><h3 className="ct-h">{tr("One figure across firms")}</h3>
    <p className="xs muted">{tr("From accepted full-year statements of each firm's own company: one statement per firm, no estimates, no currency conversion. Firms left out are counted with the reason.")}</p>
    <div className="ct-row">
      <select aria-label={tr("Figure")} value={q.metric} onChange={set("metric")}>{PEER_METRICS.map(([k, l]) => <option key={k} value={k}>{tr(l)}</option>)}</select>
      <select aria-label={tr("Year")} value={q.year} onChange={set("year")}>{years.map((y) => <option key={y} value={y}>{y}</option>)}</select>
      <select aria-label={tr("Scope")} value={q.scope} onChange={set("scope")}><option value="standalone">{tr("standalone")}</option><option value="consolidated">{tr("consolidated")}</option></select>
      <select aria-label={tr("Currency")} value={q.currency} onChange={set("currency")}><option value="PLN">PLN</option><option value="GBP">GBP</option></select>
    </div>
    {err ? <Err e={err} onRetry={reload} /> : !d ? <Skeleton rows={2} /> : <>
      <p className="small">{tr("{} of {} firms with a company in the register have this figure.", d.coverage.withFigure, d.coverage.firmsWithCompanyInRegister)}</p>
      {d.distribution && <dl className="ct-fin-dist">{(["min", "q1", "median", "q3", "max"] as const).map((k) =>
        <div key={k}><dt>{tr({ min: "Lowest", q1: "Lower quartile", median: "Median", q3: "Upper quartile", max: "Highest" }[k])}</dt><dd>{amount(d.distribution![k])} {d.unit}</dd></div>)}</dl>}
      {d.items.length > 0 && <div className="ct-scroll"><table className="ct-data"><thead><tr><th>{tr("Firm")}</th><th>{tr(d.label)}</th><th>{tr("Period end")}</th></tr></thead>
        <tbody>{[...d.items].sort((a, b) => Number(b.amount) - Number(a.amount)).map((i) => <tr key={i.key}>
          <td><Link to={rival(i.key)}>{i.name}</Link></td><td className="small">{amount(i.amount)} {d.unit}</td><td className="small ct-nw">{day(i.periodEnd)}</td></tr>)}</tbody></table></div>}
      {Object.keys(d.excluded).length > 0 && <p className="xs muted">{tr("Left out")}: {Object.entries(d.excluded).map(([why, n]) => `${tr(why)} (${n})`).join(" · ")}</p>}
      {d.internal && <p className="small">{d.internal.comparable && d.internal.below
        ? tr("Our confirmed figure ({}) is above {} of {} firms.", d.internal.period, d.internal.below.peers, d.internal.below.of)
        : tr("Our figure is not compared: {}", d.internal.why.map((w) => tr(w)).join("; "))}</p>}
    </>}
  </div>;
}

/* ------------------------------------------------------------------ identity */
type Org = { id: string; name: string; domain: string | null; country: string | null };
type IdFirm = { key: string; name: string; origin: string; url: string; status: "unlinked" | "linked" | "review" | "rejected"; reason: string | null;
  organization: Org | null; organizationHidden: boolean; candidates: Org[]; hiddenCandidates: number; checkedAt: string | null; linkedBy: string | null };
const ID_STATUS: [IdFirm["status"] | "all", string][] = [["review", "To decide"], ["unlinked", "No match"], ["linked", "Linked"], ["rejected", "Rejected"], ["all", "All"]];
const ID_REASON: Record<string, string> = {
  registry_number: "the registry number matched", exact_name_and_website: "the exact name matched a company with the firm's own website",
  name_only: "only the name matched", company_linked_to_another_firm: "that company is already linked to another firm", no_candidate: "no company matched",
  candidate: "a possible match", manual: "decided by a person",
};

function Identity() {
  const { d, err, reload } = useLoad<{ counts: Record<string, number>; firms: IdFirm[] }>("/api/competitors/identity");
  const [show, setShow] = useState<IdFirm["status"] | "all" | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  if (err) return <Err e={err} onRetry={reload} />;
  if (!d) return <Skeleton rows={4} />;
  const tab = show ?? (d.counts.review ? "review" : "all");
  const firms = d.firms.filter((f) => tab === "all" || f.status === tab);
  const decide = async (f: IdFirm, action: "link" | "reject" | "reset", org?: string) => {
    setBusy(f.key); setMsg(null);
    try { await post(`/api/competitors/${f.key}/identity`, { action, organization_id: org ?? null }); reload(); }
    catch (e: any) { setMsg(`${f.name}: ${e?.message || tr("could not save")}`); }
    setBusy(null);
  };
  const org = (o: Org) => <>{o.name}{o.domain ? <span className="xs muted"> · {o.domain}</span> : null}{o.country ? <span className="xs muted"> · {o.country}</span> : null}</>;
  return <div className="card"><h3 className="ct-h">{tr("Rivals and their companies")}</h3>
    <p className="xs muted">{tr("Each rival is linked to its company in our company graph only on a registry number, or an exact name with its own website. Anything weaker waits here for a person. A wrong link would mix a rival with an account, so when in doubt, reject: a rejected company is never proposed again.")}</p>
    <div className="rh-tabs" role="group" aria-label={tr("Which rivals")}>{ID_STATUS.map(([k, l]) => <button key={k} type="button" aria-pressed={tab === k} onClick={() => setShow(k)}>
      {tr(l)} {k === "all" ? d.firms.length : d.counts[k] ?? 0}</button>)}</div>
    {msg && <p className="small err" role="status">{msg}</p>}
    {firms.length === 0 ? <p className="small muted">{tr("None.")}</p> : <div className="ct-scroll"><table className="ct-data"><thead><tr><th>{tr("Rival")}</th><th>{tr("Status")}</th><th>{tr("Registered company")}</th><th /></tr></thead>
      <tbody>{firms.map((f) => <tr key={f.key}>
        <td><Link to={rival(f.key)}>{f.name}</Link><div className="xs muted">{f.origin} · {f.url.replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, "")}</div></td>
        <td className="small">{tr(ID_STATUS.find(([k]) => k === f.status)?.[1] ?? f.status)}<div className="xs muted">{f.reason ? tr(ID_REASON[f.reason] ?? f.reason.replace(/_/g, " ")) : ""}{f.linkedBy ? ` · ${f.linkedBy}` : ""}</div></td>
        <td className="small">{f.organization ? org(f.organization) : f.organizationHidden ? <span className="muted">{tr("a company you cannot see")}</span> : null}
          {f.candidates.map((c) => <div key={c.id} className="ct-row">{org(c)}
            <button type="button" className="ct-addbtn" disabled={busy === f.key} onClick={() => void decide(f, "link", c.id)}>{tr("This is the firm")}</button></div>)}
          {f.hiddenCandidates > 0 && <div className="xs muted">{tr("{} more candidates you cannot see", f.hiddenCandidates)}</div>}</td>
        <td><div className="ct-row">
          {(f.status === "review" || f.status === "linked") && <button type="button" className="ct-addbtn" disabled={busy === f.key} onClick={() => void decide(f, "reject")}>{tr("Not this firm")}</button>}
          {(f.status === "linked" || f.status === "rejected") && f.linkedBy && <button type="button" className="ct-addbtn" disabled={busy === f.key} onClick={() => void decide(f, "reset")}>{tr("Undo")}</button>}
        </div></td></tr>)}</tbody></table></div>}
  </div>;
}

/* ------------------------------------------------------------------ source plan */
type Cell = { status: "active" | "missing" | "not_applicable" | "blocked" | "unsupported"; reason: string | null; origin: "derived" | "override";
  setBy: string | null; setAt: string | null; lastSuccessAt: string | null; completeness: string | null; failures: number; retryAt: string | null };
type Plan = { checks: { key: string; label: string }[]; counts: Record<string, Record<Cell["status"], number>>;
  firms: { key: string; name: string; tier: number; origin: string; checks: Record<string, Cell> }[] };
const ST: Record<Cell["status"], [string, string]> = {
  active: ["●", "Has a source"], missing: ["○", "Source missing"], not_applicable: ["–", "Does not apply"], blocked: ["×", "Blocked"], unsupported: ["?", "No reader for it"],
};

function Sources({ canManage }: { canManage: boolean }) {
  const { d, err, reload } = useLoad<Plan>("/api/competitors/sources");
  const [only, setOnly] = useState<"" | Cell["status"]>("missing");
  const [pick, setPick] = useState<{ firm: string; name: string; check: string; label: string; cell: Cell } | null>(null);
  const [off, setOff] = useState({ status: "not_applicable", reason: "" });
  const [msg, setMsg] = useState<string | null>(null);
  if (err) return <Err e={err} onRetry={reload} />;
  if (!d) return <Skeleton rows={6} />;
  const firms = d.firms.filter((f) => !only || Object.values(f.checks).some((c) => c.status === only));
  const save = async (on: boolean) => {
    if (!pick) return;
    setMsg(null);
    try {
      if (on) await api(`/api/competitors/${pick.firm}/sources/${pick.check}`, { method: "DELETE" });
      else await put(`/api/competitors/${pick.firm}/sources/${pick.check}`, off);
      setPick(null); reload();
    } catch (e: any) { setMsg(e?.message || tr("Could not save.")); }
  };
  return <>
    <div className="card"><h3 className="ct-h">{tr("Where each check reads from")}</h3>
      <p className="xs muted">{tr("For every rival and every check: whether there is a source to read, and why not when there is none. A source switched off by a person is skipped by the checks and counted as switched off, not as missing.")}</p>
      <div className="ct-scroll"><table className="ct-data"><thead><tr><th>{tr("Which check")}</th>{(Object.keys(ST) as Cell["status"][]).map((s) => <th key={s}>{ST[s][0]} {tr(ST[s][1])}</th>)}</tr></thead>
        <tbody>{d.checks.map((c) => <tr key={c.key}><td className="small">{tr(c.label)}</td>{(Object.keys(ST) as Cell["status"][]).map((s) =>
          <td key={s} className="small">{d.counts[c.key]?.[s] || <span className="muted">0</span>}</td>)}</tr>)}</tbody></table></div>
    </div>
    <div className="card"><h3 className="ct-h">{tr("By rival")}</h3>
      <div className="ct-row"><label className="small">{tr("Show rivals with a check that is")}{" "}
        <select value={only} onChange={(e) => setOnly(e.target.value as typeof only)}><option value="">{tr("any")}</option>
          {(Object.keys(ST) as Cell["status"][]).map((s) => <option key={s} value={s}>{tr(ST[s][1])}</option>)}</select></label>
        <span className="xs muted">{tr("{} of {} rivals", firms.length, d.firms.length)}</span></div>
      <div className="ct-scroll"><table className="ct-data ct-plan"><thead><tr><th>{tr("Rival")}</th>{d.checks.map((c) => <th key={c.key} title={tr(c.label)}>{tr(c.label)}</th>)}</tr></thead>
        <tbody>{firms.map((f) => <tr key={f.key}><td className="small"><Link to={rival(f.key)}>{f.name}</Link> <span className="xs muted">T{f.tier}</span></td>
          {d.checks.map((c) => { const x = f.checks[c.key]; if (!x) return <td key={c.key} />;
            const title = [tr(ST[x.status][1]), x.reason ? tr(x.reason) : "", x.origin === "override" ? tr("set by {}", x.setBy) : "",
              x.lastSuccessAt ? tr("last read {}", day(x.lastSuccessAt)) : "", x.failures ? tr("{} failures in a row", x.failures) : ""].filter(Boolean).join(" · ");
            return <td key={c.key} className={`ct-plan-${x.status}${x.origin === "override" ? " set" : ""}`}>
              {canManage ? <button type="button" className="ct-plan-cell" title={title} aria-label={`${f.name}, ${tr(c.label)}: ${title}`}
                onClick={() => { setPick({ firm: f.key, name: f.name, check: c.key, label: c.label, cell: x }); setOff({ status: "not_applicable", reason: "" }); setMsg(null); }}>{ST[x.status][0]}</button>
                : <span title={title} aria-label={title}>{ST[x.status][0]}</span>}</td>; })}</tr>)}</tbody></table></div>
      {pick && <div className="card ct-plan-edit" role="dialog" aria-label={tr("Change a source")}>
        <b className="small">{pick.name} · {tr(pick.label)}</b>
        <p className="xs muted">{tr(ST[pick.cell.status][1])}{pick.cell.reason ? ` · ${tr(pick.cell.reason)}` : ""}{pick.cell.origin === "override" ? ` · ${tr("set by {}", pick.cell.setBy)}` : ""}</p>
        {pick.cell.origin === "override"
          ? <div className="ct-row"><button type="button" onClick={() => void save(true)}>{tr("Switch it back on")}</button><button type="button" onClick={() => setPick(null)}>{tr("Cancel")}</button></div>
          : <div className="ct-row">
            <select aria-label={tr("Why it is switched off")} value={off.status} onChange={(e) => setOff({ ...off, status: e.target.value })}>
              <option value="not_applicable">{tr("Does not apply")}</option><option value="blocked">{tr("Blocked")}</option><option value="unsupported">{tr("No reader for it")}</option></select>
            <input aria-label={tr("Reason")} placeholder={tr("Reason, e.g. the firm has no UK company")} value={off.reason} maxLength={300} onChange={(e) => setOff({ ...off, reason: e.target.value })} />
            <button type="button" disabled={off.reason.trim().length < 3} onClick={() => void save(false)}>{tr("Switch off")}</button>
            <button type="button" onClick={() => setPick(null)}>{tr("Cancel")}</button></div>}
        {msg && <p className="small err" role="status">{msg}</p>}
      </div>}
    </div>
  </>;
}
