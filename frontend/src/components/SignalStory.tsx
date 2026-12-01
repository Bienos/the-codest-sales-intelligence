import { useEffect, useRef, useState } from "react";
import type { CSSProperties } from "react";
import { Link } from "react-router-dom";
import { fmtDate } from "../api";
import { counted, getLanguage, tr } from "../locale";
import { safeHref } from "./ui";
import { FAMILIES, ResearchMark, VERDICT_LABEL, VERDICT_MEANS, YOUR_RESEARCH, familyName, kindName } from "./Signals";
import type { Verdict } from "./Signals";
import "../styles/signal-story.css";

/** One piece of news on the company's timeline (``signal_story.nodes`` from /api/accounts/{id}). */
export type StoryNode = {
  id: string; rule_id: string; family: string; rule_name?: string | null; rules: string[]; summary: string | null; strength: number; demand_tier?: string | null;
  verdict: Verdict; evidence_grade?: string | null; live: boolean; until: string | null; date: string;
  source: { url: string | null; name?: string | null; grade: "official" | "reported"; quote?: string | null; published_at?: string | null };
  /** "your_research": from the owner's own lead workbooks (``workbook``), with the workbook's own name for the kind (``label``). A checked
   *  node the research also logged says so in ``also_in_research``. */
  origin?: string | null; workbook?: string | null; label?: string | null; also_in_research?: string | null;
};
export type Story = {
  days: number; axis: { start: string; end: string; today: string }; nodes: StoryNode[]; window: { start: string; until: string | null } | null;
  lead: (Pick<StoryNode, "id" | "rule_id" | "rule_name" | "family" | "summary" | "verdict" | "live" | "source" | "date" | "origin" | "workbook"> & {
    why: string; check_first: string[]; who_to_contact?: string | null; next_step?: string | null }) | null;
  kinds: number; live?: number; contacts: { id: string; name: string; title: string | null }[];
};
type Person = { id: string; has_email?: boolean };

const LANE_H = 48;
const t = (v: string) => new Date(v).getTime();
const host = (u: string) => { try { return new URL(u).hostname.replace(/^www\./, ""); } catch { return ""; } };
const clip = (s: string, n: number) => (s.length <= n ? s : `${s.slice(0, n).replace(/\s+\S*$/, "")}…`);
/** The summary often starts with the company's name, which the page already shows. */
function plain(text: string | null, name: string): string {
  const s = (text ?? "").trim();
  if (name && s.startsWith(name + " ")) { const rest = s.slice(name.length + 1); return rest.charAt(0).toUpperCase() + rest.slice(1); }
  return s;
}

function VerdictMark({ v }: { v?: Verdict }) {
  if (!v) return null;
  const means = tr(VERDICT_MEANS[v]);
  return <span className={`ss-verdict is-${v}`} title={means}>{tr(VERDICT_LABEL[v])}<span className="ss-vh">. {means}</span></span>;
}
function SourceMark({ s }: { s: StoryNode["source"] }) {
  const href = s.url ? safeHref(s.url) : undefined;
  const label = s.grade === "official" ? tr("Official source") : tr("Reported source");
  const title = s.grade === "official" ? tr("Official: their own site, a filing or a notice") : tr("Reported: press or a third party");
  const inner = <><i aria-hidden="true" />{label}</>;
  return href && s.url ? <a className={`ss-src is-${s.grade}`} href={href} target="_blank" rel="noreferrer noopener" title={`${title}. ${s.name || host(s.url)}`}>
    {inner}<span className="ss-src-h">{host(s.url)} ↗</span></a> : <span className={`ss-src is-${s.grade}`} title={title}>{inner}</span>;
}

/** A company's checked signals over the last 12 months on one timeline, coloured by family, with the warm window as a band, converging on a
 *  closing "Why now": the strongest reason, what to check first and who to contact. Desktop: lanes per family above a row of cards; phone: one
 *  vertical list. The lanes are a picture only: the ordered list of cards carries the same facts for keyboards and screen readers. */
