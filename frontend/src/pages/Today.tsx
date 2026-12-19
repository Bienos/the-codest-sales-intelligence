import { useCallback, useEffect, useRef, useState } from "react";
import { OfferLine, type Offer } from "../components/OfferLine";
import { Link } from "react-router-dom";
import { api, post } from "../api";
import { counted, getLanguage, number, tr, useLanguage } from "../locale";
import { AccountTier, Err, Skeleton, safeHref, useLogo } from "../components/ui";
import type { AccountTierInfo } from "../components/ui";
import { ReplyCard, ReplyComposer, firstWords, useReplyConfig } from "../components/Replies";
import { ReplySort } from "../components/ReplySort";
import { FEEDBACK_REASONS, Feedback, canRate } from "../components/Feedback";
import type { ReplyInfo } from "../components/Replies";
import { countryName } from "./targetMarket";
import "../styles/today.css";
import "../styles/today-v3.css";
import "../styles/today-v4.css";

/** Today: a work cockpit. One sentence on the day and a ring that fills as items are done; then today's items as cards, most urgent
 *  first, each with its next step on the card (filter chips narrow them to one kind of work). "Details" opens the full brief in a
 *  drawer: what happened, who to write to, the opening line. The side panel holds tender deadlines, what is new and the latest email. */

type Org = { id: string; name: string; country: string | null; region: string; priority: string | null; relationship: string | null; tier?: AccountTierInfo | null;
  people: number | null; people_with_email: number | null; logo_url?: string | null };
type Kind = "reply" | "tender" | "signal" | "follow_up" | "rival";
type Person = { id: string; name: string; title: string | null };
type Contact = Person & { photo_url: string | null; has_email: boolean; matches: boolean; committee: string | null };
type Fit = { service: string | null; name: string; level: string | null; why: string | null };
type Action = {
  key: string; kind: Kind; organization: Org | null; buyer?: string | null; title?: string | null; text?: string | null;
  happened?: string | null; deadline?: string | null; days_left?: number | null; strength: number;
  source?: { name: string | null; url: string | null } | null; who?: string | null; opener?: string | null; opener_kind?: "line" | "step";
  rule_id?: string | null; more?: number; person?: Person | null; engagement?: { opens: number; clicks: number } | null;
  contacts: Contact[]; fit: Fit | null; regulation?: boolean; offer?: Offer; champion?: { client: string | null; from: string | null };
  reply?: ReplyInfo | null;           // a reply item: what they wrote and whether it can be answered from here
  via?: Channel;                      // a reply item: where it came in (a Lemlist campaign, or straight to your Gmail)
  channels?: Channel[];               // ... and every channel the person answered in (one item per person)
  gmail?: GmailReply | null;          // a reply to your Gmail: its subject, Gmail's short preview and the thread to open
  revive?: { said_at: string; revive_on: string; said: string | null } | null;   // a follow-up: they said "not now" and named today
  asked?: { stage: string | null; deal: string | null } | null;                   // a signal: they wrote to us (a Pipedrive deal entered Webform MQL)
  deal?: { title: string; stage: string | null; url: string | null } | null;     // the open Pipedrive deal at this company: the news is a reason to move it
  decide?: boolean;                   // a tender that fits: the answer is bid or no bid
  rivals?: string[];                  // a rival's contract ending: who holds it
};
type Channel = "gmail" | "lemlist";
type GmailReply = { subject: string | null; snippet: string | null; url: string | null };
/** "Recent conversations": the last week of email with one person, newest first. */
type ConvEvent = { at: string; way: "in" | "out" | "both" | "step"; via: Channel; channels: Channel[]; subject: string | null; campaign: string | null;
  step: number | null; by: string | null };
type Conversation = { person: Person; organization: { id: string; name: string; logo_url: string | null } | null;
  status: "waiting_you" | "answered" | "waiting_them" | null; answer: Omit<Answer, "person"> | null; last_at: string; emails: number; events: ConvEvent[] };
type Conversations = { days: number; items: Conversation[]; total: number; more: number };
/** How a reply was answered when nobody pressed Done: from a connected Gmail, from this app, or from Lemlist's inbox. */
type Answer = { via: "gmail" | "app" | "lemlist"; at: string; by_you: boolean; by: string | null; person: string | null };
type Done = { key: string; outcome: Mark | "answered"; kind: Kind; slot: Slot; organization_id: string | null; label: string | null; at: string;
  logo_url?: string | null; answer?: Answer | null };
type SyncStatus = { lemlist: { configured: boolean; last_at: string | null; running: boolean };
  gmail: { connected: boolean; needs_attention: boolean; last_at: string | null; running: boolean }; next_at: string | null };
type SyncResult = { queued: ("lemlist" | "gmail")[]; wait_s: number; status: SyncStatus };
type NewKind = "signal" | "tender" | "reply" | "campaign";
type NewItem = {
  key: string; kind: NewKind; at: string; organization?: Org | null; buyer?: string | null; text?: string | null; url?: string | null;
  deadline?: string | null; person?: Person | null; campaign?: { id: string; name: string; people: number } | null; in_list?: Slot | null;
  via?: Channel | null;
};
type Deadline = { key: string; name: string | null; organization_id: string | null; date: string; days_left: number; title: string | null;
  url: string | null; in_list: Slot | null; logo_url?: string | null };
type Brief = {
  generated_at: string; name: string | null; since: string; last_visit: string | null; actions: Action[]; done_today: Done[]; queue: Action[];
  more_actions: number; hidden: number; new: NewItem[]; new_total: number;
  week: { start: string; days: number; deadlines: Deadline[]; new: Record<NewKind, number> };
  next_up: { organization: Org; next_step: string | null; signal: string | null }[];
  sync?: SyncStatus | null;
  conversations?: Conversations | null;
  hub?: Hub | null;
  tender_reminders?: TenderReminder[];
};
type RivalMove = { id: string; firm: string; firm_key: string; date: string; headline: string; so_what: string | null; source: string | null; impact: number; by_rule: boolean;
  accounts: { id: string; name: string }[]; more_accounts: number };
type MarketItem = { title: string; meaning?: string | null; basis?: string | null; link?: string | null };
type Hub = { rival_moves: RivalMove[] | null; market: { kind: "patterns" | "picture" | "none" | "pending"; items: MarketItem[]; more: number } | null;
  review: { waiting: number; link: string } | null; move_days: number };
type TenderReminder = { id: string; title: string | null; buyer: string | null; deadline: string; days_left: number; step: number; stage: string; url: string | null };
type Mark = "done" | "later" | "dismissed" | "bid" | "no_bid";
type Slot = "today" | "next";
type Why = "reply" | "deadline" | "strong" | "signal" | "follow_up";

const PHONE = "(max-width: 860px)";
const SYNC_POLL_MS = 4000;
const SYNC_POLL_FOR_MS = 180_000;       // after this the page stops asking; the list catches up on the next visit
const NUDGE_KEY = "ri_today_gmail_nudge";
const NEW_SHOWN = 8;
const DEADLINES_SHOWN = 6;
const CONV_SHOWN = 5;
const WORTH_SHOWN = 3;
const RELATIONSHIP: Record<string, string> = { client: "Client", past_client: "Past client", in_talks: "In talks" };

