import { FormEvent, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, fmtDate, fmtDateTime, post, put } from "../api";
import { number, tr } from "../locale";
import { Badge, Empty, Err, Skeleton } from "../components/ui";
import "../styles/forecast.css";
import "../styles/pilots.css";

/* Pilot board (backend: ri/pilots.py, api/pilots.py). A pilot is registered before it starts and locks at its start date; each Monday a
   frozen row keeps its figures and the gate as they stood. People, not events; opens never count. A manager records the verdict, and
   graduating does not switch on automatic sending. */

const pct = (v: number | null | undefined) => (v == null ? "–" : `${(v * 100).toFixed(1)}%`);
const STATUS: Record<string, [string, string]> = { planned: ["Not started", ""], running: ["Running", "info"], decided: ["Decided", "ok"] };
const FIELD: Record<string, string> = { name: "name", hypothesis: "hypothesis", play_id: "play", channel: "channel", lemlist_campaign_ids: "linked campaigns",
  pool_org_ids: "pool accounts", person_ids: "pool people", pool_note: "how the pool was chosen", gate_type: "what it is judged on", gate: "the gate",
  stop_rule: "stop rule", starts_on: "start date" };
const OUTCOME: Record<string, [string, string]> = { passes: ["Gate passed", "ok"], fails: ["Gate not met", "bad"], not_yet: ["Not yet", "info"] };
const VERDICTS: [string, string][] = [["graduate", "Graduate"], ["rewrite", "Rewrite once"], ["drop", "Drop"]];
const LABELS: [string, string][] = [["interested", "Interested"], ["not_now", "Not now"], ["no", "No"], ["wrong_person", "Wrong person"],
  ["out_of_office", "Out of office"], ["unsure", "Unsure"]];
const CHANNEL: Record<string, string> = { email: "Email", linkedin: "LinkedIn", phone: "Phone", mixed: "Mixed" };
const MARK: Record<string, string> = { ok: "✓", fail: "✗", not_yet: "…" };

/** The gate as a checklist: each line ✓, ✗ or "not yet", and when the minimum was reached. */
export function GateList({ g }: { g: any }) {
  return <div className="pl-gate">
    <ul>{g.items.map((i: any) => <li key={i.key} className={`is-${i.state}`}>
      <span className="pl-mark" aria-hidden="true">{MARK[i.state]}</span>
      <span><b>{tr(i.label_t.t, ...i.label_t.a)}</b><small>{tr(i.value_t.t, ...i.value_t.a)}</small></span>
      <span className="pl-state">{i.state === "ok" ? tr("met") : i.state === "fail" ? tr("not met") : tr("not yet")}</span>
    </li>)}</ul>
    <p className="small muted m-0">{g.minimum_reached_on ? tr("Minimum reached on {}.", fmtDate(g.minimum_reached_on))
      : tr("The minimum is reached on {} at the earliest.", fmtDate(g.minimum_due_on))}</p>
  </div>;
}

export function PilotList() {
  const [d, setD] = useState<any>(null);
  const [err, setErr] = useState<unknown>(null);
  useEffect(() => { api("/api/pilots").then(setD).catch(setErr); }, []);
  return <>
    <div className="page-head row spread end">
      <div>
        <div className="eyebrow">{tr("Outreach")}</div>
        <h1>{tr("Pilots")}</h1>
        <p className="sub">{tr("Try a play by hand first. Register the pilot before it starts, read its figures every Monday, and decide against the gate.")}</p>
      </div>
      <Link className="btn primary" to="/pilots/new">{tr("Register a pilot")}</Link>
    </div>
    {err ? <Err e={err} /> : !d ? <Skeleton rows={3} /> : d.items.length === 0 ? <Empty title="No pilots yet">
      {tr("Register the first pilot with its hypothesis, pool and gate before it starts. From the start date the registration is locked.")}</Empty>
      : <ul className="pl-list" aria-label={tr("Pilots")}>{d.items.map((x: any) => { const [st, sk] = STATUS[x.status]; const [oc, ok] = OUTCOME[x.gate.outcome];
        return <li key={x.id} className="pl-card">
          <div className="pl-card-head"><Link to={`/pilots/${x.id}`}><b>{x.name}</b></Link>
            <span className="row gap-2"><Badge kind={sk}>{st}</Badge>{x.status !== "planned" && <Badge kind={ok}>{oc}</Badge>}</span></div>
          <p className="small muted m-0">{[x.play_id, tr(CHANNEL[x.channel] ?? x.channel), tr("starts {}", fmtDate(x.starts_on)),
            x.gate_type === "meetings" ? tr("judged on meetings held") : null].filter(Boolean).join(" · ")}</p>
          <dl className="pl-nums">
            <div><dt>{tr("Contacted")}</dt><dd>{number(x.figures.contacted)}</dd></div>
            <div><dt>{tr("Positive")}</dt><dd>{number(x.figures.positive)} <small>{pct(x.figures.positive_rate)}</small></dd></div>
            <div><dt>{tr("Meetings held")}</dt><dd>{number(x.figures.meetings)}</dd></div>
            <div><dt>{tr("Minimum")}</dt><dd>{x.gate.minimum_reached_on ? fmtDate(x.gate.minimum_reached_on) : tr("not yet")}</dd></div>
          </dl>
        </li>; })}</ul>}
  </>;
}

