"""
No package ids in code (platform handoff, ground rule 3).

The handoff's requirement codes — the universal columns, outputs, sections, context
fields, derived labels, Platformisation requirements and the BO's rulings — live in the
docs only (``docs/schema.md`` is the code ↔ field mapping). Code, tests, scripts and
fixtures name the thing instead. This scans every line of them; there is no allow-list.

Fixtures are the JSON files under ``tests/fixtures`` and the ones under ``fixtures``
that the repository tracks — the untracked request bodies ``scripts/make_fixtures.py``
writes there are a tenant's export, not code.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = next(p for p in ROOT.glob("noveintel_*") if p.is_dir())

# Assembled at runtime so this file does not trip its own pattern.
_LETTERS = "".join(("U", "O", "S", "X", "D", "R"))
_CODE = (
    # A code as a word: a letter, a number, an optional decimal part or letter suffix —
    # never inside a word, a hex colour or a hyphenated id.
    rf"(?<![\w#-])[{_LETTERS}]\d+(?:\.\d+)*[a-z]?(?![\w])"
    # A BO ruling id.
    r"|\bC-\d+\b"
    # A code as one segment of an identifier, in either case.
    rf"|(?<=_)[{_LETTERS}{_LETTERS.lower()}]\d+[a-z]?(?=_|\b)"
)
PATTERN = re.compile(_CODE)


def _tracked(folder: Path) -> list[Path]:
    try:
        out = subprocess.run(["git", "ls-files", "--", "*.json"], cwd=folder, capture_output=True,
                             text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return []
    return [folder / line for line in out.splitlines() if "/" not in line]


def _files() -> list[Path]:
    files = [*PACKAGE.rglob("*.py"), *(ROOT / "tests").rglob("*.py"), *(ROOT / "scripts").glob("*.py"),
             *(ROOT / "tests" / "fixtures").glob("*.json")]
    if (ROOT / "fixtures").is_dir():
        files += _tracked(ROOT / "fixtures")
    return sorted(set(files))


def test_the_pattern_finds_codes_and_nothing_else():
    # Each sample is split in two so this file stays clean.
    hits = ["".join(parts) for parts in (("U", "1"), ("U", "25c"), ("X", "8a"), ("S", "3.2"), ("O", "33"),
                                         ("D", "12"), ("R", "7"), ("C-", "12"), ("test_x", "8_off"), ("_X", "8_KEYS"))]
    misses = ["M3.1", "C1", "#D9D9D9", "#7E2362", "2026-10-14", "§2.3", "o4-mini", "u1", "d9e1-4f0a-D123"]
    assert all(PATTERN.search(text) for text in hits)
    assert not [text for text in misses if PATTERN.search(text)]


def test_no_package_ids_in_code_tests_or_fixtures():
    found = []
    for path in _files():
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if PATTERN.search(line):
                found.append(f"{path.relative_to(ROOT)}:{number}: {line.strip()}")
    assert not found, "Requirement codes belong in the docs; name the thing instead:\n" + "\n".join(found)
