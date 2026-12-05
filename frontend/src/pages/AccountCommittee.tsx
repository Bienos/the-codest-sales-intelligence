import { useState } from "react";
import { Link } from "react-router-dom";
import { put } from "../api";
import { tr } from "../locale";
import { Badge, Err } from "../components/ui";

/* Buying committee of one account (backend: ri/committee.py, GET /api/accounts/{id}/committee): five lanes (champion, economic buyer,
   gatekeeper, validator, influencer), who in each has engaged (replied or met), the warnings with their reasons, and the seller's
   "do not pursue" hold, which also puts the account in tier 4. A person's lane is corrected on their own page. */

const ENGAGED: Record<string, string> = { replied: "reply", wrote: "email to us", met: "meeting", met_in_pipedrive: "meeting (Pipedrive)" };
const SOURCE: Record<string, string> = { set_by_hand: "set by hand", lead_list: "from the lead list", title: "from the job title" };
const HOLDS: [string, string][] = [["subsidiary_cannot_buy", "A subsidiary that cannot buy on its own"], ["client_conflict", "A conflict with a client"]];

/** The backend sends each text as [template, values...] parts; a value that is a known label is translated too (a name stays as it is). */
const say = (parts?: any[][], fallback?: string): string =>
  parts?.length ? parts.map(([m, ...a]) => tr(m, ...a.map((x: unknown) => (typeof x === "string" ? tr(x) : x)))).join(" ") : tr(fallback ?? "");

export function CommitteeWarnings({ c, compact = false }: { c: any; compact?: boolean }) {
  if (!c?.warnings?.length) return null;
  return <ul className={`cm-warn${compact ? " compact" : ""}`} aria-label={tr("Buying committee warnings")}>
    {c.warnings.map((w: any) => <li key={w.key} className={w.level === "stop" ? "stop" : ""} title={compact ? say(w.w, w.why) : undefined}><b>{say(w.t ? [w.t] : undefined, w.title)}</b>{!compact && <span>{say(w.w, w.why)}</span>}</li>)}
  </ul>;
}

function HoldForm({ orgId, c, onSaved }: { orgId: string; c: any; onSaved: () => void }) {
  const [open, setOpen] = useState(false);
  const [kind, setKind] = useState("subsidiary_cannot_buy");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const save = async (hold: string | null) => {
    setBusy(true); setErr(null);
    try { await put(`/api/accounts/${orgId}/pursue-hold`, { hold, reason: hold ? reason : null }); setOpen(false); setReason(""); onSaved(); }
    catch (e) { setErr(e); } finally { setBusy(false); }
  };
  if (c.hold) return <p className="cm-hold small">{tr("On hold by {} since {}.", c.hold.set_by ?? "–", (c.hold.set_at ?? "").slice(0, 10))}{" "}
    <button type="button" className="linkish" disabled={busy} onClick={() => void save(null)}>{tr("Lift the hold")}</button>{err ? <Err e={err} /> : null}</p>;
  if (!open) return <p className="cm-hold"><button type="button" className="linkish" onClick={() => setOpen(true)}>{tr("Mark as do not pursue")}</button></p>;
  return <form className="cm-holdform" onSubmit={(e) => { e.preventDefault(); void save(kind); }}>
    <fieldset><legend className="ct-lab">{tr("Why not pursue it")}</legend>
      {HOLDS.map(([k, label]) => <label key={k} className="cm-radio"><input type="radio" name="cm-hold" value={k} checked={kind === k} onChange={() => setKind(k)} /> {tr(label)}</label>)}
    </fieldset>
    <label className="cm-reason"><span className="ct-lab">{tr("Reason (shown with the tier)")}</span>
      <input id="cm-hold-reason" type="text" maxLength={400} required value={reason} onChange={(e) => setReason(e.target.value)}
        placeholder={kind === "subsidiary_cannot_buy" ? tr("Group IT buys for all subsidiaries") : tr("We build for their direct competitor")} /></label>
    <div className="row gap-2 mt-2"><button type="submit" className="primary" disabled={busy || !reason.trim()}>{busy ? tr("Saving") : tr("Put on hold")}</button>
      <button type="button" className="ghost" onClick={() => setOpen(false)}>{tr("Cancel")}</button></div>
    {err ? <Err e={err} /> : null}
  </form>;
}

