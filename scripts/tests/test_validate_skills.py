"""Unit tests for scripts/validate-skills.py.

Run with:
    python3 -m unittest discover -s scripts/tests -v

Each test builds a minimal, self-contained repo tree under a TemporaryDirectory
and runs the validator's checks against it directly (via importlib, since the
module lives at scripts/validate-skills.py — a filename that isn't a valid
Python module name for a plain `import`).
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parent.parent / "validate-skills.py"
_spec = importlib.util.spec_from_file_location("validate_skills", MODULE_PATH)
validate_skills = importlib.util.module_from_spec(_spec)
sys.modules["validate_skills"] = validate_skills
_spec.loader.exec_module(validate_skills)


VALID_DESCRIPTION = "Does a thing. Use this when the user asks for the thing."


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def make_valid_repo(root: Path) -> None:
    """Populate `root` with a minimal repo tree that should pass every check."""
    # A valid top-level skill.
    write(
        root / "skills" / "sample-skill" / "SKILL.md",
        f"---\nname: sample-skill\ndescription: {VALID_DESCRIPTION}\n---\n\n# Sample Skill\n\nBody.\n",
    )

    # A valid plugin, using the flat plugin.json location.
    write(
        root / "plugins" / "sample-plugin" / "plugin.json",
        json.dumps({"name": "sample-plugin", "description": "A sample plugin.", "version": "0.1.0"}),
    )
    # A valid plugin-scoped skill.
    write(
        root / "plugins" / "sample-plugin" / "skills" / "inner-skill" / "SKILL.md",
        f"---\nname: inner-skill\ndescription: {VALID_DESCRIPTION}\n---\n\n# Inner Skill\n\nBody.\n",
    )

    # The repo root is itself listed in the marketplace, so it needs a manifest.
    write(
        root / ".claude-plugin" / "plugin.json",
        json.dumps({"name": "root", "description": "The repo itself.", "version": "0.1.0"}),
    )

    # Marketplace manifest referencing both the plugin dir and the repo root.
    write(
        root / ".claude-plugin" / "marketplace.json",
        json.dumps(
            {
                "organization": "example",
                "description": "Example marketplace.",
                "plugins": [
                    {"name": "sample-plugin", "source": "plugins/sample-plugin", "description": "A sample plugin."},
                    {"name": "root", "source": ".", "description": "The repo itself."},
                ],
            }
        ),
    )

    # Roadmap files, one per status directory.
    write(
        root / "roadmap" / "backlog" / "idea-one.md",
        "---\ntype: skill\nproposed_by: someone\ncreated: 2026-01-02\n---\n\n# Idea One\n",
    )
    write(root / "roadmap" / "in-progress" / ".gitkeep", "")
    write(
        root / "roadmap" / "done" / "idea-two.md",
        "---\ntype: meta\nproposed_by: someone\ncreated: 2026-01-02\noutcome: implemented\n---\n\n# Idea Two\n",
    )


class ValidRepoTest(unittest.TestCase):
    def test_valid_repo_has_no_problems(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_valid_repo(root)
            problems = validate_skills.check_skill_dirs(root)
            for skill_md in validate_skills.find_skill_md_files(root):
                problems.extend(validate_skills.check_skill_md(skill_md, root))
            problems.extend(validate_skills.check_plugins(root))
            problems.extend(validate_skills.check_marketplace_json(root))
            problems.extend(validate_skills.check_roadmap(root))
            self.assertEqual([str(p) for p in problems], [])


class SkillMdTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def _write_skill(self, dirname: str, content: str) -> Path:
        path = self.root / "skills" / dirname / "SKILL.md"
        write(path, content)
        return path

    def test_missing_frontmatter(self):
        path = self._write_skill("no-frontmatter", "# Just a heading\n\nNo frontmatter here.\n")
        problems = validate_skills.check_skill_md(path, self.root)
        self.assertTrue(any("missing YAML frontmatter" in p.message for p in problems))

    def test_missing_name_field(self):
        path = self._write_skill(
            "missing-name", f"---\ndescription: {VALID_DESCRIPTION}\n---\n\nBody.\n"
        )
        problems = validate_skills.check_skill_md(path, self.root)
        self.assertTrue(any("missing required 'name'" in p.message for p in problems))

    def test_missing_description_field(self):
        path = self._write_skill("missing-desc", "---\nname: missing-desc\n---\n\nBody.\n")
        problems = validate_skills.check_skill_md(path, self.root)
        self.assertTrue(any("missing required 'description'" in p.message for p in problems))

    def test_name_does_not_match_directory(self):
        path = self._write_skill(
            "actual-dir-name",
            f"---\nname: different-name\ndescription: {VALID_DESCRIPTION}\n---\n\nBody.\n",
        )
        problems = validate_skills.check_skill_md(path, self.root)
        self.assertTrue(any("does not match directory" in p.message for p in problems))

    def test_directory_not_kebab_case(self):
        path = self._write_skill(
            "Not_Kebab_Case",
            f"---\nname: Not_Kebab_Case\ndescription: {VALID_DESCRIPTION}\n---\n\nBody.\n",
        )
        problems = validate_skills.check_skill_md(path, self.root)
        self.assertTrue(any("not kebab-case" in p.message for p in problems))

    def test_name_field_not_kebab_case(self):
        path = self._write_skill(
            "double--hyphen",
            f"---\nname: double--hyphen\ndescription: {VALID_DESCRIPTION}\n---\n\nBody.\n",
        )
        problems = validate_skills.check_skill_md(path, self.root)
        self.assertTrue(any("not valid kebab-case" in p.message for p in problems))

    def test_description_empty(self):
        path = self._write_skill(
            "empty-desc", "---\nname: empty-desc\ndescription: \"\"\n---\n\nBody.\n"
        )
        problems = validate_skills.check_skill_md(path, self.root)
        self.assertTrue(any("is empty" in p.message for p in problems))

    def test_description_too_long(self):
        long_desc = "x" * 1025
        path = self._write_skill(
            "long-desc", f"---\nname: long-desc\ndescription: {long_desc}\n---\n\nBody.\n"
        )
        problems = validate_skills.check_skill_md(path, self.root)
        self.assertTrue(any("max is 1024" in p.message for p in problems))

    def test_description_over_400_warns_and_does_not_fail(self):
        desc = "x" * 401
        path = self._write_skill(
            "wordy-desc", f"---\nname: wordy-desc\ndescription: {desc}\n---\n\nBody.\n"
        )
        self.assertEqual(validate_skills.check_skill_md(path, self.root), [])
        warnings = validate_skills.warn_skill_md(path, self.root)
        self.assertEqual(len(warnings), 1)
        self.assertEqual(
            str(warnings[0]),
            "skills/wordy-desc/SKILL.md: warning: 'description' is 401 characters, "
            "over the soft limit of 400",
        )

    def test_description_of_400_does_not_warn(self):
        desc = "x" * 400
        path = self._write_skill(
            "even-desc", f"---\nname: even-desc\ndescription: {desc}\n---\n\nBody.\n"
        )
        self.assertEqual(validate_skills.warn_skill_md(path, self.root), [])

    def test_description_over_cap_fails_and_does_not_also_warn(self):
        desc = "x" * 1025
        path = self._write_skill(
            "huge-desc", f"---\nname: huge-desc\ndescription: {desc}\n---\n\nBody.\n"
        )
        self.assertTrue(validate_skills.check_skill_md(path, self.root))
        self.assertEqual(validate_skills.warn_skill_md(path, self.root), [])

    def test_tab_character_in_frontmatter(self):
        path = self._write_skill(
            "has-tab",
            "---\nname: has-tab\ndescription:\tTabbed description here.\n---\n\nBody.\n",
        )
        problems = validate_skills.check_skill_md(path, self.root)
        self.assertTrue(any("tab character" in p.message for p in problems))

    def test_platform_execution_notes_not_last(self):
        body = (
            f"---\nname: notes-not-last\ndescription: {VALID_DESCRIPTION}\n---\n\n"
            "## Platform execution notes\n\nSome notes.\n\n"
            "## Trailing Section\n\nMore content after the notes.\n"
        )
        path = self._write_skill("notes-not-last", body)
        problems = validate_skills.check_skill_md(path, self.root)
        self.assertTrue(any("must be the last H2" in p.message for p in problems))

    def test_platform_execution_notes_last_is_fine(self):
        body = (
            f"---\nname: notes-last\ndescription: {VALID_DESCRIPTION}\n---\n\n"
            "## Some Section\n\nContent.\n\n"
            "## Platform execution notes\n\nNotes at the end.\n"
        )
        path = self._write_skill("notes-last", body)
        problems = validate_skills.check_skill_md(path, self.root)
        self.assertEqual([str(p) for p in problems], [])

    def test_flow_list_is_accepted_opaquely(self):
        path = self._write_skill(
            "flow-collection",
            f"---\nname: flow-collection\ndescription: {VALID_DESCRIPTION}\n"
            "allowed-tools: [Read, Grep, Glob]\n---\n\nBody.\n",
        )
        problems = validate_skills.check_skill_md(path, self.root)
        self.assertEqual([str(p) for p in problems], [])
        fields = validate_skills.parse_flat_frontmatter(
            "allowed-tools: [Read, Grep, Glob]\n"
        )
        self.assertEqual(fields["allowed-tools"], "[Read, Grep, Glob]")

    def test_metadata_map_is_accepted_opaquely(self):
        path = self._write_skill(
            "meta-map",
            f"---\nname: meta-map\ndescription: {VALID_DESCRIPTION}\n"
            "metadata:\n  author: someone\n  version: 1.2.3\n"
            "hooks:\n  PreToolUse:\n    - matcher: Bash\n"
            "---\n\nBody.\n",
        )
        problems = validate_skills.check_skill_md(path, self.root)
        self.assertEqual([str(p) for p in problems], [])

    def test_block_list_is_accepted_opaquely(self):
        # Both the indented and the column-0 block-sequence styles are legal
        # YAML for a list value, and both must survive the parser.
        indented = validate_skills.parse_flat_frontmatter(
            "allowed-tools:\n  - Read\n  - Grep\nname: listy\n"
        )
        self.assertEqual(indented["name"], "listy")
        self.assertIn("Read", indented["allowed-tools"])
        flush = validate_skills.parse_flat_frontmatter(
            "allowed-tools:\n- Read\n- Grep\nname: listy\n"
        )
        self.assertEqual(flush["name"], "listy")
        self.assertIn("Grep", flush["allowed-tools"])

    def test_key_with_no_value_and_no_block_is_a_null(self):
        fields = validate_skills.parse_flat_frontmatter("name: dangling\ndescription:\n")
        self.assertEqual(fields["description"], "")
        path = self._write_skill("null-desc", "---\nname: null-desc\ndescription:\n---\n\nBody.\n")
        problems = validate_skills.check_skill_md(path, self.root)
        self.assertTrue(any("description" in str(p) for p in problems))

    def test_full_line_comments_are_skipped(self):
        fields = validate_skills.parse_flat_frontmatter(
            "# leading comment\nname: commented\n  # indented comment\ndescription: keep # inline\n"
        )
        self.assertEqual(fields["name"], "commented")
        self.assertEqual(fields["description"], "keep # inline")

    def test_plain_multi_line_scalar_folds_into_one_value(self):
        body = (
            "---\nname: plain-multiline\n"
            "description: A description that runs on\n"
            "  across a second line\n  and a third.\n---\n\nBody.\n"
        )
        path = self._write_skill("plain-multiline", body)
        problems = validate_skills.check_skill_md(path, self.root)
        self.assertEqual([str(p) for p in problems], [])
        fields = validate_skills.parse_flat_frontmatter(
            "description: A description that runs on\n  across a second line\n  and a third.\n"
        )
        self.assertEqual(
            fields["description"],
            "A description that runs on across a second line and a third.",
        )

    def test_duplicate_key_is_rejected(self):
        with self.assertRaises(validate_skills.FrontmatterError):
            validate_skills.parse_flat_frontmatter("name: one\nname: two\n")
        path = self._write_skill(
            "dupe-key",
            f"---\nname: dupe-key\ndescription: {VALID_DESCRIPTION}\n"
            f"description: {VALID_DESCRIPTION}\n---\n\nBody.\n",
        )
        problems = validate_skills.check_skill_md(path, self.root)
        self.assertTrue(any("duplicate key" in p.message for p in problems))

    def test_folded_block_turns_a_blank_line_into_a_newline(self):
        fields = validate_skills.parse_flat_frontmatter(
            "description: >-\n  First paragraph.\n\n  Second paragraph.\n"
        )
        self.assertEqual(fields["description"], "First paragraph.\nSecond paragraph.")

    def test_quote_stripping_only_applies_to_a_single_quoted_scalar(self):
        fields = validate_skills.parse_flat_frontmatter(
            'a: "hello"\n' "b: \"a\" or \"b\"\n" "c: 'single'\n"
        )
        self.assertEqual(fields["a"], "hello")
        self.assertEqual(fields["b"], '"a" or "b"')
        self.assertEqual(fields["c"], "single")

    def test_utf8_bom_before_frontmatter_is_tolerated(self):
        path = self._write_skill(
            "bom-skill",
            f"\ufeff---\nname: bom-skill\ndescription: {VALID_DESCRIPTION}\n---\n\nBody.\n",
        )
        problems = validate_skills.check_skill_md(path, self.root)
        self.assertEqual([str(p) for p in problems], [])

    def test_name_longer_than_64_characters(self):
        long_name = "a-" * 32 + "a"  # 65 characters, still valid kebab-case
        self.assertEqual(len(long_name), 65)
        path = self._write_skill(
            long_name,
            f"---\nname: {long_name}\ndescription: {VALID_DESCRIPTION}\n---\n\nBody.\n",
        )
        problems = validate_skills.check_skill_md(path, self.root)
        self.assertTrue(any("max is 64" in p.message for p in problems))

    def test_skill_directory_without_skill_md_is_reported(self):
        write(self.root / "skills" / "empty-skill" / "README.md", "nothing here\n")
        write(
            self.root / "plugins" / "p" / "skills" / "hollow" / "notes.md",
            "nothing here\n",
        )
        # Dot-directories and loose files are not skill directories.
        write(self.root / "skills" / ".hidden" / "README.md", "ignored\n")
        write(self.root / "skills" / "loose.md", "ignored\n")
        problems = validate_skills.check_skill_dirs(self.root)
        messages = sorted(str(p) for p in problems)
        self.assertEqual(
            messages,
            ["plugins/p/skills/hollow: directory has no SKILL.md",
             "skills/empty-skill: directory has no SKILL.md"],
        )

    def test_multi_line_block_scalar_description_is_supported(self):
        body = (
            "---\nname: block-desc\ndescription: >-\n"
            "  A description that wraps\n  across multiple lines.\n---\n\nBody.\n"
        )
        path = self._write_skill("block-desc", body)
        problems = validate_skills.check_skill_md(path, self.root)
        self.assertEqual([str(p) for p in problems], [])

    def test_plain_folded_scalar_is_supported(self):
        body = (
            "---\nname: plain-fold\ndescription: >\n"
            "  Folded without the strip indicator.\n  Still one line.\n---\n\nBody.\n"
        )
        path = self._write_skill("plain-fold", body)
        problems = validate_skills.check_skill_md(path, self.root)
        self.assertEqual([str(p) for p in problems], [])

    def test_literal_block_scalar_dedents_by_common_indent(self):
        # Common indentation across the block is 4 spaces, with one line
        # carrying 2 extra spaces of *relative* indentation that must survive
        # the dedent. A naive "strip one leading space per line" dedent would
        # corrupt this instead of removing exactly the common 4.
        fm_text = (
            "name: literal-block\n"
            "description: |\n"
            "    Line one.\n"
            "      Indented extra.\n"
            "    Line three.\n"
        )
        fields = validate_skills.parse_flat_frontmatter(fm_text)
        self.assertEqual(
            fields["description"],
            "Line one.\n  Indented extra.\nLine three.",
        )

    def test_literal_block_scalar_end_to_end(self):
        body = (
            "---\nname: literal-desc\ndescription: |-\n"
            "  Line one.\n  Line two.\n---\n\nBody.\n"
        )
        path = self._write_skill("literal-desc", body)
        problems = validate_skills.check_skill_md(path, self.root)
        self.assertEqual([str(p) for p in problems], [])


class ComponentFileTests(unittest.TestCase):
    """`check_component_files` is the only layer that catches a component the
    loader skips, so a regression in it is as silent as the bug it guards."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def _write_component(self, parent: str, kind: str, filename: str, content: str) -> Path:
        path = self.root / parent / "sample" / kind / filename
        write(path, content)
        return path

    def test_toml_command_is_reported(self):
        self._write_component(
            "plugins", "commands", "install.toml", 'description = "x"\nprompt = "y"\n'
        )
        problems = validate_skills.check_component_files(self.root)
        self.assertTrue(any("never loaded" in p.message for p in problems))

    def test_markdown_command_with_description_passes(self):
        self._write_component(
            "plugins", "commands", "install.md", "---\ndescription: Does a thing.\n---\n\nBody.\n"
        )
        self.assertEqual(validate_skills.check_component_files(self.root), [])

    def test_command_without_frontmatter_is_reported(self):
        self._write_component("plugins", "commands", "install.md", "Body with no frontmatter.\n")
        problems = validate_skills.check_component_files(self.root)
        self.assertTrue(any("frontmatter" in p.message for p in problems))

    def test_command_with_empty_description_is_reported(self):
        self._write_component("plugins", "commands", "install.md", "---\ndescription:  \n---\n\nB.\n")
        problems = validate_skills.check_component_files(self.root)
        self.assertTrue(any("missing required 'description'" in p.message for p in problems))

    def test_agents_directory_is_checked_too(self):
        self._write_component("plugins", "agents", "helper.yaml", "name: helper\n")
        problems = validate_skills.check_component_files(self.root)
        self.assertTrue(any("never loaded" in p.message for p in problems))

    def test_gitkeep_is_ignored(self):
        self._write_component("plugins", "commands", ".gitkeep", "")
        self.assertEqual(validate_skills.check_component_files(self.root), [])

    def test_templates_are_checked(self):
        """A wrong scaffold reproduces the bug in every plugin copied from it."""
        self._write_component("templates", "commands", "example.toml", 'description = "x"\n')
        problems = validate_skills.check_component_files(self.root)
        self.assertTrue(any("never loaded" in p.message for p in problems))

    def test_standalone_skills_are_checked(self):
        self._write_component("skills", "commands", "run.toml", 'description = "x"\n')
        problems = validate_skills.check_component_files(self.root)
        self.assertTrue(any("never loaded" in p.message for p in problems))

    def test_repo_without_component_dirs_is_clean(self):
        make_valid_repo(self.root)
        self.assertEqual(validate_skills.check_component_files(self.root), [])


class PluginTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_missing_manifest(self):
        write(self.root / "plugins" / "no-manifest" / "README.md", "nothing here\n")
        problems = validate_skills.check_plugins(self.root)
        self.assertTrue(any("no plugin manifest found" in p.message for p in problems))

    def test_manifest_missing_required_field(self):
        write(
            self.root / "plugins" / "incomplete" / "plugin.json",
            json.dumps({"name": "incomplete"}),
        )
        problems = validate_skills.check_plugins(self.root)
        self.assertTrue(any("missing or empty required field 'description'" in p.message for p in problems))
        self.assertTrue(any("missing or empty required field 'version'" in p.message for p in problems))

    def test_manifest_name_mismatch(self):
        write(
            self.root / "plugins" / "actual-name" / "plugin.json",
            json.dumps({"name": "wrong-name", "description": "desc", "version": "0.1.0"}),
        )
        problems = validate_skills.check_plugins(self.root)
        self.assertTrue(any("does not match plugin directory" in p.message for p in problems))

    def test_dot_claude_plugin_location_is_accepted(self):
        write(
            self.root / "plugins" / "dotted" / ".claude-plugin" / "plugin.json",
            json.dumps({"name": "dotted", "description": "desc", "version": "0.1.0"}),
        )
        problems = validate_skills.check_plugins(self.root)
        self.assertEqual([str(p) for p in problems], [])

    def test_invalid_json_manifest(self):
        write(self.root / "plugins" / "bad-json" / "plugin.json", "{not valid json")
        problems = validate_skills.check_plugins(self.root)
        self.assertTrue(any("invalid JSON" in p.message for p in problems))


class MarketplaceJsonTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_missing_file(self):
        problems = validate_skills.check_marketplace_json(self.root)
        self.assertTrue(any("file not found" in p.message for p in problems))

    def test_invalid_json(self):
        write(self.root / ".claude-plugin" / "marketplace.json", "{not json at all")
        problems = validate_skills.check_marketplace_json(self.root)
        self.assertTrue(any("invalid JSON" in p.message for p in problems))

    def test_source_path_does_not_exist(self):
        write(
            self.root / ".claude-plugin" / "marketplace.json",
            json.dumps({"plugins": [{"name": "ghost", "source": "plugins/does-not-exist"}]}),
        )
        problems = validate_skills.check_marketplace_json(self.root)
        self.assertTrue(any("does not exist" in p.message for p in problems))

    def _write_plugin(self, rel_dir: str, name: str) -> None:
        write(
            self.root / rel_dir / ".claude-plugin" / "plugin.json",
            json.dumps({"name": name, "description": "desc", "version": "0.1.0"}),
        )

    def test_valid_marketplace_json(self):
        self._write_plugin("plugins/real-plugin", "real-plugin")
        write(
            self.root / ".claude-plugin" / "marketplace.json",
            json.dumps({"plugins": [{"name": "real-plugin", "source": "plugins/real-plugin", "description": "desc"}]}),
        )
        problems = validate_skills.check_marketplace_json(self.root)
        self.assertEqual([str(p) for p in problems], [])

    def test_entry_description_must_equal_the_manifest_description(self):
        self._write_plugin("plugins/real-plugin", "real-plugin")
        for entry in ({"description": "desc."}, {"description": "Desc"}, {}):
            write(
                self.root / ".claude-plugin" / "marketplace.json",
                json.dumps({"plugins": [dict({"name": "real-plugin", "source": "plugins/real-plugin"}, **entry)]}),
            )
            problems = validate_skills.check_marketplace_json(self.root)
            self.assertTrue(any("description differs" in p.message for p in problems), entry)

    def test_source_without_a_plugin_manifest_is_reported(self):
        (self.root / "plugins" / "manifestless").mkdir(parents=True)
        write(
            self.root / ".claude-plugin" / "marketplace.json",
            json.dumps({"plugins": [{"name": "manifestless", "source": "plugins/manifestless"}]}),
        )
        problems = validate_skills.check_marketplace_json(self.root)
        self.assertTrue(any("has no plugin manifest" in p.message for p in problems))

    def test_entry_name_must_match_the_manifest_name(self):
        self._write_plugin("plugins/real-plugin", "real-plugin")
        write(
            self.root / ".claude-plugin" / "marketplace.json",
            json.dumps({"plugins": [{"name": "advertised-name", "source": "plugins/real-plugin"}]}),
        )
        problems = validate_skills.check_marketplace_json(self.root)
        self.assertTrue(any("does not match 'real-plugin'" in p.message for p in problems))

    def test_unlisted_plugin_directory_is_reported(self):
        self._write_plugin("plugins/orphan", "orphan")
        write(
            self.root / ".claude-plugin" / "marketplace.json",
            json.dumps({"plugins": []}),
        )
        problems = validate_skills.check_marketplace_json(self.root)
        self.assertTrue(
            any("plugins/orphan" in p.message and "not listed" in p.message for p in problems)
        )

    def test_standalone_skill_manifest_is_checked_like_a_plugin(self):
        # skills/<x>/.claude-plugin/plugin.json gets the same name/field checks.
        self._write_plugin("skills/wrong-name-skill", "totally-wrong")
        problems = validate_skills.check_plugins(self.root)
        self.assertTrue(any("wrong-name-skill" in str(p) for p in problems))

    def test_standalone_skill_packaged_as_a_plugin_must_be_listed(self):
        # skills/<x>/ with its own plugin manifest is a plugin and must appear.
        self._write_plugin("skills/packaged-skill", "packaged-skill")
        write(
            self.root / ".claude-plugin" / "marketplace.json",
            json.dumps({"plugins": []}),
        )
        problems = validate_skills.check_marketplace_json(self.root)
        self.assertTrue(
            any("skills/packaged-skill" in p.message and "not listed" in p.message for p in problems)
        )

        # Listing it clears the problem.
        write(
            self.root / ".claude-plugin" / "marketplace.json",
            json.dumps(
                {"plugins": [{"name": "packaged-skill", "source": "./skills/packaged-skill", "description": "desc"}]}
            ),
        )
        self.assertEqual([str(p) for p in validate_skills.check_marketplace_json(self.root)], [])

    def test_plain_skill_directory_without_a_manifest_is_exempt(self):
        write(
            self.root / "skills" / "plain-skill" / "SKILL.md",
            f"---\nname: plain-skill\ndescription: {VALID_DESCRIPTION}\n---\n\nBody.\n",
        )
        write(
            self.root / ".claude-plugin" / "marketplace.json",
            json.dumps({"plugins": []}),
        )
        problems = validate_skills.check_marketplace_json(self.root)
        self.assertEqual([str(p) for p in problems], [])

    def test_absolute_source_is_rejected(self):
        write(
            self.root / ".claude-plugin" / "marketplace.json",
            json.dumps({"plugins": [{"name": "escapee", "source": "/absolute/path"}]}),
        )
        problems = validate_skills.check_marketplace_json(self.root)
        self.assertTrue(any("must be a relative path" in p.message for p in problems))

    def test_traversal_source_escaping_repo_root_is_rejected(self):
        write(
            self.root / ".claude-plugin" / "marketplace.json",
            json.dumps({"plugins": [{"name": "escapee", "source": "../../outside"}]}),
        )
        problems = validate_skills.check_marketplace_json(self.root)
        self.assertTrue(any("resolves outside the repo" in p.message for p in problems))

    def test_missing_plugin_name_is_reported(self):
        (self.root / "plugins" / "real-plugin").mkdir(parents=True)
        write(
            self.root / ".claude-plugin" / "marketplace.json",
            json.dumps({"plugins": [{"source": "plugins/real-plugin"}]}),
        )
        problems = validate_skills.check_marketplace_json(self.root)
        self.assertTrue(any("missing or empty 'name'" in p.message for p in problems))


