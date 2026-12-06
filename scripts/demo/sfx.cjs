/*
 * A tiny synthesiser for the demo's sound effects. Every sound is computed from
 * sine waves and filtered noise, so there are no audio files and no licences.
 *
 *   const mix = new Mix(seconds);
 *   mix.click(1.2); mix.whoosh(3.0, 0.6); ...
 *   mix.writeWav("out.wav");
 */
const fs = require("fs");

const SR = 48000;

/** Deterministic noise, so the same script always gives the same audio. */
function makeNoise(seed = 7) {
  let s = seed >>> 0;
  return () => {
    s = (s * 1664525 + 1013904223) >>> 0;
    return (s / 0xffffffff) * 2 - 1;
  };
}

/** Chamberlin state-variable filter: returns { low, band, high } per sample. */
function svf() {
  let low = 0;
  let band = 0;
  return (x, cutoff, q = 0.7) => {
    const f = 2 * Math.sin((Math.PI * Math.min(cutoff, SR / 6)) / SR);
    low += f * band;
    const high = x - low - (1 / q) * band;
    band += f * high;
    return { low, band, high };
  };
}

class Mix {
  constructor(seconds) {
    this.buf = new Float32Array(Math.ceil(seconds * SR));
    this.noise = makeNoise();
  }

  /** Adds fn(timeIntoSound, index) for `dur` seconds starting at `t`. */
  add(t, dur, fn) {
    const i0 = Math.max(0, Math.round(t * SR));
    const n = Math.min(this.buf.length - i0, Math.round(dur * SR));
    for (let i = 0; i < n; i++) this.buf[i0 + i] += fn(i / SR, i);
  }

  /** A sine with a short attack and exponential decay; the pitch can glide. */
  tone(t, freq, { dur = 0.4, amp = 0.2, attack = 0.004, decay = 0.12, to = freq } = {}) {
    let phase = 0;
    this.add(t, dur, (s) => {
      const f = freq + (to - freq) * Math.min(1, s / dur);
      phase += (2 * Math.PI * f) / SR;
      const env = Math.min(1, s / attack) * Math.exp(-s / decay);
      return Math.sin(phase) * env * amp;
    });
  }

  /** UI click: a very short filtered noise tick plus a high, fast-decaying ping. */
  click(t, amp = 0.32) {
    const f = svf();
    this.add(t, 0.03, (s) => f(this.noise(), 4200, 1.2).band * Math.exp(-s / 0.004) * amp * 1.6);
    this.tone(t, 2600, { dur: 0.06, amp: amp * 0.35, attack: 0.001, decay: 0.012 });
  }

  /** Soft two-note blip, used when a caption appears. */
  blip(t, amp = 0.09) {
    this.tone(t, 1175, { dur: 0.18, amp, decay: 0.05 });
    this.tone(t + 0.06, 1568, { dur: 0.25, amp: amp * 0.8, decay: 0.07 });
  }

  /** Air whoosh: noise through a band-pass whose centre sweeps up then down. */
  whoosh(t, dur = 0.6, amp = 0.22) {
    const f = svf();
    this.add(t, dur, (s) => {
      const k = s / dur;
      const env = Math.pow(Math.sin(Math.PI * k), 2);
      const cutoff = 400 + 3800 * Math.sin(Math.PI * Math.min(1, k * 1.1));
      return f(this.noise(), cutoff, 1.6).band * env * amp;
    });
  }

  /** Noise riser into a hit: a low-pass that opens over `dur` seconds. */
  riser(t, dur = 1.0, amp = 0.16) {
    const f = svf();
    this.add(t, dur, (s) => {
      const k = s / dur;
      return f(this.noise(), 200 + 5200 * k * k, 0.9).low * Math.pow(k, 2.2) * amp;
    });
  }

  /** Deep, soft impact: a sine falling from 90 Hz to 38 Hz. */
  boom(t, amp = 0.55) {
    this.tone(t, 90, { dur: 1.2, amp, attack: 0.006, decay: 0.32, to: 38 });
    this.click(t, 0.12);
  }

  /** Bell-like chord: each note with two quieter overtones and a long decay. */
  chime(t, freqs, amp = 0.07, decay = 0.9) {
    freqs.forEach((fr, i) => {
      const at = t + i * 0.045;
      this.tone(at, fr, { dur: decay * 4, amp, attack: 0.006, decay });
      this.tone(at, fr * 2.01, { dur: decay * 2, amp: amp * 0.3, attack: 0.004, decay: decay * 0.4 });
      this.tone(at, fr * 3.02, { dur: decay, amp: amp * 0.12, attack: 0.003, decay: decay * 0.2 });
    });
  }

  /** Quiet ambient pad under the whole video, so the effects don't sit on silence. */
  pad(t, dur, amp = 0.022) {
    const notes = [110, 164.81, 220, 277.18, 329.63]; // A2, E3, A3, C#4, E4
    const lp = svf();
    const phases = notes.map(() => 0);
    this.add(t, dur, (s) => {
      const fade = Math.min(1, s / 2.0, (dur - s) / 1.5);
      let x = 0;
      notes.forEach((fr, i) => {
        phases[i] += (2 * Math.PI * fr * (1 + 0.0015 * Math.sin(s * 0.7 + i))) / SR;
        x += Math.sin(phases[i]) * (0.6 + 0.4 * Math.sin(s * 0.5 + i * 1.3));
      });
      return lp(x, 900, 0.7).low * amp * Math.max(0, fade);
    });
  }

  /** Soft-clips, normalises to -1 dBFS and writes 16-bit stereo PCM. */
  writeWav(file) {
    let peak = 0;
    const out = this.buf.map((x) => Math.tanh(x * 1.2));
    for (const x of out) peak = Math.max(peak, Math.abs(x));
    const gain = peak > 0 ? 0.89 / peak : 1;
    const n = out.length;
    const data = Buffer.alloc(44 + n * 4);
    data.write("RIFF", 0);
    data.writeUInt32LE(36 + n * 4, 4);
    data.write("WAVEfmt ", 8);
    data.writeUInt32LE(16, 16);
    data.writeUInt16LE(1, 20); // PCM
    data.writeUInt16LE(2, 22); // stereo
    data.writeUInt32LE(SR, 24);
    data.writeUInt32LE(SR * 4, 28);
    data.writeUInt16LE(4, 32);
    data.writeUInt16LE(16, 34);
    data.write("data", 36);
    data.writeUInt32LE(n * 4, 40);
    for (let i = 0; i < n; i++) {
      const v = Math.round(Math.max(-1, Math.min(1, out[i] * gain)) * 32767);
      data.writeInt16LE(v, 44 + i * 4);
      data.writeInt16LE(v, 46 + i * 4);
    }
    fs.writeFileSync(file, data);
  }
}

module.exports = { Mix, SR };
