// Micro-benchmark: 3000 particles drawn with a colour string per particle vs grouped into colour/alpha buckets, at 4x CPU throttle.
import { createRequire } from "module";
const { chromium } = createRequire(new URL("../../../frontend/package.json", import.meta.url))("playwright");
const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
const page = await ctx.newPage();
await page.setContent("<canvas id=c style='width:1440px;height:900px'></canvas>");
const cdp = await ctx.newCDPSession(page);
await cdp.send("Emulation.setCPUThrottlingRate", { rate: 4 });
const r = await page.evaluate(() => {
  const cv = document.getElementById("c"), dpr = 2; cv.width = 1440 * dpr; cv.height = 900 * dpr;
  const ctx = cv.getContext("2d"); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const N = 3000, P = [];
  for (let i = 0; i < N; i++) P.push({ x: Math.random() * 1440, y: Math.random() * 900, s: 1 + Math.random() * 3, c: [[242, 9, 110], [138, 79, 224], [255, 122, 180], [47, 56, 160], [120, 124, 170]][i % 5], a: Math.random() });
  const COLS = ["242,9,110", "138,79,224", "255,122,180", "47,56,160", "120,124,170"];
  function current() { for (const p of P) { ctx.fillStyle = "rgba(" + p.c[0] + "," + p.c[1] + "," + p.c[2] + "," + p.a + ")"; ctx.fillRect(p.x, p.y, p.s, p.s); } }
  // bucketed: 5 colours x 12 alpha steps, one fillStyle per bucket, rects appended to one path, one fill per bucket
  const B = 12, buckets = Array.from({ length: 5 * B }, () => []);
  function bucketed() {
    for (const b of buckets) b.length = 0;
    for (let i = 0; i < N; i++) { const p = P[i]; buckets[(i % 5) * B + Math.min(B - 1, (p.a * B) | 0)].push(p); }
    for (let k = 0; k < buckets.length; k++) { const b = buckets[k]; if (!b.length) continue; ctx.fillStyle = "rgba(" + COLS[(k / B) | 0] + "," + ((k % B) + .5) / B + ")"; ctx.beginPath(); for (const p of b) ctx.rect(p.x, p.y, p.s, p.s); ctx.fill(); }
  }
  function time(fn) { for (let i = 0; i < 10; i++) { ctx.clearRect(0, 0, 1440, 900); fn(); } const t = []; for (let i = 0; i < 60; i++) { const a = performance.now(); ctx.clearRect(0, 0, 1440, 900); fn(); ctx.getImageData(0, 0, 1, 1); t.push(performance.now() - a); } t.sort((a, b) => a - b); return +t[30].toFixed(2); }
  return { current_ms: time(current), bucketed_ms: time(bucketed) };
});
console.log("3000 particles, median ms per frame at 4x CPU throttle (incl. raster flush):", r);
await browser.close();
