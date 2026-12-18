import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { getLanguage, number, tr } from "../locale";
import { Skeleton } from "../components/ui";
import { SourceChip } from "./MarketBrief";

/* "The market right now" (backend: ri/market_now.py, GET /api/market-now). Opens the Market trends page: what is changing in our own live
   data, found by fixed rules and said in plain words (what is happening, what it means for us, what it is based on). Worked out again
   whenever new data arrives. A change is only called with enough evidence and a baseline; until there is one, the current picture. */

type Text = { t: string; a: (string | number)[] };
type Pattern = { area: Area; key: string; now: number; before: number | null; pct: number | null; direction: "up" | "down";
  title: Text; meaning: Text; basis: Text; link: string | null; source?: Text };
type Picture = { area: Area; title: Text; items: { label: string; n: number; share?: number | null }[]; basis: Text; link: string | null; source?: Text };
type Area = "demand" | "signals" | "news" | "rivals" | "tenders" | "talent";
export type MarketNowData = {
  as_of: string; patterns: Pattern[]; more: number; picture: Picture[];
  steady: { area: Area; label: string; now: number; before: number }[]; thin: string[];
  history: { since: string | null; trends_from: string | null; comparable: boolean };
  collection: { pages_14d: number; pages_before: number; dropped: boolean; hidden_falls: number };
  rules: { min_evidence: number; min_move_pct: number };
};

const AREA: Record<Area, string> = { demand: "Demand", signals: "Buying signals", news: "News", rivals: "Rivals", tenders: "Tenders", talent: "Talent" };

/** A template from the server with its values; text values (a market, a basket, a rival theme) are translated too. */
const say = (x: Text) => tr(x.t, ...x.a.map((v) => (typeof v === "string" ? tr(v) : number(v))));
const dayOf = (iso: string) => new Date(iso.length > 10 ? iso : `${iso}T00:00:00`).toLocaleDateString(getLanguage() === "pl" ? "pl-PL" : "en-GB", { day: "numeric", month: "short" });

/** Now against before, as two bars on one scale, labelled with their values. */
function Pair({ now, before }: { now: number; before: number }) {
  const top = Math.max(now, before, 1);
  return <div className="mn-pair" aria-hidden="true">
    <div><span>{tr("Now")}</span><i style={{ width: `${Math.max(3, (now / top) * 100)}%` }} className="is-now" /><b>{number(now)}</b></div>
    <div><span>{tr("Before")}</span><i style={{ width: `${Math.max(3, (before / top) * 100)}%` }} /><b>{number(before)}</b></div>
  </div>;
}

function PatternCard({ p }: { p: Pattern }) {
  const arrow = p.direction === "up" ? "▲" : "▼";
  const change = p.pct != null ? `${arrow} ${p.pct > 0 ? "+" : ""}${p.pct}%` : arrow;
  return <li className={`mn-card is-${p.direction} is-${p.area}`}>
    <div className="mn-top"><span className="mn-tag">{tr(AREA[p.area])}</span><span className={`mn-ch is-${p.direction}`} aria-label={tr(p.direction === "up" ? "Up" : "Down")}>{change}</span></div>
    <h3>{say(p.title)}</h3>
    {p.before != null && <Pair now={p.now} before={p.before} />}
    {p.meaning.t && <p className="mn-mean"><b>{tr("What it means for us")}</b> {say(p.meaning)}</p>}
    <p className="mn-basis">{say(p.basis)}</p>
    {p.source && <p className="mn-src"><b>{tr("Source")}:</b> {say(p.source)}</p>}
    {p.link && <Link className="mn-link" to={p.link}>{tr("See the evidence")} →</Link>}
  </li>;
}

function PictureCard({ x }: { x: Picture }) {
  const top = Math.max(...x.items.map((i) => i.n), 1);
  return <li className={`mn-card is-pic is-${x.area}`}>
    <div className="mn-top"><span className="mn-tag">{tr(AREA[x.area])}</span><span className="mn-ch">{tr("Now")}</span></div>
    <h3>{say(x.title)}</h3>
    {x.items.length > 0 && <ul className="mn-bars">{x.items.map((i) => <li key={i.label}>
      <span>{tr(i.label)}</span><i style={{ width: `${Math.max(3, (i.n / top) * 100)}%` }} /><b>{number(i.n)}{i.share != null ? <small> · {i.share}%</small> : null}</b>
    </li>)}</ul>}
    <p className="mn-basis">{say(x.basis)}</p>
    {x.source && <p className="mn-src"><b>{tr("Source")}:</b> {say(x.source)}</p>}
    {x.link && <Link className="mn-link" to={x.link}>{tr("See the evidence")} →</Link>}
  </li>;
}

export function MarketNow() {
  const [d, setD] = useState<MarketNowData | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => { api<MarketNowData>("/api/market-now").then(setD).catch(() => setFailed(true)); }, []);
  if (failed) return null;                         // the rest of the page still works; this part is an extra
  return <section id="now" className="mn" aria-labelledby="mn-h">
    <div className="mk-h">
      <h2 id="mn-h">{tr("The market right now")}</h2>
      <div className="mn-meta">
        <SourceChip level="live">{tr("our own data")}</SourceChip>
        {d && <span>{tr("As of {} · updates when new data arrives", dayOf(d.as_of))}</span>}
      </div>
    </div>
    <p className="mn-lede">{tr("What is changing in the companies we watch, the news we read, our rivals and public tenders. Each point says what is happening, what it means for us and what it is based on. Nothing here is estimated or written by AI: it is counted from what we collected.")}</p>
    {!d ? <Skeleton rows={4} /> : <>
      {!d.history.comparable && d.history.since && <p className="mn-note">
        {tr("We started collecting on {}. A fair comparison needs a few normal weeks behind it, so week-on-week changes start on {}. Until then, this shows what is most common now.",
          dayOf(d.history.since), d.history.trends_from ? dayOf(d.history.trends_from) : "–")}</p>}
      {d.collection.dropped && <p className="mn-note is-warn">
        {tr("We read fewer pages than usual in this period ({} against {}). Drops are not shown as market news until collection is back to normal.", number(d.collection.pages_14d), number(d.collection.pages_before))}</p>}
      {d.patterns.length > 0 && <p className="mn-short"><b>{tr("In short")}:</b> {d.patterns.slice(0, 3).map((p) => say(p.title)).join("; ")}.</p>}
      {d.patterns.length > 0 && <ul className="mn-grid">{d.patterns.map((p) => <PatternCard key={p.key} p={p} />)}</ul>}
      {d.picture.length > 0 && <>
        {d.patterns.length > 0 && <h3 className="mn-sub">{tr("The current picture")}</h3>}
        <ul className="mn-grid">{d.picture.map((x) => <PictureCard key={x.area} x={x} />)}</ul>
      </>}
      {d.patterns.length === 0 && d.picture.length === 0 && <p className="mn-note">{tr("Not enough new data yet to say what is changing.")}</p>}
      {d.steady.length > 0 && <p className="mn-steady"><b>{tr("Steady")}:</b> {d.steady.map((s) => tr("{}: {} now, {} before", tr(s.label), number(s.now), number(s.before))).join(" · ")}</p>}
      <p className="mn-rule">{tr("How a change is called: at least {} items on one side and a move of {}% or more, against the same length of time just before.", d.rules.min_evidence, d.rules.min_move_pct)}</p>
    </>}
  </section>;
}
