import { FormEvent, useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, fmtDate, post, put } from "../api";
import { number, tr } from "../locale";
import { Badge, Empty, Err, Skeleton } from "../components/ui";
import { APPROVAL, CHANNEL, ConvList, GROUP, KIND, MARKET, STATUS, TAG } from "../components/ResearchLog";
import "../styles/forecast.css";
import "../styles/pilots.css";
import "../styles/research.css";

/* Research and interview log (backend: api/research.py). Ten conversations per audience group before writing the offer; each answer is
   tagged with what it was about, and the roll-up counts the tags. Counts are team-wide; quotes and names only for accounts you may see. */

const TAGS = ["pain", "choosing", "value_anchor", "gap", "objection", "trigger", "competitor"];
const HEARD: Record<string, string> = { pain: "Pains", choosing: "How they choose", value_anchor: "Value anchors", gap: "Gaps in the market",
  objection: "Objections", trigger: "Triggers", competitor: "Competitors named" };
const GROUPS = ["banks", "enterprises", "scale_ups"];
const qs = (o: Record<string, string>) => { const u = new URLSearchParams(Object.entries(o).filter(([, v]) => v)); const s = u.toString(); return s ? `?${s}` : ""; };

function Meter({ n, of }: { n: number; of: number }) {
  return <span className={`rs-meter${n >= of ? " is-done" : ""}`}><b>{number(n)}</b><small>{tr("of {}", of)}</small>
    <span className="rs-bar" aria-hidden="true"><span style={{ width: `${Math.min(100, (n / of) * 100)}%` }} /></span></span>;
}

