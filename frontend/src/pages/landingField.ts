/* The particle field behind the landing page's story (pages/Landing.tsx), shared by its three renderers: WebGL2 in a worker,
   WebGL2 on the page, and a 2D canvas when WebGL2 is missing. One set of points tells the funnel in five shapes:
     0 signals    a globe of the markets: land from a map of the world, dense over the UK, DACH, the Nordics and Poland;
                  the freshest signals (about 1% of the points) are coloured: pink tenders, lilac the rest
     1 proof      the quoted ones settle as beads on a ring; the rest fall through it and fade
     2 context    seven programmes, each a knot of the signals about one company
     3 selection  the knots stream down through seven gates; stopped points lose their colour and fall away, passers turn pink
     4 action     what passed condenses into the pink square of the Revenue Intelligence mark
   Everything here is a pure function of a point's seeds, the scroll stage (0..4) and the time, so the worker that draws the
   points, the overlay that labels a few of them and the 2D fallback agree without passing positions around. The GLSL in
   landingGL.ts mirrors place() line by line: change one, change the other. */
import { landMask, MASK_COLS, MASK_LAT0, MASK_RES } from "./landingGeo";

export const TAU = Math.PI * 2;
const LON0 = 12;                                    // the globe faces 12°E, between the UK and Poland

export function hash(n: number) { const x = Math.sin(n * 12.9898 + 78.233) * 43758.5453; return x - Math.floor(x); }
export function sm(x: number) { x = Math.max(0, Math.min(1, x)); return x * x * (3 - 2 * x); }
/** Ordered dither threshold (8x8 Bayer) for cell x, y: the same pattern as the shaders' bayer8. */
export function bayer8(x: number, y: number) {
  x &= 7; y &= 7; const xy = x ^ y, v = ((xy & 1) << 5) | ((y & 1) << 4) | ((xy & 2) << 2) | ((y & 2) << 1) | ((xy & 4) >> 1) | ((y & 4) >> 2);
  return (v + .5) / 64;
}

/** Palette, in the order the shader indexes it. */
export const INK = 0, SEA = 1, MARKET = 2, LILAC = 3, PINK = 4, GREY = 5;
export const PALETTE: [number, number, number][] = [[13, 18, 76], [118, 122, 168], [34, 40, 128], [138, 96, 222], [242, 9, 110], [158, 161, 196]];

/** Per point: seed (r, k, q, programme 0..6) and position on the globe (x, y, z, kind: 0 sea dust, 1 land, 2 market). */
export type Field = { n: number; seed: Float32Array; globe: Float32Array };

let mask: Uint8Array | null = null;
let landCells: Int32Array, marketCells: Int32Array;
function cells() {
  if (mask) return;
  mask = landMask();
  const land: number[] = [], market: number[] = [];
  for (let i = 0; i < mask.length; i++) { if (mask[i] === 1) land.push(i); else if (mask[i] === 2) market.push(i); }
  landCells = Int32Array.from(land); marketCells = Int32Array.from(market);
}
function onCell(cell: number, i: number): [number, number, number] {
  const row = Math.floor(cell / MASK_COLS), col = cell % MASK_COLS;
  const lat = (MASK_LAT0 - (row + hash(i + 31)) * MASK_RES) * Math.PI / 180, lon = (-180 + (col + hash(i + 37)) * MASK_RES - LON0) * Math.PI / 180;
  return [Math.cos(lat) * Math.sin(lon), -Math.sin(lat), -Math.cos(lat) * Math.cos(lon)];     // y down, the viewer at -z
}
/** Latitude/longitude (degrees) to a point on the globe, as onCell places it. */
export function geo(lat: number, lon: number): [number, number, number] {
  const a = lat * Math.PI / 180, b = (lon - LON0) * Math.PI / 180;
  return [Math.cos(a) * Math.sin(b), -Math.sin(a), -Math.cos(a) * Math.cos(b)];
}
export function seedOf(i: number): [number, number, number, number] { return [hash(i + 1), hash(i + 3), hash(i + 5), Math.floor(hash(i + 9) * 7)]; }
function globeOf(i: number, r: number): [number, number, number, number] {
  cells();
  const s = hash(i + 13);
  if (r < .07 || s < .05) {                                           // every signal, and a few of the rest, sits in a market
    const c = marketCells[Math.floor(hash(i + 17) * marketCells.length)]; return [...onCell(c, i), 2];
  }
  if (s < .2) {                                                       // sea: faint dust that keeps the globe's outline
    const y = 1 - 2 * hash(i + 21), rr = Math.sqrt(1 - y * y), th = hash(i + 23) * TAU; return [Math.cos(th) * rr, y, Math.sin(th) * rr, 0];
  }
  for (let j = 0; ; j++) {                                            // land, area-true: cells near the poles are smaller
    const c = landCells[Math.floor(hash(i * 7 + j * 101 + 41) * landCells.length)];
    const lat = (MASK_LAT0 - (Math.floor(c / MASK_COLS) + .5) * MASK_RES) * Math.PI / 180;
    if (j > 6 || hash(i * 11 + j * 103 + 43) < Math.cos(lat)) return [...onCell(c, i), 1];
  }
}
export function makeField(n: number): Field {
  const seed = new Float32Array(n * 4), globe = new Float32Array(n * 4);
  for (let i = 0; i < n; i++) { const s = seedOf(i); seed.set(s, i * 4); globe.set(globeOf(i, s[0]), i * 4); }
  return { n, seed, globe };
}

