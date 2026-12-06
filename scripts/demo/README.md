# Demo video generator

`make-demo.cjs` produces a ~30-second walkthrough video of FinSight using only code: no screen recorder and no video editor.

1. **Walkthrough.** Playwright drives Chromium through the app: Overview (spend chart, then the replay tape), Alerts queue, an alert's "Why this score" Shapley panel, and the Model lab pipeline map. A small cursor is drawn into the page because headless screenshots never include the real one.
2. **Capture.** Frames come from the Chrome DevTools screencast (JPEG, quality 95) with their capture timestamps. This is sharper than Playwright's built-in `recordVideo`, which encodes low-bitrate VP8.
3. **Cards and captions.** The title card, end card and caption pills are HTML pages rendered to PNG by the same browser, so they use the app's fonts and colours.
4. **Assembly.** ffmpeg cuts each scene out of the frame stream at its real timing (page loads between scenes are dropped), overlays the caption with a fade, and joins the segments with 0.4 s crossfades into an H.264 MP4.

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
