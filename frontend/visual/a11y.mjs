// Accessibility check for the competitor views: every screen, on a desktop and on an iPhone, signed in as an admin, run through axe-core
// (WCAG 2.0 and 2.1, levels A and AA) and failing on any violation not listed in ALLOWED with its reason.
// axe finds what can be found automatically (names, roles, contrast, nesting, scrolling regions); keyboard order and screen-reader wording
// still need a person.
//
// Usage: BASE=http://localhost:8765 TOKEN=<dev token> node visual/a11y.mjs
import { chromium, devices } from "playwright";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

const BASE = process.env.BASE ?? "http://localhost:8765", TOKEN = process.env.TOKEN;
if (!TOKEN) { console.error("TOKEN is required (a dev token for an admin user)"); process.exit(2); }
const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");
const RIVAL = process.env.RIVAL ?? "stx-next";
const ROUTES = ["/competitors/rivals", "/competitors/rivals?tab=all", "/competitors/changed", "/competitors/clients", "/competitors/deals", "/competitors/deals?mode=record",
  ...["positions", "compare", "pressure", "segments", "journeys", "stand"].map((m) => `/competitors/map?mode=${m}`),
  ...["card", "facts", "moves", "clients", "record"].map((t) => `/competitors/rival/${RIVAL}?tab=${t}`),
  "/admin/competitor-filings", "/admin/competitor-companies", "/admin/competitor-sources", "/admin/competitor-checks", "/admin/competitor-candidates",
  "/admin/competitor-method", "/admin/competitor-moves", `/competitors/map?mode=compare&firms=${RIVAL}`];
// screens checked with something opened first: path -> the button to press (the evidence drawer, a modal dialog)
const OPEN = { [`/competitors/map?mode=compare&firms=${RIVAL}`]: ".ct-ev" };
// rule id -> [a CSS selector the finding must match, why it is not a defect]
const ALLOWED = {
  "color-contrast": [".sos-os", "the Sales OS wordmark: a logotype, which WCAG 1.4.3 exempts from contrast"],
  "label-content-name-mismatch": [".pr-b", "pressure bubbles: the label starts with the firm's name; axe joins the hidden count and name into one string"],
};
const VIEWS = { desktop: { viewport: { width: 1440, height: 900 } }, phone: { ...devices["iPhone 13"] } };

const failures = [];
const browser = await chromium.launch();
for (const [view, opts] of Object.entries(VIEWS)) {
  const page = await browser.newPage({ ...opts, bypassCSP: true });      // the app's CSP forbids the injected script; this browser only
  await page.goto(BASE + "/"); await page.waitForTimeout(1500);
  await page.locator(".lp-hero input").fill(TOKEN); await page.locator(".lp-hero button[type=submit]").click(); await page.waitForTimeout(2500);
  for (const path of ROUTES) {
    await page.goto(BASE + path); await page.waitForTimeout(2200);
    if (!(await page.locator(".main").count())) { failures.push(`${view} ${path}: the page did not open (signed out?)`); continue; }
    if (OPEN[path]) {
      await page.locator(OPEN[path]).first().click(); await page.waitForTimeout(1200);
      if (!(await page.locator("dialog[open]").count())) { failures.push(`${view} ${path}: pressing ${OPEN[path]} opened no dialog`); continue; }
    }
    await page.addScriptTag({ content: AXE });
    const found = await page.evaluate(async () => (await window.axe.run(document.querySelector(".main"), { runOnly: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] }))
      .violations.map((v) => ({ id: v.id, help: v.help, nodes: v.nodes.map((n) => ({ target: n.target.join(" "), html: n.html.slice(0, 120) })) })));
    for (const v of found) for (const n of v.nodes) {
      const ok = !!ALLOWED[v.id] && await page.evaluate(([t, s]) => !!document.querySelector(t)?.closest(s), [n.target, ALLOWED[v.id][0]]);
      if (!ok) failures.push(`${view} ${path}: ${v.id} (${v.help}) at ${n.target}\n    ${n.html}`);
    }
  }
  await page.close();
}
await browser.close();
if (failures.length) { console.error(`${failures.length} accessibility problem(s):\n- ` + failures.join("\n- ")); process.exit(1); }
console.log(`a11y OK: ${ROUTES.length} competitor screens on a desktop and an iPhone (allowed: ${Object.entries(ALLOWED).map(([k, [s]]) => `${k} on ${s}`).join("; ")})`);