/* ------------------------------------------------------------------ register or change a pilot */
function PoolPicker({ orgs, people, setOrgs, setPeople }: { orgs: any[]; people: any[]; setOrgs: (x: any[]) => void; setPeople: (x: any[]) => void }) {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<any>(null);
  useEffect(() => {
    if (q.trim().length < 2) { setHits(null); return; }
    const c = new AbortController();
    const t = setTimeout(() => api(`/api/pilots/pool-search?q=${encodeURIComponent(q.trim())}`, { signal: c.signal }).then(setHits).catch(() => undefined), 250);
    return () => { clearTimeout(t); c.abort(); };
  }, [q]);
  const add = (list: any[], set: (x: any[]) => void, x: any) => { if (!list.some((y) => y.id === x.id)) set([...list, x]); };
  return <div className="pl-pool">
    <label className="pl-field"><span>{tr("Add accounts or people")}</span>
      <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={tr("Type a company or a name")} /></label>
    {hits && <div className="pl-hits">
      {hits.accounts.map((a: any) => <button type="button" key={a.id} className="chip" onClick={() => add(orgs, setOrgs, a)}>+ {a.name}</button>)}
      {hits.people.map((x: any) => <button type="button" key={x.id} className="chip" onClick={() => add(people, setPeople, x)}>+ {x.name}{x.company ? ` · ${x.company}` : ""}</button>)}
      {!hits.accounts.length && !hits.people.length && <span className="small muted">{tr("Nothing found.")}</span>}
    </div>}
    {(orgs.length > 0 || people.length > 0) && <ul className="pl-chosen">
      {orgs.map((a) => <li key={a.id}>{a.name} <button type="button" className="linkish" aria-label={tr("Remove {}", a.name)} onClick={() => setOrgs(orgs.filter((y) => y.id !== a.id))}>×</button></li>)}
      {people.map((x) => <li key={x.id}>{x.name} <button type="button" className="linkish" aria-label={tr("Remove {}", x.name)} onClick={() => setPeople(people.filter((y) => y.id !== x.id))}>×</button></li>)}
    </ul>}
  </div>;
}

