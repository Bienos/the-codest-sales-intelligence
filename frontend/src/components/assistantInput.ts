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

/* ------------------------------------------------------------------ voice through the server: record, then ElevenLabs Scribe turns it into
   text in whatever language was spoken (ri/assistant/voice.py). Used when the server has a speech key; otherwise the browser's recognition. */
const MAX_SECONDS = 120;
const pickType = () => {
  const R = typeof MediaRecorder !== "undefined" ? MediaRecorder : null;
  return R ? ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"].find((t) => R.isTypeSupported(t)) ?? "" : "";
};

export function useRecorder(onText: (text: string) => void, send: (audio: Blob) => Promise<string>) {
  const [state, setState] = useState<"idle" | "recording" | "transcribing">("idle");
  const [seconds, setSeconds] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const rec = useRef<{ r: MediaRecorder; stream: MediaStream; timer: number; cancelled: boolean } | null>(null);
  const supported = typeof window !== "undefined" && typeof MediaRecorder !== "undefined" && !!navigator.mediaDevices?.getUserMedia;

  const release = () => { const c = rec.current; if (!c) return; window.clearInterval(c.timer); c.stream.getTracks().forEach((t) => t.stop()); rec.current = null; };
  const stop = useCallback(() => { const c = rec.current; if (c && c.r.state !== "inactive") c.r.stop(); }, []);
  const cancel = useCallback(() => { const c = rec.current; if (!c) return; c.cancelled = true; if (c.r.state !== "inactive") c.r.stop(); }, []);
  const start = useCallback(async (base: string) => {
    if (!supported) { setError(tr("This browser cannot record audio.")); return; }
    setError(null);
    let stream: MediaStream;
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } }); }
    catch (e) {
      const name = (e as { name?: string }).name;
      setError(name === "NotFoundError" ? tr("No microphone was found.") : tr("Allow the microphone for this site to speak your question."));
      return;
    }
    const type = pickType();
    const r = new MediaRecorder(stream, type ? { mimeType: type } : undefined);
    const chunks: Blob[] = [];
    const started = Date.now();
    r.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
    r.onstop = async () => {
      const cancelled = rec.current?.cancelled;
      release();
      if (cancelled || !chunks.length) { setState("idle"); return; }
      if (Date.now() - started < 600) { setState("idle"); setError(tr("Hold the microphone a little longer, then press stop.")); return; }
      setState("transcribing");
      try {
        const text = (await send(new Blob(chunks, { type: (r.mimeType || type || "audio/webm").split(";")[0] }))).trim();
        if (text) onText(base.trim() ? `${base.replace(/\s*$/, " ")}${text}` : text);
        else setError(tr("No speech was heard. Try again a little closer to the microphone."));
      } catch (e) {
        setError(e instanceof Error && e.message ? e.message : tr("Your recording could not be turned into text. Try again, or type the question."));
      } finally { setState("idle"); }
    };
    const timer = window.setInterval(() => {
      const s = Math.floor((Date.now() - started) / 1000);
      setSeconds(s);
      if (s >= MAX_SECONDS) r.stop();
    }, 250);
    rec.current = { r, stream, timer, cancelled: false };
    setSeconds(0);
    r.start(1000);
    setState("recording");
  }, [onText, send, supported]);
  useEffect(() => () => { rec.current && (rec.current.cancelled = true); rec.current?.r.state !== "inactive" && rec.current?.r.stop(); release(); }, []);
  return { supported, state, seconds, error, start, stop, cancel, clearError: () => setError(null) };
}
