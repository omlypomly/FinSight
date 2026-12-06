#!/usr/bin/env node
/*
 * Generates a ~30-second FinSight demo video from the running app, using only code.
 *
 *   1. Playwright drives Chromium through a scripted walkthrough of the local app.
 *      Frames are captured with the Chrome DevTools screencast (sharper than
 *      Playwright's built-in VP8 recording), each with its capture timestamp.
 *   2. The animated intro and end cards are HTML/CSS animations rendered frame by
 *      frame: every frame sets the animation clock exactly, so motion is perfectly
 *      even (no capture jitter and no ffmpeg zoompan wobble).
 *   3. Captions are HTML rendered to transparent PNGs by the same browser.
 *   4. Sound effects are synthesised in sfx.cjs and placed on the cues the
 *      walkthrough records (clicks, captions, transitions, card animations).
 *   5. ffmpeg cuts each scene out of the frame stream (loading time is dropped),
 *      overlays its caption, joins everything with crossfades and muxes the audio.
 *
 * Usage (app running on :5173 with its API on :8000, see README):
 *   cd scripts/demo && npm install && node make-demo.cjs [output.mp4]
 * Env: APP_URL (default http://localhost:5173), KEEP_WORK=1 keeps the frames.
 */
const { chromium } = require("playwright");
const { spawnSync } = require("child_process");
const fs = require("fs");
const path = require("path");
const { Mix } = require("./sfx.cjs");

const APP = (process.env.APP_URL || "http://localhost:5173").replace(/\/$/, "");
const OUT = path.resolve(process.argv[2] || path.join(__dirname, "out", "finsight-demo.mp4"));
const WORK = path.join(path.dirname(OUT), "work");
const W = 1600;
const H = 900;
const FPS = 30;
const XFADE = 0.4; // seconds of crossfade between segments
const CAPTION_IN = 0.35; // seconds into a scene when its caption fades in
const TITLE_SECONDS = 3.8;
const END_SECONDS = 4.8;

// Headline results shown on the end card. They come from docs/model-evaluation.md
// and docs/ieee-cis-supervised.md; update them here if the models are retrained.
const RESULTS = {
  synthetic: { value: 0.9, label: "PR-AUC on held-out synthetic data", note: "Isolation Forest · rule baseline 0.31" },
  ieee: { value: 0.51, label: "PR-AUC on real IEEE-CIS fraud", note: "Gradient boosting · 15× random, 590k transactions" },
};

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const now = () => Date.now() / 1000;

function run(cmd, args) {
  const r = spawnSync(cmd, args, { stdio: ["ignore", "ignore", "pipe"] });
  if (r.error) throw new Error(`${cmd} failed to start: ${r.error.message}`);
  if (r.status !== 0) throw new Error(`${cmd} exited with ${r.status}:\n${r.stderr.toString().slice(-2000)}`);
}

// ---------------------------------------------------------------- cards and captions

const BASE_CSS = `
  * { box-sizing: border-box; margin: 0; }
  html, body { width: ${W}px; height: ${H}px; background: transparent; overflow: hidden; }
  body { font-family: Inter, ui-sans-serif, system-ui, sans-serif; color: #fff; -webkit-font-smoothing: antialiased; }
  .mono { font-family: "JetBrains Mono", "DejaVu Sans Mono", ui-monospace, Menlo, monospace; }
  .card { position: absolute; inset: 0; background: #000; display: flex; flex-direction: column; justify-content: center; padding: 0 140px; }
  .glow { position: absolute; inset: 0; background:
            radial-gradient(900px 500px at 78% 18%, rgba(124, 58, 237, 0.24), transparent 70%),
            radial-gradient(800px 500px at 15% 90%, rgba(31, 92, 255, 0.22), transparent 70%); }
  .grid { position: absolute; inset: 0; background-image:
            linear-gradient(#140f20 1px, transparent 1px), linear-gradient(90deg, #140f20 1px, transparent 1px);
          background-size: 64px 64px; mask-image: radial-gradient(closest-side, #000, transparent); }
  .content { position: relative; }
  .brand { display: flex; align-items: center; gap: 14px; font-size: 22px; letter-spacing: .32em; font-weight: 700; }
  .dot { width: 14px; height: 14px; border-radius: 50%; background: #ff1744; box-shadow: 0 0 18px #ff1744; position: relative; }
  .ring { position: absolute; inset: -1px; border-radius: 50%; border: 2px solid #ff1744; }
  .sight { color: #ff1744; }
  .kicker { color: #c77dff; font-size: 15px; letter-spacing: .24em; text-transform: uppercase; }
  .a { animation-fill-mode: both; animation-timing-function: cubic-bezier(0.22, 1, 0.36, 1); }
  @keyframes fade { from { opacity: 0 } to { opacity: 1 } }
  @keyframes rise { from { opacity: 0; transform: translateY(26px) } to { opacity: 1; transform: none } }
  @keyframes reveal { from { transform: translateY(108%) } to { transform: none } }
  @keyframes settle { from { opacity: 0; transform: scale(1.08) } to { opacity: 1; transform: none } }
  @keyframes pop { 0% { transform: scale(0) } 60% { transform: scale(1.45) } 100% { transform: scale(1) } }
  @keyframes ripple { from { transform: scale(1); opacity: .9 } to { transform: scale(5); opacity: 0 } }
  @keyframes grow { from { transform: scaleX(0) } to { transform: scaleX(1) } }
  @keyframes sweep { 0% { transform: scaleX(0); opacity: 1 } 70% { transform: scaleX(1); opacity: 1 } 100% { transform: scaleX(1); opacity: 0 } }
  @keyframes shimmer { from { background-position: 100% 0 } to { background-position: 0 0 } }
`;
const anim = (name, delay, dur) => `animation-name:${name};animation-delay:${delay}s;animation-duration:${dur}s;`;

