import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, post } from "../api";
import { tr } from "../locale";
import { Skeleton } from "../components/ui";

// Intelligence cards (Phase 6.3): one per confirmed move that may change something for us. Read-only apart from the owner's decision
// and a vote; nothing here contacts anyone or changes the CRM.
const ACTION: Record<string, [string, string]> = {
  investigate: ["Investigate", "Decide whether this changes how we compete for this kind of work."],
  monitor: ["Monitor", "Decide whether to keep watching or drop it."],
  create_proof_asset: ["Create a proof asset", "Decide whether we need our own case study, certificate or reference to answer it."],
  update_battlecard: ["Update the battlecard", "Decide what sellers should say about it, and update the battlecard."],
  test_positioning: ["Test our positioning", "Decide whether our message still stands apart, and test it with a few buyers."],
  evaluate_offer: ["Evaluate the offer", "Decide whether we need a comparable offer, or a reply to it."],
  account_research: ["Research the account", "Decide whether the account is worth a closer look. Never contact them because a rival named them."],
  explore_partner: ["Explore the partner", "Decide whether the same partner is worth a conversation for us."],
};
const UNKNOWN: Record<string, string> = {
  source_reported: "Reported by others, not by the firm itself",
  source_estimate: "An estimate, not a reported fact",
  date_imprecise: "Exact date not given",
  no_so_what: "Nobody has written why it matters yet",
  relationship_unconfirmed: "The client is the rival's own claim; it may be old or over",
  work_may_continue: "A page taken down does not mean the work ended",
  no_buyer_signal: "No buying signal of the account's own in the last 90 days",
  not_our_account: "The client is not one of our accounts",
};
const VERDICT: [string, string][] = [["useful", "Useful"], ["action_taken", "Acted on it"], ["incorrect", "Incorrect"], ["duplicate", "Duplicate"], ["irrelevant", "Not relevant"]];
const FIRST = 5;
const STATE: Record<string, string> = { proposed: "Proposed", accepted: "Accepted", done: "Done", dismissed: "Dismissed", expired: "Expired" };

function Card({ k, canDecide, onChange }: { k: any; canDecide: boolean; onChange: () => void }) {
  const [busy, setBusy] = useState(false);
  const [outcome, setOutcome] = useState("");
  const [err, setErr] = useState("");
  const act = (path: string, body: any) => { setBusy(true); setErr(""); post(path, body).then(onChange).catch((e) => setErr(String(e?.message || e))).finally(() => setBusy(false)); };
  const [label, decision] = ACTION[k.action] || [k.action, ""];
  const open = k.state === "proposed" || k.state === "accepted";
  return <li className={`ic ic-${k.state}`}>
    <div className="ct-row"><span className="ct-chip">{tr(label)}</span><span className="ct-chip dim">{tr(STATE[k.state] || k.state)}</span>
      <Link to={`/competitors/rival/${k.competitor}`}><b>{k.name}</b></Link>
      {k.account && <Link className="ct-chip ours" to={`/accounts/${k.account.id}`}>{k.account.name}</Link>}</div>
    <p className="small"><b>{tr("What changed")}:</b> {k.changed.headline}</p>
    <p className="xs">{tr("Evidence")}: {k.evidence.map((e: any) => <a key={e.url} href={e.url} target="_blank" rel="noopener noreferrer">{new URL(e.url).hostname}</a>)} · {k.evidence[0].date} · {tr(k.evidence[0].grade)}</p>
    {k.why && <p className="small"><b>{tr("Why it matters")}:</b> {k.why}</p>}
    {k.unknowns.length > 0 && <p className="xs muted">{tr("Unknown")}: {k.unknowns.map((u: string) => tr(UNKNOWN[u] || u)).join(" · ")}</p>}
    <p className="xs"><b>{tr("Next step")}:</b> {tr(decision)}</p>
    <p className="xs muted">{k.owner ? tr("Card owner: {}", k.owner) : tr("Nobody owns it yet")}{k.outcome ? ` · ${tr("Outcome")}: ${k.outcome}` : ""}{open && k.state === "proposed" ? ` · ${tr("Expires {}", k.expiresAt.slice(0, 10))}` : ""}</p>
    {canDecide && open && <div className="ct-row ic-act">
      {k.state === "proposed" && <button type="button" className="btn" disabled={busy} onClick={() => act(`/api/competitors/cards/${k.id}/decision`, { state: "accepted" })}>{tr("I'll own it")}</button>}
      <input className="ic-input" value={outcome} maxLength={500} placeholder={tr("What was done")} aria-label={tr("What was done")} onChange={(e) => setOutcome(e.target.value)} />
      <button type="button" className="btn" disabled={busy || !outcome.trim()} onClick={() => act(`/api/competitors/cards/${k.id}/decision`, { state: "done", outcome })}>{tr("Close as done")}</button>
      <button type="button" className="btn ic-ghost" disabled={busy} onClick={() => act(`/api/competitors/cards/${k.id}/decision`, { state: "dismissed" })}>{tr("Dismiss")}</button>
    </div>}
    <div className="ct-row ic-vote" role="group" aria-label={tr("Was this card useful?")}>
      {VERDICT.map(([v, l]) => <button key={v} type="button" className="btn ic-ghost" aria-pressed={k.myVote === v} disabled={busy}
        onClick={() => act(`/api/competitors/cards/${k.id}/feedback`, { verdict: v })}>{tr(l)}{k.votes[v] ? ` ${k.votes[v]}` : ""}</button>)}
    </div>
    {err && <p className="small err">{err}</p>}
  </li>;
}

export default function CompetitorCards({ firm, title }: { firm?: string; title?: string }) {
  const [state, setState] = useState("open");
  const [d, setD] = useState<any>(null);
  const [all, setAll] = useState(false);
  const load = () => api(`/api/competitors/cards?state=${state}${firm ? `&key=${firm}` : ""}`).then(setD).catch(() => setD({ error: true }));
  const count = (s: string) => s === "open" ? (d?.counts?.proposed || 0) + (d?.counts?.accepted || 0) : d?.counts?.[s] || 0;
  useEffect(() => { setD(null); load(); }, [state, firm]);   // eslint-disable-line react-hooks/exhaustive-deps
  return <section className="card ic-wrap">
    <h3 className="ct-h">{tr(title || "Cards to decide")}</h3>
    <p className="xs muted">{tr("One card per confirmed change that may matter to us, with its source, what we do not know and one next step. Cards never contact anyone or change the CRM; an owner decides.")}</p>
    <div className="rh-tabs" role="group" aria-label={tr("Which cards")}>
      {[["open", "Still open"], ["done", "Closed as done"], ["dismissed", "Dismissed"], ["expired", "Expired"]].map(([s, l]) =>
        <button key={s} type="button" aria-pressed={state === s} onClick={() => setState(s)}>{tr(l)}{count(s) ? ` ${count(s)}` : ""}</button>)}
    </div>
    {!d ? <Skeleton rows={2} /> : d.error ? <p className="small muted">{tr("Could not load the cards.")}</p> :
      d.items.length === 0 ? <p className="small muted">{tr("No cards here.")}</p> :
        <><ul className="ic-list">{(all ? d.items : d.items.slice(0, FIRST)).map((k: any) => <Card key={k.id} k={k} canDecide={d.canDecide} onChange={load} />)}</ul>
          {!all && d.items.length > FIRST && <button type="button" className="ct-addbtn rh-more-btn" onClick={() => setAll(true)}>{tr("Show all {} cards", d.items.length)}</button>}</>}
  </section>;
}
