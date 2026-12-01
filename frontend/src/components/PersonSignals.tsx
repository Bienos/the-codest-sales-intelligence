import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtDate, trackSourceOpened } from "../api";
import { counted, tr } from "../locale";
import { Err, Skeleton, safeHref } from "./ui";
import { ResearchMark, YOUR_RESEARCH, familyName, familyOf, kindName } from "./Signals";
import type { Verdict } from "./Signals";
import { Swatch, VerdictMark } from "./SignalMarks";
import "../styles/your-research.css";

/** Why a signal matters to this person (GET /api/people/{id}/signals): they are named on it, their signal alignment shares its words, or
 *  their role fits the buyer it names. */
export type Relevance = { level: "named" | "alignment" | "role"; detail: string; words?: string[] };
export type PersonSignal = {
  id: string; rule_id: string; summary: string | null; happened: string | null; strength: number; verdict?: Verdict; origin?: string; workbook?: string | null;
  label?: string | null; kind_name?: string | null; why?: string | null; why_specific?: boolean; next_step?: string | null; also_in_research?: string | null;
  evidence: { url: string | null; source: string | null; grade?: "official" | "reported" }; tender?: { deadline: string | null } | null; relevance: Relevance | null;
};
/** The compact "Signals" cell of the people lists. */
export type SignalsCell = {
  count: number; relevant: number;
  top: { rule_id: string; family: string; name?: string | null; origin?: string; summary?: string | null; happened?: string | null } | null;
  lead: { rule_id: string; family: string; name?: string | null; origin?: string; relevance: Relevance } | null;
} | null | undefined;
type Facts = { workbook?: string; committee_role?: string; signal_alignment?: string; verification_note?: string; persona?: string; seniority?: string;
  buying_role?: string; decision_maker?: string };
type Answer = { person: { id: string; name: string; title: string | null }; company: { id: string; name: string } | null; lead_list: Facts;
  signals: PersonSignal[]; total: number; days: number };


/** The reason a signal is relevant to the person, in a sentence. */
export function relevanceText(r: Relevance): string {
  if (r.level === "named") return tr("Named on this signal: {}", r.detail);
  if (r.level === "alignment") return tr("Their signal alignment, “{}”, shares: {}", r.detail, (r.words ?? []).join(", "));
  return tr("Their role fits the buyer this signal names: {}", r.detail);
}

const host = (u: string) => { try { return new URL(u).hostname.replace(/^www\./, ""); } catch { return ""; } };

/** The "Signals" cell: how many signals the company has, the strongest kind, and a mark when one is relevant to this person. */
export function SignalsCellView({ s, className = "" }: { s: SignalsCell; className?: string }) {
  if (!s) return null;
  if (!s.count) return <span className={`psig-cell is-none ${className}`}>{tr("No live signal")}</span>;
  const top = s.top!;
  const name = top.name && top.origin === YOUR_RESEARCH ? top.name : kindName({ rule_id: top.rule_id }, top.name);
  return <span className={`psig-cell ${className}`} title={s.lead ? relevanceText(s.lead.relevance) : top.summary ?? undefined}>
    <span className="psig-n">{counted(s.count, ["signal", "signals"], ["sygnał", "sygnały", "sygnałów"])}</span>
    <span className="psig-k"><Swatch ruleId={top.rule_id} />{name}</span>
    {top.origin === YOUR_RESEARCH && <ResearchMark className="is-small" />}
    {s.relevant > 0 && <span className="psig-relmark">· {tr("{} relevant to them", s.relevant)}</span>}
  </span>;
}

