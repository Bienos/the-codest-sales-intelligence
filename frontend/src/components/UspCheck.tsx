import { FormEvent, useState } from "react";
import { Link } from "react-router-dom";
import { fmtDate, put } from "../api";
import { tr } from "../locale";
import { Badge, Err } from "./ui";
import { GROUP } from "./ResearchLog";

/* USP check (backend: ri/usp_check.py). Three circles for one candidate offer: what buyers told us in research, what tracked competitors
   already say (profile, confirmed moves, case studies) and what we can show (proof library). The USP is where buyers want it, we can show
   it, and competitors do not say it. Matching is by search words, shown and editable; every count links to the rows behind it. */

export const VERDICT: Record<string, [string, string, string]> = {
  usp_strong: ["Strong USP", "ok", "Buyers ask for it, we can prove it, and no tracked competitor says it."],
  usp: ["Possible USP", "ok", "Buyers want it and we can show it; few or no tracked competitors say it. Strengthen the thin circle below."],
  table_stakes: ["Needed, not unique", "warn", "Buyers want it and we can show it, but many competitors say the same. Keep it, and look for a sharper angle on it."],
  gap: ["Buyers want it, we cannot show it", "warn", "Buyers named it, but we have no case study or offer text for it yet."],
  unasked: ["No buyer has asked yet", "info", "We can show it, but no logged conversation names it. Ask before building the offer around it."],
  unknown: ["Not enough data", "", "Neither research nor the proof library names it. Check the search words or log conversations."],
};
const LEVEL: Record<string, Record<string, [string, string]>> = {
  customers: { strong: ["Strong demand", "ok"], some: ["Some demand", "info"], none: ["Not heard", "warn"] },
  competitors: { crowded: ["Crowded", "bad"], few: ["Few say it", "info"], none: ["Nobody says it", "ok"] },
  us: { proven: ["Proven", "ok"], some: ["Thin proof", "info"], none: ["No proof", "warn"] },
};
const TODO: Record<string, [string, string]> = {
  ask_buyers: ["Log more conversations that test this with buyers", "/research/new"],
  add_proof: ["Add or clear a case study that shows it", "/proof"],
  sharpen: ["Narrow the words to the part competitors do not say, and check again", ""],
};
const WARN: Record<string, string> = {
  team_high_crowded: "The team rates it as unique ({}), but {} tracked competitors already say it.",
  team_low_open: "The team rates it low on uniqueness ({}), yet no tracked competitor says it.",
};
const KIND: Record<string, string> = { profile: "Their site", move: "Confirmed move", case: "Case study" };
const TAG: Record<string, string> = { pain: "Pain", value_anchor: "Value anchor", gap: "Gap", choosing: "How they choose" };

export function UspBadge({ u }: { u: any }) {
  if (!u?.verdict) return <span className="muted">–</span>;
  const [label, kind] = VERDICT[u.verdict.key] ?? [u.verdict.key, ""];
  return <span className="usp-cell"><Badge kind={kind}>{label}</Badge>
    <small className="muted">{tr("{} buyers · {} rivals · {} proofs", u.customers.conversations, u.competitors.length, u.us.proofs.length)}</small></span>;
}

function Terms({ cand, onSaved }: { cand: any; onSaved: () => void }) {
  const u = cand.usp_check;
  const [text, setText] = useState(u.custom_terms ? u.terms.join(", ") : "");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const save = async (e: FormEvent, terms?: string[]) => {
    e.preventDefault(); setBusy(true); setErr(null);
    try { await put(`/api/offer-matrix/candidates/${cand.id}/terms`, { terms: terms ?? text.split(",").map((s: string) => s.trim()).filter(Boolean) }); onSaved(); }
    catch (x) { setErr(x); } finally { setBusy(false); }
  };
  return <form className="usp-terms" onSubmit={save}>
    <p className="small m-0"><b>{tr("Searched for")}:</b> {u.terms.map((t: string) => <code key={t}>{t}</code>)}
      <span className="muted"> {u.custom_terms ? tr("(words set for this offer)") : tr("(the linked offer's words, or its name)")}</span></p>
    <label className="pl-field"><span>{tr("Your own search words, separated by commas")}</span>
      <input maxLength={600} value={text} onChange={(e) => setText(e.target.value)} placeholder={tr("e.g. prototype in six weeks, claims workflow")} /></label>
    {err ? <Err e={err} /> : null}
    <div className="row gap-2"><button type="submit" disabled={busy}>{tr("Check again")}</button>
      {u.custom_terms && <button type="button" className="ghost" disabled={busy} onClick={(e) => void save(e as any, [])}>{tr("Back to the offer's words")}</button>}</div>
  </form>;
}

