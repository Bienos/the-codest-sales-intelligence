import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtDate, getToken, put } from "../api";
import { forgetSaved } from "../components/SaveSignal";
import { Err, Skeleton, safeHref } from "../components/ui";
import { kindName } from "../components/Signals";
import { getLanguage, tr } from "../locale";
import "../styles/saved-signals.css";

/* Saved signals (backend: ri/saved_signals.py, GET /api/saved-signals). The buying signals the team starred as important finds: one shared list,
   kept as the page showed each one when it was saved, so a find is still here after its window ends. Excel and CSV downloads. */

type Saved = {
  key: string; kind: "signal" | "tender" | "research"; organization_id: string; company: string; country: string | null;
  rule_id: string | null; rule_name: string | null; origin?: string | null; summary: string | null; summary_en: string | null; summary_pl: string | null; why: string | null;
  happened: string | null; evidence: { url?: string | null; source?: string | null; quote?: string | null };
  tender: { title?: string | null; deadline?: string | null; url?: string | null } | null; workbook?: string | null; next_step?: string | null;
  note: string | null; saved_at: string; saved_by: string | null;
};

async function download(path: string, name: string) {
  const t = getToken();
  const response = await fetch(path, { headers: t ? { Authorization: `Bearer ${t}` } : {} });
  if (!response.ok) throw new Error(await response.text());
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url; link.download = name; link.click();
  URL.revokeObjectURL(url);
}

function Item({ i, onGone, onNote }: { i: Saved; onGone: (key: string) => void; onNote: (key: string, note: string | null) => void }) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(i.note ?? "");
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const pl = getLanguage() === "pl";
  const what = (pl ? i.summary_pl ?? i.summary : i.summary_en ?? i.summary) ?? i.tender?.title ?? "";
  const href = safeHref(i.tender?.url ?? i.evidence.url);
  const run = async (job: () => Promise<void>) => { setBusy(true); setFailed(false); try { await job(); } catch { setFailed(true); } finally { setBusy(false); } };
  const saveNote = () => run(async () => { const r = await put<Saved>("/api/saved-signals", { key: i.key, note: draft }); onNote(i.key, r.note); setEditing(false); });
  const remove = () => run(async () => { await api(`/api/saved-signals?key=${encodeURIComponent(i.key)}`, { method: "DELETE" }); forgetSaved(i.key); onGone(i.key); });
  return <li className="card ssl-item">
    <h2 className="h-sub"><Link to={`/accounts/${i.organization_id}`}>{i.company}</Link></h2>
    <p className="ssl-meta">
      <b>{kindName({ rule_id: i.rule_id ?? "", origin: i.origin, label: i.rule_name }, i.rule_name)}</b>
      {i.happened && <span>{fmtDate(i.happened)}</span>}
      {i.country && <span>{i.country}</span>}
      {i.tender?.deadline && <span>{tr("Tender closes {}", fmtDate(i.tender.deadline))}</span>}
      {i.kind === "research" && <span>{i.workbook ? tr("From your research: {}", i.workbook) : tr("From your research")}</span>}
    </p>
    {what && <p className="ssl-what">{what}</p>}
    {i.why && <p className="ssl-why"><b>{tr("Why it matters")}</b> {i.why}</p>}
    {i.next_step && <p className="ssl-why"><b>{tr("Next step")}</b> {i.next_step}</p>}
    {!editing && i.note && <p className="ssl-note">{i.note}</p>}
    {editing && <div className="ssl-edit">
      <label className="small" htmlFor={`ssl-note-${i.key}`}>{tr("Note for the team")}</label>
      <textarea id={`ssl-note-${i.key}`} value={draft} maxLength={500} onChange={(e) => setDraft(e.target.value)} />
      <div className="ssl-edit-act">
        <button type="button" className="btn is-main" disabled={busy} onClick={() => void saveNote()}>{tr("Save note")}</button>
        <button type="button" className="btn" disabled={busy} onClick={() => { setEditing(false); setDraft(i.note ?? ""); }}>{tr("Cancel")}</button>
      </div>
    </div>}
    <p className="ssl-meta">{i.saved_by ? tr("Saved {} by {}", fmtDate(i.saved_at), i.saved_by) : tr("Saved {}", fmtDate(i.saved_at))}</p>
    <div className="ssl-act">
      {href && <a href={href} target="_blank" rel="noreferrer noopener">{i.evidence.source ? tr("Open source: {}", i.evidence.source) : tr("Open source")} ↗</a>}
      {!editing && <button type="button" className="ssl-link" disabled={busy} onClick={() => { setDraft(i.note ?? ""); setEditing(true); }}>{i.note ? tr("Edit note") : tr("Add a note")}</button>}
      {!asking
        ? <button type="button" className="ssl-link" disabled={busy} onClick={() => setAsking(true)}>{tr("Remove from saved")}</button>
        : <><span>{tr("Remove it from the team's list?")}</span>
          <button type="button" className="ssl-link" disabled={busy} onClick={() => void remove()}>{tr("Yes, remove")}</button>
          <button type="button" className="ssl-link" disabled={busy} onClick={() => setAsking(false)}>{tr("Keep")}</button></>}
      {failed && <span className="ssl-err" role="alert">{tr("Could not save. Try again.")}</span>}
    </div>
  </li>;
}

