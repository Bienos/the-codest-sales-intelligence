import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtDate, post, put } from "../api";
import { tr } from "../locale";
import { Badge, Empty, Err, Skeleton, humanize } from "../components/ui";
import "../styles/pilots.css";
import "../styles/proof.css";

/* Proof library (backend: api/proof_library.py, ri/proof_library.py; build 14). Case studies indexed by segment, size, named system and
   the signals they answer. Wording for prospects comes only from the claims register, by claim id; the client is named only where the
   proof is cleared for clients. Marketing keeps it; sellers read it. The company page shows the two best-matched proofs (ProofFits). */

export const AUDIENCE: Record<string, [string, string]> = {
  external_approved: ["Cleared for clients", "ok"], limited_audience: ["Limited audience", "warn"], internal_only: ["Internal only", "info"],
  restricted: ["Restricted", "bad"] };
const USE: Record<string, string> = { usable: "Approved wording", clearance: "Needs clearance before use", unknown: "Not in the register" };

type Proof = any;
type Opts = { segments: { key: string; label: string }[]; size_bands: { key: string; label: string }[]; audiences: string[]; systems: string[];
  rules: { id: string; reason_code: string }[]; claims: { id: string; text: string | null; use: string }[] };

function Claims({ p }: { p: Proof }) {
  if (!p.claims?.length) return <p className="small muted m-0">{tr("No approved wording attached: describe the work in your own words, without numbers.")}</p>;
  return <ul className="pf-claims">{p.claims.map((c: any) => <li key={c.id}>
    {c.text ? <q>{c.text}</q> : <span className="muted">{tr(USE[c.use] ?? c.use)}</span>} <small className="muted">{c.id}</small></li>)}</ul>;
}

function Tags({ p }: { p: Proof }) {
  const tags = [...p.segments.map((s: any) => tr(s.label)), ...p.size_bands.map((s: any) => tr(s.label)), ...p.named_systems, ...p.trigger_rules];
  return tags.length ? <p className="pf-tags">{tags.map((t: string) => <span key={t} className="pf-tag">{t}</span>)}</p> : null;
}

function Card({ p, manage, onEdit, onWithdraw }: { p: Proof; manage: boolean; onEdit: () => void; onWithdraw: () => void }) {
  const [a, k] = AUDIENCE[p.audience] ?? [p.audience, ""];
  return <li className="pl-card pf-card">
    <div className="pl-card-head"><b>{p.title}</b><Badge kind={k}>{a}</Badge></div>
    <p className="small m-0">{p.client_name ? <>{tr("Client")}: <b>{p.client_name}</b>{!p.client_cleared && <span className="muted"> · {tr("not to be named to prospects")}</span>}</>
      : <span className="muted">{tr("Describe the work; do not name the client.")}</span>}
      {p.effective_date && <span className="muted"> · {fmtDate(p.effective_date)}</span>}</p>
    {p.internal_note && <p className="small m-0">{p.internal_note}</p>}
    <Tags p={p} />
    <Claims p={p} />
    {p.restrictions && <p className="small m-0"><b>{tr("Restrictions")}</b> {p.restrictions}</p>}
    {manage && p.status === "active" && <div className="row gap-2"><button type="button" className="ghost" onClick={onEdit}>{tr("Edit")}</button>
      <button type="button" className="ghost" onClick={onWithdraw}>{tr("Withdraw")}</button></div>}
  </li>;
}

const split = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean);