export function PilotForm() {
  const { id } = useParams();
  const nav = useNavigate();
  const [opt, setOpt] = useState<any>(null);
  const [cur, setCur] = useState<any>(null);
  const [f, setF] = useState<any>({ name: "", hypothesis: "", play_id: "", channel: "email", lemlist_campaign_ids: [], pool_note: "", gate_type: "rates",
    gate: {}, stop_rule: "", starts_on: "", reason: "" });
  const [orgs, setOrgs] = useState<any[]>([]);
  const [people, setPeople] = useState<any[]>([]);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { api("/api/pilots/options").then(setOpt).catch(setErr); }, []);
  useEffect(() => {
    if (!id) return;
    api(`/api/pilots/${id}`).then((d) => {
      setCur(d);
      setF({ ...d.registration, play_id: d.registration.play_id ?? "", pool_note: d.registration.pool_note ?? "", stop_rule: d.registration.stop_rule ?? "", reason: "" });
      setOrgs(d.pool.accounts); setPeople(d.pool.people);
    }).catch(setErr);
  }, [id]);
  if (err && !opt) return <Err e={err} />;
  if (!opt || (id && !cur)) return <Skeleton rows={4} />;
  const gate = { ...opt.gate_defaults[f.gate_type], ...f.gate };
  const setGate = (k: string, v: any) => setF({ ...f, gate: { ...f.gate, [k]: v } });
  const locked = Boolean(cur?.locked);
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setErr(null);
    const body = { ...f, play_id: f.play_id || null, pool_org_ids: orgs.map((x) => x.id), person_ids: people.map((x) => x.id),
      gate: Object.fromEntries(Object.keys(opt.gate_defaults[f.gate_type]).map((k) => [k, gate[k]])) };
    try {
      if (id) { await put(`/api/pilots/${id}`, body); nav(`/pilots/${id}`); }
      else { const r = await post("/api/pilots", body); nav(`/pilots/${r.id}`); }
    } catch (x) { setErr(x); } finally { setBusy(false); }
  };
  const num = (k: string, label: string, pctUnit = false) => <label className="pl-field pl-num" key={k}><span>{tr(label)}</span>
    <input type="number" min={0} step={pctUnit ? 0.5 : 1} value={pctUnit ? +(gate[k] * 100).toFixed(2) : gate[k]}
      onChange={(e) => setGate(k, pctUnit ? Number(e.target.value) / 100 : Number(e.target.value))} />{pctUnit && <em>%</em>}</label>;
  return <>
    <p className="small mt-0"><Link to="/pilots">{tr("Pilots")}</Link></p>
    <div className="page-head"><h1 className="title-sm">{id ? tr("Change the pilot") : tr("Register a pilot")}</h1>
      {!id && <p className="sub">{tr("Write down what you expect before it starts. From the start date the registration is locked, so the result is judged against what was planned.")}</p>}</div>
    {locked && <p className="pl-locked">{tr("This pilot has started, so its registration is locked. A change needs a reason and is kept with the pilot.")}</p>}
    <form className="pl-form" onSubmit={submit}>
      <label className="pl-field"><span>{tr("Name")}</span><input required maxLength={120} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })}
        placeholder={tr("Card 1: Hiring is the bottleneck, UK and Sweden")} /></label>
      <label className="pl-field"><span>{tr("Hypothesis")}</span><textarea required maxLength={2000} rows={3} value={f.hypothesis} onChange={(e) => setF({ ...f, hypothesis: e.target.value })}
        placeholder={tr("Financial services firms hiring several engineers at once will answer a short note about extra capacity.")} /></label>
      <div className="pl-row">
        <label className="pl-field"><span>{tr("Play")}</span><select value={f.play_id} onChange={(e) => setF({ ...f, play_id: e.target.value })}>
          <option value="">{tr("None")}</option>{opt.plays.map((x: any) => <option key={x.id} value={x.id}>{x.id} {tr(x.name)}</option>)}</select></label>
        <label className="pl-field"><span>{tr("Channel")}</span><select value={f.channel} onChange={(e) => setF({ ...f, channel: e.target.value })}>
          {opt.channels.map((c: string) => <option key={c} value={c}>{tr(CHANNEL[c] ?? c)}</option>)}</select></label>
        <label className="pl-field"><span>{tr("Starts on")}</span><input type="date" required value={f.starts_on} onChange={(e) => setF({ ...f, starts_on: e.target.value })} /></label>
      </div>
      <fieldset className="pl-set"><legend>{tr("Linked lemlist campaigns")}</legend>
        {opt.campaigns.length === 0 ? <p className="small muted m-0">{tr("No lemlist campaigns yet. A pilot run by hand can name its people below instead.")}</p>
          : <div className="pl-camps">{opt.campaigns.map((c: any) => <label key={c.id} className="pl-check"><input type="checkbox" checked={f.lemlist_campaign_ids.includes(c.id)}
            onChange={(e) => setF({ ...f, lemlist_campaign_ids: e.target.checked ? [...f.lemlist_campaign_ids, c.id] : f.lemlist_campaign_ids.filter((x: string) => x !== c.id) })} />
            {c.name} <small className="muted">{tr("{} leads", c.leads)}</small></label>)}</div>}
      </fieldset>
      <fieldset className="pl-set"><legend>{tr("Pool")}</legend>
        <p className="small muted mt-0">{tr("People sent an email in a linked campaign are in the pool. Add accounts (everyone working there) or named people for a pilot run by hand.")}</p>
        <PoolPicker orgs={orgs} people={people} setOrgs={setOrgs} setPeople={setPeople} />
        <label className="pl-field"><span>{tr("How the pool was chosen")}</span><input maxLength={1000} value={f.pool_note} onChange={(e) => setF({ ...f, pool_note: e.target.value })}
          placeholder={tr("P1 and P2 financial services in the UK and Sweden with CAP-01 in the last 30 days")} /></label>
      </fieldset>
      <fieldset className="pl-set"><legend>{tr("Gate")}</legend>
        <div className="row gap-3">
          <label className="pl-check"><input type="radio" name="gt" checked={f.gate_type === "rates"} onChange={() => setF({ ...f, gate_type: "rates", gate: {} })} /> {tr("Judged on rates")}</label>
          <label className="pl-check"><input type="radio" name="gt" checked={f.gate_type === "meetings"} onChange={() => setF({ ...f, gate_type: "meetings", gate: {} })} /> {tr("Judged on meetings held (a small warm pool)")}</label>
        </div>
        <div className="pl-gate-edit">
          {f.gate_type === "rates" && num("min_people", "At least this many people")}
          {num("min_weeks", "and at least this many weeks")}
          {f.gate_type === "rates" && num("positive_rate", "Positive replies at least", true)}
          {num("min_meetings", "Meetings held at least")}
          {num("max_bounce_rate", "Bounces under", true)}
        </div>
        <p className="small muted m-0">{tr("Defaults from the plan: 100 people or 6 weeks, whichever comes later; positive replies 2% or more and at or above opt-outs; one meeting; bounces under 2%; no spam complaint.")}</p>
      </fieldset>
      <label className="pl-field"><span>{tr("Stop rule")}</span><input maxLength={1000} value={f.stop_rule} onChange={(e) => setF({ ...f, stop_rule: e.target.value })}
        placeholder={tr("Stop at once on a spam complaint or bounces over 5%")} /></label>
      {locked && <label className="pl-field"><span>{tr("Why it changes")}</span><input required maxLength={500} value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} /></label>}
      <div className="row gap-2"><button type="submit" className="primary" disabled={busy}>{busy ? tr("Saving") : id ? tr("Save the change") : tr("Register")}</button>
        <Link className="btn ghost" to={id ? `/pilots/${id}` : "/pilots"}>{tr("Cancel")}</Link></div>
      {err ? <Err e={err} /> : null}
    </form>
  </>;
}

