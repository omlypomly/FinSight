#!/usr/bin/env node
/*
 * Generates a ~30-second FinSight demo video from the running app, using only code.
 *
 *   1. Playwright drives Chromium through a scripted walkthrough of the local app.
 *   2. Frames are captured with the Chrome DevTools screencast (sharper than
 *      Playwright's built-in VP8 recording), each with its capture timestamp.
 *   3. The title card, end card and captions are HTML rendered to PNG by the
 *      same browser, so they share the app's fonts and colours.
 *   4. ffmpeg cuts each scene out of the frame stream (loading time is dropped),
 *      overlays its caption, and joins everything with short crossfades.
 *
 * Usage (app running on :5173 with its API on :8000, see README):
 *   cd scripts/demo && npm install && node make-demo.cjs [output.mp4]
 * Env: APP_URL (default http://localhost:5173), KEEP_WORK=1 keeps the frames.
 */
const { chromium } = require("playwright");
const { spawnSync } = require("child_process");
const fs = require("fs");
const path = require("path");

const APP = (process.env.APP_URL || "http://localhost:5173").replace(/\/$/, "");
const OUT = path.resolve(process.argv[2] || path.join(__dirname, "out", "finsight-demo.mp4"));
const WORK = path.join(path.dirname(OUT), "work");
const W = 1600;
const H = 900;
const FPS = 30;
const XFADE = 0.4; // seconds of crossfade between segments

