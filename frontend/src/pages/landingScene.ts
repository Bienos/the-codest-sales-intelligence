/* The story on the landing page (pages/Landing.tsx): the particle field behind it, the labelled layer over the field, and the
   scroll choreography around them.
   One funnel told in five shapes with the same points throughout (landingField.ts): a globe of market signals (4 812), the quoted
   ones on a ring (proof, 1 403), seven programmes (context, 212), the seven gates (selection, 64) and the Revenue Intelligence mark
   (the next step). Each shape forms while its chapter scrolls in; the chapter's number counts down from the one before.
   The points are drawn in a worker on an OffscreenCanvas when the browser can, so the page's own work cannot make them stutter;
   otherwise with WebGL2 on the page, and without WebGL2 on a 2D canvas with fewer points (?lp-render=worker|gl|2d forces one).
   The labels (landingOverlay.ts) are drawn here on a second canvas. It also reveals the feature cards below as they come into view.
   Returns a cleanup function; every number and name it shows is an example. */
import { getLanguage, tr } from "../locale";
import { type FrameState, bayer8, makeField, sm, stageOf } from "./landingField";
import { QUALITY, adaptive, createGL, type GLRenderer } from "./landingGL";
import { create2D } from "./landing2D";
import { createOverlay } from "./landingOverlay";
export { startMark } from "./landingMark";

type Mode = "worker" | "gl" | "2d";
type Host = { mode: Mode; frame(t: number, s: FrameState): void; resize(W: number, H: number, dpr: number): void; run(on: boolean): void; destroy(): void };
const COUNT: Record<Mode, [number, number]> = { worker: [24000, 9000], gl: [24000, 9000], "2d": [3000, 1500] };      // points: desktop, phone
export const GLOBE: [number, number] = [3000, 1500];      // of which on the globe

/** The sky's navy vignette: an ordered dither in 2 px cells, empty in the middle and densest in the corners; drawn once per size. */
function ditherSky(sky: HTMLElement | null): () => void {
  if (!sky) return () => {};
  const cv = document.createElement("canvas"); sky.appendChild(cv);
  let w0 = 0, h0 = 0, timer = 0;
  const draw = () => {
    const w = Math.ceil(innerWidth / 2), h = Math.ceil(innerHeight / 2);
    if (Math.abs(w - w0) < 20 && Math.abs(h - h0) < 60) return;          // a phone's toolbar coming and going is not worth a redraw
    w0 = w; h0 = h; cv.width = w; cv.height = h;
    const ctx = cv.getContext("2d"); if (!ctx) return;
    const img = ctx.createImageData(w, h), d = img.data;
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
      const r = Math.hypot((x / w - .5) * 1.8, (y / h - .5) * 2), dens = sm((r - .7) / .7) * .5;
      if (bayer8(x, y) < dens) { const o = (y * w + x) * 4; d[o] = 13; d[o + 1] = 18; d[o + 2] = 76; d[o + 3] = 22; }
    }
    ctx.putImageData(img, 0, 0);
  };
  const onResize = () => { clearTimeout(timer); timer = window.setTimeout(draw, 200); };
  draw(); addEventListener("resize", onResize);
  return () => { clearTimeout(timer); removeEventListener("resize", onResize); cv.remove(); };
}

/** One small interaction per feature card: Today ticks its top item off, Accounts moves a company with a fresh signal to the top,
    Deadlines opens the tender on day 4 (CSS on hover; a tap here), Revenue reads the value under the pointer, Market re-ranks
    for this quarter. A mouse acts on hover; a tap toggles. */
