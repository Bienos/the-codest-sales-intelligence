import { RiMark } from "../components/RiMark";
import { ClipboardEvent, DragEvent, FormEvent, KeyboardEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ApiError, api, getToken, patch, post, renewSession } from "../api";
import { getLanguage, tr } from "../locale";
import { Err, Skeleton } from "../components/ui";
import { Markdown } from "../components/Markdown";
import { ACCEPT, Attachment, MAX_FILES, kindOf, readFile, sizeText, useDictation, useRecorder } from "../components/assistantInput";
import "../styles/assistant.css";

/* The assistant, laid out like a chat app: past conversations on the left (pinned first, then by day), the open one on the right with its
   own address (/assistant/<id>), a new conversation one click away. Conversations are kept on the server per person (ri/api/assistant_api.py);
   the one an older page kept in this browser is imported once. On a phone the list slides in from the side. */

type Step = { name: string; title: string; args?: Record<string, unknown> };
type Msg = { role: "user" | "assistant"; content: string; steps?: Step[]; error?: boolean; model?: string | null; followups?: string[]; attachments?: Attachment[] };
type Convo = { id: string; title: string; pinned: boolean; updated_at: string; messages: number };
type Status = { ready: boolean; source: "personal" | "company" | null; model: string; personal_key: { saved: boolean; usable: boolean; hint?: string | null };
  company: { configured: boolean; tokens_left: number; cap: number }; tools: { name: string; title: string }[]; mcp_url: string;
  voice?: "server" | "browser"; models?: { id: ModelId; name: string; model: string }[]; model_choice?: { allowed: boolean; default: ModelId | null } };
type ModelId = "haiku" | "sonnet" | "opus";
const MODEL_NOTE: Record<ModelId, string> = { haiku: "Fastest and cheapest, fine for quick questions",
  sonnet: "Balanced: better answers and better at reading files", opus: "Most capable, for hard questions and long documents" };
const PICK_KEY = "ri_assistant_model";
const savedPick = (): ModelId | null => { try { const v = localStorage.getItem(PICK_KEY); return v === "haiku" || v === "sonnet" || v === "opus" ? v : null; } catch { return null; } };

const SUGGESTIONS = [
  "What should I do today, and why?",
  "Which of my accounts have the strongest buying signals this month?",
  "Summarise everything we know about our biggest open opportunity.",
  "Which open tenders fit us best right now?",
  "Start a campaign for companies with the strongest buying signals this month.",
  "Where did we meet competitors in deals, and how did it go?",
];
const SUG_KIND = ["Today", "Signals", "Deals", "Tenders", "Campaigns", "Competitors"];

/* the single conversation older versions of this page kept in the browser: moved to the server once, then removed here */
const legacyKey = (email: string) => `ri_assistant_${email}`;
function takeLegacy(email: string): Msg[] {
  try { const v = JSON.parse(localStorage.getItem(legacyKey(email)) || "[]"); return Array.isArray(v) ? v.slice(-40) : []; } catch { return []; }
}
function dropLegacy(email: string) { try { localStorage.removeItem(legacyKey(email)); } catch { /* storage unavailable */ } }

type Head = { id: string; title: string; created: boolean };

/** An error the server wrote in English, in the page's language. Errors saved before the plain wording (the AI service's own
 *  technical message) show the plain one. */
const errorText = (m: string) => tr(m.startsWith("The AI service refused the request:") ? "The AI service could not answer this question. Try again, or ask it in other words." : m);

/** The text as it is written, without the closing follow-up block the model adds (it arrives last). */
const visible = (t: string) => { const i = t.indexOf("<<next>>"); return (i >= 0 ? t.slice(0, i) : t.replace(/<{1,2}n?e?x?t?>?>?$/, "")).trimEnd(); };

/** One question, answered as a stream of small events: which conversation keeps it, the text as it is written, what is being looked up,
    then the whole answer with follow-up questions. */
