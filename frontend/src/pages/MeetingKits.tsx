import { FormEvent, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, fmtDate, fmtDateTime, post, put } from "../api";
import { tr } from "../locale";
import { Badge, Empty, Err, Skeleton } from "../components/ui";
import "../styles/pilots.css";
import "../styles/meetings.css";

/* Meeting kit (build 9; backend: ri/meeting_kit.py, api/meeting_kits.py). Before the call: the readiness check that holds the technical team
   until the problem, the buyer, the attendees and an agenda shared a day ahead are in place; the invite with the agenda and the recording note;
   the consent given for this meeting. After the call: the follow-up email and the proposal outline, drafted from the meeting summary in two
   steps and checked by the brand rules. Nothing here sends anything. */

const KIND: Record<string, string> = { discovery: "Discovery call", technical: "Technical call", follow_up: "Follow-up call" };
const STATUS: Record<string, [string, string]> = { planned: ["Planned", "info"], held: ["Held", "ok"], cancelled: ["Cancelled", ""] };
const CONSENT: [string, string][] = [["not_asked", "Not asked yet"], ["asked", "Asked, no answer yet"], ["agreed", "Everyone agreed"], ["declined", "Declined: no recording"]];
const LANG: Record<string, string> = { en: "English", de: "German", pl: "Polish" };
const MARK: Record<string, string> = { ok: "✓", fail: "✗" };
const BREAK: Record<string, string> = { em_dash: "No em or en dashes.", exclamation: "No exclamation marks.", avoid_word: "A word from the avoid list.",
  generated_copy_pattern: "A stock phrase.", blocked_name: "A name that must never appear.", blocked_market: "The US is never mentioned.",
  brand_name: "Write \"The Codest\", never \"Codest\" alone.", internal_language: "Internal words such as ICP or funnel.", claim_reworded: "An approved claim in other words.",
  claim_not_usable: "A claim that is not cleared.", claim_not_declared: "The responsibility promise needs its approved wording.",
  number_not_in_source: "A number that is not in the meeting summary.", placeholder: "An unknown placeholder.", link_or_address: "A link or an email address.",
  too_long: "Too long.", paragraph_long: "Paragraphs are one or two sentences.", empty: "Empty." };

