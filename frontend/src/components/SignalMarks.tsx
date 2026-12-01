import { tr } from "../locale";
import { FAMILIES, FAMILY, SHORT, familyName, familyOf } from "./Signals";
import "../styles/signals.css";
import "../styles/signal-marks.css";

/* The small marks every signal screen shares, outside the Buying signals tab (which keeps its own copies): the verdict (core, to test,
   cut), the evidence grade, the family swatch and the fingerprint of families a company shows. Same words and colours as that tab. */

export type Verdict = "core" | "test" | "cut";
export const VERDICT_LABEL: Record<Verdict, string> = { core: "Core", test: "To test", cut: "Cut" };
export const VERDICT_MEANS: Record<Verdict, string> = {
  core: "Good evidence that this kind of signal leads to buying, or it is the purchase itself. Counts towards the ranking.",
  test: "Plausible, but not yet proven. Shown, and measured against meetings before it counts.",
  cut: "Weak evidence or an unreliable source.",
};
export const EVIDENCE_LABEL: Record<string, string> = { A: "Measured in a study", B: "Practitioner guidance", C: "Reasoning only", D: "The purchase itself" };

/** The families in the order the directory shows them: the six of the Buying signals tab, then regulation. */
export const DIRECTORY_FAMILIES = [...FAMILIES, "REG"] as const;
export const famName = (f: string, short = false) => (FAMILY[f] ? familyName(f, short) : f === "REG" ? tr("Deadlines") : f === "NEG" ? tr("Reasons to stop or wait") : f);

/** Core, to test or cut, with what that means on hover and for screen readers. */
export function VerdictMark({ v, note }: { v?: Verdict | null; note?: string | null }) {
  if (!v) return null;
  const means = tr(VERDICT_MEANS[v]);
  return <span className={`sgm-verdict is-${v}`} title={note ? `${means} ${note}` : means}>{tr(VERDICT_LABEL[v])}<span className="sgm-vh">. {means}</span></span>;
}

/** The evidence grade as a letter in a square, with its meaning on hover and for screen readers. */
export function GradeMark({ g }: { g?: string | null }) {
  if (!g) return null;
  const label = tr(EVIDENCE_LABEL[g] ?? g);
  return <span className={`sgm-grade g-${g.toLowerCase()}`} title={label}><span aria-hidden="true">{g}</span><span className="sgm-vh">{tr("Evidence grade {}: {}", g, label)}</span></span>;
}

export const Swatch = ({ ruleId, family }: { ruleId?: string; family?: string }) => <i className={`bs-fam bs-fam-${(family ?? familyOf(ruleId)).toLowerCase()}`} aria-hidden="true" />;

/** Which families of signal a company shows, one square each, with how many signals sit in it. */
export function Fingerprint({ counts }: { counts?: Record<string, number> | null }) {
  if (!counts) return null;
  const said = FAMILIES.filter((f) => counts[f]).map((f) => `${familyName(f, true)} ${counts[f]}`).join(", ");
  return <span className="sgm-fp" role="img" aria-label={tr("Kinds of signal: {}", said)} title={said}>
    {FAMILIES.map((f) => <i key={f} className={counts[f] ? `bs-fam-${f.toLowerCase()}` : "is-none"}>{counts[f] ? counts[f] : ""}</i>)}
  </span>;
}

/** A plain short name: the curated one when there is one, else the rule's own words up to the first bracket, colon or comma. */
export function shortName(ruleId: string, text?: string | null): string {
  if (SHORT[ruleId]) return tr(SHORT[ruleId]);
  const t = (text ?? ruleId).split(/\s*[(:;,.]\s/)[0].replace(/\s*[(:;,]$/, "").trim();
  return t.length > 60 ? `${t.slice(0, 58)}…` : t;
}

const STOP = new Set(["a", "an", "the", "of", "in", "on", "for", "or", "and", "to", "with", "our", "their", "is", "by", "at", "new"]);
/** Two-letter symbols, one per signal, unique within the list: first letter of the first word, then of the last word that says something. */
export function symbols(items: { rule_id: string; name: string }[]): Record<string, string> {
  const used = new Set<string>();
  const out: Record<string, string> = {};
  for (const it of items) {
    const words = it.name.replace(/[^A-Za-zÀ-ž0-9 ]+/g, " ").split(/\s+/).filter(Boolean);
    const sig = words.filter((w) => !STOP.has(w.toLowerCase()));
    const first = (sig[0] ?? words[0] ?? it.rule_id)[0].toUpperCase();
    const tries = [sig[sig.length - 1]?.[0], sig[1]?.[0], ...(sig[0] ?? "").slice(1), ...it.rule_id.slice(-2)].filter(Boolean).map((c) => first + String(c).toLowerCase());
    const pick = tries.find((s) => !used.has(s)) ?? it.rule_id.slice(0, 1) + it.rule_id.slice(-1);
    used.add(pick);
    out[it.rule_id] = pick;
  }
  return out;
}
