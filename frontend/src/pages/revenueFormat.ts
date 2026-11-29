import { decimal, number } from "../locale";

/* Number formats shared by the Revenue pages (Forecast and its views, Client book), written the way the current language writes
   numbers: "1,20M" and "3,4" in Polish, "1.20M" and "3.4" in English. */

/** Money in short form: 1.20M, 378k, 940. */
export const money = (v: number | null | undefined) => {
  if (v == null || !isFinite(v)) return "–";
  const a = Math.abs(v);
  return a >= 1e6 ? `${decimal(v / 1e6, 2)}M` : a >= 1e3 ? `${number(Math.round(v / 1e3))}k` : number(Math.round(v));
};

/** A percentage given as 0–100. */
export const pct100 = (v: number | null | undefined, digits = 0) => (v == null || !isFinite(v) ? "–" : `${digits ? decimal(v, digits) : number(Math.round(v))}%`);

/** A share given as 0–1, shown as a whole percentage. */
export const share = (v: number | null | undefined) => (v == null || !isFinite(v) ? "–" : `${number(Math.round(v * 100))}%`);

/** A count that can have a fraction (expected wins, people at a client): one decimal when it has one, none when whole. */
export const amount = (v: number | null | undefined, digits = 1) => {
  if (v == null || !isFinite(v)) return "–";
  const r = Math.round(v * 10 ** digits) / 10 ** digits;
  return Number.isInteger(r) ? number(r) : decimal(r, digits);
};

/** Always one decimal (3,4 · 7,0): for rates and averages that read as measurements. */
export const one = (v: number | null | undefined) => (v == null || !isFinite(v) ? "–" : decimal(v, 1));