/* ------------------------------------------------------------------ one pilot */
function Weeks({ d }: { d: any }) {
  const rows = [...d.weeks.map((w: any) => ({ key: w.week_of, label: fmtDate(w.week_of), f: w.figures, g: w.gate.outcome, frozen: true })),
    ...(d.status !== "planned" && !d.verdict ? [{ key: "live", label: tr("So far"), f: d.live, g: d.gate.outcome, frozen: false }] : [])];
  if (!rows.length) return <p className="small muted">{tr("The first row is written on the first Monday after the start.")}</p>;
  return <div className="table-wrap"><table className="fc-table pl-weeks">
    <caption className="sr-only">{tr("Figures each Monday")}</caption>
    <thead><tr><th>{tr("Monday")}</th><th className="num">{tr("Contacted")}</th><th className="num">{tr("Positive")}</th><th className="num">{tr("Opt-outs")}</th>
      <th className="num">{tr("Bounces")}</th><th className="num">{tr("Meetings held")}</th><th className="num">{tr("Days to reply")}</th><th>{tr("Gate")}</th></tr></thead>
    <tbody>{rows.map((r) => <tr key={r.key} className={r.frozen ? "" : "pl-live"}>
      <th scope="row">{r.label}</th><td className="num">{number(r.f.contacted)}</td>
      <td className="num">{number(r.f.positive)}<small>{pct(r.f.positive_rate)}</small></td>
      <td className="num">{number(r.f.optouts)}<small>{pct(r.f.optout_rate)}</small></td>
      <td className="num">{number(r.f.bounced)}<small>{pct(r.f.bounce_rate)}</small></td>
      <td className="num">{number(r.f.meetings)}</td><td className="num">{r.f.median_days_to_reply ?? "–"}</td>
      <td><Badge kind={OUTCOME[r.g][1]}>{OUTCOME[r.g][0]}</Badge></td></tr>)}</tbody>
  </table></div>;
}

