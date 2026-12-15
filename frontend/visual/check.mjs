// UI checks: open every screen as a signed-in admin, on a desktop and on an iPhone, and fail on the kinds of breakage we have shipped
// before: a page error or blocked resource, the page wider than the screen, a control whose text cannot be read against what is
// behind it or spills out of it, text squeezed into a strip a few letters wide, a long block with a fixed background (black on iPhone), and a sign-in block wider than its column (Google's button was cut). Screenshots of every screen land in visual/out/
// with an index.html, so a person can look through them too.
//
// Usage: BASE=http://localhost:8765 TOKEN=<dev token> node visual/check.mjs
import { chromium, devices } from "playwright";
import { mkdirSync, writeFileSync } from "node:fs";

const BASE = process.env.BASE ?? "http://localhost:8765";
const TOKEN = process.env.TOKEN;
if (!TOKEN) { console.error("TOKEN is required (a dev token for an admin user)"); process.exit(2); }
const OUT = new URL("./out/", import.meta.url).pathname;
mkdirSync(OUT, { recursive: true });

const ROUTES = ["/today", "/accounts", "/people", "/signals", "/signals/saved", "/feed", "/campaigns", "/campaigns/new", "/pilots", "/pilots/new", "/meetings", "/meetings/new", "/research", "/research/new", "/champions", "/offer-matrix", "/proof", "/growth", "/tenders", "/renewals", "/calendar",
  "/forecast", "/clients", "/competitors", "/competitors/changed", "/competitors/map", "/competitors/map?mode=segments", "/competitors/map?mode=journeys", "/competitors/rival/stx-next", "/market", "/market?view=decision&d=outcomes", "/geo/overview", "/geo/answers", "/geo/competitors", "/geo/sources", "/geo/actions", "/geo/review", "/geo/prompts", "/geo/runs", "/insights", "/icp-status", "/assistant", "/guide", "/library", "/connections", "/search?q=bank",
  "/admin", "/admin/review", "/admin/sources", "/admin/team",
  "/admin/competitor-filings", "/admin/competitor-companies", "/admin/competitor-sources", "/admin/competitor-checks", "/admin/competitor-candidates"];
const VIEWS = { desktop: { viewport: { width: 1440, height: 900 } }, phone: { ...devices["iPhone 13"] } };
const MIN_CONTRAST = 2.5;      // lenient on purpose: catches white-on-white and grey-on-grey, not fine colour choices

// runs in the page: every visible control whose text is too close in colour to the surface behind it
function unreadable(min) {
  const rgba = (c) => { const m = c.match(/[\d.]+/g); if (!m) return null; const [r, g, b, a = 1] = m.map(Number); return { r, g, b, a }; };
  const lum = ({ r, g, b }) => { const f = (v) => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }; return .2126 * f(r) + .7152 * f(g) + .0722 * f(b); };
  const surface = (el) => {          // the first solid colour behind the element; null when a gradient or image is in the way (cannot judge)
    for (let e = el; e; e = e.parentElement) {
      const cs = getComputedStyle(e);
      if (cs.backgroundImage && cs.backgroundImage !== "none") return null;
      const c = rgba(cs.backgroundColor); if (c && c.a >= .6) return c;
    }
    return { r: 255, g: 255, b: 255, a: 1 };
  };
  const bad = [];
  for (const el of document.querySelectorAll(".main button, .main a.btn, .main .chip, .main [role=tab], .lp button, .lp a")) {
    const r = el.getBoundingClientRect(), text = (el.innerText || "").trim();
    if (!text || r.width < 2 || r.height < 2 || getComputedStyle(el).visibility === "hidden" || Number(getComputedStyle(el).opacity) < .3) continue;
    const fg = rgba(getComputedStyle(el).color), bg = surface(el);
    if (!fg || !bg) continue;
    const [hi, lo] = [lum(fg), lum(bg)].sort((a, b) => b - a), ratio = (hi + .05) / (lo + .05);
    if (ratio < min) bad.push(`"${text.slice(0, 30)}" contrast ${ratio.toFixed(2)}`);
  }
  return bad;
}