/* ------------------------------------------------------------------ small helpers (local copies, so this page owns its look) */
const HUES = ["#CC085D", "#6A3FC9", "#1F5C8F", "#B8402F", "#8A1C6B", "#0E7490"];
const hueOf = (s: string) => { let h = 7; for (const ch of s.toLowerCase()) h = (h * 31 + (ch.codePointAt(0) ?? 0)) >>> 0; return HUES[h % HUES.length]; };
/** Initials for a mark: the capitalised words first, so "Banque de France" is BF and "Banca d’Italia" is BI. */
const initials = (name: string) => {
  const words = name.replace(/\(.*?\)/g, "").split(/[\s-]+/).map((w) => w.replace(/^[dl][’']/i, "")).filter((w) => /^[\p{L}\p{N}]/u.test(w));
  const caps = words.filter((w) => /^\p{Lu}/u.test(w));
  const use = caps.length >= 2 ? caps : words;
  return (use.length === 1 ? use[0].slice(0, 2) : use.slice(0, 2).map((w) => w[0]).join("")).toUpperCase() || "?";
};
const COMMITTEE_HUE: Record<string, string> = { decision: "#CC085D", technical: "#6A3FC9", procurement: "#1F5C8F", influencer: "#B8402F" };
const COMMITTEE_LABEL: Record<string, string> = { decision: "Decision maker", technical: "Technical buyer", procurement: "Procurement", influencer: "Influencer" };
const firstName = (name: string) => name.trim().split(/\s+/)[0] ?? name;
const MARK_LABEL: Record<Mark, string> = { done: "Done", later: "Not now, back in 3 days", dismissed: "Not relevant", bid: "Bidding", no_bid: "No bid" };
const nameOf = (a: Action) => a.organization?.name ?? a.buyer ?? tr("Unknown buyer");

/** British date order for English (26 November), Polish for Polish. */
const loc = () => (getLanguage() === "pl" ? "pl-PL" : "en-GB");
function daysSince(v?: string | null): number | null {
  if (!v) return null;
  const t = new Date(v).getTime();
  return isNaN(t) ? null : Math.max(0, Math.floor((Date.now() - t) / 86_400_000));
}
function ago(v?: string | null): string {
  const d = daysSince(v);
  if (d == null) return "";
  if (d === 0) return tr("today");
  if (d === 1) return tr("yesterday");
  if (d < 14) return tr("{} days ago", d);
  return tr("{} weeks ago", Math.round(d / 7));
}
/** "just now", "12 min ago", "3 h ago", then days: for when Lemlist and Gmail were last read. */
function agoShort(v?: string | null): string {
  if (!v) return tr("not read yet");
  const m = Math.floor((Date.now() - new Date(v).getTime()) / 60_000);
  if (isNaN(m)) return "";
  if (m < 1) return tr("just now");
  if (m < 60) return tr("{} min ago", m);
  if (m < 24 * 60) return tr("{} h ago", Math.floor(m / 60));
  return ago(v);
}
function clock(v: string): string {
  const d = new Date(v);
  return isNaN(d.getTime()) ? "" : d.toLocaleTimeString(loc(), { hour: "2-digit", minute: "2-digit" });
}
const ANSWERED_YOU: Record<Answer["via"], string> = { gmail: "You answered in Gmail at {}", app: "You answered from here at {}", lemlist: "You answered in Lemlist at {}" };
const ANSWERED_THEM: Record<Answer["via"], string> = { gmail: "{} answered in Gmail at {}", app: "{} answered from here at {}", lemlist: "{} answered in Lemlist at {}" };
function answeredLine(a: Answer): string {
  if (a.by_you) return tr(ANSWERED_YOU[a.via], clock(a.at));
  if (a.by) return tr(ANSWERED_THEM[a.via], a.by, clock(a.at));
  return tr("Answered in Lemlist at {}", clock(a.at));
}
function inDays(n?: number | null): string {
  if (n == null) return "";
  return n <= 0 ? tr("today") : n === 1 ? tr("tomorrow") : tr("in {} days", n);
}
function day(v?: string | null, opts: Intl.DateTimeFormatOptions = { weekday: "short", day: "numeric", month: "short" }): string {
  if (!v) return "";
  const d = new Date(/^\d{4}-\d{2}-\d{2}$/.test(v) ? `${v}T12:00:00` : v);
  return isNaN(d.getTime()) ? "" : d.toLocaleDateString(loc(), opts);
}
function greeting(): string {
  const h = new Date().getHours();
  return h < 12 ? tr("Good morning") : h < 18 ? tr("Good afternoon") : tr("Good evening");
}

/* ------------------------------------------------------------------ the type system: why an item is on the list */
const Svg = ({ children }: { children: React.ReactNode }) => (
  <svg className="td-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="square" aria-hidden="true">{children}</svg>
);
const ICON = {
  reply: <Svg><path d="M4 5h16v11H9l-5 4z" /></Svg>,
  deadline: <Svg><circle cx="12" cy="13" r="8" /><path d="M12 9v4l3 2M9 2h6" /></Svg>,
  strong: <Svg><path d="M13 2L5 13h6l-1 9 8-12h-6z" /></Svg>,
  signal: <Svg><path d="M2 12h4l3-7 5 14 3-7h5" /></Svg>,
  follow_up: <Svg><path d="M9 15l-5-5 5-5" /><path d="M4 10h10a6 6 0 010 12h-3" /></Svg>,
  campaign: <Svg><path d="M3 10v4h3l6 4V6L6 10z" /><path d="M16 9a4 4 0 010 6" /></Svg>,
  tender: <Svg><path d="M6 3h9l4 4v14H6z" /><path d="M14 3v5h5M9 13h7M9 17h4" /></Svg>,
  check: <Svg><path d="M5 12l5 5 9-10" /></Svg>,
  chevron: <Svg><path d="M6 9l6 6 6-6" /></Svg>,
  back: <Svg><path d="M15 5l-7 7 7 7" /></Svg>,
  sync: <Svg><path d="M20 12a8 8 0 01-14 5.3M4 12a8 8 0 0114-5.3M18 3v4h-4M6 21v-4h4" /></Svg>,
  mail: <Svg><rect x="3" y="5" width="18" height="14" /><path d="M3 7l9 6 9-6" /></Svg>,
};
const whyOf = (a: Pick<Action, "kind" | "strength">): Why =>
  a.kind === "reply" ? "reply" : a.kind === "tender" ? "deadline" : a.kind === "follow_up" ? "follow_up" : a.strength >= 3 ? "strong" : "signal";
const WHY_SHORT: Record<Why, string> = { reply: "Replied", deadline: "Tender deadline", strong: "Strong signal", signal: "New signal", follow_up: "Follow-up" };

/** The chip's long form, for the brief. */
function whyLong(a: Action): string {
  const w = whyOf(a);
  if (w === "reply") return tr("Replied {}", ago(a.happened));
  if (w === "deadline") return a.days_left == null ? tr("Open tender") : a.days_left <= 0 ? tr("Tender closes today")
    : a.days_left === 1 ? tr("Tender closes tomorrow") : tr("Tender closes in {} days", a.days_left);
  if (w === "follow_up" && a.revive) return tr("Asked us to come back now");
  if (w === "follow_up") return a.engagement?.clicks ? tr("Clicked your email {}", ago(a.happened)) : tr("Opened your email {} times", a.engagement?.opens ?? 2);
  if (a.regulation) return a.days_left == null ? tr("Legal deadline") : tr("Legal deadline in {} days", a.days_left);
  if (a.asked) return tr("Wrote to us {}", ago(a.happened));
  if (a.kind === "rival") return a.days_left == null ? tr("A rival's contract ends") : tr("A rival's contract ends in {} days", a.days_left);
  if (a.deal && a.kind === "signal") return tr("News at an open deal, {}", ago(a.happened));
  return w === "strong" ? tr("Strong signal, {}", ago(a.happened)) : tr("New signal, {}", ago(a.happened));
}
/** One plain sentence: why this item is on today's list. */
function whyReason(a: Action): string {
  if (a.regulation) return tr("A law gives them a fixed date for this work. Ask whether it is covered.");
  if (a.asked) return tr("They contacted us themselves. Answer today: how fast we answer matters most here.");
  if (a.kind === "rival") return tr("{} holds this public contract and it ends soon. The buyer will re-tender or extend it: a second supplier is heard in the months before.", (a.rivals ?? []).join(", ") || tr("A rival"));
  if (a.deal && a.kind === "signal") return tr("We already have a deal open here ({}). This news is a reason to move it.", a.deal.stage ?? tr("open"));
  if (a.kind === "tender" && a.decide && (a.days_left ?? 0) > 30) return tr("It fits us well and there is time to prepare. Decide now: bid or no bid.");
  switch (whyOf(a)) {
    case "reply": return a.via === "gmail" ? tr("They wrote to your Gmail. Replies go cold fast, so they come first.")
      : tr("They answered our email. Replies go cold fast, so they come first.");
    case "deadline": return tr("The deadline is close and a bid takes time to prepare.");
    case "follow_up": return a.revive ? tr("They said not now and named a time. That time has come, so a short note is welcome.")
      : a.engagement?.clicks ? tr("They clicked a link in our email but have not answered yet. A short personal note often gets a reply.")
      : tr("They keep opening our email but have not answered yet. A short personal note often gets a reply.");
    case "strong": return tr("Strong, fresh news at a company on your list. The best time to write is within a week.");
    default: return tr("Fresh news at a company on your list.");
  }
}
/** True when the fit engine's reason only repeats the news shown above it. */
function repeats(why: string, shown: string): boolean {
  const core = why.replace(/^[^:]{1,60}:\s*/, "").replace(/\s*\([^)]*\)\s*$/, "").replace(/[.…\s]+$/, "").trim().toLowerCase().slice(0, 40);
  return core.length > 10 && shown.toLowerCase().includes(core);
}
/** The right-hand cue on a row: the deadline, or how fresh the news is. */
const cue = (a: Action) => ((a.kind === "tender" || a.kind === "rival" || a.regulation) && a.days_left != null ? inDays(a.days_left) : ago(a.happened));
/** One line on a list row: what happened, in plain words (the full text is in the brief). */
function rowLine(a: Action): string {
  if (a.kind === "reply" && a.person) {
    const words = a.via === "gmail" ? a.gmail?.snippet ?? a.gmail?.subject : a.reply?.text;
    return words ? tr("{} wrote: “{}”", firstName(a.person.name), firstWords(words, 80))
      : a.via === "gmail" ? tr("{} wrote to your Gmail.", a.person.name) : tr("{} answered our email.", a.person.name);
  }
  if (a.kind === "follow_up" && a.person && a.revive) return tr("{} said not now on {} and named this time.", a.person.name, day(a.revive.said_at, { day: "numeric", month: "long" }));
  if (a.kind === "follow_up" && a.person) return tr("{} opened our email but has not answered.", a.person.name);
  if (a.asked) return a.person ? tr("{} wrote to us. In Pipedrive: {}.", a.person.name, a.asked.stage ?? "") : tr("Someone wrote to us. In Pipedrive: {}.", a.asked.stage ?? "");
  if (a.kind === "rival") return tr("{} holds it: {}", (a.rivals ?? []).join(", "), a.title ?? "");
  return (a.kind === "tender" ? a.title : a.text ?? a.title ?? "")?.replace(/[.\s]+$/, "") ?? "";
}
/** Who to talk to, on a list row: the person who wrote back, else the best match we hold, else the honest "nobody yet". */
function rowWho(a: Action): string {
  const c = a.person ?? a.contacts[0];
  if (c) return a.kind === "reply" || a.kind === "follow_up" || (a.asked && a.person) ? c.name : tr("Ask for {}", c.name);
  return a.organization ? tr("No contacts yet") : tr("The tender page names the contact");
}

function Chip({ w, children }: { w: Why; children: React.ReactNode }) {
  return <span className={`td-chip td-w-${w}`}>{ICON[w]}<span>{children}</span></span>;
}
/** A company's mark: its logo on a white tile when the API sends one (`logo`), otherwise its initials. A logo that does not load drops back to the initials. */
function Mono({ name, size = "md", logo }: { name: string; size?: "xs" | "sm" | "md" | "lg"; logo?: string | null }) {
  const pic = useLogo(logo);
  return <span className={`td-mono td-mono-${size}${pic.ok ? " has-logo" : ""}`} style={pic.ok ? undefined : { background: hueOf(name) }} aria-hidden="true">{!pic.ok && initials(name)}{pic.img}</span>;
}
/** A person's mark: the LinkedIn photo when research found one (initials again if it no longer loads), else initials. */
function Face({ name, photo, committee }: { name: string; photo?: string | null; committee?: string | null }) {
  const [failed, setFailed] = useState<string | null>(null);
  const shown = Boolean(photo) && failed !== photo;
  return <span className={`td-face${shown ? " has-photo" : ""}`} style={{ background: COMMITTEE_HUE[committee ?? ""] ?? hueOf(name) }} aria-hidden="true">
    {shown ? <img src={photo!} alt="" loading="lazy" decoding="async" referrerPolicy="no-referrer" onError={() => setFailed(photo!)} /> : initials(name)}
  </span>;
}

/** The one next step for an item. */
function primary(a: Action): { label: string; to?: string; href?: string } {
  const org = a.organization;
  if (a.kind === "reply" && a.person) return { label: tr("Answer {}", firstName(a.person.name)), to: `/people/${a.person.id}` };
  if (a.kind === "follow_up" && a.person) return { label: tr("Follow up with {}", firstName(a.person.name)), to: `/people/${a.person.id}` };
  if (a.asked && a.person) return { label: tr("Answer {}", firstName(a.person.name)), to: `/people/${a.person.id}` };
  if (a.asked && safeHref(a.source?.url)) return { label: tr("Open the deal in Pipedrive"), href: safeHref(a.source?.url)! };
  if (a.kind === "tender") {
    const href = safeHref(a.source?.url);
    if (href) return { label: tr("Open the tender"), href };
  }
  if (a.kind === "rival" && !a.organization) {
    const href = safeHref(a.source?.url);
    if (href) return { label: tr("Open the award notice"), href };
  }
  const c = a.contacts[0];
  if (c) return { label: c.has_email ? tr("Write to {}", firstName(c.name)) : tr("Open {}’s page", firstName(c.name)), to: `/people/${c.id}` };
  if (org) return { label: tr("Find people to contact"), to: `/accounts/${org.id}?tab=people` };
  return { label: tr("See open tenders"), to: "/tenders" };
}

function track(a: { key: string; kind: Kind; organization?: Org | null; buyer?: string | null }, outcome: "opened" | Mark | "undo", slot?: Slot) {
  return post("/api/today/brief/items", { key: a.key, outcome, organization_id: a.organization?.id ?? null,
    ...(outcome !== "opened" && outcome !== "undo" ? { label: (a.organization?.name ?? a.buyer ?? "").slice(0, 160) || null, kind: a.kind, slot } : {}) });
}

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  const copy = () => {
    navigator.clipboard?.writeText(text).then(() => { setCopied(true); window.setTimeout(() => setCopied(false), 1800); }).catch(() => undefined);
  };
  return <button type="button" className="td-btn td-btn-quiet td-copy" onClick={copy}>
    <span aria-live="polite">{copied ? tr("Copied") : tr("Copy")}</span>
  </button>;
}

/** "More" next to the main button: the other ways in, as a small menu. */
function MoreMenu({ items }: { items: { label: string; to?: string; href?: string; onPick?: () => void }[] }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const btn = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", away);
    box.current?.querySelector<HTMLElement>("[role=menuitem]")?.focus();
    return () => document.removeEventListener("mousedown", away);
  }, [open]);
  if (!items.length) return null;
  const onKey = (e: React.KeyboardEvent) => {
    const all = Array.from(box.current?.querySelectorAll<HTMLElement>("[role=menuitem]") ?? []);
    const i = all.indexOf(document.activeElement as HTMLElement);
    if (e.key === "Escape") { e.preventDefault(); setOpen(false); btn.current?.focus(); }
    else if (e.key === "ArrowDown") { e.preventDefault(); all[(i + 1) % all.length]?.focus(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); all[(i - 1 + all.length) % all.length]?.focus(); }
    else if (e.key === "Tab") setOpen(false);
  };
  return <div className="td-more" ref={box} onKeyDown={open ? onKey : undefined}>
    <button ref={btn} type="button" className="td-btn" aria-haspopup="true" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
      {tr("More")}{ICON.chevron}
    </button>
    {open && <ul role="menu" className="td-menu" aria-label={tr("More actions")}>
      {items.map((it) => <li role="none" key={it.label}>
        {it.href
          ? <a role="menuitem" href={it.href} target="_blank" rel="noopener noreferrer" onClick={() => { it.onPick?.(); setOpen(false); }}>{it.label} ↗</a>
          : <Link role="menuitem" to={it.to!} onClick={() => { it.onPick?.(); setOpen(false); }}>{it.label}</Link>}
      </li>)}
    </ul>}
  </div>;
}

