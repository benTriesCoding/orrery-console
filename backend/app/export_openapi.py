"""Write the API's OpenAPI document to docs/openapi.json (requirements 7, PLAN 7.6).

FastAPI's generated document is the API contract and is committed at each milestone.
Run from the backend/ folder (no running server needed; settings come from .env):
    python -m app.export_openapi
"""

import json
import sys
from pathlib import Path

from app.core.config import REPO_ROOT
from app.main import create_app

DEFAULT_TARGET = REPO_ROOT / "docs" / "openapi.json"


def export(target: Path = DEFAULT_TARGET) -> int:
    """Write the document (UTF-8, LF, two-space indent) and return the number of paths."""
    schema = create_app().openapi()
    text = json.dumps(schema, indent=2, ensure_ascii=False) + "\n"
    target.write_text(text, encoding="utf-8", newline="\n")
    return len(schema.get("paths", {}))


def main() -> None:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_TARGET
    paths = export(target)
    print(f"OpenAPI document written to {target} ({paths} paths)")


if __name__ == "__main__":
    main()
