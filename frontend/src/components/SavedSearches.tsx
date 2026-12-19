import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, post, put } from "../api";
import { tr } from "../locale";
import { Err } from "./ui";

type Saved = { id: string; kind: "tenders" | "signals" | "competitor" | "renewals"; name: string; channel: Channel; cadence: Cadence; enabled: boolean; builtin: string | null;
  link: string; last_sent_at: string | null; last_error: string | null; alerted: number; query: Record<string, unknown> };
type Builtin = { key: string; name: string; what: string; on: boolean; channel: Channel; cadence: Cadence; last_error: string | null };
type Channel = "email" | "slack" | "none";
type Cadence = "instant" | "daily" | "weekly";
type Overview = { items: Saved[]; builtins: Builtin[]; brief: { subscribed: boolean } };

const CHANNELS: [Channel, string][] = [["email", "Email"], ["slack", "Slack message"], ["none", "Only keep it"]];
const CADENCES: [Cadence, string][] = [["instant", "As soon as it appears"], ["daily", "Once a day"], ["weekly", "Once a week"]];

/** "Save this search": stores what the page is showing (its address state, and the request it sent) and tells the person about what is NEW for it
 *  from now on. What is already there is the starting point and is never alerted. Used on Tenders and Buying signals. */
export function SaveSearch({ kind, query, name }: { kind: "tenders" | "signals"; query: string; name: string }) {
  const [params] = useSearchParams();
  const [open, setOpen] = useState(false);
  const [text, setText] = useState(name);
  const [channel, setChannel] = useState<Channel>("email");
  const [cadence, setCadence] = useState<Cadence>("daily");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const save = async () => {
    setBusy(true); setErr(null);
    const filters = Object.fromEntries([...params.entries()].filter(([k]) => !["notice", "page"].includes(k)));
    const q = Object.fromEntries([...new URLSearchParams(query).entries()].filter(([k]) => !["page", "limit"].includes(k)));
    try { await post("/api/saved-searches", { kind, name: text.trim() || name, filters, query: q, channel, cadence }); setDone(true); setOpen(false); }
    catch (e) { setErr(e); } finally { setBusy(false); }
  };
  return <div className="ss-save">
    {!open && !done && <button className="link" onClick={() => setOpen(true)}>{tr("Save this search and get alerts")}</button>}
    {done && <p className="okmsg" role="status">{tr("Saved. You will hear about what is new for it, not what is already there.")} <Link to="/connections#alerts">{tr("My alerts")}</Link></p>}
    {open && <form className="ss-form" onSubmit={(e) => { e.preventDefault(); void save(); }}>
      <label>{tr("Name")} <input value={text} maxLength={120} onChange={(e) => setText(e.target.value)} /></label>
      <label>{tr("Tell me by")} <select value={channel} onChange={(e) => setChannel(e.target.value as Channel)}>{CHANNELS.map(([k, l]) => <option key={k} value={k}>{tr(l)}</option>)}</select></label>
      <label>{tr("How often")} <select value={cadence} onChange={(e) => setCadence(e.target.value as Cadence)}>{CADENCES.map(([k, l]) => <option key={k} value={k}>{tr(l)}</option>)}</select></label>
      <button className="primary" type="submit" disabled={busy || !text.trim()}>{tr("Save")}</button>
      <button className="link" type="button" onClick={() => setOpen(false)}>{tr("Cancel")}</button>
    </form>}
    <Err e={err} />
  </div>;
}

