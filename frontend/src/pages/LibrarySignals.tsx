import { useEffect, useId, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Link } from "react-router-dom";
import { api, fmtDate } from "../api";
import { counted, number, tr } from "../locale";
import { Err, Skeleton, reloadPage } from "../components/ui";
import { DIRECTORY_FAMILIES, EVIDENCE_LABEL, GradeMark, VerdictMark, famName, shortName, symbols } from "../components/SignalMarks";
import type { Verdict } from "../components/SignalMarks";
import { FAMILY } from "../components/Signals";
import "../styles/signals.css";
import "../styles/signal-directory.css";
import "../styles/signal-coverage.css";

/* The Signal library as a periodic table (design: Directory.dc.html and Library.dc.html): one square per kind of buying signal, in columns by
   family, each with its code, name, verdict (core, to test, cut), evidence grade, how many companies show it now and what followed it: the
   share of companies that had a meeting or a new deal within 60 days (GET /api/library/signals, ri/signal_directory.py). The reasons to stop
   or wait sit in their own row. A square opens a side panel with what it means, how to spot it, who to contact, what to check first and the
   evidence. The list of rules in their original wording stays one click away (the "List" view). */

type Outcome = { n: number; meetings: number; met: number; deals: number; in_crm: number; recent: number; rate: number | null; enough: boolean; useful: { yes: number; no: number } };
export type DirSignal = {
  rule_id: string; grp: string; signal: string; strength: string; fresh_for_days: string; window_note: string; how_to_spot: string; who_to_contact: string;
  check_it_is_real: string; pairs_best_with: string; stop_effect: string; status: string; fed_by: string[];
  family: string; verdict: Verdict | null; evidence_grade: string | null; evidence_note: string | null; commercial_questions: string[];
  play: { id: string; name: string; primary_buyer?: string } | null; angle: string | null; live: number; outreach: boolean; outcome: Outcome | null;
  /** Is this kind really being found: companies with a new finding of it in 30 days, the last one, which collectors can produce it, and
   *  `quiet` for an active core rule with nothing in 60 days. Null for the reasons to wait. */
  coverage?: Coverage | null;
};
type Collector = "sources" | "scan" | "search" | "registry";
type Coverage = { found_30: number; last_found: string | null; collectors: Collector[]; active: boolean; quiet: boolean };
const COLLECTOR_LABEL: Record<Collector, string> = { sources: "Sources", scan: "Company pages", search: "Web search", registry: "Registry" };
const COLLECTOR_MEANS: Record<Collector, string> = {
  sources: "feeds, tender portals, competitor and relationship data",
  scan: "each account's own news, careers and supplier pages and job boards",
  search: "saved Exa web searches, including the weekly search for new companies",
  registry: "official company registers",
};

/** "Found 4 in 30 days · last 12 Nov" on a square, or the warning for an active core kind that has gone quiet. */
function CoverageLine({ c, long = false }: { c?: Coverage | null; long?: boolean }) {
  if (!c || !c.active) return null;
  const last = c.last_found ? fmtDate(c.last_found) : null;
  if (c.quiet) {
    return <span className="sd-cov is-quiet" title={tr("An active core signal that nothing found in the last 60 days. Check its collectors.")}>
      {tr("Not found in 60 days")}{long && last ? ` · ${tr("last found {}", last)}` : ""}</span>;
  }
  return <span className="sd-cov">{tr("{} found in 30 days", number(c.found_30))}{last ? ` · ${tr("last found {}", last)}` : ""}</span>;
}
type Data = { items: DirSignal[]; outcomes: { days: number; settle_days: number; follow_days: number; min_companies: number } | null };

const VERDICTS: [string, string][] = [["", "Any verdict"], ["core", "Core"], ["test", "To test"], ["cut", "Cut"]];
const pct = (x: number) => `${Math.round(x * 100)}%`;