// Intro timings (seconds). The sound design uses the same numbers.
const INTRO = { dot: 0.55, letters: 0.62, line1: 0.95, line2: 1.12, sub: 1.55, chips: 1.85 };

function titleHtml() {
  const letters = [..."FINSIGHT"]
    .map((c, i) => `<span class="a ${i >= 3 ? "sight" : ""}" style="display:inline-block;${anim("rise", INTRO.letters + i * 0.045, 0.6)}">${c}</span>`)
    .join("");
  const chips = ["REACT + TS", "FASTAPI", "POSTGRESQL", "SCIKIT-LEARN"]
    .map((c, i) => `<span class="a" style="${anim("rise", INTRO.chips + i * 0.08, 0.6)}">${c}</span>`)
    .join("");
  return `<style>${BASE_CSS}
    h1 { font-size: 74px; line-height: 1.08; letter-spacing: -0.035em; font-weight: 650; margin: 40px 0 26px; white-space: nowrap; }
    .line { display: block; overflow: hidden; padding-bottom: 6px; }
    .line > span { display: block; }
    em { font-style: normal; color: transparent; -webkit-background-clip: text; background-clip: text;
         background-image: linear-gradient(90deg, #1f5cff 0%, #b026ff 40%, #ffffff 50%, #b026ff 60%, #1f5cff 100%); background-size: 300% 100%; }
    p { font-size: 24px; color: #a3a1b3; }
    .stack { margin-top: 52px; display: flex; gap: 12px; }
    .stack span { border: 1px solid #1d1630; padding: 8px 14px; font-size: 14px; color: #a3a1b3; letter-spacing: .08em; }
    .scan { position: absolute; left: 0; right: 0; top: 50%; height: 1px; transform-origin: left;
            background: linear-gradient(90deg, transparent, #1f5cff 30%, #b026ff 70%, transparent); box-shadow: 0 0 14px #7c3aed; }
  </style>
  <div class="card">
    <div class="glow a" style="${anim("fade", 0, 1.2)}"></div>
    <div class="grid a" style="${anim("settle", 0.05, 1.6)}"></div>
    <div class="scan a" style="${anim("sweep", 0.12, 0.8)}"></div>
    <div class="content">
      <div class="brand mono"><span class="dot a" style="${anim("pop", INTRO.dot, 0.45)}"><span class="ring a" style="${anim("ripple", INTRO.dot + 0.15, 0.9)}"></span></span><span>${letters}</span></div>
      <h1>
        <span class="line"><span class="a" style="${anim("reveal", INTRO.line1, 0.75)}">Machine-learning fraud detection</span></span>
        <span class="line"><span class="a" style="${anim("reveal", INTRO.line2, 0.75)}">that <em class="a" style="${anim("shimmer", INTRO.line2 + 0.35, 1.6)}">explains every alert</em>.</span></span>
      </h1>
      <p class="a" style="${anim("rise", INTRO.sub, 0.7)}">Anomaly scores, Shapley-value reasons and an honest evaluation on real fraud.</p>
      <div class="stack mono">${chips}</div>
    </div>
  </div>`;
}

