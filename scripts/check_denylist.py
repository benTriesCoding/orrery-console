"""Confidentiality check (NFR-CONF-01, D-011): reject files containing deny-listed terms.

The terms live in .denylist.txt at the repository root: one term per line,
case-insensitive, lines starting with # are comments. That file is git-ignored,
so the terms themselves are never committed; .denylist.example.txt shows the format.

    python scripts/check_denylist.py FILE...   # what pre-commit runs on staged files
    python scripts/check_denylist.py --all     # scan every file tracked by git

Matches are reported by file, line and term NUMBER (its line in .denylist.txt),
never by the term itself, so the terms do not leak into terminal logs.
If .denylist.txt is missing, a warning is printed and the check passes,
so a fresh clone still works.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DENYLIST = ROOT / ".denylist.txt"
SKIP = {".denylist.txt", ".denylist.example.txt"}


def load_terms() -> list[tuple[int, str]] | None:
    if not DENYLIST.is_file():
        return None
    terms: list[tuple[int, str]] = []
    for number, line in enumerate(
        DENYLIST.read_text(encoding="utf-8-sig").splitlines(), 1
    ):
        term = line.strip()
        if term and not term.startswith("#"):
            terms.append((number, term.casefold()))
    return terms


def tracked_files() -> list[str]:
    output = subprocess.run(
        ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout
    return [line for line in output.splitlines() if line]


def scan(name: str, terms: list[tuple[int, str]]) -> list[str]:
    """Check one file (path relative to the repository root): its name and its lines."""
    hits: list[str] = []
    for number, term in terms:
        if term in name.casefold():
            hits.append(f"{name}: file name contains deny-listed term #{number}")
    try:
        text = (ROOT / name).read_bytes().decode("utf-8", errors="ignore")
    except OSError:
        return hits
    for line_number, line in enumerate(text.splitlines(), 1):
        folded = line.casefold()
        for number, term in terms:
            if term in folded:
                hits.append(
                    f"{name}:{line_number}: contains deny-listed term #{number}"
                )
    return hits


def main(argv: list[str]) -> int:
    terms = load_terms()
    if terms is None:
        print("WARNING: .denylist.txt not found - confidentiality check skipped.")
        print("         Copy .denylist.example.txt to .denylist.txt and add the terms.")
        return 0
    if not terms:
        print("WARNING: .denylist.txt has no terms - confidentiality check skipped.")
        return 0
    names = tracked_files() if argv in ([], ["--all"]) else argv
    hits: list[str] = []
    for name in (Path(item).as_posix() for item in names):
        if Path(name).name in SKIP or not (ROOT / name).is_file():
            continue
        hits.extend(scan(name, terms))
    if hits:
        print("Confidentiality check FAILED (NFR-CONF-01):")
        for hit in hits:
            print(f"  {hit}")
        print(
            "Remove these terms, or ask the project owner if one is a false positive."
        )
        return 1
    print(f"Confidentiality check passed ({len(names)} files, {len(terms)} terms).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
