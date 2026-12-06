import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtDate, post, put } from "../api";
import { number, tr } from "../locale";
import { Badge, Empty, Err, Skeleton } from "../components/ui";
import { GROUP } from "../components/ResearchLog";
import UspCheck, { UspBadge } from "../components/UspCheck";
import "../styles/forecast.css";
import "../styles/pilots.css";
import "../styles/research.css";
import "../styles/offer-matrix.css";

/* Offer matrix (backend: api/offer_matrix.py; LG 13–14). Candidate offers scored 1 to 5 by several people; strategic fit comes first, then
   the value from the other five. Averages, the spread and how many scored; each score's note and the research it cites. Plain arithmetic. */

const STATUS: Record<string, [string, string]> = { passes: ["Fits our strategy", "ok"], set_aside: ["Set aside: strategic fit under 3", "bad"],
  not_scored: ["Strategic fit not scored yet", "warn"] };
const fmt = (v: number | null | undefined) => (v == null ? "–" : number(Math.round(v * 10) / 10));

type Mine = Record<string, { score: number | null; note: string; evidence: any[] }>;

function Cell({ c }: { c: any }) {
  if (!c || c.n === 0) return <span className="muted">–</span>;
  return <span className={`om-cell${c.disagree ? " is-split" : ""}`}><b>{fmt(c.avg)}</b>
    <small>{c.n > 1 ? tr("spread {}", c.spread) : tr("one score")}</small>
    {c.disagree && <small className="om-split">{tr("Talk about it")}</small>}</span>;
}

function Scorer({ cand, criteria, onSaved }: { cand: any; criteria: any[]; onSaved: () => void }) {
  const init: Mine = Object.fromEntries(criteria.map((k: any) => [k.key, { score: cand.mine[k.key]?.score ?? null, note: cand.mine[k.key]?.note ?? "",
    evidence: cand.mine[k.key]?.evidence ?? [] }]));
  const [m, setM] = useState<Mine>(init);
  const [open, setOpen] = useState<string>("");
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<any[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const [saved, setSaved] = useState(false);
  useEffect(() => {
    if (!open) { setHits(null); return; }
    const c = new AbortController();
    const t = setTimeout(() => api(`/api/offer-matrix/quotes?q=${encodeURIComponent(q.trim())}`, { signal: c.signal }).then((x) => setHits(x.items)).catch(() => undefined), 250);
    return () => { clearTimeout(t); c.abort(); };
  }, [q, open]);
  const set = (k: string, v: Partial<Mine[string]>) => { setSaved(false); setM({ ...m, [k]: { ...m[k], ...v } }); };
  const save = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setErr(null);
    try {
      const scores = Object.fromEntries(Object.entries(m).filter(([k, v]) => v.score != null || cand.mine[k])
        .map(([k, v]) => [k, { score: v.score, note: v.note || null, evidence: v.evidence.map((x: any) => ({ conversation_id: x.conversation_id, question_key: x.question_key })) }]));
      await put(`/api/offer-matrix/candidates/${cand.id}/scores`, { scores });
      setSaved(true); onSaved();
    } catch (x) { setErr(x); } finally { setBusy(false); }
  };
  return <form className="om-score" onSubmit={save}>
    <h3>{tr("Your scores")}</h3>
    {criteria.map((k: any) => { const v = m[k.key]; return <fieldset key={k.key} className="om-crit">
      <legend><b>{tr(k.label)}</b> <small className="muted">{tr(k.hint)}</small></legend>
      <div className="om-pick" role="group" aria-label={tr(k.label)}>
        {[1, 2, 3, 4, 5].map((n) => <button key={n} type="button" className="chip" aria-pressed={v.score === n} onClick={() => set(k.key, { score: v.score === n ? null : n })}>{n}</button>)}
      </div>
      <label className="pl-field"><span>{tr("Why, in a sentence")}</span><input maxLength={600} value={v.note} onChange={(e) => set(k.key, { note: e.target.value })} /></label>
      {v.evidence.length > 0 && <ul className="om-ev">{v.evidence.map((x: any) => <li key={`${x.conversation_id}:${x.question_key}`}>
        <blockquote>{x.text ?? tr("An answer from an account you can no longer see")}</blockquote>
        <button type="button" className="ghost" onClick={() => set(k.key, { evidence: v.evidence.filter((y: any) => y !== x) })}>{tr("Remove")}</button></li>)}</ul>}
      {open === k.key ? <div className="om-cite">
        <label className="pl-field"><span>{tr("Cite what a buyer told us")}</span><input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={tr("Search the research")} /></label>
        {hits && (hits.length ? <ul className="om-hits">{hits.filter((h: any) => !v.evidence.some((x: any) => x.conversation_id === h.conversation_id && x.question_key === h.question_key))
          .map((h: any) => <li key={`${h.conversation_id}:${h.question_key}`}><button type="button" className="ghost" disabled={v.evidence.length >= 10}
            onClick={() => set(k.key, { evidence: [...v.evidence, h] })}>{tr("Cite")}</button>
            <span><q>{h.text}</q> <small className="muted">{[h.company, tr(GROUP[h.audience_group] ?? h.audience_group), h.held_at ? fmtDate(h.held_at) : null].filter(Boolean).join(" · ")}</small></span></li>)}</ul>
          : <p className="small muted m-0">{tr("No research answers with a quote or a value anchor yet.")} <Link to="/research/new">{tr("Log a conversation")}</Link></p>)}
        <button type="button" className="ghost" onClick={() => { setOpen(""); setQ(""); }}>{tr("Done")}</button>
      </div> : <button type="button" className="ghost" onClick={() => { setOpen(k.key); setQ(""); }}>{tr("Cite research")}</button>}
    </fieldset>; })}
    {err ? <Err e={err} /> : null}
    <div className="row gap-2"><button type="submit" disabled={busy}>{tr("Save my scores")}</button>{saved && <span className="small" role="status">{tr("Saved.")}</span>}</div>
  </form>;
}