/* ------------------------------------------------------------------ the header: the day at a glance, and progress */
/** The header: the greeting, one sentence on the day (how much is left and where to start), a ring that fills as items are done, and the sync line. */
function Header({ name, summary, done, total, sync }: { name: string | null; summary: React.ReactNode; done: number; total: number; sync?: React.ReactNode }) {
  const today = new Date().toLocaleDateString(loc(), { weekday: "long", day: "numeric", month: "long" });
  const pct = total ? Math.round((done / total) * 100) : 0;
  return <header className="td-top">
    <div className="page td-top-in">
      <div className="td-hello">
        <p className="td-today">{today}</p>
        <h1>{(() => { const t = name ? `${greeting()}, ${name}` : greeting(); const i = t.lastIndexOf(" "); return i > 0 ? <>{t.slice(0, i)} <em>{t.slice(i + 1)}</em></> : t; })()}</h1>
        <p className="td-purpose" aria-live="polite">{summary}</p>
      </div>
      {total > 0 && <div className="td-ringbox">
        <span className="td-ring" style={{ "--p": `${pct}%` } as React.CSSProperties} role="img" aria-label={tr("{} of {} done", done, total)}>
          <b aria-hidden="true">{done}/{total}</b></span>
        <span className="td-ring-t"><b>{done === total ? tr("All {} done", total) : tr("Done today")}</b>
          <span>{done === total ? tr("Nice work. The list fills again tomorrow.") : tr("{} of {} done", done, total)}</span></span>
      </div>}
      {sync}
    </div>
  </header>;
}

/* ------------------------------------------------------------------ the filters above the list: one chip per kind of work, with how many are open */
type Filter = "all" | "replies" | "follow" | "tenders" | "deals" | "news" | "openings";
const groupOf = (a: Action): Exclude<Filter, "all"> => (a.kind === "reply" || a.asked ? "replies" : a.kind === "follow_up" ? "follow" : a.kind === "tender" ? "tenders"
  : a.kind === "rival" ? "openings" : a.deal ? "deals" : "news");
const FILTERS: [Filter, string][] = [["all", "Everything"], ["replies", "Replies waiting"], ["follow", "Follow-ups"], ["tenders", "Tenders"],
  ["deals", "News at open deals"], ["news", "Fresh news"], ["openings", "Openings"]];

function Filters({ items, on, onPick }: { items: Action[]; on: Filter; onPick: (f: Filter) => void }) {
  const n = (f: Filter) => (f === "all" ? items.length : items.filter((a) => groupOf(a) === f).length);
  const shown = FILTERS.filter(([f]) => f === "all" || f === on || n(f) > 0);
  if (shown.length < 3 && on === "all") return null;          // one kind of work only: the chips would say nothing
  return <nav className="td-filters" aria-label={tr("Show only")}>
    {shown.map(([f, label]) => <button key={f} type="button" className={`td-filter${on === f ? " is-on" : ""}`} aria-pressed={on === f} onClick={() => onPick(f)}>
      {tr(label)} <b>{n(f)}</b></button>)}
  </nav>;
}

/* ------------------------------------------------------------------ keeping the list current: when Lemlist and Gmail were last read, and "Sync now" */
function SyncBar({ s, busy, note, onSync }: { s: SyncStatus; busy: boolean; note: string; onSync: () => void }) {
  const running = s.lemlist.running || s.gmail.running;
  const waiting = Boolean(s.next_at && new Date(s.next_at).getTime() > Date.now());
  return <div className="td-sync">
    <p className="td-sync-src" aria-live="polite">
      {s.lemlist.configured && <span className={`td-sync-s${s.lemlist.running ? " is-running" : ""}`}>
        <i aria-hidden="true" />{tr("Lemlist")} <b>{s.lemlist.running ? tr("reading now") : agoShort(s.lemlist.last_at)}</b></span>}
      {s.gmail.connected
        ? <span className={`td-sync-s${s.gmail.running ? " is-running" : ""}${s.gmail.needs_attention ? " is-bad" : ""}`}>
            <i aria-hidden="true" />{tr("Your Gmail")} <b>{s.gmail.needs_attention ? tr("needs reconnecting") : s.gmail.running ? tr("reading now") : agoShort(s.gmail.last_at)}</b></span>
        : <Link className="td-sync-s is-off" to="/connections#cn-gmail"><i aria-hidden="true" />{tr("Gmail not connected")}</Link>}
    </p>
    <button type="button" className="td-sync-btn" onClick={onSync} disabled={busy || running || waiting} aria-busy={busy || running}>
      <span className={busy || running ? "td-spin" : undefined}>{ICON.sync}</span>{busy || running ? tr("Syncing") : tr("Sync now")}
    </button>
    {note && <p className="td-sync-note" role="status">{note}</p>}
  </div>;
}

/* ------------------------------------------------------------------ the week strip: deadlines on a timeline, and what is new */
/** Where a deadline leads: the item on today's list, else the tender itself, else the company (or all tenders). */
function Target({ m, className, label, onPick, children }: { m: Deadline; className: string; label: string; onPick: (key: string, slot: Slot) => void; children: React.ReactNode }) {
  const external = m.url ? safeHref(m.url) : undefined;
  if (m.in_list) return <button type="button" className={className} data-tip={label} aria-label={label} onClick={() => onPick(m.key, m.in_list!)}>{children}</button>;
  if (external) return <a className={className} data-tip={label} aria-label={label} href={external} target="_blank" rel="noopener noreferrer">{children}</a>;
  return <Link className={className} data-tip={label} aria-label={label} to={m.organization_id ? `/accounts/${m.organization_id}` : "/tenders"}>{children}</Link>;
}

/** The side panel's deadlines: tenders closing in the next two weeks, as a short dated list. */
function Deadlines({ d, onPick }: { d: Brief; onPick: (key: string, slot: Slot) => void }) {
  const list = d.week.deadlines;
  const labelOf = (m: Deadline) => tr("{}: tender closes {}", m.name ?? "", day(m.date));
  return <section className="td-rl" aria-labelledby="td-rl-dl">
    <h2 id="td-rl-dl">{tr("Deadlines, next two weeks")}</h2>
    {list.length === 0 ? <p className="td-note">{tr("No tender closes in the next two weeks.")}</p>
      : <ol className="td-rl-dls">
        {list.slice(0, DEADLINES_SHOWN).map((m) => <li key={m.key}>
          <Target m={m} className="td-rl-dl" label={labelOf(m)} onPick={onPick}>
            <span className={`td-rl-day${m.days_left <= 7 ? " is-soon" : ""}`} aria-hidden="true">
              <small>{day(m.date, { weekday: "short" })}</small><b>{new Date(`${m.date}T12:00:00`).getDate()}</b></span>
            <span className="td-rl-t"><b>{m.name ?? tr("Unknown buyer")}</b>{m.title && <span>{m.title}</span>}<small>{inDays(m.days_left)}</small></span>
          </Target>
        </li>)}
      </ol>}
    {list.length > DEADLINES_SHOWN && <Link className="td-rl-all" to="/tenders">{tr("See all {} open tenders", number(list.length))} →</Link>}
  </section>;
}

/** The rest of "what should I do today": the tenders this person is working on and their deadlines, rivals' moves at their accounts, the market's
 *  biggest change, and (for reviewers) the moves waiting. Each part appears only when it has something. */