async function ask(history: Msg[], conversationId: string | null, choice: ModelId | null, onHead: (h: Head) => void, onStep: (s: Step) => void,
                   onDelta: (text: string, step: number) => void): Promise<{ text: string; model?: string; followups: string[] }> {
  await renewSession();
  const t = getToken();
  const res = await fetch("/api/assistant/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...(t ? { Authorization: `Bearer ${t}` } : {}) },
    body: JSON.stringify({ lang: getLanguage(), conversation_id: conversationId, ...(choice ? { model: choice } : {}),
      messages: history.filter((m) => !m.error).slice(-40).map((m) => ({ role: m.role, content: m.content,
        ...(m.attachments?.length ? { attachments: m.attachments.map(({ name, media_type, size, data }) => ({ name, media_type, size, ...(data ? { data } : {}) })) } : {}) })) }),
  });
  if (!res.ok || !res.body) {
    let detail = res.statusText;
    try { const j = await res.json(); detail = typeof j.detail === "string" ? j.detail : detail; } catch { /* not json */ }
    throw new ApiError(res.status, detail);
  }
  const reader = res.body.getReader();
  const dec = new TextDecoder();
  let buf = "", text = "", model: string | undefined, followups: string[] = [];
  for (;;) {
    const { value, done } = await reader.read();
    if (value) buf += dec.decode(value, { stream: true });
    let nl: number;
    while ((nl = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, nl).trim();
      buf = buf.slice(nl + 1);
      if (!line) continue;
      const ev = JSON.parse(line);
      if (ev.type === "conversation") onHead({ id: ev.id, title: ev.title, created: !!ev.created });
      else if (ev.type === "delta") onDelta(ev.text, ev.step ?? 0);
      else if (ev.type === "tool") onStep({ name: ev.name, title: ev.title, args: ev.args });
      else if (ev.type === "answer") { text = ev.text; followups = Array.isArray(ev.followups) ? ev.followups : []; }
      else if (ev.type === "done") model = ev.model;
      else if (ev.type === "error") throw new ApiError(500, ev.message);
    }
    if (done) break;
  }
  return { text, model, followups };
}

function argText(a?: Record<string, unknown>): string {
  if (!a) return "";
  const v = Object.values(a).filter((x) => typeof x === "string" || typeof x === "number").map(String);
  return v.length ? v.join(" · ") : "";
}

/** "Pinned", "Today", "Yesterday", "Previous 7 days", "Previous 30 days", then month and year. */
function groupOf(c: Convo, now: Date): string {
  if (c.pinned) return "Pinned";
  const d = new Date(c.updated_at);
  const day = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const days = Math.round((day(now) - day(d)) / 86_400_000);
  if (days <= 0) return "Today";
  if (days === 1) return "Yesterday";
  if (days < 7) return "Previous 7 days";
  if (days < 30) return "Previous 30 days";
  return d.toLocaleDateString(getLanguage() === "pl" ? "pl-PL" : "en-GB", { month: "long", year: "numeric" });
}

const Ico = ({ d }: { d: string }) => <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d={d} fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" /></svg>;
const I_NEW = "M12 5v14M5 12h14";
const I_LIST = "M4 6h16M4 12h16M4 18h10";
const I_PIN = "M9 4h6l-1 6 4 3H6l4-3zM12 13v7";
const I_EDIT = "M4 20h4L19 9l-4-4L4 16zM14 6l4 4";
const I_DEL = "M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13";
const I_X = "M6 6l12 12M18 6L6 18";
const I_CLIP = "M20 11.5l-8.1 8.1a5 5 0 0 1-7.1-7.1l8.5-8.5a3.4 3.4 0 0 1 4.8 4.8l-8.4 8.4a1.7 1.7 0 0 1-2.4-2.4l7.7-7.7";
const I_MIC = "M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21M8.5 21h7";
const I_STOP = "M7 7h10v10H7z";
const I_LOCK = "M7 11V8a5 5 0 0 1 10 0v3M6 11h12v9H6z";
const I_PDF = "M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8zM14 3v5h5M9 13h6M9 17h4";

/** A file as a small card: the picture itself for an image, otherwise its kind, name and size. */
function FileChip({ a, onRemove }: { a: Attachment; onRemove?: () => void }) {
  const k = kindOf(a);
  return <li className={`as-file ${k}`} title={a.name}>
    {a.preview ? <img src={a.preview} alt="" /> : <span className="as-file-ico" aria-hidden="true"><Ico d={k === "image" ? I_CLIP : I_PDF} /></span>}
    <span className="as-file-txt"><b>{a.name}</b><small>{k === "pdf" ? "PDF" : k === "image" ? tr("Image") : tr("Text")}{a.size ? ` · ${sizeText(a.size)}` : ""}</small></span>
    {onRemove && <button type="button" className="as-file-x" onClick={onRemove} aria-label={tr("Remove {}", a.name)}><Ico d={I_X} /></button>}
  </li>;
}

