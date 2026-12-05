import { FormEvent, useState } from "react";
import { fmtDate, post, put } from "../api";
import { tr } from "../locale";
import { Err } from "./ui";

/* What a reply asks for (build 8, backend: ri/reply_sorter.py). The sorter labels each reply by fixed rules, then Claude Haiku; the seller
   can change the label here, and a label a person set is never changed again by the sorter. "Not now" comes back on Today on its date.
   The note to Pipedrive is only proposed: it is written once someone approves it. */

export type ReplyLabel = { label: string; source: "person" | "model" | "rule"; revive_on: string | null; note: string | null; by: string | null };

export const REPLY_LABELS: [string, string][] = [["interested", "Interested"], ["not_now", "Not now"], ["no", "No"], ["wrong_person", "Wrong person"],
  ["out_of_office", "Out of office"], ["unsure", "Unsure"]];

function provenance(l: ReplyLabel | null): string {
  if (!l) return tr("The sorter has not read it yet.");
  if (l.source === "person") return l.by ? tr("Set by {}.", l.by) : tr("Set by a person.");
  if (l.source === "model") return l.note ? tr("Sorted by AI: {}", l.note) : tr("Sorted by AI.");
  return tr("Sorted by a fixed rule.");
}

export function ReplySort({ activityId, label, canNote }: { activityId: string; label: ReplyLabel | null | undefined; canNote: boolean }) {
  const [cur, setCur] = useState<ReplyLabel | null>(label ?? null);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [noting, setNoting] = useState(false);
  const [why, setWhy] = useState("");
  const [sent, setSent] = useState(false);
  const save = async (v: string) => {
    setErr(null); setBusy(true);
    try {
      const r = await put(`/api/replies/${encodeURIComponent(activityId)}/label`, { label: v || null });
      setCur(v ? { label: v, source: "person", revive_on: r.revive_on ?? null, note: null, by: tr("you") } : null);
    } catch (x) { setErr(x); } finally { setBusy(false); }
  };
  const note = async (e: FormEvent) => {
    e.preventDefault(); setErr(null); setBusy(true);
    try { await post(`/api/replies/${encodeURIComponent(activityId)}/pipedrive-note`, { justification: why.trim() }); setSent(true); setNoting(false); }
    catch (x) { setErr(x); } finally { setBusy(false); }
  };
  return <div className="rs-sort">
    <div className="rs-sort-row">
      <label className="rs-sort-pick"><span>{tr("What the reply asks for")}</span>
        <select value={cur?.label ?? ""} disabled={busy} onChange={(e) => void save(e.target.value)}>
          <option value="">{tr("Not labelled")}</option>
          {REPLY_LABELS.map(([k, l]) => <option key={k} value={k}>{tr(l)}</option>)}</select></label>
      <small className="rs-sort-why">{provenance(cur)}
        {cur?.label === "not_now" && cur.revive_on ? <> {tr("Back on your list on {}.", fmtDate(cur.revive_on))}</> : null}</small>
    </div>
    {canNote && (sent ? <p className="small m-0" role="status">{tr("Sent for approval. It goes to Pipedrive once someone approves it.")}</p>
      : noting ? <form className="rs-sort-note" onSubmit={note}>
        <label className="pl-field"><span>{tr("Why it belongs in Pipedrive")}</span>
          <input required maxLength={500} value={why} onChange={(e) => setWhy(e.target.value)} placeholder={tr("Keep the account history in Pipedrive.")} /></label>
        <button type="submit" disabled={busy || !why.trim()}>{tr("Send for approval")}</button>
        <button type="button" className="ghost" onClick={() => setNoting(false)}>{tr("Cancel")}</button>
      </form>
      : <button type="button" className="linkish rs-sort-pd" onClick={() => setNoting(true)}>{tr("Note it in Pipedrive")}</button>)}
    {err ? <Err e={err} /> : null}
  </div>;
}
