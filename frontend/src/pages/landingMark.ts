/* The closing band of the landing page (pages/Landing.tsx): The Codest's official logo (the file, unchanged) on the navy band.
   When the band first comes into view, a few hundred signals drift in and settle into a halo around the logo's box, and then
   the logo fades in. Afterwards a signal now and then travels in from the edge, stops at the halo (never over the logo) and
   dissolves into it as the halo glows. Paused while off screen; with reduced motion, the settled halo and the logo only.
   Returns a cleanup function; the signals named are examples. */
import { tr } from "../locale";
import { TAU, hash, sm } from "./landingField";

export function startMark(cv: HTMLCanvasElement | null): () => void {
  if (!cv) return () => {};
  const ctx = cv.getContext("2d");
  if (!ctx) return () => {};
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const logo = new Image(), LA = 144 / 36;
  let ready = false; logo.onload = () => { ready = true; if (still) draw(9); }; logo.src = "/brand/logo-white.svg";
  const LAB: [string, string, number][] = [[tr("Tender"), tr("London"), 0], [tr("Hiring"), tr("Warsaw"), 1], [tr("New CTO"), "Oslo", 1], [tr("Vendor change"), tr("Vienna"), 1],
    [tr("Tender"), "Berlin", 0], [tr("Hiring"), tr("Stockholm"), 1], [tr("Regulator"), tr("Zurich"), 1], [tr("Funding"), "Bergen", 1]];
  const N = 340, PINK = "242,9,110", LILAC = "201,162,255", WHITE = "236,234,255";
  let W = 1, H = 1, on = false, alive = true, raf = 0, clock = 0, last = -1, next = 3.2, k = 0, glow = 0;
  const chips: { a: number; t0: number; dur: number; L: [string, string, number]; b: number }[] = [];
  const pulses: { a: number; t: number }[] = [];

  // the halo: a rounded square (superellipse) a little larger than the logo, points spread across a soft band around it
  const geom = () => { const lw = Math.min(W * .62, 320), lh = lw / LA; return { lw, lh, hx: lw / 2 + 44, hy: lh / 2 + 48 }; };
  function halo(a: number, off: number): [number, number] {
    const { hx, hy } = geom(), c = Math.cos(a), s = Math.sin(a), e = .5;            // e: 2/n for a superellipse of n = 4
    return [W / 2 + Math.sign(c) * Math.abs(c) ** e * (hx + off), H / 2 + Math.sign(s) * Math.abs(s) ** e * (hy + off)];
  }
  const P = Array.from({ length: N }, (_, i) => ({
    a: hash(i + 101) * TAU, off: (hash(i + 103) + hash(i + 107) - 1) * 18, w: (.02 + hash(i + 109) * .05) * (hash(i + 113) < .5 ? 1 : -1),
    sx: hash(i + 127), sy: hash(i + 131), d: hash(i + 137) * .6, pink: hash(i + 139) < .1, s: 1 + hash(i + 149) * 1.4,
  }));

  function rr(x: number, y: number, w: number, h: number, r: number) {
    ctx!.beginPath(); ctx!.moveTo(x + r, y); ctx!.arcTo(x + w, y, x + w, y + h, r); ctx!.arcTo(x + w, y + h, x, y + h, r); ctx!.arcTo(x, y + h, x, y, r); ctx!.arcTo(x, y, x + w, y, r); ctx!.closePath();
  }
  function build() {
    const dpr = Math.min(innerWidth < 900 ? 1.5 : 2, devicePixelRatio || 1);
    W = cv!.clientWidth; H = cv!.clientHeight; cv!.width = Math.round(W * dpr); cv!.height = Math.round(H * dpr); ctx!.setTransform(dpr, 0, 0, dpr, 0, 0);
    if (still) draw(9);
  }
  function draw(t: number, dt = 0) {
    const c = ctx!, { lw, lh, hx, hy } = geom(), cx = W / 2, cy = H / 2;
    if (!still && t > next) {                       // a new signal every few seconds, from a random edge
      chips.push({ a: hash(t * 3.1) * TAU, t0: t, dur: 3.4 + hash(t * 5.7) * 1.2, L: LAB[k++ % LAB.length], b: (hash(t * 7.3) - .5) * 70 });
      next = t + 2.4 + hash(t * 9.1) * 1.4;
    }
    glow *= still ? 0 : Math.pow(.97, dt * 60);
    c.clearRect(0, 0, W, H);
    // the glow behind the logo, stronger each time a signal lands
    const g = c.createRadialGradient(cx, cy, 0, cx, cy, hx * 1.25);
    g.addColorStop(0, `rgba(${PINK},${(.1 + .22 * glow).toFixed(3)})`); g.addColorStop(.6, `rgba(${PINK},${(.03 + .06 * glow).toFixed(3)})`); g.addColorStop(1, `rgba(${PINK},0)`);
    c.fillStyle = g; c.fillRect(0, 0, W, H);
    // the halo: every point drifts in from where it started and settles on the band, then keeps slowly moving along it
    const settle = (i: number) => still ? 1 : 1 - Math.pow(1 - sm((t - P[i].d) / 1.6), 3);
    let done = 1;
    for (const pink of [false, true]) {
      c.fillStyle = `rgba(${pink ? PINK : WHITE},${pink ? .9 : .6})`; c.beginPath();
      for (let i = 0; i < N; i++) {
        const p = P[i]; if (p.pink !== pink) continue;
        const e = settle(i); done = Math.min(done, e);
        let bright = 0; for (const q of pulses) { const da = Math.abs(((p.a - q.a + Math.PI * 3) % TAU) - Math.PI); bright = Math.max(bright, (1 - sm((t - q.t) / 1.2)) * (1 - sm(da / .5))); }
        const [hx0, hy0] = halo(p.a + (still ? 0 : p.w * t), p.off * (1 - bright * .5));
        const x = p.sx * W + (hx0 - p.sx * W) * e, y = p.sy * H + (hy0 - p.sy * H) * e, s = p.s * (1 + bright * .8);
        c.rect(x - s / 2, y - s / 2, s, s);
      }
      c.fill();
    }
    // viewfinder corners on the halo once it has formed: the Revenue Intelligence motif
    const ck = sm((done - .6) / .4);
    if (ck > 0) {
      const arm = 16, x0 = cx - hx - 22, x1 = cx + hx + 22, y0 = cy - hy - 22, y1 = cy + hy + 22;
      c.strokeStyle = `rgba(${WHITE},${(.35 * ck).toFixed(3)})`; c.lineWidth = 1.5; c.lineCap = "round"; c.beginPath();
      for (const [x, y, dx, dy] of [[x0, y0, 1, 1], [x1, y0, -1, 1], [x1, y1, -1, -1], [x0, y1, 1, -1]]) { c.moveTo(x, y + dy * arm); c.lineTo(x, y); c.lineTo(x + dx * arm, y); }
      c.stroke(); c.lineCap = "butt";
    }
    // the signals on their way in: each stops at the halo, outside the logo, and dissolves there
    c.font = '600 12px "Inter Tight",sans-serif';
    for (let j = chips.length - 1; j >= 0; j--) {
      const ch = chips[j], u = (t - ch.t0) / ch.dur;
      if (u >= 1) { chips.splice(j, 1); glow = Math.min(1, glow + .45); pulses.push({ a: ch.a, t }); continue; }
      const ca = Math.cos(ch.a), sa = Math.sin(ch.a), x0 = cx + ca * (W / 2 - 40), y0 = cy + sa * (H / 2 - 24), [ex, ey] = halo(ch.a, 34);
      const e = sm(u), mx = (x0 + ex) / 2 - sa * ch.b, my = (y0 + ey) / 2 + ca * ch.b * .5;
      let x = (1 - e) ** 2 * x0 + 2 * (1 - e) * e * mx + e * e * ex, y = (1 - e) ** 2 * y0 + 2 * (1 - e) * e * my + e * e * ey;
      const sc = 1 - sm((u - .7) / .3) * .5, a = sm(u / .15) * (1 - sm((u - .72) / .28)), txt = ch.L[0] + " · " + ch.L[1], tw = c.measureText(txt).width + 26;
      x = Math.max(tw * sc / 2 + 4, Math.min(W - tw * sc / 2 - 4, x)); y = Math.max(16, Math.min(H - 16, y));
      c.save(); c.translate(x, y); c.scale(sc, sc);
      c.fillStyle = `rgba(255,255,255,${(.1 * a).toFixed(3)})`; rr(-tw / 2, -12, tw, 24, 12); c.fill();
      c.strokeStyle = `rgba(255,255,255,${(.24 * a).toFixed(3)})`; c.lineWidth = 1; c.stroke();
      c.fillStyle = `rgba(${ch.L[2] ? LILAC : PINK},${a.toFixed(3)})`; c.beginPath(); c.arc(-tw / 2 + 13, 0, 3, 0, TAU); c.fill();
      c.fillStyle = `rgba(255,255,255,${(.92 * a).toFixed(3)})`; c.fillText(txt, -tw / 2 + 21, 4); c.restore();
    }
    while (pulses.length && t - pulses[0].t > 1.2) pulses.shift();
    // the logo, as the file is, fading in once the halo has formed
    const la = still ? 1 : sm((t - 1.3) / .9);
    if (ready && la > 0) { c.globalAlpha = la; c.drawImage(logo, cx - lw / 2, cy - lh / 2, lw, lh); c.globalAlpha = 1; }
  }
  function frame(now: number) {          // the band's own clock runs only while it is on screen, so the halo forms in view
    if (!alive || !on) return;
    const dt = last < 0 ? 0 : Math.min(.1, (now - last) / 1000); last = now; clock += dt;
    draw(clock, dt);
    raf = requestAnimationFrame(frame);
  }
  const io = new IntersectionObserver((es) => {
    const v = es[0].isIntersecting;
    if (v && !on && !still) { on = true; raf = requestAnimationFrame(frame); }
    else if (!v && on) { on = false; last = -1; cancelAnimationFrame(raf); }
  }, { threshold: .15 });
  io.observe(cv);
  addEventListener("resize", build); build();
  return () => { alive = false; cancelAnimationFrame(raf); io.disconnect(); removeEventListener("resize", build); };
}