/* ---------- the view: where the camera looks at each stage ---------- */
const TILT = [.66, -.84, -.76, -.36, -.36];          // the globe is seen from above Europe; the ring and knots from above; the funnel side-on
const SCALE = [1, 1.18, 1.16, 1.06, 1];
export type View = { c: [number, number, number, number]; scale: number };
/** ps: scroll stage 0..4; mx, my: pointer, -0.5..0.5 */
export function view(t: number, ps: number, mx: number, my: number, still: boolean): View {
  const st = Math.min(3, Math.floor(ps)), e = sm(ps - st);
  const yaw = still ? 0 : Math.sin(t * .11) * .42, spin = still ? 0 : t * .14;
  const rY = yaw + (spin - yaw) * sm(ps / .9) + mx * .5, rX = TILT[st] + (TILT[st + 1] - TILT[st]) * e + my * .3;
  return { c: [Math.cos(rY), Math.sin(rY), Math.cos(rX), Math.sin(rX)], scale: SCALE[st] + (SCALE[st + 1] - SCALE[st]) * e };
}
/** Model to screen: [x, y, depth (-1 near .. 1 far), perspective scale] */
export function proj(X: number, Y: number, Z: number, c: View["c"], cx: number, cy: number, R: number): [number, number, number, number] {
  const x1 = X * c[0] - Z * c[1], z1 = X * c[1] + Z * c[0], y1 = Y * c[2] - z1 * c[3], z2 = Y * c[3] + z1 * c[2], pz = 1 / (1 + z2 * .42);
  return [cx + x1 * R * pz, cy + y1 * R * pz, z2, pz];
}
/** The scroll stage from the smoothed scroll progress (0 at the top of the story, 4 at its last chapter): each shape forms while its
    chapter scrolls in and is complete when the chapter is centred. */
export function stageOf(prSm: number) {
  const xa = prSm + .55, ba = Math.floor(xa);
  return Math.max(0, Math.min(4, ba - 1 + Math.max(0, Math.min(1, (xa - ba) / .5))));
}

/* ---------- the shapes ---------- */
export function funY(u: number) { return -.66 + u * 1.18; }
export function funR(u: number) { return .9 - .78 * u; }
/** The funnel: where a point is on its way down through the gates. Two in three are stopped at one of the seven gates and fall away;
    the rest pass all seven, turn pink and drop, faster and faster, into the spout. Returns x, y, z, alpha, state (0 flowing,
    1 stopped, 2 passed), gate (1..7, 8 passed). */