function Hub({ d }: { d: Brief }) {
  const rem = d.tender_reminders ?? [];
  const moves = d.hub?.rival_moves ?? [];
  const market = d.hub?.market;
  const review = d.hub?.review;
  if (!rem.length && !moves.length && !market?.items.length && market?.kind !== "pending" && !review) return null;
  return <>
    {rem.length > 0 && <section className="td-rl" aria-labelledby="td-rl-rem">
      <h2 id="td-rl-rem">{tr("Your tender deadlines")}</h2>
      <ol className="td-rl-dls">{rem.map((r) => <li key={r.id}>
        <Link className="td-rl-dl" to={`/tenders?notice=${r.id}`}>
          <span className={`td-rl-day${r.days_left <= 7 ? " is-soon" : ""}`} aria-hidden="true"><small>{tr("days")}</small><b>{r.days_left}</b></span>
          <span className="td-rl-t"><b>{r.buyer ?? tr("Unknown buyer")}</b>{r.title && <span>{r.title}</span>}
            <small>{r.stage === "bidding" ? tr("You are bidding") : tr("You are considering it")} · {inDays(r.days_left)}</small></span>
        </Link></li>)}</ol>
    </section>}
    {moves.length > 0 && <section className="td-rl" aria-labelledby="td-rl-rv">
      <h2 id="td-rl-rv">{tr("Rivals at your accounts, last {} days", d.hub?.move_days ?? 14)}</h2>
      <ol className="td-rl-dls">{moves.map((m) => <li key={m.id} className="td-rv">
        <span className="td-rl-t"><b>{m.firm}</b><span>{m.headline}</span>
          <small>{day(m.date)} · {m.by_rule ? tr("Published by a rule, not reviewed") : tr("Confirmed")}{m.source && <> · <a href={m.source} target="_blank" rel="noreferrer noopener">{tr("Source")} ↗</a></>}</small>
          <small>{tr("At")} {m.accounts.map((a, i) => <span key={a.id}>{i > 0 && ", "}<Link to={`/accounts/${a.id}`}>{a.name}</Link></span>)}{m.more_accounts > 0 && ` +${m.more_accounts}`}</small>
          {m.so_what && <small>{tr("For us:")} {m.so_what}</small>}</span></li>)}</ol>
      <Link className="td-rl-all" to="/competitors/changed">{tr("All competitor moves")} →</Link>
    </section>}
    {(market?.items.length || market?.kind === "pending") && <section className="td-rl" aria-labelledby="td-rl-mk">
      <h2 id="td-rl-mk">{tr("The market this week")}</h2>
      {market?.kind === "pending" ? <p className="td-note">{tr("The market view is being prepared. It appears here the next time you open Today.")}</p>
        : <ol className="td-rl-dls">{market!.items.map((m, i) => <li key={i}><span className="td-rl-t"><b>{m.title}</b>{m.meaning && <span>{m.meaning}</span>}{m.basis && <small>{m.basis}</small>}</span></li>)}</ol>}
      <Link className="td-rl-all" to="/market">{tr("Market trends")} →</Link>
    </section>}
    {review && <p className="td-note"><Link to={review.link}>{tr("{} competitor moves wait for your review", number(review.waiting))} →</Link></p>}
  </>;
}

/** What came in since the last visit, as counts; each opens the list of those items above the cards. */
function NewSince({ d, sinceLabel, openKind, onKind }: { d: Brief; sinceLabel: string; openKind: NewKind | null; onKind: (k: NewKind) => void }) {
  const tiles: { k: NewKind; label: string }[] = [
    { k: "signal", label: tr("buying signals") }, { k: "tender", label: tr("tenders") },
    { k: "reply", label: tr("replies") }, { k: "campaign", label: tr("campaigns started") },
  ];
  const any = tiles.some((t) => (d.week.new[t.k] ?? 0) > 0);
  return <section className="td-rl" aria-labelledby="td-rl-new">
    <h2 id="td-rl-new">{sinceLabel}</h2>
    {!any ? <p className="td-note">{tr("Nothing new has come in yet.")}</p>
      : <ul className="td-rl-new">
        {tiles.filter((t) => (d.week.new[t.k] ?? 0) > 0).map((t) => <li key={t.k}>
          <button type="button" className={`td-count td-c-${t.k}`} aria-expanded={openKind === t.k} aria-controls="td-newlist" onClick={() => onKind(t.k)}>
            <b>{number(d.week.new[t.k] ?? 0)}</b><span>{t.label}</span></button>
        </li>)}
      </ul>}
  </section>;
}

function NewList({ d, kind, onPick, onClose }: { d: Brief; kind: NewKind; onPick: (key: string, slot: Slot) => void; onClose: () => void }) {
  const [all, setAll] = useState(false);
  const items = d.new.filter((n) => n.kind === kind);
  const shown = all ? items : items.slice(0, NEW_SHOWN);
  const page = { signal: { to: "/signals", label: tr("Open buying signals") }, tender: { to: "/tenders", label: tr("Open tenders") },
    reply: { to: "/people", label: tr("Open people") }, campaign: { to: "/campaigns", label: tr("Open campaigns") } }[kind];
  const title = { signal: tr("New buying signals"), tender: tr("New tenders"), reply: tr("Replies"), campaign: tr("Campaigns started") }[kind];
  return <section className="td-newlist" id="td-newlist" aria-label={title}>
    <div className="td-newlist-h">
      <h2>{title} <span>{number(items.length)}</span></h2>
      <Link to={page.to}>{page.label}</Link>
      <button type="button" className="td-btn td-btn-quiet" onClick={onClose}>{tr("Close")}</button>
    </div>
    <ol>
      {shown.map((n) => {
        let who: React.ReactNode = n.organization ? <Link to={`/accounts/${n.organization.id}`}>{n.organization.name}</Link> : n.buyer ?? "";
        let text = n.text ?? "";
        if (n.kind === "reply" && n.person) {
          who = <Link to={`/people/${n.person.id}`}>{n.person.name}</Link>;
          text = n.via === "gmail"
            ? (n.organization ? tr("{} wrote to your Gmail: “{}”.", n.organization.name, n.text ?? "") : tr("Wrote to your Gmail: “{}”.", n.text ?? ""))
            : n.organization ? tr("{} replied to “{}”.", n.organization.name, n.text ?? "") : tr("Replied to “{}”.", n.text ?? "");
        } else if (n.kind === "campaign" && n.campaign) {
          who = <Link to={`/campaigns/${n.campaign.id}`}>{n.campaign.name}</Link>;
          text = tr("Started sending to {}.", counted(n.campaign.people, ["person", "people"], ["osoby", "osób", "osób"]));
        } else if (n.kind === "tender" && !n.organization && safeHref(n.url)) {
          who = <a href={safeHref(n.url)} target="_blank" rel="noopener noreferrer">{n.buyer} ↗</a>;
        }
        return <li key={n.key}>
          <time dateTime={n.at}>{day(n.at, { day: "numeric", month: "short" })}</time>
          <span className="td-newlist-who">{who}</span>
          <span className="td-newlist-t">{text}</span>
          {n.in_list && <button type="button" className="td-onlist" onClick={() => onPick(n.key, n.in_list!)}>
            {n.in_list === "today" ? tr("On today’s list") : tr("In up next")}</button>}
        </li>;
      })}
    </ol>
    {items.length > NEW_SHOWN && <button type="button" className="td-btn td-btn-quiet" aria-expanded={all} onClick={() => setAll((v) => !v)}>
      {all ? tr("Show fewer") : tr("Show all {}", number(items.length))}</button>}
  </section>;
}

/* ------------------------------------------------------------------ the list: one card per item, with its next step on the card */
/** The short tag on a card: what kind of work this is. */
function tagOf(a: Action): string {
  const w = whyOf(a);
  return a.regulation ? tr("Legal deadline") : a.asked ? tr("Wrote to us") : a.kind === "rival" ? tr("Rival contract ends")
    : a.deal && a.kind === "signal" ? tr("Open deal") : a.decide && a.kind === "tender" && (a.days_left ?? 0) > 30 ? tr("Bid or no bid") : tr(WHY_SHORT[w]);
}

/** One item: who, what happened, why it matters, and the next step. Most items can be dealt with from the card; "Details" opens the full brief. */
function Card({ a, selected, onOpen, onReply, onMark, onDismiss }: { a: Action; selected: boolean; onOpen: () => void; onReply: () => void;
  onMark: (a: Action, m: Mark) => void; onDismiss: (a: Action, m: "dismissed" | "no_bid", reason: string) => void }) {
  const [asking, setAsking] = useState<"dismissed" | "no_bid" | null>(null);
  const w = whyOf(a);
  const soon = (a.kind === "tender" || a.kind === "rival" || a.regulation) && (a.days_left ?? 99) <= 7;
  const line = rowLine(a);
  const go = primary(a);
  const opened = () => { track(a, "opened").catch(() => undefined); };
  const gmailHref = a.kind === "reply" && a.via === "gmail" ? safeHref(a.gmail?.url) : undefined;
  const canReplyHere = a.kind === "reply" && a.person && a.via !== "gmail" && a.reply && !a.reply.answered;
  const decide = a.kind === "tender" && Boolean(a.decide);
  const dismissable = a.kind === "signal" || a.kind === "tender" || a.kind === "rival";
  const chips = [a.deal ? tr("Deal: {}", a.deal.stage ? `${a.deal.title} · ${a.deal.stage}` : a.deal.title) : null,
    a.fit?.name ?? null, rowWho(a)].filter(Boolean) as string[];
  return <article className={`td-card td-w-${w}${selected ? " is-sel" : ""}`} data-key={a.key} aria-labelledby={`td-row-${a.key}`}>
    <Mono name={nameOf(a)} size="md" logo={a.organization?.logo_url} />
    <div className="td-card-main">
      <p className="td-card-top">
        <Chip w={w}>{tagOf(a)}</Chip>
        <b className="td-card-org">{nameOf(a)}</b>
        <AccountTier t={a.organization?.tier} />
        {a.kind === "reply" && a.via === "gmail" && <span className="td-via">{tr("Gmail")}</span>}
        <span className={`td-card-cue${soon ? " is-soon" : ""}`}>{cue(a)}</span>
      </p>
      <h3><button type="button" id={`td-row-${a.key}`} className="td-card-open" aria-haspopup="dialog" onClick={onOpen}>{line || nameOf(a)}</button></h3>
      <p className="td-card-why">{whyReason(a)}</p>
      {chips.length > 0 && <ul className="td-card-chips" aria-label={tr("Details")}>{chips.map((c) => <li key={c}>{c}</li>)}</ul>}
      {asking && <div className="td-b-whynot" role="group" aria-label={asking === "no_bid" ? tr("Why no bid?") : tr("Why is it not relevant?")}>
        <span>{asking === "no_bid" ? tr("Why no bid?") : tr("Why is it not relevant?")}</span>
        {FEEDBACK_REASONS.filter(([k]) => asking !== "no_bid" || k !== "ghost_job").map(([k, label]) =>
          <button key={k} type="button" className="sfb-chip" onClick={() => { setAsking(null); onDismiss(a, asking, k); }}>{tr(label)}</button>)}
        <button type="button" className="td-btn td-btn-quiet" onClick={() => setAsking(null)}>{tr("Cancel")}</button>
      </div>}
    </div>
    <div className="td-card-acts">
      {gmailHref
        ? <a className="btn primary" href={gmailHref} target="_blank" rel="noopener noreferrer" onClick={opened}>{tr("Open in Gmail")} ↗</a>
        : canReplyHere
        ? <button type="button" className="btn primary" onClick={() => { opened(); onReply(); }}>{tr("Reply to {}", firstName(a.person!.name))}</button>
        : go.href
        ? <a className="btn primary" href={go.href} target="_blank" rel="noopener noreferrer" onClick={opened}>{go.label} ↗</a>
        : <Link className="btn primary" to={go.to!} onClick={opened}>{go.label}</Link>}
      {decide
        ? <span className="td-card-pair">
            <button type="button" className="td-btn td-done" onClick={() => onMark(a, "bid")}>{ICON.check}{tr("Bid")}</button>
            <button type="button" className="td-btn" aria-expanded={asking === "no_bid"} onClick={() => setAsking(asking === "no_bid" ? null : "no_bid")}>{tr("No bid")}</button>
          </span>
        : <button type="button" className="td-btn td-done" onClick={() => onMark(a, "done")}>{ICON.check}{tr("Mark done")}</button>}
      <span className="td-card-quiet">
        <button type="button" className="td-link" aria-haspopup="dialog" onClick={onOpen}>{tr("Details")}</button>
        <button type="button" className="td-link" onClick={() => onMark(a, "later")}>{tr("Not now")}</button>
        {!decide && dismissable && <button type="button" className="td-link" aria-expanded={asking === "dismissed"}
          onClick={() => setAsking(asking === "dismissed" ? null : "dismissed")}>{tr("Not relevant")}</button>}
      </span>
    </div>
  </article>;
}

