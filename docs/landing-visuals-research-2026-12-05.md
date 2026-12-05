# Landing page visuals: research and proposal, 5 December 2026

**Scope:** the graphics, images and animation of the sign-in landing page (`frontend/src/pages/Landing.tsx`, `landingScene.ts`,
`design-system/landing.css`). Copy, layout and sign-in logic are out of scope. **Status:** researched, then built the same day on the
landing page only. Section 0 lists what was built, the before/after numbers and what was left out. Sections 1-6 are the original
proposal, unchanged.

**In one paragraph:** the page already has a strong idea: one particle funnel that turns 4 812 market events into one next step.
The idea doesn't need replacing. What holds the page back from looking premium is how it is rendered and how much happens at once. Today it shows hard 1-3 px squares in
five colours, with up to six kinds of label and effect on screen together. The hero is also the slowest frame on the page. The proposal keeps the
story and upgrades its execution: fewer, calmer annotations; one accent colour; soft light with real depth; a WebGL renderer that draws
10x more points for less work; and an art direction taken from The Codest's own terminal look (dither, mono, the `>_` prompt).

Current state for reference: [desktop, all stages](landing-visuals-2026-12-05/current-desktop-1440.jpg) ·
[phone](landing-visuals-2026-12-05/current-phone-390.jpg). Measurement scripts: [`landing-visuals-2026-12-05/tooling/`](landing-visuals-2026-12-05/tooling/).

---

## 0. What was built (5 December 2026)

After: [desktop, all stages](landing-visuals-2026-12-05/after-desktop-1440.jpg) · [phone](landing-visuals-2026-12-05/after-phone-390.jpg),
taken with the same script and the same frames as the "current state" sheets above.

The recommendations in 4.1-4.5 were built with art direction A ("Ink and light"). Changes are confined to the landing page: its code
(`pages/Landing.tsx`, `pages/landing*.ts`), `design-system/landing.css`, its Polish strings, `public/landing/` and the share card
(`public/og-image.jpg`, with its `?v=` raised to 6 in `index.html`).

### 0.1 Before and after

Same session, same machine: headless Chromium, software rasterisation (SwiftShader, so WebGL is drawn on the CPU), API mocked.
"Before" is commit `01cfa72`; desktop is 1440 px at 4x CPU throttle, phone is 390 px at 6x.

| | Before | After |
|---|---|---|
| Hero frame rate, page thread, desktop | 18.7 fps (p50 frame 50 ms) | **60 fps** (worker renderer); 37 fps on the 2D fallback |
| Hero frame rate, page thread, phone | 27.7 fps | **60 fps** (worker); 59 fps on the 2D fallback |
| Later stages, desktop / phone | 28-35 / 48-61 fps | 60 / 60 fps |
| Frames drawn by the worker, desktop / phone | n/a | 42-58 / 60 fps, drawing 24 000 / 9 000 points (see note) |
| Animation JavaScript per frame at the hero, desktop 4x | p50 23.2 ms, p95 33.9 ms | **p50 0.8 ms**, p95 1.9 ms (worker); 1.6 ms (WebGL on the page); 4.3 ms (2D) |
| Points in the field, desktop / phone | 3 000 / 1 500 | 24 000 / 9 000 (WebGL), 3 000 / 1 500 (2D fallback) |
| Landing graphics code, minified and gzipped | 13 KB, inside the main bundle | 22.6 KB scene chunk + 10.2 KB worker = **32.8 KB** (budget 40 KB), loaded after first paint |
| Script on the first view, gzipped | 1 file, 83 KB | 3 files, 106 KB (the main bundle is 76 KB; the scene and worker load afterwards) |
| First contentful paint, production build, 4x CPU (median of 5) | 164 ms | 164 ms |
| Fonts | 10 files, 1 135 KB | unchanged (see 0.3) |
| Images | logo SVG 16 KB | + one 50 KB WebP of the Today screen, loaded lazily near the end of the cards |