function Form({ opts, init, onDone }: { opts: Opts; init: Proof | null; onDone: (saved: boolean) => void }) {
  const [f, setF] = useState(() => ({
    title: init?.title ?? "", approved_audience: init?.audience ?? "internal_only", client_name: init?.client_name ?? "",
    approval_owner: init?.approval_owner ?? "", approved_by: init?.approved_by ?? "", segments: (init?.segments ?? []).map((s: any) => s.key) as string[],
    size_bands: (init?.size_bands ?? []).map((s: any) => s.key) as string[], systems: (init?.named_systems ?? []).join(", "),
    trigger_rules: (init?.trigger_rules ?? []) as string[], claim_ids: (init?.claims ?? []).map((c: any) => c.id) as string[],
    internal_note: init?.internal_note ?? "", source_doc: init?.source_doc ?? "", effective_date: init?.effective_date ?? "", restrictions: init?.restrictions ?? "" }));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const set = (k: string, v: unknown) => setF({ ...f, [k]: v });
  const toggle = (k: "segments" | "size_bands" | "trigger_rules" | "claim_ids", v: string) =>
    set(k, f[k].includes(v) ? f[k].filter((x) => x !== v) : [...f[k], v]);
  const save = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setErr(null);
    const body = { ...f, named_systems: split(f.systems), effective_date: f.effective_date || null, systems: undefined };
    try { if (init) await put(`/api/proof-library/${init.id}`, body); else await post("/api/proof-library", body); onDone(true); }
    catch (x) { setErr(x); } finally { setBusy(false); }
  };
  const ext = f.approved_audience === "external_approved";
  return <form className="pf-form pl-card" onSubmit={save}>
    <h2>{init ? tr("Edit the case study") : tr("Add a case study")}</h2>
    <label className="pl-field"><span>{tr("Title (internal)")}</span><input required maxLength={160} value={f.title} onChange={(e) => set("title", e.target.value)} /></label>
    <fieldset className="pf-set"><legend>{tr("Who may see it")}</legend>
      {opts.audiences.map((a) => <label key={a}><input type="radio" name="pf-aud" checked={f.approved_audience === a} onChange={() => set("approved_audience", a)} /> {tr(AUDIENCE[a][0])}</label>)}
    </fieldset>
    <div className="pf-grid">
      <label className="pl-field"><span>{tr("Client")}</span><input maxLength={160} value={f.client_name} onChange={(e) => set("client_name", e.target.value)} /></label>
      {ext && <label className="pl-field"><span>{tr("Approval owner")}</span><input required maxLength={160} value={f.approval_owner} onChange={(e) => set("approval_owner", e.target.value)} /></label>}
      {ext && <label className="pl-field"><span>{tr("Approved by")}</span><input required maxLength={160} value={f.approved_by} onChange={(e) => set("approved_by", e.target.value)} /></label>}
    </div>
    <fieldset className="pf-set"><legend>{tr("Segments it speaks to")}</legend>
      {opts.segments.map((s) => <label key={s.key}><input type="checkbox" checked={f.segments.includes(s.key)} onChange={() => toggle("segments", s.key)} /> {tr(s.label)}</label>)}
    </fieldset>
    <fieldset className="pf-set"><legend>{tr("Company size")}</legend>
      {opts.size_bands.map((s) => <label key={s.key}><input type="checkbox" checked={f.size_bands.includes(s.key)} onChange={() => toggle("size_bands", s.key)} /> {tr(s.label)}</label>)}
    </fieldset>
    <label className="pl-field"><span>{tr("Named systems, separated by commas")}</span>
      <input value={f.systems} maxLength={600} onChange={(e) => set("systems", e.target.value)} placeholder={tr("For example: Temenos, Mambu, SAP")} /></label>
    <details className="pf-rules"><summary>{tr("Signals it answers")} ({f.trigger_rules.length})</summary>
      <div className="pf-set pf-cols">{opts.rules.map((r) => <label key={r.id}><input type="checkbox" checked={f.trigger_rules.includes(r.id)} onChange={() => toggle("trigger_rules", r.id)} />
        {" "}<b>{r.id}</b> <small className="muted">{humanize(r.reason_code)}</small></label>)}</div>
    </details>
    <fieldset className="pf-set pf-col"><legend>{tr("Wording for prospects, from the claims register")}</legend>
      {opts.claims.map((c) => <label key={c.id}><input type="checkbox" checked={f.claim_ids.includes(c.id)} onChange={() => toggle("claim_ids", c.id)} />
        {" "}<b>{c.id}</b> {c.text ? <q>{c.text}</q> : <span className="muted">{tr(USE[c.use])}</span>}</label>)}
    </fieldset>
    <label className="pl-field"><span>{tr("What the work was, for our sellers")}</span>
      <textarea rows={3} maxLength={1000} value={f.internal_note} onChange={(e) => set("internal_note", e.target.value)} /></label>
    <div className="pf-grid">
      <label className="pl-field"><span>{tr("Source document")}</span><input maxLength={500} value={f.source_doc} onChange={(e) => set("source_doc", e.target.value)} /></label>
      <label className="pl-field"><span>{tr("Date of the work")}</span><input type="date" value={f.effective_date} onChange={(e) => set("effective_date", e.target.value)} /></label>
      <label className="pl-field"><span>{tr("Restrictions")}</span><input maxLength={500} value={f.restrictions} onChange={(e) => set("restrictions", e.target.value)} /></label>
    </div>
    {err ? <Err e={err} /> : null}
    <div className="row gap-2"><button type="submit" className="primary" disabled={busy}>{tr("Save")}</button>
      <button type="button" disabled={busy} onClick={() => onDone(false)}>{tr("Cancel")}</button></div>
  </form>;
}

