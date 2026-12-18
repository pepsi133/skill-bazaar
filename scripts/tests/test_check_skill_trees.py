"""Unit tests for scripts/check-skill-trees.py.

Run with:
    python3 -m unittest discover -s scripts/tests -v
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parent.parent / "check-skill-trees.py"
_spec = importlib.util.spec_from_file_location("check_skill_trees", MODULE_PATH)
check_skill_trees = importlib.util.module_from_spec(_spec)
sys.modules["check_skill_trees"] = check_skill_trees
_spec.loader.exec_module(check_skill_trees)


def write(path: Path, content: str = "x\n") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def run(root: Path) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = check_skill_trees.main(["check-skill-trees.py", str(root)])
    return code, out.getvalue()


class CheckSkillTreesTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        write(self.root / "skills/alpha/SKILL.md")
        write(self.root / "skills/alpha/scripts/fetch.cjs")
        write(self.root / "skills/alpha/references/notes.md")
        write(self.root / "plugins/beta/skills/gamma/SKILL.md")
        # Plugin-level tests sit outside every skill tree and are allowed.
        write(self.root / "plugins/beta/tests/test_gate.py")
        write(self.root / "plugins/beta/tests/state.test.js")
        write(self.root / "plugins/beta/package.json", "{}\n")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_clean_tree_passes(self) -> None:
        code, out = run(self.root)
        self.assertEqual(code, 0, out)
        self.assertIn("Checked 2 skill trees", out)

    def test_rejected_names_fail(self) -> None:
        cases = [
            "skills/alpha/scripts/conftest.py",
            "skills/alpha/scripts/test_fetch.py",
            "skills/alpha/scripts/fetch_test.py",
            "skills/alpha/fetch.test.ts",
            "skills/alpha/fetch.spec.js",
            "skills/alpha/vitest.config.mjs",
            "skills/alpha/package.json",
            "skills/alpha/pytest.ini",
            "plugins/beta/skills/gamma/Makefile",
            "plugins/beta/skills/gamma/GNUmakefile",
            "plugins/beta/skills/gamma/__tests__/helper.js",
            "skills/alpha/Conftest.py",
            "skills/alpha/Package.JSON",
            "skills/alpha/setup.py",
            "skills/alpha/pyproject.toml",
            "skills/alpha/vite.config.mts",
            "skills/alpha/.envrc",
            "skills/alpha/.vscode/tasks.json",
        ]
        for rel in cases:
            with self.subTest(rel=rel):
                write(self.root / rel)
                code, out = run(self.root)
                self.assertEqual(code, 1, out)
                self.assertIn(rel, out)
                (self.root / rel).unlink()
        code, out = run(self.root)
        self.assertEqual(code, 0, out)

    @unittest.skipIf(os.name == "nt", "symlinks need privileges on Windows")
    def test_symlink_fails(self) -> None:
        link = self.root / "skills/alpha/scripts/outside"
        link.symlink_to(self.root / "plugins/beta/tests")
        code, out = run(self.root)
        self.assertEqual(code, 1, out)
        self.assertIn("symlink", out)

    @unittest.skipIf(os.name == "nt", "symlinks need privileges on Windows")
    def test_symlinked_tree_root_fails(self) -> None:
        elsewhere = self.root / "elsewhere"
        write(elsewhere / "SKILL.md")
        (self.root / "skills/linked").symlink_to(elsewhere, target_is_directory=True)
        code, out = run(self.root)
        self.assertEqual(code, 1, out)
        self.assertIn("skills/linked: symlink", out)

    @unittest.skipIf(os.name == "nt", "symlinks need privileges on Windows")
    def test_symlinked_plugin_skills_dir_fails(self) -> None:
        elsewhere = self.root / "elsewhere"
        write(elsewhere / "delta/SKILL.md")
        (self.root / "plugins/epsilon").mkdir()
        (self.root / "plugins/epsilon/skills").symlink_to(elsewhere, target_is_directory=True)
        code, out = run(self.root)
        self.assertEqual(code, 1, out)
        self.assertIn("plugins/epsilon/skills: symlink", out)

    @unittest.skipIf(os.name == "nt", "symlinks need privileges on Windows")
    def test_symlinked_dir_inside_tree_fails(self) -> None:
        (self.root / "skills/alpha/linkdir").symlink_to(self.root / "plugins/beta", target_is_directory=True)
        code, out = run(self.root)
        self.assertEqual(code, 1, out)
        self.assertIn("skills/alpha/linkdir: symlink", out)

    def test_no_skill_trees_fails(self) -> None:
        with tempfile.TemporaryDirectory() as empty:
            code, out = run(Path(empty))
        self.assertEqual(code, 1, out)


if __name__ == "__main__":
    unittest.main()
