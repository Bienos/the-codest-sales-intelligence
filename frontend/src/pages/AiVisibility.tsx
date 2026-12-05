import { useEffect, useState } from "react";
import { api, fmtDate, post } from "../api";
import { counted, number, tr } from "../locale";
import { Empty, Err, Skeleton } from "../components/ui";
import "../styles/ai-visibility.css";

/* Competitors, "AI search" (build 15; backend ri/ai_visibility.py, api/ai_visibility.py). Once a quarter a fixed set of buyer questions,
   none naming us, is put to Claude with web search several times each. We show how often we are named, not our rank: the same question
   gives a different list almost every time. Switched off until the small quarterly spend is approved. */

const PERSONA: Record<string, string> = { cto: "CTO", engineering_lead: "Engineering lead", procurement: "Procurement", founder: "Founder" };
const MARKET: Record<string, string> = { dach: "DACH", uk: "UK", nordics: "Nordics", poland: "Poland", europe: "Europe" };
const LANG: Record<string, string> = { en: "English", de: "German", pl: "Polish" };
const pct = (r: number | null | undefined) => (r == null ? "–" : `${Math.round(r * 100)}%`);

function Bar({ rate }: { rate: number | null }) {
  return <span className="av-bar" aria-hidden="true"><i style={{ width: `${Math.round((rate ?? 0) * 100)}%` }} /></span>;
}

function Groups({ title, rows, names }: { title: string; rows: any[]; names: Record<string, string> }) {
  return <div className="av-group">
    <h3>{tr(title)}</h3>
    <table className="av-table"><tbody>{rows.map((g) => <tr key={g.key}>
      <th scope="row">{tr(names[g.key] ?? g.key)}</th><td className="num">{pct(g.rate)}</td><td><Bar rate={g.rate} /></td>
      <td className="small muted">{tr("{} of {}", number(g.named), number(g.answers))}</td></tr>)}</tbody></table>
  </div>;
}