function Detail({ cand, d, onSaved }: { cand: any; d: any; onSaved: () => void }) {
  return <div className="om-detail">
    <div className="om-scores">
      <h3>{tr("Everyone's scores")}</h3>
      {cand.scorers === 0 ? <p className="small muted m-0">{tr("Nobody has scored this yet.")}</p>
        : d.criteria.map((k: any) => { const c = cand.criteria[k.key]; return c.n === 0 ? null : <div key={k.key} className="om-who">
          <b>{tr(k.label)}</b>
          <ul>{c.scores.map((s: any) => <li key={s.scorer}><span className="om-n">{s.score}</span> <span>{s.name}{s.note ? `: ${s.note}` : ""}</span>
            {s.evidence.map((x: any) => <blockquote key={`${x.conversation_id}:${x.question_key}`}>{x.text}
              <small className="muted"> {[x.company, tr(GROUP[x.audience_group] ?? x.audience_group)].filter(Boolean).join(" · ")}</small></blockquote>)}
            {s.hidden > 0 && <small className="muted">{tr("Cited answers from accounts you cannot see: {}", s.hidden)}</small>}</li>)}</ul>
        </div>; })}
    </div>
    <Scorer key={cand.id + JSON.stringify(cand.mine)} cand={cand} criteria={d.criteria} onSaved={onSaved} />
  </div>;
}

