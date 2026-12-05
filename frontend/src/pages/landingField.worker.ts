/* Draws the landing page's particle field in a worker, on a canvas the page has handed over (OffscreenCanvas), so React starting
   up or Google Sign-In loading on the page cannot make it stutter. The page sends the scroll stage, pointer and layout whenever
   they change; the time comes from the shared clock (performance.timeOrigin), so the page's labels and these points agree.
   Messages in:  init {canvas, n, m, t0, state} · state {state} · resize {W, H, dpr} · run {on}
   Messages out: ready {n} · error {message} · quality {level} · lost */
import { makeField, type FrameState } from "./landingField";
import { adaptive, createGL, QUALITY, type GLRenderer } from "./landingGL";

const scope = self as unknown as { postMessage(m: unknown): void; onmessage: ((e: MessageEvent) => void) | null; requestAnimationFrame?: (cb: (t: number) => void) => number };
let gl: GLRenderer | null = null, state: FrameState | null = null, t0 = 0, on = false, looping = false, full = 0, baseDpr = 1, quality = 0;
const check = adaptive();
const next = (cb: (t: number) => void) => scope.requestAnimationFrame ? scope.requestAnimationFrame(cb) : setTimeout(() => cb(performance.now()), 16);

function frame(now: number) {
  if (!on || !gl || !state) { looping = false; return; }
  if (gl.lost()) { scope.postMessage({ type: "lost" }); looping = false; return; }
  const t = state.still ? 8 : (performance.timeOrigin + performance.now() - t0) / 1000;
  gl.render(t, state);
  if (state.still) { looping = false; return; }        // reduced motion: one frame each time something changes
  const level = check(now);
  if (level !== null) {
    quality = level; const q = QUALITY[level]; gl.setCount(Math.floor(full * q.share)); gl.resize(state.W, state.H, Math.min(baseDpr, q.dpr));
    scope.postMessage({ type: "quality", level });
  }
  next(frame);
}
function run() { if (on && !looping) { looping = true; next(frame); } }

scope.onmessage = (e: MessageEvent) => {
  const m = e.data;
  try {
    if (m.type === "init") {
      t0 = m.t0; state = m.state; const field = makeField(m.n, m.m); full = field.n;
      gl = createGL(m.canvas as OffscreenCanvas, field);
      if (!gl) { scope.postMessage({ type: "error", message: "no WebGL2 in the worker" }); return; }
      baseDpr = state!.dpr; gl.resize(state!.W, state!.H, baseDpr);
      scope.postMessage({ type: "ready", n: full }); on = true; run();
    } else if (m.type === "state") { state = m.state; if (state!.still) run(); }
    else if (m.type === "resize") { baseDpr = m.dpr; gl?.resize(m.W, m.H, Math.min(m.dpr, QUALITY[quality].dpr)); if (state?.still) run(); }
    else if (m.type === "run") { on = m.on; run(); }
  } catch (err) { scope.postMessage({ type: "error", message: String(err) }); }
};