export default function SavedSignals() {
  const [items, setItems] = useState<Saved[] | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [retry, setRetry] = useState(0);
  const [busy, setBusy] = useState<"" | "xlsx" | "csv">("");
  const [exportFailed, setExportFailed] = useState(false);
  useEffect(() => {
    const request = new AbortController();
    setErr(null);
    api<{ items: Saved[] }>("/api/saved-signals", { signal: request.signal }).then((r) => setItems(r.items)).catch((e) => { if (!request.signal.aborted) setErr(e); });
    return () => request.abort();
  }, [retry]);
  const get = async (fmt: "xlsx" | "csv") => {
    setBusy(fmt); setExportFailed(false);
    try { await download(`/api/saved-signals.${fmt}`, `saved-signals.${fmt}`); } catch { setExportFailed(true); } finally { setBusy(""); }
  };
  return <div className="page">
    <div className="page-head"><div className="eyebrow">{tr("Buying signals")}</div><h1>{tr("Saved signals")}</h1></div>
    <p className="small muted mt-0 measure">{tr("The signals your team starred as important finds. They stay here after the signal's window ends, so nothing is lost. Everyone sees the same list, for the accounts they may see.")}</p>
    {err ? <Err e={err} onRetry={() => setRetry((n) => n + 1)} /> : !items ? <Skeleton /> : <>
      <div className="ssl-bar">
        <span className="ssl-count" role="status">{items.length === 1 ? tr("1 saved signal, newest first.") : tr("{} saved signals, newest first.", items.length)}</span>
        <button type="button" className="btn" disabled={!items.length || busy !== ""} onClick={() => void get("xlsx")}>{busy === "xlsx" ? tr("Preparing") : tr("Download Excel")}</button>
        <button type="button" className="btn" disabled={!items.length || busy !== ""} onClick={() => void get("csv")}>{busy === "csv" ? tr("Preparing") : tr("Download CSV")}</button>
        {exportFailed && <span className="ssl-err" role="alert">{tr("Could not prepare the file. Try again.")}</span>}
      </div>
      {items.length === 0
        ? <div className="empty"><b>{tr("Nothing saved yet")}</b>{tr("Open a company on Buying signals and press “Save this signal” under its evidence. It is kept here for the whole team.")}{" "}<Link to="/signals">{tr("Go to Buying signals")}</Link></div>
        : <ul className="ssl-list">{items.map((i) => <Item key={i.key} i={i}
          onGone={(key) => setItems((all) => (all ?? []).filter((x) => x.key !== key))}
          onNote={(key, note) => setItems((all) => (all ?? []).map((x) => (x.key === key ? { ...x, note } : x)))} />)}</ul>}
    </>}
  </div>;
}
