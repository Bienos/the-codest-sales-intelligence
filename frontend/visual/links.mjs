// Link guard for the competitor views: every old address still lands where it moved to, every link the app writes to a
// competitor view names a view, mode and tab that exist, and every deep link opens the view it names (not the fallback).
//
// Part 1 reads the source only. Part 2 opens each address in a browser as a signed-in admin and checks where it ends up.
// Usage: BASE=http://localhost:8765 TOKEN=<dev token> node visual/links.mjs      (STATIC_ONLY=1 skips part 2)
import { chromium } from "playwright";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";

const SRC = new URL("../src/", import.meta.url).pathname;
const page_ = readFileSync(join(SRC, "pages/Competitors.tsx"), "utf8");
const failures = [];

// What the page itself accepts, read from its source so this guard cannot drift from it
const block = (re) => { const m = page_.match(re); if (!m) throw new Error(`could not find ${re} in Competitors.tsx`); return m[1]; };
const MOVED = Object.fromEntries([...block(/const MOVED[^=]*=\s*\{([\s\S]*?)\n\};/).matchAll(/"?([a-z-]+)"?:\s*"([^"]+)"/g)].map((m) => [m[1], m[2]]));
const VIEWS = JSON.parse(block(/if \(!(\[[^\]]+\])\.includes\(view\)\)/));
const MAP_MODES = [...block(/const MAP_MODES[^=]*=\s*(\[[\s\S]*?\]);/).matchAll(/\["([a-z]+)",/g)].map((m) => m[1]);
const RIVAL_TABS = [...block(/const TABS: \[RivalTab, string\]\[\] = (\[[\s\S]*?\]);/).matchAll(/\["([a-z]+)",/g)].map((m) => m[1]);
const LIST_TABS = block(/params\.get\("tab"\) as ([^)]+)\)/).match(/"([a-z]+)"/g).map((s) => s.slice(1, -1));
if (Object.keys(MOVED).length < 10 || VIEWS.length < 6 || MAP_MODES.length < 6 || RIVAL_TABS.length < 5) failures.push("could not read the routes from Competitors.tsx");