function DoneRow({ label, kind, outcome, logo, answer, onUndo }: { label: string; kind: Kind; outcome: Mark | "answered"; logo?: string | null;
  answer?: Answer | null; onUndo: () => void }) {
  const answered = outcome === "answered" && answer;
  const who = answered && answer.person ? answer.person : label;      // an answered reply is about a person: the company is in the mark
  return <li className={`td-row is-done td-w-${whyOf({ kind, strength: 3 })}${answered ? " is-answered" : ""}`}>
    <span className="td-rank td-rank-done" aria-hidden="true">{ICON.check}</span>
    <Mono name={label} size="sm" logo={logo} />
    <span className="td-row-main">
      <span className="td-row-name">{who}</span>
      <span className="td-row-state">{answered ? answeredLine(answer) : tr(MARK_LABEL[outcome as Mark] ?? "Done")}</span>
    </span>
    {answered
      ? <button type="button" className="td-btn td-btn-quiet td-undo" onClick={onUndo} aria-label={tr("Still waiting for an answer: put {} back on the list", who)}>{tr("Still waiting")}</button>
      : <button type="button" className="td-btn td-btn-quiet td-undo" onClick={onUndo} aria-label={tr("Undo for {}", label)}>{tr("Undo")}</button>}
  </li>;
}

/** Shown when the person has replies to deal with but no Gmail connected: with it, an answer sent from Gmail ticks the reply off here. */
function GmailNudge({ onClose }: { onClose: () => void }) {
  return <div className="td-nudge" role="note">
    <span className="td-nudge-ico" aria-hidden="true">{ICON.mail}</span>
    <div>
      <b>{tr("Connect Gmail so replies you answer there are ticked off here")}</b>
      <p>{tr("Read-only. It only looks up people already in the app, and keeps the subject, the date and Gmail's short preview, never the whole email.")}</p>
      <p className="td-nudge-acts"><Link className="td-nudge-go" to="/connections#cn-gmail">{tr("Connect Gmail")}</Link>
        <button type="button" className="td-btn td-btn-quiet" onClick={onClose}>{tr("Not now")}</button></p>
    </div>
  </div>;
}