export function SignalStory({ story, company, people, canPeople, onPeople }: {
  story?: Story | null; company: string; people: Person[] | null; canPeople: boolean; onPeople: () => void;
}) {
  const [hot, setHot] = useState<string | null>(null);
  const row = useRef<HTMLOListElement>(null);
  const nodes = story?.nodes ?? [];
  useEffect(() => {          // the newest news sits next to "why now": start the row at its end
    const el = row.current;
    if (el && el.scrollWidth > el.clientWidth) el.scrollLeft = el.scrollWidth;
  }, [nodes.length]);
  if (!story) return null;
  if (!nodes.length) return <section className="ss-story is-empty" id="signal-story" aria-labelledby="ss-h">
    <h2 id="ss-h" className="ss-title">{(() => { const w = tr("Signal story").split(" "); return <>{w.slice(0, -1).join(" ")} <em>{w[w.length - 1]}</em></>; })()}</h2>
    <p>{tr("No checked signal in the last 12 months yet. New signals appear here once their source is checked.")}</p>
  </section>;

  const start = t(story.axis.start), end = t(story.axis.end), today = t(story.axis.today);
  const x = (v: string | number) => Math.max(0, Math.min(100, ((typeof v === "number" ? v : t(v)) - start) / (end - start) * 100));
  const fams = FAMILIES.filter((f) => nodes.some((n) => n.family === f));
  const extra = Array.from(new Set(nodes.map((n) => n.family).filter((f) => !(FAMILIES as readonly string[]).includes(f))));
  const lanes = [...fams, ...extra];
  const index = new Map(nodes.map((n, i) => [n.id, i + 1]));
  const w = story.window;
  const lead = story.lead;
  const leadNo = lead ? index.get(lead.id) : undefined;

  // month labels along the axis; none too close to "today"
  const months: { x: number; label: string }[] = [];
  const lang = getLanguage() === "pl" ? "pl-PL" : "en-GB";
  for (let d = new Date(new Date(start).getFullYear(), new Date(start).getMonth() + 1, 1); d.getTime() < end; d = new Date(d.getFullYear(), d.getMonth() + 1, 1)) {
    const at = x(d.getTime());
    if (Math.abs(at - x(today)) < 4) continue;
    months.push({ x: at, label: d.toLocaleDateString(lang, d.getMonth() === 0 ? { month: "short", year: "2-digit" } : { month: "short" }) });
  }
  // markers in one lane that would sit on each other step up and down a little
  const nudge = new Map<string, number>();
  for (const f of lanes) {
    let last = -99, level = 0;
    for (const n of nodes.filter((m) => m.family === f)) {
      level = x(n.date) - last < 3.4 ? (level + 1) % 3 : 0;
      nudge.set(n.id, [0, -11, 11][level]);
      last = x(n.date);
    }
  }
  const H = lanes.length * LANE_H;
  const liveFams = new Set(nodes.filter((n) => n.live).map((n) => n.family));
  const mine = nodes.filter((n) => n.origin === YOUR_RESEARCH).length;
  const checked = nodes.length - mine;
  const summary = [(checked ? counted(checked, ["checked signal", "checked signals"], ["sprawdzony sygnał", "sprawdzone sygnały", "sprawdzonych sygnałów"]) + " " + tr("in 12 months") : "")
    + (mine ? `${checked ? " + " : ""}${tr("{} from your research", counted(mine, ["signal", "signals"], ["sygnał", "sygnały", "sygnałów"]))}${checked ? "" : " " + tr("in 12 months")}` : ""),
    story.kinds ? counted(story.kinds, ["kind live now", "kinds live now"], ["rodzaj aktywny teraz", "rodzaje aktywne teraz", "rodzajów aktywnych teraz"]) : tr("nothing live now"),
    w ? (w.until ? tr("warm until {}", fmtDate(w.until)) : tr("warm, with no end date")) : null].filter(Boolean).join(" · ");
  const hover = (id: string | null) => () => setHot(id);
  const byId = new Map((people ?? []).map((p) => [p.id, p]));

  return <section className="ss-story" id="signal-story" aria-labelledby="ss-h">
    <header className="ss-head">
      <div>
        <h2 id="ss-h" className="ss-title">{(() => { const w = tr("Signal story").split(" "); return <>{w.slice(0, -1).join(" ")} <em>{w[w.length - 1]}</em></>; })()}</h2>
        <p className="ss-sum">{summary}</p>
      </div>
      <p className="ss-legend" aria-hidden="true">
        <span><i className="ss-key-band" />{tr("Warm window")}</span>
        <span><i className="ss-key-today" />{tr("Today")}</span>
        <span><i className="ss-key-src is-official" />{tr("Official source")}</span>
        <span><i className="ss-key-src is-reported" />{tr("Reported source")}</span>
      </p>
    </header>

    <div className="ss-chart" aria-hidden="true" style={{ "--lanes": lanes.length } as CSSProperties}>
      <span className="ss-axis-l" />
      <div className="ss-axis">
        {months.map((m, i) => <span key={i} style={{ left: `${m.x}%` }}>{m.label}</span>)}
        <span className="is-today" style={{ left: `${x(today)}%` }}>{tr("Today")}</span>
      </div>
      <span className="ss-axis-r" />
      <div className="ss-layer">
        <div className="ss-future" style={{ left: `${x(today)}%` }} />
        {w && <div className="ss-band" style={{ left: `${x(w.start)}%`, width: `${Math.max(0.6, (w.until ? x(w.until) : 100) - x(w.start))}%` }}>
          <span>{w.until ? tr("Warm until {}", fmtDate(w.until)) : tr("Warm, no end date")}</span></div>}
        <div className="ss-today" style={{ left: `${x(today)}%` }} />
      </div>
      {lanes.map((f, li) => <div key={f} className="ss-lane" style={{ gridRow: li + 2 }}>
        <span className="ss-lane-l"><i className={`ss-sw ss-f-${f.toLowerCase()}`} />{familyName(f, true)}</span>
        <div className="ss-track">
          {nodes.filter((n) => n.family === f).map((n) => {
            const at = x(n.date);
            const till = n.until ? x(n.until) : n.live ? 100 : at;
            return <span key={n.id}>
              {till > at && <i className={`ss-win ss-f-${f.toLowerCase()}`} style={{ left: `${at}%`, width: `${till - at}%` }} />}
              <span className={`ss-mk ss-f-${f.toLowerCase()}${n.live ? "" : " is-cold"}${hot === n.id ? " is-hot" : ""}${lead?.id === n.id ? " is-lead" : ""}`}
                style={{ left: `${at}%`, "--y": `${nudge.get(n.id) ?? 0}px`, "--d": index.get(n.id) } as CSSProperties}
                title={`${fmtDate(n.date)}: ${plain(n.summary, company)}`} onPointerEnter={hover(n.id)} onPointerLeave={hover(null)}>{index.get(n.id)}</span>
            </span>;
          })}
        </div>
      </div>)}
      <svg className="ss-converge" width="96" height={H} style={{ gridRow: `2 / span ${lanes.length}` }}>
        {lanes.map((f, i) => {
          const y = i * LANE_H + LANE_H / 2;
          return <path key={f} className={`ss-cv ss-f-${f.toLowerCase()}${liveFams.has(f) ? " is-live" : ""}`} d={`M0 ${y} C 46 ${y}, 40 ${H / 2}, 80 ${H / 2}`} style={{ "--d": i } as CSSProperties} />;
        })}
        <circle className="ss-cv-ring" cx="84" cy={H / 2} r="6" />
        <circle className="ss-cv-dot" cx="84" cy={H / 2} r="6" />
      </svg>
    </div>

    <div className="ss-body">
      <ol className="ss-list" ref={row} tabIndex={0} aria-label={tr("Signals at {}, oldest first", company)}>
        {nodes.map((n, i) => {
          const what = plain(n.summary, company) || kindName(n, n.rule_name);
          return <li key={n.id} className={`ss-node ss-f-${n.family.toLowerCase()}${n.live ? " is-live" : ""}${hot === n.id ? " is-hot" : ""}${lead?.id === n.id ? " is-lead" : ""}`}
            style={{ "--d": i } as CSSProperties} onPointerEnter={hover(n.id)} onPointerLeave={hover(null)} onFocus={hover(n.id)} onBlur={hover(null)}>
            <span className="ss-dot" aria-hidden="true">{i + 1}</span>
            <div className="ss-card">
              <p className="ss-node-k"><time dateTime={n.date}>{fmtDate(n.date)}</time><span>{familyName(n.family, true)}</span></p>
              <p className="ss-node-t">{kindName(n, n.rule_name)}</p>
              <p className="ss-node-what" title={what}>{clip(what, 150)}</p>
              <p className="ss-node-m"><VerdictMark v={n.verdict} />{n.origin === YOUR_RESEARCH && <ResearchMark workbook={n.workbook} className="is-small" />}<SourceMark s={n.source} /></p>
              {n.also_in_research && <p className="yr-also">{tr("Also in your research ({})", n.also_in_research)}</p>}
              <p className={`ss-node-w${n.live ? " is-live" : ""}`}>{n.live ? (n.until ? tr("Warm until {}", fmtDate(n.until)) : tr("Warm, no end date")) : tr("Gone cold")}</p>
            </div>
          </li>;
        })}
      </ol>

      {lead && <aside className="ss-why" aria-labelledby="ss-why-h">
        <p className="ss-why-k"><span className={`ss-pulse${lead.live ? "" : " is-off"}`} aria-hidden="true" /><span id="ss-why-h">{tr("Why now")}</span>
          {leadNo && <span className="ss-why-no">{tr("from signal {}", leadNo)}</span>}</p>
        <p className="ss-why-big">{plain(lead.summary, company) || kindName({ ...lead, label: lead.rule_name }, lead.rule_name)}</p>
        <p className="ss-why-meta"><i className={`ss-sw ss-f-${lead.family.toLowerCase()}`} aria-hidden="true" />{kindName({ ...lead, label: lead.rule_name }, lead.rule_name)}
          <span>{fmtDate(lead.date)}</span><VerdictMark v={lead.verdict} />{lead.origin === YOUR_RESEARCH && <ResearchMark workbook={lead.workbook} />}<SourceMark s={lead.source} /></p>
        {!lead.live && <p className="ss-why-cold">{tr("Nothing here is live now: this is the strongest signal of the year, shown as background rather than a reason to call today.")}</p>}
        <div className="ss-why-g">
          <div><h3>{tr("Why it matters")}</h3><p>{lead.origin === YOUR_RESEARCH ? lead.why : tr(lead.why)}</p>
            {lead.next_step && <p className="yr-next"><b>{tr("Recommended action")}</b>{lead.next_step}</p>}</div>
          {lead.check_first.length > 0 && <div><h3>{tr("Check first")}</h3><ul>{lead.check_first.map((q) => <li key={q}>{tr(q)}</li>)}</ul></div>}
          <div><h3>{tr("Who to contact")}</h3>
            {story.contacts.length > 0 ? <ul className="ss-who">{story.contacts.map((p) => {
              const known = byId.get(p.id);
              return <li key={p.id}><Link to={`/people/${p.id}`}>{p.name}</Link><span>{p.title || tr("Role not recorded")}</span>
                {known && <small className={known.has_email ? "on" : ""}>{known.has_email ? tr("Email ✓") : tr("No email")}</small>}</li>;
            })}</ul> : <p>{lead.who_to_contact ? tr("Look for: {}", tr(lead.who_to_contact)) : tr("No contacts yet")}</p>}
            {canPeople && story.contacts.length === 0 && <button type="button" className="ss-why-btn" onClick={onPeople}>{tr("Find decision makers")}</button>}
          </div>
        </div>
      </aside>}
    </div>
  </section>;
}
