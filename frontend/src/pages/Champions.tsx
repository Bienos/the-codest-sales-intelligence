import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtDate, put } from "../api";
import { number, tr } from "../locale";
import { Badge, Empty, Err, Skeleton } from "../components/ui";
import "../styles/pilots.css";
import "../styles/champions.css";

/* Past champions (backend: ri/champions.py, api/champions.py): who bought from us or championed a deal, where they work now and when that
   was last checked. A move to a target account becomes a REL-03 signal that Today puts first; a champion who left a client is a risk on the
   client book. The monthly look-up ships switched off. */

const STATUS: Record<string, [string, string]> = { moved: ["Moved", "ok"], at_client: ["Still at the client", ""], unknown: ["Employer not known", "warn"] };
const FILTERS: [string, string][] = [["", "All"], ["moved", "Moved"], ["at_client", "Still at the client"], ["unknown", "Employer not known"]];

export default function Champions() {
  const [d, setD] = useState<any>(null);
  const [err, setErr] = useState<unknown>(null);
  const [f, setF] = useState("");
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<any[] | null>(null);
  const [busy, setBusy] = useState("");
  const load = () => api("/api/champions").then(setD).catch(setErr);
  useEffect(() => { void load(); }, []);
  useEffect(() => {
    if (q.trim().length < 2) { setHits(null); return; }
    const c = new AbortController();
    const t = setTimeout(() => api(`/api/pilots/pool-search?q=${encodeURIComponent(q.trim())}`, { signal: c.signal }).then((x) => setHits(x.people)).catch(() => undefined), 250);
    return () => { clearTimeout(t); c.abort(); };
  }, [q]);
  const mark = async (id: string, value: boolean | null) => {
    setBusy(id); setErr(null);
    try { await put(`/api/people/${id}/champion`, { mark: value }); setQ(""); await load(); } catch (x) { setErr(x); } finally { setBusy(""); }
  };
  if (err && !d) return <Err e={err} />;
  if (!d) return <Skeleton rows={4} />;
  const items = d.items.filter((x: any) => !f || x.status === f);
  const r = d.recheck;
  return <>
    <div className="page-head">
      <div className="eyebrow">{tr("Accounts")}</div>
      <h1>{tr("Champions")}</h1>
      <p className="sub">{tr("People who bought from us or championed a deal, where they work now and when that was last checked. When one moves to a target account, Today shows it first, with a note from the colleague who knew them.")}</p>
    </div>
    <p className={`ch-check${r.enabled ? "" : " is-off"}`} role="status">
      {!r.enabled ? tr("The monthly check is switched off. Switched on, it looks up each past champion's current employer once a month. Until then, moves show when Pipedrive or a search records them.")
        : !r.provider_ready ? tr("The monthly check is switched on but has neither Exa with the AI key nor an Apollo key, so nothing is looked up.")
        : r.provider === "exa" ? tr("Checked once a month by searching public profiles with Exa and reading them with Claude: ${} of ${} used this month.", r.used.toFixed(2), r.cap.toFixed(2))
        : tr("Checked once a month with Apollo: {} of {} credits used this month.", number(r.used), number(r.cap))}
    </p>
    <div className="ch-bar">
      <div className="ch-filters" role="group" aria-label={tr("Show")}>
        {FILTERS.map(([k, label]) => <button key={k} type="button" className="chip" aria-pressed={f === k} onClick={() => setF(k)}>
          {tr(label)} <b>{number(k ? d.counts[k] ?? 0 : d.items.length)}</b></button>)}
      </div>
      {d.can_mark && <div className="ch-add">
        <label className="pl-field"><span>{tr("Mark someone a past champion")}</span>
          <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={tr("Type a name")} /></label>
        {hits && <div className="pl-hits">{hits.length ? hits.map((x: any) => <button type="button" key={x.id} className="chip" disabled={busy === x.id}
          onClick={() => void mark(x.id, true)}>+ {x.name}{x.company ? ` · ${x.company}` : ""}</button>) : <span className="small muted">{tr("Nothing found.")}</span>}</div>}
      </div>}
    </div>
    {err ? <Err e={err} /> : null}
    {d.items.length === 0 ? <Empty title="No past champions yet">{tr("Contacts on won deals in Pipedrive show here once the next sync has run. You can also mark someone by hand.")}</Empty>
      : items.length === 0 ? <p className="small muted">{tr("Nobody in this group.")}</p>
      : <ul className="ch-list" aria-label={tr("Champions")}>{items.map((x: any) => { const [st, sk] = STATUS[x.status]; return <li key={x.person_id} className="ch-row">
        <div className="ch-who">
          <Link to={`/people/${x.person_id}`}><b>{x.name}</b></Link>
          <span className="row gap-2"><Badge kind={sk}>{st}</Badge>{x.now?.is_target && x.status === "moved" && <Badge kind="info">{tr("Target account")}</Badge>}
            {x.suppressed && <Badge kind="bad">{tr("Do not contact")}</Badge>}</span>
        </div>
        <dl className="ch-facts">
          <div><dt>{tr("Champion at")}</dt><dd>{x.client ? <Link to={`/accounts/${x.client.id}`}>{x.client.name}</Link> : "–"}</dd></div>
          <div><dt>{tr("Works now")}</dt><dd>{x.now ? <>{x.now.title ? `${x.now.title}, ` : ""}<Link to={`/accounts/${x.now.org_id}`}>{x.now.org}</Link></> : tr("Not known")}</dd></div>
          <div><dt>{tr("Knew them")}</dt><dd>{x.owner ?? "–"}</dd></div>
          <div><dt>{tr("Checked")}</dt><dd>{x.checked_at ? fmtDate(x.checked_at) : tr("Not checked yet")}</dd></div>
        </dl>
        <p className="small muted m-0">{x.reasons.map((k: string) => tr(d.reasons[k] ?? k)).join(" · ")}</p>
        {d.can_mark && <div className="row gap-2">
          {x.reasons.includes("marked") && x.reasons.length === 1 ? <button type="button" className="ghost" disabled={busy === x.person_id} onClick={() => void mark(x.person_id, null)}>{tr("Remove the mark")}</button>
            : <button type="button" className="ghost" disabled={busy === x.person_id} onClick={() => void mark(x.person_id, false)}>{tr("Not a champion")}</button>}
        </div>}
      </li>; })}</ul>}
  </>;
}