// runs in the page: controls whose own text spills out of them (labels written over each other), and long blocks painted with
// "background-attachment: fixed", which iPhone Safari shows black (it made the calendar unreadable on a phone)
function spills() {
  const bad = [];
  for (const el of document.querySelectorAll(".main button, .main a.btn, .main .chip, .main [role=tab]")) {
    const r = el.getBoundingClientRect(), cs = getComputedStyle(el);
    if (!(el.innerText || "").trim() || r.width < 2 || r.height < 2 || cs.visibility === "hidden" || cs.overflowX !== "visible") continue;
    // measure the words themselves, not pins, tooltips or arrows placed outside on purpose
    const walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    let worst = 0;
    for (let t = walk.nextNode(); t; t = walk.nextNode()) {
      const host = t.parentElement;
      if (!t.textContent.trim() || host.closest(".sr, .sr-only, .visually-hidden") || ["absolute", "fixed"].includes(getComputedStyle(host).position)) continue;
      const range = document.createRange(); range.selectNodeContents(t);
      for (const q of range.getClientRects()) worst = Math.max(worst, q.right - r.right, r.left - q.left);
    }
    if (worst > 2) bad.push(`text spills out of "${el.innerText.trim().replace(/\s+/g, " ").slice(0, 30)}" by ${Math.round(worst)}px`);
    if (bad.length >= 3) break;
  }
  // text squeezed into a strip too narrow for it: three or more lines of a handful of letters each (company names broke mid-word on a phone)
  const walk = document.createTreeWalker(document.querySelector(".main") ?? document.body, NodeFilter.SHOW_TEXT);
  for (let t = walk.nextNode(), n = 0; t && n < 2; t = walk.nextNode()) {
    const chars = t.textContent.replace(/\s+/g, "").length; if (chars < 14 || t.parentElement.closest(".sr, .sr-only, svg")) continue;
    const range = document.createRange(); range.selectNodeContents(t);
    const lines = new Set([...range.getClientRects()].filter((q) => q.width > 0).map((q) => Math.round(q.top))).size;
    if (lines >= 3 && chars / lines < 8) { bad.push(`text squeezed into a narrow strip: "${t.textContent.trim().slice(0, 30)}" on ${lines} lines`); n++; }
  }
  for (const el of document.querySelectorAll("body, body *")) {
    if (getComputedStyle(el).backgroundAttachment.includes("fixed") && el.getBoundingClientRect().height > innerHeight * 1.2) {
      bad.push(`${el.tagName.toLowerCase()}.${String(el.className).split(" ")[0]} uses a fixed background (black on iPhone)`); break;
    }
  }
  return bad;
}