export default function ProofLibrary() {
  const [d, setD] = useState<any>(null);
  const [err, setErr] = useState<unknown>(null);
  const [flt, setFlt] = useState({ segment: "", size: "", rule: "", system: "", q: "", withdrawn: false });
  const [edit, setEdit] = useState<Proof | "new" | null>(null);
  const [n, setN] = useState(0);
  useEffect(() => {
    const c = new AbortController();
    const qs = new URLSearchParams(Object.entries(flt).filter(([, v]) => v).map(([k, v]) => [k, String(v)]));
    const t = setTimeout(() => api(`/api/proof-library?${qs}`, { signal: c.signal }).then((x) => { setD(x); setErr(null); }).catch((e) => { if (!c.signal.aborted) setErr(e); }), 150);
    return () => { clearTimeout(t); c.abort(); };
  }, [flt, n]);
  const withdraw = async (p: Proof) => {
    if (!window.confirm(tr("Withdraw “{}”? It will no longer be suggested.", p.title))) return;
    try { await post(`/api/proof-library/${p.id}/withdraw`); setN(n + 1); } catch (e) { setErr(e); }
  };
  const set = (k: string, v: unknown) => setFlt({ ...flt, [k]: v });
  const filtered = Object.entries(flt).some(([k, v]) => v && k !== "withdrawn");
  return <>
    <div className="page-head row spread end">
      <div>
        <div className="eyebrow">{tr("Outreach")}</div>
        <h1>{tr("Proof library")}</h1>
        <p className="sub">{tr("Case studies, found by segment, company size, named system and the signals they answer. Each company page shows the two that fit best. Wording for prospects comes only from the claims register.")}</p>
      </div>
      {d?.can_manage && !edit && <button type="button" className="btn primary" onClick={() => setEdit("new")}>{tr("Add a case study")}</button>}
    </div>
    {edit && d && <Form opts={d.options} init={edit === "new" ? null : edit} onDone={(saved) => { setEdit(null); if (saved) setN(n + 1); }} />}
    {err ? <Err e={err} /> : !d ? <Skeleton rows={3} /> : <>
      {d.total > 0 && <div className="pf-filters" role="search">
        <label className="pl-field"><span>{tr("Search")}</span><input type="search" value={flt.q} maxLength={80} onChange={(e) => set("q", e.target.value)} /></label>
        <label className="pl-field"><span>{tr("Segment")}</span><select value={flt.segment} onChange={(e) => set("segment", e.target.value)}>
          <option value="">{tr("Any")}</option>{d.options.segments.map((s: any) => <option key={s.key} value={s.key}>{tr(s.label)}</option>)}</select></label>
        <label className="pl-field"><span>{tr("Company size")}</span><select value={flt.size} onChange={(e) => set("size", e.target.value)}>
          <option value="">{tr("Any")}</option>{d.options.size_bands.map((s: any) => <option key={s.key} value={s.key}>{tr(s.label)}</option>)}</select></label>
        <label className="pl-field"><span>{tr("Named system")}</span><select value={flt.system} onChange={(e) => set("system", e.target.value)}>
          <option value="">{tr("Any")}</option>{d.options.systems.map((s: string) => <option key={s} value={s}>{s}</option>)}</select></label>
        <label className="pl-field"><span>{tr("Signal")}</span><select value={flt.rule} onChange={(e) => set("rule", e.target.value)}>
          <option value="">{tr("Any")}</option>{d.options.rules.map((r: any) => <option key={r.id} value={r.id}>{r.id} · {humanize(r.reason_code)}</option>)}</select></label>
        {d.can_manage && <label className="pf-check"><input type="checkbox" checked={flt.withdrawn} onChange={(e) => set("withdrawn", e.target.checked)} /> {tr("Withdrawn")}</label>}
      </div>}
      {d.total === 0 ? <Empty title="No case studies yet">{d.can_manage ? tr("Add the first one: what the work was, who may see it and which segments, systems and signals it speaks to.")
        : tr("Marketing adds them here. Until then, company pages show no proof.")}</Empty>
        : d.items.length === 0 ? <Empty title={filtered ? "Nothing matches these filters" : "Nothing here"} />
        : <ul className="pl-list pf-list" aria-label={tr("Case studies")}>{d.items.map((p: Proof) =>
          <Card key={p.id} p={p} manage={d.can_manage} onEdit={() => { setEdit(p); window.scrollTo({ top: 0 }); }} onWithdraw={() => void withdraw(p)} />)}</ul>}
    </>}
  </>;
}

