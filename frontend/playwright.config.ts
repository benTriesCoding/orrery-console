// Playwright end-to-end tests (12.2, requirements 13.1): the built app in a real browser against a
// real backend with the simulation running. `npm run e2e` builds the app, starts both
// (see e2e/backend.mjs) and stops them afterwards; nothing else needs to be running.
// First time only: `npx playwright install chromium` downloads the browser.
// Two projects: "chromium" runs the tests (*.spec.ts, `npm run e2e`); "checks" runs the
// 12.4 measurements in e2e/checks/ (*.check.ts, `npm run e2e:checks`), which also serve a
// second build with 40 % longer texts on E2E_LONG_TEXTS_PORT.
import { defineConfig, devices } from "@playwright/test";

const apiPort = process.env.E2E_API_PORT ?? "8100";
const webPort = process.env.E2E_WEB_PORT ?? "4174";
const baseURL = `http://127.0.0.1:${webPort}`;
// A browser installed elsewhere (e.g. a cloud machine's own Chromium) instead of
// Playwright's download.
const executablePath = process.env.E2E_CHROMIUM_PATH;
const longTextsPort = process.env.E2E_LONG_TEXTS_PORT;
const browser = {
  ...devices["Desktop Chrome"],
  viewport: { width: 1440, height: 900 },
  launchOptions: executablePath ? { executablePath } : {},
};

export default defineConfig({
  testDir: "./e2e",
  outputDir: "./test-results",
  fullyParallel: false, // one backend and one simulation: tests run one after another
  workers: 1,
  retries: 0,
  timeout: 90_000,
  expect: { timeout: 15_000 },
  reporter: [["list"], ["html", { open: "never", outputFolder: "playwright-report" }]],
  use: {
    baseURL,
    locale: "en-US",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    { name: "chromium", testMatch: /.*\.spec\.ts$/, use: browser },
    { name: "checks", testMatch: /checks\/.*\.check\.ts$/, use: browser },
  ],
  webServer: [
    {
      command: "node e2e/backend.mjs",
      url: `http://127.0.0.1:${apiPort}/api/v1/health`,
      timeout: 180_000,
      reuseExistingServer: false,
      stdout: "ignore",
      stderr: "pipe",
    },
    {
      // The production build (made by `npm run e2e` first), served by Vite's preview
      // server with the same /api proxy as `npm run dev`, pointed at the test backend.
      // Its stderr is not shown: the proxy reports every live connection a test closes.
      command: `npx vite preview --host 127.0.0.1 --port ${webPort}`,
      url: `${baseURL}/login`,
      timeout: 120_000,
      reuseExistingServer: false,
      stderr: "ignore",
      env: { API_PROXY_TARGET: `http://127.0.0.1:${apiPort}` },
    },
    ...(longTextsPort
      ? [
          {
            // The build with every text 40 % longer (made by `npm run e2e:checks`).
            command: `npx vite preview --host 127.0.0.1 --port ${longTextsPort} --outDir dist-long`,
            url: `http://127.0.0.1:${longTextsPort}/login`,
            timeout: 120_000,
            reuseExistingServer: false,
            stderr: "ignore" as const,
            env: { API_PROXY_TARGET: `http://127.0.0.1:${apiPort}` },
          },
        ]
      : []),
  ],
});