export function ResearchHome() {
  const [f, setF] = useState<Record<string, string>>({ group: "", script: "", market: "", since: "", until: "" });
  const [r, setR] = useState<any>(null);
  const [list, setList] = useState<any>(null);
  const [scripts, setScripts] = useState<any>(null);
  const [err, setErr] = useState<unknown>(null);
  useEffect(() => { api(`/api/research/rollup${qs(f)}`).then(setR).catch(setErr); }, [f]);
  useEffect(() => { api("/api/research/conversations?limit=20").then(setList).catch(setErr); api("/api/research/scripts").then(setScripts).catch(setErr); }, []);
  const set = (k: string, v: string) => setF({ ...f, [k]: v });
  const heard = r ? r.heard.filter((h: any) => h.answers > 0) : [];
  const quiet = r ? r.heard.filter((h: any) => h.answers === 0) : [];
  return <>
    <div className="page-head row spread end">
      <div>
        <div className="eyebrow">{tr("Accounts")}</div>
        <h1>{tr("Research")}</h1>
        <p className="sub">{tr("Ask buyers before writing the offer: ten conversations per audience group. Log what you heard and tag it; the counts below are the input for the offer matrix.")}</p>
      </div>
      <Link className="btn primary" to="/research/new">{tr("Log a conversation")}</Link>
    </div>
    <div className="rs-filters" role="group" aria-label={tr("Filters")}>
      <label className="pl-field"><span>{tr("Audience group")}</span><select value={f.group} onChange={(e) => set("group", e.target.value)}>
        <option value="">{tr("All groups")}</option>{GROUPS.map((g) => <option key={g} value={g}>{tr(GROUP[g])}</option>)}</select></label>
      <label className="pl-field"><span>{tr("Script")}</span><select value={f.script} onChange={(e) => set("script", e.target.value)}>
        <option value="">{tr("All scripts")}</option>{(r?.scripts ?? []).map((s: any) => <option key={s.id} value={s.id}>{tr(s.title)}</option>)}</select></label>
      <label className="pl-field"><span>{tr("Market")}</span><select value={f.market} onChange={(e) => set("market", e.target.value)}>
        <option value="">{tr("All markets")}</option>{(r?.markets ?? []).map((m: string) => <option key={m} value={m}>{tr(MARKET[m] ?? m)}</option>)}</select></label>
      <label className="pl-field"><span>{tr("From")}</span><input type="date" value={f.since} onChange={(e) => set("since", e.target.value)} /></label>
      <label className="pl-field"><span>{tr("To")}</span><input type="date" value={f.until} onChange={(e) => set("until", e.target.value)} /></label>
    </div>
    {err ? <Err e={err} /> : !r ? <Skeleton rows={4} /> : <>
      <section className="pl-sec" aria-labelledby="rs-held">
        <h2 id="rs-held">{tr("Conversations held")}</h2>
        <p className="small muted mt-0">{r.held === 0 ? tr("None held yet with these filters. The target is {} per audience group.", r.target)
          : r.interviewers === 1 ? tr("{} held by one person. The target is {} per audience group.", number(r.held), r.target)
          : tr("{} held by {} people. The target is {} per audience group.", number(r.held), number(r.interviewers), r.target)}</p>
        <div className="rs-groups">{GROUPS.map((g) => <div key={g} className="rs-group"><span>{tr(GROUP[g])}</span><Meter n={r.by_group[g]} of={r.target} /></div>)}</div>
        <div className="table-wrap"><table className="fc-table rs-grid">
          <caption className="sr-only">{tr("Conversations held per script and audience group")}</caption>
          <thead><tr><th>{tr("Script")}</th>{GROUPS.map((g) => <th key={g} className="num">{tr(GROUP[g])}</th>)}<th className="num">{tr("Total")}</th></tr></thead>
          <tbody>{r.grid.map((row: any) => <tr key={row.script.id}>
            <th scope="row"><small className="muted">{tr(KIND[row.script.kind] ?? row.script.kind)}</small>{tr(row.script.title)}</th>
            {GROUPS.map((g) => <td key={g} className="num">{number(row.groups[g])}</td>)}<td className="num"><b>{number(row.total)}</b></td></tr>)}</tbody>
        </table></div>
      </section>
      <section aria-labelledby="rs-heard">
        <h2 id="rs-heard" className="rs-h2">{tr("What we heard")}</h2>
        {heard.length === 0 ? <Empty title="Nothing tagged yet">{tr("Tag each answer when you log a conversation: a pain, how they choose, a value anchor and so on. The themes heard most show here, with their quotes.")}</Empty>
          : <div className="rs-heard">{heard.map((h: any) => <article key={h.tag} className="pl-sec rs-tag">
            <h3>{tr(HEARD[h.tag])} <small className="muted">{h.answers === 1 ? tr("1 answer") : tr("{} answers", number(h.answers))}</small></h3>
            <ol className="rs-themes">{h.themes.map((t: any, i: number) => <li key={i}>
              <div className="rs-theme"><b>{t.theme ?? tr("No theme given")}</b>
                <span className="small muted">{t.conversations === 1 ? tr("in 1 conversation") : tr("in {} conversations", number(t.conversations))}</span></div>
              {t.quotes.length > 0 && <ul className="rs-quotes">{t.quotes.map((q: any, j: number) => <li key={j}>
                <blockquote>{q.quote}</blockquote>
                <Link className="small" to={`/research/${q.conversation_id}`}>{[q.person, q.title, q.company].filter(Boolean).join(", ") || tr("Someone")} · {fmtDate(q.held_at)}</Link></li>)}</ul>}
            </li>)}</ol>
          </article>)}</div>}
        {heard.length > 0 && quiet.length > 0 && <p className="small muted">{tr("Not heard yet: {}.", quiet.map((h: any) => tr(HEARD[h.tag]).toLowerCase()).join(", "))}</p>}
      </section>
    </>}
    <section className="pl-sec mt-4" aria-labelledby="rs-recent">
      <h2 id="rs-recent">{tr("Latest conversations")}</h2>
      {!list ? <Skeleton rows={2} /> : list.items.length === 0 ? <p className="small muted m-0">{tr("No conversations logged yet.")}</p>
        : <ConvList items={list.items} />}
    </section>
    {scripts && <section className="pl-sec" aria-labelledby="rs-scripts">
      <h2 id="rs-scripts">{tr("Scripts")}</h2>
      <p className="small muted mt-0">{scripts.can_edit ? tr("Change the wording here. An answer keeps the question as it was asked.") : tr("Sales leadership keeps these up to date. An answer keeps the question as it was asked.")}</p>
      <ul className="rs-scripts">{scripts.items.map((s: any) => <li key={s.id}>
        <span><small className="muted">{tr(KIND[s.kind] ?? s.kind)}</small><b>{tr(s.title)}</b>
          <small className="muted">{[s.questions.length === 1 ? tr("1 question") : tr("{} questions", s.questions.length), tr("version {}", s.version),
            s.active ? null : tr("switched off")].filter(Boolean).join(" · ")}</small></span>
        <span className="row gap-2"><Link className="btn" to={`/research/new?script=${s.id}`}>{tr("Use")}</Link>
          {scripts.can_edit && <Link className="btn ghost" to={`/research/scripts/${s.id}`}>{tr("Edit")}</Link>}</span></li>)}</ul>
    </section>}
  </>;
}