const failures = [], shots = [];
const browser = await chromium.launch();
for (const [view, opts] of Object.entries(VIEWS)) {
  const ctx = await browser.newContext({ ...opts, locale: "pl-PL", reducedMotion: "reduce" });
  const page = await ctx.newPage();
  let errors = [];
  page.on("pageerror", (e) => errors.push(`page error: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error" && /Content Security Policy|Refused to/.test(m.text())) errors.push(`blocked: ${m.text().slice(0, 160)}`); });
  const check = async (name, path) => {
    const file = `${view}-${name}.png`;
    await page.screenshot({ path: OUT + file, fullPage: false }); shots.push({ view, path, file });
    const over = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    if (over > 1) failures.push(`${view} ${path}: page is ${over}px wider than the screen`);
    // the app clips what sticks out, so also look for content cut off at the right edge (outside any sideways-scrolling strip)
    const cut = await page.evaluate(() => {
      const out = [];
      for (const el of document.querySelectorAll(".main *, .lp *")) {
        if (el.closest("svg, canvas, [aria-hidden=true], .scroll-x, .sr, .lp-field")) continue;
        const r = el.getBoundingClientRect(); if (r.width < 1 || r.height < 1 || r.right <= innerWidth + 2 || r.left >= innerWidth) continue;
        let scroller = false;
        for (let a = el.parentElement; a && !a.classList.contains("main"); a = a.parentElement) { const ox = getComputedStyle(a).overflowX; if (ox === "auto" || ox === "scroll" || ox === "hidden") { scroller = true; break; } }
        if (scroller) continue;
        if (!el.querySelector("*") || el.children.length === 0) out.push(`${el.tagName.toLowerCase()}.${String(el.className).split(" ")[0]} ends ${Math.round(r.right - innerWidth)}px past the edge`);
        if (out.length >= 3) break;
      }
      return out;
    });
    for (const c of cut) failures.push(`${view} ${path}: cut off: ${c}`);
    for (const b of await page.evaluate(unreadable, MIN_CONTRAST)) failures.push(`${view} ${path}: unreadable control ${b}`);
    for (const b of await page.evaluate(spills)) failures.push(`${view} ${path}: ${b}`);
    for (const e of errors) failures.push(`${view} ${path}: ${e}`);
    errors = [];
  };

  // the sign-in page
  await page.goto(BASE + "/"); await page.waitForTimeout(2500);
  const fit = await page.evaluate(() => [...document.querySelectorAll(".lp-si")].map((s) => s.scrollWidth - s.parentElement.clientWidth));
  fit.forEach((d, i) => { if (d > 1) failures.push(`${view} /: sign-in block ${i + 1} is ${d}px wider than its column`); });
  await check("signin", "/");
  await page.evaluate(() => scrollTo(0, innerHeight * 2)); await page.waitForTimeout(800); await check("signin-story", "/ (story)");

  // sign in, then every screen
  await page.locator(".lp-hero input").fill(TOKEN); await page.locator(".lp-hero button[type=submit]").click(); await page.waitForTimeout(2500);
  // the first company and person pages too: their navy heroes are where buttons once went white on white
  const extra = [];
  await page.goto(BASE + "/accounts"); await page.waitForTimeout(2200);
  const acc = await page.locator(".main a[href^='/accounts/']").first().getAttribute("href").catch(() => null); if (acc) extra.push(acc);
  await page.goto(BASE + "/people"); await page.waitForTimeout(2200);
  const per = await page.locator(".main a[href^='/people/']").first().getAttribute("href").catch(() => null); if (per) extra.push(per);
  for (const path of [...ROUTES, ...extra]) {
    await page.goto(BASE + path); await page.waitForTimeout(2200);
    if (await page.locator(".lp").count()) { failures.push(`${view} ${path}: landed on the sign-in page (signed out?)`); continue; }
    await check(path.replace(/[/?=]+/g, "_").replace(/^_/, "").slice(0, 40), path);
    if (process.env.UI_CHECK_BREAK) { await page.addStyleTag({ content: process.env.UI_CHECK_BREAK }); await check("broken-" + path.replace(/\W+/g, "_").slice(0, 30), path + " (deliberately broken)"); }
  }
  await ctx.close();
}
await browser.close();

writeFileSync(OUT + "index.html", `<!doctype html><meta charset=utf-8><title>UI check</title><style>body{font:14px system-ui;margin:20px;background:#F7F5FC}
h1{font-size:20px}ul{color:#9C0047}.g{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:14px}figure{margin:0;background:#fff;border-radius:12px;padding:8px}
img{width:100%;border-radius:8px}figcaption{font:12px monospace;margin-top:6px}</style><h1>UI check: ${failures.length ? failures.length + " problems" : "no problems"}</h1>
<ul>${failures.map((f) => `<li>${f.replace(/</g, "&lt;")}</li>`).join("")}</ul><div class=g>${shots.map((s) => `<figure><img src="${s.file}" loading=lazy><figcaption>${s.view} ${s.path}</figcaption></figure>`).join("")}</div>`);
writeFileSync(OUT + "report.json", JSON.stringify({ failures, shots }, null, 2));
console.log(failures.length ? `${failures.length} problem(s):\n` + failures.map((f) => "  - " + f).join("\n") : `UI check passed: ${shots.length} screens`);
process.exit(failures.length ? 1 : 0);
