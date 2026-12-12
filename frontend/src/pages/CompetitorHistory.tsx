import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { number, tr } from "../locale";
import { Skeleton } from "../components/ui";

/* Read-only histories, each loaded only when opened:
   - EvidenceDrawer: every dated reading behind ONE fact of one firm, opened from the value it supports (GET .../observations?predicate=);
   - FactHistory: the dated observations behind the profile facts (GET /api/competitors/{key}/observations, ri/competitor_observations.py);
   - Adverts: the firm's adverts on its own job board, advert by advert (GET /api/competitors/{key}/jobs, ri/competitor_hiring.py). */

type Obs = { id: number; predicate: string; value: number | null; text: string | null; unit: string | null; asOf: string | null; source: string | null;
  grade: string | null; completeness: string | null; extractor: string | null; recordedAt: string };
const FACT: Record<string, string> = {
  headcount: "People", revenue: "Revenue (as reported)", ownership: "Ownership", hero: "Homepage headline", "jobs.open": "Open roles on justjoin.it",
  "clutch.rating": "Clutch rating", "clutch.reviews": "Clutch reviews", "clutch.rate": "Hourly rate on Clutch", "clutch.min": "Smallest project on Clutch",
  "roles.total": "Open roles on their own job system", "roles.ai": "AI and data roles", "roles.sales": "Sales roles in our markets", "roles.fs": "Finance-domain roles",
  "aws.tier": "AWS partner tier", "aws.certifications": "AWS certifications", "aws.competencies": "AWS competencies", "aws.case_studies": "AWS case studies",
};
const host = (u?: string | null) => { try { return new URL(u || "").hostname.replace(/^www\./, ""); } catch { return ""; } };
const day = (s?: string | null) => (s ? s.slice(0, 10) : "–");

/** The evidence behind one fact: a button beside the value opens a dialog with every dated reading of that fact for that firm, newest
 *  first, with its source, grade and whether the reading was complete. The dialog is the browser's own (focus stays inside, Escape closes,
 *  focus returns to the button). Only readings are shown: a value never recorded as a reading (seeded by hand) says so. */
export function EvidenceDrawer({ firm, name, predicate }: { firm: string; name: string; predicate: keyof typeof FACT | string }) {
  const box = useRef<HTMLDialogElement>(null);
  const [items, setItems] = useState<Obs[] | null>(null);
  const [failed, setFailed] = useState(false);
  const label = tr(FACT[predicate] ?? predicate);
  const open = () => {
    box.current?.showModal();
    if (items === null) api<{ items: Obs[] }>(`/api/competitors/${firm}/observations?predicate=${encodeURIComponent(predicate)}&limit=50`)
      .then((r) => setItems(r.items)).catch(() => setFailed(true));
  };
  return <>
    <button type="button" className="ct-ev" onClick={open} aria-haspopup="dialog">{tr("Evidence")}<span className="sr-only">: {name}, {label}</span></button>
    <dialog ref={box} className="ct-evd" aria-labelledby={`ev-${firm}-${predicate}`} onClick={(e) => { if (e.target === box.current) box.current?.close(); }}>
      <div className="ct-evd-in">
        <header><h3 id={`ev-${firm}-${predicate}`} className="ct-h">{tr("{}: {}", name, label)}</h3>
          <button type="button" className="ct-addbtn" onClick={() => box.current?.close()}>{tr("Close")}</button></header>
        <p className="xs muted">{tr("Every reading of this fact, newest first: the date the source gives, when we read it, the source and its grade. A partial reading is marked and never counted as a fall.")}</p>
        {failed ? <p className="small muted">{tr("Could not load the history.")}</p> : !items ? <Skeleton rows={3} />
          : items.length === 0 ? <p className="small muted">{tr("No dated readings: this value was entered by hand or before readings were kept. Check its source.")}</p>
          : <div className="ct-scroll"><table className="ct-data"><thead><tr><th>{tr("As of")}</th><th>{tr("Value")}</th><th>{tr("Source")}</th></tr></thead>
            <tbody>{items.map((o) => <tr key={o.id}>
              <td className="small ct-nw">{o.asOf || <span className="muted">{tr("undated")}</span>}<div className="xs muted">{tr("read {}", day(o.recordedAt))}</div></td>
              <td className="small">{o.text ?? (o.value != null ? `${number(o.value)}${o.unit ? ` ${tr(o.unit)}` : ""}` : "–")}
                {o.completeness && o.completeness !== "complete" && <div className="xs muted">{tr("partial reading")}</div>}</td>
              <td className="small">{o.source ? <a href={o.source} target="_blank" rel="noopener noreferrer">{host(o.source) || tr("source")}</a> : "–"}
                {o.grade && <span className="xs muted"> · {tr(o.grade)}</span>}</td></tr>)}</tbody></table></div>}
      </div>
    </dialog>
  </>;
}