const toLocal = (iso?: string | null) => { if (!iso) return ""; const d = new Date(iso); const z = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${z(d.getMonth() + 1)}-${z(d.getDate())}T${z(d.getHours())}:${z(d.getMinutes())}`; };

function Copy({ text, what }: { text: string; what: string }) {
  const [done, setDone] = useState(false);
  return <button type="button" className="btn" onClick={() => void navigator.clipboard?.writeText(text).then(() => { setDone(true); window.setTimeout(() => setDone(false), 1500); }).catch(() => undefined)}>
    {done ? tr("Copied") : tr("Copy {}", tr(what))}</button>;
}

function Review({ r }: { r: any }) {
  if (!r) return null;
  if (r.passed) return <p className="mk-check is-ok small m-0">{tr("Checked by the brand rules: no breaks.")}</p>;
  return <div className="mk-check is-bad small"><b>{tr("Fix before sending:")}</b>
    <ul className="tight">{r.breaks.map((b: any, i: number) => <li key={i}>{tr(BREAK[b.code] ?? b.code)} <span className="muted">{b.detail}</span></li>)}</ul></div>;
}

/* ------------------------------------------------------------------ the list */
export function MeetingKitList() {
  const [d, setD] = useState<any>(null);
  const [err, setErr] = useState<unknown>(null);
  useEffect(() => { api("/api/meeting-kits").then(setD).catch(setErr); }, []);
  return <>
    <div className="page-head row spread end">
      <div>
        <div className="eyebrow">{tr("Outreach")}</div>
        <h1>{tr("Meeting kit")}</h1>
        <p className="sub">{tr("Plan each meeting with a prospect: the problem, who attends, an agenda sent a day ahead and the recording note. After the call, draft the follow-up and the proposal outline from the summary.")}</p>
      </div>
      <Link className="btn primary" to="/meetings/new">{tr("Plan a meeting")}</Link>
    </div>
    {err ? <Err e={err} /> : !d ? <Skeleton rows={3} /> : <>
      {d.settings.retention_days <= 0 && <p className="pl-locked">{tr("How long recordings are kept is not set yet, so every invite carries a placeholder. An administrator sets it (RI_RECORDING_RETENTION_DAYS).")}</p>}
      {d.items.length === 0 ? <Empty title="No meetings planned yet">{tr("Plan the first one: the company, the problem in their words and who attends.")}</Empty>
        : <ul className="pl-list" aria-label={tr("Meetings")}>{d.items.map((x: any) => { const [st, sk] = STATUS[x.status];
          return <li key={x.id} className="pl-card">
            <div className="pl-card-head"><Link to={`/meetings/${x.id}`}><b>{x.title}</b></Link>
              <span className="row gap-2"><Badge kind={sk}>{st}</Badge>
                {x.status === "planned" && <Badge kind={x.readiness.ready ? "ok" : "warn"}>{x.readiness.ready ? tr("Ready") : tr("{} to do", String(x.readiness.missing.length))}</Badge>}
                {x.drafts_status === "ready" && <Badge kind="info">{tr("Drafts ready")}</Badge>}</span></div>
            <p className="small muted m-0">{[x.company.name, tr(KIND[x.kind]), x.planned_at ? fmtDateTime(x.planned_at) : tr("no date yet"),
              tr(x.people === 1 ? "{} attendee" : "{} attendees", String(x.people)), x.owner].join(" · ")}</p>
          </li>; })}</ul>}
    </>}
  </>;
}

/* ------------------------------------------------------------------ plan or change a meeting */
function CompanyPicker({ value, onPick }: { value: any; onPick: (x: any) => void }) {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<any[] | null>(null);
  useEffect(() => {
    if (q.trim().length < 2) { setHits(null); return; }
    const c = new AbortController();
    const t = setTimeout(() => api(`/api/meeting-kits/company-search?q=${encodeURIComponent(q.trim())}`, { signal: c.signal }).then((r) => setHits(r.accounts)).catch(() => undefined), 250);
    return () => { clearTimeout(t); c.abort(); };
  }, [q]);
  if (value) return <p className="m-0">{value.name} <button type="button" className="linkish" onClick={() => onPick(null)}>{tr("Change")}</button></p>;
  return <div className="pl-pool">
    <input type="search" required value={q} onChange={(e) => setQ(e.target.value)} placeholder={tr("Type a company")} aria-label={tr("Company")} />
    {hits && <div className="pl-hits">{hits.map((a) => <button type="button" key={a.id} className="chip" onClick={() => onPick(a)}>+ {a.name}</button>)}
      {!hits.length && <span className="small muted">{tr("Nothing found.")}</span>}</div>}
  </div>;
}

export function MeetingKitForm() {
  const { id } = useParams();
  const nav = useNavigate();
  const [f, setF] = useState<any>({ title: "", kind: "discovery", planned_at: "", language: "en", problem: "", agenda: "", status: "planned" });
  const [org, setOrg] = useState<any>(null);
  const [cur, setCur] = useState<any>(null);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!id) return;
    api(`/api/meeting-kits/${id}`).then((d) => { setCur(d); setOrg(d.company);
      setF({ title: d.title, kind: d.kind, planned_at: toLocal(d.planned_at), language: d.language, problem: d.problem ?? "", agenda: d.agenda ?? "", status: d.status }); }).catch(setErr);
  }, [id]);
  if (id && !cur) return err ? <Err e={err} /> : <Skeleton rows={4} />;
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setErr(null);
    const body = { ...f, planned_at: f.planned_at ? new Date(f.planned_at).toISOString() : null, organization_id: org?.id };
    try {
      if (id) { await put(`/api/meeting-kits/${id}`, body); nav(`/meetings/${id}`); }
      else { const r = await post("/api/meeting-kits", body); nav(`/meetings/${r.id}`); }
    } catch (x) { setErr(x); } finally { setBusy(false); }
  };
  return <>
    <p className="small mt-0"><Link to="/meetings">{tr("Meeting kit")}</Link></p>
    <div className="page-head"><h1 className="title-sm">{id ? tr("Change the meeting") : tr("Plan a meeting")}</h1>
      {!id && <p className="sub">{tr("Write the problem in their words. The technical team joins once the buyer is invited and the agenda went out a day ahead.")}</p>}</div>
    <form className="pl-form" onSubmit={submit}>
      <div className="pl-field"><span>{tr("Company")}</span>{id ? <p className="m-0">{org?.name}</p> : <CompanyPicker value={org} onPick={setOrg} />}</div>
      <label className="pl-field"><span>{tr("Title")}</span><input required maxLength={160} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })}
        placeholder={tr("Disputes platform: first conversation")} /></label>
      <div className="pl-row">
        <label className="pl-field"><span>{tr("Kind")}</span><select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
          {Object.entries(KIND).map(([k, l]) => <option key={k} value={k}>{tr(l)}</option>)}</select></label>
        <label className="pl-field"><span>{tr("When")}</span><input type="datetime-local" value={f.planned_at} onChange={(e) => setF({ ...f, planned_at: e.target.value })} /></label>
        <label className="pl-field"><span>{tr("Language of the invite")}</span><select value={f.language} onChange={(e) => setF({ ...f, language: e.target.value })}>
          {Object.entries(LANG).map(([k, l]) => <option key={k} value={k}>{tr(l)}</option>)}</select></label>
      </div>
      <label className="pl-field"><span>{tr("The problem, in their words")}</span><textarea maxLength={1000} rows={3} value={f.problem} onChange={(e) => setF({ ...f, problem: e.target.value })}
        placeholder={tr("Card disputes take nine days to settle.")} /></label>
      <label className="pl-field"><span>{tr("Agenda, one point a line")}</span><textarea maxLength={2000} rows={4} value={f.agenda} onChange={(e) => setF({ ...f, agenda: e.target.value })}
        placeholder={tr("Leave empty for the standard 30 minutes: introductions, your challenge, a first step.")} /></label>
      {id && <label className="pl-field"><span>{tr("Status")}</span><select value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>
        {Object.entries(STATUS).map(([k, [l]]) => <option key={k} value={k}>{tr(l)}</option>)}</select></label>}
      {id && cur.agenda_shared_at && <p className="small muted m-0">{tr("Changing the agenda means it has to be sent again.")}</p>}
      <div className="row gap-2"><button type="submit" className="primary" disabled={busy || !org || !f.title.trim()}>{id ? tr("Save") : tr("Plan the meeting")}</button>
        <Link className="btn" to={id ? `/meetings/${id}` : "/meetings"}>{tr("Cancel")}</Link></div>
      {err ? <Err e={err} /> : null}
    </form>
  </>;
}

/* ------------------------------------------------------------------ one meeting */
function Attendees({ d, reload }: { d: any; reload: () => void }) {
  const [list, setList] = useState<any[]>(d.attendees);
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<any[] | null>(null);
  const [err, setErr] = useState<unknown>(null);
  useEffect(() => { setList(d.attendees); }, [d]);
  useEffect(() => {
    if (q.trim().length < 2) { setHits(null); return; }
    const c = new AbortController();
    const t = setTimeout(() => api(`/api/pilots/pool-search?q=${encodeURIComponent(q.trim())}`, { signal: c.signal }).then((r) => setHits(r.people)).catch(() => undefined), 250);
    return () => { clearTimeout(t); c.abort(); };
  }, [q]);
  const save = async (next: any[]) => { setErr(null); setList(next);
    try { await put(`/api/meeting-kits/${d.id}/people`, { people: next.map((x) => ({ person_id: x.id, is_buyer: Boolean(x.is_buyer) })) }); reload(); } catch (x) { setErr(x); } };
  if (!d.can.names) return <p className="small muted m-0">{tr(d.people === 1 ? "{} attendee" : "{} attendees", String(d.people))}</p>;
  return <>
    {list.length === 0 ? <p className="small muted mt-0">{tr("Nobody from their side yet.")}</p>
      : <ul className="mk-people">{list.map((x) => <li key={x.id}>
        <span><Link to={`/people/${x.id}`}>{x.name}</Link><small>{[x.title, x.company].filter(Boolean).join(", ")}</small></span>
        {d.can.edit ? <label className="pl-check"><input type="checkbox" checked={Boolean(x.is_buyer)} onChange={(e) => void save(list.map((y) => y.id === x.id ? { ...y, is_buyer: e.target.checked } : y))} /> {tr("Buyer")}</label>
          : x.is_buyer ? <Badge kind="info">{tr("Buyer")}</Badge> : null}
        {d.can.edit && <button type="button" className="linkish" aria-label={tr("Remove {}", x.name)} onClick={() => void save(list.filter((y) => y.id !== x.id))}>×</button>}
      </li>)}</ul>}
    {d.attendees_hidden > 0 && <p className="small muted m-0">{tr("{} more you cannot see.", String(d.attendees_hidden))}</p>}
    {d.can.edit && <div className="pl-pool mk-add">
      <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={tr("Add someone from their side")} aria-label={tr("Add an attendee")} />
      {hits && <div className="pl-hits">{hits.map((x) => <button type="button" key={x.id} className="chip" onClick={() => { setQ(""); if (!list.some((y) => y.id === x.id)) void save([...list, { ...x, is_buyer: false }]); }}>
        + {x.name}{x.company ? ` · ${x.company}` : ""}</button>)}{!hits.length && <span className="small muted">{tr("Nothing found.")}</span>}</div>}
    </div>}
    <p className="small muted mb-0">{tr("The buyer holds the budget or owns the problem. The technical team needs them in the room.")}</p>
    {err ? <Err e={err} /> : null}
  </>;
}

function Consent({ d, reload }: { d: any; reload: () => void }) {
  const [v, setV] = useState(d.consent_detail.value);
  const [note, setNote] = useState(d.consent_detail.note ?? "");
  const [err, setErr] = useState<unknown>(null);
  const save = async (e: FormEvent) => { e.preventDefault(); setErr(null); try { await put(`/api/meeting-kits/${d.id}/consent`, { consent: v, note }); reload(); } catch (x) { setErr(x); } };
  const c = d.consent_detail;
  return <>
    <p className="small muted mt-0">{tr("Ask at the start of each meeting. Joining is not agreeing, and a no changes nothing about the call.")}</p>
    {d.can.edit ? <form className="pl-verdict" onSubmit={save}>
      <fieldset><legend className="sr-only">{tr("Recording consent")}</legend>
        {CONSENT.map(([k, l]) => <label key={k} className="pl-check"><input type="radio" name="consent" checked={v === k} onChange={() => setV(k)} /> {tr(l)}</label>)}</fieldset>
      {d.can.names && <label className="pl-field"><span>{tr("Note (optional)")}</span><input maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} /></label>}
      <button type="submit" disabled={v === c.value && note === (c.note ?? "")}>{tr("Save")}</button>
      {err ? <Err e={err} /> : null}
    </form> : <p className="m-0"><b>{tr(CONSENT.find(([k]) => k === c.value)?.[1] ?? c.value)}</b></p>}
    {c.at && <p className="small muted mb-0">{tr("Noted by {} on {}.", c.by, fmtDateTime(c.at))}</p>}
  </>;
}

function After({ d, reload }: { d: any; reload: () => void }) {
  const a = d.after;
  const [meetings, setMeetings] = useState<any[] | null>(null);
  const [paste, setPaste] = useState(false);
  const [text, setText] = useState("");
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (d.can.names) api(`/api/meeting-kits/${d.id}/bluedot`).then((r) => setMeetings(r.items)).catch(() => setMeetings([])); }, [d.id, d.can.names]);
  useEffect(() => {
    if (a.drafts_status !== "queued" && a.drafts_status !== "running") return;
    const t = window.setTimeout(reload, 4000);
    return () => window.clearTimeout(t);
  }, [a.drafts_status, d.updated_at]);
  const act = async (fn: () => Promise<unknown>) => { setErr(null); setBusy(true); try { await fn(); reload(); } catch (x) { setErr(x); } finally { setBusy(false); } };
  if (!d.can.names) return <p className="small muted m-0">{tr("What was said in the meeting shows to people who may see contacts.")}</p>;
  const fu = a.follow_up;
  const ol = a.outline;
  const outlineText = ol ? `${ol.title}\n\n${ol.sections.map((s: any) => `${s.heading}\n${s.points.map((p: string) => `- ${p}`).join("\n")}`).join("\n\n")}` : "";
  return <>
    {!a.has_summary ? <>
      <p className="small muted mt-0">{tr("Start from the meeting summary: the Bluedot meeting, or paste the notes.")}</p>
      {meetings && meetings.length > 0 && d.can.edit && <ul className="mk-meetings">{meetings.map((m) => <li key={`${m.user_id}:${m.key}`}>
        <span><b>{m.title ?? tr("Meeting")}</b><small>{fmtDateTime(m.occurred_at)} · {m.owner_name}</small>{m.gist && <small className="mk-gist">{m.gist}</small>}</span>
        <button type="button" disabled={busy} onClick={() => void act(() => put(`/api/meeting-kits/${d.id}/summary`, { meeting_user_id: m.user_id, meeting_key: m.key }))}>{tr("Use this meeting")}</button>
      </li>)}</ul>}
      {meetings && meetings.length === 0 && <p className="small muted">{tr("No Bluedot meeting with this company yet.")}</p>}
      {d.can.edit && (paste ? <form className="pl-form" onSubmit={(e) => { e.preventDefault(); void act(() => put(`/api/meeting-kits/${d.id}/summary`, { summary: text })); }}>
        <label className="pl-field"><span>{tr("Meeting summary")}</span><textarea required rows={6} maxLength={20000} value={text} onChange={(e) => setText(e.target.value)} /></label>
        <div className="row gap-2"><button type="submit" className="primary" disabled={busy || !text.trim()}>{tr("Save the summary")}</button>
          <button type="button" className="ghost" onClick={() => setPaste(false)}>{tr("Cancel")}</button></div></form>
        : <button type="button" className="linkish" onClick={() => setPaste(true)}>{tr("Paste the summary instead")}</button>)}
    </> : <>
      <details className="mk-summary"><summary>{a.meeting_linked ? tr("Summary from Bluedot") : tr("Pasted summary")}</summary><p className="small">{a.summary}</p>
        {d.can.edit && <button type="button" className="linkish small" onClick={() => void act(() => put(`/api/meeting-kits/${d.id}/summary`, { summary: null }))}>{tr("Remove the summary")}</button>}</details>
      {a.drafts_status === "none" && (d.ai_ready ? d.can.edit && <button type="button" className="primary" disabled={busy} onClick={() => void act(() => post(`/api/meeting-kits/${d.id}/drafts`))}>
        {tr("Draft the follow-up and the outline")}</button> : <p className="small muted">{tr("AI is not set up, so drafts are not written here. The summary is kept.")}</p>)}
      {(a.drafts_status === "queued" || a.drafts_status === "running") && <p className="small" role="status">{tr("Writing the drafts. This takes about a minute.")}</p>}
      {a.drafts_status === "failed" && <><p className="small" role="alert">{tr("The drafts could not be written: {}", a.drafts_error ?? "")}</p>
        {d.can.edit && d.ai_ready && <button type="button" disabled={busy} onClick={() => void act(() => post(`/api/meeting-kits/${d.id}/drafts`))}>{tr("Try again")}</button>}</>}
      {a.drafts_status === "ready" && fu && ol && <div className="mk-drafts">
        <p className="small muted m-0">{tr("Drafted on {}. Read them, change what is wrong and send them yourself.", fmtDateTime(a.drafted_at))}</p>
        <div className="mk-draft"><div className="row spread"><h3>{tr("Follow-up email")}</h3><Copy text={`${fu.subject}\n\n${fu.body}`} what="the email" /></div>
          <p className="m-0"><b>{fu.subject}</b></p><p className="mk-body">{fu.body}</p><Review r={a.review?.follow_up} /></div>
        <div className="mk-draft"><div className="row spread"><h3>{tr("Proposal outline")}</h3><Copy text={outlineText} what="the outline" /></div>
          <p className="m-0"><b>{ol.title}</b></p>
          {ol.sections.map((s: any, i: number) => <div key={i} className="mk-sec"><b>{s.heading}</b><ul className="tight">{s.points.map((p: string, j: number) => <li key={j}>{p}</li>)}</ul></div>)}
          <Review r={a.review?.outline} /></div>
        {d.can.edit && <button type="button" className="linkish small" disabled={busy} onClick={() => void act(() => post(`/api/meeting-kits/${d.id}/drafts`))}>{tr("Draft them again")}</button>}
      </div>}
    </>}
    {err ? <Err e={err} /> : null}
  </>;
}

export function MeetingKitDetail() {
  const { id } = useParams();
  const nav = useNavigate();
  const [d, setD] = useState<any>(null);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const load = () => api(`/api/meeting-kits/${id}`).then(setD).catch(setErr);
  useEffect(() => { void load(); }, [id]);
  if (err && !d) return <Err e={err} />;
  if (!d) return <Skeleton rows={5} />;
  const [st, sk] = STATUS[d.status];
  const r = d.readiness;
  const inv = d.invite;
  const shared = async () => { setBusy(true); setErr(null); try { await post(`/api/meeting-kits/${d.id}/agenda-shared`); await load(); } catch (x) { setErr(x); } finally { setBusy(false); } };
  const remove = async () => { if (!window.confirm(tr("Delete this meeting kit?"))) return;
    try { await api(`/api/meeting-kits/${d.id}`, { method: "DELETE" }); nav("/meetings"); } catch (x) { setErr(x); } };
  return <>
    <p className="small mt-0"><Link to="/meetings">{tr("Meeting kit")}</Link></p>
    <div className="page-head row spread end">
      <div><h1 className="title-sm">{d.title}</h1>
        <p className="sub"><Link to={`/accounts/${d.company.id}`}>{d.company.name}</Link> · {[tr(KIND[d.kind]), d.planned_at ? fmtDateTime(d.planned_at) : tr("no date yet"),
          tr("invite in {}", tr(LANG[d.language]))].join(" · ")}</p></div>
      <span className="row gap-2"><Badge kind={sk}>{st}</Badge>
        {d.can.edit && <><Link className="btn" to={`/meetings/${d.id}/edit`}>{tr("Change")}</Link>
          <button type="button" className="ghost" onClick={() => void remove()}>{tr("Delete")}</button></>}</span>
    </div>
    {err ? <Err e={err} /> : null}
    <div className="pl-grid">
      <div className="pl-main">
        <section className="pl-sec pl-o1" aria-labelledby="mk-h-ready"><h2 id="mk-h-ready">{tr("Before the call")}</h2>
          {d.kind === "technical" && <p className={`mk-banner ${r.book_technical ? "is-ok" : ""}`}>{r.book_technical ? tr("Ready to book the technical team.")
            : tr("Hold the technical team until the list below is done.")}</p>}
          <div className="pl-gate"><ul>{[...r.checks, ...r.info].map((c: any) => <li key={c.key} className={c.ok ? "is-ok" : c.key === "consent" ? "" : "is-fail"}>
            <span className="pl-mark" aria-hidden="true">{c.ok ? MARK.ok : c.key === "consent" ? "…" : MARK.fail}</span>
            <span><b>{tr(c.label)}</b>{c.key === "consent" && <small>{tr("Shown, never holding the call.")}</small>}</span>
            <span className="pl-state">{c.ok ? tr("done") : tr("to do")}</span></li>)}</ul></div>
          {d.problem && <p className="m-0"><b>{tr("The problem")}:</b> {d.problem}</p>}
        </section>
        <section className="pl-sec pl-o3" aria-labelledby="mk-h-inv"><h2 id="mk-h-inv">{tr("Invite")}</h2>
          <p className="small muted mt-0">{tr("The agenda and the recording note, ready to paste into your calendar invite. Send it at least a day before the call.")}</p>
          {inv.warnings.map((w: any) => <p key={w.code} className="pl-locked small">{w.code === "retention_not_set"
            ? tr("Say how long recordings are kept before sending this. An administrator sets it (RI_RECORDING_RETENTION_DAYS).")
            : tr("This is the standard agenda. Write your own for this meeting.")}</p>)}
          <div className="mk-invite"><p className="m-0"><b>{inv.subject}</b></p><p className="mk-body">{inv.body}</p></div>
          <Review r={inv.review} />
          <div className="row gap-2 mk-actions"><Copy text={`${inv.subject}\n\n${inv.body}`} what="the invite" />
            {d.can.edit && d.agenda && <button type="button" disabled={busy} onClick={() => void shared()}>{d.agenda_shared_at ? tr("Mark as sent again") : tr("Mark the agenda as sent")}</button>}
            {d.agenda_shared_at && <span className="small muted">{tr("Agenda sent on {}.", fmtDateTime(d.agenda_shared_at))}</span>}
            {!d.agenda && <span className="small muted">{tr("Write this meeting's agenda to mark it sent.")}</span>}</div>
        </section>
        <section className="pl-sec pl-o4" aria-labelledby="mk-h-after"><h2 id="mk-h-after">{tr("After the call")}</h2><After d={d} reload={load} /></section>
      </div>
      <aside className="pl-rail">
        <section className="pl-sec pl-o2" aria-labelledby="mk-h-people"><h2 id="mk-h-people">{tr("Who attends from their side")}</h2><Attendees d={d} reload={load} /></section>
        <section className="pl-sec pl-o5" aria-labelledby="mk-h-consent"><h2 id="mk-h-consent">{tr("Recording consent")}</h2><Consent key={d.updated_at} d={d} reload={load} /></section>
        <p className="small muted pl-o8">{tr("Planned by {} on {}.", d.owner, fmtDate(d.created_at))}</p>
      </aside>
    </div>
  </>;
}
