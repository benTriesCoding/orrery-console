// Vite settings: the dev server (`npm run dev`), the production build (`npm run build`)
// and the tests (`npm test`, Vitest reads the `test` section).
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// Every /api request (including the live WebSocket from Phase 4) goes to the backend,
// so the browser only ever talks to one origin: the session cookie (Path=/api) and the
// CSRF header work without any CORS setup (D-006). 127.0.0.1 rather than "localhost":
// Node may resolve "localhost" to the IPv6 address ::1, where uvicorn is not listening.
// changeOrigin stays false, so the backend sees the browser's own Host header.
// API_PROXY_TARGET points it elsewhere: the end-to-end tests use their own backend (12.2).
const apiProxy = {
  "/api": {
    target: process.env.API_PROXY_TARGET ?? "http://127.0.0.1:8000",
    ws: true,
    changeOrigin: false,
  },
};

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true, // fail instead of silently moving to another port
    proxy: apiProxy,
  },
  preview: {
    port: 4173,
    strictPort: true,
    proxy: apiProxy,
  },
  build: {
    sourcemap: true,
  },
  test: {
    environment: "jsdom", // a simulated browser inside Node
    setupFiles: ["./src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}", "scripts/**/*.test.ts"],
    restoreMocks: true,
    unstubGlobals: true, // undo vi.stubGlobal (e.g. a fake fetch) after every test
    // Whole-app tests (login, sidebar, header) take a few seconds each; slower computers
    // need more than Vitest's default 5 s per test. A full run (files in parallel) is about
    // twice as slow per test as running one file, and on the developer laptop the longest
    // (registering a banner with its image) took 52 s of the 60 s allowed, hence 120 s
    // (D-185; was 60 s, D-107, and 30 s, D-058). A real hang still fails within 2 minutes.
    testTimeout: 120_000,
  },
});