/** One signal on the person page: what it is, what happened, why it is relevant to them (when it is), the source and the next step. */
function Item({ s, orgId }: { s: PersonSignal; orgId?: string }) {
  const href = s.evidence.url ? safeHref(s.evidence.url) : undefined;
  const mine = s.origin === YOUR_RESEARCH;
  return <li className={`psig-item${s.relevance ? " is-rel" : ""}`}>
    <Swatch ruleId={s.rule_id} />
    <p className="psig-h"><b>{kindName(s, s.kind_name)}</b><span className="muted">{familyName(familyOf(s.rule_id), true)}</span>
      {s.happened && <time dateTime={s.happened}>{fmtDate(s.happened)}</time>}<VerdictMark v={s.verdict} />{mine && <ResearchMark workbook={s.workbook} />}</p>
    {s.summary && <p className="psig-t">{s.summary}</p>}
    {s.relevance && <p className="psig-rel"><b>{tr("Relevant to them")}</b>{relevanceText(s.relevance)}</p>}
    {s.why && (mine ? s.why_specific : true) && <p className="psig-why"><b>{tr("Why it matters")}</b> {mine ? s.why : tr(s.why)}</p>}
    {mine && s.next_step && <p className="psig-step"><b>{tr("Recommended action")}</b> {s.next_step}</p>}
    <p className="psig-src">
      {href && s.evidence.url && <a href={href} target="_blank" rel="noreferrer noopener" onClick={() => orgId && trackSourceOpened({ organization_id: orgId, where: "evidence" })}>
        {host(s.evidence.url) || tr("Open the source")} ↗</a>}
      {s.evidence.grade && <span>{s.evidence.grade === "official" ? tr("Official source") : tr("Reported source")}</span>}
      {s.tender?.deadline && <span>{tr("Closes {}", fmtDate(s.tender.deadline))}</span>}
      {s.also_in_research && <span className="yr-also">{tr("Also in your research ({})", s.also_in_research)}</span>}
    </p>
  </li>;
}

/** The person page's "Buying signals" section: their company's signals, the ones relevant to them first and why, with what the
 *  workbooks say about them (committee role, signal alignment). */
export function PersonSignals({ personId, first }: { personId: string; first: string }) {
  const [d, setD] = useState<Answer | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [all, setAll] = useState(false);
  const load = () => { setErr(null); api<Answer>(`/api/people/${personId}/signals`).then(setD).catch(setErr); };
  useEffect(() => { setD(null); setAll(false); load(); }, [personId]);      // eslint-disable-line react-hooks/exhaustive-deps
  const head = <h2 id="psig-h">{tr("Buying signals")}</h2>;
  if (err) return <section className="ac-sheet psig" aria-labelledby="psig-h">{head}<Err e={err} onRetry={load} /></section>;
  if (!d) return <section className="ac-sheet psig" aria-labelledby="psig-h">{head}<Skeleton rows={2} label={tr("Loading buying signals")} /></section>;
  const f = d.lead_list ?? {};
  const facts: [string, string | undefined][] = [["Committee role", f.committee_role], ["Signal alignment", f.signal_alignment], ["Decision maker", f.decision_maker],
    ["Persona", f.persona], ["Verification note", f.verification_note]];
  const shownFacts = facts.filter(([, v]) => v);
  const relevant = d.signals.filter((s) => s.relevance).length;
  const list = all ? d.signals : d.signals.slice(0, 4);
  return <section className="ac-sheet psig" aria-labelledby="psig-h">
    <div>{head}
      <p className="ac-purpose m-0">{d.company ? tr("The buying signals at {} in the last {} days, the ones relevant to {} first. Signals from your own workbooks are marked “Your research”.",
        d.company.name, d.days, first) : tr("Not linked to a company.")}</p></div>
    {shownFacts.length > 0 && <dl className="psig-facts" aria-label={tr("From your research about {}", first)}>
      {shownFacts.map(([k, v]) => <div key={k}><dt>{tr(k)}</dt><dd>{v}</dd></div>)}
      {f.workbook && <div><dt>{tr("Workbook")}</dt><dd>{f.workbook}</dd></div>}
    </dl>}
    {d.signals.length === 0 ? <p className="m-0">{d.company ? tr("No live buying signal at {} right now.", d.company.name) : null}</p> : <>
      <p className="psig-more">{relevant > 0 ? tr("{} of {} relevant to {}.", relevant, d.total, first) : tr("None names {} or their role: the company's strongest signals, as context.", first)}</p>
      <ol className="psig-list">{list.map((s) => <Item key={s.id} s={s} orgId={d.company?.id} />)}</ol>
      {d.signals.length > list.length && <button type="button" className="linkish" onClick={() => setAll(true)}>{tr("Show {} more", d.signals.length - list.length)}</button>}
      {d.total > d.signals.length && all && <p className="psig-more">{tr("The {} strongest are shown.", d.signals.length)}</p>}
      {d.company && <p className="psig-more"><Link to={`/accounts/${d.company.id}?story=1`}>{tr("Open the signal story of {}", d.company.name)} →</Link></p>}
    </>}
  </section>;
}