/* ------------------------------------------------------------------ the brief for the selected item */
function BriefPanel({ a, rank, total, slot, canCampaign, canNote, autoCompose = 0, onMark, onBack }: { a: Action; rank: number; total: number; slot: Slot; canCampaign: boolean;
  canNote: boolean; autoCompose?: number; onMark: (a: Action, m: Mark) => void; onBack?: () => void }) {
  const org = a.organization;
  const name = nameOf(a);
  const w = whyOf(a);
  const go = primary(a);
  const src = safeHref(a.source?.url);
  const opened = () => { track(a, "opened").catch(() => undefined); };
  const facts = [org?.country ? countryName(org.country) : null, org?.priority === "P1" ? tr("Top priority on your list") : null,
    org?.relationship && RELATIONSHIP[org.relationship] ? tr(RELATIONSHIP[org.relationship]) : null].filter(Boolean) as string[];
  const person = a.person ? { ...a.person, ...(a.contacts.find((c) => c.id === a.person!.id) ?? {}) } as Contact : null;
  const people = person ? [] : a.contacts;
  const more: { label: string; to?: string; href?: string; onPick?: () => void }[] = [];
  if (org && go.to !== `/accounts/${org.id}`) more.push({ label: tr("Open the company page"), to: `/accounts/${org.id}` });
  if (src && go.href !== src) more.push({ label: a.asked ? tr("Open the deal in Pipedrive") : tr("Read the source"), href: src, onPick: opened });
  if (org && (a.contacts.length > 0 || person)) more.push({ label: tr("Everyone we know at {}", org.name), to: `/accounts/${org.id}?tab=people` });
  if (canCampaign && a.rule_id && !a.asked) more.push({ label: tr("Start a campaign about this"), to: `/campaigns/new?rules=${a.rule_id}` });
  if (a.kind === "tender") more.push({ label: tr("All open tenders"), to: "/tenders" });
  else if (a.regulation) more.push({ label: tr("All regulatory deadlines"), to: "/calendar" });
  else if (a.kind === "signal" && !a.asked) more.push({ label: tr("All buying signals"), to: "/signals" });
  if (a.kind === "rival" && src && go.href !== src) more.push({ label: tr("Open the award notice"), href: src, onPick: opened });
  if (a.deal?.url) more.push({ label: tr("Open the deal in Pipedrive"), href: a.deal.url });
  const text = a.asked
    ? tr("{} wrote to us. In Pipedrive the deal is now at {}.", a.person?.name ?? tr("Someone at {}", name), a.asked.stage ?? "")
    : a.kind === "reply" && a.person
    ? tr("{} answered our email from the campaign “{}”.", a.person.name, a.title ?? "")
    : a.kind === "follow_up" && a.person && a.revive
      ? [tr("{} answered our email from the campaign “{}” on {} and asked us to come back later.", a.person.name, a.title ?? "", day(a.revive.said_at, { day: "numeric", month: "long" })),
        a.revive.said ? tr("They wrote: “{}”", firstWords(a.revive.said, 240)) : null].filter(Boolean).join(" ")
    : a.kind === "follow_up" && a.person
      ? tr("{} opened our email from the campaign “{}” {} and clicked {}. No answer yet.", a.person.name, a.title ?? "",
        counted(a.engagement?.opens ?? 0, ["time", "times"], ["raz", "razy", "razy"]), counted(a.engagement?.clicks ?? 0, ["time", "times"], ["raz", "razy", "razy"]))
      : a.text;
  const headline = a.title && a.kind !== "reply" && a.kind !== "follow_up" ? a.title.replace(/[.\s]+$/, "") : null;
  // a reply we hold in Lemlist: answer it right here (the composer sits under their words), or open the whole conversation on the person page
  const said = a.kind === "reply" && a.person && a.via !== "gmail" ? a.reply ?? null : null;
  // an email to your own Gmail: what they wrote is Gmail's short preview, and the answer is written in Gmail (the composer here sends through Lemlist)
  const gm = a.kind === "reply" && a.person && a.via === "gmail" ? a.gmail ?? null : null;
  const gmailHref = safeHref(gm?.url);
  const alsoIn = a.kind === "reply" && (a.channels?.length ?? 0) > 1
    ? (a.via === "gmail" ? tr("They also answered your campaign in Lemlist.") : tr("Their reply is in your Gmail too.")) : null;
  const [compose, setCompose] = useState(autoCompose);
  const [asking, setAsking] = useState<"dismissed" | "no_bid" | null>(null);
  useEffect(() => setAsking(null), [a.key]);
  const decide = a.kind === "tender" && Boolean(a.decide);
  const dismissable = a.kind === "signal" || a.kind === "tender" || a.kind === "rival";
  // the reason is the useful part: it tells the Library which rules mislead (signal_feedback); the item then leaves the list for 90 days
  const notRelevant = (m: "dismissed" | "no_bid", reason: string) => {
    if (canRate(a.key)) void post("/api/feedback", { key: a.key, useful: false, reason, shown_on: "today" }).catch(() => undefined);
    setAsking(null);
    onMark(a, m);
  };                  // "Reply to Klaus" in the action bar opens the composer and puts the cursor in it
  const replyConfig = useReplyConfig(Boolean(said));

  const actionBar = <div className="td-b-acts">
    <span className="td-b-main">
      {gm && a.person
        ? <>{gmailHref
            ? <a className="btn primary" href={gmailHref} target="_blank" rel="noopener noreferrer" onClick={opened}>{tr("Open in Gmail")} ↗</a>
            : <Link className="btn primary" to={`/people/${a.person.id}`} onClick={opened}>{tr("Answer {}", firstName(a.person.name))}</Link>}
          {gmailHref && <Link className="btn rp-open" to={`/people/${a.person.id}`}>{tr("Open person")}</Link>}</>
        : said && a.person
        ? <><button type="button" className="btn primary" aria-controls="td-reply" onClick={() => { setCompose((n) => n + 1); opened(); }}>{tr("Reply to {}", firstName(a.person.name))}</button>
          <Link className="btn rp-open" to={`/people/${a.person.id}`}>{tr("Open person")}</Link></>
        : go.href
        ? <a className="btn primary" href={go.href} target="_blank" rel="noopener noreferrer" onClick={opened}>{go.label} ↗</a>
        : <Link className="btn primary" to={go.to!} onClick={opened}>{go.label}</Link>}
      <MoreMenu items={more} />
    </span>
    <span className="td-b-marks">
      {decide ? <>
        <button type="button" className="td-btn td-done" onClick={() => onMark(a, "bid")}>{ICON.check}{tr("Bid")}</button>
        <button type="button" className="td-btn" aria-expanded={asking === "no_bid"} onClick={() => setAsking(asking === "no_bid" ? null : "no_bid")}>{tr("No bid")}</button>
      </> : <button type="button" className="td-btn td-done" onClick={() => onMark(a, "done")} aria-keyshortcuts="D">{ICON.check}{tr("Mark done")}</button>}
      <button type="button" className="td-btn td-btn-quiet" onClick={() => onMark(a, "later")} aria-keyshortcuts="N">{tr("Not now")}</button>
      {!decide && dismissable && <button type="button" className="td-btn td-btn-quiet" aria-expanded={asking === "dismissed"}
        onClick={() => setAsking(asking === "dismissed" ? null : "dismissed")}>{tr("Not relevant")}</button>}
    </span>
    {asking && <div className="td-b-whynot" role="group" aria-label={asking === "no_bid" ? tr("Why no bid?") : tr("Why is it not relevant?")}>
      <span>{asking === "no_bid" ? tr("Why no bid?") : tr("Why is it not relevant?")}</span>
      {FEEDBACK_REASONS.filter(([k]) => asking !== "no_bid" || k !== "ghost_job").map(([k, label]) =>
        <button key={k} type="button" className="sfb-chip" onClick={() => notRelevant(asking, k)}>{tr(label)}</button>)}
    </div>}
  </div>;

  return <article className={`td-brief td-w-${w}`} aria-labelledby="td-brief-h">
    {onBack && <div className="td-sheet-bar">
      <button type="button" className="td-btn td-btn-quiet td-back" onClick={onBack} autoFocus>{ICON.back}{tr("Back to the list")}</button>
      <span>{slot === "today" ? tr("{} of {} today", rank, total) : tr("Up next, number {}", rank)}</span>
    </div>}
    <div className="td-b-scroll">
      <header className="td-b-head">
        <div className="td-b-top">
          <Chip w={w}>{whyLong(a)}</Chip>
          {!onBack && <span className="td-b-rank">{slot === "today" ? tr("{} of {} today", rank, total) : tr("Up next, number {}", rank)}</span>}
        </div>
        <div className="td-b-id">
          <Mono name={name} size="lg" logo={org?.logo_url} />
          <div>
            <h2 id="td-brief-h">{org ? <Link to={`/accounts/${org.id}`}>{name}</Link> : name}</h2>
            {facts.length > 0 && <p className="td-b-facts">{facts.map((f) => <span key={f}>{f}</span>)}</p>}
            {org?.tier && <p className="td-b-tier"><AccountTier t={org.tier} withWhy /></p>}
          </div>
        </div>
        <p className="td-b-why">{whyReason(a)}</p>
        {a.deal && <p className="td-b-deal">{tr("Open deal")}: {a.deal.url ? <a href={safeHref(a.deal.url) ?? undefined} target="_blank" rel="noopener noreferrer">{a.deal.title}</a> : a.deal.title}
          {a.deal.stage ? ` · ${a.deal.stage}` : ""}</p>}
      </header>
      {actionBar}
      <div className="td-b-body">
        {a.kind === "tender" && a.days_left != null && <div className="td-b-clock" role="group" aria-label={tr("Deadline")}>
          <b>{a.days_left <= 0 ? "0" : a.days_left}</b>
          <span>{a.days_left === 1 ? tr("day left") : tr("days left")}<br /><strong>{tr("Deadline {}", day(a.deadline, { weekday: "long", day: "numeric", month: "long" }))}</strong></span>
        </div>}

        <section className="td-b-sec">
          <h3>{(said || gm) && a.person ? tr("What {} wrote", firstName(a.person.name)) : tr("What happened")}</h3>
          {!said && !gm && (headline || text) && <p className="td-b-text">{headline && <b>{headline}. </b>}{text}</p>}
          {gm && a.person && <div className="td-b-reply td-gm" id="td-reply">
            <p className="td-gm-meta">
              <span className="td-gm-src">{ICON.mail}{tr("In your Gmail")}</span>
              {a.happened && <time dateTime={a.happened}>{day(a.happened, { weekday: "short", day: "numeric", month: "long" })}, {clock(a.happened)}</time>}
            </p>
            {gm.subject && <p className="td-gm-subj">{gm.subject}</p>}
            {gm.snippet
              ? <blockquote className="td-gm-snip"><p>{gm.snippet}</p></blockquote>
              : <p className="td-gm-none">{tr("Gmail kept no preview of this email.")}</p>}
            <p className="td-gm-note">{tr("Gmail's short preview. The whole email and your answer are in Gmail.")}</p>
            <div className="td-b-reply-foot">
              {gmailHref ? <a className="rp-alt" href={gmailHref} target="_blank" rel="noopener noreferrer" onClick={opened}>{tr("Open in Gmail")} ↗</a> : <span />}
              <Link className="rp-alt" to={`/people/${a.person.id}#emails`}>{tr("Open conversation")} →</Link>
            </div>
          </div>}
          {alsoIn && <p className="td-b-src td-also">{alsoIn}</p>}
          {!said && !gm && (a.happened || src) && <p className="td-b-src">
            {a.happened && <span>{day(a.happened, { weekday: "short", day: "numeric", month: "long" })}</span>}
            {src && <a href={src} target="_blank" rel="noopener noreferrer" onClick={opened}>{a.source?.name || tr("Original page")} ↗</a>}
            {(a.more ?? 0) > 0 && org && <Link to={`/accounts/${org.id}`}>{a.regulation ? tr("{} more deadlines", a.more) : tr("{} more news items", a.more)}</Link>}
          </p>}
          {!said && !gm && (a.kind === "signal" || a.kind === "tender") && canRate(a.key) && <Feedback itemKey={a.key} shownOn="today" />}
          {said && a.person && <div className="td-b-reply" id="td-reply">
            <ReplyCard reply={said} name={a.person.name} title={person?.title ?? a.person.title} company={org?.name} photo={person?.photo_url} />
            <div className="td-b-reply-foot">
              {said.answered ? <p className="rp-none">{said.answered.status === "sent" ? tr("Answered from here {}.", ago(said.answered.at)) : tr("An answer from here was not confirmed. Check Lemlist.")}</p>
                : <span />}
              <Link className="rp-alt" to={`/people/${a.person.id}#emails`}>{tr("Open conversation")} →</Link>
            </div>
            <ReplySort key={said.activity_id} activityId={said.activity_id} label={said.label} canNote={canNote} />
            <ReplyComposer key={a.person.id} personId={a.person.id} personName={a.person.name} reply={said} config={replyConfig} openSignal={compose} />
          </div>}
        </section>

        {(a.fit || a.offer !== undefined) && <section className="td-b-sec td-b-fit">
          <h3>{tr("What to offer")}</h3>
          {a.fit && <p><b>{a.fit.name}</b><span className={`td-fit-l${a.fit.level === "strong" ? " is-strong" : ""}`}>
            {a.fit.level === "strong" ? tr("Strong fit") : tr("Possible fit")}</span></p>}
          {a.fit?.why && !repeats(a.fit.why, `${a.title ?? ""} ${a.text ?? ""}`) && <p className="td-b-fit-why">{a.fit.why}</p>}
          <OfferLine o={a.offer} />
        </section>}

        <section className="td-b-sec">
          <h3>{tr("Who to contact")}</h3>
          {person && <ul className="td-people"><PersonLine c={person} /></ul>}
          {people.length > 0 && <ul className="td-people">{people.map((c, i) => <PersonLine key={c.id} c={c} tag={i === 0 && c.matches ? tr("Matches the role to ask for") : undefined} />)}</ul>}
          {a.who && <p className="td-ask">{tr("The research suggests asking for: {}", a.who)}</p>}
          {a.champion && <p className="td-ask">{a.champion.client ? tr("A past champion of ours at {}.", a.champion.client) : tr("A past champion of ours.")}{" "}
            {a.champion.from ? tr("Suggested: a personal note from {}, who knew them.", a.champion.from) : tr("Suggested: a personal note from whoever knew them.")}</p>}
          {!person && people.length === 0 && org && org.people != null && <p className="td-nobody">
            {tr("Nobody at {} is on file yet.", org.name)} <Link to={`/accounts/${org.id}?tab=people`}>{tr("Find people at {}", org.name)}</Link></p>}
          {!person && people.length === 0 && !org && <p className="td-nobody">{tr("A buyer we do not track as an account yet. The tender page names the contact.")}</p>}
        </section>

        {a.opener && <section className={`td-b-sec td-b-open${a.opener_kind === "step" ? " is-step" : ""}`}>
          <div className="td-b-open-h">
            <h3>{a.opener_kind === "step" ? tr("Suggested next step") : tr("Opening line")}</h3>
            {a.opener_kind !== "step" && <CopyButton text={a.opener} />}
          </div>
          <p>{a.asked ? tr(a.opener) : a.opener}</p>
        </section>}
      </div>
    </div>
  </article>;
}

function PersonLine({ c, tag }: { c: Contact; tag?: string }) {
  return <li className={tag ? "is-lead" : undefined}>
    <Face name={c.name} photo={c.photo_url} committee={c.committee} />
    <span className="td-person">
      <Link to={`/people/${c.id}`}>{c.name}</Link>
      {c.title && <span className="td-person-t">{c.title}</span>}
      {tag && <span className="td-person-tag">{tag}</span>}
      {!tag && c.committee && COMMITTEE_LABEL[c.committee] && <span className="td-person-grp"><i style={{ background: COMMITTEE_HUE[c.committee] }} aria-hidden="true" />{tr(COMMITTEE_LABEL[c.committee])}</span>}
    </span>
    {c.has_email !== undefined && <span className={`td-mail${c.has_email ? " on" : ""}`}>{c.has_email ? tr("Email ✓") : tr("No email")}</span>}
  </li>;
}

/* ------------------------------------------------------------------ recent conversations: what moved this week, even when nothing waits */
function wayLabel(e: ConvEvent): string {
  if (e.way === "in") return tr("They wrote");
  if (e.way === "both") return tr("On a shared email");
  if (e.way === "step") return e.step ? tr("Campaign step {}", e.step) : tr("Campaign step");
  return e.by === "you" ? tr("You wrote") : e.by ? tr("{} wrote", e.by) : tr("We wrote");
}
function statusLabel(c: Conversation): string {
  if (c.status === "waiting_you") return tr("Waiting for you");
  if (c.status === "waiting_them") return tr("Waiting for them");
  if (c.status === "answered") return c.answer?.by_you ? tr("You answered") : c.answer?.by ? tr("{} answered", c.answer.by) : tr("Answered");
  return "";
}
const CHANNEL: Record<Channel, string> = { gmail: "Gmail", lemlist: "Lemlist" };