function ConvoItem({ c, active, onOpen, onChanged }: { c: Convo; active: boolean; onOpen: () => void; onChanged: (deleted?: boolean) => void }) {
  const [edit, setEdit] = useState(false);
  const [title, setTitle] = useState(c.title);
  const [menu, setMenu] = useState(false);
  useEffect(() => setTitle(c.title), [c.title]);
  const save = () => { setEdit(false); const t = title.trim(); if (t && t !== c.title) void patch(`/api/assistant/conversations/${c.id}`, { title: t }).then(() => onChanged()); else setTitle(c.title); };
  const pin = () => { setMenu(false); void patch(`/api/assistant/conversations/${c.id}`, { pinned: !c.pinned }).then(() => onChanged()); };
  const del = () => { setMenu(false); if (window.confirm(tr("Delete this conversation? It cannot be undone."))) void api(`/api/assistant/conversations/${c.id}`, { method: "DELETE" }).then(() => onChanged(true)); };
  if (edit) return <li className="asx-item editing">
    <input autoFocus value={title} maxLength={120} aria-label={tr("Conversation name")} onChange={(e) => setTitle(e.target.value)} onBlur={save}
      onKeyDown={(e) => { if (e.key === "Enter") save(); if (e.key === "Escape") { setTitle(c.title); setEdit(false); } }} /></li>;
  return <li className={`asx-item${active ? " active" : ""}${menu ? " menu-open" : ""}`}>
    <button type="button" className="asx-open" onClick={onOpen} aria-current={active ? "page" : undefined} title={c.title}>
      {c.pinned && <span className="asx-pin" aria-label={tr("Pinned")}><Ico d={I_PIN} /></span>}<span className="asx-title">{c.title}</span></button>
    <button type="button" className="asx-more" aria-label={tr("Options for {}", c.title)} aria-expanded={menu} onClick={() => setMenu(!menu)}>⋯</button>
    {menu && <div className="asx-menu" role="menu" onMouseLeave={() => setMenu(false)}>
      <button type="button" role="menuitem" onClick={pin}><Ico d={I_PIN} />{c.pinned ? tr("Unpin") : tr("Pin")}</button>
      <button type="button" role="menuitem" onClick={() => { setMenu(false); setEdit(true); }}><Ico d={I_EDIT} />{tr("Rename")}</button>
      <button type="button" role="menuitem" className="danger" onClick={del}><Ico d={I_DEL} />{tr("Delete")}</button>
    </div>}
  </li>;
}

