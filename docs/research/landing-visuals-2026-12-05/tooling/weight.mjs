// Bytes the landing page downloads in the production build (npx vite preview on :4173), and which font files.
import { createRequire } from "module";
const { chromium } = createRequire(new URL("../../../frontend/package.json", import.meta.url))("playwright");
const browser = await chromium.launch(); const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } }); const page = await ctx.newPage();
const sizes = {}; const fonts = [];
page.on("response", async (r) => { try { const b = await r.body(); const t = r.request().resourceType(); sizes[t] = (sizes[t] || 0) + b.length; if (t === "font") fonts.push(r.url().split("/").pop() + " " + Math.round(b.length / 1024) + "KB"); } catch {} });
await page.route("**/api/**", (r) => r.request().url().endsWith("/api/config") ? r.fulfill({ json: { google_client_id: null, env: "development" } }) : r.fulfill({ status: 401, json: {} }));
await page.goto("http://localhost:4173/", { waitUntil: "networkidle" }); await page.waitForTimeout(1000);
await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight)); await page.waitForTimeout(1500);
console.log("production, uncompressed bytes by type:", Object.fromEntries(Object.entries(sizes).map(([k, v]) => [k, Math.round(v / 1024) + " KB"])));
console.log(fonts.join("\n"));
await browser.close();
