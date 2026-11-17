// `npm run e2e:checks` (12.4): builds the app twice (as shipped, and with every text 40 %
// longer for the layout check), reports the bundle size, then runs the Playwright checks
// in e2e/checks/: page speed and contrast, keyboard use, 200 vehicles on the dashboard, the
// event log of a very busy region (13.6) and long texts. Arguments are passed on to
// Playwright (e.g. a file name to run one check).
import { spawnSync } from "node:child_process";

function run(command, args, env = {}) {
  const result = spawnSync(command, args, {
    stdio: "inherit",
    shell: process.platform === "win32", // npx is a .cmd file on Windows
    env: { ...process.env, ...env },
  });
  if (result.status !== 0) {
    process.exit(result.status ?? 1);
  }
}

run("npx", ["vite", "build"]);
run("node", ["scripts/check-bundle-size.mjs"]);
run("npx", ["vite", "build", "--outDir", "dist-long", "--emptyOutDir"], {
  VITE_LONG_TEXTS: "true",
});
run("npx", ["playwright", "test", "--project=checks", ...process.argv.slice(2)], {
  E2E_LONG_TEXTS_PORT: process.env.E2E_LONG_TEXTS_PORT ?? "4175",
});
