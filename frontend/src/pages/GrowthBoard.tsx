import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtDate, put } from "../api";
import { number, tr } from "../locale";
import { Empty, Err, PageHeader, Skeleton, humanize } from "../components/ui";
import "../styles/pilots.css";
import "../styles/clients.css";
import "../styles/growth.css";

/* Growth board for clients (backend: ri/growth.py, api/growth.py; build 13, AI 12). Protect, Expand and Advocacy against Market (our
   signals at the client), Client (Pipedrive) and Internal (the account owner's own note). Each item is a fact and a suggestion for the
   owner. Nothing here goes into outreach, so there are no campaign links. No money: the client book has that. */

type Item = any;
type Cells = Record<string, Record<string, Item[]>>;
const ROWS: [string, string, string][] = [["protect", "Protect", "Keep the work we have"], ["expand", "Expand", "Win more work"], ["advocacy", "Advocacy", "Get them to speak for us"]];
const COLS: [string, string, string][] = [["market", "Market", "Our signals"], ["client", "Client", "From Pipedrive"], ["internal", "Internal", "The owner's note"]];
const ADV: Record<string, string> = { reference: "Gives a reference", intro: "Introduced us to someone", case_study: "Agreed to a case study" };

function fact(x: Item): string {
  switch (x.code) {
    case "signal": return `${x.rule_id} · ${humanize(x.reason_code)}`;
    case "negative": return tr("A reason to stop or wait ({})", x.rule_id);
    case "hiring": return tr(x.n === 1 ? "{} open engineering role" : "{} open engineering roles", number(x.n)) + (x.titles?.length ? `: ${x.titles.join(", ")}` : "");
    case "ending": return x.date ? tr("The work ends on {}", fmtDate(x.date)) : tr("The work ends soon");
    case "no_contact": return x.days != null ? tr("No contact for {} days", x.days) : tr("No contact logged");
    case "champion_left": return x.now_at ? tr("{} has left; now at {}", x.name, x.now_at) : tr("{} has left", x.name);
    case "on_hold": return tr(x.n === 1 ? "{} deal on hold" : "{} deals on hold", number(x.n));
    case "open_roles": return tr(x.n === 1 ? "{} open role in delivery" : "{} open roles in delivery", number(x.n));
    case "advocate": return tr("Speaks for us: {}", tr(ADV[x.kind] ?? x.kind).toLowerCase());
    case "long_client": return tr("We have worked together for {} months", x.months);
    case "note": return x.text;
    default: return x.code;
  }
}

function Cell({ items }: { items: Item[] }) {
  if (!items.length) return <span className="gr-none">–</span>;
  return <ul className="gr-items">{items.map((x, i) => <li key={i}>
    <span className={x.code === "note" ? "gr-note" : undefined}>{fact(x)}</span>
    {x.next && <small>{tr(x.next)}</small>}
    {x.code === "note" && <small className="muted">{x.by} · {fmtDate(x.at)}</small>}</li>)}</ul>;
}

/** One client's nine cells as a table: rows are the goals, columns where the fact comes from. */
export function GrowthGrid({ cells, label }: { cells: Cells; label: string }) {
  return <div className="table-wrap gr-wrap" tabIndex={0} role="region" aria-label={label}>
    <table className="gr-table">
      <thead><tr><td />{COLS.map(([k, l, h]) => <th key={k} scope="col">{tr(l)}<small>{tr(h)}</small></th>)}</tr></thead>
      <tbody>{ROWS.map(([r, l, h]) => <tr key={r}><th scope="row">{tr(l)}<small>{tr(h)}</small></th>
        {COLS.map(([k]) => <td key={k} data-col={tr(COLS.find((c) => c[0] === k)![1])}><Cell items={cells[r][k]} /></td>)}</tr>)}</tbody>
    </table>
  </div>;
}