function cardActs(root: HTMLElement, alive: () => boolean): () => void {
  const offs: (() => void)[] = [];
  const on = <K extends keyof HTMLElementEventMap>(el: HTMLElement, ev: K, fn: (e: HTMLElementEventMap[K]) => void) => { el.addEventListener(ev, fn); offs.push(() => el.removeEventListener(ev, fn)); };
  const card = (el: HTMLElement) => el.closest<HTMLElement>(".lp-b") ?? el;
  // hover with a mouse; a tap (or a pen) toggles
  function act(el: HTMLElement, enter: () => void, leave?: () => void, isOn?: () => boolean) {
    const c = card(el); let type = "mouse";
    on(c, "pointerdown", (e) => { type = e.pointerType; });
    on(c, "pointerenter", (e) => { if (e.pointerType === "mouse") enter(); });
    if (leave) on(c, "pointerleave", (e) => { if (e.pointerType === "mouse") leave(); });
    on(c, "click", () => { if (type === "mouse") return; if (leave && isOn?.()) leave(); else enter(); });
  }
  // moves rows to their new places smoothly: measure, change, then slide each from where it was
  function flip(box: HTMLElement, change: () => void) {
    const kids = Array.from(box.children) as HTMLElement[], before = kids.map((k) => k.getBoundingClientRect().top);
    change();
    kids.forEach((k, i) => {
      const d = before[i] - k.getBoundingClientRect().top; if (!d) return;
      k.style.transition = "none"; k.style.transform = `translateY(${d}px)`; void k.offsetHeight; k.style.transition = ""; k.style.transform = "";
    });
  }
  const today = root.querySelector<HTMLElement>('[data-act="today"]');
  if (today) {
    let busy = false;
    act(today, () => {
      if (busy) return; busy = true;
      const top = today.firstElementChild as HTMLElement; top.classList.add("lp-done");
      setTimeout(() => top.classList.add("lp-out"), 650);
      setTimeout(() => {
        busy = false; if (!alive()) return;
        flip(today, () => { top.classList.remove("lp-on", "lp-done", "lp-out"); today.appendChild(top); (today.firstElementChild as HTMLElement).classList.add("lp-on"); });
      }, 1000);
    });
  }
  const acc = root.querySelector<HTMLElement>('[data-act="acc"]');
  if (acc && acc.lastElementChild) {
    const fresh = acc.lastElementChild as HTMLElement, when = fresh.querySelector<HTMLElement>("small"), was = when?.textContent ?? "";
    const isUp = () => acc.firstElementChild === fresh;
    act(acc, () => { if (isUp()) return; flip(acc, () => acc.prepend(fresh)); fresh.classList.add("lp-fresh"); if (when) when.textContent = when.dataset.new ?? was; },
      () => { if (!isUp()) return; flip(acc, () => acc.append(fresh)); fresh.classList.remove("lp-fresh"); if (when) when.textContent = was; }, isUp);
  }
  const cal = root.querySelector<HTMLElement>(".lp-fv-cal");
  if (cal) act(cal, () => cal.classList.add("lp-act"), () => cal.classList.remove("lp-act"), () => cal.classList.contains("lp-act"));
  const line = root.querySelector<HTMLElement>('[data-act="line"]');
  const svg = line?.querySelector("svg"), facts = svg?.querySelector<SVGPathElement>(".lp-ln"), fc = svg?.querySelector<SVGPathElement>(".lp-fc"), rd = line?.querySelector<HTMLElement>(".lp-rd");
  if (line && svg && facts && fc && rd) {
    const yAt = (p: SVGPathElement, x: number) => {       // the curve's height at x (viewBox units), by halving along its length
      let lo = 0, hi = p.getTotalLength();
      for (let k = 0; k < 18; k++) { const mid = (lo + hi) / 2; if (p.getPointAtLength(mid).x < x) lo = mid; else hi = mid; }
      return p.getPointAtLength(lo).y;
    };
    const pl = getLanguage() === "pl";
    on(line, "pointermove", (e) => {
      const r = svg.getBoundingClientRect(), fx = Math.max(.01, Math.min(.99, (e.clientX - r.left) / r.width)), x = fx * 300, later = x > 190, y = yAt(later ? fc : facts, x);
      const v = (.4 + (110 - y) / 110 * 2.2).toFixed(1);
      rd.style.left = fx * 100 + "%"; rd.style.setProperty("--y", (y / 110) * r.height + "px");
      rd.classList.toggle("lp-fc-on", later); rd.classList.toggle("lp-flip", fx > .62);
      rd.querySelector("b")!.textContent = `${later ? tr("forecast") : tr("facts")} · € ${pl ? v.replace(".", ",") : v} m`;
    });
  }
  const comp = root.querySelector<HTMLElement>('[data-act="comp"]');
  if (comp) {
    const rows = Array.from(comp.children) as HTMLElement[]; let now = false;
    const set = (b: boolean) => {
      if (now === b) return; now = b; comp.classList.toggle("lp-act", b);
      const vals = rows.map((r) => +(r.dataset.v ?? "0 0").split(" ")[b ? 1 : 0]), from = rows.map((r) => parseFloat(r.style.getPropertyValue("--w")) || 0);
      flip(comp, () => rows.map((r, i) => [r, vals[i]] as const).sort((a, z) => z[1] - a[1]).forEach(([r]) => comp.appendChild(r)));
      const t0 = performance.now();
      const step = (t: number) => {
        const k = Math.min(1, (t - t0) / 600), e = 1 - Math.pow(1 - k, 3);
        rows.forEach((r, i) => { const v = from[i] + (vals[i] - from[i]) * e; r.style.setProperty("--w", v.toFixed(1) + "%"); const n = r.querySelector("b"); if (n) n.textContent = String(Math.round(v)); });
        if (k < 1 && alive()) requestAnimationFrame(step);
      };
      requestAnimationFrame(step);
    };
    act(comp, () => set(true), () => set(false), () => now);
  }
  return () => offs.forEach((f) => f());
}

