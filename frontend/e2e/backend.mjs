// Starts the backend for the end-to-end tests (12.2): a fresh database in e2e/.data/ on
// every run, migrations and the demo seed, then uvicorn on E2E_API_PORT (default 8100),
// so the tests never touch the database of `npm run dev` or Docker.
// Uses the backend's own virtual environment (backend/.venv) on Windows and Linux.
// The simulation runs all day and 10 times faster, so vehicles move at any hour.
import { spawn, spawnSync } from "node:child_process";
import { existsSync, mkdirSync, rmSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const backend = resolve(here, "..", "..", "backend");
const python =
  process.platform === "win32"
    ? join(backend, ".venv", "Scripts", "python.exe")
    : join(backend, ".venv", "bin", "python");
if (!existsSync(python)) {
  console.error(`No backend virtual environment at ${python}. Set up backend/.venv first.`);
  process.exit(1);
}

const data = join(here, ".data");
rmSync(data, { recursive: true, force: true });
mkdirSync(join(data, "uploads"), { recursive: true });
const port = process.env.E2E_API_PORT ?? "8100";

const env = {
  ...process.env,
  // Forward slashes: SQLAlchemy reads "sqlite+aiosqlite:///C:/..." on Windows too.
  DATABASE_URL: `sqlite+aiosqlite:///${join(data, "e2e.db").replaceAll("\\", "/")}`,
  UPLOAD_DIR: join(data, "uploads"),
  SIM_ENABLED: "true",
  SIM_ALL_DAY: "true",
  SIM_SPEED: "10",
  SIM_BACKFILL_DAYS: "2",
};

for (const args of [
  ["-m", "alembic", "upgrade", "head"],
  ["-m", "app.seed"],
]) {
  const step = spawnSync(python, args, { cwd: backend, env, stdio: "inherit" });
  if (step.status !== 0) {
    console.error(`backend setup failed: python ${args.join(" ")}`);
    process.exit(step.status ?? 1);
  }
}

const server = spawn(
  python,
  ["-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", port],
  { cwd: backend, env, stdio: "inherit" },
);
server.on("exit", (code) => process.exit(code ?? 0));
for (const signal of ["SIGINT", "SIGTERM"]) {
  process.on(signal, () => server.kill(signal));
}