function Replies({ items, reload }: { items: any[]; reload: () => void }) {
  const [err, setErr] = useState<unknown>(null);
  if (!items.length) return <p className="small muted m-0">{tr("No replies in the linked campaigns yet.")}</p>;
  const save = async (id: string, label: string) => { setErr(null); try { await put(`/api/replies/${encodeURIComponent(id)}/label`, { label: label || null }); reload(); } catch (e) { setErr(e); } };
  return <><ul className="pl-replies">{items.map((r) => <li key={r.id}>
    <div><Link to={`/people/${r.person_id}`}>{r.name}</Link> <span className="small muted">{r.company} · {fmtDateTime(r.happened_at)}</span>
      {r.text && <p className="small m-0">{r.text}</p>}</div>
    <label className="pl-label"><span className="sr-only">{tr("What the reply asks for")}</span>
      <select value={r.label ?? ""} onChange={(e) => void save(r.id, e.target.value)}>
        <option value="">{r.type.toLowerCase().includes("interested") ? tr("Interested (lemlist)") : tr("Not labelled")}</option>
        {LABELS.map(([k, l]) => <option key={k} value={k}>{tr(l)}</option>)}</select></label>
  </li>)}</ul>{err ? <Err e={err} /> : null}</>;
}

function VerdictForm({ id, onSaved }: { id: string; onSaved: () => void }) {
  const [v, setV] = useState("graduate");
  const [note, setNote] = useState("");
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const save = async (e: FormEvent) => { e.preventDefault(); setBusy(true); setErr(null);
    try { await put(`/api/pilots/${id}/verdict`, { verdict: v, note }); onSaved(); } catch (x) { setErr(x); } finally { setBusy(false); } };
  return <form className="pl-verdict" onSubmit={save}>
    <fieldset><legend className="small"><b>{tr("Record the verdict")}</b></legend>
      {VERDICTS.map(([k, l]) => <label key={k} className="pl-check"><input type="radio" name="verdict" checked={v === k} onChange={() => setV(k)} /> {tr(l)}</label>)}</fieldset>
    <label className="pl-field"><span>{tr("What it rests on")}</span><input required maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} /></label>
    <button type="submit" className="primary" disabled={busy || !note.trim()}>{tr("Save the verdict")}</button>
    <p className="small muted m-0">{tr("Graduating does not switch on automatic sending. That is decided play by play.")}</p>
    {err ? <Err e={err} /> : null}
  </form>;
}

function Spam({ d, onSaved }: { d: any; onSaved: () => void }) {
  const [n, setN] = useState<number>(d.spam_complaints);
  const [err, setErr] = useState<unknown>(null);
  return <form className="row gap-2 pl-spam" onSubmit={async (e) => { e.preventDefault(); try { await put(`/api/pilots/${d.id}/spam`, { count: n }); onSaved(); } catch (x) { setErr(x); } }}>
    <label className="pl-field pl-num"><span>{tr("Spam complaints received")}</span><input type="number" min={0} value={n} onChange={(e) => setN(Number(e.target.value))} /></label>
    <button type="submit" disabled={n === d.spam_complaints}>{tr("Save")}</button>{err ? <Err e={err} /> : null}
  </form>;
}