export default function Assistant({ email }: { email: string }) {
  const { cid } = useParams();
  const nav = useNavigate();
  const [st, setSt] = useState<Status | null>(null);
  const [stErr, setStErr] = useState<unknown>(null);
  const [list, setList] = useState<Convo[] | null>(null);
  const [q, setQ] = useState("");
  const [drawer, setDrawer] = useState(false);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [loading, setLoading] = useState(false);
  const [openErr, setOpenErr] = useState<unknown>(null);
  const [draft, setDraft] = useState("");
  const [params, setParams] = useSearchParams();
  useEffect(() => {          // another page asks a question for the reader (Insights: "read these numbers"): put it in the box, do not send it
    const ask = params.get("ask");
    if (!ask) return;
    setDraft(ask.slice(0, 8000));
    setParams((p) => { p.delete("ask"); return p; }, { replace: true });
  }, [params, setParams]);
  const [busy, setBusy] = useState(false);
  const [live, setLive] = useState<Step[]>([]);
  const [stream, setStream] = useState<{ step: number; text: string; intro: string }>({ step: -1, text: "", intro: "" });
  const [copied, setCopied] = useState<number | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const fresh = useRef<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<Attachment[]>([]);
  const [fileErr, setFileErr] = useState<string | null>(null);
  const [reading, setReading] = useState(0);
  const [dragging, setDragging] = useState(false);
  const drags = useRef(0);
  const dictation = useDictation(setDraft);
  const transcribe = useCallback(async (audio: Blob) => {
    await renewSession();
    const t = getToken();
    const res = await fetch("/api/assistant/transcribe", { method: "POST", body: audio,
      headers: { "Content-Type": audio.type || "audio/webm", ...(t ? { Authorization: `Bearer ${t}` } : {}) } });
    const j = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(typeof j.detail === "string" ? tr(j.detail) : tr("Your recording could not be turned into text. Try again, or type the question."));
    return String(j.text ?? "");
  }, []);
  const voiceApi = useMemo(() => ({
    transcribe,
    token: async () => { await renewSession(); return post<{ token: string; params: Record<string, string | string[]>; fallback?: Record<string, string | string[]> }>("/api/assistant/voice-token", {}); },
    usage: (seconds: number, extra: { firstMs?: number; model?: string; retried?: boolean }) => {
      void post("/api/assistant/voice-usage", { seconds: Math.min(300, Math.round(seconds * 10) / 10), first_ms: extra.firstMs, model: extra.model, retried: !!extra.retried }).catch(() => undefined);
    },
  }), [transcribe]);
  const recorder = useRecorder(setDraft, voiceApi);
  const server = st?.voice === "server" && recorder.supported;
  const warmUp = recorder.prefetch;
  useEffect(() => { if (server) warmUp(); }, [server, warmUp]);              // the connection token is ready before the microphone is pressed
  /* one face for both ways of speaking: the server records and detects the language; the browser listens live in one language */
  const voice = server ? {
    supported: true, listening: recorder.state === "recording", working: recorder.state === "transcribing", error: recorder.error,
    start: (base: string) => void recorder.start(base), stop: recorder.stop,
  } : { supported: dictation.supported, listening: dictation.listening, working: false, error: dictation.error, start: dictation.start, stop: dictation.stop };
  const clock = `${Math.floor(recorder.seconds / 60)}:${String(recorder.seconds % 60).padStart(2, "0")}`;
  const [pick, setPick] = useState<ModelId | null>(savedPick);
  const [modelMenu, setModelMenu] = useState(false);          // a conversation this page just started: its messages are already on screen

  const loadList = useCallback((query = q) => api<{ items: Convo[] }>(`/api/assistant/conversations${query.trim() ? `?q=${encodeURIComponent(query.trim())}` : ""}`)
    .then((r) => setList(r.items)).catch(() => setList((l) => l ?? [])), [q]);

  useEffect(() => { api<Status>("/api/assistant/status").then(setSt).catch(setStErr); }, []);
  useEffect(() => {                                    // once: keep the conversation an older page held in this browser
    const old = takeLegacy(email);
    const start = old.length ? post("/api/assistant/conversations", { messages: old.map((m) => ({ role: m.role, content: m.content, steps: m.steps ?? [], model: m.model ?? null, error: !!m.error })) })
      .then(() => dropLegacy(email)).catch(() => undefined) : Promise.resolve();
    void start.then(() => loadList(""));
  }, [email]);   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { const t = window.setTimeout(() => void loadList(q), 250); return () => window.clearTimeout(t); }, [q]);   // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {                                    // open the conversation in the address
    setDrawer(false); setOpenErr(null);
    if (!cid) { setMsgs([]); return; }
    if (fresh.current === cid) { fresh.current = null; return; }
    setLoading(true);
    api<{ messages: Msg[] }>(`/api/assistant/conversations/${cid}`).then((c) => setMsgs(c.messages)).catch(setOpenErr).finally(() => setLoading(false));
  }, [cid]);
  useEffect(() => { endRef.current?.scrollIntoView({ block: "end", behavior: "smooth" }); }, [msgs.length, live.length, busy]);
  useEffect(() => { if (!busy) inputRef.current?.focus(); }, [cid, busy]);

  const send = async (text: string, attached: Attachment[] = []) => {
    const question = text.trim() || (attached.length ? tr("Look at what I attached and tell me what matters for us.") : "");
    if (!question || busy || reading) return;
    if (voice.listening) { if (server) recorder.cancel(); else voice.stop(); }      // sending now: a recording in progress is dropped
    const history: Msg[] = [...msgs, { role: "user", content: question, ...(attached.length ? { attachments: attached } : {}) }];
    setMsgs(history); setDraft(""); setFiles([]); setFileErr(null); setBusy(true); setLive([]); setStream({ step: -1, text: "", intro: "" });
    const steps: Step[] = [];
    const got = { step: -1, text: "" };
    let here = cid ?? null;
    try {
      const r = await ask(history, here, chosen, (h) => {
        here = h.id;
        if (h.created) {
          fresh.current = h.id;
          setList((l) => [{ id: h.id, title: h.title, pinned: false, updated_at: new Date().toISOString(), messages: 1 }, ...(l ?? [])]);
          nav(`/assistant/${h.id}`, { replace: !cid });
        }
      }, (s) => {
        steps.push(s); setLive([...steps]);
        const intro = visible(got.text).trim();       // what the model said before looking things up ("Let me check your tenders.")
        got.text = ""; setStream((x) => ({ step: x.step, text: "", intro: intro || x.intro }));
      }, (piece, step) => {
        if (step !== got.step) { got.step = step; got.text = ""; }
        got.text += piece;
        setStream((x) => ({ step, text: got.text, intro: x.intro }));
      });
      setMsgs([...history, { role: "assistant", content: r.text, steps, model: r.model, followups: r.followups }]);
    } catch (e) {
      const m = e instanceof ApiError && e.message ? e.message : tr("The assistant did not answer. Try again in a minute.");
      setMsgs([...history, { role: "assistant", content: m, steps, error: true }]);
    } finally {
      setBusy(false); setLive([]); setStream({ step: -1, text: "", intro: "" });
      if (here) void loadList();
    }
  };
  const submit = (e: FormEvent) => { e.preventDefault(); void send(draft, files); };
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void send(draft, files); }
  };
  const addFiles = async (list: FileList | File[] | null) => {
    const picked = Array.from(list ?? []);
    if (!picked.length || !st?.ready) return;
    setFileErr(null);
    const room = MAX_FILES - files.length;
    if (room <= 0) { setFileErr(tr("Up to {} files per question.", MAX_FILES)); return; }
    setReading((n) => n + 1);
    try {
      const read = await Promise.all(picked.slice(0, room).map(readFile));
      const ok = read.filter((r): r is Attachment => typeof r !== "string");
      const bad = read.filter((r): r is string => typeof r === "string");
      if (picked.length > room) bad.push(tr("Up to {} files per question.", MAX_FILES));
      setFiles((f) => [...f, ...ok].slice(0, MAX_FILES));
      setFileErr(bad[0] ?? null);
    } finally { setReading((n) => n - 1); inputRef.current?.focus(); }
  };
  const onPaste = (e: ClipboardEvent<HTMLTextAreaElement>) => {
    const pasted = Array.from(e.clipboardData?.files ?? []);
    if (pasted.length) { e.preventDefault(); void addFiles(pasted); }
  };
  const hasFiles = (e: DragEvent) => Array.from(e.dataTransfer?.types ?? []).includes("Files");
  const drop = {
    onDragEnter: (e: DragEvent) => { if (!hasFiles(e)) return; e.preventDefault(); drags.current += 1; setDragging(true); },
    onDragOver: (e: DragEvent) => { if (hasFiles(e)) e.preventDefault(); },
    onDragLeave: (e: DragEvent) => { if (!hasFiles(e)) return; drags.current = Math.max(0, drags.current - 1); if (!drags.current) setDragging(false); },
    onDrop: (e: DragEvent) => { if (!hasFiles(e)) return; e.preventDefault(); drags.current = 0; setDragging(false); void addFiles(e.dataTransfer.files); },
  };
  const mic = () => { if (voice.listening) voice.stop(); else voice.start(draft); inputRef.current?.focus(); };
  useEffect(() => {                                    // the box grows with the question, up to a third of the screen
    const t = inputRef.current;
    if (!t) return;
    t.style.height = "auto";
    t.style.height = `${Math.min(t.scrollHeight, Math.round(window.innerHeight * 0.34))}px`;
  }, [draft]);
  const copy = (i: number, text: string) => { void navigator.clipboard?.writeText(text).then(() => { setCopied(i); window.setTimeout(() => setCopied(null), 1500); }).catch(() => undefined); };
  const lastAnswer = (() => { for (let i = msgs.length - 1; i >= 0; i--) if (msgs[i].role === "assistant") return i; return -1; })();
  const fresh_start = () => { if (busy) return; setDrawer(false); nav("/assistant"); setMsgs([]); window.setTimeout(() => inputRef.current?.focus(), 0); };

  const groups = useMemo(() => {
    const now = new Date();
    const out: [string, Convo[]][] = [];
    for (const c of list ?? []) {
      const g = groupOf(c, now);
      const last = out[out.length - 1];
      if (last && last[0] === g) last[1].push(c); else out.push([g, [c]]);
    }
    return out;
  }, [list]);
  const current = (list ?? []).find((c) => c.id === cid);

  const who = st?.source === "personal" ? tr("your own Anthropic key ({})", st.personal_key.hint ?? "") : st?.source === "company" ? tr("the company's AI allowance") : null;
  const empty = msgs.length === 0 && !loading && !openErr;
  const canPick = !!st?.model_choice?.allowed;
  const chosen: ModelId | null = canPick ? (pick ?? st?.model_choice?.default ?? null) : null;
  const shown = (st?.models ?? []).find((m) => m.id === chosen) ?? (st?.models ?? []).find((m) => m.model === st?.model);
  const choose = (m: ModelId) => { setPick(m); setModelMenu(false); try { localStorage.setItem(PICK_KEY, m); } catch { /* storage unavailable */ } inputRef.current?.focus(); };
  const canSend = !busy && !reading && !voice.working && !!st?.ready && (!!draft.trim() || files.length > 0);
  const hint = voice.listening ? (server ? tr("Listening {} · speak in any language, then press stop", clock) : tr("Listening… speak your question, then press stop"))
    : voice.working ? tr("Turning your recording into text…") : reading ? tr("Reading the file…")
    : fileErr ?? voice.error ?? (files.length ? tr("Add a question, or send the files as they are") : empty ? tr("Enter to send, Shift+Enter for a new line")
      : tr("Attach a screenshot, PDF or business card photo"));
  return <div className={`asx${drawer ? " drawer-open" : ""}`}>
    <aside className="asx-side" aria-label={tr("Conversations")}>
      <div className="asx-side-top">
        <button type="button" className="asx-newbtn" onClick={fresh_start} disabled={busy}><Ico d={I_NEW} />{tr("New conversation")}</button>
        <button type="button" className="asx-close" aria-label={tr("Close the list")} onClick={() => setDrawer(false)}><Ico d={I_X} /></button>
      </div>
      <input type="search" className="asx-search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={tr("Search conversations")} aria-label={tr("Search conversations")} />
      <nav className="asx-list">
        {!list ? <Skeleton rows={4} /> : list.length === 0 ? <p className="asx-none">{q ? tr("No conversation matches.") : tr("Your conversations will show here.")}</p>
          : groups.map(([g, cs]) => <section key={g}><h3>{tr(g)}</h3><ul>{cs.map((c) => <ConvoItem key={c.id} c={c} active={c.id === cid}
            onOpen={() => nav(`/assistant/${c.id}`)} onChanged={(deleted) => { if (deleted && c.id === cid) nav("/assistant"); void loadList(); }} />)}</ul></section>)}
      </nav>
      <p className="asx-side-foot">{tr("Only you can see your conversations.")}</p>
    </aside>
    <div className="asx-scrim" onClick={() => setDrawer(false)} aria-hidden="true" />

    <div className={`as${empty ? " is-empty" : ""}${dragging ? " is-dragging" : ""}`} {...drop}>
      {dragging && <div className="as-dropzone" aria-hidden="true"><span><Ico d={I_CLIP} />{tr("Drop to attach to your question")}</span></div>}
      <div className="asx-bar">
        <button type="button" className="asx-listbtn" onClick={() => setDrawer(true)} aria-label={tr("Conversations")}><Ico d={I_LIST} /><span>{tr("Conversations")}</span></button>
        <span className="asx-bar-title">{current?.title ?? (cid ? "" : tr("New conversation"))}</span>
        <button type="button" className="asx-listbtn" onClick={fresh_start} disabled={busy} aria-label={tr("New conversation")}><Ico d={I_NEW} /></button>
      </div>

      {empty && <header className="page-head as-head">
        <div>
          <span className="as-mark" aria-hidden="true"><RiMark size={30} tone="white" /></span>
          <h1>{tr("Ask the assistant")}</h1>
          <p className="sub">{tr("Ask anything about your accounts, buying signals, people, tenders, the forecast or competitors. It reads the app as you, so it sees exactly what you can see, and it never changes anything.")}</p>
        </div>
      </header>}

      {!st && (stErr ? <Err e={stErr} onRetry={() => { setStErr(null); api<Status>("/api/assistant/status").then(setSt).catch(setStErr); }} /> : <Skeleton rows={1} label={tr("Checking the assistant")} />)}
      {st && !st.ready && <p className="as-notice" role="note">
        {st.company.configured ? tr("This month's company AI allowance for the assistant is used up.") : tr("The assistant is not switched on for the company yet.")}{" "}
        {tr("You can save your own Anthropic key, or connect your own Claude or ChatGPT to the app instead.")} <Link to="/connections#ai">{tr("Set it up under My connections")}</Link>
      </p>}
      {st?.ready && empty && <p className="as-meta">{tr("Answers are paid with {}.", who)} <Link to="/connections#ai">{tr("Prefer your own Claude or ChatGPT?")}</Link></p>}

      <section className="as-log" aria-label={tr("Conversation")} aria-live="polite" aria-busy={busy || loading}>
        {openErr ? <Err e={openErr} onRetry={() => nav(0)} /> : loading ? <Skeleton rows={3} label={tr("Opening the conversation")} /> : null}
        {empty && <div className="as-empty">
          <h2>{tr("Try one of these")}</h2>
          <ul>{SUGGESTIONS.map((s, i) => <li key={s}><button type="button" onClick={() => void send(tr(s))} disabled={busy || !st?.ready}>
            <span className="as-k">{tr(SUG_KIND[i] ?? "Ask")}</span><span className="as-q">{tr(s)}</span><span className="as-go" aria-hidden="true">→</span></button></li>)}</ul>

        </div>}
        {empty && st?.ready && <div className="as-also">
          <span>{tr("Or")}</span>
          <button type="button" onClick={mic}><Ico d={I_MIC} />{tr("Speak your question")}</button>
          <button type="button" onClick={() => fileRef.current?.click()}><Ico d={I_CLIP} />{tr("Attach a screenshot, PDF or business card")}</button>
        </div>}
        {msgs.map((m, i) => <article key={i} className={`as-msg ${m.role}${m.error ? " error" : ""}`}>
          <span className="as-sr">{m.role === "user" ? tr("You asked") : tr("The assistant answered")}</span>
          {m.steps && m.steps.length > 0 && <details className="as-steps"><summary>{tr("Looked up {} things", m.steps.length)}</summary>
            <ol>{m.steps.map((s, j) => <li key={j}><b>{tr(s.title)}</b>{argText(s.args) && <span> {argText(s.args)}</span>}</li>)}</ol></details>}
          {m.attachments && m.attachments.length > 0 && <ul className="as-files in-msg">{m.attachments.map((a, j) => <FileChip key={j} a={a} />)}</ul>}
          {m.role === "assistant" && !m.error ? <Markdown text={m.content} /> : <p className="m-0">{m.error ? errorText(m.content) : m.content}</p>}
          {m.role === "assistant" && !m.error && <div className="as-acts">
            <button type="button" className="as-act" onClick={() => copy(i, m.content)} aria-label={tr("Copy the answer")}>
              <svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><path d="M9 9h10v11H9zM5 15V4h10" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinejoin="round" /></svg>
              {copied === i ? tr("Copied") : tr("Copy")}</button>
          </div>}
          {i === lastAnswer && !busy && m.followups && m.followups.length > 0 && <div className="as-next" aria-label={tr("Ask next")}>
            {m.followups.map((f) => <button key={f} type="button" onClick={() => void send(f)} disabled={!st?.ready}>{f}<span aria-hidden="true">→</span></button>)}
          </div>}
        </article>)}
        {busy && <article className={`as-msg assistant pending${stream.text && !live.length ? " streaming" : ""}`}>
          {(live.length > 0 || !stream.text) && <p className="as-thinking"><span className="as-dots" aria-hidden="true"><i /><i /><i /></span>
            {stream.intro || (live.length ? tr("Looking up: {}", tr(live[live.length - 1].title)) : tr("Thinking"))}</p>}
          {live.length > 0 && <ol className="as-live">{live.map((s, j) => <li key={j}>{tr(s.title)}{argText(s.args) && <span> {argText(s.args)}</span>}</li>)}</ol>}
          {stream.text && visible(stream.text) && <div className="as-streamed"><Markdown text={visible(stream.text)} /><span className="as-caret" aria-hidden="true" /></div>}
        </article>}
        <div ref={endRef} />
      </section>

      <form className={`as-compose${voice.listening ? " listening" : ""}${!st?.ready ? " off" : ""}`} onSubmit={submit}>
        <div className="as-box">
          {files.length > 0 && <ul className="as-files" aria-label={tr("Attached files")}>
            {files.map((a, j) => <FileChip key={`${a.name}-${j}`} a={a} onRemove={() => setFiles((f) => f.filter((_, k) => k !== j))} />)}</ul>}
          <label htmlFor="as-q" className="as-sr">{tr("Your question")}</label>
          <textarea id="as-q" ref={inputRef} rows={1} value={draft} onChange={(e) => setDraft(e.target.value)} onKeyDown={onKey} onPaste={onPaste} onFocus={() => { if (server) warmUp(); }} maxLength={8000}
            placeholder={voice.listening ? tr("Listening…") : tr("Ask about an account, a person, a signal, a tender...")} disabled={!st?.ready}
            data-gramm="false" data-enable-grammarly="false" />
          <div className="as-tools">
            <button type="button" className="as-tool" onClick={() => fileRef.current?.click()} disabled={!st?.ready || files.length >= MAX_FILES}
              aria-label={tr("Attach files")} title={tr("Attach images, PDFs or text files (or paste / drop them here)")}><Ico d={I_CLIP} /></button>
            <span className={`as-hint${(fileErr || voice.error) && !voice.listening && !voice.working ? " warn" : ""}${voice.working ? " working" : ""}`} role={fileErr || voice.error ? "alert" : undefined}>
              {voice.listening && <span className="as-wave" aria-hidden="true"><i /><i /><i /><i /></span>}{hint}</span>
            {st?.ready && shown && <div className="as-model">
              <button type="button" className={`as-model-btn${canPick ? "" : " locked"}`} onClick={() => setModelMenu(!modelMenu)} aria-expanded={modelMenu} aria-haspopup="menu"
                title={canPick ? tr("Choose the model that answers") : tr("Connect your own Anthropic key to choose the model")}>
                {!canPick && <Ico d={I_LOCK} />}{shown.name}<span aria-hidden="true">▾</span></button>
              {modelMenu && <div className="as-model-menu" role="menu" onMouseLeave={() => setModelMenu(false)}>
                {(st.models ?? []).map((m) => <button key={m.id} type="button" role="menuitemradio" aria-checked={m.id === shown.id} disabled={!canPick}
                  className={m.id === shown.id ? "on" : ""} onClick={() => choose(m.id)}>
                  <b>{m.name}</b><small>{tr(MODEL_NOTE[m.id])}</small></button>)}
                {!canPick && <p>{tr("Choosing the model works with your own Anthropic key, paid by you.")} <Link to="/connections#ai" onClick={() => setModelMenu(false)}>{tr("Connect it under My connections")}</Link></p>}
              </div>}
            </div>}
            <button type="button" className={`as-tool as-mic${voice.listening ? " on" : ""}${voice.working ? " working" : ""}`} onClick={mic} disabled={!st?.ready || busy || voice.working}
              aria-pressed={voice.listening} aria-label={voice.listening ? tr("Stop dictation") : tr("Speak your question")}
              title={voice.supported ? (voice.listening ? tr("Stop dictation") : tr("Speak your question")) : tr("Voice input works in Chrome, Edge and Safari. This browser does not offer it.")}>
              <Ico d={voice.listening ? I_STOP : I_MIC} /></button>
            <button type="submit" className="primary as-send" disabled={!canSend} aria-label={busy ? tr("Answering") : tr("Ask")}>
              <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M12 19V5M6 11l6-6 6 6" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" /></svg></button>
          </div>
        </div>
        <input ref={fileRef} type="file" multiple accept={ACCEPT} hidden onChange={(e) => { void addFiles(e.target.files); e.target.value = ""; }} />
      </form>
      <p className="as-fine">{tr("The assistant can be wrong. Check important facts on the linked pages. Your conversations are kept for you only and you can delete them.")}</p>
    </div>
  </div>;
}