function RecentConversations({ c }: { c: Conversations }) {
  return <section className="td-conv" id="td-conv" aria-labelledby="td-conv-h">
    <div className="td-conv-head">
      <h2 id="td-conv-h">{tr("Recent conversations")}</h2>
      <p>{tr("Email with your contacts in the last {} days, from your Gmail and Lemlist. Newest first.", c.days)}</p>
    </div>
    {c.items.length === 0
      ? <p className="td-q-empty">{tr("No emails with your contacts in the last {} days.", c.days)}</p>
      : <ol className="td-conv-list">
          {c.items.map((x) => {
            const more = x.emails - x.events.length;
            return <li key={x.person.id} className={`td-conv-row${x.status ? ` is-${x.status}` : ""}`}>
              <Mono name={x.organization?.name ?? x.person.name} size="sm" logo={x.organization?.logo_url} />
              <div className="td-conv-who">
                <Link to={`/people/${x.person.id}`}><b>{x.person.name}</b></Link>
                {x.organization && <Link className="td-conv-org" to={`/accounts/${x.organization.id}`}>{x.organization.name}</Link>}
              </div>
              <ul className="td-conv-ev" aria-label={tr("Emails with {}", x.person.name)}>
                {x.events.map((e, i) => <li key={`${e.at}-${i}`}>
                  <span className={`td-conv-way is-${e.way}`}>{wayLabel(e)}</span>
                  <span className="td-conv-subj">{e.subject ?? e.campaign ?? ""}</span>
                  <span className="td-conv-meta">
                    <span className="td-conv-ch">{e.channels.map((ch) => tr(CHANNEL[ch])).join(" + ")}</span>
                    <time dateTime={e.at} title={`${day(e.at, { weekday: "long", day: "numeric", month: "long" })}, ${clock(e.at)}`}>{ago(e.at)}</time>
                  </span>
                </li>)}
                {more > 0 && <li className="td-conv-more">{tr("and {} earlier", counted(more, ["email", "emails"], ["e-mail", "e-maile", "e-maili"]))}</li>}
              </ul>
              {x.status && <span className={`td-conv-st is-${x.status}`}>{statusLabel(x)}</span>}
            </li>;
          })}
        </ol>}
    {c.more > 0 && <p className="td-note td-conv-rest">{tr("{} more people this week.", number(c.more))}</p>}
  </section>;
}

/** The side panel's version: the five latest people, one line each, and a way to the full list. */
function ConvMini({ c, open, onToggle }: { c: Conversations; open: boolean; onToggle: () => void }) {
  const top = c.items.slice(0, CONV_SHOWN);
  return <section className="td-rl" aria-labelledby="td-rl-conv">
    <h2 id="td-rl-conv">{tr("Latest conversations")}</h2>
    {top.length === 0 ? <p className="td-note">{tr("No emails with your contacts in the last {} days.", c.days)}</p>
      : <ol className="td-rl-conv">
        {top.map((x) => {
          const e = x.events[0];
          return <li key={x.person.id}>
            <Face name={x.person.name} />
            <span className="td-rl-t">
              <Link to={`/people/${x.person.id}`}><b>{x.person.name}</b></Link>
              <span>{[x.organization?.name, e ? `${wayLabel(e)}${e.subject || e.campaign ? `: ${e.subject ?? e.campaign}` : ""}` : null].filter(Boolean).join(" · ")}</span>
              {x.status && <small className={`td-conv-st is-${x.status}`}>{statusLabel(x)}</small>}
            </span>
            <time dateTime={x.last_at}>{agoShort(x.last_at)}</time>
          </li>;
        })}
      </ol>}
    {c.items.length > 0 && <button type="button" className="td-rl-all" aria-expanded={open} aria-controls="td-conv" onClick={onToggle}>
      {open ? tr("Hide the full list") : tr("See all {}", number(c.items.length + c.more))}</button>}
  </section>;
}

/* ------------------------------------------------------------------ empty and finished */
function AllDone({ done }: { done: number }) {
  return <div className="td-state td-state-done" role="status">
    <span className="td-state-mark" aria-hidden="true">{ICON.check}</span>
    <h2>{tr("All done for today")}</h2>
    <p>{tr("You dealt with {} today. The list fills again tomorrow morning.", counted(done, ["item", "items"], ["sprawę", "sprawy", "spraw"]))}</p>
    <p className="td-state-links"><Link to="/signals">{tr("Look through buying signals")}</Link><Link to="/tenders">{tr("See open tenders")}</Link></p>
  </div>;
}

/** Nothing on today's list: instead of zeros, the strongest items from up next (cards, given by the page), else the top-priority companies. */
function NothingUrgent({ d, worth }: { d: Brief; worth: boolean }) {
  return <div className="td-state">
    <h2>{tr("Nothing urgent today")}</h2>
    <p>{worth ? tr("No tender closes soon, nobody is waiting for an answer and no strong new signal came in. These are worth a look: the freshest news nobody has acted on.")
      : d.next_up.length > 0 ? tr("No tender closes soon, nobody is waiting for an answer and no strong new signal came in. These top-priority companies are a good place to start.")
      : tr("No tender closes soon, nobody is waiting for an answer and no strong new signal came in.")}</p>
    {!worth && d.next_up.length > 0 && <ol className="td-nextup">
      {d.next_up.map((x) => <li key={x.organization.id}>
        <Mono name={x.organization.name} size="sm" logo={x.organization.logo_url} />
        <div>
          <Link to={`/accounts/${x.organization.id}`}><b>{x.organization.name}</b></Link>
          <span className="td-person-t">{countryName(x.organization.country)}</span>
          {x.next_step && <p>{tr("Next step from your list: {}", x.next_step)}</p>}
        </div>
      </li>)}
    </ol>}
    {!worth && <p className="td-state-links"><Link to="/signals">{tr("Look through buying signals")}</Link><Link to="/tenders">{tr("See open tenders")}</Link></p>}
  </div>;
}