export default function OfferMatrix() {
  const [d, setD] = useState<any>(null);
  const [err, setErr] = useState<unknown>(null);
  const [open, setOpen] = useState("");
  const [f, setF] = useState({ name: "", description: "", offer_key: "" });
  const [busy, setBusy] = useState(false);
  const load = () => api("/api/offer-matrix").then(setD).catch(setErr);
  useEffect(() => { void load(); }, []);
  const add = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setErr(null);
    try { const r = await post("/api/offer-matrix/candidates", { ...f, offer_key: f.offer_key || null }); setF({ name: "", description: "", offer_key: "" }); await load(); setOpen(r.id); }
    catch (x) { setErr(x); } finally { setBusy(false); }
  };
  const archive = async (id: string) => { setErr(null); try { await api(`/api/offer-matrix/candidates/${id}`, { method: "DELETE" }); await load(); } catch (x) { setErr(x); } };
  if (err && !d) return <Err e={err} />;
  if (!d) return <Skeleton rows={5} />;
  return <>
    <div className="page-head">
      <div className="eyebrow">{tr("Outreach")}</div>
      <h1>{tr("Offer matrix")}</h1>
      <p className="sub">{tr("Candidate offers, scored 1 to 5 by several people. Strategic fit comes first: an offer under 3 on it is set aside, whatever its other scores. Each score can cite what buyers told us in research. The USP check crosses each offer with research, tracked competitors and our case studies. It feeds the entry-offer workshop.")}</p>
    </div>
    {err ? <Err e={err} /> : null}
    {d.candidates.length === 0 ? <Empty title="No candidate offers yet">{tr("Add the offers you are weighing, then ask two or three colleagues to score them.")}</Empty>
      : <div className="table-wrap"><table className="fc-table om-table">
        <thead><tr><th scope="col">{tr("Offer")}</th>{d.criteria.map((k: any) => <th key={k.key} scope="col" title={tr(k.hint)}>{tr(k.label)}</th>)}
          <th scope="col">{tr("Value")}</th></tr></thead>
        <tbody>{d.candidates.map((c: any) => { const [st, sk] = STATUS[c.status]; return [
          <tr key={c.id} className={c.status === "set_aside" ? "is-aside" : ""}>
            <th scope="row"><button type="button" className="om-name" aria-expanded={open === c.id} onClick={() => setOpen(open === c.id ? "" : c.id)}>{c.name}</button>
              {c.offer_name && c.offer_name !== c.name && <small>{tr("Leads to {}", c.offer_name)}</small>}
              <span className="row gap-2"><Badge kind={sk}>{st}</Badge><small>{c.scorers === 1 ? tr("1 person scored") : tr("{} people scored", c.scorers)}</small></span>
              <UspBadge u={c.usp_check} /></th>
            {d.criteria.map((k: any) => <td key={k.key}><Cell c={c.criteria[k.key]} /></td>)}
            <td><b className="om-value">{fmt(c.value)}</b>{c.value != null && !c.value_complete && <small className="muted"> {tr("partial")}</small>}</td>
          </tr>,
          open === c.id ? <tr key={c.id + "-d"} className="om-open"><td colSpan={d.criteria.length + 2}>
            {c.description && <p className="m-0">{c.description}</p>}
            <p className="small m-0"><a href={`#usp-${c.id}`}>{tr("USP check")}: {tr("see below the table")}</a></p>
            <Detail cand={c} d={d} onSaved={load} />
            <button type="button" className="ghost" onClick={() => void archive(c.id)}>{tr("Take off the matrix")}</button>
          </td></tr> : null]; })}</tbody>
      </table></div>}
    {d.candidates.filter((c: any) => c.id === open).map((c: any) => <div key={c.id} id={`usp-${c.id}`}>
      <h2 className="rs-h2">{tr("USP check")}: {c.name}</h2>
      <UspCheck cand={c} onSaved={load} /></div>)}
    <form className="om-add" onSubmit={add}>
      <h2 className="rs-h2">{tr("Add a candidate offer")}</h2>
      <div className="om-add-row">
        <label className="pl-field"><span>{tr("Offer name")}</span><input required maxLength={120} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
        <label className="pl-field"><span>{tr("Linked to an offer (optional)")}</span><select value={f.offer_key} onChange={(e) => setF({ ...f, offer_key: e.target.value })}>
          <option value="">{tr("None")}</option>{d.offers.map((o: any) => <option key={o.key} value={o.key}>{o.name}</option>)}</select></label>
      </div>
      <label className="pl-field"><span>{tr("What it is, in a sentence")}</span><input maxLength={1000} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></label>
      <button type="submit" disabled={busy || !f.name.trim()}>{tr("Add")}</button>
    </form>
  </>;
}
