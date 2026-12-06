// Run from anywhere with the frontend dev server on :5173 (npm run dev). Usage: node shots.mjs <output-dir>
import { createRequire } from "module"; const { chromium } = createRequire(new URL("../../../frontend/package.json", import.meta.url))("playwright");
const out = process.argv[2];
const browser = await chromium.launch();
async function run(name, viewport, steps) {
  const ctx = await browser.newContext({ viewport, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  const perf = [];
  await page.route("**/api/config", (r) => r.fulfill({ json: { google_client_id: null, env: "development" } }));
  await page.route("**/api/me", (r) => r.fulfill({ status: 401, json: {} }));
  await page.route("**/api/**", (r) => r.fulfill({ status: 401, json: {} }));
  await page.goto("http://localhost:5173/", { waitUntil: "networkidle" });
  await page.waitForTimeout(2500);
  for (const [i, frac] of steps.entries()) {
    await page.evaluate((f) => {
      const s = document.querySelector("#lp-scrolly");
      if (f === "bento") document.querySelector(".lp-bento-sec").scrollIntoView();
      else if (f === "bento2") { document.querySelector(".lp-bento-sec").scrollIntoView(); window.scrollBy(0, 700); }
      else if (f === "end") document.querySelector(".lp-end").scrollIntoView({ block: "center" });
      else window.scrollTo(0, s.offsetTop + f * innerHeight);
    }, frac);
    await page.waitForTimeout(2600);
    await page.screenshot({ path: `${out}/${name}-${i}.png` });
  }
  // rough frame-time sample at the hero
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.waitForTimeout(800);
  const fps = await page.evaluate(() => new Promise((res) => { let n = 0; const t0 = performance.now(); const f = () => { n++; if (performance.now() - t0 < 2000) requestAnimationFrame(f); else res(n / 2); }; requestAnimationFrame(f); }));
  console.log(name, "approx fps at hero (headless, software GL):", fps);
  await ctx.close();
}
await run("desk", { width: 1440, height: 900 }, [0, 1, 2, 3, 4, "bento", "bento2", "end"]);
await run("phone", { width: 390, height: 844 }, [0, 1.2, 3, 4]);
await browser.close();
