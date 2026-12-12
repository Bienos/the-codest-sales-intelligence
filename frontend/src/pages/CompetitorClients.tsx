import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtDate } from "../api";
import { counted, number, tr } from "../locale";
import { Err, Skeleton } from "../components/ui";
import { Fingerprint, Swatch, VerdictMark, shortName } from "../components/SignalMarks";
import type { Verdict } from "../components/SignalMarks";
import "../styles/competitor-clients.css";

/* Competitors, "Their clients" (design: Rivals.dc.html, Rivals2.dc.html, Compete.dc.html): companies on our account list that a rival names
   as a client in its own case studies. They already buy outside engineering; when one shows a buying signal of its own, that is the moment
   to be the credible second option. Those come first, with the signals; the rest are a watch list. GET /api/competitors/clients
   (ri/competitor_cases.their_clients). The rival's case study and its trouble are never the client's own signal and never go in a message. */

type Case = { url: string; title: string | null; year: number | null; ongoing: boolean; published: string | null };
type Rival = { key: string; name: string; cases: Case[] };
type Sig = { rule_id: string; name: string | null; strength: number; summary: string | null; date: string | null; verdict: Verdict };
type Client = { organization_id: string; name: string; country: string | null; segment: string | null; industry: string | null; finance: boolean;
  rivals: Rival[]; signals: Sig[]; family_counts: Record<string, number>; has_signal: boolean; latest: string | null };
type Data = { items: Client[]; clients: number; with_signal: number; rivals: number };

const host = (u: string) => { try { return new URL(u).hostname.replace(/^www\./, ""); } catch { return u; } };

export default function CompetitorClients({ canCampaign }: { canCampaign: boolean }) {
  const [d, setD] = useState<Data | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [n, setN] = useState(0);
  const [all, setAll] = useState(false);
  useEffect(() => { setErr(null); api<Data>("/api/competitors/clients").then(setD).catch(setErr); }, [n]);
  if (err) return <Err e={err} onRetry={() => setN((x) => x + 1)} />;
  if (!d) return <Skeleton rows={5} />;
  const hot = d.items.filter((c) => c.has_signal);
  const watch = d.items.filter((c) => !c.has_signal);
  const watchShown = all ? watch : watch.slice(0, 24);
  return <section className="ct-view cc" aria-labelledby="cc-h">
    <div className="cc-intro">
      <h2 id="cc-h">{tr("Signals at their clients")}</h2>
      <p className="sub">{tr("Companies a rival names in its own case studies already buy outside engineering. When one of them shows a buying signal of its own, it is worth a call: be the credible second option.")}</p>
      <p className="cc-links"><Link to="/competitors/map?mode=pressure">{tr("Which of their rivals are under pressure")} →</Link></p>
    </div>
    <div className="cc-kpis" role="list">
      <div role="listitem"><span className="ct-label">{tr("Their clients on our list")}</span><b>{number(d.clients)}</b><span className="xs muted">{tr("named by {}", counted(d.rivals, ["rival", "rivals"], ["konkurenta", "konkurentów", "konkurentów"]))}</span></div>
      <div role="listitem" className={d.with_signal ? "is-hot" : ""}><span className="ct-label">{tr("Showing a signal of their own")}</span><b>{number(d.with_signal)}</b><span className="xs muted">{tr("live and verified now")}</span></div>
    </div>
    <p className="cc-never" role="note"><b>{tr("Never in a message")}:</b> {tr("that they are a rival's client, or anything about the rival. Lead with their own news and our fit.")}</p>

    {d.items.length === 0 ? <div className="empty"><b>{tr("No rival names one of your accounts yet")}</b>{tr("Case studies are read weekly to monthly; a client that matches one of your accounts shows here.")}</div> : <>
      {hot.length > 0 && <section aria-labelledby="cc-hot-h" className="cc-sec">
        <h3 id="cc-hot-h" className="ct-h">{tr("Worth a call now")} <span className="cc-n">{number(hot.length)}</span></h3>
        <ul className="cc-list">{hot.map((c, i) => <ClientCard key={c.organization_id} c={c} i={i} canCampaign={canCampaign} />)}</ul>
      </section>}
      {watch.length > 0 && <section aria-labelledby="cc-w-h" className="cc-sec">
        <h3 id="cc-w-h" className="ct-h">{tr("Watch list: no signal of their own yet")} <span className="cc-n">{number(watch.length)}</span></h3>
        <ul className="cc-list is-watch">{watchShown.map((c, i) => <ClientCard key={c.organization_id} c={c} i={i} canCampaign={false} />)}</ul>
        {watch.length > watchShown.length && <button type="button" className="linkish" onClick={() => setAll(true)}>{tr("Show all {}", number(watch.length))}</button>}
      </section>}
    </>}
    <p className="xs muted">{tr("Client names come from each rival's own case studies: they are the rival's claims, not confirmed by the clients. Signals are the company's own, live and checked; a rival's case study or its trouble never counts as one.")}</p>
  </section>;
}

