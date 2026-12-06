import { counted, number, tr } from "../locale";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { Err, humanize, Skeleton, reloadPage, Strength, Tabs } from "../components/ui";
import Library, { Dot, LEmpty, LFacts, LFilter, LGroup, LRow, shortUrl, TIERS } from "./Library";
import { reasonLabel } from "../components/Feedback";
import SignalDirectory from "./LibrarySignals";
import SourceYield from "./SourceYield";

type Tab = "signals" | "sources" | "urls";

/** Waits a moment after typing before asking the server again. */
function useDebounced<T>(value: T, ms = 220): T {
  const [v, setV] = useState(value);
  useEffect(() => { const t = setTimeout(() => setV(value), ms); return () => clearTimeout(t); }, [value, ms]);
  return v;
}

function Signals({ q, setQ }: { q: string; setQ: (v: string) => void }) {
  const [group, setGroup] = useState(""); const [status, setStatus] = useState("");
  const [d, setD] = useState<any>(null); const [err, setErr] = useState<unknown>(null);
  const dq = useDebounced(q);
  useEffect(() => { api(`/api/library/signals?q=${encodeURIComponent(dq)}&group=${encodeURIComponent(group)}&status=${status}`).then(setD).catch(setErr); }, [dq, group, status]);
  const [votes, setVotes] = useState<any[]>([]);
  useEffect(() => { api("/api/feedback/by-rule?days=90").then((r) => setVotes(r.items ?? [])).catch(() => setVotes([])); }, []);
  const byRule = new Map<string, any>(votes.filter((v) => v.rule_id).map((v) => [v.rule_id, v]));
  const [outc, setOutc] = useState<any>(null);
  useEffect(() => { api("/api/signals/outcomes?days=365").then(setOutc).catch(() => setOutc(null)); }, []);
  const followed = new Map<string, any>((outc?.rules ?? []).map((r: any) => [r.rule_id, r]));
  /** "12 companies; written to at 4, 1 replied; 1 deal afterwards (0 won)." for one rule. */
  const after = (o: any) => tr("{} companies; written to at {}, {} replied; {} with a deal afterwards ({} won)", number(o.companies), number(o.contacted), number(o.replied), number(o.with_deal), number(o.won));
  /** "3 of 4 found it useful. Against: out of date (1)." for one rule or kind of item. */
  const said = (v: any) => [tr("{} of {} found it useful", number(v.useful), number(v.votes)),
    ...(Object.keys(v.reasons ?? {}).length ? [tr("Against: {}", Object.entries(v.reasons).sort((x: any, y: any) => y[1] - x[1]).map(([k, n]) => `${reasonLabel(k).toLowerCase()} (${n})`).join(", "))] : [])].join(". ") + ".";
  if (err) return <Err e={err} onRetry={reloadPage} />;
  if (!d) return <Skeleton />;
  const groups = (d.groups as string[]).map((g) => [g, d.items.filter((s: any) => s.grp === g)] as [string, any[]]).filter(([, l]) => l.length);
  return (
    <>
      <p className="lintro">{tr("The buying signals we look for, in their original wording.") + " "}<b>{tr("On")}</b>{" " + tr("means we detect it automatically from checked findings;") + " "}<b>{tr("Not yet on")}</b>{" " + tr("means it is written down and waiting for a source or a test.") + " "}<b>{tr("Strength")}</b>{" " + tr("is how strongly it suggests outside engineering work, from 1 to 3.")}</p>
      <LFilter q={q} setQ={setQ} placeholder="Search signals" count={counted(d.items.length, ["signal", "signals"], ["sygnał", "sygnały", "sygnałów"])} selects={[
        { label: "Signal group", value: group, onChange: setGroup, options: [["", tr("Every group")], ...d.groups.map((g: string) => [g, tr(g)] as [string, string])] },
        { label: "Status", value: status, onChange: setStatus, options: [["", tr("Any status")], ["active", tr("On: detected automatically")], ["defined_not_activated", tr("Not yet on")]] },
      ]} />
      {outc && outc.rules.length > 0 && <section className="lfeedback" aria-labelledby="lso-h">
        <h3 id="lso-h">{tr("What followed each signal, last 12 months")}</h3>
        <p className="small muted mt-0">{tr("For the companies that showed each signal: whether we then wrote to someone there, whether they replied, and whether a Pipedrive deal was opened afterwards. Afterwards does not mean because of.")}
          {outc.linked_share != null && <> {tr("{} of {} companies with a signal are linked to Pipedrive; deals can only be counted for those.", number(outc.in_crm), number(outc.companies))}</>}</p>
        <div className="table-wrap" tabIndex={0} role="region" aria-label={tr("What followed each signal")}>
          <table className="lso-table"><thead><tr><th>{tr("Signal")}</th><th>{tr("Companies")}</th><th>{tr("In Pipedrive")}</th><th>{tr("Written to")}</th><th>{tr("Replied")}</th><th>{tr("Deal afterwards")}</th><th>{tr("Won")}</th></tr></thead>
            <tbody>{outc.rules.map((r: any) => <tr key={r.rule_id}><td><b>{r.rule_id}</b>{r.name ? <><br /><small className="muted">{r.name}</small></> : null}</td>
              <td className="num">{number(r.companies)}</td><td className="num">{number(r.in_crm)}</td><td className="num">{number(r.contacted)}</td><td className="num">{number(r.replied)}</td>
              <td className="num">{number(r.with_deal)}</td><td className="num">{number(r.won)}</td></tr>)}</tbody></table>
        </div>
      </section>}
      {votes.length > 0 && <section className="lfeedback" aria-labelledby="lfb-h">
        <h3 id="lfb-h">{tr("What sellers said, last 90 days")}</h3>
        <p className="small muted mt-0">{tr("From the Was this useful? answers on Today and Buying signals. Replies and meetings count for more than these answers.")}</p>
        <ul className="tight small">{votes.slice(0, 12).map((v) => <li key={v.key}><b>{v.rule_id ? `${v.rule_id} ${v.name ?? ""}` : tr(v.name)}</b>: {said(v)}</li>)}</ul>
      </section>}
      {d.items.length === 0 && <LEmpty>{tr("No signals match these filters.")}</LEmpty>}
      {groups.map(([g, list]) => (
        <LGroup key={g} title={g} count={list.length} cols={["Signal", "Strength", "Status", "Stays relevant"]}>
          {list.map((s) => (
            <LRow key={s.rule_id} name={s.signal} sub={s.rule_id} kind={<Strength n={Number(s.strength)} />}
              status={s.status === "active" ? ["ok", "On"] : ["", "Not yet on"]} extraLabel="Stays relevant" extra={tr("{} days", s.fresh_for_days)}>
              <LFacts rows={[
                ["How to spot it", s.how_to_spot ?? tr("Not recorded")],
                ["Who to contact", s.who_to_contact ?? tr("Not recorded")],
                ["Check it is genuine", s.check_it_is_real ?? tr("Not recorded")],
                ["Pairs best with", s.pairs_best_with],
                ["What cancels it", s.stop_effect],
                ["Stays relevant for", <>{tr("{} days", s.fresh_for_days)}{s.window_note ? `. ${s.window_note}` : ""}</>],
                ["Comes from", s.fed_by?.length ? s.fed_by.map((f: string) => <span key={f} className="pill">{f}</span>) : <span className="muted">{tr("No source connected yet")}</span>],
                ["What sellers said", byRule.get(s.rule_id) ? said(byRule.get(s.rule_id)) : <span className="muted">{tr("No answers yet")}</span>],
                ["What followed, 12 months", followed.get(s.rule_id) ? after(followed.get(s.rule_id)) : <span className="muted">{tr("No company showed it in the last 12 months")}</span>],
              ]} />
            </LRow>))}
        </LGroup>))}
    </>
  );
}

