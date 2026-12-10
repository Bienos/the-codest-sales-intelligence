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
   - sources:  which source each check has for each firm, and switching one off with a reason (ri/competitor_sourceplan.py);
   - operations: coverage per source and the firms behind it, how each check ran, and what competitor work cost (ri/competitor_ops.py);
   - candidates: firms we do not track yet, found in what we already hold, to promote or reject (ri/competitor_discovery.py). */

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

export default function CompetitorOps({ part, canManage = false }: { part: "filings" | "identity" | "sources" | "operations" | "candidates"; canManage?: boolean }) {
  return <div className="ct">
    {part === "filings" && <Filings />}
    {part === "identity" && <Identity />}
    {part === "sources" && <Sources canManage={canManage} />}
    {part === "operations" && <Operations />}
    {part === "candidates" && <Candidates />}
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

/* ------------------------------------------------------------------ operations */
type CovCheck = { key: string; label: string; firms: number; covered: number; late: number; failing: number; partial: number; errors: number;
  newest: string | null; oldest: string | null; switchedOff: number };
type Attn = { key: string; name: string; tier: number; late: string[]; failing: string[]; partial: string[]; checkedAt: string | null };
type Run = { kind: string; check: string | null; label: string; done: number; failed: number; retrying: number; waiting: number; retried: number;
  typicalSeconds: number | null; slowestSeconds: number | null; lastDone: string | null; lastFailed: string | null; failing: boolean;
  error: string | null; errorClass: string | null; lastResult: Record<string, number> };
type Budget = { period: string; provider: string; unit: string | null; cap: number | null; gauge: number | null; reservedNow: number | null;
  charged: number; hiddenByCap: number | null; overCap: number | null; competitor: number };
type Use = { period: string; provider: string; operation: string; label: string; unit: string | null; calls: number; denied: number; settled: number;
  released: number; open: number; reserved: number; charged: number; aboveReserved: number };
type Ops = {
  coverage: { dataAsOf: string | null; checks: CovCheck[]; shared: { key: string; label: string; at: string | null; late: boolean; completeness: string | null }[];
    summary: { checked: number | null; neverChecked: number | null; withLateChecks: number | null; withFailingChecks: number | null };
    attention: Attn[]; attentionTotal: number };
  runs: { days: number; checks: Run[]; other: Run[] };
  spend: { months: string[]; budgets: Budget[]; uses: Use[] } | null;
};
const SERVICE: Record<string, string> = { anthropic: "AI reading", exa: "Web search" };
const secs = (s: number | null) => s == null ? "–" : s < 90 ? tr("{} s", Math.round(s)) : s < 5400 ? tr("{} min", Math.round(s / 60)) : tr("{} h", (s / 3600).toFixed(1));
const money = (v: number | null | undefined, unit: string | null) => v == null ? "–"
  : unit === "usd" ? `$${v.toFixed(2)}` : unit === "tokens" ? tr("{} tokens", number(Math.round(v))) : `${number(v)}${unit ? ` ${tr(unit)}` : ""}`;
const zero = (n: number) => n ? number(n) : <span className="muted">0</span>;

function Operations() {
  const [days, setDays] = useState<7 | 30>(30);
  const { d, err, reload } = useLoad<Ops>(`/api/competitors/operations?days=${days}`);
  if (err) return <Err e={err} onRetry={reload} />;
  if (!d) return <Skeleton rows={6} />;
  const { coverage: cov, runs } = d;
  const label = Object.fromEntries(cov.checks.map((c) => [c.key, c.label]));
  const chips = (keys: string[], what: string) => keys.length ? <div className="xs"><span className="muted">{tr(what)}:</span> {keys.map((k) => tr(label[k] ?? k)).join(", ")}</div> : null;
  return <>
    <div className="card"><h3 className="ct-h">{tr("Coverage per source")}</h3>
      <p className="xs muted">{cov.dataAsOf ? tr("From the competitor overview, built {}. A firm is late when a check has not read it within the check's interval; a source switched off by a person is not counted.", day(cov.dataAsOf))
        : tr("The competitor overview has not been built yet: nothing to show until the scheduler builds it.")}</p>
      {cov.summary.checked != null && <p className="small">{tr("{} firms read at least once, {} never read, {} with a late check, {} with a failing check.",
        cov.summary.checked, cov.summary.neverChecked ?? 0, cov.summary.withLateChecks ?? 0, cov.summary.withFailingChecks ?? 0)}</p>}
      {cov.checks.length > 0 && <div className="ct-scroll"><table className="ct-data ct-ops"><thead><tr><th>{tr("Which check")}</th><th>{tr("Firms it applies to")}</th><th>{tr("Read at least once")}</th>
        <th>{tr("Late")}</th><th>{tr("Failing")}</th><th>{tr("Read in part")}</th><th>{tr("Switched off")}</th><th>{tr("Oldest reading")}</th></tr></thead>
        <tbody>{cov.checks.map((c) => <tr key={c.key}><td className="small">{tr(c.label)}</td><td className="small">{number(c.firms)}</td>
          <td className="small">{number(c.covered)}</td><td className="small">{zero(c.late)}</td><td className="small">{zero(c.failing)}</td><td className="small">{zero(c.partial)}</td>
          <td className="small">{zero(c.switchedOff)}</td><td className="small ct-nw">{day(c.oldest)}</td></tr>)}
          {cov.shared.map((s) => <tr key={s.key}><td className="small">{tr(s.label)} <span className="xs muted">{tr("one reading for all firms")}</span></td>
            <td className="small" colSpan={2}>{s.at ? tr("read {}", day(s.at)) : <span className="muted">{tr("never read")}</span>}</td>
            <td className="small">{s.late ? tr("late") : <span className="muted">–</span>}</td><td className="small">{s.completeness === "failed" ? tr("failing") : <span className="muted">–</span>}</td>
            <td className="small">{s.completeness === "partial" ? tr("in part") : <span className="muted">–</span>}</td><td /><td /></tr>)}</tbody></table></div>}
    </div>

    <div className="card"><h3 className="ct-h">{tr("Firms that need a look ({})", cov.attentionTotal)}</h3>
      <p className="xs muted">{tr("Firms with a check that is late, failing or read only in part. Open the firm to see each check's last reading and error, or to check it now.")}</p>
      {cov.attention.length === 0 ? <p className="small muted">{tr("None.")}</p> : <div className="ct-scroll"><table className="ct-data ct-ops"><thead><tr><th>{tr("Rival")}</th><th>{tr("Which checks")}</th><th>{tr("Last read")}</th></tr></thead>
        <tbody>{cov.attention.map((f) => <tr key={f.key}><td className="small"><Link to={rival(f.key)}>{f.name}</Link> <span className="xs muted">T{f.tier}</span></td>
          <td>{chips(f.failing, "Failing")}{chips(f.late, "Late")}{chips(f.partial, "Read in part")}</td><td className="small ct-nw">{day(f.checkedAt)}</td></tr>)}</tbody></table></div>}
      {cov.attentionTotal > cov.attention.length && <p className="xs muted">{tr("Showing {} of {}.", cov.attention.length, cov.attentionTotal)}</p>}
    </div>

    <div className="card"><h3 className="ct-h">{tr("How the checks ran")}</h3>
      <div className="rh-tabs" role="group" aria-label={tr("Which days")}>{([7, 30] as const).map((n) =>
        <button key={n} type="button" aria-pressed={days === n} onClick={() => setDays(n)}>{tr("Last {} days", n)}</button>)}</div>
      <p className="xs muted">{tr("Each daily check is one job a day. A job that needed a retry counts once, with the time of its last attempt. A check that never ran shows no time: unknown, not zero.")}</p>
      <RunTable rows={runs.checks} />
      <h4 className="small">{tr("Other competitor work")}</h4>
      <RunTable rows={runs.other} />
    </div>

    {d.spend && <Spend s={d.spend} />}
  </>;
}

function RunTable({ rows }: { rows: Run[] }) {
  return <div className="ct-scroll"><table className="ct-data ct-ops"><thead><tr><th>{tr("What")}</th><th>{tr("Finished")}</th><th>{tr("Failed")}</th><th>{tr("Needed a retry")}</th>
    <th>{tr("Typical time")}</th><th>{tr("Slowest")}</th><th>{tr("Last finished")}</th><th>{tr("Problem")}</th></tr></thead>
    <tbody>{rows.map((r) => <tr key={`${r.kind}-${r.check ?? ""}`} className={r.failing ? "ct-run-failing" : undefined}>
      <td className="small">{tr(r.label)}{(r.waiting > 0 || r.retrying > 0) && <div className="xs muted">{[r.waiting ? tr("{} waiting or running", r.waiting) : "", r.retrying ? tr("{} to retry", r.retrying) : ""].filter(Boolean).join(" · ")}</div>}
        {Object.keys(r.lastResult).length > 0 && <div className="xs muted">{tr("Last run: {}", Object.entries(r.lastResult).map(([k, v]) => `${k.replace(/_/g, " ")} ${number(v)}`).join(" · "))}</div>}</td>
      <td className="small">{zero(r.done)}</td><td className="small">{zero(r.failed)}</td><td className="small">{zero(r.retried)}</td>
      <td className="small ct-nw">{secs(r.typicalSeconds)}</td><td className="small ct-nw">{secs(r.slowestSeconds)}</td>
      <td className="small ct-nw">{r.lastDone ? day(r.lastDone) : <span className="muted">{tr("not in this window")}</span>}</td>
      <td className="small">{r.failing ? <b>{tr("failing since {}", day(r.lastFailed))}</b> : r.failed ? tr("last failed {}", day(r.lastFailed)) : ""}
        {r.error && <div className="xs muted ct-err">{r.error}</div>}</td></tr>)}</tbody></table></div>;
}

function Spend({ s }: { s: NonNullable<Ops["spend"]> }) {
  return <div className="card"><h3 className="ct-h">{tr("What competitor work cost")}</h3>
    <p className="xs muted">{tr("From the budget ledger, this month and last. The gauge on the usage page stops at the limit; the full charge is the sum of what each call settled at, so both are shown and the difference is what the limit hid.")}</p>
    {s.budgets.length === 0 ? <p className="small muted">{tr("No limit set and nothing charged in these months.")}</p>
      : <div className="ct-scroll"><table className="ct-data ct-ops"><thead><tr><th>{tr("Month")}</th><th>{tr("Service")}</th><th>{tr("Limit")}</th><th>{tr("Gauge shows")}</th>
        <th>{tr("Charged in full")}</th><th>{tr("Hidden by the limit")}</th><th>{tr("Over the limit")}</th><th>{tr("Of which competitor work")}</th></tr></thead>
        <tbody>{s.budgets.map((b) => <tr key={`${b.period}-${b.provider}`}><td className="small ct-nw">{b.period}</td><td className="small">{tr(SERVICE[b.provider] ?? b.provider)}</td>
          <td className="small">{money(b.cap, b.unit)}</td><td className="small">{money(b.gauge, b.unit)}</td><td className="small">{money(b.charged, b.unit)}</td>
          <td className="small">{b.hiddenByCap ? <b>{money(b.hiddenByCap, b.unit)}</b> : money(b.hiddenByCap, b.unit)}</td>
          <td className="small">{b.overCap ? <b>{money(b.overCap, b.unit)}</b> : money(b.overCap, b.unit)}</td><td className="small">{money(b.competitor, b.unit)}</td></tr>)}</tbody></table></div>}
    <h4 className="small">{tr("Per use")}</h4>
    {s.uses.length === 0 ? <p className="small muted">{tr("No competitor call in these months.")}</p>
      : <div className="ct-scroll"><table className="ct-data ct-ops"><thead><tr><th>{tr("Month")}</th><th>{tr("What")}</th><th>{tr("Calls")}</th><th>{tr("Refused by the limit")}</th>
        <th>{tr("Reserved")}</th><th>{tr("Charged")}</th><th>{tr("Above the reservation")}</th><th>{tr("Not settled yet")}</th></tr></thead>
        <tbody>{s.uses.map((u) => <tr key={`${u.period}-${u.provider}-${u.operation}`}><td className="small ct-nw">{u.period}</td>
          <td className="small">{tr(u.label)} <span className="xs muted">{tr(SERVICE[u.provider] ?? u.provider)}</span></td>
          <td className="small">{number(u.calls)}{u.released > 0 && <div className="xs muted">{tr("{} released unused", u.released)}</div>}</td><td className="small">{zero(u.denied)}</td>
          <td className="small">{money(u.reserved, u.unit)}</td><td className="small">{money(u.charged, u.unit)}</td><td className="small">{money(u.aboveReserved, u.unit)}</td>
          <td className="small">{zero(u.open)}</td></tr>)}</tbody></table></div>}
  </div>;
}

/* ------------------------------------------------------------------ candidates (discovery) */
type Hit = { label: string; quote: string };
type Cand = { id: number; name: string; domain: string | null; country: string | null; status: string; reason: string | null; origin: string | null;
  competitorKey: string | null; seen: number; sources: string[]; sightings: { source: string; url: string | null; excerpt: string | null; seenAt: string }[];
  check: { url?: string; error?: string; service?: Hit[]; other?: Hit[] } | null; checkedAt: string | null; revisitAt: string | null; decidedBy: string | null };
type CandOut = { counts: Record<string, number>; total: number; items: Cand[]; universe: { tracked: number; max: number }; enabled: boolean;
  yield: { source: string; firms: number; first_found: number; qualified: number; review: number; rejected: number; promoted: number; known: number; no_website: number }[];
  recall: Recall;
  search: { period: string; cap: number; spent: number; reserved: number; on: boolean; searchesThisMonth: number; perRun: number;
    families: { family: string; queries: number; asked: number; runs: number; firms: number; useful: number; known: number; lastRunAt: string | null }[] } };
type RecallGroup = { reference: number; found: number; tier?: number | null; origin?: string | null };
type Recall = { reference: number; found: number; lanes: { source: string; measured: boolean; found: number | null }[]; byTier: RecallGroup[];
  byOrigin: RecallGroup[]; missed: { key: string; name: string; tier: number | null; origin: string }[]; missedTotal: number };
const pct = (n: number, of: number) => (of ? `${Math.round((100 * n) / of)}%` : "–");
const CAND_STATUS: [string, string][] = [["qualified", "Sells engineering services"], ["review", "To decide"], ["new", "Not checked yet"], ["rejected", "Rejected"],
  ["promoted", "Added to the tracker"], ["known", "Already tracked"]];
const CAND_SOURCE: Record<string, string> = { supplier_edges: "Supplier in our findings", vendor_intel: "Account vendor research", awards: "Public IT contracts", manual: "Added by a person", search: "Web search" };
const SEARCH_FAMILY: Record<string, string> = { custom_software: "Custom software, by country", dedicated_teams: "Dedicated teams, by country",
  banking_payments: "Banking and payments consultancies, by country", data_ai: "Data and AI services, by country",
  local_pl: "In Polish", local_de: "In German" };
const CAND_REASON: Record<string, string> = { no_website: "no website known yet", not_answering: "the site did not answer; tried again later", unreachable: "the site never answered",
  no_services_evidence: "the homepage says nothing about engineering services", other_business: "the homepage points to another business" };

function RecallCard({ r }: { r: Recall }) {
  const of = (g: RecallGroup) => tr("{} of {} ({})", g.found, g.reference, pct(g.found, g.reference));
  return <div className="card"><h3 className="ct-h">{tr("How much of the known market discovery finds")}</h3>
    <p className="xs muted">{tr("The firms people put in the tracker are the reference: a firm counts as found when a discovery source saw it by itself. Firms discovery added are left out. Well-known firms are easier to find, so this is an upper bound for smaller ones. A source that has not run yet is not measured.")}</p>
    {r.reference === 0 ? <p className="small muted">{tr("No tracked firms to measure against yet.")}</p> : <>
      <p className="small">{tr("Found {} of {} tracked firms ({}).", r.found, r.reference, pct(r.found, r.reference))}</p>
      <ul className="small">{r.lanes.map((l) => <li key={l.source}>{tr(CAND_SOURCE[l.source] ?? l.source)}: {l.measured && l.found !== null
        ? of({ found: l.found, reference: r.reference }) : <span className="muted">{tr("not measured: has not run yet")}</span>}</li>)}</ul>
      <p className="xs">{tr("By tier")}: {r.byTier.map((g) => `${g.tier ? tr("tier {}", g.tier) : tr("tier unknown")} ${of(g)}`).join(" · ")}</p>
      <p className="xs">{tr("By origin")}: {r.byOrigin.map((g) => `${g.origin ?? "–"} ${of(g)}`).join(" · ")}</p>
      {r.missedTotal > 0 && <details><summary className="small">{tr("Tracked firms no source has found yet ({})", r.missedTotal)}</summary>
        <p className="xs">{r.missed.map((m, i) => <span key={m.key}>{i > 0 && ", "}<Link to={rival(m.key)}>{m.name}</Link>{m.tier ? <span className="muted"> ({tr("tier {}", m.tier)})</span> : null}</span>)}
          {r.missedTotal > r.missed.length && <span className="muted"> {tr("and {} more", r.missedTotal - r.missed.length)}</span>}</p></details>}
    </>}
  </div>;
}

function Candidates() {
  const [status, setStatus] = useState<string | null>(null);
  const { d, err, reload } = useLoad<CandOut>(`/api/competitors/candidates?limit=200${status ? `&status=${status}` : ""}`);
  const [busy, setBusy] = useState<number | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [form, setForm] = useState<{ id: number; kind: "reject" | "website" | "promote"; text: string; origin: string } | null>(null);
  if (err) return <Err e={err} onRetry={reload} />;
  if (!d) return <Skeleton rows={6} />;
  const full = d.universe.tracked >= d.universe.max;
  const act = async (c: Cand, path: string, body: object) => {
    setBusy(c.id); setMsg(null);
    try { await post(path, body); setForm(null); reload(); }
    catch (e: any) { setMsg(`${c.name}: ${e?.message || tr("could not save")}`); }
    setBusy(null);
  };
  const submit = (c: Cand) => {
    if (!form) return;
    if (form.kind === "promote") void act(c, `/api/competitors/candidates/${c.id}/promote`, { origin: form.origin || null });
    else void act(c, `/api/competitors/candidates/${c.id}`, form.kind === "reject" ? { action: "reject", reason: form.text } : { action: "website", website: form.text });
  };
  const quotes = (hits: Hit[] | undefined, what: string) => hits?.length ? <div className="xs"><span className="muted">{tr(what)}:</span>
    {hits.map((h) => <div key={h.label}><b>{tr(h.label)}</b> <q>{h.quote}</q></div>)}</div> : null;
  return <>
    <div className="card"><h3 className="ct-h">{tr("Firms we do not track yet")}</h3>
      <p className="xs muted">{tr("Found in what we already hold: suppliers named in our findings, suppliers in account vendor research, and firms that won relevant public IT contracts more than once. Each firm's own homepage is read for free to see whether it sells engineering services; the phrases found are quoted. Nothing is added to the tracker without a person.")}</p>
      <p className="small">{tr("The tracker holds {} firms; its current limit is {}.", d.universe.tracked, d.universe.max)}{full ? ` ${tr("Raise RI_COMPETITOR_UNIVERSE_MAX to add more.")}` : ""}
        {!d.enabled && <span className="muted"> {tr("Discovery is switched off (RI_COMPETITOR_DISCOVERY).")}</span>}</p>
      <div className="rh-tabs ct-wrap" role="group" aria-label={tr("Which firms")}>
        <button type="button" aria-pressed={status === null} onClick={() => setStatus(null)}>{tr("All")} {Object.values(d.counts).reduce((a, b) => a + b, 0)}</button>
        {CAND_STATUS.map(([k, l]) => <button key={k} type="button" aria-pressed={status === k} onClick={() => setStatus(k)}>{tr(l)} {d.counts[k] ?? 0}</button>)}</div>
      {msg && <p className="small err" role="status">{msg}</p>}
      {d.items.length === 0 ? <p className="small muted">{tr("None.")}</p> : <div className="ct-scroll"><table className="ct-data ct-ops ct-cands"><thead><tr><th>{tr("Firm")}</th><th>{tr("Where we saw it")}</th>
        <th>{tr("What its homepage says")}</th><th /></tr></thead>
        <tbody>{d.items.map((c) => <tr key={c.id}>
          <td className="small"><b>{c.name}</b>{c.domain ? <div className="xs"><a href={`https://${c.domain}/`} target="_blank" rel="noopener noreferrer nofollow">{c.domain}</a></div> : null}
            <div className="xs muted">{[tr(CAND_STATUS.find(([k]) => k === c.status)?.[1] ?? c.status), c.country, c.reason ? tr(CAND_REASON[c.reason] ?? c.reason) : ""].filter(Boolean).join(" · ")}</div>
            {c.competitorKey && <div className="xs"><Link to={rival(c.competitorKey)}>{tr("Open in the tracker")}</Link></div>}</td>
          <td className="small">{c.sightings.map((s, i) => <div key={i} className="xs"><span className="muted">{tr(CAND_SOURCE[s.source] ?? s.source)}:</span> {s.excerpt}
            {s.url && <> · <a href={s.url} target="_blank" rel="noopener noreferrer nofollow">{tr("source")}</a></>}</div>)}
            {c.seen > c.sightings.length && <div className="xs muted">{tr("{} more", c.seen - c.sightings.length)}</div>}</td>
          <td className="small">{c.check?.error ? <span className="xs muted">{tr("did not answer ({})", c.check.error)}</span>
            : c.check ? <>{quotes(c.check.service, "Services")}{quotes(c.check.other, "Points elsewhere")}{!c.check.service?.length && !c.check.other?.length && <span className="xs muted">{tr("Nothing about engineering services.")}</span>}
              <div className="xs muted">{tr("read {}", day(c.checkedAt))}</div></> : <span className="xs muted">–</span>}</td>
          <td>{c.status !== "promoted" && c.status !== "known" && (form?.id === c.id
            ? <div className="ct-row">
                {form.kind === "promote" ? <select aria-label={tr("Where the firm is from")} value={form.origin} onChange={(e) => setForm({ ...form, origin: e.target.value })}>
                    <option value="">{tr("from its website")}{c.origin ? ` (${c.origin})` : ""}</option>{["PL", "UA", "EU", "US"].map((o) => <option key={o} value={o}>{o}</option>)}</select>
                  : <input aria-label={form.kind === "reject" ? tr("Why") : tr("Website")} placeholder={form.kind === "reject" ? tr("Why, e.g. a product company") : "https://"}
                      value={form.text} maxLength={300} onChange={(e) => setForm({ ...form, text: e.target.value })} />}
                <button type="button" disabled={busy === c.id || (form.kind === "reject" && form.text.trim().length < 3) || (form.kind === "website" && !form.text.trim())
                  || (form.kind === "promote" && !form.origin && !c.origin)} onClick={() => submit(c)}>{tr("Save")}</button>
                <button type="button" onClick={() => setForm(null)}>{tr("Cancel")}</button></div>
            : <div className="ct-row">
                {c.domain && <button type="button" className="ct-addbtn" disabled={full || busy === c.id} title={full ? tr("The tracker is at its limit") : undefined}
                  onClick={() => setForm({ id: c.id, kind: "promote", text: "", origin: "" })}>{tr("Add to the tracker")}</button>}
                {!c.domain && <button type="button" className="ct-addbtn" onClick={() => setForm({ id: c.id, kind: "website", text: "", origin: "" })}>{tr("Add its website")}</button>}
                {c.status !== "rejected" && <button type="button" className="ct-addbtn" onClick={() => setForm({ id: c.id, kind: "reject", text: "", origin: "" })}>{tr("Reject")}</button>}
              </div>)}</td></tr>)}</tbody></table></div>}
      {d.total > d.items.length && <p className="xs muted">{tr("Showing {} of {}.", d.items.length, d.total)}</p>}
    </div>
    <div className="card"><h3 className="ct-h">{tr("What each source found")}</h3>
      <p className="xs muted">{tr("Firms seen in each source, how many it found first, and what became of them. A source that keeps finding firms already tracked or rejected is worth less than one that finds new ones.")}</p>
      {d.yield.length === 0 ? <p className="small muted">{tr("Nothing found yet.")}</p> : <div className="ct-scroll"><table className="ct-data ct-ops"><thead><tr><th>{tr("Source")}</th><th>{tr("Firms")}</th>
        <th>{tr("Found first")}</th><th>{tr("Sells engineering services")}</th><th>{tr("To decide")}</th><th>{tr("Rejected")}</th><th>{tr("Added to the tracker")}</th><th>{tr("Already tracked")}</th><th>{tr("No website")}</th></tr></thead>
        <tbody>{d.yield.map((y) => <tr key={y.source}><td className="small">{tr(CAND_SOURCE[y.source] ?? y.source)}</td>{([y.firms, y.first_found, y.qualified, y.review, y.rejected, y.promoted, y.known, y.no_website]).map((n, i) =>
          <td key={i} className="small">{zero(n)}</td>)}</tr>)}</tbody></table></div>}
    </div>
    <RecallCard r={d.recall} />
    <div className="card"><h3 className="ct-h">{tr("Web search for new firms")}</h3>
      <p className="xs muted">{tr("Fixed searches for engineering service firms by service and country, in English, Polish and German, a few a day through Exa's low-cost search. Each company site found is checked on its homepage like the firms above. A search that finds nothing new is asked half as often. Where we searched is not taken as where a firm is.")}</p>
      <p className="small">{d.search.on
        ? tr("On: up to {} searches a day, within ${} a month for this search alone; {} searches and ${} this month.", d.search.perRun, d.search.cap.toFixed(2), d.search.searchesThisMonth, d.search.spent.toFixed(2))
        : tr("Off. It starts when RI_COMPETITOR_DISCOVERY_SEARCH_USD gives it a monthly budget of its own (it never uses the sales research budget).")}</p>
      {d.search.families.length > 0 && <div className="ct-scroll"><table className="ct-data ct-ops"><thead><tr><th>{tr("Searches")}</th><th>{tr("Queries")}</th>
        <th>{tr("Asked")}</th><th>{tr("Firms")}</th><th>{tr("Sells engineering services")}</th><th>{tr("Already tracked")}</th><th>{tr("Last asked")}</th></tr></thead>
        <tbody>{d.search.families.map((f) => <tr key={f.family}><td className="small">{tr(SEARCH_FAMILY[f.family] ?? f.family)}</td>
          {[f.queries, f.asked, f.firms, f.useful, f.known].map((n, i) => <td key={i} className="small">{zero(n)}</td>)}
          <td className="small">{day(f.lastRunAt)}</td></tr>)}</tbody></table></div>}
    </div>
  </>;
}
