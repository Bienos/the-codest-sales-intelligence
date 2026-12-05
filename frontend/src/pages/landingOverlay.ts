/* The labelled layer over the landing page's particle field (landingField.ts): a 2D canvas drawn on the page, because text and a
   few crisp shapes are sharper here than as particles. Its labels are tied to real points, worked out the way the renderers place
   them, so a tag sits on its city and a quote on its bead whichever renderer draws the points.
     signals    a scan band that reads the globe, tags on a few signals, flares as fresh ones light up and pulses into the
                centre (the legend is HTML)
     proof      the sieve, a plane the unquoted points fall through; a quote decodes letter by letter beside its bead
     context    filaments tie each programme's signals to its centre; only the hot programme and one other are named
     selection  seven gate planes that flash as they stop points, the gates' names, the pool of what got through
     action     a bloom as the passers condense, and the Revenue Intelligence mark, drawn crisp
   All names and numbers are examples. */
import { tr } from "../locale";
import { type Field, type FrameState, PALETTE, TAU, TYPES, fun, popAt, funR, funY, hash, makeField, place, proj, seedOf, sm, view } from "./landingField";

const MONO = '500 10px "JetBrains Mono",ui-monospace,monospace';
const INK = "13,18,76", PINK = "242,9,110", LILAC = "138,96,222";
const C = (rgb: string, a: number) => `rgba(${rgb},${Math.max(0, Math.min(1, a)).toFixed(3)})`;
type Box = [number, number, number, number];
const hits = (b: Box, list: Box[]) => list.some((o) => b[0] < o[0] + o[2] + 6 && o[0] < b[0] + b[2] + 6 && b[1] < o[1] + o[3] + 4 && o[1] < b[1] + b[3] + 4);

export type Overlay = { resize(W: number, H: number, dpr: number): void; draw(t: number, dt: number, s: FrameState): void };