function ClientCard({ c, i, canCampaign }: { c: Client; i: number; canCampaign: boolean }) {
  const top = c.signals.find((s) => s.verdict === "core") ?? c.signals[0];
  return <li className={`cc-card${c.has_signal ? " is-hot" : ""}`} style={{ animationDelay: `${Math.min(i, 12) * 40}ms` }}>
    <div className="cc-co">
      <Link to={`/accounts/${c.organization_id}`} className="cc-name">{c.name}</Link>
      <span className="xs muted">{[c.industry || c.segment, c.country].filter(Boolean).join(" · ")}</span>
      {c.has_signal && <span className="cc-badge">{tr("Buying signal now")}</span>}
    </div>
    <div className="cc-rivals">
      <span className="ct-label">{tr("Named by")}</span>
      <ul>{c.rivals.map((r) => <li key={r.key}>
        <Link to={`/competitors/rival/${r.key}`}>{r.name}</Link>
        {r.cases.slice(0, 2).map((x) => <a key={x.url} className="cc-case" href={x.url} target="_blank" rel="noopener noreferrer">
          <span className="sr-only">{r.name}: </span>
          {tr("case study")}{x.year ? ` ${x.year}` : x.published ? ` ${x.published.slice(0, 4)}` : ""}{x.ongoing ? ` · ${tr("ongoing")}` : ""}
          <span aria-hidden="true"> ↗</span><span className="sr-only"> ({tr("on {}, opens in a new tab", host(x.url))})</span></a>)}
        {r.cases.length > 2 && <span className="xs muted">{tr("+{} more", number(r.cases.length - 2))}</span>}
      </li>)}</ul>
    </div>
    <div className="cc-sigs">
      {c.has_signal ? <>
        <div className="cc-sig-head"><span className="ct-label">{tr("Their own signals")}</span><Fingerprint counts={c.family_counts} /></div>
        <ul className="cc-chips">{c.signals.slice(0, 4).map((s) => <li key={s.rule_id} className="sgm-chip" title={s.summary ?? undefined}>
          <Swatch ruleId={s.rule_id} /><span>{shortName(s.rule_id, s.name)}</span><VerdictMark v={s.verdict} />
          {s.date && <span className="xs muted">{fmtDate(s.date)}</span>}</li>)}</ul>
        {top?.summary && <p className="small cc-sum">{top.summary}</p>}
        <div className="cc-act">
          <Link to={`/signals?q=${encodeURIComponent(c.name)}&evidence=all`}>{tr("See the signals")} →</Link>
          {canCampaign && top && <Link to={`/campaigns/new?rules=${top.rule_id}`}>{tr("Start a campaign with this signal")} →</Link>}
        </div>
      </> : <span className="small muted">{tr("No signal of their own right now")}</span>}
    </div>
  </li>;
}