/* ------------------------------------------------------------------ log or change a conversation */
type Ans = { key: string; answer: string; tags: string[]; theme: string; quote: string };

function Subject({ value, onPick }: { value: any; onPick: (x: any) => void }) {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<any>(null);
  useEffect(() => {
    if (q.trim().length < 2) { setHits(null); return; }
    const c = new AbortController();
    const t = setTimeout(() => api(`/api/pilots/pool-search?q=${encodeURIComponent(q.trim())}`, { signal: c.signal }).then(setHits).catch(() => undefined), 250);
    return () => { clearTimeout(t); c.abort(); };
  }, [q]);
  if (value) return <p className="rs-subject">{value.person ? <><b>{value.person.name}</b>{value.person.title ? `, ${value.person.title}` : ""}{value.org ? ` · ${value.org.name}` : ""}</>
    : <b>{value.org?.name}</b>} <button type="button" className="linkish" onClick={() => onPick(null)}>{tr("Change")}</button></p>;
  return <div className="pl-pool">
    <label className="pl-field"><span>{tr("Who was it with?")}</span>
      <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={tr("Type a name or a company")} /></label>
    {hits && <div className="pl-hits">
      {hits.people.map((x: any) => <button type="button" key={x.id} className="chip" onClick={() => onPick({ person: x.id })}>{x.name}{x.company ? ` · ${x.company}` : ""}</button>)}
      {hits.accounts.map((a: any) => <button type="button" key={a.id} className="chip" onClick={() => onPick({ org: a.id })}>{a.name}</button>)}
      {!hits.accounts.length && !hits.people.length && <span className="small muted">{tr("Nothing found.")}</span>}
    </div>}
  </div>;
}

