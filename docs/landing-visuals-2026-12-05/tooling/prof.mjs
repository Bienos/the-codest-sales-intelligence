// 2D canvas calls per frame at the hero, and what the frame rate is with the CSS background or the canvas hidden. Dev server on :5173.
import { createRequire } from "module";
const { chromium } = createRequire(new URL("../../../frontend/package.json", import.meta.url))("playwright");
const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
const page = await ctx.newPage();
// count 2D canvas calls on the scene canvas
await page.addInitScript(() => {
  const C = CanvasRenderingContext2D.prototype; window.__c = {};
  for (const k of ["fillRect", "strokeRect", "fillText", "measureText", "createRadialGradient", "createLinearGradient", "stroke", "fill", "beginPath", "save"]) {
    const o = C[k]; C[k] = function (...a) { if (this.canvas.id === "lp-cv") window.__c[k] = (window.__c[k] || 0) + 1; return o.apply(this, a); };
  }
  const d = Object.getOwnPropertyDescriptor(C, "fillStyle");
  Object.defineProperty(C, "fillStyle", { set(v) { if (this.canvas.id === "lp-cv") window.__c.fillStyleSet = (window.__c.fillStyleSet || 0) + 1; d.set.call(this, v); }, get() { return d.get.call(this); } });
});
await page.route("**/api/**", (r) => r.request().url().endsWith("/api/config") ? r.fulfill({ json: { google_client_id: null, env: "development" } }) : r.fulfill({ status: 401, json: {} }));
const cdp = await ctx.newCDPSession(page);
await page.goto("http://localhost:5173/", { waitUntil: "networkidle" });
await page.waitForTimeout(1500);
const fps = () => page.evaluate(() => new Promise((res) => { const ts = []; const t0 = performance.now(); const f = (t) => { ts.push(t); if (t - t0 < 3000) requestAnimationFrame(f); else res(+(ts.length / 3).toFixed(1)); }; requestAnimationFrame(f); }));
const counts = await page.evaluate(() => new Promise((res) => { window.__c = {}; let n = 0; const f = () => { if (++n < 60) requestAnimationFrame(f); else res(Object.fromEntries(Object.entries(window.__c).map(([k, v]) => [k, Math.round(v / 60)]))); }; requestAnimationFrame(f); }));
console.log("2D canvas calls per frame at the hero:", counts);
await cdp.send("Emulation.setCPUThrottlingRate", { rate: 4 });
console.log("hero fps, 4x throttle, baseline:", await fps());
await page.addStyleTag({ content: ".lp .lp-sky{display:none!important}" });
console.log("hero fps, 4x throttle, CSS aurora/grid/grain hidden:", await fps());
await page.addStyleTag({ content: ".lp .lp-field{display:none!important}" });
console.log("hero fps, 4x throttle, canvas hidden too (floor):", await fps());
// JS-only cost: time the scene's rAF callback by wrapping rAF
await page.reload({ waitUntil: "networkidle" }); await page.waitForTimeout(1500);
const js = await page.evaluate(() => new Promise((res) => {
  const orig = window.requestAnimationFrame.bind(window); const times = [];
  window.requestAnimationFrame = (cb) => orig((t) => { const a = performance.now(); cb(t); times.push(performance.now() - a); });
  setTimeout(() => { window.requestAnimationFrame = orig; times.sort((a, b) => a - b); res({ frames: times.length, p50: +times[times.length >> 1].toFixed(2), p95: +times[Math.floor(times.length * .95)].toFixed(2) }); }, 3000);
}));
console.log("scene JS per frame (ms, 4x throttle):", js);
await browser.close();