// ---- Part 1: every competitor link written in the app names a real view, mode and tab
const files = (dir) => readdirSync(dir).flatMap((f) => { const p = join(dir, f); return statSync(p).isDirectory() ? files(p) : /\.tsx?$/.test(f) ? [p] : []; });
// per view: the query parameters it reads, each with its allowed values (null: any value, e.g. the firms picked for a comparison)
const QUERY = { map: { mode: MAP_MODES, firms: null }, rival: { tab: RIVAL_TABS }, rivals: { tab: LIST_TABS }, deals: { mode: ["record"] }, changed: { period: null } };
let links = 0;
for (const f of files(SRC)) {
  const text = readFileSync(f, "utf8"), name = f.slice(SRC.length);
  for (const m of text.matchAll(/["`]\/competitors\/([a-z-]+)(?:\/[^"`?#]*)?(\?[^"`#]*)?/g)) {
    links++;
    const [all, view, query] = m, link = all.slice(1);
    if (!VIEWS.includes(view)) { failures.push(`${name}: links to /competitors/${view}, which is not a view${MOVED[view] ? " (it moved to " + MOVED[view] + ")" : ""}`); continue; }
    for (const [k, v] of new URLSearchParams(query || "")) {
      if (v.includes("${")) continue;      // a value worked out at run time
      const reads = QUERY[view] || {};
      if (!(k in reads)) { failures.push(`${name}: ${link}: the view reads no "${k}"`); continue; }
      if (reads[k] && !reads[k].includes(v)) failures.push(`${name}: ${link}: "${v}" is not one of ${reads[k].join(", ")}`);
    }
  }
}
// Links that only name a query (`?tab=clients`) are relative to the rival page, the one place that writes them
for (const m of page_.matchAll(/to: `\/competitors\/rival\/\$\{key\}\?tab=([a-z]+)`/g)) if (!RIVAL_TABS.includes(m[1])) failures.push(`Competitors.tsx: rival tab "${m[1]}" does not exist`);
console.log(`static: ${links} competitor links read; ${Object.keys(MOVED).length} moved addresses, ${VIEWS.length} views, ${MAP_MODES.length} map modes, ${RIVAL_TABS.length} rival tabs`);

// ---- Part 2: in a browser, each address lands where it should and shows what it names
const strip = (u) => { const x = new URL(u); return x.pathname + x.search + x.hash; };
if (!process.env.STATIC_ONLY) {
  const BASE = process.env.BASE ?? "http://localhost:8765", TOKEN = process.env.TOKEN;
  if (!TOKEN) { console.error("TOKEN is required (a dev token for an admin user), or set STATIC_ONLY=1"); process.exit(2); }
  const RIVAL = process.env.RIVAL ?? "stx-next";
  const REDIRECTS = [
    ...Object.entries(MOVED).map(([k, to]) => [`/competitors/${k}`, to]),
    ["/competitors", "/competitors/rivals"], ["/competitors/no-such-view", "/competitors/rivals"],
    [`/competitors/profile/${RIVAL}`, `/competitors/rival/${RIVAL}?tab=facts`], ["/competitors/profile", "/competitors/rivals?tab=all"],
    ["/competitors/deal", "/competitors/deals"], ["/competitors/deal/123", "/competitors/deals/123"],
  ];
  // deep links: [address, a selector that is only there when the named mode or tab is the one open]
  const DEEP = [
    ...MAP_MODES.map((m) => [`/competitors/map?mode=${m}`, `.mm-modes button[aria-pressed=true]`, MAP_MODES.indexOf(m)]),
    ...RIVAL_TABS.map((t, i) => [`/competitors/rival/${RIVAL}?tab=${t}`, `a[aria-current=page][href$="?tab=${t}"]`, i]),
    ["/competitors/deals?mode=record", `button[aria-pressed=true]`, null],
    [`/competitors/map?mode=compare&firms=${RIVAL}`, `.ct-picker button[aria-pressed=true]`, null],      // a shared comparison opens with its firm picked
  ];
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(BASE + "/"); await page.waitForTimeout(1500);
  await page.locator(".lp-hero input").fill(TOKEN); await page.locator(".lp-hero button[type=submit]").click(); await page.waitForTimeout(2500);
  for (const [from, to] of REDIRECTS) {
    await page.goto(BASE + from); await page.waitForTimeout(900);
    const got = strip(page.url());
    if (got !== to) failures.push(`${from}: landed on ${got}, expected ${to}`);
    else if (to.startsWith("/admin/") && !(await page.locator(".main h1, .main h2").count())) failures.push(`${from}: ${to} shows no heading`);
    else if (to.includes("#")) {        // an anchor: the section it names must be on the page the address opens
      const id = to.split("#")[1];
      await page.waitForFunction((i) => document.getElementById(i), id, { timeout: 8000 }).catch(() => {});
      if (!(await page.evaluate((i) => !!document.getElementById(i), id))) failures.push(`${from}: ${to} has no section #${id}`);
    }
  }
  for (const [path, sel, i] of DEEP) {
    await page.goto(BASE + path); await page.waitForTimeout(1500);
    const got = strip(page.url());
    if (got !== path) { failures.push(`${path}: moved to ${got}`); continue; }
    await page.locator(sel).first().waitFor({ timeout: 8000 }).catch(() => {});
    if (!(await page.locator(sel).count())) { failures.push(`${path}: the ${path.includes("rival/") ? "tab" : "mode"} it names is not the one open`); continue; }
    if (i != null && path.includes("mode=")) {
      const on = await page.locator(".mm-modes button").evaluateAll((bs) => bs.findIndex((b) => b.getAttribute("aria-pressed") === "true"));
      if (on !== i) failures.push(`${path}: mode ${on + 1} is open, expected mode ${i + 1}`);
    }
  }
  for (const e of errors) failures.push(`page error: ${e}`);
  await browser.close();
  console.log(`browser: ${REDIRECTS.length} old addresses and ${DEEP.length} deep links opened`);
}

if (failures.length) { console.error(`\n${failures.length} link problem(s):\n- ` + failures.join("\n- ")); process.exit(1); }
console.log("links OK");