const METHOD_GROUP: Record<string, string> = { feed: "Feeds", change_monitor: "Pages checked for changes" };
const METHOD_LABEL: Record<string, string> = { feed: "Reads its feed", change_monitor: "Checks the page for changes" };
const feedStatus = (s: string): [Dot, string] => s === "active" ? ["ok", "Live"] : s === "paused" ? ["", "Paused"] : ["warn", "Not set up yet"];

function Urls({ q, setQ }: { q: string; setQ: (v: string) => void }) {
  const [d, setD] = useState<any>(null); const [err, setErr] = useState<unknown>(null);
  const [type, setType] = useState(""); const [status, setStatus] = useState("");
  const dq = useDebounced(q);
  useEffect(() => { api(`/api/library/urls?q=${encodeURIComponent(dq)}&limit=80`).then(setD).catch(setErr); }, [dq]);
  if (err) return <Err e={err} onRetry={reloadPage} />;
  if (!d) return <Skeleton />;
  const feeds = d.feeds.filter((f: any) => (!q || `${f.display_name} ${f.url} ${f.canonical_domain ?? ""}`.toLowerCase().includes(q.toLowerCase()))
    && (!type || f.collection_method === type) && (!status || (status === "active" ? f.status === "active" : f.status !== "active")));
  const methods = Array.from(new Set<string>(d.feeds.map((f: any) => f.collection_method)));
  const groups = methods.map((m) => [m, feeds.filter((f: any) => f.collection_method === m)] as [string, any[]]).filter(([, l]) => l.length);
  return (
    <>
      <p className="lintro">{tr("Every news page and feed we read on a schedule, and every link your workbooks cite. Open one to see the full address and how we found it.")}</p>
      <LFilter q={q} setQ={setQ} placeholder="Search pages and feeds" count={tr("{} pages and feeds", number(feeds.length))} selects={[
        { label: "Type", value: type, onChange: setType, options: [["", tr("Feeds and pages")], ...methods.map((m) => [m, tr(METHOD_GROUP[m] ?? humanize(m))] as [string, string])] },
        { label: "Status", value: status, onChange: setStatus, options: [["", tr("Any status")], ["active", tr("Live")], ["other", tr("Not set up yet")]] },
      ]} />
      {feeds.length === 0 && <LEmpty>{tr("No pages or feeds match these filters.")}</LEmpty>}
      {groups.map(([m, list]) => (
        <LGroup key={m} title={METHOD_GROUP[m] ?? humanize(m)} count={list.length} cols={["Page or feed", "Source type", "Status", "Address"]}>
          {list.map((f) => (
            <LRow key={f.source_id} name={f.display_name} sub={f.canonical_domain ?? shortUrl(f.url, 40)} kind={tr(TIERS[f.source_tier] ?? f.source_tier)} status={feedStatus(f.status)}
              extraLabel="Address" extra={<span className="lrow-addr">{shortUrl(f.url, 44)}</span>}>
              <LFacts rows={[
                ["Address", <a href={f.url} target="_blank" rel="noreferrer noopener">{shortUrl(f.url, 90)} ↗</a>],
                ["How", tr(METHOD_LABEL[f.collection_method] ?? humanize(f.collection_method))],
                ["How we found it", f.basis],
                ["Source type", tr(TIERS[f.source_tier] ?? f.source_tier)],
              ]} />
            </LRow>))}
        </LGroup>))}
      <LGroup title="Links in your workbooks" count={d.items.length} open={false} cols={["Account and link", "Workbook column", "", "Website"]}
        note={<>{tr("LinkedIn links are left out on purpose. Open the original and read it before you act.")}{d.domains.length > 0 && <span className="ldomains">{tr("Cited most:")}{d.domains.map((x: any) => <button key={x.domain} type="button" className="chip" onClick={() => setQ(x.domain)}>{x.domain} <b>{x.count}</b></button>)}</span>}</>}>
        {d.items.length === 0 && <LEmpty>{tr("No workbook links match.")}</LEmpty>}
        {d.items.map((u: any) => (
          <LRow key={u.url} name={u.organization ?? u.domain} sub={shortUrl(u.url, 60)} kind={u.field} extraLabel="Website" extra={u.domain}>
            <LFacts rows={[
              ["Link", <a href={u.url} target="_blank" rel="noreferrer noopener">{shortUrl(u.url, 90)} ↗</a>],
              ["Account", u.organization_id ? <Link to={`/accounts/${u.organization_id}`}>{u.organization}</Link> : u.organization],
              ["Workbook column", u.field],
            ]} />
          </LRow>))}
      </LGroup>
    </>
  );
}