// End card timings (seconds). The count-up and its ticks use the same numbers.
const OUTRO = { kicker: 0.15, box1: 0.3, box2: 0.45, countFrom: 0.55, countTo: 1.85, footer: 2.05, url: 2.2 };

function endHtml() {
  const stat = (s, color, delay) => `
    <div class="stat a" style="${anim("rise", delay, 0.7)}">
      <div class="bar a" style="background:${color};${anim("grow", delay + 0.15, 0.8)}"></div>
      <div class="v" style="color:${color}" data-count="${s.value}">0.00</div>
      <div class="l a" style="${anim("rise", delay + 0.8, 0.6)}">${s.label}</div>
      <div class="n mono a" style="${anim("fade", delay + 1.0, 0.6)}">${s.note}</div></div>`;
  return `<style>${BASE_CSS}
    .stats { display: grid; grid-template-columns: 1fr 1fr; gap: 28px; margin: 44px 0 48px; }
    .stat { position: relative; border: 1px solid #1d1630; background: rgba(2,2,3,.75); padding: 36px 36px 34px; }
    .bar { position: absolute; top: -1px; left: -1px; right: -1px; height: 2px; transform-origin: left; }
    .v { font-size: 104px; font-weight: 650; letter-spacing: -0.04em; line-height: 1; font-variant-numeric: tabular-nums; }
    .l { font-size: 26px; margin-top: 18px; }
    .n { font-size: 15px; color: #a3a1b3; margin-top: 10px; letter-spacing: .04em; }
    .foot { display: flex; justify-content: space-between; align-items: center; color: #a3a1b3; font-size: 18px; }
    .url { color: #fff; font-size: 20px; letter-spacing: .04em; }
  </style>
  <div class="card">
    <div class="glow"></div><div class="grid" style="opacity:.8"></div>
    <div class="content">
      <div class="kicker mono a" style="${anim("rise", OUTRO.kicker, 0.6)}">Results · chronological held-out test sets</div>
      <div class="stats">${stat(RESULTS.synthetic, "#4d82ff", OUTRO.box1)}${stat(RESULTS.ieee, "#c77dff", OUTRO.box2)}</div>
      <div class="foot">
        <div class="brand mono a" style="font-size:18px;${anim("rise", OUTRO.footer, 0.6)}"><span class="dot"></span><span>FIN<span class="sight">SIGHT</span></span></div>
        <div class="url mono a" style="${anim("rise", OUTRO.url, 0.6)}">github.com/omlypomly/finsight</div>
      </div>
    </div>
  </div>
  <script>
    // Called for every rendered frame with the animation clock, in seconds.
    window.__tick = (t) => {
      const k = Math.min(1, Math.max(0, (t - ${OUTRO.countFrom}) / (${OUTRO.countTo} - ${OUTRO.countFrom})));
      const e = 1 - Math.pow(1 - k, 3);
      document.querySelectorAll("[data-count]").forEach((el) => (el.textContent = (Number(el.dataset.count) * e).toFixed(2)));
    };
  </script>`;
}

function captionHtml(index, kicker, text) {
  return `<style>${BASE_CSS}
    .cap { position: absolute; left: 50%; bottom: 46px; transform: translateX(-50%); display: flex; align-items: center; gap: 18px;
           padding: 16px 26px 16px 22px; background: rgba(4, 4, 10, 0.9); border: 1px solid #2a2140; border-left: 3px solid #1f5cff;
           box-shadow: 0 18px 50px rgba(0,0,0,.6), 0 0 30px rgba(31,92,255,.18); white-space: nowrap; }
    .num { color: #4d82ff; font-size: 14px; letter-spacing: .14em; }
    .k { color: #c77dff; font-size: 14px; letter-spacing: .22em; text-transform: uppercase; }
    .sep { width: 1px; height: 22px; background: #2a2140; }
    .t { font-size: 23px; letter-spacing: -0.01em; }
  </style>
  <div class="cap"><span class="num mono">0${index}</span><span class="k mono">${kicker}</span><span class="sep"></span><span class="t">${text}</span></div>`;
}

async function renderPng(browser, html, file) {
  const page = await browser.newPage({ viewport: { width: W, height: H } });
  await page.setContent(html);
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: file, omitBackground: true });
  await page.close();
}

