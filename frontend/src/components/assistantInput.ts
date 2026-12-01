import { useCallback, useEffect, useRef, useState } from "react";
import { getLanguage, tr } from "../locale";

/* What the assistant's question box can take besides typing: files (screenshots, photos, PDFs, text files) and the person's voice.
   Files are read in the browser and sent with the question; the server keeps only their names (ri/api/assistant_api.py). Images are
   scaled down first (the model reads up to about 1568 px on the long side anyway), which keeps a phone photo to a few hundred KB. */

export type Attachment = { name: string; media_type: string; size: number; data?: string; preview?: string };

export const MAX_FILES = 5;
const MAX_PDF = 10 * 1024 * 1024;
const MAX_TEXT = 1024 * 1024;
const MAX_IMAGE_IN = 25 * 1024 * 1024;
const LONG_EDGE = 1568;
const TEXT_EXT = /\.(txt|md|markdown|csv|tsv|json|eml|log|xml|html?|vcf|ics)$/i;
export const ACCEPT = "image/png,image/jpeg,image/gif,image/webp,application/pdf,text/*,.txt,.md,.csv,.tsv,.json,.eml,.log,.vcf,.ics";

const readAs = (f: Blob, how: "url" | "text") => new Promise<string>((ok, bad) => {
  const r = new FileReader();
  r.onload = () => ok(String(r.result));
  r.onerror = () => bad(r.error);
  if (how === "url") r.readAsDataURL(f); else r.readAsText(f);
});
const b64 = (dataUrl: string) => dataUrl.slice(dataUrl.indexOf(",") + 1);

async function image(f: File): Promise<Attachment> {
  if (f.type === "image/gif") {                                           // keep animation; GIFs are small
    const url = await readAs(f, "url");
    return { name: f.name, media_type: "image/gif", size: f.size, data: b64(url), preview: url };
  }
  const src = await readAs(f, "url");                                     // a data: address: the app's CSP allows data: images, not blob:
  {
    const img = await new Promise<HTMLImageElement>((ok, bad) => { const i = new Image(); i.onload = () => ok(i); i.onerror = bad; i.src = src; });
    const scale = Math.min(1, LONG_EDGE / Math.max(img.naturalWidth, img.naturalHeight));
    const keep = scale === 1 && f.size < 1_500_000 && (f.type === "image/png" || f.type === "image/jpeg" || f.type === "image/webp");
    let url: string;
    if (keep) url = src;
    else {
      const c = document.createElement("canvas");
      c.width = Math.round(img.naturalWidth * scale); c.height = Math.round(img.naturalHeight * scale);
      const g = c.getContext("2d");
      if (!g) throw new Error("no canvas");
      g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height);          // transparent screenshots read better on white than on black
      g.drawImage(img, 0, 0, c.width, c.height);
      url = f.type === "image/png" && scale === 1 ? c.toDataURL("image/png") : c.toDataURL("image/jpeg", 0.88);
    }
    const media_type = url.slice(5, url.indexOf(";"));
    return { name: f.name || tr("Pasted image"), media_type, size: Math.round(b64(url).length * 0.75), data: b64(url), preview: url };
  }
}

/** One file as an attachment, or a sentence saying why it cannot be one. */
export async function readFile(f: File): Promise<Attachment | string> {
  const isText = f.type.startsWith("text/") || f.type === "application/json" || TEXT_EXT.test(f.name);
  try {
    if (f.type.startsWith("image/")) {
      if (!/^image\/(png|jpeg|gif|webp)$/.test(f.type)) return tr("{} is an image type the assistant cannot read. Use PNG, JPEG, WebP or GIF.", f.name);
      if (f.size > MAX_IMAGE_IN) return tr("{} is too large (images up to 25 MB).", f.name);
      return await image(f);
    }
    if (f.type === "application/pdf" || /\.pdf$/i.test(f.name)) {
      if (f.size > MAX_PDF) return tr("{} is too large (PDFs up to 10 MB).", f.name);
      return { name: f.name, media_type: "application/pdf", size: f.size, data: b64(await readAs(f, "url")) };
    }
    if (isText) {
      if (f.size > MAX_TEXT) return tr("{} is too large (text files up to 1 MB).", f.name);
      return { name: f.name, media_type: "text/plain", size: f.size, data: await readAs(f, "text") };
    }
  } catch {
    return tr("{} could not be read.", f.name);
  }
  return tr("{} cannot be attached. Use an image, a PDF or a text file.", f.name);
}

