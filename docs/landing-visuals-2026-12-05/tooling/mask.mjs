// Rasterises Natural Earth 1:50m countries (world-atlas) into a 0.5° land mask: 0 sea, 1 land, 2 The Codest's markets
// (UK, DACH, the Nordics, Poland). Output: the run-length string RLE in frontend/src/pages/landingGeo.ts. Rows run from 84°N down to 60°S.
// To run it (the map packages are not dependencies of the app; node_modules is ignored by git):
//   cd docs/landing-visuals-2026-12-05/tooling && npm i --no-save world-atlas@2 topojson-client@3 && node mask.mjs > rle.txt
//   then paste rle.txt into RLE in landingGeo.ts (it also prints a small map of Europe to stderr, to check by eye).
import { readFileSync } from "fs";
import { feature } from "topojson-client";
const topo = JSON.parse(readFileSync(new URL("./node_modules/world-atlas/countries-50m.json", import.meta.url)));
const fc = feature(topo, topo.objects.countries);
const MARKET = new Set(["826", "276", "040", "756", "438", "578", "752", "208", "246", "352", "616"]);
const LAT0 = 84, LAT1 = -60, RES = .5, ROWS = (LAT0 - LAT1) / RES, COLS = 360 / RES;
const rings = [];
for (const f of fc.features) {
  const m = MARKET.has(f.id) ? 2 : 1, g = f.geometry; if (!g) continue;
  const polys = g.type === "Polygon" ? [g.coordinates] : g.coordinates;
  for (const poly of polys) {
    const rs = poly.map((ring) => {
      let wraps = false; for (let i = 1; i < ring.length; i++) if (Math.abs(ring[i][0] - ring[i - 1][0]) > 180) wraps = true;
      const pts = wraps ? ring.map(([x, y]) => [x < 0 ? x + 360 : x, y]) : ring;
      let x0 = 1e9, x1 = -1e9, y0 = 1e9, y1 = -1e9; for (const [x, y] of pts) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
      return { pts, box: [x0, x1, y0, y1] };
    });
    rings.push({ m, rs });
  }
}
function inside(pts, x, y) { let c = false; for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) { const [xi, yi] = pts[i], [xj, yj] = pts[j]; if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) c = !c; } return c; }
function test(poly, x, y) {        // inside the outer ring and in no hole
  const o = poly.rs[0]; if (x < o.box[0] || x > o.box[1] || y < o.box[2] || y > o.box[3]) return false;
  if (!inside(o.pts, x, y)) return false;
  for (let h = 1; h < poly.rs.length; h++) if (inside(poly.rs[h].pts, x, y)) return false;
  return true;
}
const cells = new Uint8Array(ROWS * COLS);
for (let r = 0; r < ROWS; r++) for (let c = 0; c < COLS; c++) {
  const y = LAT0 - (r + .5) * RES, x = -180 + (c + .5) * RES;
  let v = 0;
  for (const p of rings) { if (test(p, x, y) || test(p, x + 360, y)) { v = Math.max(v, p.m); if (v === 2) break; } }
  cells[r * COLS + c] = v;
}
// run-length: each run is one capital letter for the value (X sea, Y land, Z market) followed by its length in lowercase base 36, e.g. "X2fY3Z1"
let out = "", run = 1;
for (let i = 1; i <= cells.length; i++) {
  if (i < cells.length && cells[i] === cells[i - 1]) { run++; continue; }
  out += "XYZ"[cells[i - 1]] + run.toString(36); run = 1;
}
const land = cells.reduce((a, v) => a + (v > 0), 0), mk = cells.reduce((a, v) => a + (v === 2), 0);
console.error(`rows ${ROWS} cols ${COLS} land ${land} market ${mk} encoded ${out.length} chars`);
// quick look at Europe in the terminal
for (let r = (84 - 72) * 2; r < (84 - 34) * 2; r += 2) { let s = ""; for (let c = (180 - 25) * 2; c < (180 + 45) * 2; c += 1) s += ".#M"[cells[r * COLS + c]]; console.error(s); }
process.stdout.write(out);
