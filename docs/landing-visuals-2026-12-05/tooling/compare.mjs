// Before/after: frame rate at each story stage, on the page's main thread and (for the worker renderer) in the worker that draws the
// field, with CPU throttling (4x desktop, 6x phone). Give the page's origin and, optionally, a renderer (?lp-render=worker|gl|2d):
//   node compare.mjs http://localhost:5173 worker
// Rasterisation in headless Chromium is software (SwiftShader), so WebGL is drawn on the CPU here: compare, don't read as absolute.
import { createRequire } from "module";
const { chromium } = createRequire(new URL("../../../frontend/package.json", import.meta.url))("playwright");
const origin = process.argv[2] || "http://localhost:5173", mode = process.argv[3] || "";
const browser = await chromium.launch();
const stat = (ts) => { const d = ts.slice(1).map((v, i) => v - ts[i]).sort((a, b) => a - b); return { fps: +(ts.length / 3).toFixed(1), p50: +d[d.length >> 1].toFixed(1), p95: +d[Math.floor(d.length * .95)].toFixed(1) }; };
for (const [label, vp, rate] of [["desktop 1440, 4x CPU", { width: 1440, height: 900 }, 4], ["phone 390, 6x CPU", { width: 390, height: 844 }, 6]]) {
  const ctx = await browser.newContext({ viewport: vp });
  const page = await ctx.newPage();
  const errors = []; page.on("pageerror", (e) => errors.push(e.message));
  await page.route("**/api/**", (r) => r.request().url().endsWith("/api/config") ? r.fulfill({ json: { google_client_id: null, env: "development" } }) : r.fulfill({ status: 401, json: {} }));
  const cdp = await ctx.newCDPSession(page);
  await page.goto(origin + "/" + (mode ? "?lp-render=" + mode : ""), { waitUntil: "networkidle" });
  await page.waitForTimeout(2500);
  const used = await page.evaluate(() => document.querySelector(".lp")?.dataset.lpRender || "2d (before)");
  const worker = page.workers()[0];
  if (worker) await worker.evaluate(() => {            // count the worker's own frames
    const raf = self.requestAnimationFrame.bind(self); self.__ts = [];
    self.requestAnimationFrame = (cb) => raf((t) => { self.__ts.push(t); cb(t); });
  });
  await cdp.send("Emulation.setCPUThrottlingRate", { rate });
  const rows = [];
  for (const stage of [0, 1, 2, 3, 4]) {
    await page.evaluate((f) => { const s = document.querySelector("#lp-scrolly"); window.scrollTo(0, s.offsetTop + f * innerHeight); }, stage);
    await page.waitForTimeout(1500);
    if (worker) await worker.evaluate(() => { self.__ts = []; });
    const main = await page.evaluate(() => new Promise((res) => { const ts = [], t0 = performance.now(); const f = (t) => { ts.push(t); if (t - t0 < 3000) requestAnimationFrame(f); else res(ts); }; requestAnimationFrame(f); }));
    const row = { stage, ...Object.fromEntries(Object.entries(stat(main)).map(([k, v]) => ["main " + k, v])) };
    if (worker) { const ts = await worker.evaluate(() => self.__ts); if (ts.length > 2) Object.assign(row, Object.fromEntries(Object.entries(stat(ts)).map(([k, v]) => ["worker " + k, v]))); }
    rows.push(row);
  }
  console.log(`${label} · ${origin} · renderer: ${used}${errors.length ? " · PAGE ERRORS: " + errors.join("; ") : ""}`);
  console.table(rows);
  await ctx.close();
}
await browser.close();