/* ------------------------------------------------------------------ the page */
export default function Today({ canCampaign = false, canNote = false }: { canReview?: boolean; canCampaign?: boolean; canNote?: boolean }) {
  useLanguage();
  const [d, setD] = useState<Brief | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [revision, setRevision] = useState(0);
  const [marks, setMarks] = useState<Record<string, Mark>>({});
  const [undone, setUndone] = useState<Set<string>>(new Set());
  const [markErr, setMarkErr] = useState<unknown>(null);
  const [showNext, setShowNext] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [sheet, setSheet] = useState(false);
  const [compose, setCompose] = useState<{ key: string; n: number } | null>(null);
  const [filter, setFilter] = useState<Filter>("all");
  const [lastMark, setLastMark] = useState<string | null>(null);
  const [allConv, setAllConv] = useState(false);
  const [newKind, setNewKind] = useState<NewKind | null>(null);
  const [phone, setPhone] = useState(() => typeof window !== "undefined" && window.matchMedia?.(PHONE).matches);
  const [sync, setSync] = useState<SyncStatus | null>(null);
  const [syncBusy, setSyncBusy] = useState(false);
  const [syncNote, setSyncNote] = useState("");
  const [nudge, setNudge] = useState(() => { try { return localStorage.getItem(NUDGE_KEY) !== "off"; } catch { return true; } });
  const pollRef = useRef<number | null>(null);

  useEffect(() => {
    const request = new AbortController();
    setErr(null);
    api<Brief>("/api/today/brief", { signal: request.signal })
      .then((data) => { if (!request.signal.aborted) { setD(data); setMarks({}); setUndone(new Set()); if (data.sync) setSync(data.sync); } })
      .catch((error) => { if (!request.signal.aborted) setErr(error); });
    return () => request.abort();
  }, [revision]);
  useEffect(() => {
    const mq = window.matchMedia?.(PHONE);
    if (!mq) return;
    const on = () => setPhone(mq.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);

  useEffect(() => () => { if (pollRef.current) window.clearTimeout(pollRef.current); }, []);

  // "Sync now": read Lemlist and the person's own Gmail now, follow the two reads, then load the list again
  const runSync = async () => {
    if (pollRef.current) window.clearTimeout(pollRef.current);
    setSyncBusy(true); setSyncNote("");
    try {
      const r = await post<SyncResult>("/api/today/sync");
      setSync(r.status);
      if (r.wait_s > 0) {
        setSyncNote(tr("The last sync is still on its way. Try again in {} seconds.", r.wait_s));
        setSyncBusy(false);
        return;
      }
      if (r.queued.length === 0) {
        setSyncNote(r.status.lemlist.configured || r.status.gmail.connected ? tr("Already reading. The list updates when it finishes.")
          : tr("Neither Lemlist nor your Gmail is connected, so there is nothing to read."));
        setSyncBusy(false);
        setRevision((n) => n + 1);
        return;
      }
      const started = Date.now();
      const tick = async () => {
        let still = false;
        try {
          const s = await api<SyncStatus>("/api/today/sync");
          setSync(s);
          still = s.lemlist.running || s.gmail.running;
        } catch { /* keep the last status: the list still reloads below */ }
        if (still && Date.now() - started < SYNC_POLL_FOR_MS) { pollRef.current = window.setTimeout(tick, SYNC_POLL_MS); return; }
        setSyncNote(still ? tr("Still reading. The list updates on your next visit.") : tr("Up to date."));
        setSyncBusy(false);
        setRevision((n) => n + 1);
      };
      pollRef.current = window.setTimeout(tick, SYNC_POLL_MS);
    } catch (e) {
      setMarkErr(e);
      setSyncBusy(false);
    }
  };
  const closeNudge = () => { setNudge(false); try { localStorage.setItem(NUDGE_KEY, "off"); } catch { /* this visit only */ } };

  const actions = d?.actions ?? [];
  const queue = d?.queue ?? [];
  const openToday = actions.filter((a) => !marks[a.key]);
  const openNext = queue.filter((a) => !marks[a.key]);
  const inFilter = (a: Action) => filter === "all" || groupOf(a) === filter;
  const order = [...openToday, ...(showNext ? openNext : [])].filter(inFilter);
  const serverDone = (d?.done_today ?? []).filter((x) => !undone.has(x.key));
  const doneTodayCount = serverDone.filter((x) => x.slot === "today").length + actions.filter((a) => marks[a.key]).length;
  const total = actions.length + serverDone.filter((x) => x.slot === "today").length;

  // the item the keyboard and the drawer work on; the drawer itself opens only on request
  const current = [...actions, ...queue].find((a) => a.key === selected && !marks[a.key]) ?? null;
  useEffect(() => { if (!current && sheet) setSheet(false); }, [current, sheet]);

  // the sidebar's count beside Today follows the list as items are marked
  useEffect(() => { if (d) window.dispatchEvent(new CustomEvent("ri:today-left", { detail: openToday.length })); }, [d, openToday.length]);

  const slotOf = (key: string): Slot => (queue.some((a) => a.key === key) ? "next" : "today");
  /** Pick an item; `open` also opens its brief in the drawer, `focus` moves the keyboard to its card. */
  const select = useCallback((key: string, slot?: Slot, focus = false, open = false) => {
    if (slot === "next") setShowNext(true);
    setFilter("all");
    setSelected(key);
    if (open) setSheet(true);
    if (focus && !open) window.setTimeout(() => document.getElementById(`td-row-${key}`)?.focus(), 0);
  }, []);

  const onMark = (a: Action, m: Mark) => {
    setMarkErr(null);
    const slot = slotOf(a.key);
    const i = order.findIndex((x) => x.key === a.key);
    const next = order.filter((x) => x.key !== a.key)[Math.min(Math.max(i, 0), order.length - 2)] ?? null;
    setMarks((s) => ({ ...s, [a.key]: m }));
    setLastMark(a.key);
    setSelected(next && (slot === "next" || slotOf(next.key) === "today") ? next.key : null);
    if (!next || phone) setSheet(false);           // on a wide screen an open drawer moves on to the next item
    track(a, m, slot).catch((e) => {
      setMarkErr(e);
      setMarks((s) => { const x = { ...s }; delete x[a.key]; return x; });
    });
  };
  const onUndoLocal = (a: Action) => {
    setMarks((s) => { const x = { ...s }; delete x[a.key]; return x; });
    track(a, "undo").catch((e) => { setMarkErr(e); setMarks((s) => ({ ...s, [a.key]: marks[a.key] })); });
  };
  // "Not relevant" or "No bid" with a reason: the reason tells the Library which rules mislead; the item then leaves the list for 90 days
  const dismiss = (a: Action, m: "dismissed" | "no_bid", reason: string) => {
    if (canRate(a.key)) void post("/api/feedback", { key: a.key, useful: false, reason, shown_on: "today" }).catch(() => undefined);
    onMark(a, m);
  };
  const onUndoServer = (x: Done) => {
    setUndone((s) => new Set(s).add(x.key));
    post("/api/today/brief/items", { key: x.key, outcome: "undo" }).then(() => setRevision((n) => n + 1)).catch((e) => {
      setMarkErr(e);
      setUndone((s) => { const n = new Set(s); n.delete(x.key); return n; });
    });
  };

  // keyboard: up and down move through the cards, Enter opens the brief, D marks done, N puts aside, Escape closes the brief
  const onMarkRef = useRef(onMark);
  onMarkRef.current = onMark;
  const keyState = useRef({ order, current, sheet });
  keyState.current = { order, current, sheet };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey) return;
      const t = e.target as HTMLElement;
      const { order: list, current: cur, sheet: open } = keyState.current;
      if (e.key === "Escape" && open) { setSheet(false); return; }
      if (t.closest?.("input, textarea, select, [contenteditable='true'], [role=menu], .nav")) return;
      const row = (t.closest?.("[data-key]") as HTMLElement | null)?.dataset.key ?? null;
      const free = t === document.body || t.classList?.contains("td-card-open");
      const i = list.findIndex((x) => x.key === (row ?? cur?.key));
      if ((e.key === "ArrowDown" || e.key === "j" || e.key === "ArrowUp" || e.key === "k") && free && !open && list.length) {
        e.preventDefault();
        const down = e.key === "ArrowDown" || e.key === "j";
        const n = list[i < 0 ? 0 : Math.min(list.length - 1, Math.max(0, i + (down ? 1 : -1)))];
        setSelected(n.key);
        document.getElementById(`td-row-${n.key}`)?.focus();
      } else if (e.key === "Enter" && t === document.body && cur && !open) {
        e.preventDefault();
        setSheet(true);
      } else if ((e.key === "d" || e.key === "D" || e.key === "n" || e.key === "N") && cur && (free || (open && Boolean(t.closest?.(".td-brief"))))
        && !t.closest?.("a, button:not(.td-card-open)")) {
        e.preventDefault();
        onMarkRef.current(cur, e.key.toLowerCase() === "d" ? "done" : "later");
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // the drawer: lock the page behind it, and bring focus back to the card on close
  useEffect(() => {
    if (!sheet) return;
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const key = selected;
    return () => { document.body.style.overflow = prev; if (key) document.getElementById(`td-row-${key}`)?.focus(); };
  }, [sheet, selected]);
  useEffect(() => { if (!sheet) setCompose(null); }, [sheet]);

  const sinceLabel = d ? (d.last_visit
    ? tr("New since {}", (daysSince(d.since) ?? 0) < 6 ? new Date(d.since).toLocaleDateString(loc(), { weekday: "long" }) : day(d.since, { day: "numeric", month: "short" }))
    : tr("New in the last 7 days")) : "";
  const rankOf = (a: Action) => {
    const i = actions.findIndex((x) => x.key === a.key);
    return i >= 0 ? i + 1 + serverDone.filter((x) => x.slot === "today").length : total + queue.findIndex((x) => x.key === a.key) + 1;
  };
  const hasReplies = [...actions, ...queue].some((a) => a.kind === "reply") || serverDone.some((x) => x.kind === "reply");
  const pick = (k: string, s: Slot) => select(k, s, true, true);

  // the sentence under the greeting: how much is left, and where to start
  const first = openToday[0];
  const summary = !d ? "" : first
    ? <><b>{tr("To do today: {}.", counted(openToday.length, ["item", "items"], ["sprawa", "sprawy", "spraw"]))}</b> {tr("Start with {}: {}.", nameOf(first), whyLong(first).toLowerCase())}</>
    : total > 0 ? tr("All {} done. The list fills again tomorrow morning.", total) : tr("Nothing urgent on the list today.");

  // what the list shows: today's items (filtered), up next behind a toggle, and when today is empty the best of up next as "worth a look"
  const match = (a: Action) => filter === "all" || groupOf(a) === filter;
  const emptyToday = actions.length === 0 && serverDone.every((x) => x.slot !== "today");
  const worth = emptyToday ? openNext.slice(0, WORTH_SHOWN) : [];
  const listToday = (emptyToday ? worth : openToday).filter(match);
  const listNext = (emptyToday ? openNext.slice(WORTH_SHOWN) : openNext).filter(match);
  const doneAll = [
    ...serverDone.map((x) => ({ key: x.key, label: x.label ?? tr("Item"), kind: x.kind, outcome: x.outcome, logo: x.logo_url, answer: x.answer, undo: () => onUndoServer(x) })),
    ...[...actions, ...queue].filter((a) => marks[a.key]).map((a) => ({ key: a.key, label: nameOf(a), kind: a.kind, outcome: marks[a.key] as Mark | "answered",
      logo: a.organization?.logo_url, answer: null, undo: () => onUndoLocal(a) })),
  ];
  const last = lastMark ? [...actions, ...queue].find((a) => a.key === lastMark && marks[a.key]) : null;
  const card = (a: Action) => <Card key={a.key} a={a} selected={current?.key === a.key} onOpen={() => select(a.key, slotOf(a.key), false, true)}
    onReply={() => { setCompose((c) => ({ key: a.key, n: (c?.n ?? 0) + 1 })); select(a.key, slotOf(a.key), false, true); }} onMark={onMark} onDismiss={dismiss} />;

  return <div className="td">
    <Header name={d?.name ?? null} summary={summary} done={doneTodayCount} total={total}
      sync={sync ? <SyncBar s={sync} busy={syncBusy} note={syncNote} onSync={() => void runSync()} /> : null} />
    <div className="page td-body">
      {err ? <Err e={err} onRetry={() => setRevision((n) => n + 1)} /> : !d ? <Skeleton rows={8} label={tr("Loading today's list")} /> : <>
        <Err e={markErr} />
        <div className="td-grid">
          <section className="td-list" aria-labelledby="td-list-h">
            <h2 id="td-list-h" className="td-list-h">{emptyToday ? tr("Worth a look") : tr("Your list, most urgent first")}</h2>
            {!emptyToday && <Filters items={openToday} on={filter} onPick={setFilter} />}
            {nudge && sync && !sync.gmail.connected && hasReplies && <GmailNudge onClose={closeNudge} />}
            {newKind && <NewList d={d} kind={newKind} onPick={pick} onClose={() => setNewKind(null)} />}
            {last && <p className="td-undo-bar" role="status">
              <span>{tr("{}: {}.", nameOf(last), tr(MARK_LABEL[marks[last.key]]))}</span>
              <button type="button" className="td-link" onClick={() => { onUndoLocal(last); setLastMark(null); }}>{tr("Undo")}</button></p>}
            {emptyToday && <NothingUrgent d={d} worth={worth.length > 0} />}
            {!emptyToday && openToday.length === 0 && <AllDone done={doneTodayCount} />}
            {listToday.length > 0 && <div className="td-cards">{listToday.map(card)}</div>}
            {filter !== "all" && listToday.length === 0 && <p className="td-q-empty">{tr("Nothing of this kind on today’s list.")}</p>}
            {listNext.length > 0 && <div className="td-next">
              <button type="button" className="td-next-t" aria-expanded={showNext} aria-controls="td-next-list" onClick={() => setShowNext((v) => !v)}>
                {ICON.chevron}<span>{tr("Up next")}</span><small>{tr("{} more, if you have time", listNext.length)}</small>
              </button>
              {showNext && <div className="td-cards td-cards-next" id="td-next-list">{listNext.map(card)}</div>}
              {showNext && d.more_actions > queue.length && <p className="td-note">
                {tr("{} more companies have news from the last three weeks.", number(d.more_actions - queue.length))} <Link to="/signals">{tr("See buying signals")}</Link></p>}
            </div>}
            {doneAll.length > 0 && <section className="td-donelist" aria-labelledby="td-done-h">
              <h2 id="td-done-h">{tr("Done today")} <span>{number(doneAll.length)}</span></h2>
              <ol className="td-q">{doneAll.map((x) => <DoneRow key={x.key} label={x.label} kind={x.kind} outcome={x.outcome} logo={x.logo} answer={x.answer} onUndo={x.undo} />)}</ol>
            </section>}
            {order.length > 1 && <p className="td-keys" aria-hidden="true">
              <kbd>↑</kbd><kbd>↓</kbd> {tr("move")} <kbd>Enter</kbd> {tr("open")} <kbd>D</kbd> {tr("done")} <kbd>N</kbd> {tr("not now")}</p>}
          </section>

          <aside className="td-rail" aria-label={tr("This week")}>
            <Deadlines d={d} onPick={pick} />
            <Hub d={d} />
            <NewSince d={d} sinceLabel={sinceLabel} openKind={newKind} onKind={(k) => setNewKind((v) => (v === k ? null : k))} />
            {d.conversations && <ConvMini c={d.conversations} open={allConv} onToggle={() => setAllConv((v) => !v)} />}
          </aside>
        </div>
        {d.conversations && allConv && <RecentConversations c={d.conversations} />}

        {current && sheet && <div className="td-scrim" aria-hidden="true" onClick={() => setSheet(false)} />}
        <div className={`td-detail${current && sheet ? " is-open" : ""}`}
          {...(current && sheet ? { role: "dialog", "aria-modal": true, "aria-labelledby": "td-brief-h" } : { hidden: true })}>
          {current && sheet && <BriefPanel key={current.key} a={current} rank={rankOf(current)} total={total} slot={slotOf(current.key)} canCampaign={canCampaign}
            canNote={canNote} autoCompose={compose?.key === current.key ? compose.n : 0} onMark={onMark} onBack={() => setSheet(false)} />}
        </div>
      </>}
    </div>
  </div>;
}