/** The signals tab: the periodic table of signals (the default), or every rule in its original wording as a list. */
function SignalsTab({ q, setQ, view, setView, canCampaign }: { q: string; setQ: (v: string) => void; view: "table" | "list"; setView: (v: "table" | "list") => void; canCampaign: boolean }) {
  return <>
    <div className="sd-head">
      {view === "table" ? <p className="lintro">{tr("One square per buying signal, grouped by family. Each says how far it can be trusted, how many companies show it now and what followed it. Pick a square.")}</p> : <span />}
      <div className="sd-head-tools">
        {view === "table" && <input type="search" className="sd-q" aria-label={tr("Search signals")} placeholder={tr("Search signals")} value={q} onChange={(e) => setQ(e.target.value)} />}
        <div className="sd-seg" role="group" aria-label={tr("Show signals as")}>
          <button type="button" aria-pressed={view === "table"} onClick={() => setView("table")}>{tr("Table")}</button>
          <button type="button" aria-pressed={view === "list"} onClick={() => setView("list")}>{tr("List")}</button>
        </div>
      </div>
    </div>
    {view === "table" ? <SignalDirectory q={q} canCampaign={canCampaign} /> : <Signals q={q} setQ={setQ} />}
  </>;
}

/** `playbook`: the pages edited a few times a year, kept out of the sidebar and linked from here: [address, label], those the reader may open. */
export default function LibraryHub({ canCampaign = false, playbook = [] }: { canCampaign?: boolean; playbook?: [string, string][] }) {
  const [sp, setSp] = useSearchParams();
  const requested = sp.get("tab");
  const tab: Tab = requested === "signals" || requested === "urls" ? requested : "sources";
  const q = sp.get("q") ?? "";
  const view = sp.get("view") === "list" ? "list" : "table";
  const keep: Record<string, string> = tab === "signals" && view === "list" ? { view } : {};
  const setQ = (v: string) => setSp({ tab, ...keep, ...(v ? { q: v } : {}) }, { replace: true });
  const setView = (v: "table" | "list") => setSp({ tab: "signals", ...(v === "list" ? { view: v } : {}), ...(q ? { q } : {}) }, { replace: true });
  return (
    <>
      <div className="page-head"><div className="eyebrow">{tr("Reference")}</div><h1>{tr("Library")}</h1>
        <p className="sub">{tr("Every buying signal we look for, every source we read, and every page and feed we watch.")}</p>
        {playbook.length > 0 && <p className="small lib-playbook"><b>{tr("Playbook")}:</b> {playbook.map(([to, label], i) => <span key={to}>{i > 0 && " · "}<Link to={to}>{tr(label)}</Link></span>)}
          <span className="muted"> {tr("(edited a few times a year)")}</span></p>}</div>
      <Tabs label={tr("Library sections")} items={[["signals", "Signals"], ["sources", "Sources"], ["urls", "Pages and feeds"]].map(([k, l]) => ({ key: k, label: l }))} value={tab} onChange={(k) => setSp({ tab: k, ...(q ? { q } : {}) })}>
        <div className="libtab">
          {tab === "signals" && <SignalsTab q={q} setQ={setQ} view={view} setView={setView} canCampaign={canCampaign} />}
          {tab === "sources" && <><SourceYield /><Library query={q} setQuery={setQ} /></>}
          {tab === "urls" && <Urls q={q} setQ={setQ} />}
        </div>
      </Tabs>
    </>
  );
}