export default function AiVisibility() {
  const [d, setD] = useState<any>(null);
  const [err, setErr] = useState<unknown>(null);
  const [n, setN] = useState(0);
  const [busy, setBusy] = useState(false);
  useEffect(() => { setErr(null); api("/api/ai-visibility").then(setD).catch(setErr); }, [n]);
  if (err) return <Err e={err} onRetry={() => setN((x) => x + 1)} />;
  if (!d) return <Skeleton rows={4} />;
  const s = d.latest;
  const run = async () => { setBusy(true); try { await post("/api/ai-visibility/run", {}); setN((x) => x + 1); } catch (x) { setErr(x); } finally { setBusy(false); } };
  return <div className="av">
    <p className="av-lede">{tr("Once a quarter, {} buyer questions that never name us are put to Claude with web search, {} times each. We count how often an answer names us, which rivals it names and which pages it cites. Answers change almost every time, so this shows how often we are named, not our rank. An API answer can differ from what a person sees in a chat app, which adds memory and location.",
      d.question_set.questions.length, d.runs_per_question)}</p>
    <div className="av-status">
      {!d.enabled ? <span><b>{tr("Switched off.")}</b> {tr("It starts once the quarterly spend (about $6–15) is approved and RI_AI_VISIBILITY_ENABLED is set.")}</span>
        : d.blocked ? <span><b>{tr("Switched on, but cannot run:")}</b> {tr(d.blocked === "no AI key or monthly token cap" ? "the AI key or the monthly AI budget is not set." : d.blocked)}</span>
        : <span>{tr("Switched on. Next check due {}.", fmtDate(d.next_due))} {tr("Model: {}.", d.model)}</span>}
      {d.can_run && d.enabled && !d.blocked && s?.run.status !== "running" && <button type="button" disabled={busy} onClick={run}>{tr("Run the check now")}</button>}
    </div>
    {!s ? <Empty title="No check yet">{d.enabled ? tr("The first check runs at the next scheduler tick.") : tr("Nothing has been asked yet. The questions it will ask are listed below.")}</Empty> : <>
      <div className="av-head">
        <div className="av-big"><b>{pct(s.rate)}</b><span>{tr("of answers name us")}</span></div>
        <div className="small muted">
          {tr("{} of {} answers", number(s.named), number(s.answers))} · {tr("our site cited in {}", number(s.cited_us))}<br />
          {s.run.status === "running" ? tr("Running since {}: {} of {} answers so far.", fmtDate(s.run.started_at), number(s.answers + s.run.errors), number(s.run.expected))
            : s.run.status === "stopped" ? tr("Stopped on {}: {}.", fmtDate(s.run.finished_at ?? s.run.started_at), tr(s.run.stop_reason ?? ""))
            : tr("Checked on {} with {}, question set {}.", fmtDate(s.run.finished_at), s.run.model, s.run.version)}
          {s.run.errors ? ` ${tr("{} questions got no answer.", number(s.run.errors))}` : ""}
          {` ${counted(s.run.searches, ["web search", "web searches"], ["wyszukiwanie", "wyszukiwania", "wyszukiwań"])}, $${s.run.cost_usd.toFixed(2)}.`}
        </div>
      </div>
      <div className="av-groups">
        <Groups title="By buyer" rows={s.by_persona} names={PERSONA} />
        <Groups title="By market" rows={s.by_market} names={MARKET} />
        <Groups title="By language" rows={s.by_language} names={LANG} />
      </div>
      <div className="av-groups">
        <div className="av-group"><h3>{tr("Rivals named most often")}</h3>
          {s.rivals.length ? <table className="av-table"><tbody>{s.rivals.map((r: any) => <tr key={r.key}><th scope="row">{r.name}</th>
            <td className="num">{pct(r.rate)}</td><td><Bar rate={r.rate} /></td></tr>)}</tbody></table> : <p className="small muted">{tr("No tracked rival was named.")}</p>}</div>
        <div className="av-group"><h3>{tr("Sites cited most often")}</h3>
          {s.sites.length ? <table className="av-table"><tbody>{s.sites.map((x: any) => <tr key={x.host}><th scope="row">{x.host}</th>
            <td className="small muted">{tr(x.answers === 1 ? "{} answer" : "{} answers", number(x.answers))}</td></tr>)}</tbody></table> : <p className="small muted">{tr("No page was cited.")}</p>}</div>
      </div>
    </>}
    {d.history.length > 1 && <div className="av-group"><h3>{tr("Earlier checks")}</h3>
      <table className="av-table"><tbody>{d.history.map((h: any) => <tr key={h.id}><th scope="row">{fmtDate(h.started_at)}</th><td className="num">{pct(h.rate)}</td>
        <td><Bar rate={h.rate} /></td><td className="small muted">{tr("{} answers", number(h.answers))} · {h.model} · {h.version}</td></tr>)}</tbody></table></div>}
    <details className="av-qs"><summary>{tr("The {} questions (set {})", d.question_set.questions.length, d.question_set.version)}</summary>
      <div className="table-wrap" tabIndex={0} role="region" aria-label={tr("Questions")}>
        <table className="av-table av-q"><thead><tr><th scope="col">{tr("Question")}</th><th scope="col">{tr("Buyer")}</th><th scope="col">{tr("Market")}</th>
          {s && <th scope="col">{tr("Named us")}</th>}</tr></thead>
          <tbody>{(s ? s.questions : d.question_set.questions).map((q: any) => <tr key={q.id}><td><span className="muted small">{q.id}</span> {q.text}</td>
            <td>{tr(PERSONA[q.persona] ?? q.persona)}</td><td>{tr(MARKET[q.market] ?? q.market)} · {q.language.toUpperCase()}</td>
            {s && <td className="num">{q.answers ? `${pct(q.rate)} (${q.named}/${q.answers})` : "–"}</td>}</tr>)}</tbody></table>
      </div>
    </details>
  </div>;
}