class OutsideSourceTests(unittest.TestCase):
    """An entry whose `source` is an object that names an outside repository."""

    SHA = "0123456789abcdef0123456789abcdef01234567"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def _github(self, **changes) -> dict:
        source = {"source": "github", "repo": "example-owner/outside-plugin"}
        source.update(changes)
        return {k: v for k, v in source.items() if v is not None}

    def _url(self, url: str) -> dict:
        return {"source": "url", "url": url}

    def _messages(self, source, owner="example-owner", **entry_changes) -> list[str]:
        entry = {"name": "outside-plugin", "source": source, "description": "desc"}
        entry.update(entry_changes)
        entry = {k: v for k, v in entry.items() if v is not None}
        data = {"plugins": [entry]}
        if owner is not None:
            data["owner"] = {"name": owner}
        write(self.root / ".claude-plugin" / "marketplace.json", json.dumps(data))
        return [p.message for p in validate_skills.check_marketplace_json(self.root)]

    def assertRejected(self, messages: list[str], fragment: str) -> None:
        self.assertTrue(any(fragment in m for m in messages), messages)

    def test_github_source_without_a_pin_needs_no_manifest_here(self):
        self.assertEqual(self._messages(self._github()), [])

    def test_pin_is_optional_and_accepted_when_well_formed(self):
        self.assertEqual(self._messages(self._github(sha=self.SHA)), [])
        source = dict(self._url("https://git.example.com/group/outside-plugin.git"), sha=self.SHA)
        self.assertEqual(self._messages(source), [])

    def test_owner_comparison_ignores_case(self):
        self.assertEqual(self._messages(self._github(), owner="Example-Owner"), [])

    def test_url_source_is_accepted(self):
        self.assertEqual(self._messages(self._url("https://git.example.com/group/outside-plugin.git")), [])

    def test_ref_is_rejected(self):
        for source in (self._github(ref="main"), self._github(ref="v1.2.0", sha=self.SHA)):
            self.assertRejected(self._messages(source), "has the key 'ref'")

    def test_other_forms_are_rejected(self):
        for form in ("git-subdir", "npm", "", None, 7):
            source = {"source": form, "url": "https://git.example.com/a/b.git", "path": "x", "sha": self.SHA}
            self.assertRejected(self._messages(source), "an outside source is")

    def test_malformed_pin_is_rejected(self):
        for sha in ("", "0123456", self.SHA.upper(), self.SHA + "0", "g" * 40, 7):
            self.assertRejected(self._messages(self._github(sha=sha)), "is not a full commit hash")

    def test_placeholder_pin_is_rejected(self):
        self.assertRejected(self._messages(self._github(sha="0" * 40)), "all-zero placeholder")

    def test_placeholder_repository_is_rejected(self):
        for repo in ("example-owner/REPO-NAME-PLACEHOLDER", "example-owner/placeholder"):
            self.assertRejected(self._messages(self._github(repo=repo)), "is a placeholder")
        self.assertRejected(
            self._messages(self._url("https://git.example.com/a/placeholder.git")), "is a placeholder"
        )

    def test_malformed_repo_is_rejected(self):
        for repo in (
            "outside-plugin",
            "example-owner/",
            "example-owner/a/b",
            "example-owner/..",
            "example-owner/outside-plugin.git",
            "https://github.com/example-owner/outside-plugin",
            "example-owner/out side",
            "-example/outside-plugin",
        ):
            self.assertRejected(self._messages(self._github(repo=repo)), "is not 'owner/name'")
        self.assertRejected(self._messages(self._github(repo=None)), "missing 'repo'")

    def test_repository_of_another_owner_is_rejected(self):
        self.assertRejected(
            self._messages(self._github(repo="someone-else/outside-plugin")), "does not belong to"
        )

    def test_owner_cannot_be_checked_without_a_marketplace_owner(self):
        self.assertRejected(self._messages(self._github(), owner=None), "has no 'owner.name'")

    def test_malformed_url_is_rejected(self):
        for url in (
            "http://git.example.com/a/b.git",
            "git@git.example.com:a/b.git",
            "ssh://git@git.example.com/a/b.git",
            "https://user:secret@git.example.com/a/b.git",
            "https://git.example.com:8443/a/b.git",
            "https://git.example.com/a/b",
            "https://git.example.com/a/b.git?x=1",
            "https://git.example.com/a/b.git#main",
            "https:///a/b.git",
            "file:///a/b.git",
            "../b.git",
        ):
            self.assertRejected(self._messages(self._url(url)), "is not a plain")
        self.assertRejected(self._messages({"source": "url"}), "missing 'url'")

    def test_unknown_source_key_is_rejected(self):
        self.assertRejected(self._messages(self._github(path="plugins/x")), "has the key 'path'")
        # 'repo' belongs to the github form, not to the url form.
        source = dict(self._url("https://git.example.com/a/b.git"), repo="example-owner/b")
        self.assertRejected(self._messages(source), "has the key 'repo'")

    def test_extra_entry_key_is_rejected(self):
        self.assertRejected(self._messages(self._github(), version="1.0.0"), "has the key 'version'")

    def test_name_must_be_kebab_case(self):
        for name in ("Outside_Plugin", "outside--plugin", "../x"):
            self.assertRejected(self._messages(self._github(), name=name), "is not valid kebab-case")

    def test_description_is_required_and_capped(self):
        for description in (None, "", "   ", 7):
            self.assertRejected(
                self._messages(self._github(), description=description), "missing or empty 'description'"
            )
        self.assertEqual(self._messages(self._github(), description="x" * 1024), [])
        self.assertRejected(self._messages(self._github(), description="x" * 1025), "max is 1024")

    def test_local_folder_of_the_same_name_is_rejected(self):
        for parent in ("plugins", "skills"):
            with self.subTest(parent=parent):
                folder = self.root / parent / "outside-plugin"
                folder.mkdir(parents=True)
                self.assertRejected(self._messages(self._github()), f"'{parent}/outside-plugin' exists")
                folder.rmdir()

    def test_local_folder_with_a_manifest_is_reported_twice(self):
        # The folder is a second home for the name, and its manifest is unlisted.
        write(
            self.root / "plugins" / "outside-plugin" / ".claude-plugin" / "plugin.json",
            json.dumps({"name": "outside-plugin", "description": "desc", "version": "0.1.0"}),
        )
        messages = self._messages(self._github())
        self.assertRejected(messages, "'plugins/outside-plugin' exists")
        self.assertRejected(messages, "not listed in marketplace.json")

    def test_source_that_is_neither_a_path_nor_an_object_is_rejected(self):
        for source in (None, 7, ["github", "example-owner/outside-plugin"]):
            self.assertRejected(self._messages(source), "missing 'source' field")

    def test_local_and_outside_entries_live_side_by_side(self):
        write(
            self.root / "plugins" / "real-plugin" / ".claude-plugin" / "plugin.json",
            json.dumps({"name": "real-plugin", "description": "desc", "version": "0.1.0"}),
        )
        write(
            self.root / ".claude-plugin" / "marketplace.json",
            json.dumps(
                {
                    "owner": {"name": "example-owner"},
                    "plugins": [
                        {"name": "real-plugin", "source": "./plugins/real-plugin", "description": "desc"},
                        {"name": "outside-plugin", "source": self._github(), "description": "desc"},
                    ],
                }
            ),
        )
        self.assertEqual([str(p) for p in validate_skills.check_marketplace_json(self.root)], [])


class RoadmapTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def _write_idea(self, status: str, name: str, content: str) -> Path:
        path = self.root / "roadmap" / status / name
        write(path, content)
        return path

    def test_gitkeep_is_ignored(self):
        self._write_idea("backlog", ".gitkeep", "")
        problems = validate_skills.check_roadmap(self.root)
        self.assertEqual([str(p) for p in problems], [])

    def test_missing_type(self):
        self._write_idea(
            "backlog", "no-type.md", "---\nproposed_by: someone\ncreated: 2026-01-02\n---\n\nBody\n"
        )
        problems = validate_skills.check_roadmap(self.root)
        self.assertTrue(any("missing required 'type'" in p.message for p in problems))

    def test_invalid_type(self):
        self._write_idea(
            "backlog",
            "bad-type.md",
            "---\ntype: not-a-real-type\nproposed_by: someone\ncreated: 2026-01-02\n---\n\nBody\n",
        )
        problems = validate_skills.check_roadmap(self.root)
        self.assertTrue(any("must be one of" in p.message for p in problems))

    def test_missing_proposed_by(self):
        self._write_idea(
            "backlog", "no-proposer.md", "---\ntype: skill\ncreated: 2026-01-02\n---\n\nBody\n"
        )
        problems = validate_skills.check_roadmap(self.root)
        self.assertTrue(any("missing required 'proposed_by'" in p.message for p in problems))

    def test_bad_created_date_format(self):
        self._write_idea(
            "backlog",
            "bad-date.md",
            "---\ntype: skill\nproposed_by: someone\ncreated: Jan 2 2026\n---\n\nBody\n",
        )
        problems = validate_skills.check_roadmap(self.root)
        self.assertTrue(any("is not YYYY-MM-DD" in p.message for p in problems))

    def test_valid_roadmap_file(self):
        self._write_idea(
            "in-progress",
            "good-idea.md",
            "---\ntype: plugin\nproposed_by: someone\ncreated: 2026-01-02\n---\n\nBody\n",
        )
        problems = validate_skills.check_roadmap(self.root)
        self.assertEqual([str(p) for p in problems], [])