export function ResearchForm() {
  const { id } = useParams();
  const [sp] = useSearchParams();
  const nav = useNavigate();
  const [scripts, setScripts] = useState<any>(null);
  const [cur, setCur] = useState<any>(null);
  const [who, setWho] = useState<any>(null);
  const [f, setF] = useState<any>({ script_id: sp.get("script") ?? "market_four", channel: "linkedin", status: "held", held_at: new Date().toISOString().slice(0, 10),
    audience_group: "", crm_deal_id: "", meeting_ref: "", summary: "" });
  const [ans, setAns] = useState<Record<string, Ans>>({});
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const pick = (q: { person?: string; org?: string } | null) => {
    if (!q) { setWho(null); return; }
    api(`/api/research/subject${qs({ person: q.person ?? "", org: q.org ?? "" })}`).then((s) => { setWho(s); setF((x: any) => ({ ...x, audience_group: x.audience_group || s.audience_group || "" })); }).catch(setErr);
  };
  useEffect(() => { api("/api/research/scripts").then(setScripts).catch(setErr); }, []);
  useEffect(() => {
    if (id) {
      api(`/api/research/conversations/${id}`).then((d) => {
        setCur(d);
        setWho({ person: d.person, org: d.org });
        setF({ script_id: d.script.id, channel: d.channel, status: d.status, held_at: d.held_at ? d.held_at.slice(0, 10) : "", audience_group: d.audience_group,
          crm_deal_id: d.crm_deal_id ?? "", meeting_ref: d.meeting_ref ?? "", summary: d.summary ?? "" });
        setAns(Object.fromEntries(d.answers.map((a: any) => [a.key, { key: a.key, answer: a.answer, tags: a.tags, theme: a.theme ?? "", quote: a.quote ?? "" }])));
      }).catch(setErr);
    } else if (sp.get("person") || sp.get("org")) pick({ person: sp.get("person") ?? undefined, org: sp.get("org") ?? undefined });
  }, [id]);
  if (err && !scripts) return <Err e={err} />;
  if (!scripts || (id && !cur)) return <Skeleton rows={4} />;
  const script = scripts.items.find((s: any) => s.id === f.script_id) ?? scripts.items[0];
  // an old conversation shows the questions as they were asked; a new one, the script as it reads now
  const questions: { key: string; text: string }[] = cur && cur.script.version !== cur.script.current_version
    ? cur.answers.map((a: any) => ({ key: a.key, text: a.question })) : [...script.questions,
      ...(cur ? cur.answers.filter((a: any) => !script.questions.some((q: any) => q.key === a.key)).map((a: any) => ({ key: a.key, text: a.question })) : [])];
  const asked = (k: string) => cur?.answers.find((a: any) => a.key === k)?.question;
  const one = (k: string): Ans => ans[k] ?? { key: k, answer: "", tags: [], theme: "", quote: "" };
  const setA = (k: string, v: Partial<Ans>) => setAns({ ...ans, [k]: { ...one(k), ...v } });
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setErr(null);
    const body = { ...f, person_id: who?.person?.id ?? null, org_id: who?.org?.id ?? null, audience_group: f.audience_group || null,
      crm_deal_id: f.crm_deal_id ? Number(f.crm_deal_id) : null, held_at: f.status === "held" ? f.held_at || null : null,
      answers: Object.values(ans).filter((a) => a.answer.trim() || a.quote.trim()).map((a) => ({ ...a, theme: a.theme.trim() || null, quote: a.quote.trim() || null })) };
    try {
      if (id) { await put(`/api/research/conversations/${id}`, body); nav(`/research/${id}`); }
      else { const r = await post("/api/research/conversations", body); nav(`/research/${r.id}`); }
    } catch (x) { setErr(x); } finally { setBusy(false); }
  };
  return <>
    <p className="small mt-0"><Link to="/research">{tr("Research")}</Link></p>
    <div className="page-head"><h1 className="title-sm">{id ? tr("Change the conversation") : tr("Log a conversation")}</h1>
      {!id && <p className="sub">{tr("Business answers only. A quote is for internal use; using it outside needs the speaker's permission.")}</p>}</div>
    <form className="pl-form" onSubmit={submit}>
      <Subject value={who} onPick={pick} />
      <div className="pl-row">
        <label className="pl-field"><span>{tr("Script")}</span><select value={f.script_id} disabled={Boolean(id)} onChange={(e) => setF({ ...f, script_id: e.target.value })}>
          {scripts.items.filter((s: any) => s.active || s.id === f.script_id).map((s: any) => <option key={s.id} value={s.id}>{tr(s.title)}</option>)}</select></label>
        <label className="pl-field"><span>{tr("Audience group")}</span><select value={f.audience_group} onChange={(e) => setF({ ...f, audience_group: e.target.value })}>
          <option value="">{tr("From the company's size")}</option>{GROUPS.map((g) => <option key={g} value={g}>{tr(GROUP[g])}</option>)}</select></label>
        <label className="pl-field"><span>{tr("Channel")}</span><select value={f.channel} onChange={(e) => setF({ ...f, channel: e.target.value })}>
          {Object.keys(CHANNEL).map((c) => <option key={c} value={c}>{tr(CHANNEL[c])}</option>)}</select></label>
      </div>
      <div className="pl-row">
        <label className="pl-field"><span>{tr("Status")}</span><select value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>
          {Object.keys(STATUS).map((c) => <option key={c} value={c}>{tr(STATUS[c])}</option>)}</select></label>
        {f.status === "held" && <label className="pl-field"><span>{tr("Held on")}</span><input type="date" required value={f.held_at} max={new Date().toISOString().slice(0, 10)}
          onChange={(e) => setF({ ...f, held_at: e.target.value })} /></label>}
        <label className="pl-field"><span>{tr("Pipedrive deal number (optional)")}</span><input inputMode="numeric" pattern="[0-9]*" value={f.crm_deal_id}
          onChange={(e) => setF({ ...f, crm_deal_id: e.target.value.replace(/\D/g, "") })} /></label>
      </div>
      {(script.intro || script.hint) && !id && <div className="rs-script-note">
        {script.intro && <><b>{tr("Invitation")}</b><p className="m-0">{tr(script.intro)}</p></>}
        {script.hint && <p className="small m-0">{tr(script.hint)}</p>}</div>}
      <fieldset className="pl-set"><legend>{tr("Answers")}</legend>
        {cur && cur.script.version !== cur.script.current_version && <p className="small muted m-0">{tr("The script has changed since. These are the questions as they were asked.")}</p>}
        {questions.map((q, i) => { const a = one(q.key); return <div key={q.key} className="rs-q">
          <label className="pl-field"><span>{i + 1}. {tr(asked(q.key) ?? q.text)}</span>
            <textarea rows={2} maxLength={4000} value={a.answer} onChange={(e) => setA(q.key, { answer: e.target.value })} /></label>
          <div className="rs-tags" role="group" aria-label={tr("What the answer was about")}>
            {TAGS.map((t) => <label key={t} className={`rs-tagpick${a.tags.includes(t) ? " is-on" : ""}`}><input type="checkbox" checked={a.tags.includes(t)}
              onChange={(e) => setA(q.key, { tags: e.target.checked ? [...a.tags, t] : a.tags.filter((x) => x !== t) })} />{tr(TAG[t])}</label>)}
          </div>
          {(a.tags.length > 0 || a.theme || a.quote) && <div className="rs-two">
            <label className="pl-field"><span>{tr("Theme, in a few words")}</span><input maxLength={80} value={a.theme} onChange={(e) => setA(q.key, { theme: e.target.value })}
              placeholder={tr("Hiring is slow")} /></label>
            <label className="pl-field"><span>{tr("A sentence to keep word for word")}</span><input maxLength={600} value={a.quote} onChange={(e) => setA(q.key, { quote: e.target.value })} /></label>
          </div>}
        </div>; })}
      </fieldset>
      <label className="pl-field"><span>{tr("Summary")}</span><textarea rows={3} maxLength={4000} value={f.summary} onChange={(e) => setF({ ...f, summary: e.target.value })} /></label>
      <label className="pl-field"><span>{tr("Meeting record (optional)")}</span><input maxLength={300} value={f.meeting_ref} onChange={(e) => setF({ ...f, meeting_ref: e.target.value })}
        placeholder={tr("A Bluedot or calendar link")} /></label>
      <div className="row gap-2"><button type="submit" className="primary" disabled={busy || !who}>{busy ? tr("Saving") : id ? tr("Save the change") : tr("Save")}</button>
        <Link className="btn ghost" to={id ? `/research/${id}` : "/research"}>{tr("Cancel")}</Link></div>
      {err ? <Err e={err} /> : null}
    </form>
  </>;
}