// Headline results shown on the end card. They come from docs/model-evaluation.md
// and docs/ieee-cis-supervised.md; update them here if the models are retrained.
const RESULTS = {
  synthetic: { value: "0.90", label: "PR-AUC on held-out synthetic data", note: "Isolation Forest · rule baseline 0.31" },
  ieee: { value: "0.51", label: "PR-AUC on real IEEE-CIS fraud", note: "Gradient boosting · 15× random, 590k transactions" },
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
  html, body { width: ${W}px; height: ${H}px; background: transparent; }
  body { font-family: Inter, ui-sans-serif, system-ui, sans-serif; color: #fff; -webkit-font-smoothing: antialiased; }
  .mono { font-family: "JetBrains Mono", "DejaVu Sans Mono", ui-monospace, Menlo, monospace; }
  .card { position: absolute; inset: 0; background:
            radial-gradient(900px 500px at 78% 18%, rgba(124, 58, 237, 0.22), transparent 70%),
            radial-gradient(800px 500px at 15% 90%, rgba(31, 92, 255, 0.20), transparent 70%), #000;
          display: flex; flex-direction: column; justify-content: center; padding: 0 140px; }
  .grid { position: absolute; inset: 0; background-image:
            linear-gradient(#120e1c 1px, transparent 1px), linear-gradient(90deg, #120e1c 1px, transparent 1px);
          background-size: 64px 64px; mask-image: radial-gradient(closest-side, #000, transparent); opacity: .8; }
  .brand { display: flex; align-items: center; gap: 14px; font-size: 22px; letter-spacing: .32em; font-weight: 700; }
  .dot { width: 14px; height: 14px; border-radius: 50%; background: #ff1744; box-shadow: 0 0 18px #ff1744; }
  .fin { color: #fff; } .sight { color: #ff1744; }
  .kicker { color: #c77dff; font-size: 15px; letter-spacing: .24em; text-transform: uppercase; }
`;

function titleHtml() {
  return `<style>${BASE_CSS}
    h1 { font-size: 74px; line-height: 1.06; letter-spacing: -0.035em; font-weight: 650; margin: 40px 0 28px; white-space: nowrap; }
    h1 em { font-style: normal; background: linear-gradient(90deg, #1f5cff, #b026ff); -webkit-background-clip: text; color: transparent; }
    p { font-size: 24px; color: #a3a1b3; }
    .stack { margin-top: 56px; display: flex; gap: 12px; }
    .stack span { border: 1px solid #1d1630; padding: 8px 14px; font-size: 14px; color: #a3a1b3; letter-spacing: .08em; }
  </style>
  <div class="card"><div class="grid"></div><div style="position:relative">
    <div class="brand mono"><span class="dot"></span><span><span class="fin">FIN</span><span class="sight">SIGHT</span></span></div>
    <h1>Machine-learning fraud detection<br>that <em>explains every alert</em>.</h1>
    <p>Anomaly scores, Shapley-value reasons and an honest evaluation on real fraud.</p>
    <div class="stack mono"><span>REACT + TS</span><span>FASTAPI</span><span>POSTGRESQL</span><span>SCIKIT-LEARN</span></div>
  </div></div>`;
}

function endHtml() {
  const stat = (s, color) => `
    <div class="stat"><div class="v" style="color:${color}">${s.value}</div>
      <div class="l">${s.label}</div><div class="n mono">${s.note}</div></div>`;
  return `<style>${BASE_CSS}
    .stats { display: grid; grid-template-columns: 1fr 1fr; gap: 28px; margin: 44px 0 48px; }
    .stat { border: 1px solid #1d1630; border-top: 2px solid #1f5cff; background: rgba(2,2,3,.75); padding: 34px 36px; }
    .stat:nth-child(2) { border-top-color: #b026ff; }
    .v { font-size: 104px; font-weight: 650; letter-spacing: -0.04em; line-height: 1; }
    .l { font-size: 26px; margin-top: 18px; }
    .n { font-size: 15px; color: #a3a1b3; margin-top: 10px; letter-spacing: .04em; }
    .foot { display: flex; justify-content: space-between; align-items: center; color: #a3a1b3; font-size: 18px; }
    .url { color: #fff; font-size: 20px; letter-spacing: .04em; }
  </style>
  <div class="card"><div class="grid"></div><div style="position:relative">
    <div class="kicker mono">Results · chronological held-out test sets</div>
    <div class="stats">${stat(RESULTS.synthetic, "#4d82ff")}${stat(RESULTS.ieee, "#c77dff")}</div>
    <div class="foot"><div class="brand mono" style="font-size:18px"><span class="dot"></span><span><span class="fin">FIN</span><span class="sight">SIGHT</span></span></div>
      <div class="url mono">github.com/omlypomly/finsight</div></div>
  </div></div>`;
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

async function renderPng(browser, html, file, transparent) {
  const page = await browser.newPage({ viewport: { width: W, height: H } });
  await page.setContent(html);
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: file, omitBackground: transparent });
  await page.close();
}

// ---------------------------------------------------------------- recording helpers

/** A visible cursor: headless screenshots never include the real one. */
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
    addEventListener("mousemove", (e) => {
      window.__demoCursor = `${e.clientX}px ${e.clientY}px`;
      c.style.translate = window.__demoCursor;
    }, true);
    addEventListener("mousedown", () => (c.style.scale = "0.65"), true);
    addEventListener("mouseup", () => (c.style.scale = "1"), true);
  };
  if (document.readyState === "loading") addEventListener("DOMContentLoaded", add);
  else add();
}

const ease = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);

function makeMouse(page) {
  let x = W * 0.6;
  let y = H * 0.55;
  return {
    async glide(tx, ty, ms = 700) {
      const [x0, y0] = [x, y];
      // Time-based, so a slow mouse.move round trip shortens the glide's frame rate, not its length.
      const t0 = Date.now();
      for (;;) {
        const k = Math.min(1, (Date.now() - t0) / ms);
        await page.mouse.move(x0 + (tx - x0) * ease(k), y0 + (ty - y0) * ease(k));
        if (k === 1) break;
        await sleep(12);
      }
      [x, y] = [tx, ty];
    },
    async glideTo(locator, ms, fx = 0.5, fy = 0.5) {
      await locator.scrollIntoViewIfNeeded();
      const b = await locator.boundingBox();
      if (!b) throw new Error(`Not visible: ${locator}`);
      await this.glide(b.x + b.width * fx, b.y + b.height * fy, ms);
    },
    async click() {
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
          const k = Math.min(1, (ts - start) / ms);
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
  const mouse = makeMouse(page);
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
    await mouse.glideTo(chart, 900, 0.18, 0.45);
    await mouse.glideTo(chart, 2600, 0.82, 0.45);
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
    await mouse.glideTo(node("Synthetic data"), 900);
    await sleep(500);
    await mouse.glideTo(node("Isolation Forest"), 900);
    await sleep(700);
    await mouse.glideTo(node("Gradient boosting"), 900);
    await mouse.click();
    await sleep(2100);
  });

  await tape.stop();
  await context.close();
  return { frames: tape.frames, scenes };
}

// ---------------------------------------------------------------- ffmpeg assembly

const X264 = ["-c:v", "libx264", "-preset", "medium", "-crf", "14", "-pix_fmt", "yuv420p", "-r", String(FPS)];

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
      `[1:v]format=rgba,fade=t=in:st=0.35:d=0.35:alpha=1,fade=t=out:st=${(d - 0.55).toFixed(2)}:d=0.3:alpha=1[c];` +
      `[v][c]overlay=0:0:shortest=1,format=yuv420p`,
    "-t", d.toFixed(3), ...X264, out,
  ]);
  return d;
}

function stillSegment(png, seconds, out) {
  // A slow 2% push-in keeps a static card from feeling frozen.
  const frames = Math.round(seconds * FPS);
  run("ffmpeg", [
    "-y", "-loop", "1", "-i", png, "-vf",
    `scale=${W * 2}:${H * 2},zoompan=z='1+0.02*on/${frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=${frames}:s=${W}x${H}:fps=${FPS},setsar=1,format=yuv420p`,
    "-frames:v", String(frames), ...X264, out,
  ]);
  return seconds;
}

function joinWithCrossfades(parts, out) {
  const inputs = parts.flatMap((p) => ["-i", p.file]);
  let chain = "";
  let prev = "[0:v]";
  let offset = 0;
  for (let i = 1; i < parts.length; i++) {
    offset += parts[i - 1].seconds - XFADE;
    const label = i === parts.length - 1 ? "[x]" : `[x${i}]`;
    chain += `${prev}[${i}:v]xfade=transition=fade:duration=${XFADE}:offset=${offset.toFixed(3)}${label};`;
    prev = label;
  }
  const total = parts.reduce((a, p) => a + p.seconds, 0) - XFADE * (parts.length - 1);
  chain += `[x]fade=t=in:st=0:d=0.5,fade=t=out:st=${(total - 0.6).toFixed(2)}:d=0.6,format=yuv420p[out]`;
  run("ffmpeg", [
    "-y", ...inputs, "-filter_complex", chain, "-map", "[out]",
    "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p", "-r", String(FPS),
    "-movflags", "+faststart", out,
  ]);
  return total;
}

// ---------------------------------------------------------------- main

(async () => {
  run("ffmpeg", ["-version"]);
  fs.rmSync(WORK, { recursive: true, force: true });
  fs.mkdirSync(WORK, { recursive: true });

  const browser = await chromium.launch();
  try {
    console.log("Rendering title, end card and captions…");
    await renderPng(browser, titleHtml(), path.join(WORK, "title.png"), false);
    await renderPng(browser, endHtml(), path.join(WORK, "end.png"), false);

    console.log(`Recording walkthrough of ${APP}…`);
    const { frames, scenes } = await record(browser);
    console.log(`  captured ${frames.length} frames`);
    for (const [i, s] of scenes.entries()) {
      await renderPng(browser, captionHtml(i + 1, s.kicker, s.text), path.join(WORK, `caption${i}.png`), true);
    }

    console.log("Encoding segments…");
    const parts = [{ file: path.join(WORK, "seg-title.mp4") }];
    parts[0].seconds = stillSegment(path.join(WORK, "title.png"), 3.0, parts[0].file);
    scenes.forEach((s, i) => {
      const file = path.join(WORK, `seg-scene${i}.mp4`);
      parts.push({ file, seconds: sceneSegment(frames, s, i, path.join(WORK, `caption${i}.png`), file) });
    });
    const endFile = path.join(WORK, "seg-end.mp4");
    parts.push({ file: endFile, seconds: stillSegment(path.join(WORK, "end.png"), 4.4, endFile) });

    fs.mkdirSync(path.dirname(OUT), { recursive: true });
    const total = joinWithCrossfades(parts, OUT);
    console.log(`Wrote ${OUT} (${total.toFixed(1)} s)`);
  } finally {
    await browser.close();
    if (!process.env.KEEP_WORK) fs.rmSync(WORK, { recursive: true, force: true });
  }
})().catch((err) => {
  console.error(err.message || err);
  process.exit(1);
});