const X264 = ["-c:v", "libx264", "-preset", "medium", "-crf", "14", "-pix_fmt", "yuv420p", "-r", String(FPS)];

/** Renders an animated HTML card frame by frame with an exact clock, then encodes it. */
async function renderAnimatedCard(browser, html, seconds, out) {
  const dir = path.join(WORK, path.basename(out, ".mp4"));
  fs.mkdirSync(dir, { recursive: true });
  const page = await browser.newPage({ viewport: { width: W, height: H } });
  await page.setContent(html);
  await page.evaluate(() => document.fonts.ready);
  await page.evaluate(() => document.getAnimations().forEach((a) => a.pause()));
  const frames = Math.round(seconds * FPS);
  for (let f = 0; f < frames; f++) {
    await page.evaluate((ms) => {
      document.getAnimations().forEach((a) => (a.currentTime = ms));
      window.__tick?.(ms / 1000);
    }, (f * 1000) / FPS);
    await page.screenshot({ path: path.join(dir, `${String(f).padStart(5, "0")}.png`) });
  }
  await page.close();
  run("ffmpeg", ["-y", "-framerate", String(FPS), "-i", path.join(dir, "%05d.png"), "-vf", "format=yuv420p", ...X264, out]);
  return seconds;
}

// ---------------------------------------------------------------- recording helpers

/**
 * A visible cursor (headless screenshots never include the real one). Glides are
 * animated in the page with requestAnimationFrame, so the cursor moves smoothly
 * however unevenly Playwright's mouse events arrive.
 */
function installCursor() {
  const add = () => {
    if (document.getElementById("demo-cursor")) return;
    const c = document.createElement("div");
    c.id = "demo-cursor";
    Object.assign(c.style, {
      position: "fixed", left: "0", top: "0", width: "22px", height: "22px", margin: "-11px 0 0 -11px",
      borderRadius: "50%", background: "rgba(255,255,255,0.9)", pointerEvents: "none", zIndex: "2147483647",
      boxShadow: "0 0 0 2px rgba(0,0,0,0.55), 0 0 18px rgba(31,92,255,0.9)", transition: "scale 120ms ease",
      translate: window.__demoCursor || "-100px -100px",
    });
    document.body.appendChild(c);
    const place = (x, y) => {
      window.__demoCursor = `${x}px ${y}px`;
      c.style.translate = window.__demoCursor;
    };
    addEventListener("mousemove", (e) => !window.__demoGliding && place(e.clientX, e.clientY), true);
    addEventListener("mousedown", () => (c.style.scale = "0.65"), true);
    addEventListener("mouseup", () => (c.style.scale = "1"), true);
    window.__demoGlide = (x0, y0, x1, y1, ms) =>
      new Promise((done) => {
        window.__demoGliding = true;
        const start = performance.now();
        const ease = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
        const step = (ts) => {
          const k = Math.min(1, Math.max(0, (ts - start) / ms));
          place(x0 + (x1 - x0) * ease(k), y0 + (y1 - y0) * ease(k));
          if (k < 1) return requestAnimationFrame(step);
          window.__demoGliding = false;
          done();
        };
        requestAnimationFrame(step);
      });
  };
  if (document.readyState === "loading") addEventListener("DOMContentLoaded", add);
  else add();
}

const ease = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);

function makeMouse(page, clicks) {
  let x = W * 0.6;
  let y = H * 0.55;
  return {
    async glide(tx, ty, ms = 700) {
      const [x0, y0] = [x, y];
      const drawn = page.evaluate(([a, b, c, d, e]) => window.__demoGlide(a, b, c, d, e), [x0, y0, tx, ty, ms]);
      // Real mouse events follow the same path, so hover effects still track the cursor.
      const t0 = Date.now();
      for (;;) {
        const k = Math.min(1, (Date.now() - t0) / ms);
        await page.mouse.move(x0 + (tx - x0) * ease(k), y0 + (ty - y0) * ease(k));
        if (k === 1) break;
        await sleep(30);
      }
      await drawn;
      [x, y] = [tx, ty];
    },
    async glideTo(locator, ms, fx = 0.5, fy = 0.5) {
      await locator.scrollIntoViewIfNeeded();
      const b = await locator.boundingBox();
      if (!b) throw new Error(`Not visible: ${locator}`);
      await this.glide(b.x + b.width * fx, b.y + b.height * fy, ms);
    },
    async click() {
      clicks.push(now());
      await page.mouse.down();
      await sleep(90);
      await page.mouse.up();
    },
    async park() {
      await page.mouse.move(x, y); // re-shows the cursor after a navigation
    },
  };
}

