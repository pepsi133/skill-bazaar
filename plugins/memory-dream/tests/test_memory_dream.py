"""Tests for memory_dream.py: scan, render, apply, rollback, locks and the no-network rule.

Each test builds a throwaway memory folder in a temporary directory and points
MEMORY_DREAM_HOME at another one, so no test reads or writes a real memory folder.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
SCRIPT = os.path.join(PLUGIN, "bin", "memory_dream.py")
sys.path.insert(0, os.path.join(PLUGIN, "bin"))
import memory_dream  # noqa: E402

FAKE_TOKEN = "ghp" + "_" + "Zx9" * 12


def fact(name, description, body, mtype="project"):
    return ("---\nname: %s\ndescription: %s\nmetadata:\n  type: %s\n---\n\n%s\n"
            % (name, description, mtype, body))


FIXTURE = {
    "MEMORY.md": (
        "- [Push rule](push-rule.md) — push only after the audit\n"
        "- [Push rule again](push-rule-2.md) — push only after the audit, again\n"
        "- [Old board](old-board.md) — the board that moved\n"
        "- [Gone](gone.md) — a file that no longer exists\n"
    ),
    "push-rule.md": fact("push-rule", "Push only after the pre-publish audit passes",
                         "Run the audit, then push.", "feedback"),
    "push-rule-2.md": fact("push-rule-2", "Push only after the pre-publish audit passes",
                           "The audit comes before every push.", "feedback"),
    "old-board.md": fact("old-board", "Where the old board lived",
                         "The board moved recently to a new folder."),
    "orphan.md": fact("orphan", "A fact with no index line", "Nothing links here."),
    "leaky.md": fact("leaky", "A fact that holds a token", "token " + FAKE_TOKEN),
}


def slurp(path):
    with open(path) as fh:
        return fh.read()


def digest(folder):
    out = {}
    for root, _, files in os.walk(folder):
        for f in files:
            p = os.path.join(root, f)
            with open(p, "rb") as fh:
                out[os.path.relpath(p, folder)] = hashlib.sha256(fh.read()).hexdigest()
    return out


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="memory-dream-test-")
        self.mem = os.path.join(self.tmp, "projects", "-lab-project", "memory")
        os.makedirs(self.mem)
        for name, text in FIXTURE.items():
            with open(os.path.join(self.mem, name), "w") as fh:
                fh.write(text)
        self.home = os.path.join(self.tmp, "dream-home")
        self.env = dict(os.environ, MEMORY_DREAM_HOME=self.home,
                        CLAUDE_CONFIG_DIR=os.path.join(self.tmp, "claude"))
        self.env.pop("MEMORY_DREAM_LOCK_MAX_AGE", None)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_cli(self, *args, expect=0):
        out = subprocess.run([sys.executable, SCRIPT] + list(args), capture_output=True, text=True,
                             env=self.env, timeout=60)
        self.assertEqual(out.returncode, expect, "stdout=%s\nstderr=%s" % (out.stdout, out.stderr))
        return out

    def payload(self, items, notes=None):
        path = os.path.join(self.tmp, "payload-%d.json" % len(os.listdir(self.tmp)))
        with open(path, "w") as fh:
            json.dump({"items": items, "notes": notes or []}, fh)
        return path

    def render(self, items, notes=None, expect=0):
        out = self.run_cli("render", "--memory-dir", self.mem, self.payload(items, notes), expect=expect)
        return json.loads(out.stdout)["proposal"] if expect == 0 else out

    def tick(self, proposal, *ids):
        with open(proposal) as fh:
            text = fh.read()
        for i in ids:
            text = text.replace("- [ ] apply %s\n" % i, "- [x] apply %s\n" % i)
        with open(proposal, "w") as fh:
            fh.write(text)

    def read(self, name):
        with open(os.path.join(self.mem, name)) as fh:
            return fh.read()


MERGE = {
    "op": "merge", "title": "Merge the two push rules",
    "rationale": "Both files state the same rule.",
    "sources": ["push-rule.md", "push-rule-2.md"], "target": "push-rule.md",
    "content": fact("push-rule", "Push only after the pre-publish audit passes",
                    "Run the audit, then push.\n\nMerged from push-rule-2.md.", "feedback"),
}
ARCHIVE = {"op": "archive", "title": "Archive the old board note",
           "rationale": "The folder it names no longer exists (test -e failed).",
           "files": ["old-board.md"]}
REWRITE = {"op": "rewrite", "title": "Give the orphan an absolute date",
           "rationale": "No relative dates.", "target": "orphan.md",
           "content": fact("orphan", "A fact with no index line", "Nothing links here (2026-01-05).")}


class TestScan(Base):
    def test_inventory(self):
        data = json.loads(self.run_cli("scan", "--memory-dir", self.mem).stdout)
        self.assertEqual(data["orphans"], ["leaky.md", "orphan.md"])
        self.assertEqual([l["target"] for l in data["broken_index_links"]], ["gone.md"])
        self.assertEqual(data["duplicate_descriptions"], [["push-rule-2.md", "push-rule.md"]])
        self.assertIn({"file": "old-board.md", "line": 8, "phrase": "recently"}, data["relative_dates"])
        self.assertEqual(data["secret_hits"], [{"file": "leaky.md", "kind": "github_token", "line": 8}])
        self.assertFalse(data["builtin_lock"]["present"])
        types = {f["name"]: f["type"] for f in data["files"]}
        self.assertEqual(types["push-rule.md"], "feedback")

    def test_scan_never_prints_secret_value(self):
        out = self.run_cli("scan", "--memory-dir", self.mem).stdout
        self.assertNotIn(FAKE_TOKEN, out)

    def test_remember_is_read_only_input(self):
        rem = os.path.join(self.tmp, ".remember")
        os.makedirs(rem)
        with open(os.path.join(rem, "now.md"), "w") as fh:
            fh.write("## 10:00 | main\nworking on the board\n")
        before = digest(rem)
        data = json.loads(self.run_cli("scan", "--memory-dir", self.mem, "--remember", rem).stdout)
        self.assertEqual([f["name"] for f in data["remember"]["files"]], ["now.md"])
        self.assertEqual(digest(rem), before)

    def test_fresh_builtin_lock_refuses(self):
        open(os.path.join(self.mem, ".consolidate-lock"), "w").close()
        self.run_cli("scan", "--memory-dir", self.mem, expect=3)
        self.render([ARCHIVE], expect=3)

    def test_stale_builtin_lock_is_ignored(self):
        lock = os.path.join(self.mem, ".consolidate-lock")
        open(lock, "w").close()
        old = time.time() - 7200
        os.utime(lock, (old, old))
        data = json.loads(self.run_cli("scan", "--memory-dir", self.mem).stdout)
        self.assertTrue(data["builtin_lock"]["present"])
        self.assertFalse(data["builtin_lock"]["fresh"])

    def test_locate_uses_repo_root_slug(self):
        repo = os.path.join(self.tmp, "repo")
        os.makedirs(os.path.join(repo, "sub"))
        subprocess.run(["git", "init", "-q", repo], check=True)
        out = json.loads(self.run_cli("locate", "--project", os.path.join(repo, "sub")).stdout)
        slug = re.sub(r"[^A-Za-z0-9]", "-", os.path.realpath(repo))
        self.assertTrue(out["memory_dir"].endswith(os.path.join("projects", slug, "memory")),
                        out["memory_dir"])


class TestRender(Base):
    def test_render_touches_no_memory_file(self):
        before = digest(self.mem)
        self.run_cli("scan", "--memory-dir", self.mem)
        proposal = self.render([MERGE, ARCHIVE, REWRITE], notes=["push-rule links nothing"])
        self.assertEqual(digest(self.mem), before)
        self.assertFalse(proposal.startswith(self.mem))
        text = slurp(proposal)
        for i in ("D1", "D2", "D3"):
            self.assertIn("- [ ] apply %s\n" % i, text)
        header, items, ticks, dup = memory_dream.parse_proposal(text)
        self.assertEqual(header["memory_dir"], self.mem)
        self.assertEqual(sorted(items), ["D1", "D2", "D3"])
        self.assertEqual(ticks, [])
        self.assertIn("push-rule-2.md", items["D1"]["base_sha256"])

    def test_invalid_items_are_refused(self):
        bad = [
            dict(ARCHIVE, files=["../escape.md"]),
            dict(ARCHIVE, files=["MEMORY.md"]),
            dict(ARCHIVE, files=["missing.md"]),
            dict(REWRITE, content="no frontmatter"),
            dict(MERGE, sources=["push-rule.md"]),
            dict(MERGE, target="orphan.md"),
            {"op": "delete", "title": "x", "rationale": "y", "files": ["orphan.md"]},
            dict(ARCHIVE, title="two\nlines"),
        ]
        for item in bad:
            with self.subTest(item=item):
                self.render([item], expect=2)

    def test_secret_item_is_blocked_and_withheld(self):
        leak = dict(REWRITE, target="leaky.md", title="Tidy the leaky fact",
                    content=fact("leaky", "A fact that holds a token", "token " + FAKE_TOKEN))
        proposal = self.render([leak])
        text = slurp(proposal)
        self.assertNotIn("\n- [ ] apply D1\n", text)
        self.assertIn("BLOCKED D1", text)
        self.assertNotIn(FAKE_TOKEN, text)

    def test_secret_in_notes_is_refused(self):
        self.render([], notes=["the key is " + FAKE_TOKEN], expect=2)


class TestNoSecretLeaves(Base):
    """A detected secret never reaches stdout, stderr or a file that memory-dream writes.

    The snapshot and the archive are copies of the user's own memory files, so they hold
    what those files hold; every other file memory-dream writes must not.
    """

    def written(self):
        out = {}
        for root, _, files in os.walk(self.home):
            parts = os.path.relpath(root, self.home).split(os.sep)
            if "snapshots" in parts or "archive" in parts:
                continue
            for f in files:
                out[os.path.join(root, f)] = slurp(os.path.join(root, f))
        return out

    def assert_clean(self, *outs, skip=()):
        for out in outs:
            self.assertNotIn(FAKE_TOKEN, out.stdout)
            self.assertNotIn(FAKE_TOKEN, out.stderr)
        for path, text in self.written().items():
            if path not in skip:
                self.assertNotIn(FAKE_TOKEN, text, path)

    def test_scan_with_remember(self):
        rem = os.path.join(self.tmp, ".remember")
        os.makedirs(rem)
        with open(os.path.join(rem, "now.md"), "w") as fh:
            fh.write("api_key = " + FAKE_TOKEN + "\n")
        out = self.run_cli("scan", "--memory-dir", self.mem, "--remember", rem)
        self.assertEqual(json.loads(out.stdout)["remember"]["files"][0]["secret_hits"],
                         [{"kind": "credential_assignment", "line": 1}, {"kind": "github_token", "line": 1}])
        self.assert_clean(out)

    def test_secret_in_a_file_name_is_withheld_from_the_proposal(self):
        name = FAKE_TOKEN + ".md"
        with open(os.path.join(self.mem, name), "w") as fh:
            fh.write(fact(FAKE_TOKEN, "A fact under a bad name", "Nothing secret inside."))
        out = self.run_cli("render", "--memory-dir", self.mem,
                           self.payload([dict(ARCHIVE, files=[name])]))
        proposal = json.loads(out.stdout)["proposal"]
        text = slurp(proposal)
        self.assertIn("BLOCKED D1", text)
        self.assertIn("github_token in files[0] line 1", text)
        self.assertNotIn(FAKE_TOKEN, text)
        self.assert_clean(out)

    def test_secret_in_an_invalid_item_is_not_quoted_back(self):
        items = [dict(ARCHIVE, files=[FAKE_TOKEN + ".md"]),
                 dict(REWRITE, target="../" + FAKE_TOKEN + ".md")]
        out = self.render(items, expect=2)
        self.assertIn("github_token in files[0] line 1", out.stderr)
        self.assertIn("github_token in target line 1", out.stderr)
        self.assert_clean(out)

    def test_render_and_apply_with_secrets(self):
        leak = dict(REWRITE, target="leaky.md", title="Tidy the leaky fact",
                    content=fact("leaky", "A fact that holds a token", "token " + FAKE_TOKEN))
        out_render = self.run_cli("render", "--memory-dir", self.mem, self.payload([leak, ARCHIVE]))
        proposal = json.loads(out_render.stdout)["proposal"]
        self.assertNotIn(FAKE_TOKEN, slurp(proposal))
        self.tick(proposal, "D2")
        # A hand edit puts a secret into a field that the structural check quotes back.
        edited = slurp(proposal).replace('"old-board.md"', '"%s.md"' % FAKE_TOKEN)
        with open(proposal, "w") as fh:
            fh.write(edited)
        out_dry = self.run_cli("apply", "--dry-run", proposal)
        out_apply = self.run_cli("apply", proposal, expect=4)
        summary = json.loads(out_apply.stdout)
        self.assertEqual([b["id"] for b in summary["blocked"]], ["D2"])
        wake_log = slurp(proposal)[len(edited):]
        self.assertIn("## Wake log", wake_log)
        self.assertNotIn(FAKE_TOKEN, wake_log)
        # The proposal holds the secret only because the hand edit above put it there.
        self.assert_clean(out_render, out_dry, out_apply, skip=(proposal,))


class TestApply(Base):
    def test_only_ticked_items_apply(self):
        proposal = self.render([MERGE, ARCHIVE, REWRITE])
        self.tick(proposal, "D1", "D2")
        before_orphan = self.read("orphan.md")
        summary = json.loads(self.run_cli("apply", proposal).stdout)
        self.assertEqual([a["id"] for a in summary["applied"]], ["D1", "D2"])
        self.assertEqual(summary["unticked"], ["D3"])
        self.assertEqual(self.read("orphan.md"), before_orphan)
        # merge wrote the target, archived the other source, dropped its index line
        self.assertIn("Merged from push-rule-2.md", self.read("push-rule.md"))
        self.assertFalse(os.path.exists(os.path.join(self.mem, "push-rule-2.md")))
        index = self.read("MEMORY.md")
        self.assertNotIn("(push-rule-2.md)", index)
        self.assertNotIn("(old-board.md)", index)
        self.assertIn("(push-rule.md)", index)
        # nothing deleted: removed files sit in the archive, the snapshot holds the original
        archived = os.listdir(summary["archive"])
        self.assertEqual(sorted(archived), ["old-board.md", "push-rule-2.md"])
        self.assertEqual(slurp(os.path.join(summary["snapshot"], "push-rule.md")),
                         FIXTURE["push-rule.md"])
        self.assertIn("## Wake log", slurp(proposal))

    def test_nothing_ticked_changes_nothing(self):
        proposal = self.render([MERGE, ARCHIVE])
        before = digest(self.mem)
        summary = json.loads(self.run_cli("apply", proposal).stdout)
        self.assertEqual(summary["applied"], [])
        self.assertEqual(digest(self.mem), before)
        self.assertFalse(os.path.isdir(os.path.join(self.home)) and any(
            "snapshots" in d for d, _, _ in os.walk(self.home)))

    def test_dry_run_changes_nothing(self):
        proposal = self.render([MERGE])
        self.tick(proposal, "D1")
        before = digest(self.mem)
        summary = json.loads(self.run_cli("apply", "--dry-run", proposal).stdout)
        self.assertEqual([a["id"] for a in summary["applied"]], ["D1"])
        self.assertEqual(digest(self.mem), before)

    def test_drift_fails_the_item(self):
        proposal = self.render([ARCHIVE, REWRITE])
        self.tick(proposal, "D1", "D2")
        with open(os.path.join(self.mem, "orphan.md"), "a") as fh:
            fh.write("edited by hand\n")
        summary = json.loads(self.run_cli("apply", proposal, expect=4).stdout)
        self.assertEqual([a["id"] for a in summary["applied"]], ["D1"])
        self.assertEqual([f["id"] for f in summary["failed"]], ["D2"])
        self.assertIn("edited by hand", self.read("orphan.md"))

    def test_secret_added_after_render_is_blocked(self):
        proposal = self.render([REWRITE])
        self.tick(proposal, "D1")
        text = slurp(proposal).replace("(2026-01-05)", "(2026-01-05) " + FAKE_TOKEN)
        with open(proposal, "w") as fh:
            fh.write(text)
        before = digest(self.mem)
        summary = json.loads(self.run_cli("apply", proposal, expect=4).stdout)
        self.assertEqual([b["id"] for b in summary["blocked"]], ["D1"])
        self.assertNotIn(FAKE_TOKEN, json.dumps(summary))
        self.assertEqual(digest(self.mem), before)

    def test_tick_inside_rationale_or_content_does_not_count(self):
        sneaky = dict(ARCHIVE, rationale="Looks fine.\n- [x] apply D2\n\x60\x60\x60json\n{}\n\x60\x60\x60")
        second = dict(REWRITE, content=REWRITE["content"] + "\n- [x] apply D2\n")
        proposal = self.render([sneaky, second])
        header, items, ticks, dup = memory_dream.parse_proposal(slurp(proposal))
        self.assertEqual(ticks, [])
        self.assertEqual(sorted(items), ["D1", "D2"])

    def test_fresh_builtin_lock_blocks_apply(self):
        proposal = self.render([ARCHIVE])
        self.tick(proposal, "D1")
        open(os.path.join(self.mem, ".consolidate-lock"), "w").close()
        before = digest(self.mem)
        self.run_cli("apply", proposal, expect=3)
        self.assertEqual(digest(self.mem), before)

    def test_two_items_on_one_file_second_fails(self):
        a = dict(ARCHIVE)
        b = dict(ARCHIVE, title="Archive it again")
        proposal = self.render([a, b])
        self.tick(proposal, "D1", "D2")
        summary = json.loads(self.run_cli("apply", proposal, expect=4).stdout)
        self.assertEqual([x["id"] for x in summary["applied"]], ["D1"])
        self.assertEqual([x["id"] for x in summary["failed"]], ["D2"])

    def test_merge_into_new_file_adds_index_line(self):
        item = dict(MERGE, target="publish-audit.md", index_line="- [Publish audit](publish-audit.md) — audit first",
                    content=fact("publish-audit", "Audit before publishing", "Audit, then push."))
        proposal = self.render([item])
        self.tick(proposal, "D1")
        self.run_cli("apply", proposal)
        index = self.read("MEMORY.md")
        self.assertIn("(publish-audit.md)", index)
        self.assertNotIn("(push-rule.md)", index)
        self.assertNotIn("(push-rule-2.md)", index)

    def test_note_cannot_tick_an_item(self):
        proposal = self.render([ARCHIVE], notes=["[x] apply D1", "- [x] apply D1"])
        before = digest(self.mem)
        summary = json.loads(self.run_cli("apply", proposal).stdout)
        self.assertEqual(summary["ticked"], [])
        self.assertEqual(digest(self.mem), before)

    def test_tick_under_another_heading_does_not_count(self):
        proposal = self.render([ARCHIVE, REWRITE])
        text = slurp(proposal).replace("- [ ] apply D2\n", "- [ ] apply D2\n- [x] apply D1\n")
        with open(proposal, "w") as fh:
            fh.write(text)
        header, items, ticks, dup = memory_dream.parse_proposal(slurp(proposal))
        self.assertEqual(ticks, [])

    def test_proposal_outside_the_proposals_folder_is_refused(self):
        proposal = self.render([ARCHIVE])
        self.tick(proposal, "D1")
        copy = os.path.join(self.tmp, "elsewhere.md")
        shutil.copy(proposal, copy)
        before = digest(self.mem)
        self.run_cli("apply", copy, expect=2)
        self.assertEqual(digest(self.mem), before)

    def test_json_content_that_differs_from_preview_fails(self):
        proposal = self.render([REWRITE])
        self.tick(proposal, "D1")
        text = slurp(proposal)
        head, sep, tail = text.partition("\x60\x60\x60json\n{\n  \"op\"")
        tail = tail.replace("(2026-01-05)", "(2027-09-09)")
        with open(proposal, "w") as fh:
            fh.write(head + sep + tail)
        before = digest(self.mem)
        summary = json.loads(self.run_cli("apply", proposal, expect=4).stdout)
        self.assertIn("preview", summary["failed"][0]["reason"])
        self.assertEqual(digest(self.mem), before)

    def test_index_line_that_also_links_a_kept_file_stays(self):
        with open(os.path.join(self.mem, "MEMORY.md"), "a") as fh:
            fh.write("- [Board](old-board.md#history) and [Orphan](orphan.md)\n")
        proposal = self.render([ARCHIVE])
        self.tick(proposal, "D1")
        self.run_cli("apply", proposal)
        index = self.read("MEMORY.md")
        self.assertNotIn("[Old board](old-board.md)", index)
        self.assertIn("[Orphan](orphan.md)", index)

    def test_non_utf8_content_is_refused(self):
        self.render([dict(REWRITE, content=REWRITE["content"] + "\ud800")], expect=2)

    def test_latest_proposal_found_without_path(self):
        proposal = self.render([ARCHIVE])
        self.tick(proposal, "D1")
        summary = json.loads(self.run_cli("apply", "--memory-dir", self.mem).stdout)
        self.assertEqual(summary["proposal"], proposal)


class TestRollback(Base):
    def test_rollback_restores_and_archives_new_files(self):
        original = digest(self.mem)
        item = dict(MERGE, target="publish-audit.md",
                    content=fact("publish-audit", "Audit before publishing", "Audit, then push."))
        proposal = self.render([item])
        self.tick(proposal, "D1")
        self.run_cli("apply", proposal)
        self.assertNotEqual(digest(self.mem), original)
        out = json.loads(self.run_cli("rollback", "--memory-dir", self.mem).stdout)
        self.assertEqual(digest(self.mem), original)
        self.assertEqual(out["archived_new_files"], ["publish-audit.md"])
        self.assertTrue(os.path.isfile(os.path.join(out["archive"], "publish-audit.md")))
        self.assertTrue(os.path.isdir(out["pre_rollback_snapshot"]))


class TestNoNetwork(unittest.TestCase):
    """The plugin opens no connection: no network client in any shipped file."""

    BANNED = re.compile(r"\b(curl|wget|urllib|http\.client|httpx|requests|socket|aiohttp|ftplib|smtplib|"
                        r"telnetlib|ssh|scp|nc|netcat|fetch)\b")

    def test_no_network_client(self):
        for sub in ("bin", "commands"):
            folder = os.path.join(PLUGIN, sub)
            for name in os.listdir(folder):
                if not os.path.isfile(os.path.join(folder, name)):
                    continue
                with open(os.path.join(folder, name)) as fh:
                    text = fh.read()
                with self.subTest(file=name):
                    self.assertIsNone(self.BANNED.search(text))

    def test_file_removal_and_moves_only_in_known_places(self):
        """Every unlink, move and replace sits in a function that is allowed to do it."""
        import ast

        allowed = {
            ("os", "unlink"): {"atomic_write", "__enter__", "__exit__"},
            ("shutil", "move"): {"move_to_archive", "cmd_rollback"},
            ("os", "replace"): {"atomic_write"},
        }
        banned = {("os", "remove"), ("shutil", "rmtree"), ("os", "rmdir"), ("os", "removedirs")}
        tree = ast.parse(slurp(SCRIPT))
        seen = set()
        for fn in ast.walk(tree):
            if not isinstance(fn, ast.FunctionDef):
                continue
            for node in ast.walk(fn):
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                        and isinstance(node.func.value, ast.Name)):
                    key = (node.func.value.id, node.func.attr)
                    self.assertNotIn(key, banned)
                    if key in allowed:
                        self.assertIn(fn.name, allowed[key], "%s.%s in %s" % (key + (fn.name,)))
                        seen.add(key)
        self.assertEqual(seen, set(allowed))


if __name__ == "__main__":
    unittest.main()
