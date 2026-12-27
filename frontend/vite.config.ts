import { defineConfig } from "vite";
import { configDefaults } from "vitest/config";
import react from "@vitejs/plugin-react";

// In development, /api requests are proxied to the FastAPI server so the
// browser sees one origin and no CORS setup is needed.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": "http://localhost:8000",
    },
  },
  test: {
    css: true, // theme.test.ts checks the palettes in styles.css
    // Browser tests in e2e/ run with Playwright against the running stack, not Vitest.
    exclude: [...configDefaults.exclude, "e2e/**"],
  },
});
