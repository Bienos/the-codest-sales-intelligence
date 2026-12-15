import { useEffect, useState, useSyncExternalStore } from "react";
import { Link } from "react-router-dom";
import { api, put } from "../api";
import { tr } from "../locale";
import "../styles/saved-signals.css";

/** The star on a buying signal: keeps it on the team's Saved signals list (backend: ri/saved_signals.py, GET/PUT/DELETE /api/saved-signals).
 *  The page sends only the signal's key, the same one "Was this useful?" uses; the server reads the signal itself. One list is shared by every
 *  star on the page: its keys are read once, then each save or removal updates them, so all stars agree without a request each. */
let keys: ReadonlySet<string> = new Set();
let loading = false;
let loadedAt = 0;
const listeners = new Set<() => void>();
const publish = (next: ReadonlySet<string>) => { keys = next; listeners.forEach((l) => l()); };
const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };

/** Read the keys (again when they are over a minute old, so a colleague's star shows up). */
function load() {
  if (loading || Date.now() - loadedAt < 60_000) return;
  loading = true;
  api<{ keys: string[] }>("/api/saved-signals/keys")
    .then((r) => { loadedAt = Date.now(); publish(new Set(r.keys)); })
    .catch(() => undefined)               // no stars shown rather than a page full of errors; the next star tries again
    .finally(() => { loading = false; });
}

/** The saved keys, shared by every caller. */
export function useSavedKeys(): ReadonlySet<string> {
  useEffect(load, []);
  return useSyncExternalStore(subscribe, () => keys);
}

/** Take a key off the shared list without asking the server (the Saved signals page has just removed it). */
export function forgetSaved(key: string) {
  if (!keys.has(key)) return;
  const next = new Set(keys); next.delete(key); publish(next);
}

const Star = ({ on }: { on: boolean }) => <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" focusable="false" fill={on ? "currentColor" : "none"} stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round">
  <path d="M12 3.2l2.7 5.6 6.1.8-4.5 4.2 1.1 6.1L12 17l-5.4 2.9 1.1-6.1-4.5-4.2 6.1-.8L12 3.2z" /></svg>;

export function SaveSignal({ itemKey }: { itemKey: string }) {
  const saved = useSavedKeys().has(itemKey);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const toggle = async () => {
    setBusy(true); setFailed(false);
    try {
      if (saved) { await api(`/api/saved-signals?key=${encodeURIComponent(itemKey)}`, { method: "DELETE" }); forgetSaved(itemKey); }
      else { await put("/api/saved-signals", { key: itemKey }); publish(new Set(keys).add(itemKey)); }
    } catch { setFailed(true); } finally { setBusy(false); }
  };
  return <div className="ssv">
    <button type="button" className={`ssv-btn${saved ? " is-on" : ""}`} aria-pressed={saved} disabled={busy} onClick={() => void toggle()}>
      <Star on={saved} />{saved ? tr("Saved") : tr("Save this signal")}</button>
    {saved && <Link className="ssv-link" to="/signals/saved">{tr("See saved signals")}</Link>}
    {failed && <span className="ssv-err" role="alert">{tr("Could not save. Try again.")}</span>}
  </div>;
}