Note on the worker row: the CPU throttle slows the page's own thread. The worker and the software WebGL most likely run unthrottled,
so read those figures as "keeps up on this machine", not as a mid-range-laptop result. The page thread no longer draws the field,
so it stays at 60 fps whatever the worker does.

Checks run on the final state: `npm run build` (type-check and bundle) passes. `visual/check.mjs` passes on all 52 screens, desktop
and iPhone, against a local backend serving the production build with its real CSP; that run includes signing in through the
hero's token field. In that build the worker starts under the CSP, `?lp-render=gl` and `?lp-render=2d` work, and reduced motion draws
a still frame. None of these showed a page or console error.

### 0.2 What changed

- **Renderer (4.2).** WebGL2 points, one draw call, in a same-origin module worker through `transferControlToOffscreen()`
  (`landingField.worker.ts`, `landingGL.ts`).
  - Fallback order: worker, then WebGL2 on the page, then the batched 2D canvas (`landing2D.ts`). A worker that errors or doesn't
    answer within 6 s falls back.
  - `?lp-render=worker|gl|2d` forces one renderer, and `data-lp-render` on `.lp` says which one ran.
  - Point placement is a single function (`place()` in `landingField.ts`), mirrored in the vertex shader, so all three renderers
    draw the same shapes.
  - Adaptive quality: if the p95 frame time stays above 22 ms, points drop to 60% and then 35%, and the pixel ratio drops with them.
  - Blending is premultiplied "over" rather than additive. Additive washes out on the light page, while ink needs to darken it.
  - Depth of field is a Bayer-dithered point size and alpha.
- **Shapes (4.3).**
  - Market globe: about 0.5° land mask (`landingGeo.ts`), lit over the UK, DACH, the Nordics and Poland, with a limb fade, one scan
    band and at most three city tags (one on phones).
  - Sieve: quoted points stick as beads, and the quote cards decode letter by letter.
  - Seven threads: curved filaments; viewfinder corners only on the knot being named.
  - Gates: scan planes that flash when they stop a point.
  - Mark: one bloom, then the crisp RI mark.
  - Flow noise carries points between shapes.
  - The legend is HTML under the globe (`landingOverlay.ts`, `Landing.tsx`).
- **Art direction (4.4, option A).**
  - The sky is static pink light plus a dithered navy grain drawn once. The drifting blobs, grid and grain animations are gone.
  - Pink is the only accent.
  - Badge with a blinking `>_` caret; slashed zeros and tabular figures in numbers.
  - No `backdrop-filter`.
- **Closing band.** A few hundred points settle into a halo around the official logo file, which then fades in unchanged. Later
  signals stop at the halo, never over the logo, and the band animates only while on screen (`landingMark.ts`).
- **Cards (4.5).**
  - Each card does one thing on hover, or on tap on touch screens:
    - Today ticks off its top item.
    - Accounts lifts the newest company.
    - Deadlines opens day 4's tender in a viewfinder.
    - Revenue reads the value under the pointer.
    - Market re-ranks between quarters.
  - Company initials and signal dots follow the app's own marks.
  - Cards rise in with `animation-timeline: view()` where supported, with an IntersectionObserver elsewhere.
  - A wide card shows the real Today screen with example data, in English or Polish to match the page. Its browser frame tilts flat
    as it scrolls in (desktop, motion allowed).
- **Share card.** `og-image.jpg` is now a frame of the real hero (see 0.4).

### 0.3 Not done, or done differently

- **Section 1.1 (the "Signing you in" flash before the landing, and the 937 KB Iosevka download)** was left out: the fix is in
  `App.tsx` and the app's font loading, which every screen shares, and this work was limited to the landing page. It is still the
  cheapest speed win and should be a separate change to the app shell.
- **The 1-day mockups of A and B (4.4)** were skipped; A was built directly, as recommended.
- **"Generate the share card at build time"** became a script you run when the hero changes (`og.mjs`), so the build doesn't depend
  on a browser.