export function CommitteePanel({ c, orgId, onChanged }: { c: any; orgId: string; onChanged: () => void }) {
  if (!c) return null;
  return <section className="cm" aria-labelledby="cm-h">
    <header className="cm-head"><h2 id="cm-h">{tr("Buying committee")}</h2>
      <span className="small muted">{tr("{} known, {} engaged (replied or met)", c.known, c.engaged)}{c.not_to_contact ? ` · ${tr("{} asked not to be contacted", c.not_to_contact)}` : ""}</span></header>
    <CommitteeWarnings c={c} />
    <div className="cm-lanes">
      {c.lanes.map((ln: any) => <div key={ln.key} className={`cm-lane${ln.people.length ? "" : " gap"}`}>
        <h3><b aria-hidden="true">{ln.key}</b>{tr(ln.label)} <span className="pp-n">{ln.people.length}</span></h3>
        <p className="cm-hint">{tr(ln.hint)}</p>
        {ln.people.length === 0 ? <p className="cm-none">{tr("No one yet")}</p> :
          <ul>{ln.people.map((x: any) => <li key={x.id}>
            <Link to={`/people/${x.id}`}>{x.name}</Link>
            <span className="cm-title">{x.title || tr("Role not recorded")}</span>
            <span className="cm-tags">{x.engaged ? <Badge kind="ok">{x.engaged_how.map((h: string) => tr(ENGAGED[h] ?? h)).join(", ")}</Badge> : <span className="cm-known">{tr("no answer yet")}</span>}
              {x.role_source === "set_by_hand" && <span className="cm-known">{tr(SOURCE.set_by_hand)}</span>}</span>
          </li>)}</ul>}
      </div>)}
    </div>
    {c.unplaced.length > 0 && <p className="small muted cm-unplaced">{tr("Not placed yet (set their part on their page):")}{" "}
      {c.unplaced.map((x: any, i: number) => <span key={x.id}>{i ? ", " : ""}<Link to={`/people/${x.id}`}>{x.name}</Link></span>)}</p>}
    {c.can_edit && <HoldForm orgId={orgId} c={c} onSaved={onChanged} />}
  </section>;
}

export const ROLE_OPTIONS: [string, string][] = [["C", "Champion"], ["E", "Economic buyer"], ["G", "Gatekeeper"], ["V", "Validator"], ["I", "Influencer"]];
export const ROLE_SOURCE = SOURCE;

/** A person's part in the buying committee, with where it came from; a seller can correct it, and the correction wins over the title. */
export function PersonRole({ p, canEdit, onSaved }: { p: any; canEdit: boolean; onSaved: () => void }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const LABEL = Object.fromEntries(ROLE_OPTIONS);
  const auto = p.role_from_records as string | null;
  const save = async (v: string) => {
    setBusy(true); setErr(null);
    try { await put(`/api/people/${p.id}/committee-role`, { role: v || null }); onSaved(); } catch (e) { setErr(e); } finally { setBusy(false); }
  };
  return <section className="ac-panel cm-person" aria-labelledby="cm-person-h"><h2 id="cm-person-h">{tr("Part in the buying committee")}</h2>
    <p className="ac-purpose">{!LABEL[p.icp_role] ? tr("Not placed yet: the title does not say.")
      : p.role_by_hand ? <><b>{tr(LABEL[p.icp_role])}</b>, {tr("set by hand by {} on {}.", p.role_by_hand.set_by ?? "–", String(p.role_by_hand.set_at ?? "").slice(0, 10))}{" "}
        {tr("The records say: {}.", auto && LABEL[auto] ? tr(LABEL[auto]) : tr("not placed"))}</>
      : <><b>{tr(LABEL[p.icp_role])}</b>, {tr(SOURCE[p.role_source] ?? "from the job title")}.</>}</p>
    {canEdit && <label className="cm-reason"><span className="ct-lab">{tr("Correct it")}</span>
      <select value={p.role_by_hand?.role ?? ""} disabled={busy} onChange={(e) => void save(e.target.value)}>
        <option value="">{auto && LABEL[auto] ? tr("From the records ({})", tr(LABEL[auto])) : tr("From the records (not placed)")}</option>
        {ROLE_OPTIONS.map(([k, label]) => <option key={k} value={k}>{tr(label)}</option>)}
      </select></label>}
    {err ? <Err e={err} /> : null}
  </section>;
}