/** Eased scroll of the window (or of an element) so `target` sits `offset` px from the top. */
async function smoothScroll(page, scroller, target, offset, ms) {
  await page.evaluate(
    ([scrollerSel, targetSel, offset, ms]) =>
      new Promise((done) => {
        const el = scrollerSel ? document.querySelector(scrollerSel) : document.scrollingElement;
        const t = [...document.querySelectorAll(targetSel.css)].find((n) => n.textContent.toLowerCase().includes(targetSel.text));
        if (!el || !t) throw new Error(`smoothScroll: missing ${scrollerSel} / ${targetSel.css}`);
        const top0 = el.scrollTop;
        const box = el === document.scrollingElement ? { top: 0 } : el.getBoundingClientRect();
        const dest = Math.min(el.scrollHeight - el.clientHeight, top0 + t.getBoundingClientRect().top - box.top - offset);
        const start = performance.now();
        const e = (k) => (k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2);
        const step = (ts) => {
          const k = Math.min(1, Math.max(0, (ts - start) / ms));
          el.scrollTop = top0 + (dest - top0) * e(k);
          k < 1 ? requestAnimationFrame(step) : done();
        };
        requestAnimationFrame(step);
      }),
    [scroller, target, offset, ms],
  );
}

async function startScreencast(page) {
  const dir = path.join(WORK, "frames");
  fs.mkdirSync(dir, { recursive: true });
  const cdp = await page.context().newCDPSession(page);
  const frames = [];
  cdp.on("Page.screencastFrame", ({ data, metadata, sessionId }) => {
    const file = path.join(dir, `${String(frames.length).padStart(6, "0")}.jpg`);
    fs.writeFileSync(file, Buffer.from(data, "base64"));
    frames.push({ file, t: metadata.timestamp ?? now() });
    cdp.send("Page.screencastFrameAck", { sessionId }).catch(() => {});
  });
  await cdp.send("Page.startScreencast", { format: "jpeg", quality: 95, maxWidth: W, maxHeight: H, everyNthFrame: 1 });
  return { frames, stop: () => cdp.send("Page.stopScreencast") };
}

async function waitForApp(page, readySelector) {
  await page.waitForLoadState("networkidle");
  await page.waitForSelector(readySelector, { timeout: 20000 });
  await page.evaluate(() => document.fonts.ready);
}

// ---------------------------------------------------------------- the walkthrough