export function FactHistory({ firm }: { firm: string }) {
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<Obs[] | null>(null);
  const [next, setNext] = useState<number | null>(null);
  const [failed, setFailed] = useState(false);
  const more = (before?: number | null) => api<{ items: Obs[]; nextBefore: number | null }>(`/api/competitors/${firm}/observations?limit=50${before ? `&before=${before}` : ""}`)
    .then((r) => { setItems((x) => [...(before ? x ?? [] : []), ...r.items]); setNext(r.nextBefore); }).catch(() => setFailed(true));
  useEffect(() => { setItems(null); setNext(null); setFailed(false); if (open) void more(); }, [firm, open]);   // eslint-disable-line react-hooks/exhaustive-deps
  return <details className="card ct-track" onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}>
    <summary><h3 className="ct-h">{tr("How these facts changed")}</h3></summary>
    <p className="xs muted">{tr("Every reading behind the facts above, newest first, with the date the source gives, its source and grade. A partial reading is marked and never counted as a fall.")}</p>
    {failed ? <p className="small muted">{tr("Could not load the history.")}</p> : !items ? <Skeleton rows={3} /> : items.length === 0 ? <p className="small muted">{tr("No readings recorded yet.")}</p> : <>
      <div className="ct-scroll"><table className="ct-data"><thead><tr><th>{tr("As of")}</th><th>{tr("Fact")}</th><th>{tr("Value")}</th><th>{tr("Source")}</th></tr></thead>
        <tbody>{items.map((o) => <tr key={o.id}>
          <td className="small ct-nw">{o.asOf || <span className="muted">{tr("undated")}</span>}<div className="xs muted">{tr("read {}", day(o.recordedAt))}</div></td>
          <td className="small">{tr(FACT[o.predicate] ?? o.predicate)}</td>
          <td className="small">{o.text ?? (o.value != null ? `${number(o.value)}${o.unit ? ` ${tr(o.unit)}` : ""}` : "–")}
            {o.completeness && o.completeness !== "complete" && <div className="xs muted">{tr("partial reading")}</div>}</td>
          <td className="small">{o.source ? <a href={o.source} target="_blank" rel="noopener noreferrer">{host(o.source) || tr("source")}</a> : "–"}
            {o.grade && <span className="xs muted"> · {tr(o.grade)}</span>}</td></tr>)}</tbody></table></div>
      {next && <button type="button" className="ct-addbtn" onClick={() => void more(next)}>{tr("Older readings")}</button>}
    </>}
  </details>;
}

type Advert = { provider: string; jobId: string; title: string; location: string | null; postedAt: string | null; firstSeenAt: string | null; lastSeenAt: string | null;
  status: "open" | "closed"; closedAt: string | null; missingFromLastListing: boolean; url: string | null };

export function Adverts({ firm }: { firm: string }) {
  const [open, setOpen] = useState(false);
  const [status, setStatus] = useState<"open" | "closed">("open");
  const [d, setD] = useState<{ counts: Record<string, number>; items: Advert[] } | null | "error">(null);
  useEffect(() => { setD(null); if (open) api(`/api/competitors/${firm}/jobs?status=${status}&limit=200`).then(setD).catch(() => setD("error")); }, [firm, open, status]);
  return <details className="card ct-track" onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}>
    <summary><h3 className="ct-h">{tr("Their job adverts")}</h3></summary>
    <p className="xs muted">{tr("Adverts on the firm's own job board, read advert by advert. An advert counts as closed only after two complete listings without it; a listing that did not load closes nothing.")}</p>
    {d === "error" ? <p className="small muted">{tr("Could not load the adverts.")}</p> : !d ? <Skeleton rows={3} /> : <>
      <div className="rh-tabs" role="group" aria-label={tr("Which adverts")}>
        {(["open", "closed"] as const).map((k) => <button key={k} type="button" aria-pressed={status === k} onClick={() => setStatus(k)}>
          {k === "open" ? tr("Open {}", d.counts.open ?? 0) : tr("Closed {}", d.counts.closed ?? 0)}</button>)}</div>
      {d.items.length === 0 ? <p className="small muted">{(d.counts.open ?? 0) + (d.counts.closed ?? 0) === 0
        ? tr("No advert read from their own job board: either it is not recorded for this firm, or the board has no shared reader yet.") : tr("None.")}</p>
        : <div className="ct-scroll"><table className="ct-data"><thead><tr><th>{tr("Advert")}</th><th>{tr("Posted")}</th><th>{tr("First seen")}</th>
          <th>{status === "open" ? tr("Last seen") : tr("Closed")}</th></tr></thead>
          <tbody>{d.items.map((a) => <tr key={`${a.provider}-${a.jobId}`}>
            <td className="small">{a.url ? <a href={a.url} target="_blank" rel="noopener noreferrer">{a.title}</a> : a.title}
              {a.location && <div className="xs muted">{a.location}</div>}
              {a.missingFromLastListing && <div className="xs muted">{tr("missing from the last listing: closes if the next one lacks it too")}</div>}</td>
            <td className="small ct-nw">{day(a.postedAt)}</td><td className="small ct-nw">{day(a.firstSeenAt)}</td>
            <td className="small ct-nw">{day(status === "open" ? a.lastSeenAt : a.closedAt)}</td></tr>)}</tbody></table></div>}
    </>}
  </details>;
}
