import { useSyncExternalStore } from "react";

export type Language = "en" | "pl";

const storageKey = "ri_language";
let messages: Record<string, string> = {};
let loaded: Promise<void> | null = null;

/** The Polish strings are a separate file (most of the app's text): fetched in parallel and cached between releases. */
export function loadMessages(): Promise<void> {
  if (language !== "pl") return Promise.resolve();
  loaded ??= import("./locales/pl.json").then((m) => { messages = m.default as Record<string, string>; applyDocumentLanguage(); subscribers.forEach((listener) => listener()); });
  return loaded;
}
const subscribers = new Set<() => void>();

function initialLanguage(): Language {
  try {
    const stored = localStorage.getItem(storageKey);
    if (stored === "en" || stored === "pl") return stored;
  } catch { /* storage can be disabled */ }
  return navigator.language.toLowerCase().startsWith("pl") ? "pl" : "en";
}

let language = initialLanguage();

function applyDocumentLanguage() {
  document.documentElement.lang = language;
  document.title = "The Codest Revenue Intelligence";      // the product's name, the same in every language
}

export function getLanguage() {
  return language;
}

function subscribe(listener: () => void) {
  subscribers.add(listener);
  return () => { subscribers.delete(listener); };
}

export function useLanguage() {
  return useSyncExternalStore(subscribe, getLanguage);
}

export function tr(message: string, ...values: unknown[]): string {
  const translated = language === "pl" && Object.prototype.hasOwnProperty.call(messages, message) ? messages[message] : message;
  if (!values.length) return translated;
  let index = 0;
  return translated.replace(/\{(\d*)\}/g, (_, position: string) => {
    const value = values[position ? Number(position) : index++];
    return value == null ? "" : String(value);
  });
}

export function number(value: number) {
  return value.toLocaleString(language === "pl" ? "pl-PL" : "en-GB");
}

const pluralRules = { en: new Intl.PluralRules("en"), pl: new Intl.PluralRules("pl") };

/** The noun alone in the right plural form for a count (for layouts that show the number and the word apart). */
export function plural(value: number, english: [string, string], polish: [string, string, string]) {
  if (!Number.isInteger(value)) return language === "pl" ? polish[1] : english[1];   // fractions: "2,5 osoby", "2.5 people"
  const form = pluralRules[language].select(value);
  return language === "pl" ? polish[form === "one" ? 0 : form === "few" ? 1 : 2] : english[form === "one" ? 0 : 1];
}

export function counted(value: number, english: [string, string], polish: [string, string, string]) {
  return `${number(value)} ${plural(value, english, polish)}`;
}

/** A number with a fixed count of decimals, written the way the current language writes it ("3,4" in Polish). */
export function decimal(value: number, digits = 1) {
  return value.toLocaleString(language === "pl" ? "pl-PL" : "en-GB", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export function LanguageSwitcher() {
  const current = useLanguage();
  function choose(next: Language) {
    if (current === next) return;
    language = next;
    try { localStorage.setItem(storageKey, next); } catch { /* still works for this visit */ }
    void loadMessages().then(() => {
      applyDocumentLanguage();
      subscribers.forEach((listener) => listener());
    });
  }

  return (
    <div className="language-switch" role="group" aria-label={tr("Language")}>
      <button type="button" aria-pressed={current === "pl"} lang="pl" onClick={() => choose("pl")}>Polski</button>
      <button type="button" aria-pressed={current === "en"} lang="en" onClick={() => choose("en")}>English</button>
    </div>
  );
}

applyDocumentLanguage();