export default function UspCheck({ cand, onSaved }: { cand: any; onSaved: () => void }) {
  const u = cand.usp_check;
  if (!u?.verdict) return null;
  const [label, kind, why] = VERDICT[u.verdict.key] ?? [u.verdict.key, "", ""];
  const lv = (k: string) => { const [l, c] = LEVEL[k][u.levels[k]] ?? [u.levels[k], ""]; return <Badge kind={c}>{l}</Badge>; };
  const cu = u.customers;
  return <section className="usp" aria-label={tr("USP check")}>
    <div className="usp-head">
      <h3>{tr("USP check")}</h3>
      <Badge kind={kind}>{label}</Badge>
      <p className="small m-0">{tr(why)}</p>
      {u.verdict.warn && <p className="small m-0 usp-warn" role="note">{tr(WARN[u.verdict.warn], u.verdict.team_usp, u.verdict.firms)}</p>}
    </div>
    <div className="usp-circles">
      <div className="usp-circle">
        <h4>{tr("What customers want")} {lv("customers")}</h4>
        <p className="small m-0">{tr("{} conversations, {} companies", cu.conversations, cu.companies)}
          {Object.entries(cu.groups).map(([g, n]) => <span key={g} className="muted"> · {tr(GROUP[g] ?? g)} {String(n)}</span>)}</p>
        <p className="small m-0 muted">{Object.entries(cu.tags).filter(([, n]) => (n as number) > 0).map(([t, n]) => `${tr(TAG[t] ?? t)}: ${n}`).join(" · ")}</p>
        {cu.quotes.length > 0 && <ul className="usp-list">{cu.quotes.map((q: any) => <li key={`${q.conversation_id}:${q.question_key}`}>
          <blockquote>{q.text}</blockquote>
          <small className="muted"><Link to={`/research/${q.conversation_id}`}>{[q.company, tr(GROUP[q.audience_group] ?? q.audience_group), q.held_at ? fmtDate(q.held_at) : null].filter(Boolean).join(" · ")}</Link>
            {!q.word_for_word && ` · ${tr("from the notes")}`}</small></li>)}</ul>}
        {cu.hidden > 0 && <p className="small muted m-0">{tr("Conversations with accounts you cannot see: {}", cu.hidden)}</p>}
        {cu.conversations === 0 && <p className="small muted m-0">{tr("No logged conversation uses these words.")}</p>}
      </div>
      <div className="usp-circle">
        <h4>{tr("What competitors do well")} {lv("competitors")}</h4>
        <p className="small m-0">{tr("{} of {} tracked firms say it", u.competitors.length, u.tracked)}</p>
        {u.competitors.length > 0 && <ul className="usp-list">{u.competitors.map((f: any) => <li key={f.key}>
          <b><Link to={`/competitors/rival/${f.key}`}>{f.name}</Link></b> <small className="muted">{tr("Tier {}", f.tier)}</small>
          {f.evidence.map((e: any, i: number) => <div key={i} className="usp-ev"><small className="muted">{tr(KIND[e.kind] ?? e.kind)}{e.date ? ` · ${e.date}` : ""}</small>
            <span>{e.url ? <a href={e.url} target="_blank" rel="noreferrer noopener">{e.text}</a> : e.text}</span></div>)}
          {f.hits > f.evidence.length && <small className="muted">{tr("and {} more", f.hits - f.evidence.length)}</small>}</li>)}</ul>}
        {u.competitors.length === 0 && <p className="small muted m-0">{tr("No tracked firm uses these words on its site, in confirmed moves or in case studies.")}</p>}
      </div>
      <div className="usp-circle">
        <h4>{tr("What we do well")} {lv("us")}</h4>
        <p className="small m-0">{tr("{} case studies, {} cleared for clients", u.us.proofs.length, u.us.cleared)}</p>
        {u.us.proofs.length > 0 && <ul className="usp-list">{u.us.proofs.map((p: any) => <li key={p.id}>
          <Link to="/proof">{p.title}</Link> {p.cleared ? <Badge kind="ok">Cleared for clients</Badge> : <Badge>Internal</Badge>}
          {p.client_name && <small className="muted"> {p.client_name}</small>}</li>)}</ul>}
        {u.us.we_say.length > 0 && <p className="small m-0"><span className="muted">{tr("Our own site says")}: </span>{u.us.we_say.join(" · ")}</p>}
        {u.us.proofs.length === 0 && u.us.we_say.length === 0 && <p className="small muted m-0">{tr("No case study or offer text of ours uses these words.")}</p>}
      </div>
    </div>
    {u.verdict.todo.length > 0 && <div className="usp-todo"><b className="small">{tr("Next steps")}</b>
      <ul>{u.verdict.todo.map((t: string) => { const [text, to] = TODO[t] ?? [t, ""]; return <li key={t} className="small">{to ? <Link to={to}>{tr(text)}</Link> : tr(text)}</li>; })}</ul></div>}
    <Terms key={u.terms.join("|")} cand={cand} onSaved={onSaved} />
  </section>;
}