/* ------------------------------------------------------------------ one conversation */
export function ResearchDetail() {
  const { id } = useParams();
  const nav = useNavigate();
  const [d, setD] = useState<any>(null);
  const [err, setErr] = useState<unknown>(null);
  const [why, setWhy] = useState("");
  const [sent, setSent] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const load = () => api(`/api/research/conversations/${id}`).then(setD).catch(setErr);
  useEffect(() => { void load(); }, [id]);
  if (err && !d) return <Err e={err} />;
  if (!d) return <Skeleton rows={4} />;
  const send = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setErr(null);
    try { setSent(await post(`/api/research/conversations/${id}/pipedrive-note`, { justification: why })); await load(); } catch (x) { setErr(x); } finally { setBusy(false); }
  };
  const remove = async () => {
    if (!window.confirm(tr("Delete this conversation and its answers?"))) return;
    try { await api(`/api/research/conversations/${id}`, { method: "DELETE" }); nav("/research"); } catch (x) { setErr(x); }
  };
  const who = d.person ? [d.person.name, d.person.title].filter(Boolean).join(", ") : d.person_erased ? tr("A person whose details were erased") : null;
  return <>
    <p className="small mt-0"><Link to="/research">{tr("Research")}</Link></p>
    <div className="page-head row spread end">
      <div>
        <div className="eyebrow">{tr(KIND[d.script.kind] ?? d.script.kind)}</div>
        <h1 className="title-sm">{tr(d.script.title)}</h1>
        <p className="sub">{who && <>{d.person ? <Link to={`/people/${d.person.id}`}>{who}</Link> : who}{d.org ? " · " : ""}</>}
          {d.org && <Link to={`/accounts/${d.org.id}`}>{d.org.name}</Link>}</p>
      </div>
      {d.can.edit && <span className="row gap-2"><Link className="btn" to={`/research/${d.id}/edit`}>{tr("Change")}</Link>
        <button type="button" className="ghost" onClick={remove}>{tr("Delete")}</button></span>}
    </div>
    <div className="pl-grid">
      <div>
        {d.summary && <section className="pl-sec"><h2>{tr("Summary")}</h2><p className="m-0 rs-pre">{d.summary}</p></section>}
        <section className="pl-sec" aria-labelledby="rs-ans"><h2 id="rs-ans">{tr("Answers")}</h2>
          {d.answers.length === 0 ? <p className="small muted m-0">{d.person_erased ? tr("The answers were erased with the person's details. The conversation still counts.") : tr("No answers recorded.")}</p>
            : <ol className="rs-answers">{d.answers.map((a: any) => <li key={a.key}>
              <p className="rs-question">{tr(a.question)}</p>
              {a.answer && <p className="m-0 rs-pre">{a.answer}</p>}
              {a.quote && <blockquote>{a.quote}</blockquote>}
              {(a.tags.length > 0 || a.theme) && <p className="rs-chips">{a.tags.map((t: string) => <Badge key={t}>{tr(TAG[t])}</Badge>)}{a.theme && <span className="small muted">{a.theme}</span>}</p>}
            </li>)}</ol>}
        </section>
      </div>
      <aside>
        <section className="pl-sec"><h2>{tr("Details")}</h2>
          <dl className="rs-facts">
            <div><dt>{tr("Status")}</dt><dd>{tr(STATUS[d.status])}{d.held_at ? ` · ${fmtDate(d.held_at)}` : ""}</dd></div>
            <div><dt>{tr("Channel")}</dt><dd>{tr(CHANNEL[d.channel] ?? d.channel)}</dd></div>
            <div><dt>{tr("Audience group")}</dt><dd>{tr(GROUP[d.audience_group])}{d.market ? ` · ${tr(MARKET[d.market] ?? d.market)}` : ""}</dd></div>
            <div><dt>{tr("Logged by")}</dt><dd>{d.interviewer}</dd></div>
            <div><dt>{tr("Script version")}</dt><dd>{d.script.version}{d.script.version !== d.script.current_version ? ` (${tr("now {}", d.script.current_version)})` : ""}</dd></div>
            {d.crm_deal_id && <div><dt>{tr("Pipedrive deal")}</dt><dd>{d.crm_deal_id}</dd></div>}
            {d.meeting_ref && <div><dt>{tr("Meeting record")}</dt><dd className="rs-pre">{d.meeting_ref}</dd></div>}
          </dl>
        </section>
        <section className="pl-sec" aria-labelledby="rs-pd"><h2 id="rs-pd">{tr("Pipedrive")}</h2>
          {d.pipedrive.approval ? <p className="small m-0">{tr("A note was asked for on {}. Status: {}.", fmtDate(d.pipedrive.approval.created_at), tr(APPROVAL[d.pipedrive.approval.status] ?? d.pipedrive.approval.status))}
            {" "}{tr("A second person approves it before anything is written.")}</p>
            : d.can.send ? <form className="pl-verdict" onSubmit={send}>
              <p className="small m-0">{tr("Send the answers to the company in Pipedrive as a note. A second person approves it before anything is written.")}</p>
              <label className="pl-field"><span>{tr("Why it belongs in Pipedrive")}</span><input required maxLength={500} value={why} onChange={(e) => setWhy(e.target.value)} /></label>
              <button type="submit" disabled={busy}>{busy ? tr("Sending") : tr("Send to Pipedrive as a note")}</button></form>
            : <p className="small muted m-0">{!d.pipedrive.linked ? tr("This company is not linked to Pipedrive.") : d.status !== "held" ? tr("Only a held conversation goes to Pipedrive.")
              : tr("Only the person who logged it, or a manager, sends it to Pipedrive.")}</p>}
          {sent && <p className="okmsg mt-2" role="status">{tr("Waiting for approval.")}</p>}
          {err ? <Err e={err} /> : null}
        </section>
      </aside>
    </div>
  </>;
}

