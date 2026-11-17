"""Run a frontend tool (npm script or package binary) from the repository root.

Used by the pre-commit hooks, like scripts/backend_tool.py: commits work from any
folder and from VS Code's Source Control panel, and the hooks always use the exact
tool versions pinned in frontend/package-lock.json (nothing is downloaded).

    python scripts/frontend_tool.py run typecheck                     # npm run typecheck
    python scripts/frontend_tool.py exec eslint frontend/src/App.tsx  # npm exec eslint ...

pre-commit passes file names relative to the repository root ("frontend/src/App.tsx");
the tools run inside frontend/, so the "frontend/" prefix is removed first.
"""

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend"
PREFIX = "frontend/"


def to_frontend_path(arg: str) -> str:
    normalized = arg.replace("\\", "/")
    return normalized[len(PREFIX) :] if normalized.startswith(PREFIX) else arg


def main() -> int:
    if len(sys.argv) < 3 or sys.argv[1] not in ("run", "exec"):
        print("usage: python scripts/frontend_tool.py run|exec <name> [args...]")
        return 2
    # Windows: Node's folder has "npm" (a Unix shell script) and "npm.cmd"; we need the latter.
    npm = shutil.which("npm.cmd") or shutil.which("npm")
    if npm is None:
        print("npm not found on PATH: install Node.js (see docs/PLAN.md, Phase 3).")
        return 1
    if not (FRONTEND / "node_modules").is_dir():
        print("frontend/node_modules is missing: run `npm install` in frontend/.")
        return 1

    mode, name, *rest = sys.argv[1:]
    args = [to_frontend_path(arg) for arg in rest]
    if mode == "run":
        command = [npm, "run", "--silent", name, *(["--", *args] if args else [])]
    else:
        command = [npm, "exec", "--no", "--", name, *args]  # --no: never download
    return subprocess.call(command, cwd=FRONTEND)


if __name__ == "__main__":
    sys.exit(main())