- **No library.** The renderer is raw WebGL2 (no OGL or three.js).

### 0.4 Regenerating the assets

All scripts are in [`landing-visuals-2026-12-05/tooling/`](landing-visuals-2026-12-05/tooling/). They need the frontend dev server
on :5173 (`npm run dev`) unless noted.

| Asset | How |
|---|---|
| Globe land mask (`landingGeo.ts`) | `npm i --no-save world-atlas@2 topojson-client@3 && node mask.mjs > rle.txt`, then paste the string (no server needed) |
| Today screen (`public/landing/today*.webp`) | `node today-shot.mjs /tmp/today.png en && python3 webp.py /tmp/today.png ../../../frontend/public/landing/today`, and the same with `pl` and `…/today-pl` |
| Share card (`public/og-image.jpg`) | `node og.mjs ../../../frontend/public/og-image.jpg`, then raise `?v=` on `og:image` and `twitter:image` in `frontend/index.html` |
| Before/after frame rates | `node compare.mjs <origin> [worker\|gl\|2d]` |
| Contact sheets | `node shots.mjs <dir>` |

---

## 1. What was measured

Headless Chromium (Playwright), API mocked, dev and production builds. CPU throttling stands in for a mid-range laptop (4x) and a
mid-range phone (6x). Rasterisation here is software (no GPU), so treat the numbers as relative, not absolute.

| | |
|---|---|
| Hero frame rate, 1440 px, 4x CPU | **16-18 fps** (p50 frame 67 ms). Later stages: 26-33 fps |
| Hero frame rate, 390 px, 6x CPU | 27 fps. Later stages: 43-59 fps |
| Scene JavaScript per frame at the hero, 4x CPU | p50 **24 ms**, p95 37 ms (the whole budget for 60 fps is 16.7 ms) |
| 2D canvas calls per hero frame | **3 035** `fillStyle` string assignments, **3 025** `fillRect`, 88 `strokeRect`, 8 gradients, 11 `fillText` |
| Hiding the CSS aurora, grid and grain | +1 fps only. The CSS background is not the problem; the particle loop is |
| Same 3 000 particles, grouped into 60 colour/alpha buckets | 21 ms → 14 ms per frame (**about 30% faster**) without changing the look |
| Fonts downloaded by the landing page (production) | 1 135 KB, of which **937 KB is Iosevka 900**, a face the landing never shows (see 1.1) |
| Raster images | only the logo SVG (16 KB). No photos, no video. `og-image.jpg` 106 KB |

So the hero is both the first thing everyone sees and the frame most likely to stutter. The cost comes from JavaScript building a colour
string and drawing one rectangle per point, 3 000 times a frame. Batching inside 2D canvas helps about 30%; moving the points to
WebGL removes nearly all of it (one draw call; the projection maths runs on the GPU).

### 1.1 Found on the way: a 937 KB font and a flash before the page

`App.tsx` starts with `needLogin = false`, so on every visit it first renders the in-app "Signing you in" screen while `/api/me` is
pending. That screen's `<h1>` uses `--font-head` (Iosevka 900), which starts a 937 KB download. Then the 401 arrives and the landing
replaces it. On a slow connection or a cold Render start, people see the app's loading skeleton before the landing page, and the
landing's fonts and canvas compete with a font it never uses. Fix: decide "landing or app" before the first paint (no stored token →
landing at once), and subset or lazy-load Iosevka for the app. This is the cheapest speed win for the landing page and needs no design work.

---

## 2. What works, and what holds it back

**Keep:** the five-shape funnel (sphere → orbit → seven knots → seven gates → one mark), the counters that count down from stage to
stage, scroll-synced chapters, the viewfinder motif from the Revenue Intelligence mark, mono labels, the serif/italic-gradient headlines,
the bento mini-UIs built in real HTML, reduced-motion support and the off-screen pause. Most landing pages don't have an idea this
specific behind their visuals.

**Holds it back:**