export function fun(r: number, k: number, q: number, t: number): [number, number, number, number, number, number] {
  const u = ((r / .066) + t * .05) % 1, fg = q < .33 ? 8 : 1 + Math.floor((q - .33) / .67 * 7), ug = fg / 8, sp = k * TAU + t * .15;
  if (u < ug) {
    let rad = funR(Math.min(u, .9)), yy = funY(Math.min(u, .9));
    if (u > .9) { const e = (u - .9) / .1; rad *= 1 - e * .9; yy += e * e * .38; }
    const a = sp + u * 9;
    return [Math.cos(a) * rad, yy, Math.sin(a) * rad, Math.min(1, u / .06) * (u > .96 ? (1 - u) / .04 : 1), fg > 7 && u > .875 ? 2 : 0, fg];
  }
  const d = u - ug, a2 = sp + ug * 9, ra = funR(ug) + d * 2.2;
  return [Math.cos(a2) * ra, funY(ug) + d * d * 28, Math.sin(a2) * ra, Math.max(0, 1 - d / .12), 1, fg];
}
type Target = { x: number; y: number; z: number; a: number; col: number; size: number };
function target(st: number, i: number, f: Field, t: number): Target {
  const r = f.seed[i * 4], k = f.seed[i * 4 + 1], q = f.seed[i * 4 + 2], cl = f.seed[i * 4 + 3];
  const gx = f.globe[i * 4], gy = f.globe[i * 4 + 1], gz = f.globe[i * 4 + 2], kind = f.globe[i * 4 + 3];
  const sig = r < .07, typeCol = Math.floor(k * 4) % 4 === 0 ? PINK : LILAC;
  if (st === 0) {                                     // only the freshest signals are lit; the rest of the markets are dense ink
    const b = 1 + Math.sin(t * 1.1 + k * 30) * .012, lit = r < .012;
    return { x: gx * b, y: gy * b, z: gz * b, a: lit ? 1 : kind === 2 ? .8 : kind === 1 ? .56 : .14, col: lit ? typeCol : kind === 2 ? MARKET : kind === 1 ? INK : SEA, size: lit ? 1.7 : kind === 2 ? 1.12 : 1 };
  }
  if (st === 1) {
    if (r < .3) {
      const a = k * TAU + t * .22, w = (q - .5) * .14 + (r < .12 ? -.06 : 0);
      return { x: Math.cos(a) * (.98 + w), y: (q - .5) * .05 + Math.sin(a * 3 + t) * .02, z: Math.sin(a) * (.98 + w), a: .95, col: sig ? typeCol : INK, size: sig ? 1.5 : 1 };
    }
    return { x: gx * 1.3, y: 1.9 + gy * .5, z: gz * 1.3, a: 0, col: GREY, size: 1 };
  }
  if (st === 2) {
    const ca = cl / 7 * TAU + t * .07, c0 = Math.cos(ca) * .82, c2 = Math.sin(ca) * .82;
    if (r < .066) {
      const u = k * TAU + t * .6, v = Math.acos(2 * q - 1), rad = cl === 0 ? .13 : .1;
      return { x: c0 + rad * Math.sin(v) * Math.cos(u), y: rad * Math.cos(v), z: c2 + rad * Math.sin(v) * Math.sin(u), a: 1, col: typeCol, size: 1.6 };
    }
    return { x: c0, y: 0, z: c2, a: 0, col: INK, size: 1 };
  }
  if (st === 3) {
    if (r < .066) { const p = fun(r, k, q, t); return { x: p[0], y: p[1], z: p[2], a: p[3], col: p[4] === 2 ? PINK : p[4] === 1 ? GREY : INK, size: p[4] === 2 ? 1.35 : 1.15 }; }
    return { x: 0, y: funY(0), z: 0, a: 0, col: INK, size: 1 };
  }
  if (r < .066 && q < .33) return { x: (k - .5) * .2, y: (q / .33 - .5) * .2, z: 0, a: 1, col: PINK, size: 1.3 };
  return { x: (k - .5) * .03, y: (q - .5) * .03, z: 0, a: 0, col: PINK, size: 1 };
}
/** Smooth swirl added while a point travels between shapes (zero once it has arrived), so the change reads as flow. */
export function flow(x: number, y: number, z: number, r: number, k: number, q: number, t: number): [number, number, number] {
  return [Math.cos(z * 2.3 + t * .9 + q * 6.3) + .5 * Math.sin(y * 4.1 - t * .6 + k * 6.3),
    Math.cos(x * 2.1 + t * .8 + k * 6.3) + .5 * Math.sin(z * 3.7 - t * .5 + r * 6.3),
    Math.cos(y * 2.7 + t * .7 + r * 6.3) + .5 * Math.sin(x * 3.9 - t * .7 + q * 6.3)];
}
const BLUR = [1, .55, .45, .25, 0];               // how much depth of field each stage shows
export type Placed = { x: number; y: number; z: number; a: number; col: [number, number, number]; pink: number; size: number; blur: number; c1: number; c2: number; stg: number };
/** Where point i is at scroll stage ps and time t (model space), with its alpha, colour, relative size and blur. */
export function place(i: number, f: Field, ps: number, t: number, still: boolean): Placed {
  let st = Math.min(3, Math.floor(ps)), fr = ps - st; if (ps >= 4) { st = 3; fr = 1; }
  const k = f.seed[i * 4 + 1], stg = sm((fr - k * .22) / .78);
  const A = target(st, i, f, t), B = target(st + 1, i, f, t);
  let x = A.x + (B.x - A.x) * stg, y = A.y + (B.y - A.y) * stg, z = A.z + (B.z - A.z) * stg;
  const amp = still ? 0 : Math.sin(Math.PI * stg) * .3;
  if (amp > 0) { const n = flow(x, y, z, f.seed[i * 4], k, f.seed[i * 4 + 2], t); x += n[0] * amp; y += n[1] * amp; z += n[2] * amp; }
  const ca = PALETTE[A.col], cb = PALETTE[B.col];
  return { x, y, z, a: A.a + (B.a - A.a) * stg, col: [ca[0] + (cb[0] - ca[0]) * stg, ca[1] + (cb[1] - ca[1]) * stg, ca[2] + (cb[2] - ca[2]) * stg],
    pink: (A.col === PINK ? 1 - stg : 0) + (B.col === PINK ? stg : 0), size: A.size + (B.size - A.size) * stg,
    blur: BLUR[st] + (BLUR[st + 1] - BLUR[st]) * sm(fr), c1: A.col, c2: B.col, stg };
}
/** Depth of field: 0 sharp (the front of the shape) .. 1 soft (the back). */
export function blurAt(depth: number, amount: number) { return Math.max(0, Math.min(1, (depth + .2) * 1.25)) * amount; }
/** On the globe, points thin out towards its edge, where the sphere turns away (otherwise the edge reads as a dark rim). */
export function limbAt(depth: number, ps: number) { return 1 - (1 - sm(ps / .6)) * (1 - Math.max(.08, Math.min(1, Math.abs(depth) * 1.3))); }

/** Everything the renderers need for one frame; the overlay computes it, the worker gets a copy. */
export type FrameState = { ps: number; mx: number; my: number; cx: number; cy: number; R: number; W: number; H: number; dpr: number; mob: boolean;
  still: boolean; px: number; py: number; push: number };