export function startScene(root: HTMLElement): () => void {
  const wrap = root.querySelector<HTMLElement>(".lp-field"), scr = root.querySelector<HTMLElement>("#lp-scrolly");
  if (!wrap || !scr) return () => {};
  const hero = root.querySelector<HTMLElement>(".lp-hero"), prog = root.querySelector<HTMLElement>("#lp-prog");
  const dots = Array.from(root.querySelectorAll<HTMLElement>("#lp-prog i")), chs = Array.from(root.querySelectorAll<HTMLElement>(".lp-chapters > .lp-ch"));
  const legend = wrap.querySelector<HTMLElement>(".lp-legend");
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const T0 = performance.timeOrigin + performance.now();          // the shared clock: the worker counts from the same moment
  root.classList.add("lp-js");
  const stopSky = ditherSky(root.querySelector<HTMLElement>(".lp-sky"));
  let alive = true, raf = 0, W = 1, H = 1, dpr = 1, R = 100, mob = innerWidth < 900;

  /* ---------- the field: worker, then WebGL2 on the page, then 2D ---------- */
  const ov = document.createElement("canvas"); ov.id = "lp-ov"; wrap.insertBefore(ov, legend);
  const overlay = createOverlay(ov, legend);
  const newCanvas = () => { const c = document.createElement("canvas"); c.id = "lp-cv"; wrap.insertBefore(c, ov); return c; };
  let S: FrameState = { ps: 0, mx: 0, my: 0, cx: 0, cy: 0, R, W, H, dpr, mob, still, px: -1e4, py: -1e4, push: 0 };
  let host: Host | null = null, fieldRunning = true;
  const forced = new URLSearchParams(location.search).get("lp-render") as Mode | null;

  function viaWorker(): Host | null {
    if (typeof Worker === "undefined" || !("transferControlToOffscreen" in HTMLCanvasElement.prototype)) return null;
    const cv = newCanvas();
    let w: Worker;
    try { w = new Worker(new URL("./landingField.worker.ts", import.meta.url), { type: "module" }); } catch { cv.remove(); return null; }
    let dead = false, last = "";
    const fail = (why: string) => { if (dead) return; dead = true; clearTimeout(timer); w.terminate(); cv.remove(); console.warn("landing field: the worker stopped (" + why + "); drawing on the page"); start("gl"); };
    const timer = setTimeout(() => fail("no answer"), 6000);
    w.onmessage = (e) => { const m = e.data; if (m.type === "ready") clearTimeout(timer); else if (m.type === "error" || m.type === "lost") fail(m.message ?? m.type); };
    w.onerror = (e) => { e.preventDefault(); fail(e.message || "could not load"); };
    const off = cv.transferControlToOffscreen();
    w.postMessage({ type: "init", canvas: off, n: COUNT.worker[mob ? 1 : 0], m: GLOBE[mob ? 1 : 0], t0: T0, state: S }, [off]);
    return {
      mode: "worker",
      frame(_t, s) {           // the worker keeps its own time; it only needs to hear when the scroll, pointer or layout change
        const k = `${s.ps.toFixed(4)} ${s.mx.toFixed(4)} ${s.my.toFixed(4)} ${s.cx.toFixed(1)} ${s.cy.toFixed(1)} ${s.R} ${s.W} ${s.H} ${s.px.toFixed(0)} ${s.py.toFixed(0)} ${s.push.toFixed(3)}`;
        if (k !== last && !dead) { last = k; w.postMessage({ type: "state", state: s }); }
      },
      resize(W, H, d) { if (!dead) w.postMessage({ type: "resize", W, H, dpr: d }); },
      run(on) { if (!dead) w.postMessage({ type: "run", on }); },
      destroy() { dead = true; clearTimeout(timer); w.terminate(); cv.remove(); },
    };
  }
  function onPage(mode: "gl" | "2d"): Host | null {
    const cv = newCanvas(), field = makeField(COUNT[mode][mob ? 1 : 0], GLOBE[mob ? 1 : 0]);
    const r: GLRenderer | null = mode === "gl" ? createGL(cv, field) : create2D(cv, field);
    if (!r) { cv.remove(); return null; }
    const check = adaptive();
    let level = 0, base = dpr, on = true, last = "";
    return {
      mode,
      frame(t, s) {
        if (!on) return;
        if (r.lost()) { cv.remove(); host = null; start("2d"); return; }
        if (s.still) { const k = JSON.stringify(s); if (k === last) return; last = k; }      // reduced motion: draw only when something changed
        r.render(t, s);
        const lv = s.still ? null : check(performance.now());
        if (lv !== null) { level = lv; r.setCount(Math.floor(field.n * QUALITY[lv].share)); r.resize(s.W, s.H, Math.min(base, QUALITY[lv].dpr)); last = ""; }
      },
      resize(W, H, d) { base = d; r.resize(W, H, Math.min(d, QUALITY[level].dpr)); last = ""; },
      run(v) { on = v; },
      destroy() { cv.remove(); },
    };
  }
  function start(from: Mode) {
    if (!alive) return;
    const order: Mode[] = from === "worker" ? ["worker", "gl", "2d"] : from === "gl" ? ["gl", "2d"] : ["2d"];
    for (const m of order) {
      host = m === "worker" ? viaWorker() : onPage(m);
      if (host) { host.resize(W, H, dpr); host.run(fieldRunning); root.dataset.lpRender = host.mode; return; }
    }
  }

  /* ---------- layout ---------- */
  function size() {
    W = wrap!.clientWidth || innerWidth; H = wrap!.clientHeight || innerHeight; mob = W < 900;
    dpr = Math.min(mob ? 1.5 : 2, devicePixelRatio || 1);                  // phones: 1.5 is enough for dots this small
    const GUT = Math.max(24, (W - 1200) / 2);
    R = mob ? Math.min(W * .3, H * .19) : Math.min((W - 2 * GUT) * .215, H * .34);
    // on a phone the globe sits above the headline: leave exactly its height free so they never overlap
    if (hero) hero.style.paddingTop = mob ? Math.round(70 + R * 2.25 + 28) + "px" : "";
    overlay.resize(W, H, dpr); host?.resize(W, H, dpr);
  }
  let fieldOn = true;
  function progress() {
    const r = scr!.getBoundingClientRect(), vh = innerHeight || H, on = r.top < vh * .5 && r.bottom > vh * .55;
    if (on !== fieldOn) { fieldOn = on; wrap!.classList.toggle("lp-off", !on); prog?.classList.toggle("lp-off", !on); }
    return Math.min(4, Math.max(0, -r.top / vh));
  }

  /* ---------- pointer: the view leans with it, and points near it move aside ---------- */
  let tmx = 0, tmy = 0, mx = 0, my = 0, px = -1e4, py = -1e4, moved = -1e9, push = 0, mouse = false;
  const onMove = (e: PointerEvent) => { tmx = e.clientX / innerWidth - .5; tmy = e.clientY / innerHeight - .5; px = e.clientX; py = e.clientY; moved = performance.now(); mouse = e.pointerType === "mouse"; };
  addEventListener("pointermove", onMove, { passive: true });

  /* ---------- the chapters: each rises into place near the middle of the screen; its number counts down from the last ---------- */
  const NUMS = [4812, 1403, 212, 64], vs = chs.map(() => -1), stats = chs.map((c) => c.querySelector<HTMLElement>(".lp-stat b"));
  const scrollTimeline = CSS.supports?.("animation-timeline: view()") ?? false;      // the browser can do the rise in CSS
  let count: { el: HTMLElement; from: number; to: number; t0: number } | null = null, lastAct = -1;
  const fmt = (n: number) => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, " ");
  function chapters(now: number) {
    if (!scrollTimeline) {
      const vh = innerHeight || H;
      chs.forEach((c, i) => {
        if (!i) return;
        const r = c.getBoundingClientRect(), d = Math.abs(r.top + r.height / 2 - vh / 2) / (vh * .62), v = still ? 1 : Math.round(sm(1 - d) * 100) / 100;
        if (v !== vs[i]) { vs[i] = v; c.style.setProperty("--v", String(v)); }
      });
    }
    if (count) { const k = Math.min(1, (now - count.t0) / 1300), e = 1 - Math.pow(1 - k, 3); count.el.textContent = fmt(Math.round(count.from + (count.to - count.from) * e)); if (k >= 1) count = null; }
  }

  /* ---------- the legend under the globe counts up, then ticks as signals arrive ---------- */
  const legendNums = legend ? Array.from(legend.querySelectorAll<HTMLElement>("[data-n]")) : [];
  const legendT0 = performance.now() + 300;
  let legendLive: HTMLElement[] = [], legendTick = 0;

  /* ---------- the loop ---------- */
  let prSm = 0, prevNow = performance.now(), cx: number | null = null, cy: number | null = null;
  function frame(now: number) {
    if (!alive) return;
    try {
      const dt = Math.min(.05, (now - prevNow) / 1000); prevNow = now;
      const t = still ? 8 : (performance.timeOrigin + now - T0) / 1000;
      const pr = progress(); prSm += (pr - prSm) * (1 - Math.pow(.84, dt * 60));
      chapters(now);
      const act = Math.min(4, Math.round(pr));
      if (act !== lastAct) {
        if (act > lastAct && act >= 1 && act <= 3 && stats[act] && lastAct >= 0 && !still) count = { el: stats[act]!, from: NUMS[act - 1], to: NUMS[act], t0: now };
        lastAct = act; chs.forEach((c, i) => c.classList.toggle("lp-in", i === act)); dots.forEach((d, i) => d.classList.toggle("lp-on", i === act));
      }
      if (legendNums.length && now > legendT0 - 300) {
        const k = still ? 1 : Math.min(1, Math.max(0, (now - legendT0) / 1400)), e = 1 - Math.pow(1 - k, 3);
        legendNums.forEach((n) => { n.textContent = fmt(Math.round(+n.dataset.n! * e)); });
        if (k >= 1) { legendLive = legendNums.slice(); legendNums.length = 0; }
      } else if (legendLive.length && !still && now - legendTick > 900) {
        legendTick = now; const n = legendLive[Math.floor(Math.random() * legendLive.length)]; n.dataset.n = String(+n.dataset.n! + 1); n.textContent = fmt(+n.dataset.n!);
      }
      const running = fieldOn;
      if (running !== fieldRunning) { fieldRunning = running; host?.run(running); }
      if (running) {
        const ease = 1 - Math.pow(.96, dt * 60);
        mx += (tmx - mx) * ease; my += (tmy - my) * ease;
        push += ((mouse && now - moved < 1500 ? 1 : 0) - push) * (1 - Math.pow(.9, dt * 60));
        const ps = stageOf(prSm), GUT = Math.max(24, (W - 1200) / 2);
        let tcx = mob ? W / 2 : GUT + (W - 2 * GUT) * .75, tcy = H * .52, fade = 1;
        if (mob) {      // phone: the hero globe scrolls away with the headline (never under the text), fades, and the next shape fades in at a fixed spot
          const kk = sm((pr - .4) / .5); tcy = (70 + R * 1.12 - pr * H) * (1 - kk) + H * .3 * kk;
          fade = Math.max(0, Math.min(1, pr < .12 ? 1 : pr < .5 ? 1 - (pr - .12) / .38 : pr < .85 ? (pr - .5) / .35 : 1));
        }
        cx = cx == null ? tcx : cx + (tcx - cx) * (1 - Math.pow(.95, dt * 60)); cy = mob || cy == null ? tcy : cy + (tcy - cy) * (1 - Math.pow(.95, dt * 60));
        wrap!.style.setProperty("--fade", fade.toFixed(3));
        S = { ps, mx: still ? 0 : mx, my: still ? 0 : my, cx, cy, R, W, H, dpr, mob, still, px, py, push: still ? 0 : push };
        host?.frame(t, S);
        overlay.draw(t, dt, S);
      }
    } catch (e) { if (!(frame as any).err) { (frame as any).err = 1; console.error("landing scene", e); } }
    raf = requestAnimationFrame(frame);
  }

  /* ---------- the feature cards: each reveals as it comes into view, its bars grow and its numbers count up ---------- */
  const glow = (e: PointerEvent) => { const b = e.currentTarget as HTMLElement, r = b.getBoundingClientRect(); b.style.setProperty("--x", e.clientX - r.left + "px"); b.style.setProperty("--y", e.clientY - r.top + "px"); };
  const cards = Array.from(root.querySelectorAll<HTMLElement>(".lp-b"));
  cards.forEach((b) => b.addEventListener("pointermove", glow));
  const io = new IntersectionObserver((es) => es.forEach((e) => {
    if (!e.isIntersecting) return;
    const el = e.target as HTMLElement; io.unobserve(el); el.classList.add("lp-vis");
    if (still) return;
    el.querySelectorAll<HTMLElement>("[data-n]").forEach((n) => {
      const to = +n.dataset.n!, t0 = performance.now() + 250; n.textContent = "0";
      const tick = (now: number) => { const k = Math.max(0, Math.min(1, (now - t0) / 1100)), e2 = 1 - Math.pow(1 - k, 3); n.textContent = String(Math.round(to * e2)); if (k < 1 && alive) requestAnimationFrame(tick); };
      tick(t0);
    });
  }), { threshold: .2, rootMargin: "0px 0px -8% 0px" });
  root.querySelectorAll(".lp-rv").forEach((el) => io.observe(el));
  const stopActs = cardActs(root, () => alive);

  addEventListener("resize", size);
  size();
  start(forced && COUNT[forced] ? forced : "worker");
  raf = requestAnimationFrame(frame);
  return () => {
    alive = false; cancelAnimationFrame(raf); io.disconnect(); host?.destroy(); ov.remove(); stopSky(); stopActs();
    removeEventListener("pointermove", onMove); removeEventListener("resize", size); cards.forEach((b) => b.removeEventListener("pointermove", glow));
  };
}