1. **Too many things at once in the hero.** The sphere carries a scan band, the scan counter, up to six source tags, up to four
   flares, up to six pulses, the centre shock square and a four-colour legend, all moving. Each is fine alone; together they look
   busy, not precise. The scan counter collides with points at the sphere's right edge, and the city tags crowd the sphere's rim.
2. **Hard pixels, flat depth.** Points are axis-aligned squares of 1-3 px with linear alpha. Depth shows only as size. There's no
   softness, focus or light, so the sphere looks like a scatter plot more than a glowing object.
3. **Five colours compete.** Pink, purple, light pink, indigo, lavender and grey all mean something, but at a glance they read as
   confetti. Premium data visuals usually keep everything monochrome and give the accent only to what matters.
4. **The middle shapes are small.** At 1440×900 the orbit and the seven knots sit in a band of roughly 250-350 px, with empty lavender
   above and below, so stages 1 and 2 feel smaller than the hero sphere.
5. **Generic backdrop.** Drifting pastel blobs plus a fine grid is the common 2023-24 "AI SaaS" look. The grain layer is already off
   for performance.
6. **Stage seams.** Points ease straight from target to target, with streaks. That reads as moving, not as flowing. Transitions are
   the moments people remember, and they are the least designed part today.
7. **Closing band.** The drifting chips can pass over the logo (seen: "Vendor change · Vienna" over "THE"). The dust is sparse
   and uniform. It doesn't feel like the end of the same story.
8. **Social preview** (`og-image.jpg`) is a static render of an earlier hero (different labels, "For the Codest sales team"). It
   will drift further from the page with every change.

---

## 3. What the research says (December 2026)