async function record(browser) {
  const context = await browser.newContext({ viewport: { width: W, height: H }, deviceScaleFactor: 1, reducedMotion: "no-preference" });
  await context.addInitScript(installCursor);
  const page = await context.newPage();
  const clicks = [];
  const mouse = makeMouse(page, clicks);
  const scenes = [];
  const scene = async (kicker, text, minSeconds, body) => {
    const start = now();
    await body();
    const elapsed = now() - start;
    if (elapsed < minSeconds) await sleep((minSeconds - elapsed) * 1000);
    scenes.push({ kicker, text, start, end: now() });
    console.log(`  scene ${scenes.length}: ${kicker} (${(now() - start).toFixed(1)} s)`);
  };

  await page.goto(`${APP}/#/`);
  try {
    await waitForApp(page, "text=Day-to-day spend");
  } catch {
    throw new Error(`The app at ${APP} did not load its overview. Is the frontend (and API) running?`);
  }
  const tape = await startScreencast(page);
  await mouse.park();
  await sleep(1200); // let the chart draw in and the tape start before the first cut

  const chart = page.locator(".card", { hasText: "Day-to-day spend" }).locator("svg").first();
  await scene("Overview", "Six months of synthetic card spend, with the model's alerts per day", 4.3, async () => {
    await mouse.glideTo(chart, 900, 0.3, 0.45);
    await mouse.glideTo(chart, 2600, 0.72, 0.45);
  });

  await scene("Replay tape", "Stored purchases played back in order. Red bars were flagged", 4.3, async () => {
    await smoothScroll(page, null, { css: ".card", text: "transaction tape" }, 120, 1000);
    const tapeCard = page.locator(".card", { hasText: "Transaction tape" });
    await mouse.glideTo(tapeCard, 900, 0.3, 0.6);
    await sleep(1300);
  });

  await mouse.glideTo(page.locator(".sidebar >> text=Alerts"), 600);
  await mouse.click();
  await waitForApp(page, "tr.row--flagged");
  await mouse.park();
  await sleep(250);

  const rows = page.locator("tr.row--flagged");
  await scene("Alert queue", "Every flagged purchase, ranked by score, with its top three reasons", 4.4, async () => {
    await mouse.glideTo(rows.nth(3), 900, 0.62, 0.4);
    await mouse.glideTo(rows.nth(1), 900, 0.62, 0.4);
    await mouse.glideTo(rows.nth(0), 800, 0.3, 0.4);
  });

  await scene("Why this score", "Shapley values split the score into one part per feature, and they add up", 6.2, async () => {
    await mouse.click();
    await page.waitForSelector(".drawer .anomaly-score");
    await sleep(900);
    await smoothScroll(page, ".drawer", { css: ".drawer h4", text: "why this score" }, 90, 1300);
    const why = page.locator(".drawer .anomaly");
    await mouse.glideTo(why, 900, 0.6, 0.55);
    await sleep(1200);
  });

  await page.locator(".drawer .icon-btn").click();
  await page.waitForSelector(".drawer-scrim", { state: "detached" });
  await mouse.glideTo(page.locator(".sidebar >> text=Model lab"), 600);
  await mouse.click();
  await waitForApp(page, ".pipe");
  await mouse.park();
  await sleep(400);

  await scene("Model lab", "Every model, how it connects, and how it scored on data it never saw", 6.8, async () => {
    await smoothScroll(page, null, { css: ".card", text: "pipeline" }, 28, 900);
    const node = (label) => page.locator(".pipe").getByText(label, { exact: true }).first();
    await mouse.glideTo(node("Synthetic data"), 800);
    await sleep(400);
    await mouse.glideTo(node("Isolation Forest"), 800);
    await sleep(600);
    await mouse.glideTo(node("Gradient boosting"), 800);
    await mouse.click();
    await sleep(2100);
  });

  await tape.stop();
  await context.close();
  return { frames: tape.frames, scenes, clicks };
}

// ---------------------------------------------------------------- ffmpeg assembly

/** Writes an ffconcat list that plays the captured frames between start and end at their real timing. */
function concatList(frames, start, end, file) {
  const inWindow = frames.filter((f) => f.t > start && f.t < end);
  const before = frames.filter((f) => f.t <= start).pop() || inWindow[0];
  const list = [{ ...before, t: start }, ...inWindow];
  let txt = "ffconcat version 1.0\n";
  list.forEach((f, i) => {
    const next = i + 1 < list.length ? list[i + 1].t : end;
    txt += `file '${f.file}'\nduration ${Math.max(0.001, next - f.t).toFixed(4)}\n`;
  });
  txt += `file '${list[list.length - 1].file}'\n`; // the concat demuxer ignores the last duration otherwise
  fs.writeFileSync(file, txt);
}

function sceneSegment(frames, s, i, captionPng, out) {
  const list = path.join(WORK, `scene${i}.ffconcat`);
  concatList(frames, s.start, s.end, list);
  const d = s.end - s.start;
  run("ffmpeg", [
    "-y", "-f", "concat", "-safe", "0", "-i", list, "-loop", "1", "-i", captionPng,
    "-filter_complex",
    `[0:v]fps=${FPS},scale=${W}:${H}:flags=lanczos,setsar=1[v];` +
      `[1:v]format=rgba,fade=t=in:st=${CAPTION_IN}:d=0.35:alpha=1,fade=t=out:st=${(d - 0.55).toFixed(2)}:d=0.3:alpha=1[c];` +
      `[v][c]overlay=0:0:shortest=1,format=yuv420p`,
    "-t", d.toFixed(3), ...X264, out,
  ]);
  return d;
}

function joinWithCrossfades(parts, audio, out) {
  const inputs = parts.flatMap((p) => ["-i", p.file]);
  let chain = "";
  let prev = "[0:v]";
  for (let i = 1; i < parts.length; i++) {
    const label = i === parts.length - 1 ? "[x]" : `[x${i}]`;
    chain += `${prev}[${i}:v]xfade=transition=fade:duration=${XFADE}:offset=${parts[i].at.toFixed(3)}${label};`;
    prev = label;
  }
  const total = parts[parts.length - 1].at + parts[parts.length - 1].seconds;
  chain += `[x]fade=t=out:st=${(total - 0.6).toFixed(2)}:d=0.6,format=yuv420p[out]`;
  run("ffmpeg", [
    "-y", ...inputs, "-i", audio, "-filter_complex", chain, "-map", "[out]", "-map", `${parts.length}:a`,
    "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p", "-r", String(FPS),
    "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", out,
  ]);
}

