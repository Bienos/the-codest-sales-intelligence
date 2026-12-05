/* The landing page's particle field on a 2D canvas, for browsers without WebGL2. Same shapes and timing as the WebGL renderer
   (place() in landingField.ts), with fewer points (3 000, 1 500 on a phone), drawn in batches, one per colour and alpha step,
   instead of one fill colour per point. No depth-of-field dither. */
import { type Field, PALETTE, blurAt, globeDepth, place, proj, sm, view } from "./landingField";
import type { GLRenderer } from "./landingGL";

const STEPS = 4;

export function create2D(canvas: HTMLCanvasElement, field: Field): GLRenderer | null {
  const ctx = canvas.getContext("2d");
  if (!ctx) return null;
  let W = 1, H = 1, count = field.n;
  const fills = PALETTE.map((c) => Array.from({ length: STEPS }, (_, j) => `rgba(${c[0]},${c[1]},${c[2]},${((j + .5) / STEPS).toFixed(3)})`));
  const bucket = PALETTE.map(() => Array.from({ length: STEPS }, () => [] as number[]));
  const pink: number[] = [], ring: number[] = [];
  const halo = document.createElement("canvas"); halo.width = halo.height = 32;
  { const h = halo.getContext("2d")!, g = h.createRadialGradient(16, 16, 0, 16, 16, 16); g.addColorStop(0, "rgba(242,9,110,.42)"); g.addColorStop(1, "rgba(242,9,110,0)"); h.fillStyle = g; h.fillRect(0, 0, 32, 32); }
  return {
    get n() { return count; },
    lost: () => false,
    setCount(n) { count = Math.max(1, Math.min(field.n, n)); },
    resize(w, h, d) { W = w; H = h; canvas.width = Math.round(w * d); canvas.height = Math.round(h * d); ctx.setTransform(d, 0, 0, d, 0, 0); },
    render(t, s) {
      const v = view(t, s.ps, s.mx, s.my, s.still), R = s.R * v.scale, sizeK = s.mob ? .95 : 1, sq = 1 - sm(s.ps / .6), push = s.push * (1 - sq);
      ctx.clearRect(0, 0, W, H);
      const core = sm((s.ps - 2.4) / 1.4), g = ctx.createRadialGradient(s.cx, s.cy, 0, s.cx, s.cy, R * 1.25);
      g.addColorStop(0, `rgba(242,9,110,${(.05 + .14 * core).toFixed(3)})`); g.addColorStop(.45, `rgba(184,125,255,${(.1 + .05 * core).toFixed(3)})`); g.addColorStop(1, "rgba(247,245,252,0)");
      ctx.fillStyle = g; ctx.fillRect(s.cx - R * 1.25, s.cy - R * 1.25, R * 2.5, R * 2.5);
      const edge = s.still ? 0 : Math.max(0, 1 - s.ps / .8); ring.length = 0;
      for (const row of bucket) for (const b of row) b.length = 0;
      pink.length = 0;
      for (let i = 0; i < count; i++) {
        const P = place(i, field, s.ps, t, s.still);
        if (P.a < .02) continue;
        const q = proj(P.x, P.y, P.z, v.c, s.cx, s.cy, R), dep = (1 - q[2]) / 2, blur = blurAt(q[2], P.blur) * (1 - P.pink);
        let x = q[0], y = q[1];
        if (push > 0) { const dx = x - s.px, dy = y - s.py, dl = Math.hypot(dx, dy); if (dl < 120 && dl > .01) { const k = (1 - dl / 120) ** 2 * 28 * push / dl; x += dx * k; y += dy * k; } }
        const gd = globeDepth(dep, sq), a = P.a * gd[0] * (1 - blur * .45), size = (1.25 + dep * 2.1) * P.size * sizeK * (1 + blur * 1.8) * .9 * gd[1];
        if (!(a > .01)) continue;                       // far behind (a point falling away): nothing to draw
        const step = Math.min(STEPS - 1, Math.floor(a * STEPS));
        bucket[P.stg < .5 ? P.c1 : P.c2][step].push(x, y, size);
        if (P.pink > .5 && s.ps > .6) pink.push(x, y, size * 3.2, a);
        if (edge > 0 && i < 3000 && field.globe[i * 4 + 3] > .5 && field.seed[i * 4] < .07 && dep > .55) ring.push(x, y, size);
      }
      for (let c = 0; c < bucket.length; c++) for (let j = 0; j < STEPS; j++) {
        const b = bucket[c][j]; if (!b.length) continue;
        ctx.fillStyle = fills[c][j]; ctx.beginPath();
        for (let k = 0; k < b.length; k += 3) ctx.rect(b[k] - b[k + 2] / 2, b[k + 1] - b[k + 2] / 2, b[k + 2], b[k + 2]);
        ctx.fill();
      }
      for (let k = 0; k < pink.length; k += 4) { ctx.globalAlpha = pink[k + 3]; ctx.drawImage(halo, pink[k] - pink[k + 2] / 2, pink[k + 1] - pink[k + 2] / 2, pink[k + 2], pink[k + 2]); }
      ctx.globalAlpha = 1;
      if (ring.length) {                                // the front signals, edged in white
        ctx.strokeStyle = `rgba(255,255,255,${(.9 * edge).toFixed(3)})`; ctx.lineWidth = 1; ctx.beginPath();
        for (let k = 0; k < ring.length; k += 3) ctx.rect(ring[k] - ring[k + 2] / 2 - .5, ring[k + 1] - ring[k + 2] / 2 - .5, ring[k + 2] + 1, ring[k + 2] + 1);
        ctx.stroke();
      }
    },
  };
}