/** "3 of 12 met" in a square; "too few to tell" under ten companies; nothing for people who may not read accounts. */
function outcomeShort(o: Outcome | null): string | null {
  if (!o) return null;
  if (!o.enough) return tr("Too few to tell");
  return tr("{} met or dealt", pct(o.rate ?? 0));
}

function Bars({ n }: { n: number }) {
  return <span className="sd-bars" aria-hidden="true">{[1, 2, 3].map((i) => <i key={i} className={i <= n ? "on" : ""} style={{ blockSize: `${2 + i * 3}px` }} />)}</span>;
}

export default function SignalDirectory({ q, canCampaign }: { q: string; canCampaign: boolean }) {
  const [d, setD] = useState<Data | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [fam, setFam] = useState("");
  const [verdict, setVerdict] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const lastTile = useRef<HTMLButtonElement | null>(null);
  useEffect(() => {
    const ctl = new AbortController();
    const t = window.setTimeout(() => api<Data>(`/api/library/signals?q=${encodeURIComponent(q)}`, { signal: ctl.signal }).then(setD).catch((e) => { if (!ctl.signal.aborted) setErr(e); }), q ? 220 : 0);
    return () => { window.clearTimeout(t); ctl.abort(); };
  }, [q]);
  const all = d?.items ?? [];
  const sym = useMemo(() => symbols(all.map((s) => ({ rule_id: s.rule_id, name: shortName(s.rule_id, s.signal) }))), [all]);
  if (err) return <Err e={err} onRetry={reloadPage} />;
  if (!d) return <Skeleton rows={5} label={tr("Loading signals")} />;
  const buying = all.filter((s) => s.family !== "NEG");
  const waits = all.filter((s) => s.family === "NEG");
  const shown = buying.filter((s) => (!fam || s.family === fam) && (!verdict || s.verdict === verdict));
  const fams = DIRECTORY_FAMILIES.filter((f) => !fam || f === fam).map((f) => ({ f, items: shown.filter((s) => s.family === f), total: buying.filter((s) => s.family === f).length }))
    .filter((x) => x.total > 0);
  const n = (v: string) => buying.filter((s) => s.verdict === v).length;
  const selected = all.find((s) => s.rule_id === open) ?? null;
  const pick = (s: DirSignal, el: HTMLButtonElement) => { lastTile.current = el; setOpen(s.rule_id); };
  const close = () => { setOpen(null); window.setTimeout(() => lastTile.current?.focus(), 0); };

  return <section className="sd" aria-labelledby="sd-h">
    <h2 id="sd-h" className="sd-vh">{tr("Every buying signal we watch for")}</h2>
    <div className="sd-stats" role="list">
      <span role="listitem"><b>{number(buying.length)}</b>{tr("buying signals")}</span>
      <span role="listitem"><b>{number(buying.filter((s) => s.status === "active").length)}</b>{tr("detected automatically")}</span>
      <span role="listitem"><b>{number(n("core"))}</b>{tr("core")}</span>
      <span role="listitem"><b>{number(n("test"))}</b>{tr("to test")}</span>
      <span role="listitem"><b>{number(waits.length)}</b>{tr("reasons to wait")}</span>
      {buying.some((s) => s.coverage?.quiet) && <span role="listitem" className="sd-stat-quiet"><b>{number(buying.filter((s) => s.coverage?.quiet).length)}</b>{tr("core, not found in 60 days")}</span>}
    </div>

    <div className="sd-tools">
      <div className="sd-seg" role="group" aria-label={tr("Family")}>
        <button type="button" aria-pressed={!fam} onClick={() => setFam("")}>{tr("Every family")}</button>
        {DIRECTORY_FAMILIES.filter((f) => buying.some((s) => s.family === f)).map((f) =>
          <button key={f} type="button" aria-pressed={fam === f} onClick={() => setFam(fam === f ? "" : f)}><i className={`bs-fam bs-fam-${f.toLowerCase()}`} aria-hidden="true" />{famName(f, true)}</button>)}
      </div>
      <div className="sd-seg" role="group" aria-label={tr("Verdict")}>
        {VERDICTS.map(([v, l]) => <button key={v || "any"} type="button" aria-pressed={verdict === v} onClick={() => setVerdict(v)}>{tr(l)}</button>)}
      </div>
      <span className="sd-count" role="status">{counted(shown.length, ["signal", "signals"], ["sygnał", "sygnały", "sygnałów"])}</span>
    </div>
    <p className="sd-key small muted">
      <span><i className="sd-k1" aria-hidden="true" />{tr("Detected automatically")}</span>
      <span><i className="sd-k2" aria-hidden="true" />{tr("Written down, not detected yet")}</span>
      <span>{tr("Bars: strength 1 to 3")}</span>
      {d.outcomes && <span>{tr("Met or dealt: a meeting or a new deal in Pipedrive within {} days of the first signal", d.outcomes.follow_days)}</span>}
    </p>

    {shown.length === 0 ? <p className="lempty">{tr("No signals match these filters.")}</p> :
      <div className={`sd-table${fam ? " is-one" : ""}`}>
        {fams.map(({ f, items, total }, fi) => <div key={f} className={`sd-col sd-f-${f.toLowerCase()}`} role="group" aria-labelledby={`sd-col-${f}`}>
          <div className="sd-colh" id={`sd-col-${f}`}><b>{f}</b><span>{famName(f)}</span><span className="sd-colh-n">{fam || verdict ? tr("{} of {}", items.length, total) : counted(total, ["signal", "signals"], ["sygnał", "sygnały", "sygnałów"])}</span></div>
          <div className="sd-tiles">
            {items.map((s, i) => <Tile key={s.rule_id} s={s} sym={sym[s.rule_id]} on={open === s.rule_id} delay={fi * 40 + i * 25} onPick={pick} />)}
            {items.length === 0 && <span className="sd-none small muted">{tr("None with this verdict")}</span>}
          </div>
        </div>)}
      </div>}

    {waits.length > 0 && !fam && !verdict && <section className="sd-waits" aria-labelledby="sd-w-h">
      <h3 id="sd-w-h">{tr("Reasons to stop or wait")}</h3>
      <p className="small muted">{tr("These never start a campaign. They lower, pause or stop the score of any account they appear on.")}</p>
      <div className="sd-wait-row">
        {waits.map((s, i) => <Tile key={s.rule_id} s={s} sym={sym[s.rule_id]} on={open === s.rule_id} delay={i * 25} onPick={pick} wait />)}
      </div>
    </section>}

    {selected && <Panel s={selected} sym={sym[selected.rule_id]} outcomes={d.outcomes} canCampaign={canCampaign} onClose={close} />}
  </section>;
}

