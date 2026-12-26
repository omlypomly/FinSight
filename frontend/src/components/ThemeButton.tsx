import { Moon, Sun } from "lucide-react";
import { otherTheme, setTheme, useTheme } from "../lib/theme";

/** Switches between light and dark. The label names what a click does. */
export function ThemeButton() {
  const next = otherTheme(useTheme());
  const Icon = next === "dark" ? Moon : Sun;
  const label = next === "dark" ? "Dark mode" : "Light mode";
  return (
    <button type="button" className="theme-btn" onClick={() => setTheme(next)} aria-label={label} title={label}>
      <Icon key={next} className="icon" aria-hidden />
      <span>{label}</span>
    </button>
  );
}