- **A plain shader gradient no longer stands out.** Design round-ups for 2026 call Stripe's WebGL mesh gradient the best-known hero
  image in SaaS, and say shader backgrounds have gone from Stripe-only to commodity
  ([Veza Digital](https://www.vezadigital.com/post/best-saas-homepage-design-examples),
  [Framiq](https://framiq.app/blog/saas-hero-section-design-guide),
  [Grid Rebels](https://gridrebels.studio/post/20-best-saas-website-designs-in-2026-examples-that-actually-convert)). What still
  stands out is a visual that only this product could have, which this page already has. → Upgrade the funnel; don't swap it for a
  generic gradient.
- **Product-first is winning over abstract art,** and heavy 3D/WebGL heroes are blamed for poor Core Web Vitals on mid-range devices
  (same sources). → Keep the headline as the LCP element; the canvas must start after first paint and degrade gracefully; the bento
  cards should look more like the real app, not less.
- **Dither, halftone and ASCII shaders** are the current craft trend in WebGL work:
  [real-time dithering shader](https://tympanus.net/codrops/2025/06/04/building-a-real-time-dithering-shader/),
  [Bayer-dithered interactive backgrounds](https://tympanus.net/codrops/?p=97026),
  [Efecto, ASCII and dithering in WebGL (Jan 2026)](https://tympanus.net/codrops/2026/01/04/efecto-building-real-time-ascii-and-dithering-effects-with-webgl-shaders).
  The Codest's own brand is already terminal-flavoured: a mono logotype with a slashed zero ("C0DEST"), "IN CODE WE TRUST", and the
  pink `>_` prompt as its glyph. This trend fits the brand without being forced.
- **Morphing points between shapes is a standard GPU technique**: positions for every shape stored as attributes or textures, a
  progress uniform blends them, noise adds flow
  ([Codrops GPGPU particles](https://tympanus.net/codrops/2024/12/19/crafting-a-dreamy-particle-effect-with-three-js-and-gpgpu/),
  [three.js "Particles Transition"](https://discourse.threejs.org/t/particles-transition/89134)). Because every target shape here is
  known in advance, the noise can be computed in the vertex shader. A full GPGPU simulation (FBO ping-pong) isn't needed.
- **Canvas 2D has no batching API.** Thousands of separately styled rectangles is a known slow path; WebGL with one draw call is the
  usual answer for this many points ([web.dev canvas performance](https://web.dev/articles/canvas-performance),
  [MDN optimising canvas](https://developer.mozilla.org/en-US/docs/Web/API/Canvas_API/Tutorial/Optimizing_canvas)). This matches what
  was measured above.
- **OffscreenCanvas in a worker** keeps a canvas animating while the main thread is busy
  ([web.dev](https://web.dev/articles/offscreen-canvas)). Here the busy moments are React start-up and Google Sign-In loading, which is when
  the hero is on screen.
- **CSS scroll-driven animations** (`animation-timeline: view()`) are now in Chrome (115+), Safari (26) and, per web.dev, Firefox 159
  ([web.dev, Oct 2026](https://web.dev/blog/web-platform-10-2026), [WebKit guide](https://www.webkit.org/blog/17101/a-guide-to-scroll-driven-animations-with-just-css/),
  [caniuse](https://caniuse.com/wf-scroll-driven-animations)). They can run the card and chapter reveals on the compositor instead of a
  per-frame JS loop. Use `@supports` with the current IntersectionObserver as fallback. (The Firefox version wasn't checked against
  Mozilla's own notes.)
- **WebGPU** ships in all major browsers, but Firefox only on some platforms; Linux, Android and Intel Macs are still in progress
  ([web.dev](https://web.dev/blog/webgpu-supported-major-browsers)). → Target **WebGL2**. A few thousand to fifty thousand points
  don't need WebGPU.
- **Libraries.** three.js is roughly 115-170 KB gzipped depending on version and tree-shaking
  ([LogRocket](https://blog.logrocket.com/?p=203792)), which is a lot for points and one shader.
  [OGL](https://github.com/oframe/ogl) is a minimal WebGL wrapper. Raw WebGL2 for one point cloud is about 200 lines.
  [Paper Shaders](https://shaders.paper.design/static-mesh-gradient) offers 28 zero-dependency shaders (mesh/grain gradients, dithering)
  with React components, but it is pre-1.0, so pin an exact version
  ([npm](https://npmjs.com/package/@paper-design/shaders-react)).
- **Rive and Lottie** suit designer-made vector animation (icons, mascots, onboarding). Rive's runtime is WebAssembly (about 78 KB
  reported in [one write-up](https://dev.to/alex_barashkov/optimization-techniques-for-rive-animations-in-react-apps-1a8p)); the vendor
  comparisons ([Rive](https://rive.app/blog/rive-as-a-lottie-alternative), [LottieFiles](https://lottiefiles.com/blog/lottie-animations/lottiefiles-or-rive))
  disagree on size and speed. Neither fits a data-driven scene like this one.

### 3.1 Limits set by this app's security policy

`backend/src/ri/api/app.py` sends `script-src 'self' …`, `connect-src 'self' …`, `font-src 'self'` and no `worker-src`. In practice:

| Option | Allowed today? |
|---|---|
| WebGL / WebGL2 shaders (strings compiled by the GPU) | Yes |
| A same-origin module worker (`new Worker(new URL('./x.ts', import.meta.url), { type: 'module' })`) | Yes (falls back to `script-src 'self'`) |
| A worker from a `blob:` URL (what some libraries do) | No |
| Rive (WebAssembly needs `'wasm-unsafe-eval'`; its runtime loads from a CDN by default) | No, without a CSP change |
| Paper Shaders, OGL, three.js bundled by Vite | Yes |
| Self-hosted video (`media-src` falls back to `'self'`) | Yes, but not recommended (weight) |

---

## 4. Recommendations

Effort assumes one front-end developer. Each step ships on its own; later steps don't depend on the art-direction choice in 4.4.

### 4.1 Quick wins in the current 2D renderer (1-2 days)

1. **One annotation at a time.** In the hero, keep the slow scan band and at most **three** source tags, and drop the flares, pulses,
   centre shock and scan counter (or cycle them so only one kind shows at once). Move the legend into the HTML, under the canvas. Fewer,
   steadier labels read as precise.
2. **Colour discipline.** All background points in navy at low alpha. Only the 7% that are signals get colour, and only from two
   colours: pink for the strongest type, a muted lilac for the rest. The legend states the meaning; the sphere shouldn't need it.
3. **Batch the drawing.** Quantise each point's colour and alpha into buckets and draw each bucket as one path with one `fill()`.
   Measured about 30% faster with the same look. Cap DPR at 1.5 on phones.
4. **Scale the later shapes up** so the orbit, knots and funnel fill about 60% of the right half, like the hero sphere does.
5. **Closing band:** keep chips out of the logo's box (inflate it by a margin and end each chip's path at the box's edge, where it
   dissolves). Spawn fewer chips, each landing in time with the logo's glow.
6. **Fix the flash before the landing and the 937 KB font** (section 1.1).

### 4.2 The upgrade: a WebGL2 point renderer (about 1-1.5 weeks)

Same story and the same five shapes, drawn on the GPU. Labels, quote cards and the gate names stay in a 2D canvas or HTML on top,
so text stays crisp.

- **One buffer, five targets.** Each point has an attribute per shape (sphere, orbit, knot, funnel path, mark) and a random delay.
  The vertex shader blends between targets from one `uProgress` uniform driven by scroll. That is the same choreography as
  `tgt()` and the stagger in `landingScene.ts` today, but the per-frame JavaScript shrinks to setting a few uniforms (well under 1 ms,
  against 24 ms now at 4x CPU).
- **Flow, not slide.** While a transition runs, add curl noise scaled by `sin(π·t)`, so points billow like smoke between shapes and
  settle exactly on the target. This is what makes GPU particle sites feel alive.
- **Light and depth.** Round, soft point sprites; size and blur grow with distance from a focal plane (cheap depth of field);
  additive blending so dense areas glow; a small bloom only on pink signals. One draw call should let the hero go from 3 000 to
  20 000-40 000 points on desktop (fine dust, more abstract) for less than today's cost. That is an estimate; confirm it on real GPUs.
- **Pointer.** Points near the cursor part slightly and close again (hero only); the existing parallax stays.
- **In a worker.** `transferControlToOffscreen()` into a same-origin module worker (allowed by the CSP). The main thread only posts
  scroll progress, pointer and resize. Hydration and Google Sign-In then can't drop frames.
- **Adaptive quality.** Time the first 60 frames; if p95 > 20 ms, halve the point count and DPR. Keep the current 2D renderer as the
  fallback when WebGL2 is missing, and the still frame for `prefers-reduced-motion`.
- **Library:** raw WebGL2 (no dependency) or OGL. three.js isn't needed for points and one shader.
- **Budget:** at most 40 KB gzipped for all landing graphics code; at most 8 ms per frame at 4x CPU; no runtime fetches.

### 4.3 Shape ideas, stage by stage

| Stage | Today | Proposal |
|---|---|---|
| 0 · Signals | Uniform Fibonacci sphere, many labels | A **market globe**: points sampled from a low-resolution land mask of Europe, denser and brighter over the UK, DACH, the Nordics and Poland (the markets named in the subline). Slow rotation; a single scan line; 2-3 source tags |
| 1 · Proof | Flat ring of dots | A **sieve**: a thin glowing plane the points fall through. Quoted ones stick as bright beads on a ring; the rest fall away as dimming dust. Quote cards type in letter by letter, as if decoded (fits "word for word") |
| 2 · Context | Seven knots, each with straight spokes and viewfinder corners | Seven **threads**: each programme's signals joined by curved filaments that tighten into a knot. Viewfinder corners only on the one being named |
| 3 · Selection | Funnel of seven rings | Each gate is a horizontal **scan plane** that flashes when it stops a point. Stopped points lose colour and fall with gravity; passers turn pink and speed up |
| 4 · Action | Pink square in viewfinder | The last 64 points **condense** into the square with a bloom pulse; the official RI mark fades in crisp over the particles |
| Closing band | Chips drift to the logo | The same particle system returns and settles **around** the official logo as a halo, then the SVG fades in. The logo itself is never redrawn in particles (brand rule in `public/brand/README.md`) |

### 4.4 Art direction: three options (choose one before 4.3)

- **A. "Ink and light" (recommended).** Navy ink on the light page, with an ordered (Bayer) dither for shading the globe and the
  background gradient. Pink is the only light source: smooth, glowing, the only thing that isn't dithered. Mono labels, the slashed
  zero, a blinking `>_` caret on the hero badge. It comes straight from The Codest's terminal-style brand, matches the 2025-26 dither
  trend, and doesn't look like any other SaaS page. Risk: dither can look noisy if overdone. Keep it to large soft areas and test on
  low-DPR screens.
- **B. "Night instrument".** The whole story on the dark navy of the closing band. Additive glow looks best on dark, so this is the most
  dramatic option, but it breaks with the light app the page signs people into.
- **C. "Soft gradient".** Paper Shaders grain or mesh gradients behind glassy UI. Fastest to build and polished, but the most generic
  (see section 3).

Make a 1-day still mockup of A and B (one hero frame and one transition) before writing shaders.

### 4.5 Feature cards (bento) and images

- **Product-first.** Make each card's mini-UI look like the real screen it names (same tokens, spacing and chips as the app, with the
  example data). Consider one wide card showing a real screen (Today, with seeded demo data) in a browser frame that tilts flat as it
  scrolls in (CSS scroll-driven, with a static fallback).
- **One small interaction per card** on hover or tap: Today ticks the top item; Accounts re-sorts by newest signal; Deadlines shows
  the tender on day 4; Revenue shows a value under the pointer; Market re-ranks the bars.
- **Shared vocabulary.** Use the hero's signal dot and viewfinder corners as markers in the cards, so the page reads as one system.
- **Reveal animations on the compositor**: move the card and chapter reveals to `animation-timeline: view()` where supported.
- **Social preview:** generate `og-image.jpg` from the real hero frame at build time (Playwright, 1200×630), so link previews always
  match the page.
- **No stock photos, 3D blobs or autoplay video.** They add weight and say nothing about signals.

### 4.6 Don't

- Don't add a generic mesh gradient as the hero: it's commodity now, and the funnel story is the page's strongest asset.
- Don't reintroduce `backdrop-filter` or large blur filters (removed earlier for cost, `landing.css` lines 293-300).
- Don't adopt Rive, or a library that spawns `blob:` workers, without first changing the CSP on purpose.
- Don't let the canvas block first paint: the headline must stay the largest contentful element.

---

## 5. Suggested order

1. Section 1.1 (flash before the landing and the 937 KB font): hours.
2. 4.1 quick wins: 1-2 days. A visible improvement on its own.
3. 4.4 mockups of A and B, then pick one: about 1 day.
4. 4.2 WebGL2 renderer in a worker, with the 2D fallback: about 1-1.5 weeks.
5. 4.3 stage shapes and closing band in the chosen direction: 3-5 days.
6. 4.5 cards, scroll-driven reveals and the generated social image: 2-3 days.

Check each step with the scripts in `landing-visuals-2026-12-05/tooling/` (frame rate per stage at 4x/6x CPU, canvas calls per
frame, bytes downloaded), and on at least one real mid-range Android phone, an Intel MacBook and iOS Safari. The numbers here come
from headless Chromium without a GPU.

## 6. Not checked

- Real-device GPU cost (the measurements are CPU-bound and software-rasterised). Still open after the build: the renderer was
  tested only in headless Chromium. Safari and Firefox were not run, so their path through the fallbacks (worker → WebGL on the page
  → 2D) has not been seen on a real device.
- Firefox 159 support for scroll-driven animations is taken from web.dev, not Mozilla's release notes.
- Whether Marketing has a vector version of the `>_` glyph (needed for option A's caret at large sizes).