function Tile({ s, sym, on, delay, onPick, wait = false }: { s: DirSignal; sym: string; on: boolean; delay: number; onPick: (s: DirSignal, el: HTMLButtonElement) => void; wait?: boolean }) {
  const name = shortName(s.rule_id, s.signal);
  const strength = Number(s.strength) || 0;
  const out = outcomeShort(s.outcome);
  const vLabel = s.verdict ? tr(s.verdict === "core" ? "Core" : s.verdict === "test" ? "To test" : "Cut") : "";
  const aria = [name, s.rule_id, famName(s.family), vLabel, s.evidence_grade ? tr("Evidence grade {}: {}", s.evidence_grade, tr(EVIDENCE_LABEL[s.evidence_grade] ?? "")) : "",
    strength ? tr("Strength {} of 3", strength) : "", wait ? s.stop_effect : tr("{} companies now", number(s.live)), out ?? "",
    s.status === "active" ? tr("Detected automatically") : tr("Written down, not detected yet"),
    s.coverage?.active ? (s.coverage.quiet ? tr("Not found in 60 days") : tr("{} found in 30 days", number(s.coverage.found_30))) : ""].filter(Boolean).join(", ");
  return <button type="button" className={`sd-tile${wait ? " is-wait" : ""}${s.status === "active" ? "" : " is-draft"}${s.coverage?.quiet ? " is-quiet" : ""}${on ? " on" : ""}`} aria-label={aria} aria-haspopup="dialog"
    aria-expanded={on} style={{ animationDelay: `${Math.min(delay, 900)}ms` }} onClick={(e) => onPick(s, e.currentTarget)}>
    <span className="sd-t-top"><span>{s.rule_id}</span>{strength > 0 && <Bars n={strength} />}</span>
    <span className="sd-t-sym" aria-hidden="true">{sym}</span>
    <span className="sd-t-name">{name}</span>
    {wait ? <span className="sd-t-eff">{s.stop_effect}</span> :
      <span className="sd-t-marks"><VerdictMark v={s.verdict} /><GradeMark g={s.evidence_grade} /></span>}
    <span className="sd-t-foot">
      <span className={s.live ? "sd-live" : ""}>{tr("{} now", number(s.live))}</span>
      {out && <span className={s.outcome?.enough ? "sd-rate" : "sd-few"}>{out}</span>}
    </span>
    {!wait && <CoverageLine c={s.coverage} />}
  </button>;
}

