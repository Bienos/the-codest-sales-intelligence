// The link-preview image (frontend/public/og-image.jpg, 1200×630) as a frame of the real landing hero, so previews match the page.
// It renders the page with reduced motion, which draws one fixed frame (the globe at rest, three city tags lit), and hides what only
// works on the page itself: the language switch and sign-in button, the sign-in form, the example feed and the chapter dots.
// Run with the frontend dev server on :5173 (npm run dev), or pass another origin:
//   node og.mjs ../../../frontend/public/og-image.jpg [http://localhost:5173]
// then raise the ?v= on og:image and twitter:image in frontend/index.html so link previews fetch the new file.
import { writeFileSync } from "fs";
import { createRequire } from "module"; const { chromium } = createRequire(new URL("../../../frontend/package.json", import.meta.url))("playwright");
const out = process.argv[2] || "og-image.jpg", origin = process.argv[3] || "http://localhost:5173";
const W = 1200, H = 630, SCALE = 2;          // drawn at 2×, then scaled down once, for clean type and points

const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: W, height: H }, deviceScaleFactor: SCALE, reducedMotion: "reduce" });
await ctx.addInitScript(() => localStorage.setItem("ri_language", "en"));
const page = await ctx.newPage();
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));
await page.route("**/api/config", (r) => r.fulfill({ json: { google_client_id: null, env: "production" } }));
await page.route("**/api/**", (r) => r.fulfill({ status: 401, json: {} }));
await page.goto(origin + "/", { waitUntil: "networkidle" });
await page.addStyleTag({ content: `
  .lp-nav-r, .lp-prog, .lp-hero > :not(.lp-mono):not(h1) { display: none !important; }
  .lp-hero { justify-content: center !important; padding-top: 0 !important; padding-bottom: 40px !important; }
  .lp-hero h1 { margin-bottom: 0 !important; font-size: 82px !important; line-height: 1.02 !important; }   /* read at ~500 px wide */
  .lp-hero .lp-mono { margin-bottom: 30px !important; }` });
await page.waitForFunction(() => document.querySelector(".lp")?.dataset.lpRender, null, { timeout: 15000 });
await page.evaluate(() => document.fonts.ready);
await page.waitForTimeout(2500);             // the field's first frames, the legend's numbers, the city tags
const mode = await page.evaluate(() => document.querySelector(".lp").dataset.lpRender);
const png = await page.screenshot({ type: "png" });

// scale down in the browser (high-quality resampling) and encode as JPEG
const jpeg = await page.evaluate(async ({ b64, W, H }) => {
  const img = new Image(); img.src = "data:image/png;base64," + b64; await img.decode();
  const c = document.createElement("canvas"); c.width = W; c.height = H;
  const x = c.getContext("2d"); x.imageSmoothingQuality = "high"; x.drawImage(img, 0, 0, W, H);
  return c.toDataURL("image/jpeg", .85).split(",")[1];
}, { b64: png.toString("base64"), W, H });
writeFileSync(out, Buffer.from(jpeg, "base64"));
await browser.close();
if (errors.length) { console.error("page errors:", errors); process.exit(1); }
console.log("saved", out, `(${W}×${H}, field drawn with ${mode}, ${Math.round(Buffer.from(jpeg, "base64").length / 1024)} KB)`);