export const sizeText = (n: number) => n >= 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`;
export const kindOf = (a: Attachment) => a.media_type.startsWith("image/") ? "image" : a.media_type === "application/pdf" ? "pdf" : "text";

/* ------------------------------------------------------------------ dictation: the browser's own speech recognition (Chrome, Edge, Safari) */
type Rec = { lang: string; continuous: boolean; interimResults: boolean; start(): void; stop(): void; abort(): void;
  onresult: ((e: { resultIndex: number; results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null;
  onerror: ((e: { error: string }) => void) | null; onend: (() => void) | null };
type RecCtor = new () => Rec;
const Recognition = (): RecCtor | null => {
  const w = window as unknown as { SpeechRecognition?: RecCtor; webkitSpeechRecognition?: RecCtor };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
};

/** Speak a question into the box: `base` is what was typed before, and what is said is added after it as it is recognised. */
export function useDictation(onText: (text: string) => void) {
  const [listening, setListening] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const rec = useRef<Rec | null>(null);
  const supported = typeof window !== "undefined" && !!Recognition();

  const stop = useCallback(() => { rec.current?.stop(); }, []);
  const start = useCallback((base: string) => {
    const Ctor = Recognition();
    if (!Ctor) { setError(tr("Voice input works in Chrome, Edge and Safari. This browser does not offer it.")); return; }
    setError(null);
    const r = new Ctor();
    r.lang = getLanguage() === "pl" ? "pl-PL" : "en-GB";
    r.continuous = true;
    r.interimResults = true;
    const lead = base.trim() ? base.replace(/\s*$/, " ") : "";
    let done = "";
    r.onresult = (e) => {
      let interim = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const t = e.results[i][0].transcript;
        if (e.results[i].isFinal) done += t; else interim += t;
      }
      const said = (done + interim).replace(/\s+/g, " ").trimStart();
      onText(lead + (said ? said.charAt(0).toUpperCase() + said.slice(1) : ""));
    };
    r.onerror = (e) => {
      if (e.error === "not-allowed" || e.error === "service-not-allowed") setError(tr("Allow the microphone for this site to speak your question."));
      else if (e.error === "audio-capture") setError(tr("No microphone was found."));
      else if (e.error !== "no-speech" && e.error !== "aborted") setError(tr("Voice input stopped. Try again."));
    };
    r.onend = () => { setListening(false); rec.current = null; };
    rec.current = r;
    try { r.start(); setListening(true); } catch { setListening(false); }
  }, [onText]);
  useEffect(() => () => rec.current?.abort(), []);
  return { supported, listening, error, start, stop, clearError: () => setError(null) };
}

/* ------------------------------------------------------------------ voice through ElevenLabs: the words appear as they are said, and the language
   is detected, not chosen. The microphone is streamed straight to the speech service with a single-use token the server hands out
   (the key never reaches the page). The same recording is also kept in memory: if the live connection fails, it is sent as a whole
   to the server instead (ri/assistant/voice.py), so a bad connection still ends in text. */
const MAX_SECONDS = 120;
const RATE = 16000;
const pickType = () => {
  const R = typeof MediaRecorder !== "undefined" ? MediaRecorder : null;
  return R ? ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"].find((t) => R.isTypeSupported(t)) ?? "" : "";
};
const pcmB64 = (a: Int16Array) => { let s = ""; const u = new Uint8Array(a.buffer); for (let i = 0; i < u.length; i += 0x8000) s += String.fromCharCode(...u.subarray(i, i + 0x8000)); return btoa(s); };
/** The microphone's samples (the sound card's own rate) as 16 kHz 16-bit speech, which is what the speech service takes. */
function toPcm16(input: Float32Array, from: number): Int16Array {
  const ratio = from / RATE, n = Math.floor(input.length / ratio), out = new Int16Array(n);
  for (let i = 0; i < n; i++) {
    const a = Math.floor(i * ratio), b = Math.min(input.length, Math.floor((i + 1) * ratio));
    let sum = 0; for (let j = a; j < b; j++) sum += input[j];
    const v = Math.max(-1, Math.min(1, b > a ? sum / (b - a) : 0));
    out[i] = v < 0 ? v * 0x8000 : v * 0x7fff;
  }
  return out;
}

type LiveParams = Record<string, string | string[]>;
type Tok = { token: string; params: LiveParams; fallback?: LiveParams };
export type VoiceApi = { token(): Promise<Tok>; transcribe(audio: Blob): Promise<string>; usage(seconds: number, extra: { firstMs?: number; model?: string; retried?: boolean }): void };
type Live = { ws: WebSocket | null; open: boolean; started: boolean; failed: boolean; queue: string[]; committed: string[]; partial: string; waiter: (() => void) | null;
  firstMs: number | null; model: string; retried: boolean };
const TOKEN_FRESH_MS = 9 * 60 * 1000;                     // a token lives 15 minutes; use it for at most 9 so it is never found expired

export function useRecorder(onText: (text: string) => void, api: VoiceApi) {
  const [state, setState] = useState<"idle" | "recording" | "transcribing">("idle");
  const [seconds, setSeconds] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const run = useRef<{ r: MediaRecorder; stream: MediaStream; ctx: AudioContext; timer: number; cancelled: boolean; live: Live; started: number; stopAnim: () => void } | null>(null);
  const warm = useRef<{ p: Promise<Tok>; at: number } | null>(null);
  const supported = typeof window !== "undefined" && typeof MediaRecorder !== "undefined" && !!navigator.mediaDevices?.getUserMedia;

  /* the token is fetched before anyone presses the microphone, so the connection opens the moment they do (it took a round trip to our server
     and one from there to the speech service before, while the first words were already being said) */
  const prefetch = useCallback(() => {
    const w = warm.current;
    if (w && Date.now() - w.at < TOKEN_FRESH_MS) return;
    const p = api.token();
    p.catch(() => { if (warm.current?.p === p) warm.current = null; });
    warm.current = { p, at: Date.now() };
  }, [api]);
  const takeToken = useCallback((): Promise<Tok> => {
    const w = warm.current;
    warm.current = null;
    return w && Date.now() - w.at < TOKEN_FRESH_MS ? w.p.catch(() => api.token()) : api.token();      // a single-use token is gone once used
  }, [api]);

  const release = () => {
    const c = run.current; if (!c) return;
    window.clearInterval(c.timer); c.stopAnim(); c.stream.getTracks().forEach((t) => t.stop()); void c.ctx.close().catch(() => undefined);
    try { c.live.ws?.close(); } catch { /* already closed */ }
    run.current = null;
  };
  const cancel = useCallback(() => { const c = run.current; if (!c) return; c.cancelled = true; if (c.r.state !== "inactive") c.r.stop(); }, []);
  const stop = useCallback(() => { const c = run.current; if (c && c.r.state !== "inactive") c.r.stop(); }, []);

  const start = useCallback(async (base: string) => {
    if (!supported) { setError(tr("This browser cannot record audio.")); return; }
    setError(null);
    const t0 = Date.now();
    const live: Live = { ws: null, open: false, started: false, failed: false, queue: [], committed: [], partial: "", waiter: null, firstMs: null, model: "", retried: false };
    let stopped = false;
    const tokenP = takeToken();                                          // asked for while the browser still shows its microphone prompt
    tokenP.catch(() => undefined);
    let stream: MediaStream;
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } }); }
    catch (e) {
      setError((e as { name?: string }).name === "NotFoundError" ? tr("No microphone was found.") : tr("Allow the microphone for this site to speak your question."));
      return;
    }
    const lead = base.trim() ? base.replace(/\s*$/, " ") : "";
    /* the words are typed into the box a few letters a frame, like an answer being written, instead of jumping in with each update. The pace
       follows the backlog (a long update catches up within about a quarter of a second, so it never lags behind the voice); words the model
       revises lose their old ending at once and the new one is typed; with "reduce motion" the text just appears */
    const reduce = typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
    const anim = { target: "", shown: "", raf: 0, last: 0, waiters: [] as (() => void)[] };
    const settle = () => { anim.waiters.splice(0).forEach((f) => f()); };
    const tick = (now: number) => {
      anim.raf = 0;
      const dt = Math.min(64, now - (anim.last || now)); anim.last = now;
      const a = anim.shown, b = anim.target;
      let i = 0; while (i < a.length && i < b.length && a[i] === b[i]) i++;
      let cur = a.length > i ? a.slice(0, i) : a;
      const backlog = b.length - cur.length;
      if (backlog > 0) cur = b.slice(0, cur.length + Math.max(1, Math.round((dt / 1000) * Math.max(60, backlog / 0.22))));
      if (cur !== a) { anim.shown = cur; onText(cur); }
      if (cur.length < b.length) anim.raf = requestAnimationFrame(tick); else { anim.last = 0; settle(); }
    };
    const setTarget = (text: string) => {
      anim.target = text;
      if (reduce) { anim.shown = text; onText(text); settle(); return; }
      if (!anim.raf) anim.raf = requestAnimationFrame(tick);
    };
    const drain = () => new Promise<void>((ok) => { if (anim.shown === anim.target) { ok(); return; } anim.waiters.push(ok); window.setTimeout(ok, 900); });
    const render = () => {
      const said = [...live.committed, live.partial].filter(Boolean).join(" ").replace(/\s+/g, " ").trim();
      setTarget(lead + (said ? said.charAt(0).toUpperCase() + said.slice(1) : ""));
    };
    const shown = render;

    /* the recording kept for the fallback */
    const type = pickType();
    const r = new MediaRecorder(stream, type ? { mimeType: type } : undefined);
    const chunks: Blob[] = [];
    const started = Date.now();
    r.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };

    /* the live stream: the microphone as 16 kHz speech, buffered until the connection is open */
    const ctx = new AudioContext({ latencyHint: "interactive" });
    const src = ctx.createMediaStreamSource(stream);
    const proc = ctx.createScriptProcessor(2048, 1, 1);
    const mute = ctx.createGain(); mute.gain.value = 0;
    const send = (audio: string, commit = false) => live.ws?.send(JSON.stringify({ message_type: "input_audio_chunk", audio_base_64: audio, commit, sample_rate: RATE }));
    proc.onaudioprocess = (e) => {
      const pcm = pcmB64(toPcm16(e.inputBuffer.getChannelData(0), ctx.sampleRate));
      if (live.open) send(pcm); else if (!live.failed && live.queue.length < 400) live.queue.push(pcm);
    };
    src.connect(proc); proc.connect(mute); mute.connect(ctx.destination);

    const query = (params: LiveParams, token: string) => {
      const q = new URLSearchParams({ token });
      for (const [k, v] of Object.entries(params)) (Array.isArray(v) ? v : [v]).forEach((x) => q.append(k, x));
      return q;
    };
    /* open the connection; if it is refused before it starts (a model or setting the service does not take), once more with plain settings */
    const connect = (t: Tok, retry: boolean) => {
      const params = retry ? (t.fallback ?? t.params) : t.params;
      live.model = String(params.model_id ?? "");
      const ws = new WebSocket(`wss://api.elevenlabs.io/v1/speech-to-text/realtime?${query(params, t.token)}`);
      live.ws = ws;
      const lost = () => {
        live.open = false;
        if (!live.started && !retry && !stopped && t.fallback) {          // never got going: new token, plain settings
          live.retried = true;
          void api.token().then((n) => { if (!stopped) connect(n, true); }).catch(() => { live.failed = true; live.waiter?.(); });
        } else { if (!live.started) live.failed = true; live.waiter?.(); }
      };
      ws.onopen = () => { live.open = true; live.queue.splice(0).forEach((p) => send(p)); };
      ws.onmessage = (m) => {
        let d: { message_type?: string; text?: string };
        try { d = JSON.parse(String(m.data)); } catch { return; }
        const kind = d.message_type ?? "";
        if (kind === "session_started") live.started = true;
        else if (kind === "partial_transcript" || kind === "committed_transcript") {
          live.started = true;
          if (kind === "partial_transcript") live.partial = d.text ?? "";
          else { if (d.text?.trim()) live.committed.push(d.text.trim()); live.partial = ""; live.waiter?.(); }
          if (live.firstMs === null && (d.text ?? "").trim()) live.firstMs = Date.now() - t0;
          shown();
        } else if (/error|quota|throttled|exceeded|invalid|unaccepted/.test(kind)) { ws.close(); }
      };
      ws.onerror = () => { /* onclose follows */ };
      ws.onclose = lost;
    };
    void tokenP.then((t) => { if (!stopped && run.current && !run.current.cancelled) connect(t, false); }).catch(() => { live.failed = true; });

    r.onstop = async () => {
      stopped = true;
      const c = run.current;
      if (c?.cancelled || !c) { release(); setState("idle"); return; }
      const length = (Date.now() - started) / 1000;
      if (length < 0.6) { release(); setState("idle"); setError(tr("Hold the microphone a little longer, then press stop.")); return; }
      setState("transcribing");
      try {
        if (live.open) {                                         // ask for what is still being said, and wait for it (a couple of seconds at most)
          const done = new Promise<void>((ok) => { live.waiter = ok; window.setTimeout(ok, 2500); });
          send(pcmB64(new Int16Array(RATE / 4)), true);          // a quarter second of silence with "commit"
          await done;
        }
        const heard = [...live.committed, live.partial].filter(Boolean).join(" ").trim();
        if (heard) {
          live.partial = ""; if (!live.committed.length) live.committed.push(heard);
          render(); await drain();
          api.usage(length, { firstMs: live.firstMs ?? undefined, model: live.model, retried: live.retried });
        } else {                                                  // the live connection gave nothing: send the whole recording instead
          const text = (await api.transcribe(new Blob(chunks, { type: (r.mimeType || type || "audio/webm").split(";")[0] }))).trim();
          if (text) { setTarget(lead + text); await drain(); } else setError(tr("No speech was heard. Try again a little closer to the microphone."));
        }
      } catch (e) {
        setError(e instanceof Error && e.message ? e.message : tr("Your recording could not be turned into text. Try again, or type the question."));
      } finally { release(); setState("idle"); }
    };
    const timer = window.setInterval(() => {
      const sec = Math.floor((Date.now() - started) / 1000);
      setSeconds(sec);
      if (sec >= MAX_SECONDS) r.stop();
    }, 250);
    run.current = { r, stream, ctx, timer, cancelled: false, live, started, stopAnim: () => { if (anim.raf) cancelAnimationFrame(anim.raf); anim.raf = 0; } };
    setSeconds(0);
    r.start(1000);
    setState("recording");
  }, [onText, api, supported, takeToken]);
  useEffect(() => () => { if (run.current) { run.current.cancelled = true; if (run.current.r.state !== "inactive") run.current.r.stop(); } release(); }, []);
  return { supported, state, seconds, error, start, stop, cancel, prefetch, clearError: () => setError(null) };
}