/** Follow a rival: an alert on its new confirmed moves. A published-by-rule move is labelled as such in the message. */
export function FollowRival({ firm, name }: { firm: string; name: string }) {
  const [id, setId] = useState<string | null | undefined>(undefined);
  const [err, setErr] = useState<unknown>(null);
  useEffect(() => {
    let live = true;
    api<Overview>("/api/saved-searches").then((o) => { if (live) setId(o.items.find((s) => s.kind === "competitor" && s.query.firm === firm)?.id ?? null); })
      .catch(() => { if (live) setId(null); });
    return () => { live = false; };
  }, [firm]);
  const toggle = async () => {
    setErr(null);
    try {
      if (id) { await api(`/api/saved-searches/${id}`, { method: "DELETE" }); setId(null); }
      else { const s = await post<Saved>("/api/saved-searches", { kind: "competitor", name: tr("Follow {}", name), query: { firm }, channel: "email", cadence: "daily" }); setId(s.id); }
    } catch (e) { setErr(e); }
  };
  if (id === undefined) return null;
  return <span className="ss-follow"><button className={id ? "link" : "chip"} onClick={toggle} aria-pressed={!!id}>{id ? tr("Following · stop") : tr("Follow for alerts")}</button><Err e={err} /></span>;
}

/** "My alerts" (Connections): the built-in alerts, every saved search and followed rival, and the daily brief. Each is the person's own. */
export function MyAlerts() {
  const [d, setD] = useState<Overview | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const load = () => api<Overview>("/api/saved-searches").then(setD).catch(setErr);
  useEffect(() => { void load(); }, []);
  const act = async (fn: () => Promise<unknown>) => { setErr(null); try { await fn(); await load(); } catch (e) { setErr(e); } };
  if (!d) return <section className="cn-card" id="alerts" aria-labelledby="cn-alerts"><h2 id="cn-alerts">{tr("My alerts")}</h2><Err e={err} /></section>;
  const own = d.items.filter((s) => !s.builtin);
  return <section className="cn-card" id="alerts" aria-labelledby="cn-alerts">
    <h2 id="cn-alerts">{tr("My alerts")}</h2>
    <p className="small muted">{tr("Alerts go only to you, and only for what is new after you switch them on. Nothing is sent to a client or written to the CRM.")}</p>
    <label className="ss-row"><input type="checkbox" checked={d.brief.subscribed} onChange={(e) => act(() => put("/api/alerts/brief", { on: e.target.checked }))} />
      {" "}{tr("Send me the daily brief email on working days")}</label>
    {d.builtins.length > 0 && <>
      <h3>{tr("Ready-made alerts")}</h3>
      <ul className="ss-list">{d.builtins.map((b) => <li key={b.key}>
        <label className="ss-row"><input type="checkbox" checked={b.on} onChange={(e) => act(() => put(`/api/alerts/builtin/${b.key}`, { on: e.target.checked, channel: b.channel === "none" ? "email" : b.channel, cadence: b.cadence }))} />
          {" "}<b>{tr(b.name)}</b></label>
        <span className="small muted">{tr(b.what)}</span>
        {b.last_error && <span className="small warnline">{b.last_error}</span>}
      </li>)}</ul></>}
    <h3>{tr("Saved searches and followed rivals")}</h3>
    {own.length === 0 ? <p className="small muted">{tr("None yet. Use “Save this search and get alerts” on Tenders or Buying signals, or Follow on a rival's page.")}</p>
      : <ul className="ss-list">{own.map((s) => <li key={s.id}>
        <Link to={s.link}><b>{s.name}</b></Link>
        <select aria-label={tr("Tell me by")} value={s.channel} onChange={(e) => act(() => api(`/api/saved-searches/${s.id}`, { method: "PATCH", body: JSON.stringify({ channel: e.target.value }) }))}>
          {CHANNELS.map(([k, l]) => <option key={k} value={k}>{tr(l)}</option>)}</select>
        <select aria-label={tr("How often")} value={s.cadence} onChange={(e) => act(() => api(`/api/saved-searches/${s.id}`, { method: "PATCH", body: JSON.stringify({ cadence: e.target.value }) }))}>
          {CADENCES.map(([k, l]) => <option key={k} value={k}>{tr(l)}</option>)}</select>
        <button className="link" onClick={() => act(() => api(`/api/saved-searches/${s.id}`, { method: "DELETE" }))}>{tr("Delete")}</button>
        {s.last_error && <span className="small warnline">{s.last_error}</span>}
      </li>)}</ul>}
    <Err e={err} />
  </section>;
}
