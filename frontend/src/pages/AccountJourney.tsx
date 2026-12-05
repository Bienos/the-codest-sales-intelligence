import { useState } from "react";
import { put } from "../api";
import { tr } from "../locale";
import { Err } from "../components/ui";
import "../styles/journey.css";

/* Journey stage of one account (backend: ri/journey.py; build 11): Awareness, Interest, Decision, Growth, Advocacy, worked out from data we
   hold, with the decks' next move for that stage and, early on, the touches so far toward 10 to 14. A seller marks a client that speaks for
   us (a reference, an introduction, a case study); nothing else is set by hand. */

export type Journey = {
  stage: string | null; label: string | null; funnel?: string; reasons: { code: string; stage?: string | null; how?: string[] }[]; next: string | null;
  touches: { count: number; goal: number[]; days: number } | null; can_advocate?: boolean;
  advocacy: { kind: string; label: string | null; note: string | null; set_by: string | null; set_at: string | null } | null;
} | null;

const STAGES: [string, string, string][] = [
  ["awareness", "Awareness", "In our ICP"], ["interest", "Interest", "Engaged with us"], ["decision", "Decision", "An open deal"],
  ["growth", "Growth", "A client"], ["advocacy", "Advocacy", "Speaks for us"]];
const HOW: Record<string, string> = { replied: "replied to our outreach", wrote: "wrote to us", met: "met us", downloaded: "took our report or came to our event" };
const KINDS: [string, string][] = [["reference", "Gives a reference"], ["intro", "Introduced us to someone"], ["case_study", "Agreed to a case study"]];

function reason(r: { code: string; stage?: string | null; how?: string[] }): string {
  switch (r.code) {
    case "advocacy_reference": return tr("A client that gives us a reference.");
    case "advocacy_intro": return tr("A client that introduced us to someone.");
    case "advocacy_case_study": return tr("A client that agreed to a case study.");
    case "client_marked": return tr("Marked as a client.");
    case "won_stage": return tr("A deal of theirs is in Active Delivery in Pipedrive.");
    case "won_recent": return tr("We won a deal with them in the last year.");
    case "open_deal": return r.stage ? tr("An open deal in Pipedrive, at {}.", r.stage) : tr("An open deal in Pipedrive.");
    case "in_talks": return tr("Marked as in talks with us.");
    case "engaged": return tr("In the last year someone there {}.", (r.how ?? []).map((h) => tr(HOW[h] ?? h)).join(tr(", ")));
    case "in_icp_quiet": return tr("In our ICP, with no engagement yet.");
    default: return tr("Outside our ICP, with no engagement or deal yet.");
  }
}

function Advocacy({ orgId, j, onSaved }: { orgId: string; j: NonNullable<Journey>; onSaved: (j: Journey) => void }) {
  const [open, setOpen] = useState(false);
  const [kind, setKind] = useState("reference");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const save = async (advocacy: string | null) => {
    setBusy(true); setErr(null);
    try { const r = await put(`/api/accounts/${orgId}/advocacy`, { advocacy, note: advocacy ? note : null }); onSaved(r.journey); setOpen(false); setNote(""); }
    catch (e) { setErr(e); } finally { setBusy(false); }
  };
  if (j.advocacy) return <p className="jr-adv small">
    {tr("Marked by {} on {}.", j.advocacy.set_by ?? "–", (j.advocacy.set_at ?? "").slice(0, 10))}{" "}
    <button type="button" className="linkish" disabled={busy} onClick={() => void save(null)}>{tr("Clear the mark")}</button>{err ? <Err e={err} /> : null}</p>;
  if (!j.can_advocate) return null;
  if (!open) return <p className="jr-adv"><button type="button" className="linkish" onClick={() => setOpen(true)}>{tr("Mark as speaking for us")}</button></p>;
  return <form className="jr-advform" onSubmit={(e) => { e.preventDefault(); void save(kind); }}>
    <fieldset><legend>{tr("How they speak for us")}</legend>
      {KINDS.map(([k, label]) => <label key={k}><input type="radio" name="jr-kind" value={k} checked={kind === k} onChange={() => setKind(k)} /> {tr(label)}</label>)}
    </fieldset>
    <label className="jr-note"><span>{tr("Note (optional)")}</span>
      <input value={note} maxLength={400} onChange={(e) => setNote(e.target.value)} placeholder={tr("For example: happy to take a call from banks in the Nordics")} /></label>
    <div className="jr-advact"><button type="submit" className="primary" disabled={busy}>{tr("Save")}</button>
      <button type="button" disabled={busy} onClick={() => setOpen(false)}>{tr("Cancel")}</button></div>
    {err ? <Err e={err} /> : null}
  </form>;
}

export function JourneyPanel({ initial, orgId, canEdit }: { initial: Journey; orgId: string; canEdit: boolean }) {
  const [j, setJ] = useState<Journey>(initial);
  if (!j) return null;
  const at = STAGES.findIndex(([k]) => k === j.stage);
  const t = j.touches;
  return <section className="jr" aria-labelledby="jr-h">
    <div className="jr-top">
      <h2 id="jr-h">{tr("Where they are with us")}</h2>
      <p className="jr-why">{j.reasons.map(reason).join(" ")}</p>
    </div>
    {at >= 0 && <ol className="jr-steps">
      {STAGES.map(([k, label, hint], i) => <li key={k} className={i === at ? "is-now" : i < at ? "is-past" : ""} aria-current={i === at ? "step" : undefined}>
        <b>{tr(label)}</b><small>{tr(hint)}</small></li>)}
    </ol>}
    {j.next && <p className="jr-next"><b>{tr("Next move")}</b> {tr(j.next)}</p>}
    {t && <p className="jr-touch">
      <span className="jr-meter" aria-hidden="true">{Array.from({ length: t.goal[1] }, (_, i) =>
        <i key={i} className={i < t.count ? "on" : i < t.goal[0] ? "" : "late"} />)}</span>
      <span>{tr("{} touches in the last {} days. It usually takes {} to {}.", t.count, t.days, t.goal[0], t.goal[1])}</span></p>}
    {j.advocacy && <p className="jr-advnow"><b>{tr(j.advocacy.label ?? "")}</b>{j.advocacy.note ? <span> · {j.advocacy.note}</span> : null}</p>}
    {canEdit && <Advocacy orgId={orgId} j={j} onSaved={setJ} />}
  </section>;
}

/** The stage on a list row: a small chip. */
export function JourneyChip({ j }: { j: { stage: string; label: string } | null | undefined }) {
  if (!j) return null;
  return <span className={`jr-chip is-${j.stage}`} title={tr("Journey stage")}><small>{tr("Stage")}</small>{tr(j.label)}</span>;
}