// ---------------------------------------------------------------- sound design

/** Places every effect on the final timeline. `parts[i].at` is where segment i starts. */
function soundtrack(parts, scenes, clicks, total, file) {
  const mix = new Mix(total + 0.5);
  mix.pad(0, total);

  // Intro: a riser into a soft impact as the headline lands, a chime for the logo.
  mix.riser(0, INTRO.line1);
  mix.chime(INTRO.dot, [1318.5, 1975.5], 0.05, 0.6);
  mix.boom(INTRO.line1);
  mix.whoosh(INTRO.line1 - 0.2, 0.7, 0.12);
  for (let i = 0; i < 4; i++) mix.click(INTRO.chips + i * 0.08 + 0.05, 0.07);

  // A whoosh under every crossfade.
  parts.slice(1).forEach((p) => mix.whoosh(p.at - 0.2, 0.8, 0.16));

  // Scenes: a blip when each caption appears, and a click for every mouse click.
  scenes.forEach((s, i) => {
    const at = parts[i + 1].at;
    mix.blip(at + CAPTION_IN);
    clicks.filter((c) => c >= s.start && c < s.end).forEach((c) => mix.click(at + (c - s.start)));
  });

  // End card: ticks that slow down with the count-up, then a chord as the numbers land.
  const end = parts[parts.length - 1].at;
  for (let k = 0; k < 1; k += 0.07) {
    const e = 1 - Math.cbrt(1 - k); // inverse of the counter's ease-out, so ticks bunch at the start
    mix.tone(end + OUTRO.countFrom + e * (OUTRO.countTo - OUTRO.countFrom), 2100, { dur: 0.03, amp: 0.05, decay: 0.008 });
  }
  mix.chime(end + OUTRO.countTo, [440, 554.37, 659.25, 880], 0.06, 1.1);
  mix.blip(end + OUTRO.url, 0.05);

  mix.writeWav(file);
}

// ---------------------------------------------------------------- main

(async () => {
  run("ffmpeg", ["-version"]);
  fs.rmSync(WORK, { recursive: true, force: true });
  fs.mkdirSync(WORK, { recursive: true });

  const browser = await chromium.launch();
  try {
    console.log(`Recording walkthrough of ${APP}…`);
    const { frames, scenes, clicks } = await record(browser);
    console.log(`  captured ${frames.length} frames`);

    console.log("Rendering the animated intro and end cards…");
    const parts = [];
    const title = path.join(WORK, "seg-title.mp4");
    parts.push({ file: title, seconds: await renderAnimatedCard(browser, titleHtml(), TITLE_SECONDS, title) });

    console.log("Encoding scenes…");
    for (const [i, s] of scenes.entries()) {
      const png = path.join(WORK, `caption${i}.png`);
      await renderPng(browser, captionHtml(i + 1, s.kicker, s.text), png);
      const file = path.join(WORK, `seg-scene${i}.mp4`);
      parts.push({ file, seconds: sceneSegment(frames, s, i, png, file) });
    }
    const endFile = path.join(WORK, "seg-end.mp4");
    parts.push({ file: endFile, seconds: await renderAnimatedCard(browser, endHtml(), END_SECONDS, endFile) });

    // Segment i starts XFADE seconds before segment i-1 ends.
    parts.forEach((p, i) => (p.at = i === 0 ? 0 : parts[i - 1].at + parts[i - 1].seconds - XFADE));
    const total = parts[parts.length - 1].at + parts[parts.length - 1].seconds;

    console.log("Synthesising the soundtrack…");
    const wav = path.join(WORK, "soundtrack.wav");
    soundtrack(parts, scenes, clicks, total, wav);

    fs.mkdirSync(path.dirname(OUT), { recursive: true });
    joinWithCrossfades(parts, wav, OUT);
    console.log(`Wrote ${OUT} (${total.toFixed(1)} s)`);
  } finally {
    await browser.close();
    if (!process.env.KEEP_WORK) fs.rmSync(WORK, { recursive: true, force: true });
  }
})().catch((err) => {
  console.error(err.message || err);
  process.exit(1);
});
