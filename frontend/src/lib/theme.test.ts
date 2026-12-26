/// <reference types="vite/client" />
import { describe, expect, it } from "vitest";
import html from "../../index.html?raw";
import css from "../styles.css?raw";
import { THEME_KEY, otherTheme, parseTheme } from "./theme";

/** Custom properties declared in the first block that opens with ``selector {``. */
function tokens(css: string, selector: string): Map<string, string> {
  const start = css.indexOf(`${selector} {`);
  const body = css.slice(start, css.indexOf("\n}", start));
  return new Map([...body.matchAll(/^\s*(--[\w-]+):\s*([^;]+);/gm)].map((m) => [m[1], m[2]]));
}

function contrast(a: string, b: string): number {
  const lum = (hex: string) => {
    const [r, g, bl] = [1, 3, 5].map((i) => {
      const c = parseInt(hex.slice(i, i + 2), 16) / 255;
      return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * bl;
  };
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

describe("theme", () => {
  it("is light unless dark was saved", () => {
    expect(parseTheme("dark")).toBe("dark");
    for (const v of ["light", null, undefined, "", "blue"]) expect(parseTheme(v)).toBe("light");
    expect(otherTheme("light")).toBe("dark");
    expect(otherTheme("dark")).toBe("light");
  });

  it("is applied before first paint from the same storage key", () => {
    expect(html).toContain(`localStorage.getItem("${THEME_KEY}")`);
  });
});

describe("palettes", () => {
  const light = tokens(css, ":root");
  const dark = tokens(css, ':root[data-theme="dark"]');

  it("dark replaces every colour the light theme defines", () => {
    const colours = [...light].filter(([, v]) => /#|rgba?\(/.test(v)).map(([k]) => k);
    expect(colours.length).toBeGreaterThan(15);
    expect(colours.filter((k) => !dark.has(k))).toEqual([]);
  });

  it.each([["light", light], ["dark", new Map([...light, ...dark])]])("%s text meets WCAG AA (4.5:1)", (_, t) => {
    const pairs = ["--text", "--text-2", "--muted", "--accent-text", "--danger", "--amber", "--ok"].flatMap((fg) =>
      ["--bg", "--surface", "--surface-2"].map((bg) => [fg, bg]),
    );
    pairs.push(["--on-accent", "--accent-fill"], ["--on-accent", "--accent-fill-hover"], ["--on-danger", "--danger"]);
    const low = pairs.filter(([fg, bg]) => contrast(t.get(fg)!, t.get(bg)!) < 4.5);
    expect(low).toEqual([]);
  });
});
