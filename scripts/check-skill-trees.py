#!/usr/bin/env python3
"""Reject file shapes inside skill trees that skill scanners do not read.

Skill scanners read SKILL.md and the scripts next to it. They skip test and
build files, so a malicious conftest.py or *.test.js inside a skill passes
them, and a test runner or an IDE then runs it on the installer's machine.
This marketplace has no reason to ship such files inside a skill, so this
check rejects them.

A skill tree is skills/<name>/ or plugins/<plugin>/skills/<name>/. Tests of a
plugin as a whole live in plugins/<plugin>/tests/, outside every skill tree,
where Bandit, ShellCheck and CodeQL read them.

Usage: python3 scripts/check-skill-trees.py [repo-root]
Exit 0 when no skill tree holds a rejected file, 1 otherwise.
"""

from __future__ import annotations

import fnmatch
import sys
from pathlib import Path

# File-name patterns that a test runner, a package manager, a build tool or a
# shell hook picks up and runs. Matched against the lowercased base name, so
# that a case-insensitive file system cannot slip "Conftest.py" past it.
REJECTED_NAMES = (
    "conftest.py",
    "pytest.ini",
    "tox.ini",
    "noxfile.py",
    "setup.py",
    "pyproject.toml",
    "test_*.py",
    "*_test.py",
    "*.test.*",
    "*.spec.*",
    "*.config.js",
    "*.config.cjs",
    "*.config.mjs",
    "*.config.ts",
    "*.config.cts",
    "*.config.mts",
    "package.json",
    "makefile",
    "gnumakefile",
    ".envrc",
)

# Directory names that a test runner treats as a test root, or that an IDE
# reads tasks from (a VS Code task can run when the folder opens).
REJECTED_DIRS = ("__tests__", ".vscode")


def skill_trees(root: Path) -> tuple[list[Path], list[Path]]:
    """Return (trees, symlinks). A symlinked tree, or a symlinked plugins/*/skills
    folder, is reported and not walked: it can lead out of the repository."""
    links: list[Path] = []
    trees: list[Path] = []
    candidates = list((root / "skills").glob("*"))
    for skills_dir in (root / "plugins").glob("*/skills"):
        if skills_dir.is_symlink():
            links.append(skills_dir)
            continue
        candidates += list(skills_dir.glob("*"))
    for p in candidates:
        if p.is_symlink():
            links.append(p)
        elif p.is_dir():
            trees.append(p)
    return sorted(trees), sorted(links)


def rejected_files(tree: Path) -> list[Path]:
    hits = []
    for path in sorted(tree.rglob("*")):
        if path.is_symlink():
            hits.append(path)  # a symlink can lead a scanner out of the tree
            continue
        if not path.is_file():
            continue
        name = path.name.lower()
        if any(fnmatch.fnmatchcase(name, pat) for pat in REJECTED_NAMES):
            hits.append(path)
        elif any(part.lower() in REJECTED_DIRS for part in path.relative_to(tree).parts):
            hits.append(path)
    return hits


def main(argv: list[str]) -> int:
    root = Path(argv[1] if len(argv) > 1 else ".").resolve()
    trees, links = skill_trees(root)
    if not trees and not links:
        print(f"{root}: no skill trees found under skills/ or plugins/*/skills/", file=sys.stderr)
        return 1
    hits = links + [h for t in trees for h in rejected_files(t)]
    for h in hits:
        kind = "symlink" if h.is_symlink() else "test, build or package file"
        print(f"{h.relative_to(root)}: {kind} inside a skill tree. Skill scanners do not read it.")
    if hits:
        print("Move tests to plugins/<plugin>/tests/ or scripts/tests/. See SECURITY.md.")
        return 1
    print(f"Checked {len(trees)} skill trees: no rejected files.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
