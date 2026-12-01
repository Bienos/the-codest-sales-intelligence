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

export type SpeechLang = "pl" | "en";
const LANG_KEY = "ri_dictation_lang";
/** The language to listen in: the person's last choice, else Polish when the browser or the app is Polish. It is separate from the app's
 *  language because many people keep the app in English and still speak Polish. */
function firstLang(): SpeechLang {
  try { const v = localStorage.getItem(LANG_KEY); if (v === "pl" || v === "en") return v; } catch { /* storage unavailable */ }
  const nav = (navigator.languages ?? [navigator.language]).map((l) => l.toLowerCase());
  return getLanguage() === "pl" || nav.some((l) => l.startsWith("pl")) ? "pl" : "en";
}

/** Speak a question into the box: `base` is what was typed before, and what is said is added after it as it is recognised. */
export function useDictation(onText: (text: string) => void) {
  const [listening, setListening] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const rec = useRef<Rec | null>(null);
  const [lang, setLangState] = useState<SpeechLang>(firstLang);
  const setLang = useCallback((l: SpeechLang) => {
    setLangState(l);
    try { localStorage.setItem(LANG_KEY, l); } catch { /* storage unavailable */ }
    rec.current?.stop();                                                   // a running dictation ends; the next one listens in the new language
  }, []);
  const supported = typeof window !== "undefined" && !!Recognition();

  const stop = useCallback(() => { rec.current?.stop(); }, []);
  const start = useCallback((base: string) => {
    const Ctor = Recognition();
    if (!Ctor) { setError(tr("Voice input works in Chrome, Edge and Safari. This browser does not offer it.")); return; }
    setError(null);
    const r = new Ctor();
    r.lang = lang === "pl" ? "pl-PL" : "en-GB";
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
  }, [onText, lang]);
  useEffect(() => () => rec.current?.abort(), []);
  return { supported, listening, error, start, stop, lang, setLang, clearError: () => setError(null) };
}