const WHY: Record<string, (w: any) => string> = {
  trigger: (w) => tr("answers {}", `${w.rule_id} ${humanize(w.reason_code).toLowerCase()}`), system: (w) => tr("same system: {}", w.name), segment: (w) => tr(w.label), size: (w) => tr(w.label) };

/** The two best-matched proofs on a company page (``proofs`` of /api/accounts/{id}). */
export function ProofFits({ proofs }: { proofs: { items: Proof[]; library_size: number } | null | undefined }) {
  if (!proofs) return null;
  return <section className="pf-fits" aria-labelledby="pf-h">
    <div className="pf-fits-head"><h2 id="pf-h">{tr("Proof that fits")}</h2><Link className="small" to="/proof">{tr("Proof library")}</Link></div>
    {proofs.items.length === 0 ? <p className="small muted m-0">{proofs.library_size === 0 ? tr("No case studies in the library yet.")
      : tr("None of our {} case studies matches their segment, signals or systems.", String(proofs.library_size))}</p>
      : <ul className="pf-fit-list">{proofs.items.map((p) => { const [a, k] = AUDIENCE[p.audience] ?? [p.audience, ""];
        return <li key={p.id}>
          <div className="row gap-2 spread"><b>{p.title}</b><Badge kind={k}>{a}</Badge></div>
          <p className="small m-0">{p.client_name ? <>{tr("Client")}: <b>{p.client_name}</b></> : <span className="muted">{tr("Describe the work; do not name the client.")}</span>}</p>
          <p className="pf-why">{tr("Fits")}: {p.why.map((w: any) => WHY[w.kind](w)).join(" · ")}</p>
          {p.claims?.some((c: any) => c.text) && <p className="small m-0">{p.claims.filter((c: any) => c.text).map((c: any) => <q key={c.id}>{c.text}</q>)}</p>}
        </li>; })}</ul>}
  </section>;
}