export function PilotDetail() {
  const { id } = useParams();
  const [d, setD] = useState<any>(null);
  const [err, setErr] = useState<unknown>(null);
  const load = () => api(`/api/pilots/${id}`).then(setD).catch(setErr);
  useEffect(() => { void load(); }, [id]);
  if (err && !d) return <Err e={err} />;
  if (!d) return <Skeleton rows={5} />;
  const [st, sk] = STATUS[d.status];
  const [oc, ok] = OUTCOME[d.gate.outcome];
  return <>
    <p className="small mt-0"><Link to="/pilots">{tr("Pilots")}</Link></p>
    <div className="page-head row spread end">
      <div><h1 className="title-sm">{d.name}</h1>
        <p className="sub">{[d.play ? `${d.play.id} ${tr(d.play.name)}` : null, tr(CHANNEL[d.channel] ?? d.channel), tr("starts {}", fmtDate(d.starts_on)),
          d.gate_type === "meetings" ? tr("judged on meetings held") : tr("judged on rates")].filter(Boolean).join(" · ")}</p></div>
      <span className="row gap-2"><Badge kind={sk}>{st}</Badge>{d.status !== "planned" && <Badge kind={ok}>{oc}</Badge>}
        {!d.verdict && <Link className="btn" to={`/pilots/${d.id}/edit`}>{d.locked ? tr("Change (with a reason)") : tr("Change")}</Link>}</span>
    </div>
    <div className="pl-grid">
      <div className="pl-main">
        <section className="pl-sec pl-o1" aria-labelledby="pl-h-hyp"><h2 id="pl-h-hyp">{tr("Hypothesis")}</h2><p className="m-0">{d.hypothesis}</p>
          {d.stop_rule && <p className="small mb-0"><b>{tr("Stop rule")}:</b> {d.stop_rule}</p>}</section>
        <section className="pl-sec pl-o3" aria-labelledby="pl-h-weeks"><h2 id="pl-h-weeks">{tr("Each Monday")}</h2>
          <p className="small muted mt-0">{tr("People, not events. Opens never count. A Monday row is frozen: the figures a decision was made on never move.")}</p>
          <Weeks d={d} /></section>
        <section className="pl-sec pl-o4" aria-labelledby="pl-h-rep"><h2 id="pl-h-rep">{tr("Replies")}</h2>
          <p className="small muted mt-0">{tr("Mark what each reply asks for. A reply marked interested counts as positive; your mark wins over lemlist's.")}</p>
          <Replies items={d.replies} reload={load} /></section>
      </div>
      <aside className="pl-rail">
        <section className="pl-sec pl-o2" aria-labelledby="pl-h-gate"><h2 id="pl-h-gate">{tr("The gate")}</h2><GateList g={d.gate} /></section>
        <section className="pl-sec pl-o5" aria-labelledby="pl-h-verdict"><h2 id="pl-h-verdict">{tr("Verdict")}</h2>
          {d.verdict ? <p className="m-0"><b>{tr(d.verdict.label)}</b>. {d.verdict.note} <span className="small muted">{tr("{}, {}", d.verdict.by, fmtDate(d.verdict.at))}</span></p>
            : d.status === "planned" ? <p className="small muted m-0">{tr("Recorded by a manager once the pilot has run.")}</p>
            : d.can.decide ? <VerdictForm id={d.id} onSaved={load} /> : <p className="small muted m-0">{tr("A manager records it: graduate, rewrite once or drop.")}</p>}
        </section>
        <section className="pl-sec pl-o6" aria-labelledby="pl-h-pool"><h2 id="pl-h-pool">{tr("Pool")}</h2>
          {d.pool_note && <p className="small muted mt-0">{d.pool_note}</p>}
          {d.campaigns.length > 0 && <><p className="small m-0"><b>{tr("Everyone emailed in these lemlist campaigns:")}</b></p>
            <ul className="tight small">{d.campaigns.map((c: any) => <li key={c.id}>{c.name}</li>)}</ul></>}
          {d.pool.size > 0 && <p className="small m-0"><b>{tr("{} people at the pool accounts or named:", number(d.pool.size))}</b></p>}
          {d.pool.accounts.length > 0 && <p className="small m-0">{d.pool.accounts.map((a: any) => a.name).join(", ")}{d.pool.accounts_total > d.pool.accounts.length ? ` +${d.pool.accounts_total - d.pool.accounts.length}` : ""}</p>}
          {d.pool.people.length > 0 && <ul className="tight small">{d.pool.people.map((x: any) => <li key={x.id}><Link to={`/people/${x.id}`}>{x.name}</Link>{x.company ? `, ${x.company}` : ""}</li>)}</ul>}
          {d.status !== "planned" && <Spam d={d} onSaved={load} />}
        </section>
        {d.changes.length > 0 && <section className="pl-sec pl-o7" aria-labelledby="pl-h-ch"><h2 id="pl-h-ch">{tr("Changed after the start")}</h2>
          <ul className="tight small">{d.changes.map((c: any, i: number) => <li key={i}>{fmtDate(c.changed_at)}, {c.changed_by}: {Object.keys(c.after).map((k) => tr(FIELD[k] ?? k)).join(", ")}. {tr("Why")}: {c.reason}</li>)}</ul></section>}
        <p className="small muted pl-o8">{tr("Registered by {} on {}.", d.created_by, fmtDate(d.created_at))}</p>
      </aside>
    </div>
  </>;
}
