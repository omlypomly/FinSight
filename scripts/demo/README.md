# Demo video generator

`make-demo.cjs` produces a ~30-second walkthrough video of FinSight using only code: no screen recorder and no video editor.

1. **Walkthrough.** Playwright drives Chromium through the app: Overview (spend chart, then the replay tape), Alerts queue, an alert's "Why this score" Shapley panel, and the Model lab pipeline map. A cursor is drawn into the page because headless screenshots never include the real one. Its glides are animated in the page with `requestAnimationFrame`, so it moves smoothly even when Playwright's mouse events arrive unevenly.
2. **Capture.** Frames come from the Chrome DevTools screencast (JPEG, quality 95, about 50 frames a second) with their capture timestamps. This is sharper than Playwright's built-in `recordVideo`, which encodes low-bitrate VP8.
3. **Animated intro and end card.** Both are HTML/CSS animations rendered one frame at a time: before each screenshot the script sets every animation's clock to exactly `frame / 30` seconds. Motion is perfectly even, unlike a live capture or ffmpeg's `zoompan` (which wobbles because it rounds to whole pixels). The end card's numbers count up to the results.
4. **Sound.** `sfx.cjs` is a small synthesiser: every effect is built from sine waves and filtered noise, so there are no audio files and no licences. The script places effects on cues it records: a riser and soft impact for the intro, a whoosh under each crossfade, a blip as each caption appears, a click for each mouse click, and ticks plus a chord as the end-card numbers count up, over a quiet ambient pad.
5. **Assembly.** ffmpeg cuts each scene out of the frame stream at its real timing (page loads between scenes are dropped), fades the caption in and out, joins the segments with 0.4 s crossfades and muxes the audio into an H.264/AAC MP4.

## Run it

Start the database, API and frontend as in the main README (synthetic data loaded and the model trained), then:

```bash
cd scripts/demo
npm install                 # Playwright only
npx playwright install chromium   # first time, if you have no Playwright browser yet
node make-demo.cjs          # writes out/finsight-demo.mp4
```

Requires `ffmpeg` on your PATH. Options: pass an output path as the first argument, set `APP_URL` if the frontend is not on `http://localhost:5173`, and set `KEEP_WORK=1` to keep the captured frames and intermediate segments in `out/work/`.

The output is not committed (`out/` is ignored); the video is regenerated from the code.

The end card's headline numbers (0.90 and 0.51 PR-AUC) are constants at the top of the script, taken from `docs/model-evaluation.md` and `docs/ieee-cis-supervised.md`. Update them if the models change.
