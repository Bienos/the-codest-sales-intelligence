// Frame rate at each story stage with CPU throttling (4x desktop, 6x phone), dev server on :5173.
import { createRequire } from "module";
const { chromium } = createRequire(new URL("../../../frontend/package.json", import.meta.url))("playwright");
const browser = await chromium.launch();
for (const [label, vp, rate] of [["desktop 1440, 4x CPU throttle", { width: 1440, height: 900 }, 4], ["phone 390, 6x CPU throttle", { width: 390, height: 844 }, 6]]) {
  const ctx = await browser.newContext({ viewport: vp });
  const page = await ctx.newPage();
  await page.route("**/api/**", (r) => r.request().url().endsWith("/api/config") ? r.fulfill({ json: { google_client_id: null, env: "development" } }) : r.fulfill({ status: 401, json: {} }));
  const cdp = await ctx.newCDPSession(page);
  await page.goto("http://localhost:5173/", { waitUntil: "networkidle" });
  await page.waitForTimeout(1500);
  await cdp.send("Emulation.setCPUThrottlingRate", { rate });
  const res = [];
  for (const stage of [0, 1, 2, 3, 4]) {
    await page.evaluate((f) => { const s = document.querySelector("#lp-scrolly"); window.scrollTo(0, s.offsetTop + f * innerHeight); }, stage);
    await page.waitForTimeout(1500);
    const r = await page.evaluate(() => new Promise((res) => {
      const ts = []; const t0 = performance.now();
      const f = (t) => { ts.push(t); if (t - t0 < 3000) requestAnimationFrame(f); else {
        const d = ts.slice(1).map((v, i) => v - ts[i]).sort((a, b) => a - b);
        res({ fps: +(ts.length / 3).toFixed(1), p50: +d[d.length >> 1].toFixed(1), p95: +d[Math.floor(d.length * .95)].toFixed(1) }); } };
      requestAnimationFrame(f);
    }));
    res.push({ stage, ...r });
  }
  const m = await cdp.send("Performance.getMetrics").catch(() => null);
  console.log(label); console.table(res);
  await ctx.close();
}
// page weight
const ctx = await browser.newContext(); const page = await ctx.newPage();
let bytes = {}; page.on("response", async (r) => { try { const b = await r.body(); const t = r.request().resourceType(); bytes[t] = (bytes[t] || 0) + b.length; } catch {} });
await page.route("**/api/**", (r) => r.fulfill({ status: 401, json: {} }));
await page.goto("http://localhost:5173/", { waitUntil: "networkidle" }); await page.waitForTimeout(1500);
console.log("dev-server bytes by type (unminified):", Object.fromEntries(Object.entries(bytes).map(([k, v]) => [k, Math.round(v / 1024) + " KB"])));
const fonts = await page.evaluate(() => [...document.fonts].filter((f) => f.status === "loaded").map((f) => f.family + " " + f.weight + " " + f.style));
console.log("fonts loaded:", fonts.length, fonts.join(" | "));
await browser.close();