export function createOverlay(cv: HTMLCanvasElement, legend: HTMLElement | null): Overlay {
  const ctx = cv.getContext("2d")!;
  let W = 1, H = 1;
  // the globe's points as the renderers place them (3 000, 1 500 on a phone); every index used below is under 1 500
  const fields: Record<number, Field> = {};
  const fieldFor = (m: number) => fields[m] ??= makeField(m, m);
  let field = fieldFor(1500);

  // signals: tags on a few of the globe's signals, where they were read; flares as fresh ones light up; pulses into the centre
  const TAGS = ["TENDER · LONDON", "NEWSROOM · VIENNA", "JOB ADS · WARSAW", "REGULATOR · OSLO", "TRADE NEWS · BERLIN", "FUNDING · BERGEN"];
  const TAG_I: number[] = [];
  for (let i = 0; i < 3000 && TAG_I.length < 40; i++) { const sd = seedOf(i); if (sd[0] < .035 && sd[2] > .5) TAG_I.push(i); }
  const tagI = TAG_I.filter((_, j) => j % 6 === 0);
  const SIGS: number[] = [];
  for (let i = 0; i < 3000; i++) if (seedOf(i)[0] < .07) SIGS.push(i);
  const TYPE_NAMES = [tr("Tender"), tr("Hiring"), tr("Funding"), tr("New leadership")];
  const FLARE_CITIES = [tr("London"), tr("Vienna"), tr("Warsaw"), "Oslo", "Berlin", "Bergen", tr("Zurich"), tr("Stockholm")];
  const rgbOf = (i: number) => PALETTE[TYPES[Math.floor(field.seed[i * 4 + 1] * 4) % 4]].join(",");
  const typeName = (i: number) => TYPE_NAMES[Math.floor(field.seed[i * 4 + 1] * 4) % 4];
  let flares: { i: number; t: number; city: string }[] = [], pulses: { x: number; y: number; t: number; b: number; hit?: boolean }[] = [], shock = 0;
  // proof: what a quote at the source looks like, and the beads on the ring that can carry one
  const QUOTES = [[tr("“…has selected a new core banking platform…”"), "NEWSROOM · " + tr("Vienna").toUpperCase()], [tr("“…we are hiring 12 Java engineers…”"), tr("JOB ADS") + " · " + tr("Warsaw").toUpperCase()],
    [tr("“…appoints a new Chief Technology Officer…”"), "TRADE NEWS · OSLO"], [tr("“…invites tenders for a data platform…”"), tr("TENDER") + " · " + tr("London").toUpperCase()]];
  const beads: number[] = [];
  for (let i = 0; i < 1500 && beads.length < 48; i++) { const r = field.seed[i * 4], q = field.seed[i * 4 + 2]; if (r > .2 && r < .3 && Math.abs(q - .5) < .2) beads.push(i); }
  const slots: { i: number; t0: number; n: number }[] = [];
  const GLYPHS = "01/<>_#*+";
  // context: the programmes and up to ten of each one's signals
  const PROG = ["BANK AG · CORE", "PAY AS · MIGRATION", "INSURANCE · CLOUD", "FINTECH · HIRING", "AGENCY · TENDER", "BANK SA · DATA", "LEASING · RENEWAL"];
  const members: number[][] = PROG.map(() => []);
  for (let i = 0; i < 1500; i++) { const cl = field.seed[i * 4 + 3]; if (field.seed[i * 4] < .066 && members[cl].length < 10) members[cl].push(i); }
  // selection: the gates, and enough of the funnel's points to know when a gate stops one
  const GATES = [tr("ACCOUNT"), tr("INITIATIVE"), tr("ENGINEERING"), tr("DEMAND"), tr("ACCESS"), tr("BUYER"), tr("DELIVERY")];
  const funnel: number[] = [];
  for (let i = 0; i < 1500 && funnel.length < 240; i++) { const s = seedOf(i); if (s[0] < .066) funnel.push(s[0], s[1], s[2]); }   // 80: a gate flashes every few seconds
  const lit = [0, 0, 0, 0, 0, 0, 0];
  let burst = 0;

  function rrect(x: number, y: number, w: number, h: number, r: number) {
    ctx.beginPath(); ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r); ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
  }
  // viewfinder corners, the motif of the Revenue Intelligence mark
  function corners(x: number, y: number, s: number, arm: number, lw: number, clr: string) {
    ctx.strokeStyle = clr; ctx.lineWidth = lw; ctx.lineCap = "round"; ctx.lineJoin = "round"; ctx.beginPath();
    for (const [dx, dy] of [[-1, -1], [1, -1], [1, 1], [-1, 1]]) { const X = x + dx * s, Y = y + dy * s; ctx.moveTo(X, Y - dy * arm); ctx.lineTo(X, Y); ctx.lineTo(X - dx * arm, Y); }
    ctx.stroke(); ctx.lineCap = "butt";
  }
  // a label: white, a hairline border, a coloured bar at the left; x is its left edge, y its middle
  function pill(txt: string, x: number, y: number, a: number, bar: string): Box {
    ctx.font = MONO; const w = ctx.measureText(txt).width + 22, b: Box = [x, y - 11, w, 22];
    ctx.fillStyle = C("255,255,255", .95 * a); rrect(b[0], b[1], w, 22, 5); ctx.fill(); ctx.strokeStyle = C(INK, .14 * a); ctx.lineWidth = 1; ctx.stroke();
    ctx.fillStyle = C(bar, a); ctx.fillRect(x + 7, y - 4, 3, 8); ctx.fillStyle = C(INK, a); ctx.fillText(txt, x + 15, y + 3.5);
    return b;
  }
  // the signal dot: a filled dot in a thin ring, the same mark as in the cards below
  function dot(x: number, y: number, rgb: string, a: number) {
    ctx.fillStyle = C(rgb, a); ctx.beginPath(); ctx.arc(x, y, 3, 0, TAU); ctx.fill();
    ctx.strokeStyle = C(rgb, .45 * a); ctx.lineWidth = 1; ctx.beginPath(); ctx.arc(x, y, 7, 0, TAU); ctx.stroke();
  }
  function ellipse(rad: number, y: number, c: [number, number, number, number], cx: number, cy: number, R: number, n = 64) {
    ctx.beginPath();
    for (let k = 0; k <= n; k++) { const an = k / n * TAU, q = proj(Math.cos(an) * rad, y, Math.sin(an) * rad, c, cx, cy, R); k ? ctx.lineTo(q[0], q[1]) : ctx.moveTo(q[0], q[1]); }
    ctx.closePath();
  }

  return {
    resize(w, h, dpr) { W = w; H = h; cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); ctx.setTransform(dpr, 0, 0, dpr, 0, 0); },
    draw(t, dt, s) {
      const { ps, cx, cy, mob, still } = s, v = view(t, ps, s.mx, s.my, still), R = s.R * v.scale, c = v.c;
      const GUT = Math.max(24, (W - 1200) / 2), minX = mob ? 8 : GUT + (W - 2 * GUT) * .5;
      ctx.clearRect(0, 0, W, H);
      ctx.textAlign = "start";

      /* ---- signals ---- */
      field = fieldFor(mob ? 1500 : 3000);
      const sa = 1 - sm(ps / .45);
      if (legend) {
        legend.style.opacity = String(sa); legend.style.visibility = sa > .01 ? "" : "hidden";
        legend.style.transform = `translate(${Math.round(cx)}px,${Math.round(cy + R + 34)}px) translateX(-50%)`;
      }
      if (ps < .9) {                                           // five latitudes and four meridians, faint, stronger at the front
        const la = (1 - ps / .9) * .12, back = new Path2D(), fore = new Path2D();
        const line = (f: (an: number) => [number, number, number]) => {
          let prev: [number, number, number, number] | null = null;
          for (let k = 0; k <= 72; k++) {
            const p = f(k / 72 * TAU), q = proj(p[0], p[1], p[2], c, cx, cy, R);
            if (prev) { const path = prev[2] + q[2] < 0 ? fore : back; path.moveTo(prev[0], prev[1]); path.lineTo(q[0], q[1]); }
            prev = q;
          }
        };
        for (let L = -2; L <= 2; L++) { const yy = L * .38, rad = Math.sqrt(1 - yy * yy); line((an) => [Math.cos(an) * rad, yy, Math.sin(an) * rad]); }
        for (let m = 0; m < 4; m++) { const lo = m / 4 * Math.PI; line((an) => [Math.cos(an) * Math.cos(lo), Math.sin(an), Math.cos(an) * Math.sin(lo)]); }
        ctx.lineWidth = 1; ctx.strokeStyle = C(INK, la * .35); ctx.stroke(back); ctx.strokeStyle = C(INK, la * .75); ctx.stroke(fore);
      }
      const taken: Box[] = [];                                 // labels already placed this frame
      const front: number[] = [];                              // the signals facing us, for flares and pulses: x, y, index
      if (ps < .8 && !still) for (const i of SIGS) {
        if (i >= field.n) break;
        const P = place(i, field, ps, t, still), q = proj(P.x, P.y, P.z, c, cx, cy, R);
        if ((1 - q[2]) / 2 > .5) {
          front.push(q[0], q[1], i);
          const u = popAt(field.seed[i * 4 + 2], t);           // arriving now: a ring in its colour opens around it
          if (u < 1) { const rr = 6 + u * 22; ctx.strokeStyle = C(rgbOf(i), (1 - u) * .8 * (1 - ps / .8)); ctx.lineWidth = 1.5; ctx.strokeRect(q[0] - rr / 2, q[1] - rr / 2, rr, rr); }
        }
      }
      // hover: the signal under the pointer shows what it is, as a flare does
      let hover = -1;
      if (!mob && s.push > .05 && front.length) {
        let best = 14 * 14;
        for (let k = 0; k < front.length; k += 3) { const dx = front[k] - s.px, dy = front[k + 1] - s.py, d = dx * dx + dy * dy; if (d < best) { best = d; hover = k; } }
      }
      if (hover >= 0) {
        const x = front[hover], y = front[hover + 1], i = front[hover + 2], rgb = rgbOf(i), a = Math.min(1, s.push * 1.5) * (1 - ps / .8);
        ctx.strokeStyle = C(rgb, a); ctx.lineWidth = 1.5; ctx.strokeRect(x - 7, y - 7, 14, 14);
        ctx.font = '600 11px "Inter Tight",sans-serif';
        const txt = `${typeName(i)} · ${FLARE_CITIES[i % FLARE_CITIES.length]}`, w = ctx.measureText(txt).width + 22;
        let lx = x + 16; const ly = Math.max(84, y - 30); if (lx + w > W - 8) lx = x - 16 - w;
        ctx.fillStyle = C("255,255,255", .97 * a); ctx.fillRect(lx, ly, w, 22); ctx.fillStyle = C(rgb, a); ctx.fillRect(lx, ly, 4, 22);
        ctx.fillStyle = C(INK, a); ctx.fillText(txt, lx + 12, ly + 15);
        ctx.strokeStyle = C(rgb, .6 * a); ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(lx < x ? lx + w : lx, ly + 11); ctx.stroke();
        taken.push([lx, ly, w, 22]);
      }
      if (sa > 0 && !mob) {
        if (!still) {                                          // the scan: a band that sweeps the globe, reading it
          const y = cy + R * Math.sin(t * .55) * 1.02, g = ctx.createLinearGradient(0, y - 26, 0, y + 26);
          g.addColorStop(0, C(PINK, 0)); g.addColorStop(.5, C(PINK, .1 * sa)); g.addColorStop(1, C(PINK, 0));
          ctx.fillStyle = g; ctx.fillRect(cx - R * 1.15, y - 26, R * 2.3, 52); ctx.fillStyle = C(PINK, .3 * sa); ctx.fillRect(cx - R * 1.15, y, R * 2.3, 1);
          ctx.font = MONO; ctx.textAlign = "right";
          ctx.fillText(`${tr("READING")} · ${(4812 - Math.round((Math.sin(t * .55) + 1) * 600)).toLocaleString("en")} ${tr("EVENTS")}`, cx + R * 1.15, y - 8);
          ctx.textAlign = "start";
        }
        const shown = taken;                                   // where a few signals were read: a tag on the point, if it faces us
        ctx.font = MONO;
        for (let j = 0; j < tagI.length && shown.length < 6; j++) {
          const P = place(tagI[j], field, ps, t, still), q = proj(P.x, P.y, P.z, c, cx, cy, R);
          if (q[2] > -.15) continue;
          const a = sa * sm((-q[2] - .15) / .2), txt = TAGS[j % TAGS.length], w = ctx.measureText(txt).width + 14;
          let lx = q[0] + (q[0] > cx ? 34 : -34), bx = q[0] > cx ? lx : lx - w;
          const ly = q[1] - 22;
          if (bx + w > W - 8) { lx = q[0] - 34; bx = lx - w; } else if (bx < 8) { lx = q[0] + 34; bx = lx; }
          const box: Box = [bx, ly - 10, w, 18];
          if (hits(box, shown)) continue;
          shown.push(box);
          ctx.strokeStyle = C(PINK, .6 * a); ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(q[0], q[1]); ctx.lineTo(lx, ly); ctx.stroke();
          ctx.fillStyle = C("255,255,255", .92 * a); ctx.fillRect(bx, ly - 10, w, 18); ctx.strokeStyle = C(INK, .15 * a); ctx.strokeRect(bx + .5, ly - 9.5, w - 1, 17);
          ctx.fillStyle = C(INK, a); ctx.fillText(txt, bx + 7, ly + 3); ctx.fillStyle = C(PINK, a); ctx.fillRect(q[0] - 3, q[1] - 3, 6, 6);
        }
      }
      if (ps < .8 && !still) {
        const fa = 1 - ps / .8;
        // flares: a fresh signal lights up with its type and place, so the dots read as real events
        if (front.length && flares.length < (mob ? 2 : 4) && Math.random() < .07 * dt * 60) {
          const k = Math.floor(Math.random() * front.length / 3) * 3; flares.push({ i: front[k + 2], t: 0, city: FLARE_CITIES[front[k + 2] % FLARE_CITIES.length] });   // a signal always names the same city
        }
        ctx.font = '600 11px "Inter Tight",sans-serif';
        for (const f of flares) {
          f.t += dt;
          if (hover >= 0 && f.i === front[hover + 2]) continue;   // the pointer is already reading this one
          const P = place(f.i, field, ps, t, still), q = proj(P.x, P.y, P.z, c, cx, cy, R), rgb = rgbOf(f.i);
          const k = Math.min(1, f.t / .25) * Math.max(0, Math.min(1, (3.2 - f.t) / .5)) * fa * sm((-q[2] + .1) / .3);
          if (k <= 0) continue;
          const ph = (f.t * 1.4) % 1, rr = 6 + ph * 22;
          ctx.strokeStyle = C(rgb, k * (1 - ph)); ctx.lineWidth = 1.5; ctx.strokeRect(q[0] - rr / 2, q[1] - rr / 2, rr, rr);
          const txt = `${typeName(f.i)} · ${f.city}`, w = ctx.measureText(txt).width + 22;
          let lx = q[0] + 14, ly = q[1] - 26;
          if (lx + w > W - 8) lx = q[0] - 14 - w;
          lx = Math.max(8, lx); ly = Math.max(mob ? 64 : 8, ly); if (mob && ly > cy + R * .9) ly = cy + R * .9;
          let box: Box = [lx, ly, w, 22];
          for (let n = 0; n < 3 && hits(box, taken); n++) { ly += ly > cy ? -28 : 28; box = [lx, ly, w, 22]; }
          if (hits(box, taken)) continue;                       // no room: this one stays a dot
          taken.push(box);
          ctx.fillStyle = C("255,255,255", .96 * k); ctx.fillRect(lx, ly, w, 22); ctx.fillStyle = C(rgb, k); ctx.fillRect(lx, ly, 4, 22);
          ctx.fillStyle = C(INK, k); ctx.fillText(txt, lx + 12, ly + 15);
          ctx.strokeStyle = C(rgb, .6 * k); ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(q[0], q[1]); ctx.lineTo(lx < q[0] ? lx + w : lx, ly + 11); ctx.stroke();
        }
        flares = flares.filter((f) => f.t < 3.2);
        // pulses: a signal travels from a lit dot into the centre, leaving a fading line; the centre answers
        if (front.length && pulses.length < (mob ? 3 : 6) && Math.random() < .05 * dt * 60) {
          const k = Math.floor(Math.random() * front.length / 3) * 3; pulses.push({ x: front[k], y: front[k + 1], t: 0, b: (Math.random() - .5) * R * .7 });
        }
        for (const p of pulses) {
          p.t += dt * .7;
          const u = Math.min(1, p.t), mxp = (p.x + cx) / 2 + p.b, myp = (p.y + cy) / 2 - p.b * .35;
          const at = (v: number): [number, number] => [(1 - v) * (1 - v) * p.x + 2 * (1 - v) * v * mxp + v * v * cx, (1 - v) * (1 - v) * p.y + 2 * (1 - v) * v * myp + v * v * cy];
          ctx.beginPath();
          for (let k = 0; k <= 24; k++) { const v0 = Math.max(0, u - .35), q = at(v0 + (u - v0) * k / 24); k ? ctx.lineTo(q[0], q[1]) : ctx.moveTo(q[0], q[1]); }
          const g = ctx.createLinearGradient(p.x, p.y, cx, cy); g.addColorStop(0, C(PINK, 0)); g.addColorStop(1, C(PINK, .55 * fa * (1 - Math.max(0, p.t - 1) * 3)));
          ctx.strokeStyle = g; ctx.lineWidth = 1.4; ctx.stroke();
          const h = at(u); ctx.fillStyle = C(PINK, fa); ctx.fillRect(h[0] - 2.5, h[1] - 2.5, 5, 5);
          if (p.t >= 1 && !p.hit) { p.hit = true; shock = Math.max(shock, .5); }
        }
        pulses = pulses.filter((p) => p.t < 1.3);
        shock *= Math.pow(.94, dt * 60);
        if (shock > .02) { const sr = 8 + (1 - shock) * 40; ctx.strokeStyle = C(PINK, shock * .8); ctx.lineWidth = 1.5; ctx.strokeRect(cx - sr / 2, cy - sr / 2, sr, sr); }
      } else { flares = []; pulses = []; shock = 0; }

      /* ---- proof ---- */
      const e1 = Math.max(0, 1 - Math.abs(ps - 1) * 1.6);
      if (e1 > 0) {
        // the sieve: a plane under the ring of quoted beads, holes and all; what has no quote falls through it
        ellipse(1.1, .05, c, cx, cy, R); ctx.fillStyle = C(LILAC, .035 * e1); ctx.fill(); ctx.strokeStyle = C(INK, .1 * e1); ctx.lineWidth = 1; ctx.stroke();
        ctx.setLineDash([1.5, 6]);
        for (const rad of [.5, .8]) { ellipse(rad, .05, c, cx, cy, R, 48); ctx.strokeStyle = C(INK, .09 * e1); ctx.stroke(); }
        ctx.beginPath();
        for (let k = 0; k < 16; k++) { const an = k / 16 * TAU, a0 = proj(Math.cos(an) * .5, .05, Math.sin(an) * .5, c, cx, cy, R), a1 = proj(Math.cos(an) * 1.1, .05, Math.sin(an) * 1.1, c, cx, cy, R); ctx.moveTo(a0[0], a0[1]); ctx.lineTo(a1[0], a1[1]); }
        ctx.strokeStyle = C(INK, .06 * e1); ctx.stroke(); ctx.setLineDash([]);
        ellipse(.98, 0, c, cx, cy, R); ctx.strokeStyle = C(LILAC, .25 * e1); ctx.stroke();
        // a few beads show the sentence they were quoted from, decoding letter by letter
        if (e1 > .3 && !still) {
          const qa = sm((e1 - .3) / .5);
          for (let j = 0; j < (mob ? 1 : 2); j++) {
            let sl = slots[j];
            if (!sl || t - sl.t0 > 4.6) {
              let best = -1;
              for (let tries = 0; tries < 16; tries++) {
                const ci = beads[Math.floor(hash(t * 7 + tries * 13 + j) * beads.length)], P = place(ci, field, ps, t, still), q = proj(P.x, P.y, P.z, c, cx, cy, R);
                if (q[2] < -.2 && (j === 0 ? q[0] < cx : q[0] >= cx)) { best = ci; break; }
              }
              slots[j] = sl = { i: best, t0: best < 0 ? t - 4.1 : t - (sl ? 0 : j * 1.6), n: ((sl ? sl.n : j) + 2) % QUOTES.length };
            }
            if (sl.i < 0) continue;
            const P = place(sl.i, field, ps, t, still), q = proj(P.x, P.y, P.z, c, cx, cy, R), life = t - sl.t0;
            const k = Math.min(1, life / .4) * Math.max(0, Math.min(1, (4.6 - life) / .5)) * qa * sm((-q[2] + .1) / .2);
            if (k <= 0) continue;
            const [text, src] = QUOTES[sl.n];
            ctx.font = 'italic 17px "Instrument Serif",Georgia,serif'; const w1 = ctx.measureText(text).width;
            ctx.font = MONO; const w2 = ctx.measureText("✓ " + src).width;
            const tw = Math.max(w1, w2) + 30, th = 52, up = q[1] < cy;
            let lx = q[0] + (q[0] < cx ? -tw - 18 : 18), ly = q[1] + (up ? -th - 22 : 22);
            lx = Math.max(minX, Math.min(W - (mob ? 8 : 64) - tw, lx)); ly = Math.max(mob ? 64 : 84, Math.min(H - th - 12, ly));
            ctx.strokeStyle = C(PINK, .5 * k); ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(q[0], q[1]); ctx.lineTo(lx + (q[0] < lx + tw / 2 ? 0 : tw), ly + th / 2); ctx.stroke();
            dot(q[0], q[1], PINK, k);
            ctx.fillStyle = C(INK, .05 * k); rrect(lx + 3, ly + 5, tw, th, 8); ctx.fill();
            ctx.fillStyle = C("255,255,255", .97 * k); rrect(lx, ly, tw, th, 8); ctx.fill(); ctx.strokeStyle = C(INK, .12 * k); ctx.stroke();
            ctx.fillStyle = C(PINK, k); ctx.fillRect(lx, ly + 11, 3, th - 22);
            const n = Math.max(0, Math.floor((life - .35) * 36)), shown = text.slice(0, n);
            let tail = ""; for (let m = n; m < Math.min(text.length, n + 3); m++) tail += text[m] === " " ? " " : GLYPHS[Math.floor(hash(Math.floor(t * 18) + m * 7) * GLYPHS.length)];
            ctx.font = 'italic 17px "Instrument Serif",Georgia,serif'; ctx.fillStyle = C(INK, k); ctx.fillText(shown, lx + 15, ly + 23);
            if (tail) { const x0 = lx + 15 + ctx.measureText(shown).width; ctx.font = MONO; ctx.fillStyle = C(PINK, .8 * k); ctx.fillText(tail, x0, ly + 22); }
            if (n >= text.length) { ctx.font = MONO; ctx.fillStyle = C(PINK, k); ctx.fillText("✓", lx + 15, ly + 41); ctx.fillStyle = C("118,122,168", k); ctx.fillText(src, lx + 15 + ctx.measureText("✓ ").width, ly + 41); }
          }
        }
      }

      /* ---- context ---- */
      const e2 = Math.max(0, 1 - Math.abs(ps - 2) * 1.6);
      if (e2 > 0) {
        const ke = sm((e2 - .15) / .6), named = 1 + Math.floor((still ? 0 : t) / 3.4) % 6, boxes: Box[] = [];
        const knots = PROG.map((_, ci) => { const ca = ci / 7 * TAU + t * .07; return { ci, q: proj(Math.cos(ca) * .82, 0, Math.sin(ca) * .82, c, cx, cy, R) }; });
        for (const { ci, q: qc } of knots) {               // filaments: each signal tied to its programme's centre, gently curved
          const dep = (1 - qc[2]) / 2, hot = ci === 0, a = ke * (.25 + .75 * dep);
          ctx.beginPath();
          for (const i of members[ci]) {
            const P = place(i, field, ps, t, still), q = proj(P.x, P.y, P.z, c, cx, cy, R), mx = (q[0] + qc[0]) / 2, my = (q[1] + qc[1]) / 2, bend = (hash(i + 51) - .5) * .9;
            ctx.moveTo(qc[0], qc[1]); ctx.quadraticCurveTo(mx - (q[1] - qc[1]) * bend, my + (q[0] - qc[0]) * bend, q[0], q[1]);
          }
          ctx.strokeStyle = hot ? C(PINK, .35 * a) : C(INK, .14 * a); ctx.lineWidth = 1; ctx.stroke();
        }
        for (const ci of [named, 0]) {                     // only two are named: the hot one, and one more that changes
          const qc = knots[ci].q, hot = ci === 0, dep = (1 - qc[2]) / 2, a = ke * (.35 + .65 * dep) * (hot ? 1 : sm(((still ? 1.7 : t) % 3.4) / .4) * sm((3.4 - (still ? 1.7 : t) % 3.4) / .4));
          if (a <= .01) continue;
          const sz = R * (hot ? .18 : .14) * qc[3];
          corners(qc[0], qc[1], sz, sz * .42, hot ? 2 : 1.5, hot ? C(PINK, .85 * a) : C(INK, .7 * a));
          const lab = PROG[ci] + (hot ? " · 3 " + tr("SIGNALS") : ""); ctx.font = MONO;
          const w = ctx.measureText(lab).width + 22, lx = Math.max(minX, Math.min(W - 8 - w, qc[0] - w / 2)), b: Box = [lx, qc[1] + sz + 8, w, 22];
          if (!hits(b, boxes)) { boxes.push(b); pill(lab, lx, qc[1] + sz + 19, a, hot ? PINK : LILAC); }
        }
      }

      /* ---- selection ---- */
      const e3 = Math.max(0, 1 - Math.abs(ps - 3) * 1.4);
      if (e3 > 0) {
        const ke = sm((e3 - .1) / .6), cnt = [0, 0, 0, 0, 0, 0, 0];
        if (!still) for (let j = 0; j < funnel.length; j += 3) { const f = fun(funnel[j], funnel[j + 1], funnel[j + 2], t); if (f[4] === 1 && f[3] > .9) cnt[f[5] - 1]++; }
        const up = 1 - Math.pow(.6, dt * 60), down = 1 - Math.pow(.94, dt * 60);
        ctx.font = MONO; ctx.textAlign = "right";
        for (let g = 1; g <= 7; g++) {
          const u = g / 8, to = cnt[g - 1] ? 1 : 0; lit[g - 1] += (to - lit[g - 1]) * (to > lit[g - 1] ? up : down); const L = lit[g - 1];
          // the gate: a plane across the funnel; it flashes pink as it stops a point
          ellipse(funR(u), funY(u), c, cx, cy, R, 48);
          ctx.fillStyle = L > .02 ? C(PINK, .1 * L * ke) : C(INK, .025 * ke); ctx.fill();
          ctx.strokeStyle = L > .02 ? C(PINK, (.25 + .5 * L) * ke) : C(INK, .16 * ke); ctx.lineWidth = 1 + L * .6; ctx.stroke();
          const qg = proj(0, funY(u), 0, c, cx, cy, R), lx = qg[0] - funR(u) * R * qg[3] - 16;
          ctx.fillStyle = C(INK, (.5 + .5 * L) * ke); ctx.fillText(mob ? "G" + g : "G" + g + " · " + GATES[g - 1], lx, qg[1] + 3.5);
        }
        ctx.textAlign = "start";
        const qs = proj(0, funY(.9) + .2, 0, c, cx, cy, R), pg = ctx.createRadialGradient(qs[0], qs[1], 0, qs[0], qs[1], R * .22);
        pg.addColorStop(0, C(PINK, .3 * ke)); pg.addColorStop(1, C(PINK, 0)); ctx.fillStyle = pg; ctx.fillRect(qs[0] - R * .3, qs[1] - R * .3, R * .6, R * .6);
        if (ps < 3.4) { ctx.textAlign = "center"; ctx.fillStyle = C(PINK, ke * sm((3.4 - ps) / .3)); ctx.fillText(tr("PASSED ALL SEVEN"), qs[0], qs[1] + R * .2 + 14); ctx.textAlign = "start"; }
      }

      /* ---- action ---- */
      if (ps > 3.55 && !burst) burst = t || .001; if (ps < 3.3) burst = 0;
      if (burst && !still && t - burst < 1.4) {          // the moment it becomes one step: a single bloom
        const k = (t - burst) / 1.4, g = ctx.createRadialGradient(cx, cy, 0, cx, cy, R * (.3 + k * 1.1));
        g.addColorStop(0, C("255,255,255", (1 - k) * .8)); g.addColorStop(.4, C(PINK, (1 - k) * .3)); g.addColorStop(1, C(PINK, 0));
        ctx.fillStyle = g; ctx.fillRect(cx - R * 1.5, cy - R * 1.5, R * 3, R * 3);
      }
      const oneK = sm((ps - 3.25) / .65);
      if (oneK > 0) {
        const ob = oneK < 1 ? 1 + Math.sin(oneK * Math.PI) * .18 : 1, S = R * .26 * oneK * ob, un = S / 20;
        const g = ctx.createRadialGradient(cx, cy, 0, cx, cy, S * 2.4); g.addColorStop(0, C(PINK, .3 * oneK)); g.addColorStop(1, C(PINK, 0));
        ctx.fillStyle = g; ctx.fillRect(cx - S * 2.4, cy - S * 2.4, S * 4.8, S * 4.8);
        if (!still) { const ph = (t % 3.2) / 3.2, r7 = S * .75 + ph * R * .6; ctx.strokeStyle = C(PINK, (1 - ph) * (1 - ph) * .3 * oneK); ctx.lineWidth = 1; rrect(cx - r7, cy - r7, r7 * 2, r7 * 2, r7 * .22); ctx.stroke(); }
        ctx.save(); ctx.translate(cx, cy); ctx.rotate(still ? 0 : Math.sin(t * .6) * .05 * oneK + .785 * (1 - oneK));
        ctx.fillStyle = C(PINK, oneK); rrect(-S / 2, -S / 2, S, S, un * 5); ctx.fill();
        const ck = sm((oneK - .35) / .65), cs = un * 28 * (1 + (1 - ck) * .9);
        if (ck > 0) {
          corners(0, 0, cs, un * 15, Math.max(2, un * 5), C(INK, ck));
          ctx.fillStyle = C("184,125,255", sm((oneK - .8) / .2));
          for (const [dx, dy] of [[0, -1], [0, 1], [-1, 0], [1, 0]]) { const w = dx ? un * 7 : un * 4, h = dx ? un * 4 : un * 7; rrect(dx * un * 17.5 - w / 2, dy * un * 17.5 - h / 2, w, h, Math.min(w, h) / 2); ctx.fill(); }
        }
        ctx.restore();
        ctx.font = MONO; ctx.textAlign = "center"; ctx.fillStyle = C(INK, oneK); ctx.fillText(tr("1 NEXT STEP · TODAY"), cx, cy + un * 36 + 28); ctx.textAlign = "start";
      }
    },
  };
}