export default function GrowthBoard() {
  const [d, setD] = useState<any>(null);
  const [err, setErr] = useState<unknown>(null);
  const [mine, setMine] = useState(false);
  const [pick, setPick] = useState<[string, string] | null>(null);
  useEffect(() => { setD(null); api(`/api/growth${mine ? "?mine=true" : ""}`).then(setD).catch(setErr); }, [mine]);
  const list = !d ? [] : (d.clients as any[]).filter((c) => !pick || c.cells[pick[0]][pick[1]].length > 0);
  return <>
    <PageHeader eyebrow="Reports" title="Growth board" sub="For each client: what to protect, where to expand and who could speak for us, from our signals, from Pipedrive and from what only the account owner knows. Suggestions for the owner; none of it goes into outreach." />
    {err ? <Err e={err} /> : !d ? <Skeleton rows={4} /> : <>
      {d.can_mine && <div className="cl-filter" role="group" aria-label={tr("Whose clients")}>
        <button type="button" aria-pressed={!mine} onClick={() => setMine(false)}>{tr("All clients")}</button>
        <button type="button" aria-pressed={mine} onClick={() => setMine(true)}>{tr("My clients")}</button></div>}
      {d.clients.length === 0 ? <Empty title="No clients to show">{mine ? tr("No client in the client book has you as its Pipedrive owner.")
        : tr("No running work in the Delivery Clients pipeline and no sales deal won in the last three years.")}</Empty> : <>
        <div className="table-wrap gr-wrap" role="region" aria-label={tr("Clients per cell")}>
          <table className="gr-table gr-sum">
            <thead><tr><td />{COLS.map(([k, l, h]) => <th key={k} scope="col">{tr(l)}<small>{tr(h)}</small></th>)}</tr></thead>
            <tbody>{ROWS.map(([r, l, h]) => <tr key={r}><th scope="row">{tr(l)}<small>{tr(h)}</small></th>
              {COLS.map(([k]) => { const n = d.totals[r][k]; const on = pick?.[0] === r && pick?.[1] === k;
                return <td key={k}><button type="button" className="gr-count" aria-pressed={on} disabled={!n} onClick={() => setPick(on ? null : [r, k])}>
                  <b>{number(n)}</b> <small>{tr(n === 1 ? "client" : "clients")}</small></button></td>; })}</tr>)}</tbody>
          </table>
        </div>
        {pick && <p className="small">{tr("Showing clients with something under {} and {}.", tr(ROWS.find((x) => x[0] === pick[0])![1]), tr(COLS.find((x) => x[0] === pick[1])![1]))}{" "}
          <button type="button" className="linkish" onClick={() => setPick(null)}>{tr("Show all")}</button></p>}
        <ul className="gr-clients">{list.map((c: any) => <li key={c.account_id ?? c.crm_org_id ?? c.name} className="pl-card">
          <div className="pl-card-head">{c.account_id ? <Link to={`/accounts/${c.account_id}`}><b>{c.name}</b></Link> : <b>{c.name}</b>}
            <span className="small muted">{[c.owner ? tr("Owner: {}", c.owner) : tr("No owner in Pipedrive"), c.ends_on ? tr("ends {}", fmtDate(c.ends_on)) : null].filter(Boolean).join(" · ")}</span></div>
          <GrowthGrid cells={c.cells} label={tr("Growth board for {}", c.name)} />
          {!c.account_id && <p className="small muted m-0">{tr("Link this Pipedrive organisation to an account to add the owner's note.")}</p>}
        </li>)}</ul>
      </>}
    </>}
  </>;
}

/** On a client's company page: its nine cells, and the note its owner (or a manager) keeps. Nothing for a company that is not a client. */
export function ClientGrowth({ orgId }: { orgId: string }) {
  const [d, setD] = useState<any>(null);
  const [edit, setEdit] = useState(false);
  const [f, setF] = useState<Record<string, string>>({ protect: "", expand: "", advocacy: "" });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  useEffect(() => { api(`/api/growth/${orgId}`).then(setD).catch(() => setD(null)); }, [orgId]);
  if (!d?.client) return null;
  const notes = (r: string) => d.client.cells[r].internal[0]?.text ?? "";
  const open = () => { setF({ protect: notes("protect"), expand: notes("expand"), advocacy: notes("advocacy") }); setEdit(true); };
  const save = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setErr(null);
    try { const r = await put(`/api/growth/${orgId}/note`, f); setD({ ...d, client: r.client }); setEdit(false); } catch (x) { setErr(x); } finally { setBusy(false); }
  };
  return <section className="gr-panel" aria-labelledby="gr-h">
    <div className="gr-head"><h2 id="gr-h">{tr("Grow this client")}</h2><Link className="small" to="/growth">{tr("Growth board")}</Link></div>
    <GrowthGrid cells={d.client.cells} label={tr("Growth board for {}", d.client.name)} />
    {d.can_edit && !edit && <p className="m-0"><button type="button" className="linkish" onClick={open}>{tr("Write the owner's note")}</button></p>}
    {edit && <form className="gr-form" onSubmit={save}>
      {ROWS.map(([r, l, h]) => <label key={r} className="pl-field"><span>{tr(l)} <small className="muted">{tr(h)}</small></span>
        <textarea rows={2} maxLength={600} value={f[r]} onChange={(e) => setF({ ...f, [r]: e.target.value })}
          placeholder={tr(r === "protect" ? "For example: a delivery gap or a risk" : r === "expand" ? "For example: tech debt or the next phase we could take on" : "For example: a sponsor who is happy with us")} /></label>)}
      {err ? <Err e={err} /> : null}
      <div className="row gap-2"><button type="submit" className="primary" disabled={busy}>{tr("Save")}</button>
        <button type="button" disabled={busy} onClick={() => setEdit(false)}>{tr("Cancel")}</button></div>
    </form>}
  </section>;
}
