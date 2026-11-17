"""Run a Python tool from backend/.venv, from the repository root.

Used by the pre-commit hooks, so commits work even when the virtual environment
is not activated (for example from VS Code's Source Control panel), and the
hooks always use the exact tool versions pinned in backend/requirements-dev.txt.

    python scripts/backend_tool.py ruff check backend/app
    python scripts/backend_tool.py mypy --config-file backend/pyproject.toml backend/app

If backend/.venv does not exist (e.g. in a container), the current Python is used.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENV = ROOT / "backend" / ".venv"


def venv_python() -> str:
    for candidate in (VENV / "Scripts" / "python.exe", VENV / "bin" / "python"):
        if candidate.is_file():
            return str(candidate)
    return sys.executable


def main() -> int:
    if len(sys.argv) < 2:
        print("usage: python scripts/backend_tool.py <module> [args...]")
        return 2
    module, *args = sys.argv[1:]
    return subprocess.call([venv_python(), "-m", module, *args], cwd=ROOT)


if __name__ == "__main__":
    sys.exit(main())
