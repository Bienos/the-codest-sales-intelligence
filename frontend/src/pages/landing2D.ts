/* The landing page's particle field on a 2D canvas, for browsers without WebGL2. Same shapes and timing as the WebGL renderer
   (place() in landingField.ts), with fewer points (3 000, 1 500 on a phone), drawn in batches, one per colour and alpha step,
   instead of one fill colour per point. No depth-of-field dither; the globe's halftone shading is drawn once and reused. */
import { type Field, PALETTE, blurAt, limbAt, place, proj, sm, view } from "./landingField";
import type { GLRenderer } from "./landingGL";

const STEPS = 4;
function bayer8(x: number, y: number) {
  const xy = x ^ y, v = ((xy & 1) << 5) | ((y & 1) << 4) | ((xy & 2) << 2) | ((y & 2) << 1) | ((xy & 4) >> 1) | ((y & 4) >> 2);
  return (v + .5) / 64;
}
/** The globe's dark side as an ordered-dither halftone, in 2 px cells, for a globe of radius R (CSS px). */
function halftone(R: number, dpr: number) {
  const c = document.createElement("canvas"), cell = 2, n = Math.ceil(R * 2 / cell);
  c.width = c.height = Math.round(n * cell * dpr);
  const x = c.getContext("2d")!; x.scale(dpr, dpr); x.fillStyle = "rgba(13,18,76,.085)";
  const L = [-.55, -.6, -.6], ll = Math.hypot(L[0], L[1], L[2]);
  for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) {
    const dx = ((i + .5) * cell - R) / (R * 1.1), dy = ((j + .5) * cell - R) / (R * 1.1), l = Math.hypot(dx, dy);
    if (l >= 1) continue;
    const lam = (dx * L[0] + dy * L[1] - Math.sqrt(1 - l * l) * L[2]) / ll, edge = sm((1 - l) / .1);
    if (bayer8(i & 7, j & 7) < Math.max(0, Math.min(.62, (.2 - lam) * .75)) * edge) x.fillRect(i * cell, j * cell, cell, cell);
  }
  return c;
}

export function create2D(canvas: HTMLCanvasElement, field: Field): GLRenderer | null {
  const ctx = canvas.getContext("2d");
  if (!ctx) return null;
  let W = 1, H = 1, dpr = 1, count = field.n, shade: HTMLCanvasElement | null = null, shadeR = 0;
  const fills = PALETTE.map((c) => Array.from({ length: STEPS }, (_, j) => `rgba(${c[0]},${c[1]},${c[2]},${((j + .5) / STEPS).toFixed(3)})`));
  const bucket = PALETTE.map(() => Array.from({ length: STEPS }, () => [] as number[]));
  const pink: number[] = [];
  const halo = document.createElement("canvas"); halo.width = halo.height = 32;
  { const h = halo.getContext("2d")!, g = h.createRadialGradient(16, 16, 0, 16, 16, 16); g.addColorStop(0, "rgba(242,9,110,.42)"); g.addColorStop(1, "rgba(242,9,110,0)"); h.fillStyle = g; h.fillRect(0, 0, 32, 32); }
  return {
    get n() { return count; },
    lost: () => false,
    setCount(n) { count = Math.max(1, Math.min(field.n, n)); },
    resize(w, h, d) { W = w; H = h; dpr = d; canvas.width = Math.round(w * d); canvas.height = Math.round(h * d); ctx.setTransform(d, 0, 0, d, 0, 0); shade = null; },
    render(t, s) {
      const v = view(t, s.ps, s.mx, s.my, s.still), R = s.R * v.scale, sizeK = s.mob ? .95 : 1;
      ctx.clearRect(0, 0, W, H);
      const core = sm((s.ps - 2.4) / 1.4), g = ctx.createRadialGradient(s.cx, s.cy, 0, s.cx, s.cy, R * 1.6);
      g.addColorStop(0, `rgba(242,9,110,${(.06 + .14 * core).toFixed(3)})`); g.addColorStop(1, "rgba(242,9,110,0)");
      ctx.fillStyle = g; ctx.fillRect(s.cx - R * 1.6, s.cy - R * 1.6, R * 3.2, R * 3.2);
      const globe = 1 - sm(s.ps / .6);
      if (globe > 0) {
        if (!shade || Math.abs(shadeR - s.R) > 2) { shadeR = s.R; shade = halftone(s.R, dpr); }
        ctx.globalAlpha = globe; ctx.drawImage(shade, s.cx - R, s.cy - R, R * 2, R * 2); ctx.globalAlpha = 1;
      }
      for (const row of bucket) for (const b of row) b.length = 0;
      pink.length = 0;
      for (let i = 0; i < count; i++) {
        const P = place(i, field, s.ps, t, s.still);
        if (P.a < .02) continue;
        const q = proj(P.x, P.y, P.z, v.c, s.cx, s.cy, R), dep = (1 - q[2]) / 2, blur = blurAt(q[2], P.blur) * (1 - P.pink);
        let x = q[0], y = q[1];
        if (s.push > 0) { const dx = x - s.px, dy = y - s.py, dl = Math.hypot(dx, dy); if (dl < 120 && dl > .01) { const k = (1 - dl / 120) ** 2 * 28 * s.push / dl; x += dx * k; y += dy * k; } }
        const a = P.a * Math.min(1, .22 + dep * .85) * (1 - blur * .45) * limbAt(q[2], s.ps), size = (1.25 + dep * 2.1) * P.size * sizeK * (1 + blur * 1.8) * .9;
        if (!(a > .01)) continue;                       // far behind (a point falling away): nothing to draw
        const step = Math.min(STEPS - 1, Math.floor(a * STEPS));
        bucket[P.stg < .5 ? P.c1 : P.c2][step].push(x, y, size);
        if (P.pink > .5) pink.push(x, y, size * 3.2, a);
      }
      for (let c = 0; c < bucket.length; c++) for (let j = 0; j < STEPS; j++) {
        const b = bucket[c][j]; if (!b.length) continue;
        ctx.fillStyle = fills[c][j]; ctx.beginPath();
        for (let k = 0; k < b.length; k += 3) ctx.rect(b[k] - b[k + 2] / 2, b[k + 1] - b[k + 2] / 2, b[k + 2], b[k + 2]);
        ctx.fill();
      }
      for (let k = 0; k < pink.length; k += 4) { ctx.globalAlpha = pink[k + 3]; ctx.drawImage(halo, pink[k] - pink[k + 2] / 2, pink[k + 1] - pink[k + 2] / 2, pink[k + 2], pink[k + 2]); }
      ctx.globalAlpha = 1;
    },
  };
}