class MainEntryPointTests(unittest.TestCase):
    def test_exit_code_zero_on_valid_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_valid_repo(root)
            with contextlib.redirect_stdout(io.StringIO()):
                code = validate_skills.main([str(root)])
            self.assertEqual(code, 0)

    def test_exit_code_nonzero_on_broken_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root / "skills" / "broken" / "SKILL.md", "# No frontmatter\n")
            with contextlib.redirect_stdout(io.StringIO()):
                code = validate_skills.main([str(root)])
            self.assertEqual(code, 1)

    def _wordy_repo(self, root: Path) -> None:
        make_valid_repo(root)
        desc = "x" * 450
        write(
            root / "skills" / "sample-skill" / "SKILL.md",
            f"---\nname: sample-skill\ndescription: {desc}\n---\n\n# Sample Skill\n\nBody.\n",
        )

    def test_warning_prints_and_keeps_exit_code_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._wordy_repo(root)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = validate_skills.main([str(root)])
            self.assertEqual(code, 0)
            self.assertIn(
                "skills/sample-skill/SKILL.md: warning: 'description' is 450 characters",
                out.getvalue(),
            )
            self.assertIn("all checks passed", out.getvalue())

    def test_warning_goes_to_stderr_with_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._wordy_repo(root)
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = validate_skills.main(["--json", str(root)])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out.getvalue()), [])
            self.assertIn("warning: 'description' is 450 characters", err.getvalue())


if __name__ == "__main__":
    unittest.main()