/** The side panel: a dialog that keeps focus inside, closes on Escape or outside, and gives focus back to the square that opened it. */
function Panel({ s, sym, outcomes, canCampaign, onClose }: { s: DirSignal; sym: string; outcomes: Data["outcomes"]; canCampaign: boolean; onClose: () => void }) {
  const id = useId();
  const box = useRef<HTMLDivElement>(null);
  const closeBtn = useRef<HTMLButtonElement>(null);
  useEffect(() => { closeBtn.current?.focus(); }, [s.rule_id]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.preventDefault(); onClose(); return; }
      if (e.key !== "Tab" || !box.current) return;
      const f = Array.from(box.current.querySelectorAll<HTMLElement>("a[href], button:not([disabled]), [tabindex='0']"));
      if (!f.length) return;
      if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
      else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
    };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, [onClose]);
  const wait = s.family === "NEG";
  const o = s.outcome;
  const name = shortName(s.rule_id, s.signal);
  const strength = Number(s.strength) || 0;
  // in a portal on the page's body, so the panel sits above the app's own header on a phone
  return createPortal(<div className="sd-scrim" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
    <div ref={box} className={`sd-panel sd-f-${s.family.toLowerCase()}`} role="dialog" aria-modal="true" aria-labelledby={`${id}-h`}>
      <div className="sd-p-head">
        <div className={`sd-el${wait ? " is-wait" : ""}`} aria-hidden="true"><span>{s.rule_id}</span><b>{sym}</b><span>{famName(s.family, true)}</span></div>
        <div className="sd-p-title">
          <p className="eyebrow">{famName(s.family)}</p>
          <h3 id={`${id}-h`}>{name}</h3>
          <div className="sd-p-marks">
            <VerdictMark v={s.verdict} note={s.evidence_note} />
            {s.evidence_grade && <span className="sd-p-grade"><GradeMark g={s.evidence_grade} />{tr(EVIDENCE_LABEL[s.evidence_grade] ?? "")}</span>}
            {strength > 0 && <span className="small muted">{tr("Strength {} of 3", strength)}</span>}
            <span className="small muted">{s.status === "active" ? tr("Detected automatically") : tr("Written down, not detected yet")}</span>
          </div>
        </div>
        <button ref={closeBtn} type="button" className="sd-close" onClick={onClose} aria-label={tr("Close")}>×</button>
      </div>

      <div className="sd-p-body">
        <div className="sd-p-now">
          <div><b>{number(s.live)}</b><span>{wait ? tr("accounts held back now") : tr("companies showing it now")}</span></div>
          {o && <div>
            {o.enough ? <><b>{pct(o.rate ?? 0)}</b><span>{tr("had a meeting or a new deal within {} days ({} of {} companies)", outcomes?.follow_days ?? 60, number(o.meetings), number(o.n))}</span></>
              : <><b className="sd-few-b">{tr("Too few to tell")}</b><span>{tr("{} of {} companies so far had a meeting or a new deal; we need {} to show a rate", number(o.meetings), number(o.n), outcomes?.min_companies ?? 10)}</span></>}
          </div>}
          {o && <div><b>{number(o.useful.yes)}<span className="sd-sl">/</span>{number(o.useful.no)}</b><span>{tr("sellers said useful / not useful")}</span></div>}
        </div>
        {!wait && s.coverage?.active && <div className={`sd-p-cov${s.coverage.quiet ? " is-quiet" : ""}`}>
          <p><b>{tr("Is it being found?")}</b> <CoverageLine c={s.coverage} long /></p>
          <p className="small">{tr("Found by")}: {s.coverage.collectors.length
            ? s.coverage.collectors.map((k, i) => <span key={k}>{i > 0 && ", "}<span title={tr(COLLECTOR_MEANS[k])}>{tr(COLLECTOR_LABEL[k])}</span></span>)
            : <span className="muted">{tr("No collector produces it yet")}</span>}</p>
        </div>}
        {o && o.recent > 0 && <p className="xs muted sd-p-note">{tr("First seen in the last {} days, too soon to count: {}", outcomes?.settle_days ?? 60, number(o.recent))}</p>}

        <dl className="sd-facts">
          <div className="sd-wide"><dt>{tr("What it means")}</dt><dd>{s.signal}{s.angle && <p className="sd-say">{tr(s.angle)}</p>}</dd></div>
          <div><dt>{tr("How to spot it")}</dt><dd>{s.how_to_spot || tr("Not recorded")}</dd></div>
          <div><dt>{tr("Who to contact")}</dt><dd>{s.who_to_contact || tr("Not recorded")}</dd></div>
          {(s.commercial_questions.length > 0 || s.check_it_is_real) && <div className="sd-wide"><dt>{tr("Check first")}</dt><dd>
            {s.commercial_questions.length > 0 && <ul>{s.commercial_questions.map((x) => <li key={x}>{x}</li>)}</ul>}
            {s.check_it_is_real && <p className="small muted">{tr("Check it is genuine")}: {s.check_it_is_real}</p>}</dd></div>}
          {s.evidence_note && <div className="sd-wide"><dt>{tr("Evidence")}</dt><dd>{s.evidence_note}</dd></div>}
          {s.play && <div><dt>{tr("Play")}</dt><dd>{s.play.name}{s.play.primary_buyer && <span className="small muted"> · {s.play.primary_buyer}</span>}</dd></div>}
          {(s.fresh_for_days || s.window_note) && <div><dt>{tr("Stays relevant for")}</dt><dd>{s.fresh_for_days ? tr("{} days", s.fresh_for_days) : ""}{s.window_note ? `${s.fresh_for_days ? ". " : ""}${s.window_note}` : ""}</dd></div>}
          {wait && s.stop_effect && <div><dt>{tr("What cancels it")}</dt><dd>{s.stop_effect}</dd></div>}
          {s.pairs_best_with && <div><dt>{tr("Pairs best with")}</dt><dd>{s.pairs_best_with}</dd></div>}
          <div><dt>{tr("Comes from")}</dt><dd>{s.fed_by?.length ? s.fed_by.join(", ") : <span className="muted">{tr("No source connected yet")}</span>}</dd></div>
        </dl>

        {!wait && <div className="sd-p-act">
          {canCampaign && s.outreach && s.status === "active" && <Link className="sd-btn is-primary" to={`/campaigns/new?rules=${s.rule_id}`}>{tr("Start a campaign with this signal")}</Link>}
          {s.live > 0 && <Link className="sd-btn" to={`/signals?rule=${s.rule_id}&evidence=all`}>{tr("See the companies")}</Link>}
          {!s.outreach && <p className="small muted">{tr("Context for a conversation only: never named in a message, so no campaign starts from it.")}</p>}
        </div>}
        {FAMILY[s.family] && <p className="xs muted">{tr(FAMILY[s.family].meaning)}</p>}
      </div>
    </div>
  </div>, document.body);
}