/* ------------------------------------------------------------------ change a script (sales leadership) */
export function ScriptForm() {
  const { id } = useParams();
  const nav = useNavigate();
  const [s, setS] = useState<any>(null);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { api("/api/research/scripts").then((d) => { const x = d.items.find((i: any) => i.id === id); if (!x) setErr(new Error(tr("Script not found."))); else setS({ ...x, intro: x.intro ?? "", hint: x.hint ?? "", audience_group: x.audience_group ?? "" }); }).catch(setErr); }, [id]);
  if (err && !s) return <Err e={err} />;
  if (!s) return <Skeleton rows={4} />;
  const setQ = (i: number, v: any) => setS({ ...s, questions: s.questions.map((q: any, j: number) => (i === j ? { ...q, ...v } : q)) });
  const move = (i: number, by: number) => { const q = [...s.questions]; const [x] = q.splice(i, 1); q.splice(i + by, 0, x); setS({ ...s, questions: q }); };
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setErr(null);
    try { await put(`/api/research/scripts/${id}`, { ...s, audience_group: s.audience_group || null }); nav("/research"); } catch (x) { setErr(x); } finally { setBusy(false); }
  };
  return <>
    <p className="small mt-0"><Link to="/research">{tr("Research")}</Link></p>
    <div className="page-head"><h1 className="title-sm">{tr("Change the script")}</h1>
      <p className="sub">{tr("A change to the wording raises the version. Answers already logged keep the question as it was asked.")}</p></div>
    <form className="pl-form" onSubmit={submit}>
      <label className="pl-field"><span>{tr("Title")}</span><input required maxLength={160} value={s.title} onChange={(e) => setS({ ...s, title: e.target.value })} /></label>
      <label className="pl-field"><span>{tr("Invitation message")}</span><textarea rows={3} maxLength={2000} value={s.intro} onChange={(e) => setS({ ...s, intro: e.target.value })} /></label>
      <label className="pl-field"><span>{tr("Hint for the person asking")}</span><input maxLength={1000} value={s.hint} onChange={(e) => setS({ ...s, hint: e.target.value })} /></label>
      <div className="pl-row">
        <label className="pl-field"><span>{tr("Audience group")}</span><select value={s.audience_group} onChange={(e) => setS({ ...s, audience_group: e.target.value })}>
          <option value="">{tr("Any group")}</option>{GROUPS.map((g) => <option key={g} value={g}>{tr(GROUP[g])}</option>)}</select></label>
        <label className="pl-check"><input type="checkbox" checked={s.active} onChange={(e) => setS({ ...s, active: e.target.checked })} /> {tr("In use")}</label>
      </div>
      <fieldset className="pl-set"><legend>{tr("Questions")}</legend>
        {s.questions.map((q: any, i: number) => <div key={i} className="rs-qedit">
          <label className="pl-field"><span>{tr("Key")}</span><input required pattern="[a-z0-9_]{1,40}" value={q.key} onChange={(e) => setQ(i, { key: e.target.value })} /></label>
          <label className="pl-field"><span>{tr("Question {}", i + 1)}</span><input required maxLength={400} value={q.text} onChange={(e) => setQ(i, { text: e.target.value })} /></label>
          <span className="row gap-1">
            <button type="button" className="ghost" disabled={i === 0} aria-label={tr("Move up")} onClick={() => move(i, -1)}>↑</button>
            <button type="button" className="ghost" disabled={i === s.questions.length - 1} aria-label={tr("Move down")} onClick={() => move(i, 1)}>↓</button>
            <button type="button" className="ghost" disabled={s.questions.length === 1} aria-label={tr("Remove")} onClick={() => setS({ ...s, questions: s.questions.filter((_: any, j: number) => j !== i) })}>×</button></span>
        </div>)}
        <button type="button" onClick={() => setS({ ...s, questions: [...s.questions, { key: `q${s.questions.length + 1}`, text: "" }] })}>{tr("Add a question")}</button>
      </fieldset>
      <div className="row gap-2"><button type="submit" className="primary" disabled={busy}>{busy ? tr("Saving") : tr("Save the change")}</button>
        <Link className="btn ghost" to="/research">{tr("Cancel")}</Link></div>
      {err ? <Err e={err} /> : null}
    </form>
  </>;
}
