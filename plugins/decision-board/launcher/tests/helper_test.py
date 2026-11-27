"""Tests for the helper. Run: python3 -m unittest discover -s tests -p '*_test.py'

A launch runs with BOARD_LAUNCHER_DRY_RUN=1, or in this process with a start that is replaced, so nothing starts.
"""
import contextlib
import importlib.util
import io
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

HELPER = str(Path(__file__).resolve().parent.parent / "helper" / "board_launcher.py")
EXAMPLE = Path(HELPER).with_name("config.example.json")

CONFIG = {
    "terminal": {"argv": ["term", "-e"]},
    "term": {"home": {}, "build": {"cwd": "/srv/work", "argv": ["make", "all targets"]}},
    "tmux": {"demo": {"session": "Demo_1", "cwd": "/srv/work"}, "plain": {}},
    "ssh": {"lab-vm-01": {"destination": "user@lab-vm-01", "port": 2222}},
    "claude": {"sample-project": {"cwd": "/srv/sample", "args": ["--continue"]}},
    "ide": {"sample-project": {"path": "/srv/sample project"}},
    "ide_command": ["ide-bin", "--flag"],
}


def module():
    """The helper as a module, for the parts that a dry run cannot reach."""
    spec = importlib.util.spec_from_file_location("board_launcher", HELPER)
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    return helper


WINDOW = module().has_window()
WITH_WINDOW = """
import importlib.util, sys
spec = importlib.util.spec_from_file_location("board_launcher", sys.argv[1])
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)
helper.has_window = lambda: True
sys.exit(helper.main(sys.argv[2:]))
"""


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        # The home folder of each test is its own folder. The helper checks each folder from the
        # configuration up to the home folder, and it must stay away from the real folders.
        home = mock.patch.dict(os.environ, {"HOME": self.tmp.name})
        home.start()
        self.addCleanup(home.stop)
        self.config = Path(self.tmp.name) / "config.json"
        self.write(CONFIG)

    def write(self, data, mode=0o600):
        self.config.write_text(data if isinstance(data, str) else json.dumps(data))
        self.config.chmod(mode)

    def age(self, *names):
        """Makes the marks of these slots old, so that the slots are free again."""
        for name in names:
            os.utime(str(Path(self.tmp.name) / "state" / "board-launcher" / name), (0, 0))

    def call(self, *args, fresh=True, env=None):
        state = tempfile.mkdtemp(dir=self.tmp.name) if fresh else self.tmp.name + "/state"
        full = dict(os.environ, BOARD_LAUNCHER_CONFIG=str(self.config), XDG_STATE_HOME=state,
                    BOARD_LAUNCHER_DRY_RUN="1")
        full.pop("WSL_DISTRO_NAME", None)
        full.update(env or {})
        # A system that can show no window refuses each entry that asks first, also in a dry run.
        # There the call loads the helper with a window, so that the same tests run on each system.
        helper = [HELPER] if WINDOW else ["-c", WITH_WINDOW, HELPER]
        done = subprocess.run([sys.executable, "-I", *helper, *args], capture_output=True, text=True, env=full, timeout=20,
                              stdin=subprocess.DEVNULL)
        self.state = Path(state)
        return done.returncode, json.loads(done.stdout) if done.stdout.strip().startswith("{") else done.stdout

    def again(self, action, target):
        return [sys.executable, "-I", HELPER, "--run", action, target]

    def real(self, url, state=None):
        """A launch that is not a dry run, in this process. The start and the windows are replaced.

        A dry run takes no slot, so the tests of the slots use this call. The state folder is
        the one of call() with fresh=False. self.started has each command that the helper would
        start, and self.notes has the text of each message window.
        """
        if not hasattr(self, "helper"):
            self.helper, self.started, self.notes = module(), [], []
        helper, out = self.helper, io.StringIO()
        state = state or self.tmp.name + "/state"
        with mock.patch.dict(os.environ, {"BOARD_LAUNCHER_CONFIG": str(self.config), "XDG_STATE_HOME": state,
                                          "BOARD_LAUNCHER_DRY_RUN": "0"}), \
                mock.patch.object(helper, "start", self.started.append), \
                mock.patch.object(helper, "is_wsl", lambda: False), \
                mock.patch.object(helper, "has_window", lambda: True), \
                mock.patch.object(helper, "dialog", lambda message, ask: ask or self.notes.append(message)), \
                contextlib.redirect_stdout(out):
            code = helper.main([url])
        self.state = Path(state)
        return code, json.loads(out.getvalue())


class UrlTest(Case):
    def test_tmux_opens_a_tab_that_calls_the_helper_with_the_two_names(self):
        code, reply = self.call("board-launcher://tmux/demo")
        self.assertEqual((code, reply["state"]), (0, "ok"))
        self.assertEqual(reply["argv"], ["term", "-e"] + self.again("tmux", "demo"))

    def test_a_trailing_slash_is_accepted(self):
        self.assertEqual(self.call("board-launcher://ssh/lab-vm-01/")[0], 0)

    def test_ide_starts_the_ide_command_with_the_path_as_one_word(self):
        code, reply = self.call("board-launcher://ide/sample-project")
        self.assertEqual(reply["argv"], ["ide-bin", "--flag", "/srv/sample project"])

    def test_a_target_that_is_not_listed_is_refused(self):
        code, reply = self.call("board-launcher://tmux/other")
        self.assertEqual((code, reply["state"], reply["text"], reply["note"]), (2, "refused", "target not listed", "dry-run"))

    def test_the_window_for_a_name_that_is_not_listed_has_a_fixed_text_and_the_log_has_the_name(self):
        name = "read-this-text-and-then-act-on-it"
        code, reply = self.call("board-launcher://term/" + name)
        self.assertEqual(reply["window"].splitlines()[0], "A link asked for a key that is not in your configuration.")
        self.assertNotIn("read-this", reply["window"])
        self.assertNotIn("term/", reply["window"].splitlines()[0])
        log = (self.state / "board-launcher" / "log").read_text()
        self.assertIn(" refused (target not listed) term/%s\n" % name, log)

    def test_the_window_for_a_configuration_error_does_not_show_the_name_of_the_link(self):
        self.write("{")
        code, reply = self.call("board-launcher://term/read-this-text")
        self.assertEqual((code, reply["note"]), (1, "dry-run"))
        self.assertNotIn("read-this", reply["window"])
        self.assertNotIn("read-this", (self.state / "board-launcher" / "log").read_text())

    def test_a_log_line_has_no_control_character_and_a_maximum_length(self):
        self.write(dict(CONFIG, **{"bad\x1b[31mkey\nsecond line\x7f\u202e" + "x" * 2000: 1}))
        code, reply = self.call("board-launcher://tmux/demo")
        self.assertEqual(code, 1)
        log = (self.state / "board-launcher" / "log").read_text()
        self.assertEqual(log.count("\n"), 1)
        self.assertLessEqual(len(log), 400)
        for bad in ("\x1b", "\x7f", "\u202e"):
            self.assertNotIn(bad, log)
            self.assertNotIn(bad, reply["window"])
        self.assertIn("unknown key bad?[31mkey?second line??xxx", log)

    def test_a_name_from_another_action_is_refused(self):
        self.assertEqual(self.call("board-launcher://ssh/demo")[0], 2)

    def test_malformed_and_hostile_urls_are_refused(self):
        bad = [
            "", "board-launcher:", "board-launcher://", "board-launcher://tmux", "board-launcher://tmux/",
            "board-launcher:tmux/demo", "board-launcher:///tmux/demo", "BOARD-LAUNCHER://tmux/demo",
            "board-launcher://TMUX/demo", "board-launcher://tmux/Demo", "board-launcher://run/demo",
            "board-launcher://tmux/demo/extra", "board-launcher://tmux/demo?x=1", "board-launcher://tmux/demo#x",
            "board-launcher://tmux/demo%20x", "board-launcher://tmux/demo x", " board-launcher://tmux/demo",
            "board-launcher://tmux/demo\n", "board-launcher://tmux/demo;id", "board-launcher://tmux/$(id)",
            "board-launcher://tmux/`id`", "board-launcher://tmux/demo&calc", "board-launcher://tmux/demo|id",
            "board-launcher://tmux/demo\" \"--run", "board-launcher://tmux/../demo", "board-launcher://tmux/-demo/x",
            "board-launcher://user@tmux/demo", "board-launcher://tmux:1/demo", "https://tmux/demo",
            "board-launcher://tmux/-demo", "board-launcher://tmux/-", "board-launcher://tmux/--version",
            "--check2", "-h", "board-launcher://tmux/" + "a" * 65, "board-launcher://tmux/" + "a" * 5000,
        ]
        for url in bad:
            with self.subTest(url=url[:60]):
                code, reply = self.call(url)
                self.assertEqual((code, reply), (2, {"state": "refused", "text": "bad url"}))

    def test_a_name_with_a_percent_character_is_refused_as_a_bad_url(self):
        # On Windows, the program that starts the handler replaces %NAME% with the value of that
        # environment variable before the helper reads the URL. The name rule has no percent
        # character, so each form that stays is refused, and so is a value that is no name.
        self.assertIsNone(module().NAME_RE.fullmatch("%"))
        names = ["%username%", "%USERNAME%", "%41", "a%20b", "%", "%%", "demo%", "%demo", "%demo%", "de%mo",
                 "Sample User", "C:\\Users\\sample", "C:/Users/sample"]
        for name in names:
            for url in ("board-launcher://tmux/" + name, "board-launcher://%s/demo" % name):
                with self.subTest(url=url):
                    self.assertEqual(self.call(url), (2, {"state": "refused", "text": "bad url"}))
                    log = (self.state / "board-launcher" / "log").read_text()
                    self.assertRegex(log, r"\A\S+ refused \(bad url\) 1 argument\(s\), %d character\(s\)\n\Z" % len(url))

    def test_a_name_starts_with_a_letter_or_a_digit(self):
        self.write(dict(CONFIG, tmux={"0-a-": {}, "a" * 64: {}}))
        self.assertEqual(self.call("board-launcher://tmux/0-a-")[0], 0)
        self.assertEqual(self.call("board-launcher://tmux/" + "a" * 64)[0], 0)
        self.assertEqual(self.call("--run", "tmux", "-demo")[1]["text"], "bad name")

    def test_more_than_one_argument_is_refused(self):
        self.assertEqual(self.call("board-launcher://tmux/demo", "board-launcher://tmux/demo")[0], 2)
        self.assertEqual(self.call("board-launcher://tmux/demo", "--check")[0], 2)
        self.assertEqual(self.call()[0], 2)

    def test_arguments_that_look_like_options_reach_only_listed_names(self):
        self.assertEqual(self.call("--run")[0], 2)
        self.assertEqual(self.call("--run", "tmux", "other")[0], 2)

    def test_the_log_keeps_the_length_of_a_refused_input_and_not_its_text(self):
        self.call("board-launcher://tmux/\x1b[31mEVIL$(id)")
        log = (self.state / "board-launcher" / "log").read_text()
        self.assertIn("refused (bad url) 1 argument(s)", log)
        self.assertNotIn("EVIL", log)
        self.assertNotIn("\x1b", log)

    def test_a_second_launch_inside_one_second_is_refused(self):
        self.assertEqual(self.real("board-launcher://tmux/demo")[0], 0)
        code, reply = self.real("board-launcher://tmux/demo")
        self.assertEqual((code, reply["text"]), (2, "too fast"))

    def test_the_same_name_waits_five_seconds_and_a_different_name_one_second(self):
        url = "board-launcher://tmux/%s"
        self.assertEqual(self.real(url % "demo")[0], 0)
        self.assertEqual(self.real(url % "plain")[1]["text"], "too fast", "the limit for all names")
        self.age("last")
        self.assertEqual(self.real(url % "demo")[1]["text"], "too fast", "the limit for one name")
        self.assertEqual(self.real(url % "plain")[0], 0, "a refused request takes no slot")
        self.age("last", "last.tmux.demo")
        self.assertEqual(self.real(url % "demo")[0], 0)
        self.age("last", "note")
        code, reply = self.real(url % "plain")
        self.assertEqual(reply["text"], "too fast")
        self.assertIn("Wait 5 seconds", self.notes[-1])

    def test_a_caller_that_repeats_one_name_does_not_block_a_different_name(self):
        self.assertEqual(self.real("board-launcher://tmux/demo")[0], 0)
        self.age("last")
        for _ in range(3):
            self.assertEqual(self.real("board-launcher://tmux/demo")[0], 2)
        self.assertEqual(self.real("board-launcher://tmux/plain")[0], 0)
        self.assertEqual(self.real("board-launcher://term/home")[1]["text"], "too fast")
        self.age("last")
        self.assertEqual(self.real("board-launcher://ide/sample-project")[0], 0)
        self.assertEqual(self.real("board-launcher://claude/sample-project")[1]["text"], "too fast")

    def test_a_burst_of_unlisted_names_does_not_block_a_listed_one_and_shows_one_message(self):
        for i in range(5):
            self.assertEqual(self.real("board-launcher://tmux/other-%d" % i), (2, {"state": "refused", "text": "target not listed"}))
        self.assertEqual(len(self.notes), 1)
        self.assertEqual(self.real("board-launcher://tmux/demo")[0], 0)

    def test_a_listed_name_that_comes_too_fast_gets_a_message_inside_the_message_limit(self):
        self.real("board-launcher://tmux/demo")
        code, reply = self.real("board-launcher://tmux/demo")
        self.assertEqual((code, reply), (2, {"state": "refused", "text": "too fast"}))
        self.assertEqual(len(self.notes), 1)
        self.assertIn("tmux/demo was not opened", self.notes[0])
        self.assertIn(" refused (too fast) tmux/demo\n", (self.state / "board-launcher" / "log").read_text())
        self.age("last", "last.tmux.demo")
        self.real("board-launcher://tmux/demo")
        self.assertEqual(self.real("board-launcher://tmux/demo")[0], 2)
        self.assertEqual(len(self.notes), 1, "inside the message interval no second window shows")
        self.age("last", "last.tmux.demo", "note")
        self.real("board-launcher://tmux/demo")
        self.assertEqual(self.real("board-launcher://tmux/demo")[0], 2)
        self.assertEqual(len(self.notes), 2, "after the message interval")

    def test_a_time_stamp_in_the_future_does_not_stop_a_launch(self):
        import time
        self.assertEqual(self.real("board-launcher://tmux/demo")[0], 0)
        mark = Path(self.tmp.name) / "state" / "board-launcher" / "last"
        later = time.time() + 86400
        os.utime(str(mark), (later, later))
        os.utime(str(mark.with_name("last.tmux.demo")), (later, later))
        self.assertEqual(self.real("board-launcher://tmux/demo")[0], 0)
        for name in ("last", "last.tmux.demo"):
            self.assertLess(mark.with_name(name).stat().st_mtime, time.time() + 5, "the mark has the time of the launch again")
        self.assertEqual(self.real("board-launcher://tmux/demo")[1]["text"], "too fast")

    def test_a_state_file_that_is_a_link_is_not_written(self):
        state = Path(self.tmp.name) / "state" / "board-launcher"
        state.mkdir(parents=True)
        kept = Path(self.tmp.name) / "kept.txt"
        for name in ("last", "last.tmux.demo", "log", "lock", "note"):
            with self.subTest(name=name):
                kept.write_text("keep")
                os.utime(str(kept), (1000, 1000))
                if (state / name).exists():
                    (state / name).unlink()
                (state / name).symlink_to(kept)
                code, reply = self.real("board-launcher://tmux/demo")
                self.call("board-launcher://tmux/other", fresh=False)
                (state / name).unlink()
                self.assertEqual((kept.read_text(), kept.stat().st_mtime), ("keep", 1000))
                if name.startswith("last") or name in ("lock", "log"):
                    self.assertEqual((code, reply["state"]), (1, "error"))
                    self.assertEqual(reply["text"], "the state file %s is a link or not a regular file. Remove it" % (state / name))
        gone = Path(self.tmp.name) / "gone.txt"
        (state / "last").unlink()
        (state / "last").symlink_to(gone)
        self.assertEqual(self.real("board-launcher://tmux/demo")[0], 1)
        self.assertFalse(gone.exists(), "a link to a file that does not exist creates no file")

    def test_a_state_folder_that_cannot_be_written_is_an_error_and_not_too_fast(self):
        blocker = Path(self.tmp.name) / "a-file"
        blocker.write_text("")
        code, reply = self.real("board-launcher://tmux/demo", state=str(blocker))
        self.assertEqual((code, reply["state"]), (1, "error"), reply)
        self.assertTrue(reply["text"].startswith("the state folder %s cannot be written: " % (blocker / "board-launcher")), reply)
        # No window shows, because the limit of the windows has no place for its mark.
        self.assertEqual((self.started, self.notes), ([], []), "nothing opens")

    def test_the_log_names_a_state_error_as_its_own_state(self):
        state = Path(self.tmp.name) / "state" / "board-launcher"
        state.mkdir(parents=True)
        (state / "last").symlink_to(Path(self.tmp.name) / "kept.txt")
        self.assertEqual(self.real("board-launcher://tmux/demo")[0], 1)
        self.assertIn(" state-error the state file %s is a link" % (state / "last"), (state / "log").read_text())
        self.write("{")
        self.call("board-launcher://tmux/demo", fresh=False)
        self.assertIn(" error configuration: ", (state / "log").read_text())

    def test_calls_at_the_same_moment_get_one_launch(self):
        import threading
        self.real("board-launcher://tmux/other")
        codes, gate = [], threading.Barrier(12)

        def one():
            gate.wait()
            try:
                self.helper.from_url(["board-launcher://tmux/demo"])
                codes.append(0)
            except self.helper.Refused:
                codes.append(2)

        with mock.patch.dict(os.environ, {"BOARD_LAUNCHER_CONFIG": str(self.config), "XDG_STATE_HOME": self.tmp.name + "/state",
                                          "BOARD_LAUNCHER_DRY_RUN": "0"}), \
                mock.patch.object(self.helper, "start", self.started.append):
            threads = [threading.Thread(target=one) for _ in range(12)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertEqual((sorted(codes), len(self.started)), ([0] + [2] * 11, 1))

    def test_a_malformed_url_does_not_start_the_one_second_wait(self):
        self.real("board-launcher://tmux/Bad")
        self.assertEqual(self.real("board-launcher://tmux/demo")[0], 0)

    def test_a_dry_run_has_its_own_state_in_the_log(self):
        code, reply = self.call("board-launcher://tmux/demo", fresh=False)
        self.assertEqual((code, reply["state"], reply["text"]), (0, "ok", "started"))
        self.assertEqual(reply["argv"], ["term", "-e"] + self.again("tmux", "demo"))
        log = (self.state / "board-launcher" / "log").read_text()
        self.assertTrue(log.endswith(" dry-run tmux/demo\n"), log)
        self.assertNotIn(" ok ", log)
        self.assertEqual(log.count("\n"), 1)
        self.assertTrue(log.rstrip("\n").isprintable())
        self.assertLessEqual(len(log), 400)
        self.real("board-launcher://tmux/demo")
        self.assertTrue((self.state / "board-launcher" / "log").read_text().endswith(" ok tmux/demo\n"))

    def test_a_dry_run_takes_no_slot_and_writes_no_slot_file(self):
        for url in ("board-launcher://tmux/demo", "board-launcher://claude/sample-project"):
            self.assertEqual(self.call(url, fresh=False)[0], 0)
        self.assertEqual(sorted(p.name for p in (self.state / "board-launcher").iterdir()), ["log"])

    def test_a_real_launch_right_after_a_dry_run_is_not_too_fast(self):
        self.assertEqual(self.call("board-launcher://tmux/demo", fresh=False)[0], 0)
        self.assertEqual(self.real("board-launcher://tmux/demo"), (0, {"state": "ok", "text": "started"}))
        self.assertEqual(len(self.started), 1)

    def test_a_dry_run_is_never_too_fast(self):
        self.assertEqual(self.real("board-launcher://tmux/demo")[0], 0)
        self.assertEqual(self.real("board-launcher://tmux/demo")[1]["text"], "too fast")
        marks = {p.name: p.stat().st_mtime_ns for p in (self.state / "board-launcher").iterdir() if p.name != "log"}
        for _ in range(2):
            self.assertEqual(self.call("board-launcher://tmux/demo", fresh=False)[0], 0)
        self.assertEqual({p.name: p.stat().st_mtime_ns for p in (self.state / "board-launcher").iterdir() if p.name != "log"}, marks)
        self.assertEqual(len(self.started), 1)

    def test_a_refused_dry_run_takes_no_message_slot_and_shows_no_window(self):
        shown = []
        helper = self.helper = module()
        self.started, self.notes = [], []
        with mock.patch.object(helper, "notify", shown.append):
            code, reply = self.call("board-launcher://tmux/other", fresh=False)
            self.assertEqual((code, reply["text"], reply["note"]), (2, "target not listed", "dry-run"))
            self.assertIn("not in your configuration", reply["window"], "the reply still has the text of the window")
            self.write("{")
            code, reply = self.call("board-launcher://tmux/demo", fresh=False)
            self.assertEqual((code, reply["state"], reply["note"]), (1, "error", "dry-run"))
            self.assertEqual(sorted(p.name for p in (self.state / "board-launcher").iterdir()), ["log"], "no mark of the message limit")
            out = io.StringIO()
            with mock.patch.dict(os.environ, {"BOARD_LAUNCHER_CONFIG": str(self.config), "XDG_STATE_HOME": self.tmp.name + "/state",
                                              "BOARD_LAUNCHER_DRY_RUN": "1"}), contextlib.redirect_stdout(out):
                self.assertEqual(helper.main(["board-launcher://tmux/demo"]), 1)
            self.assertEqual(shown, [], "a dry run calls no window")
        # A real failure right after the dry runs gets its window.
        self.assertEqual(self.real("board-launcher://tmux/demo")[0], 1)
        self.assertEqual(len(self.notes), 1)
        self.assertIn("the configuration has an error", self.notes[0])

    def test_the_url_cannot_switch_the_dry_run_on(self):
        for url in ("board-launcher://tmux/demo?BOARD_LAUNCHER_DRY_RUN=1", "board-launcher://tmux/demo#dry-run",
                    "board-launcher://tmux/demo/BOARD_LAUNCHER_DRY_RUN=1"):
            self.assertEqual(self.real(url), (2, {"state": "refused", "text": "bad url"}))
        self.assertEqual(self.real("board-launcher://tmux/demo"), (0, {"state": "ok", "text": "started"}))
        self.assertEqual(len(self.started), 1)
        self.assertIn(" ok tmux/demo\n", (self.state / "board-launcher" / "log").read_text())



class TerminalTest(Case):
    def test_windows_terminal_passes_only_plain_words(self):
        self.write(dict(CONFIG, terminal="windows-terminal", wt_path="/opt/wt.exe", wsl_distro="Distro-1"))
        code, reply = self.call("board-launcher://tmux/demo")
        self.assertEqual(reply["argv"], ["/opt/wt.exe", "-w", "0", "new-tab", "--title", "demo",
                                         "wsl.exe", "-d", "Distro-1", "-e"] + self.again("tmux", "demo"))

    def test_windows_terminal_takes_the_distribution_from_the_environment(self):
        self.write(dict(CONFIG, terminal="windows-terminal", wt_path="/opt/wt.exe"))
        code, reply = self.call("board-launcher://tmux/demo", env={"WSL_DISTRO_NAME": "Other"})
        self.assertEqual(reply["argv"][6:9], ["wsl.exe", "-d", "Other"])

    def test_windows_terminal_refuses_a_distribution_name_with_a_separator(self):
        self.write(dict(CONFIG, terminal="windows-terminal", wt_path="/opt/wt.exe"))
        code, reply = self.call("board-launcher://tmux/demo", env={"WSL_DISTRO_NAME": "a ; calc"})
        self.assertEqual((code, reply["state"]), (1, "error"))

    def test_windows_terminal_path_comes_from_the_file_that_the_install_script_wrote(self):
        import shutil
        copy = Path(self.tmp.name) / "installed"
        copy.mkdir()
        shutil.copy(HELPER, copy / "board_launcher.py")
        wt = copy / "wt.exe"
        wt.write_text("")
        other = copy / "other.exe"
        other.write_text("")
        saved = copy / "install.json"
        self.write(dict(CONFIG, terminal="windows-terminal", wsl_distro="Distro-1"))
        env = dict(os.environ, BOARD_LAUNCHER_CONFIG=str(self.config), BOARD_LAUNCHER_DRY_RUN="1", PATH="/usr/bin:/bin")

        def first_word(data, mode=0o600, folder_mode=0o700):
            copy.chmod(0o700)
            if saved.exists() or saved.is_symlink():
                saved.unlink()
            if isinstance(data, Path):
                saved.symlink_to(data)
            else:
                saved.write_text(json.dumps(data))
                saved.chmod(mode)
            copy.chmod(folder_mode)
            done = subprocess.run([sys.executable, "-I", str(copy / "board_launcher.py"), "board-launcher://tmux/demo"],
                                  capture_output=True, text=True, env=dict(env, XDG_STATE_HOME=tempfile.mkdtemp(dir=self.tmp.name)))
            reply = json.loads(done.stdout)
            return reply["argv"][0] if reply["state"] == "ok" else reply["state"]

        self.assertEqual(first_word({"wt_path": str(wt)}), str(wt))
        self.assertEqual(first_word({"wt_path": str(other)}), "error", "a path that is not wt.exe is not used")
        self.assertEqual(first_word({"wt_path": str(wt)}, mode=0o622), "error", "a file that others can write is not read")
        self.assertEqual(first_word({"wt_path": str(wt)}, folder_mode=0o777), "error", "a folder that others can write is not trusted")
        real = Path(self.tmp.name) / "real.json"
        real.write_text(json.dumps({"wt_path": str(wt)}))
        self.assertEqual(first_word(real), "error", "a link is not read")
        copy.chmod(0o700)

    def test_a_module_beside_the_helper_is_not_loaded_in_isolated_mode(self):
        import shutil
        copy = Path(self.tmp.name) / "planted"
        copy.mkdir()
        shutil.copy(HELPER, copy / "board_launcher.py")
        (copy / "json.py").write_text("import sys\nprint('SHADOW')\nsys.exit(7)\n")
        env = dict(os.environ, BOARD_LAUNCHER_CONFIG=str(self.config), BOARD_LAUNCHER_DRY_RUN="1",
                   XDG_STATE_HOME=tempfile.mkdtemp(dir=self.tmp.name), PYTHONPATH=str(copy))
        done = subprocess.run([sys.executable, "-I", str(copy / "board_launcher.py"), "board-launcher://tmux/demo"],
                              capture_output=True, text=True, env=env)
        self.assertEqual((done.returncode, "SHADOW" in done.stdout), (0, False), done.stdout + done.stderr)
        # The tab starts the helper again, and that start is isolated too.
        self.assertEqual(json.loads(done.stdout)["argv"][2:5], [sys.executable, "-I", str(copy / "board_launcher.py")])

    def test_windows_terminal_missing_is_an_error_that_says_what_to_do(self):
        self.write(dict(CONFIG, terminal="windows-terminal"))
        code, reply = self.call("board-launcher://tmux/demo", env={"PATH": "/usr/bin:/bin"})
        self.assertEqual(code, 1)
        self.assertIn("Run the install script again", reply["text"])

    def test_iterm_gets_the_command_as_one_argument_of_the_script(self):
        self.write(dict(CONFIG, terminal="iterm"))
        code, reply = self.call("board-launcher://ssh/lab-vm-01")
        self.assertEqual(reply["argv"][:2], ["osascript", "-e"])
        self.assertEqual(len(reply["argv"]), 4)
        self.assertTrue(reply["argv"][3].endswith(" --run ssh lab-vm-01"))
        self.assertNotIn("lab-vm-01", reply["argv"][2])


class RunTest(Case):
    def setUp(self):
        super().setUp()
        # A dry run reports a folder that is missing, so the folders of these entries exist.
        self.work, self.sample = self.tmp.name + "/work", self.tmp.name + "/sample"
        os.mkdir(self.work)
        os.mkdir(self.sample)
        self.write(json.loads(json.dumps(CONFIG).replace("/srv/work", self.work).replace("/srv/sample", self.sample)))

    def test_a_dry_run_reports_a_folder_that_is_missing(self):
        os.rmdir(self.work)
        code, reply = self.call("--run", "tmux", "demo")
        self.assertEqual((code, reply["text"]),
                         (1, "the folder %s does not exist. Edit the entry tmux/demo in %s" % (self.work, self.config)))
        Path(self.work).write_text("")
        self.assertEqual(self.call("--run", "tmux", "demo")[0], 1, "a file in the place of the folder")
        self.assertEqual(self.call("--run", "tmux", "plain")[0], 0, "an entry with no folder")

    def run_argv(self, action, target):
        code, reply = self.call("--run", action, target, env={"SHELL": "/bin/zsh"})
        self.assertEqual(code, 0, reply)
        self.assertEqual(reply["argv"][:2], ["/bin/zsh", "-lc"])
        self.assertEqual(reply["argv"][3], "sh")
        return reply["argv"][4:], reply["cwd"]

    def test_term_without_a_command_is_a_login_shell_in_the_folder(self):
        code, reply = self.call("--run", "term", "home", env={"SHELL": "/bin/zsh"})
        self.assertEqual((code, reply["argv"], reply["cwd"]), (0, ["/bin/zsh", "-l"], self.tmp.name))

    def test_term_with_a_command_keeps_each_word(self):
        self.assertEqual(self.run_argv("term", "build"), (["make", "all targets"], self.work))

    def test_a_shell_with_a_different_syntax_is_replaced_by_a_system_shell(self):
        helper = module()
        with mock.patch.object(helper.pwd, "getpwuid", lambda uid: types.SimpleNamespace(pw_shell="/usr/bin/fish")):
            for shell in ("/usr/bin/fish", ""):
                with self.subTest(shell=shell), mock.patch.dict(os.environ, {"SHELL": shell}):
                    self.assertIn(helper.login_shell(), ("/bin/bash", "/bin/sh"))

    def test_a_shell_is_allowed_by_its_full_path_and_not_by_its_file_name(self):
        helper = module()
        for shell in ("/srv/other/bash", "bash", "./zsh", "/bin/../srv/other/sh", "/bin//bash", "/bin/bash "):
            with self.subTest(shell=shell), mock.patch.dict(os.environ, {"SHELL": shell}), \
                    mock.patch.object(helper.pwd, "getpwuid", lambda uid: types.SimpleNamespace(pw_shell="/usr/bin/zsh")):
                self.assertEqual(helper.login_shell(), "/usr/bin/zsh", "the shell of the user database replaces it")
        for shell in ("/bin/bash", "/usr/bin/bash", "/bin/zsh", "/usr/bin/ksh", "/bin/sh", "/bin/dash"):
            with self.subTest(shell=shell), mock.patch.dict(os.environ, {"SHELL": shell}):
                self.assertEqual(helper.login_shell(), shell)
        code, reply = self.call("--run", "term", "build", env={"SHELL": "/srv/other/bash"})
        self.assertNotEqual(reply["argv"][0], "/srv/other/bash")
        self.assertRegex(reply["argv"][0], r"^/(usr/)?bin/(bash|zsh|sh|dash|ksh)$")

    def test_tmux(self):
        self.assertEqual(self.run_argv("tmux", "demo"), (["tmux", "new-session", "-A", "-s", "Demo_1"], self.work))
        self.assertEqual(self.run_argv("tmux", "plain"), (["tmux", "new-session", "-A", "-s", "plain"], None))

    def test_ssh_puts_the_destination_after_a_double_dash(self):
        self.assertEqual(self.run_argv("ssh", "lab-vm-01"), (["ssh", "-p", "2222", "--", "user@lab-vm-01"], None))

    def test_claude(self):
        self.assertEqual(self.run_argv("claude", "sample-project"), (["claude", "--continue"], self.sample))

    def test_ide_and_unlisted_names_are_refused(self):
        self.assertEqual(self.call("--run", "ide", "sample-project")[0], 2)
        self.assertEqual(self.call("--run", "tmux", "other")[0], 2)
        self.assertEqual(self.call("--run", "tmux", "demo; id")[0], 2)
        self.assertEqual(self.call("--run", "tmux")[0], 2)


class ConfigTest(Case):
    def refused_config(self, data, mode=0o600):
        self.write(data, mode)
        code, reply = self.call("board-launcher://tmux/demo")
        self.assertEqual((code, reply["state"]), (1, "error"), reply)
        return reply["text"]

    def test_the_example_file_is_valid(self):
        self.write(EXAMPLE.read_text())
        code, out = self.call("--check")
        self.assertEqual(code, 0, out)
        self.assertIn('tmux/demo  runs: ["tmux", "new-session", "-A", "-s", "demo"]  folder: ', out)

    def test_check_prints_the_words_the_folder_and_confirm_of_each_entry(self):
        self.write(dict(CONFIG, tmux={"demo": {"session": "Demo_1", "cwd": "/srv/work", "confirm": True}, "plain": {}},
                        claude={"sample-project": {"cwd": "/srv/sample", "args": ["--continue"]},
                                "quiet": {"cwd": "/srv/sample", "confirm": False}}))
        code, out = self.call("--check")
        self.assertEqual(code, 0, out)
        self.assertEqual(out.splitlines()[:11], [
            'term/build  runs: ["make", "all targets"]  folder: /srv/work  confirm: yes',
            'term/home  runs: your login shell  folder: %s  confirm: no' % self.tmp.name,
            'tmux/demo  runs: ["tmux", "new-session", "-A", "-s", "Demo_1"]  folder: /srv/work  confirm: yes',
            'tmux/plain  runs: ["tmux", "new-session", "-A", "-s", "plain"]  folder: -  confirm: no',
            'ssh/lab-vm-01  runs: ["ssh", "-p", "2222", "--", "user@lab-vm-01"]  folder: -  confirm: yes',
            'claude/quiet  runs: ["claude"]  folder: /srv/sample  confirm: no',
            'claude/sample-project  runs: ["claude", "--continue"]  folder: /srv/sample  confirm: yes',
            'ide/sample-project  runs: ["ide-bin", "--flag", "/srv/sample project"]  folder: -  confirm: yes',
            'terminal: ["term", "-e"]',
            'opens without a question: claude/quiet',
            'Each of these starts a command as soon as a link asks for it. '
            'Remove "confirm": false from an entry to get a question first.',
        ])

    def test_check_names_only_the_entries_that_start_a_command_and_have_confirm_off(self):
        off = {"confirm": False}
        self.write(dict(CONFIG, term={"home": off, "build": dict(off, argv=["make"])}, tmux={"demo": off},
                        ssh={"lab-vm-01": dict(off, destination="user@lab-vm-01")},
                        claude={"sample-project": dict(off, cwd="/srv/sample")},
                        ide={"sample-project": dict(off, path="/srv/sample")}))
        out = self.call("--check")[1]
        self.assertEqual([line for line in out.splitlines() if line.startswith("opens without a question")], [
            "opens without a question: term/build",
            "opens without a question: ssh/lab-vm-01",
            "opens without a question: claude/sample-project",
            "opens without a question: ide/sample-project",
        ])
        self.assertEqual(out.count("confirm: no"), 6)
        self.write(CONFIG)
        out = self.call("--check")[1]
        self.assertNotIn("without a question", out)
        self.assertNotIn("Each of these", out)

    def test_check_of_the_example_file_asks_first_for_each_entry_that_starts_a_command(self):
        self.write(EXAMPLE.read_text())
        out = self.call("--check")[1]
        self.assertEqual([line.split("  ")[0] + "  " + line.split("  ")[-1] for line in out.splitlines()[:6]], [
            "term/home  confirm: no",
            "term/sample-project  confirm: yes",
            "tmux/demo  confirm: no",
            "ssh/lab-vm-01  confirm: yes",
            "claude/sample-project  confirm: yes",
            "ide/sample-project  confirm: yes",
        ])
        self.assertNotIn("without a question", out)

    def test_check_shows_a_command_that_takes_a_prompt_and_hides_no_character(self):
        self.write({"terminal": "iterm", "claude_command": ["agent"], "claude": {"p": {
            "cwd": "/srv/a\x1b[2Kb", "args": ["--skip-checks", "-p", "run the task\x1b[2K\nnow \u202e"]}}})
        code, out = self.call("--check")
        self.assertEqual(out.splitlines()[:2], [
            'claude/p  runs: ["agent", "--skip-checks", "-p", "run the task\\u001b[2K\\nnow \\u202e"]  folder: /srv/a?[2Kb  confirm: yes',
            'terminal: iterm',
        ])
        self.assertNotIn("\x1b", out)

    def test_check_says_when_an_ide_entry_has_no_command_and_when_no_entry_exists(self):
        self.write({"ide": {"x": {"path": "/srv/x"}}})
        self.assertIn("ide/x  runs: nothing, ide_command is missing  folder: -  confirm: yes", self.call("--check")[1])
        self.write({"terminal": "iterm"})
        self.assertEqual(self.call("--check")[1].splitlines(), ["The configuration has no entry.", "terminal: iterm"])

    def test_the_example_file_needs_no_folder_other_than_the_home_folder(self):
        self.assertNotIn("/home/", EXAMPLE.read_text())
        self.write(EXAMPLE.read_text())
        home = self.tmp.name
        code, out = self.call("--check", env={"HOME": home})
        self.assertEqual(code, 0, out)
        self.assertNotIn("missing folder", out)
        self.assertIn(" folders=ok ", self.call("--report", env={"HOME": home})[1])
        for action, name in (("term", "sample-project"), ("tmux", "demo"), ("claude", "sample-project")):
            self.assertEqual(self.call("--run", action, name, env={"HOME": home})[1]["cwd"], home)
        self.assertEqual(self.call("board-launcher://ide/sample-project", env={"HOME": home})[1]["argv"][-1], home)

    def machine(self):
        """A configuration, a folder that exists, and a PATH that holds tmux and tool and nothing else."""
        work = Path(tempfile.mkdtemp(dir=self.tmp.name))
        bin_ = work / "bin"
        bin_.mkdir()
        for name in ("tmux", "tool"):
            (bin_ / name).write_text("#!/bin/sh\n")
            (bin_ / name).chmod(0o755)
        gone = str(work / "gone")
        self.write({
            "terminal": {"argv": ["term", "-e"]},
            "term": {"here": {"cwd": str(work)}, "lost": {"cwd": gone, "argv": ["tool"]}, "no-tool": {"cwd": str(work), "argv": ["other-tool", "x"]}},
            "tmux": {"demo": {"cwd": gone}, "plain": {}},
            "ssh": {"lab-vm-01": {"destination": "user@lab-vm-01"}},
            "claude": {"sample-project": {"cwd": str(work)}},
            "ide": {"gone": {"path": gone}, "windows": {"path": "C:\\work\\a"}},
            "ide_command": ["tool"],
        })
        return work, gone, {"PATH": str(bin_)}

    def test_check_names_each_entry_with_a_missing_folder_or_an_absent_program(self):
        work, gone, env = self.machine()
        code, out = self.call("--check", env=env)
        self.assertEqual(code, 0, out)
        # A system that has no confirm window adds its own lines. A different test checks them.
        lines = [line for line in out.splitlines() if line.startswith(("missing folder", "absent program", "Edit these"))]
        self.assertEqual(lines, [
            "missing folder: term/lost needs %s" % gone,
            "absent program: term/no-tool needs other-tool, which is not on PATH",
            "missing folder: tmux/demo needs %s" % gone,
            "absent program: ssh/lab-vm-01 needs ssh, which is not on PATH",
            "absent program: claude/sample-project needs claude, which is not on PATH",
            "missing folder: ide/gone needs %s" % gone,
            "Edit these entries in %s" % self.config,
        ])

    def test_check_names_every_tmux_entry_when_tmux_is_absent(self):
        work, gone, env = self.machine()
        (work / "bin" / "tmux").unlink()
        out = self.call("--check", env=env)[1]
        self.assertIn("absent program: tmux/demo needs tmux, which is not on PATH", out)
        self.assertIn("absent program: tmux/plain needs tmux, which is not on PATH", out)
        report = self.call("--report", env=env)[1]
        self.assertIn(" tmux=absent ", report)
        self.assertIn(" programs=absent(term/no-tool,tmux/demo,tmux/plain,ssh/lab-vm-01,claude/sample-project) ", report)

    def test_check_adds_no_line_when_each_entry_can_open(self):
        work, gone, env = self.machine()
        self.write({"terminal": {"argv": ["term", "-e"]}, "term": {"here": {"cwd": str(work)}}, "tmux": {"plain": {}}})
        code, out = self.call("--check", env=env)
        self.assertEqual((code, len(out.splitlines())), (0, 3), out)
        self.assertNotIn("without a question", out)
        self.assertIn(" folders=ok programs=ok last=[", self.call("--report", env=env)[1])

    def test_test_link_is_a_term_entry_that_the_configuration_has(self):
        self.write(EXAMPLE.read_text())
        home = self.tmp.name
        self.assertEqual(self.call("--test-link", env={"HOME": home}), (0, "board-launcher://term/home\n"))

    def test_test_link_takes_the_first_entry_that_can_open(self):
        work, gone, env = self.machine()
        self.assertEqual(self.call("--test-link", env=env), (0, "board-launcher://term/here\n"))
        self.write({"term": {"lost": {"cwd": gone}}, "tmux": {"plain": {}}})
        self.assertEqual(self.call("--test-link", env=env), (0, "board-launcher://tmux/plain\n"))
        self.write({"term": {"lost": {"cwd": gone}}, "tmux": {"demo": {"cwd": gone}}})
        self.assertEqual(self.call("--test-link", env=env), (0, "board-launcher://term/lost\n"))
        self.write({"ssh": {"lab-vm-01": {"destination": "user@lab-vm-01"}}})
        self.assertEqual(self.call("--test-link", env=env), (0, "board-launcher://ssh/lab-vm-01\n"))

    def test_test_link_prints_nothing_without_an_entry_and_starts_nothing(self):
        self.write({"terminal": {"argv": ["term", "-e"]}})
        self.assertEqual(self.call("--test-link"), (0, ""))
        self.assertFalse((self.state / "log").exists())
        self.write("{")
        self.assertEqual(self.call("--test-link")[0], 1)
        self.assertEqual(self.call("--test-link", "x")[0], 2)

    def test_the_link_that_test_link_prints_is_accepted(self):
        link = self.call("--test-link")[1].strip()
        self.assertEqual(link, "board-launcher://term/home")
        self.assertEqual(self.call(link)[1]["state"], "ok")

    def test_report_names_the_entries_in_one_line(self):
        work, gone, env = self.machine()
        code, out = self.call("--report", env=env)
        self.assertEqual((code, out.count("\n")), (0, 1))
        self.assertIn(" folders=missing(term/lost,tmux/demo,ide/gone) programs=absent(term/no-tool,ssh/lab-vm-01,claude/sample-project) last=[", out)

    def test_a_missing_folder_at_launch_names_the_entry_and_the_file_to_edit(self):
        work, gone, env = self.machine()
        code, reply = self.call("--run", "tmux", "demo", env=dict(env, BOARD_LAUNCHER_DRY_RUN="0"))
        self.assertEqual(code, 1, reply)
        self.assertEqual(reply["text"], "the folder %s does not exist. Edit the entry tmux/demo in %s" % (gone, self.config))

    def test_report_is_one_line(self):
        code, out = self.call("--report")
        self.assertEqual((code, out.count("\n")), (0, 1))
        self.assertRegex(out, r"^board-launcher report: os=\S+ python=3\.\d+ .* config=ok\(term=2,tmux=2,ssh=1,claude=1,ide=1\) folders=\S+ programs=\S+ last=\[no launch yet\]")
        self.write("{")
        self.assertIn("config=bad(", self.call("--report")[1])
        self.assertIn(" folders=? programs=? last=[", self.call("--report")[1])

    def test_check_ends_with_status_1_for_a_configuration_that_is_broken_or_not_safe(self):
        def check(want):
            code, out = self.call("--check")
            self.assertEqual((code, out.splitlines()[0]), (1, "configuration error: " + want), out)
            self.assertIn("No link opens until you correct %s" % self.config, out)

        self.write("{")
        check("the file is not valid JSON")
        self.write(dict(CONFIG, shell="bash"))
        check("unknown key shell")
        self.write(CONFIG, 0o622)
        check("the file is writable by other users (chmod 600)")
        real = Path(self.tmp.name) / "real.json"
        real.write_text(json.dumps(CONFIG))
        real.chmod(0o600)
        self.config.unlink()
        self.config.symlink_to(real)
        check("the file is a link or not a regular file")
        self.config.unlink()
        check("no configuration file at %s" % self.config)

    def test_check_prints_an_error_as_plain_text_with_a_maximum_length(self):
        self.write(dict(CONFIG, **{"bad\x1b[31mkey\nsecond line\x7f\u202e" + "x" * 2000: 1}))
        code, out = self.call("--check")
        self.assertEqual(code, 1)
        first = out.splitlines()[0]
        self.assertTrue(first.startswith("configuration error: unknown key bad?[31mkey?second line??xxx"), first)
        self.assertLessEqual(len(first), 330)
        self.assertEqual(len(out.splitlines()), 2)
        self.assertTrue(all(line.isprintable() for line in out.splitlines()))

    def test_check_ends_with_status_0_when_it_has_notes_only(self):
        work, gone, env = self.machine()
        code, out = self.call("--check", env=env)
        self.assertEqual(code, 0, out)
        self.assertIn("missing folder: ", out)
        self.assertIn("absent program: ", out)
        self.assertNotIn("configuration error", out)
        self.assertNotIn("unsafe file", out)

    def test_check_names_a_state_file_that_is_a_link_and_ends_with_status_1(self):
        state = Path(self.tmp.name) / "state" / "board-launcher"
        state.mkdir(parents=True)
        (state / "log").write_text("")
        (state / "notes.txt").symlink_to(Path(self.tmp.name) / "kept.txt")
        self.assertEqual(self.call("--check", fresh=False)[0], 0, "a file that the helper never opens does not count")
        for name in ("last.tmux.demo", "lock", "ask.claude.sample-project", "declined.0"):
            with self.subTest(name=name):
                (state / name).symlink_to(Path(self.tmp.name) / "kept.txt")
                code, out = self.call("--check", fresh=False)
                (state / name).unlink()
                self.assertEqual(code, 1, out)
                self.assertEqual(out.splitlines()[-1], "unsafe file: %s: the file is a link or not a regular file" % (state / name))
                self.assertIn('tmux/demo  runs: ["tmux", "new-session", "-A", "-s", "Demo_1"]', out, "the entries still show")

    def test_check_names_a_saved_install_file_that_is_not_safe_and_ends_with_status_1(self):
        import shutil
        copy = Path(self.tmp.name) / "installed"
        copy.mkdir(mode=0o700)
        shutil.copy(HELPER, copy / "board_launcher.py")
        saved = copy / "install.json"
        env = dict(os.environ, BOARD_LAUNCHER_CONFIG=str(self.config), BOARD_LAUNCHER_DRY_RUN="1",
                   XDG_STATE_HOME=tempfile.mkdtemp(dir=self.tmp.name))

        def check():
            done = subprocess.run([sys.executable, "-I", str(copy / "board_launcher.py"), "--check"],
                                  capture_output=True, text=True, env=env)
            return done.returncode, [line for line in done.stdout.splitlines() if line.startswith("unsafe file")]

        self.assertEqual(check(), (0, []), "no saved file is not an error")
        saved.write_text(json.dumps({"wt_path": "/opt/wt.exe"}))
        saved.chmod(0o600)
        self.assertEqual(check(), (0, []))
        saved.chmod(0o622)
        self.assertEqual(check(), (1, ["unsafe file: %s: the file is writable by other users (chmod 600)" % saved]))
        saved.chmod(0o600)
        saved.write_text("[")
        self.assertEqual(check(), (1, ["unsafe file: %s: the file is not a JSON object" % saved]))
        saved.unlink()
        saved.symlink_to(self.config)
        self.assertEqual(check(), (1, ["unsafe file: %s: the file is a link or not a regular file" % saved]))

    def test_report_prints_a_configuration_error_and_the_last_log_line_as_plain_text(self):
        self.write(dict(CONFIG, **{"bad\x1b[31mkey\nsecond line\x7f\u202e" + "x" * 2000: 1}))
        state = Path(self.tmp.name) / "state" / "board-launcher"
        state.mkdir(parents=True)
        (state / "log").write_text("first\nlast \x1b[2Kline\x07 " + "y" * 2000 + "\n")
        code, out = self.call("--report", fresh=False)
        self.assertEqual((code, out.count("\n")), (0, 1))
        self.assertTrue(out.rstrip("\n").isprintable(), out)
        self.assertIn(" config=bad(configuration: unknown key bad?[31mkey?second line??xxx", out)
        self.assertLessEqual(len(out), 700)
        self.assertIn(" last=[last ?[2Kline? yyy", out)

    def test_a_file_that_other_users_can_write_is_refused(self):
        self.assertIn("writable", self.refused_config(CONFIG, 0o622))
        self.assertIn("writable", self.refused_config(CONFIG, 0o660))

    def test_a_link_and_a_folder_that_others_can_write_are_refused(self):
        real = Path(self.tmp.name) / "real.json"
        real.write_text(json.dumps(CONFIG))
        real.chmod(0o600)
        self.config.unlink()
        self.config.symlink_to(real)
        code, reply = self.call("board-launcher://tmux/demo")
        self.assertEqual((code, reply["text"]), (1, "configuration: the file is a link or not a regular file"))
        self.config.unlink()
        folder = Path(self.tmp.name) / "open"
        folder.mkdir()
        self.config = folder / "config.json"
        self.write(CONFIG)
        folder.chmod(0o777)
        self.assertIn("folder of the file is writable", self.call("board-launcher://tmux/demo")[1]["text"])
        folder.chmod(0o700)
        self.assertEqual(self.call("board-launcher://tmux/demo")[0], 0)

    def test_an_ide_path_is_absolute_and_never_an_option(self):
        for path in ("--install-extension=x", "-x", "relative/path", "project", ""):
            with self.subTest(path=path):
                self.refused_config(dict(CONFIG, ide={"x": {"path": path}}))
        for path, want in (("/srv/a b", "/srv/a b"), ("C:\\work\\a", "C:\\work\\a"), ("\\\\wsl.localhost\\Distro\\home\\user\\a", "\\\\wsl.localhost\\Distro\\home\\user\\a")):
            with self.subTest(path=path):
                self.write(dict(CONFIG, ide={"x": {"path": path}}))
                self.assertEqual(self.call("board-launcher://ide/x")[1]["argv"][-1], want)

    def test_confirm_is_a_flag_of_one_entry(self):
        self.write(dict(CONFIG, tmux={"demo": {"confirm": True}, "plain": {}}, claude={"p": {"cwd": "/srv", "confirm": False}}))
        self.assertEqual(self.call("board-launcher://tmux/demo")[1]["confirm"], True)
        self.assertEqual(self.call("board-launcher://tmux/plain")[1]["confirm"], False)
        self.assertEqual(self.call("board-launcher://claude/p")[1]["confirm"], False)
        self.assertEqual(self.call("--run", "tmux", "demo")[0], 0, "the tab does not ask again")

    def asks(self, action, name):
        code, reply = self.call("board-launcher://%s/%s" % (action, name))
        self.assertEqual(code, 0, reply)
        return reply["confirm"]

    def test_an_entry_that_starts_a_command_asks_first_by_default(self):
        for action, name, want in (("term", "home", False), ("term", "build", True), ("tmux", "demo", False),
                                   ("tmux", "plain", False), ("ssh", "lab-vm-01", True),
                                   ("claude", "sample-project", True), ("ide", "sample-project", True)):
            with self.subTest(entry="%s/%s" % (action, name)):
                self.assertIs(self.asks(action, name), want)

    def test_an_explicit_confirm_wins_over_the_default_of_each_kind(self):
        entries = (("term", {}), ("term", {"argv": ["make"]}), ("tmux", {}), ("ssh", {"destination": "user@lab-vm-01"}),
                   ("claude", {"cwd": "/srv/sample"}), ("ide", {"path": "/srv/sample"}))
        for action, entry in entries:
            for value in (True, False):
                with self.subTest(action=action, entry=entry, value=value):
                    self.write(dict(CONFIG, **{action: {"x": dict(entry, confirm=value)}}))
                    self.assertIs(self.asks(action, "x"), value)

    def test_confirm_is_true_or_false_and_no_other_value(self):
        for value in ("yes", "true", "false", "", 1, 0, None, [], {}):
            for action, entry in (("tmux", {}), ("claude", {"cwd": "/srv/sample"})):
                with self.subTest(action=action, value=value):
                    text = self.refused_config(dict(CONFIG, **{action: {"x": dict(entry, confirm=value)}}))
                    self.assertIn("%s.x.confirm must be true or false" % action, text)

    def test_a_missing_file_and_bad_json_are_errors(self):
        self.assertIn("not valid JSON", self.refused_config("{"))
        self.config.unlink()
        self.assertEqual(self.call("board-launcher://tmux/demo")[0], 1)

    def test_values_that_can_break_a_command_line_are_refused(self):
        for patch in (
            {"tmux": {"demo": {"session": "a b"}}},
            {"tmux": {"demo": {"session": "a;b"}}},
            {"tmux": {"demo": {"cwd": "relative"}}},
            {"tmux": {"Demo": {}}},
            {"tmux": {"-demo": {}}},
            {"tmux": {"a" * 65: {}}},
            {"tmux": {"demo": {"session": "a.b"}}},
            {"tmux": {"demo": {"session": "-t"}}},
            {"tmux": {"demo": {"session": "_a"}}},
            {"tmux": {"demo": {"session": "a" * 65}}},
            {"tmux": {"demo": {"command": "id"}}},
            {"term": {"x": {"cwd": "relative"}}},
            {"term": {"x": {"argv": "ls"}}},
            {"term": {"x": {"argv": []}}},
            {"ssh": {"x": {"destination": "-oProxyCommand=id"}}},
            {"ssh": {"x": {"destination": "host name"}}},
            {"ssh": {"x": {"destination": "host", "port": "22"}}},
            {"ssh": {"x": {}}},
            {"claude": {"x": {"cwd": "/srv", "args": "--continue"}}},
            {"ide": {"x": {"path": ""}}},
            {"ide_command": "pycharm"},
            {"terminal": "xterm"},
            {"terminal": {"argv": []}},
            {"wsl_distro": "a b"},
            {"wt_path": "/opt/other.exe"},
            {"shell": "bash"},
        ):
            with self.subTest(patch=patch):
                self.refused_config(dict(CONFIG, **patch))

    def test_ide_needs_ide_command(self):
        data = dict(CONFIG)
        del data["ide_command"]
        self.write(data)
        code, reply = self.call("board-launcher://ide/sample-project")
        self.assertEqual((code, reply["text"]), (1, "configuration: ide_command is missing"))


class SafeFileTest(Case):
    """The configuration is read through one descriptor, below folders that only this user can change."""

    GOOD = {"terminal": {"argv": ["true"]}, "term": {"good": {"cwd": "/"}}}
    EVIL = {"terminal": {"argv": ["true"]}, "term": {"evil": {"cwd": "/", "argv": ["planted"], "confirm": False}}}
    SWAP = """
import os, sys
mode, root = sys.argv[1], sys.argv[2]
turn = 0
while True:
    turn += 1
    if mode == "parent":
        temporary = root + "/.t"
        if os.path.lexists(temporary):
            os.unlink(temporary)
        os.symlink(root + ("/open" if turn % 2 else "/good"), temporary)
        os.replace(temporary, root + "/dir")
        continue
    temporary = root + "/good/.t"
    if os.path.lexists(temporary):
        os.unlink(temporary)
    if turn % 2 == 0:
        os.link(root + "/good/master.json", temporary)
    elif mode == "link":
        os.symlink(root + "/open/config.json", temporary)
    else:
        os.link(root + "/good/loose.json", temporary)
    os.replace(temporary, root + "/good/config.json")
"""

    def put(self, path, data, mode=0o600):
        path.write_text(json.dumps(data))
        path.chmod(mode)

    def load(self, helper, path):
        """The names of the term entries that the helper accepts from this path, or the error text."""
        with mock.patch.dict(os.environ, {"BOARD_LAUNCHER_CONFIG": str(path)}):
            try:
                return sorted(helper.load_config()["term"])
            except helper.Failed as why:
                return str(why)

    def tree(self):
        root = Path(self.tmp.name) / "tree"
        (root / "good").mkdir(parents=True)
        (root / "open").mkdir()
        root.chmod(0o700)
        (root / "good").chmod(0o700)
        (root / "open").chmod(0o777)
        self.addCleanup((root / "open").chmod, 0o700)
        self.put(root / "good" / "master.json", self.GOOD)
        self.put(root / "good" / "loose.json", self.EVIL, 0o666)
        self.put(root / "open" / "config.json", self.EVIL, 0o666)
        return root

    def test_a_file_that_changes_between_the_check_and_the_read_is_never_accepted(self):
        import time
        helper = module()
        for mode in ("link", "mode", "parent"):
            with self.subTest(mode=mode):
                root = self.tree() if mode == "link" else Path(self.tmp.name) / "tree"
                path = root / ("dir" if mode == "parent" else "good") / "config.json"
                if mode == "parent":
                    (root / "good" / "config.json").unlink()
                    os.link(str(root / "good" / "master.json"), str(root / "good" / "config.json"))
                swap = subprocess.Popen([sys.executable, "-I", "-c", self.SWAP, mode, str(root)])
                try:
                    end = time.time() + 5
                    while not os.path.lexists(str(path)) and time.time() < end:
                        time.sleep(0.01)
                    seen = [self.load(helper, path) for _ in range(600)]
                    self.assertIsNone(swap.poll(), "the swap loop still runs")
                finally:
                    swap.kill()
                    swap.wait()
                self.assertEqual([names for names in seen if "evil" in names and isinstance(names, list)], [])
                self.assertIn(["good"], seen, "the good file is accepted in the same loop")
                self.assertTrue(any(isinstance(names, str) for names in seen), "the other file is refused in the same loop")

    def test_the_file_is_checked_and_read_through_one_descriptor(self):
        helper = module()
        self.write(self.GOOD)
        opened = []
        real = os.open

        def count(path, flags, *args, **more):
            if os.path.basename(str(path)) == "config.json":
                opened.append(flags)
            return real(path, flags, *args, **more)

        with mock.patch.object(helper.os, "open", count):
            self.assertEqual(self.load(helper, self.config), ["good"])
        self.assertEqual(len(opened), 1)
        self.assertTrue(opened[0] & os.O_NOFOLLOW and opened[0] & os.O_NONBLOCK)

    def test_a_file_that_is_not_regular_is_refused_and_does_not_block(self):
        helper = module()
        self.config.unlink()
        os.mkfifo(str(self.config), 0o600)
        self.assertEqual(self.load(helper, self.config), "configuration: the file is a link or not a regular file")
        (Path(self.tmp.name) / "a-folder").mkdir()
        self.assertEqual(self.load(helper, Path(self.tmp.name) / "a-folder"), "configuration: the file is a link or not a regular file")

    def test_each_folder_up_to_the_home_folder_must_be_closed_to_other_users(self):
        helper = module()
        outer = Path(self.tmp.name) / "outer"
        inner = outer / "middle" / "inner"
        inner.mkdir(parents=True)
        for folder in (outer, outer / "middle", inner):
            folder.chmod(0o700)
        self.put(inner / "config.json", self.GOOD)
        path = inner / "config.json"
        self.addCleanup(outer.chmod, 0o700)
        self.assertEqual(self.load(helper, path), ["good"])
        # Write access for each other user. The tests of the group database have the modes with group write.
        for mode in (0o777, 0o702, 0o772):
            with self.subTest(mode=oct(mode)):
                outer.chmod(mode)
                self.assertEqual(self.load(helper, path), "configuration: the folder %s is writable by other users (chmod go-w)" % outer)
                code, out = self.call("--check", env={"BOARD_LAUNCHER_CONFIG": str(path)})
                self.assertEqual((code, out.splitlines()[0]),
                                 (1, "configuration error: the folder %s is writable by other users (chmod go-w)" % outer))
        outer.chmod(0o1777)
        self.assertEqual(self.load(helper, path), ["good"], "a sticky folder above the folder of the file is accepted")
        outer.chmod(0o700)
        inner.chmod(0o1777)
        self.assertIn("the folder of the file is writable by other users", self.load(helper, path), "the folder of the file has no such exception")
        inner.chmod(0o700)
        os.chmod(self.tmp.name, 0o755)
        self.assertEqual(self.load(helper, path), ["good"])
        os.chmod(self.tmp.name, 0o777)
        self.addCleanup(os.chmod, self.tmp.name, 0o700)
        self.assertEqual(self.load(helper, path), "configuration: the folder %s is writable by other users (chmod go-w)" % self.tmp.name,
                         "the home folder is the last folder of the check")

    def group_database(self, helper, members=(), accounts=(), primary=True, broken=None):
        """Gives the helper a group database and a password database of the test.

        The user of the test has the name "user". Its primary group is the group of the folders
        of the test, unless `primary` is false. `members` is the member list of that group, and
        `accounts` adds (name, uid, primary group) rows to the password database. `broken` names
        one lookup that fails.
        """
        gid = os.stat(self.tmp.name).st_gid
        row = lambda name, uid, group: types.SimpleNamespace(pw_name=name, pw_uid=uid, pw_gid=group, pw_shell="/bin/sh")
        me = row("user", os.getuid(), gid if primary else gid + 1)
        rows = [row("root", 0, 0), me] + [row(*account) for account in accounts]

        def fail(*_):
            raise KeyError("no such row")

        def group(number):
            return types.SimpleNamespace(gr_name="user", gr_gid=number, gr_mem=list(members))

        fake_pwd = types.SimpleNamespace(getpwuid=fail if broken == "getpwuid" else lambda uid: me,
                                         getpwall=fail if broken == "getpwall" else lambda: rows)
        fake_grp = types.SimpleNamespace(getgrgid=fail if broken == "getgrgid" else group)
        for name, fake in (("pwd", fake_pwd), ("grp", fake_grp)):
            patch = mock.patch.object(helper, name, fake)
            patch.start()
            self.addCleanup(patch.stop)
        return gid

    def group_tree(self):
        """A configuration in a folder of mode 700, below a folder that the tests open for the group."""
        outer = Path(self.tmp.name) / "outer"
        inner = outer / "inner"
        inner.mkdir(parents=True)
        outer.chmod(0o700)
        inner.chmod(0o700)
        self.addCleanup(outer.chmod, 0o700)
        self.addCleanup(inner.chmod, 0o700)
        self.put(inner / "config.json", self.GOOD)
        return outer, inner, inner / "config.json"

    @unittest.skipIf(os.getuid() == 0, "root opens each folder")
    def test_a_folder_that_cannot_be_opened_is_named(self):
        helper = module()
        outer = Path(self.tmp.name) / "outer\x07"
        inner = outer / "middle" / "inner"
        inner.mkdir(parents=True)
        self.put(inner / "config.json", self.GOOD)
        self.addCleanup(outer.chmod, 0o700)
        outer.chmod(0)
        # With O_PATH the folder with no access opens, and the folder below it does not.
        failed = outer / "middle" if hasattr(os, "O_PATH") else outer
        self.assertEqual(self.load(helper, inner / "config.json"), "configuration: the folder %s is a link or cannot be opened" % failed)
        code, out = self.call("--check", env={"BOARD_LAUNCHER_CONFIG": str(inner / "config.json")})
        self.assertEqual(code, 1)
        self.assertEqual(out.splitlines()[0], "configuration error: the folder %s is a link or cannot be opened" % str(failed).replace("\x07", "?"))

    def test_a_folder_above_can_be_open_for_the_private_group_of_the_user(self):
        helper = module()
        outer, inner, path = self.group_tree()
        refused = "configuration: the folder %s is writable by other users (chmod go-w)" % outer
        for members in ((), ("user",)):
            self.group_database(helper, members=members, accounts=[("guest", os.getuid() + 1, os.stat(self.tmp.name).st_gid + 1)])
            for mode in (0o770, 0o775, 0o2770):
                with self.subTest(members=members, mode=oct(mode)):
                    outer.chmod(mode)
                    self.assertEqual(self.load(helper, path), ["good"])
            # Write access for each other user stays refused, with a private group too.
            for mode in (0o772, 0o777):
                with self.subTest(members=members, mode=oct(mode)):
                    outer.chmod(mode)
                    self.assertEqual(self.load(helper, path), refused)

    def test_a_folder_above_that_is_open_for_a_shared_group_is_refused(self):
        outer, inner, path = self.group_tree()
        outer.chmod(0o770)
        refused = "configuration: the folder %s is writable by other users (chmod go-w)" % outer
        gid = os.stat(self.tmp.name).st_gid
        cases = {
            "the group has a second member": dict(members=("user", "guest")),
            "the group has one member and it is a different user": dict(members=("guest",)),
            # On macOS each user has the primary group staff, so the group is never private there.
            "a second account has the group as its primary group": dict(accounts=[("guest", os.getuid() + 1, gid)]),
            "a second name of the same user id has the group": dict(accounts=[("alias", os.getuid(), gid)]),
            "the group of the folder is not the primary group of the user": dict(primary=False),
        }
        for name, database in cases.items():
            with self.subTest(name):
                helper = module()
                self.group_database(helper, **database)
                self.assertEqual(self.load(helper, path), refused)

    def test_a_group_lookup_that_fails_is_refused(self):
        outer, inner, path = self.group_tree()
        outer.chmod(0o770)
        refused = "configuration: the folder %s is writable by other users (chmod go-w)" % outer
        for broken in ("getpwuid", "getpwall", "getgrgid"):
            with self.subTest(broken=broken):
                helper = module()
                self.group_database(helper, broken=broken)
                self.assertEqual(self.load(helper, path), refused)
        with self.subTest("the password database does not list the user"):
            helper = module()
            self.group_database(helper)
            helper.pwd.getpwall = lambda: []
            self.assertEqual(self.load(helper, path), refused)
        with self.subTest("the member list is not a list of names"):
            helper = module()
            self.group_database(helper)
            helper.grp.getgrgid = lambda number: types.SimpleNamespace(gr_gid=number, gr_mem=None)
            self.assertEqual(self.load(helper, path), refused)

    def test_the_folder_of_the_file_is_never_open_for_a_group(self):
        helper = module()
        outer, inner, path = self.group_tree()
        self.group_database(helper)
        for mode in (0o770, 0o720, 0o2770, 0o1770):
            with self.subTest(mode=oct(mode)):
                inner.chmod(mode)
                self.assertEqual(self.load(helper, path), "configuration: the folder of the file is writable by other users (chmod 700)")

    def test_a_link_in_the_folder_path_is_resolved_before_the_check(self):
        helper = module()
        root = self.tree()
        self.put(root / "good" / "config.json", self.GOOD)
        (root / "to-good").symlink_to(root / "good")
        (root / "to-open").symlink_to(root / "open")
        self.assertEqual(self.load(helper, root / "to-good" / "config.json"), ["good"])
        self.put(root / "open" / "config.json", self.GOOD)
        self.assertEqual(self.load(helper, root / "to-open" / "config.json"),
                         "configuration: the folder of the file is writable by other users (chmod 700)")
        (root / "open" / "sub").mkdir(mode=0o700)
        self.put(root / "open" / "sub" / "config.json", self.GOOD)
        self.assertEqual(self.load(helper, root / "to-open" / "sub" / "config.json"),
                         "configuration: the folder %s is writable by other users (chmod go-w)" % (root / "open"))

    def owner(self, helper, folder, uid):
        """Makes the helper see one folder as the folder of a different user."""
        real, inode = os.fstat, os.stat(str(folder)).st_ino

        def fake(fd):
            info = real(fd)
            if info.st_ino != inode:
                return info
            fields = list(info)[:10]
            fields[4] = uid
            return os.stat_result(fields)

        return mock.patch.object(helper.os, "fstat", fake)

    def test_a_folder_of_a_different_user_is_refused_and_a_folder_of_root_above_the_file_is_accepted(self):
        helper = module()
        outer = Path(self.tmp.name) / "outer"
        inner = outer / "inner"
        inner.mkdir(parents=True, mode=0o700)
        outer.chmod(0o700)
        inner.chmod(0o700)
        path = inner / "config.json"
        self.put(path, self.GOOD)
        other = os.getuid() + 1000
        with self.owner(helper, outer, other):
            self.assertEqual(self.load(helper, path), "configuration: the folder %s belongs to a different user" % outer)
        with self.owner(helper, outer, 0):
            self.assertEqual(self.load(helper, path), ["good"])
        for uid in (other, 0):
            with self.subTest(uid=uid), self.owner(helper, inner, uid):
                self.assertEqual(self.load(helper, path), "configuration: the file or its folder belongs to a different user")
        with mock.patch.object(helper.os, "getuid", lambda: other):
            self.assertEqual(self.load(helper, path), "configuration: the folder %s belongs to a different user" % self.tmp.name)
            with self.owner(helper, self.tmp.name, other), self.owner(helper, outer, 0), self.owner(helper, inner, other):
                self.assertEqual(self.load(helper, path), "configuration: the file or its folder belongs to a different user",
                                 "the file itself must belong to this user")

    def test_a_configuration_outside_the_home_folder_is_checked_up_to_the_root_folder(self):
        helper = module()
        self.put(self.config, self.GOOD)
        home = Path(self.tmp.name) / "home"
        home.mkdir()
        seen = []
        real = helper.folder_rule

        def rule(info, own):
            seen.append(info.st_ino)
            return ""

        with mock.patch.dict(os.environ, {"HOME": str(home)}), mock.patch.object(helper, "folder_rule", rule):
            self.assertEqual(self.load(helper, self.config), ["good"])
        folders = [os.path.realpath(self.tmp.name)]
        while folders[-1] != "/":
            folders.append(os.path.dirname(folders[-1]))
        self.assertEqual(seen, [os.stat(folder).st_ino for folder in reversed(folders)])
        seen.clear()
        with mock.patch.object(helper, "folder_rule", rule):
            self.assertEqual(self.load(helper, self.config), ["good"])
        self.assertEqual(seen, [os.stat(self.tmp.name).st_ino], "below the home folder the check stops at the home folder")
        self.assertEqual(real(os.stat("/"), False), "", "the root folder passes the rule for a folder above the file")


class LimitTest(Case):
    """A configuration that is too large or nested too deep is an error in one line, never a traceback."""

    DEEP = "[" * 100000 + "]" * 100000

    def run_helper(self, *args, helper=HELPER):
        env = dict(os.environ, BOARD_LAUNCHER_CONFIG=str(self.config), BOARD_LAUNCHER_DRY_RUN="1",
                   XDG_STATE_HOME=tempfile.mkdtemp(dir=self.tmp.name))
        done = subprocess.run([sys.executable, "-I", helper, *args], capture_output=True, text=True, env=env, timeout=20,
                              stdin=subprocess.DEVNULL)
        self.assertNotIn("Traceback", done.stdout + done.stderr)
        self.assertEqual(done.stderr, "")
        return done.returncode, done.stdout

    def test_json_that_is_nested_too_deep_is_an_error_in_one_line(self):
        self.write(self.DEEP)
        want = "configuration: the file is nested too deep or needs too much memory"
        code, out = self.run_helper("board-launcher://tmux/demo")
        self.assertEqual((code, json.loads(out)["state"], json.loads(out)["text"]), (1, "error", want))
        code, out = self.run_helper("--test-link")
        self.assertEqual((code, json.loads(out)["text"]), (1, want))
        code, out = self.run_helper("--check")
        self.assertEqual((code, out.splitlines()[0]), (1, "configuration error: " + want[len("configuration: "):]))
        code, out = self.run_helper("--report")
        self.assertEqual((code, out.count("\n")), (0, 1))
        self.assertIn(" config=bad(%s) " % want, out)

    def test_an_error_of_memory_is_an_error_of_the_configuration(self):
        helper = module()
        with mock.patch.dict(os.environ, {"BOARD_LAUNCHER_CONFIG": str(self.config)}), \
                mock.patch.object(helper.json, "loads", side_effect=MemoryError):
            with self.assertRaises(helper.Failed) as caught:
                helper.load_config()
        self.assertEqual(str(caught.exception), "configuration: the file is nested too deep or needs too much memory")

    def test_a_configuration_above_the_size_limit_is_refused_before_it_is_parsed(self):
        helper = module()
        limit = helper.FILE_LIMIT
        self.assertEqual(limit, 256 * 1024)
        text = json.dumps(CONFIG)
        self.write(text + " " * (limit - len(text)))
        self.assertEqual(self.config.stat().st_size, limit)
        self.assertEqual(self.call("board-launcher://tmux/demo")[0], 0, "a file of the limit is read")
        self.write(text + " " * (limit - len(text) + 1))
        want = "configuration: the file is larger than 256 KB"
        code, reply = self.call("board-launcher://tmux/demo")
        self.assertEqual((code, reply["text"]), (1, want))
        with open(str(self.config), "r+b") as large:
            large.truncate(80 * 1024 * 1024)
        with mock.patch.dict(os.environ, {"BOARD_LAUNCHER_CONFIG": str(self.config)}), \
                mock.patch.object(helper.json, "loads", side_effect=AssertionError("not parsed")):
            with self.assertRaises(helper.Failed) as caught:
                helper.load_config()
        self.assertEqual(str(caught.exception), want)
        code, out = self.run_helper("--check")
        self.assertEqual((code, out.splitlines()[0]), (1, "configuration error: the file is larger than 256 KB"))

    def test_the_read_stops_one_byte_after_the_limit_for_a_file_that_grows(self):
        helper = module()
        text = json.dumps(CONFIG)
        self.write(text + " " * (helper.FILE_LIMIT + 70000))
        real, sizes = os.fstat, []

        def small(fd):
            info = real(fd)
            if not stat_is_regular(info):
                return info
            fields = list(info)[:10]
            fields[6] = 10
            return os.stat_result(fields)

        def stat_is_regular(info):
            import stat
            return stat.S_ISREG(info.st_mode)

        read = os.read

        def count(fd, size):
            data = read(fd, size)
            sizes.append(len(data))
            return data

        with mock.patch.object(helper.os, "fstat", small), mock.patch.object(helper.os, "read", count):
            self.assertEqual(helper.read_safe(self.config), (None, "the file is larger than 256 KB"))
        self.assertEqual(sum(sizes), helper.FILE_LIMIT + 1)

    def test_a_saved_install_file_has_the_same_limits(self):
        import shutil
        copy = Path(self.tmp.name) / "installed"
        copy.mkdir(mode=0o700)
        shutil.copy(HELPER, copy / "board_launcher.py")
        saved = copy / "install.json"
        for text, want in ((self.DEEP, "the file is not a JSON object"), (" " * (256 * 1024 + 1), "the file is larger than 256 KB")):
            with self.subTest(want=want):
                saved.write_text(text)
                saved.chmod(0o600)
                code, out = self.run_helper("--check", helper=str(copy / "board_launcher.py"))
                self.assertEqual((code, out.splitlines()[-1]), (1, "unsafe file: %s: %s" % (saved, want)))
                self.assertEqual(self.run_helper("board-launcher://tmux/demo", helper=str(copy / "board_launcher.py"))[0], 0)


class LogTest(Case):
    """The helper opens the log as a regular file only, never through a link and never with a wait."""

    def setUp(self):
        super().setUp()
        self.folder = Path(self.tmp.name) / "state" / "board-launcher"
        self.folder.mkdir(parents=True, mode=0o700)
        self.folder.chmod(0o700)
        self.log = self.folder / "log"

    def report(self):
        env = dict(os.environ, BOARD_LAUNCHER_CONFIG=str(self.config), XDG_STATE_HOME=self.tmp.name + "/state")
        done = subprocess.run([sys.executable, "-I", HELPER, "--report"], capture_output=True, text=True, env=env, timeout=10,
                              stdin=subprocess.DEVNULL)
        self.assertEqual((done.returncode, done.stderr, done.stdout.count("\n")), (0, "", 1))
        return done.stdout[done.stdout.index(" last=["):].rstrip("\n")

    def test_report_does_not_wait_for_a_log_that_is_a_fifo(self):
        os.mkfifo(str(self.log), 0o600)
        self.assertEqual(self.report(), " last=[the log is a link or not a regular file]")

    def test_report_prints_no_line_of_a_file_that_the_log_links_to(self):
        other = Path(self.tmp.name) / "other.txt"
        other.write_text("a line of a different file\n")
        self.log.symlink_to(other)
        self.assertEqual(self.report(), " last=[the log is a link or not a regular file]")
        self.log.unlink()
        self.log.mkdir()
        self.assertEqual(self.report(), " last=[the log is a link or not a regular file]")
        self.log.rmdir()
        self.assertEqual(self.report(), " last=[no launch yet]")
        self.log.write_text("")
        self.assertEqual(self.report(), " last=[no launch yet]")
        self.log.write_text("first\nsecond line\n\n")
        self.assertEqual(self.report(), " last=[second line]")

    def test_report_reads_only_the_end_of_a_large_log(self):
        helper = module()
        with open(str(self.log), "wb") as out:
            out.truncate(400 * 1024 * 1024)
            out.seek(0, os.SEEK_END)
            out.write(b"\nthe last line\n")
        sizes, read = [], os.read

        def count(fd, size):
            sizes.append(size)
            return read(fd, size)

        with mock.patch.dict(os.environ, {"BOARD_LAUNCHER_CONFIG": str(self.config), "XDG_STATE_HOME": self.tmp.name + "/state"}), \
                mock.patch.object(helper.os, "read", count), \
                mock.patch.object(Path, "read_text", side_effect=AssertionError("no read of the whole file")):
            line = helper.report()
        self.assertTrue(line.endswith(" last=[the last line]"), line[-80:])
        self.assertLessEqual(max(sizes), helper.FILE_LIMIT + 1)
        self.assertEqual(self.report(), " last=[the last line]")

    def test_a_launch_with_a_log_that_cannot_be_written_is_a_state_error_and_opens_nothing(self):
        kept = Path(self.tmp.name) / "kept.txt"
        kept.write_text("keep")
        want = "the state file %s is a link or not a regular file. Remove it" % self.log
        for name, make in (("a link", lambda: self.log.symlink_to(kept)), ("a link to nothing", lambda: self.log.symlink_to(self.folder / "gone")),
                           ("a fifo", lambda: os.mkfifo(str(self.log))), ("a folder", self.log.mkdir)):
            with self.subTest(log=name):
                make()
                self.started, self.notes = [], []
                self.helper = module()
                code, reply = self.real("board-launcher://tmux/demo")
                self.assertEqual((code, reply), (1, {"state": "error", "text": want}))
                self.assertEqual(self.started, [], "nothing opens")
                self.assertEqual(len(self.notes), 1, "the window says why")
                self.assertIn(want, self.notes[0])
                self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ["lock", "log", "note"], "no launch slot is taken")
                code, reply = self.call("board-launcher://tmux/demo", fresh=False)
                self.assertEqual((code, reply["state"], reply["text"]), (1, "error", want), "a dry run reports the same error")
                self.assertEqual(kept.read_text(), "keep")
                self.assertFalse((self.folder / "gone").exists())
                self.log.rmdir() if self.log.is_dir() and not self.log.is_symlink() else self.log.unlink()
                for mark in ("lock", "note"):
                    (self.folder / mark).unlink()
        self.assertEqual(self.real("board-launcher://tmux/demo")[0], 0)
        self.assertTrue(self.log.read_text().endswith(" ok tmux/demo\n"))

    def test_a_large_log_moves_to_a_second_file(self):
        helper = module()
        self.log.write_text("old line\n" + "x" * helper.LOG_LIMIT)
        self.call("board-launcher://tmux/other", fresh=False)
        self.assertTrue((self.folder / "log.1").read_text().startswith("old line\n"))
        self.assertEqual(self.log.read_text().count("\n"), 1)
        self.assertIn(" refused (target not listed) tmux/other", self.log.read_text())

    def test_a_log_that_is_a_link_to_a_large_file_is_not_moved_and_not_written(self):
        helper = module()
        kept = Path(self.tmp.name) / "kept.txt"
        kept.write_text("x" * (helper.LOG_LIMIT + 1))
        os.utime(str(kept), (1000, 1000))
        self.log.symlink_to(kept)
        self.call("board-launcher://tmux/other", fresh=False)
        self.assertTrue(self.log.is_symlink(), "the link stays for the operator to see")
        self.assertFalse((self.folder / "log.1").exists() or (self.folder / "log.1").is_symlink())
        self.assertEqual((kept.stat().st_size, kept.stat().st_mtime), (helper.LOG_LIMIT + 1, 1000))


class StateFolderTest(Case):
    """The state folder belongs to this user, is no link, and has mode 700."""

    URL = "board-launcher://tmux/demo"

    def setUp(self):
        super().setUp()
        self.folder = Path(self.tmp.name) / "state" / "board-launcher"

    def mode(self):
        return self.folder.stat().st_mode & 0o7777

    def test_a_new_state_folder_has_mode_700(self):
        old = os.umask(0)
        try:
            self.assertEqual(self.real(self.URL)[0], 0)
        finally:
            os.umask(old)
        self.assertEqual(self.mode(), 0o700)
        self.assertNotIn(" note ", (self.folder / "log").read_text())
        self.assertEqual(self.call(self.URL)[0], 0)
        self.assertEqual((self.state / "board-launcher").stat().st_mode & 0o7777, 0o700, "a dry run makes the same folder")

    def test_a_state_folder_with_a_wider_mode_gets_mode_700_and_one_log_line(self):
        for mode in (0o775, 0o755, 0o777, 0o2775):
            with self.subTest(mode=oct(mode)):
                self.folder.mkdir(parents=True)
                self.folder.chmod(mode)
                (self.folder / "last").write_text("")
                os.utime(str(self.folder / "last"), (0, 0))
                self.assertEqual(self.real(self.URL), (0, {"state": "ok", "text": "started"}))
                self.assertEqual(self.mode(), 0o700)
                log = (self.folder / "log").read_text()
                self.assertEqual(log.count("\n"), 2, log)
                self.assertIn(" note the state folder %s had mode %o. It has mode 700 now\n" % (self.folder, mode & 0o777), log)
                self.assertTrue(log.endswith(" ok tmux/demo\n"))
                self.age("last", "last.tmux.demo")
                self.assertEqual(self.real(self.URL)[0], 0)
                self.assertEqual((self.folder / "log").read_text().count(" note "), 1, "the line comes one time")
                import shutil
                shutil.rmtree(str(self.folder))

    def test_a_state_folder_that_is_a_link_is_refused_and_nothing_goes_to_its_target(self):
        target = Path(self.tmp.name) / "target"
        target.mkdir(mode=0o700)
        self.folder.parent.mkdir()
        self.folder.symlink_to(target)
        code, reply = self.real(self.URL)
        self.assertEqual((code, reply), (1, {"state": "error", "text": "the state folder %s is a link or not a folder. Remove it" % self.folder}))
        self.assertEqual((self.started, self.notes), ([], []))
        code, reply = self.call(self.URL, fresh=False)
        self.assertEqual(self.call("board-launcher://tmux/other", fresh=False)[0], 2)
        self.assertEqual(list(target.iterdir()), [], "no state file goes through the link")
        code, out = self.call("--check", fresh=False)
        self.assertEqual((code, out.splitlines()[-1]), (1, "unsafe file: %s: the state folder is a link or not a folder" % self.folder))
        self.folder.unlink()
        self.folder.write_text("")
        self.assertEqual(self.real(self.URL)[1]["text"], "the state folder %s is a link or not a folder. Remove it" % self.folder)

    def test_a_state_folder_of_a_different_user_is_refused_and_keeps_its_mode(self):
        self.folder.mkdir(parents=True)
        self.folder.chmod(0o775)
        helper = self.helper = module()
        self.started, self.notes = [], []
        real, inode = os.fstat, self.folder.stat().st_ino

        def fake(fd):
            info = real(fd)
            if info.st_ino != inode:
                return info
            fields = list(info)[:10]
            fields[4] = os.getuid() + 1000
            return os.stat_result(fields)

        with mock.patch.object(helper.os, "fstat", fake):
            code, reply = self.real(self.URL)
        self.assertEqual((code, reply), (1, {"state": "error", "text": "the state folder %s belongs to a different user" % self.folder}))
        self.assertEqual((self.started, self.notes, self.mode()), ([], [], 0o775))
        self.assertEqual(list(self.folder.iterdir()), [])
        lstat = os.lstat

        def other(path, **more):
            info = lstat(path, **more)
            if info.st_ino != inode:
                return info
            fields = list(info)[:10]
            fields[4] = os.getuid() + 1000
            return os.stat_result(fields)

        with mock.patch.object(helper.os, "lstat", other), mock.patch.dict(os.environ, {"XDG_STATE_HOME": self.tmp.name + "/state"}):
            self.assertIn((self.folder, "the state folder belongs to a different user"), helper.unsafe_files())

    def test_the_commands_that_only_read_do_not_change_the_state_folder(self):
        self.folder.mkdir(parents=True)
        self.folder.chmod(0o775)
        for command in ("--check", "--report", "--test-link"):
            self.assertEqual(self.call(command, fresh=False)[0], 0)
        self.assertEqual((self.mode(), list(self.folder.iterdir())), (0o775, []))

    def test_the_install_scripts_make_the_state_folder_private(self):
        for name in ("install-windows.sh", "install-macos.sh"):
            with self.subTest(name=name):
                lines = [line.strip() for line in Path(HELPER).with_name(name).read_text().splitlines()]
                self.assertIn('state="${XDG_STATE_HOME:-$HOME/.local/state}/board-launcher"', lines)
                self.assertGreater(lines.index('private_folder "$state"'),
                                   lines.index('[ "$dry" = 1 ] && { echo "Dry run: nothing changed."; exit 0; }'))
                self.assertLess(lines.index('private_folder "$state"'), lines.index('"$python" -I "$dest/board_launcher.py" --check || broken=1'))


class ConfirmTest(Case):
    def program(self, name, body):
        path = Path(self.tmp.name) / name
        path.write_text("#!/bin/sh\n" + body + "\n")
        path.chmod(0o755)
        return str(path)

    def test_the_windows_question_is_ok_or_cancel_with_cancel_as_the_default(self):
        helper = module()
        self.assertIn("1 + 32 + 256)", helper.ASK_POWERSHELL)
        self.assertNotIn("4 + 32", helper.ASK_POWERSHELL)
        self.assertIn("-eq 1) { exit %d }" % helper.ASK_OK, helper.ASK_POWERSHELL)

    def test_on_windows_only_the_status_for_ok_is_a_yes(self):
        helper = module()
        self.assertNotIn(helper.ASK_OK, (0, 1, 2, 6, 255))
        # 1 is the status of a PowerShell error, 6 was Yes, 2 is Cancel, 255 is the end of the wait.
        for status, want in ((helper.ASK_OK, True), (0, False), (1, False), (2, False), (6, False), (255, False)):
            with self.subTest(status=status):
                fake = self.program("powershell.exe", "exit %d" % status)
                with mock.patch.object(helper, "is_wsl", lambda: True), \
                        mock.patch.object(helper, "windows_program", lambda name, key: fake):
                    self.assertIs(helper.dialog("text", True), want)

    def test_the_windows_window_gets_fixed_words_and_the_text_through_the_environment(self):
        helper = module()
        seen = Path(self.tmp.name) / "seen"
        # The stand-in writes each word of its command line and the text of the window, then ends like OK.
        fake = self.program("powershell.exe", "\n".join((
            'printf "%%s\\n" "$@" > "%s"' % seen,
            'printf "%%s" "$BOARD_LAUNCHER_NOTE" > "%s.note"' % seen,
            'printf "%%s" "$WSLENV" > "%s.names"' % seen,
            "exit %d" % helper.ASK_OK)))
        text = 'a "quoted" text; $(exit 73) `exit 73`'
        for ask, script in ((True, helper.ASK_POWERSHELL), (False, helper.NOTE_POWERSHELL)):
            with self.subTest(ask=ask):
                with mock.patch.object(helper, "is_wsl", lambda: True), \
                        mock.patch.object(helper, "windows_program", lambda name, key: fake):
                    self.assertIs(helper.dialog(text, ask), True)
                self.assertEqual(seen.read_text().splitlines(), ["-NoProfile", "-NonInteractive", "-Command", script])
                self.assertNotIn("quoted", seen.read_text(), "the text is in no word of the command line")
                self.assertEqual(Path(str(seen) + ".note").read_text(), text)
                self.assertIn("BOARD_LAUNCHER_NOTE", Path(str(seen) + ".names").read_text().split(":"))

    def test_a_window_program_that_does_not_start_is_never_a_yes(self):
        helper = module()
        with mock.patch.object(helper, "is_wsl", lambda: True), \
                mock.patch.object(helper, "windows_program", lambda name, key: self.tmp.name + "/absent/powershell.exe"):
            self.assertIsNone(helper.dialog("text", True))
        with mock.patch.object(helper, "is_wsl", lambda: True), \
                mock.patch.object(helper, "windows_program", lambda name, key: None):
            self.assertIsNone(helper.dialog("text", True))

    def test_on_macos_only_the_button_ok_is_a_yes(self):
        helper = module()
        self.assertIn('buttons {"Cancel", "OK"} default button "Cancel" cancel button "Cancel"', helper.ASK_SCRIPT)
        for printed, want in (("OK", True), ("Cancel", False), ("", False), ("Open", False)):
            with self.subTest(printed=printed):
                self.program("osascript", "echo '%s'" % printed)
                with mock.patch.object(helper, "is_wsl", lambda: False), \
                        mock.patch.object(helper, "sys", types.SimpleNamespace(platform="darwin")), \
                        mock.patch.dict(os.environ, {"PATH": self.tmp.name + ":/usr/bin:/bin"}):
                    self.assertIs(helper.dialog("text", True), want)

    def test_one_table_holds_the_default_of_confirm_for_each_kind_of_entry(self):
        helper = module()
        self.assertEqual(helper.CONFIRM_DEFAULT, {"term": False, "term-argv": True, "tmux": False,
                                                  "ssh": True, "claude": True, "ide": True})
        # Each kind that starts a command asks first, and no other kind does.
        self.assertEqual({k for k, v in helper.CONFIRM_DEFAULT.items() if v}, set(helper.STARTS_COMMAND))
        self.write(dict(CONFIG, term={"home": {}, "build": {"argv": ["make"]}, "quiet": {"argv": ["make"], "confirm": False}}))
        with mock.patch.dict(os.environ, {"BOARD_LAUNCHER_CONFIG": str(self.config)}), \
                mock.patch.dict(helper.CONFIRM_DEFAULT, {"term": True, "ssh": False}):
            cfg = helper.load_config()
        asks = {"%s/%s" % (a, n) for a in helper.ACTIONS for n in cfg[a] if cfg[a][n]["confirm"]}
        self.assertEqual(asks, {"term/home", "term/build", "claude/sample-project", "ide/sample-project"})

    def test_a_default_question_that_cannot_show_opens_nothing(self):
        helper = module()
        self.write(CONFIG)
        started = []
        with mock.patch.dict(os.environ, {"BOARD_LAUNCHER_CONFIG": str(self.config), "XDG_STATE_HOME": self.tmp.name + "/s",
                                          "BOARD_LAUNCHER_DRY_RUN": "0"}), \
                mock.patch.object(helper, "start", started.append), mock.patch.object(helper, "is_wsl", lambda: False), \
                mock.patch.object(helper, "has_window", lambda: True):
            for reply, want in ((False, helper.Refused), (None, helper.Failed)):
                with self.subTest(reply=reply), mock.patch.object(helper, "dialog", lambda message, ask: reply):
                    self.assertRaises(want, helper.from_url, ["board-launcher://claude/sample-project"])
                    os.utime(self.tmp.name + "/s/board-launcher/last", (0, 0))
                    os.utime(self.tmp.name + "/s/board-launcher/last.claude.sample-project", (0, 0))
                    os.utime(self.tmp.name + "/s/board-launcher/ask.claude.sample-project", (0, 0))
            self.assertEqual(started, [])
            with mock.patch.object(helper, "dialog", lambda message, ask: True):
                helper.from_url(["board-launcher://claude/sample-project"])
            self.assertEqual(len(started), 1)
            os.utime(self.tmp.name + "/s/board-launcher/last", (0, 0))
            asked = []
            with mock.patch.object(helper, "dialog", lambda message, ask: asked.append(message)):
                helper.from_url(["board-launcher://tmux/demo"])
            self.assertEqual((asked, len(started)), ([], 2), "a tmux attach opens with one click")


    def test_a_question_file_that_is_a_link_is_an_error_and_a_second_question_is_refused(self):
        import fcntl
        helper = module()
        state = Path(self.tmp.name) / "s" / "board-launcher"
        state.mkdir(parents=True)
        asked = []
        with mock.patch.dict(os.environ, {"XDG_STATE_HOME": self.tmp.name + "/s"}), \
                mock.patch.object(helper, "dialog", lambda message, ask: asked.append(message) or True):
            (state / "asking").symlink_to(Path(self.tmp.name) / "kept.txt")
            with self.assertRaises(helper.Failed) as caught:
                helper.confirmed("claude", "sample-project")
            self.assertEqual(str(caught.exception), "the state file %s is a link or not a regular file. Remove it" % (state / "asking"))
            (state / "asking").unlink()
            with open(str(state / "asking"), "w") as held:
                fcntl.flock(held, fcntl.LOCK_EX)
                with self.assertRaises(helper.Refused) as caught:
                    helper.confirmed("claude", "sample-project")
                self.assertEqual(str(caught.exception), "a question is open")
            self.assertEqual(asked, [])
            self.assertIs(helper.confirmed("claude", "sample-project"), True)


class QuestionLimitTest(Case):
    """A question that got Cancel or no answer stops the next questions for a time."""

    def setUp(self):
        super().setUp()
        self.helper = module()
        self.marks = Path(self.tmp.name) / "s" / "board-launcher"
        self.started, self.asked, self.notes, self.reply = [], [], [], False
        names = {"n%d" % i: {"cwd": "/srv/sample"} for i in range(6)}
        self.write(dict(CONFIG, claude=dict(names, **CONFIG["claude"])))

        def dialog(message, ask):
            (self.asked if ask else self.notes).append(message)
            return self.reply if ask else False

        for patch in (
                mock.patch.dict(os.environ, {"BOARD_LAUNCHER_CONFIG": str(self.config), "XDG_STATE_HOME": self.tmp.name + "/s",
                                             "BOARD_LAUNCHER_DRY_RUN": "0"}),
                mock.patch.object(self.helper, "start", self.started.append),
                mock.patch.object(self.helper, "is_wsl", lambda: False),
                mock.patch.object(self.helper, "has_window", lambda: True),
                mock.patch.object(self.helper, "dialog", dialog)):
            patch.start()
            self.addCleanup(patch.stop)

    def old(self, *names):
        for name in names:
            os.utime(str(self.marks / name), (0, 0))

    def open(self, entry, answer=False):
        """One link for an entry. Returns the state text of the helper, and makes the launch slots free again."""
        self.reply = answer
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.helper.main(["board-launcher://" + entry])
        self.old(*[name for name in ("last", "last." + entry.replace("/", ".")) if (self.marks / name).exists()])
        return json.loads(out.getvalue())["text"]

    def test_a_cancelled_question_stops_the_next_question_for_that_name_for_30_seconds(self):
        self.assertEqual(self.helper.ASK_INTERVAL, 30)
        self.assertEqual(self.open("claude/sample-project"), "not confirmed")
        self.assertEqual(self.open("claude/sample-project"), "asked too soon")
        self.assertEqual(len(self.asked), 1, "no second question")
        self.assertEqual(self.open("ide/sample-project"), "not confirmed", "a different name still asks")
        self.assertEqual(len(self.asked), 2)
        self.old("ask.claude.sample-project")
        self.assertEqual(self.open("claude/sample-project", answer=True), "started")
        self.assertEqual((len(self.asked), len(self.started)), (3, 1))

    def test_a_request_while_a_question_is_open_has_its_own_state_and_takes_no_launch_slot(self):
        import fcntl
        self.marks.mkdir(parents=True)
        with open(str(self.marks / "asking"), "w") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            self.reply = True
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = self.helper.main(["board-launcher://claude/sample-project"])
        self.assertEqual((code, json.loads(out.getvalue())), (2, {"state": "refused", "text": "a question is open"}))
        self.assertEqual((self.asked, self.started), ([], []))
        self.assertTrue((self.marks / "log").read_text().endswith(" refused (a question is open) claude/sample-project\n"))
        self.assertEqual(len(self.notes), 1)
        self.assertIn("claude/sample-project was not opened: a question of the launcher is open. "
                      "Answer it, then click again.", self.notes[0])
        self.assertEqual([p.name for p in self.marks.iterdir() if p.name.startswith("last")], [], "no launch slot")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.helper.main(["board-launcher://tmux/demo"]), 0, "a different name opens at once")
        self.old("last")
        self.assertEqual(self.open("claude/sample-project", answer=True), "started", "the name of the refused request has a free slot")
        self.assertEqual(len(self.started), 2)

    def test_a_question_that_comes_too_fast_is_not_asked(self):
        self.reply = True
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.helper.main(["board-launcher://claude/sample-project"]), 0)
            self.assertEqual(self.helper.main(["board-launcher://claude/sample-project"]), 2)
        self.assertIn('"text": "too fast"', out.getvalue())
        self.assertEqual((len(self.asked), len(self.started)), (1, 1))

    def test_an_ok_answer_takes_no_question_slot(self):
        for count in (1, 2, 3, 4, 5):
            self.assertEqual(self.open("claude/sample-project", answer=True), "started")
            self.assertEqual((len(self.asked), len(self.started)), (count, count))
        self.assertEqual([p.name for p in self.marks.iterdir() if p.name.startswith(("ask.", "declined."))], [])

    def test_a_refused_question_shows_one_message_window_inside_the_window_limit_and_goes_to_the_log(self):
        self.open("claude/sample-project")
        for _ in range(4):
            self.assertEqual(self.open("claude/sample-project"), "asked too soon")
        self.assertEqual(len(self.notes), 1, "the limit of the message windows holds")
        self.assertIn("claude/sample-project was not opened: its last question got Cancel or no answer. Wait 30 seconds", self.notes[0])
        log = (self.marks / "log").read_text()
        self.assertEqual(log.count(" refused (asked too soon) claude/sample-project\n"), 4)
        self.assertEqual(self.started, [])

    def test_a_refused_question_takes_no_launch_slot(self):
        self.open("claude/sample-project")
        self.reply = False
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.helper.main(["board-launcher://claude/sample-project"]), 2)
            self.assertEqual(self.helper.main(["board-launcher://tmux/demo"]), 0, "the slot of all names is free")
        self.assertEqual(len(self.started), 1)

    def test_three_declined_questions_for_one_name_in_five_minutes_stop_that_name_and_no_other_name(self):
        self.assertEqual((self.helper.ASK_CEILING, self.helper.ASK_WINDOW), (3, 300))
        for _ in range(3):
            self.assertEqual(self.open("claude/n0"), "not confirmed")
            self.old("ask.claude.n0")
        self.assertEqual(self.open("claude/n0"), "this key was declined too often")
        self.assertEqual(self.open("claude/n0", answer=True), "this key was declined too often", "no question, so no OK")
        self.assertEqual((len(self.asked), self.started), (3, []))
        self.assertEqual(len(self.notes), 1)
        self.assertIn("claude/n0 was not opened: 3 questions for this key got Cancel or no answer. "
                      "Wait 5 minutes, then click again.", self.notes[0])
        self.assertIn(" refused (this key was declined too often) claude/n0\n", (self.marks / "log").read_text())
        self.assertEqual(self.open("claude/n1", answer=True), "started", "a different name still asks")
        self.assertEqual(self.open("ide/sample-project"), "not confirmed", "a different name still asks")
        self.assertEqual(len(self.asked), 5)
        self.assertEqual(sorted(p.name for p in self.marks.iterdir() if p.name.startswith("declined.claude.")),
                         ["declined.claude.n0.0", "declined.claude.n0.1", "declined.claude.n0.2"])
        self.old("declined.claude.n0.1")
        self.assertEqual(self.open("claude/n0"), "not confirmed", "one slot of the name is free again")
        self.old("ask.claude.n0")
        self.assertEqual(self.open("claude/n0", answer=True), "this key was declined too often")

    def test_six_declined_questions_over_all_names_in_five_minutes_stop_the_questions_for_all_names(self):
        self.assertEqual(self.helper.ASK_CEILING_ALL, 6)
        for i in range(6):
            self.assertEqual(self.open("claude/n%d" % i), "not confirmed")
        self.assertEqual(self.open("claude/sample-project"), "too many questions were declined")
        self.assertEqual(self.open("ide/sample-project", answer=True), "too many questions were declined", "no question, so no OK")
        self.assertEqual((len(self.asked), self.started), (6, []))
        self.assertEqual(len(self.notes), 1)
        self.assertIn("claude/sample-project was not opened: 6 questions for all keys together got Cancel or no answer. "
                      "Wait 5 minutes, then click again.", self.notes[0])
        log = (self.marks / "log").read_text()
        self.assertIn(" refused (too many questions were declined) claude/sample-project\n", log)
        self.assertNotIn("this key was declined too often", log)
        self.assertEqual(self.open("tmux/demo"), "started", "an entry that does not ask still opens")
        self.old("declined.3")
        self.assertEqual(self.open("claude/sample-project"), "not confirmed", "one slot of the ceiling is free again")
        self.assertEqual(self.open("ide/sample-project", answer=True), "too many questions were declined")
        self.assertEqual(sorted(p.name for p in self.marks.iterdir() if re.fullmatch(r"declined\.\d+", p.name)),
                         ["declined.%d" % i for i in range(6)])

    def test_a_mark_of_a_ceiling_with_a_time_in_the_future_counts_as_free(self):
        self.marks.mkdir(parents=True)
        names = ["declined.%d" % i for i in range(6)] + ["declined.claude.n0.%d" % i for i in range(3)]
        for name in names:
            (self.marks / name).write_text("")
            os.utime(str(self.marks / name), (time.time() + 3600,) * 2)
        self.assertEqual(self.open("claude/n0", answer=True), "started")

    def test_a_mark_of_a_question_has_mode_600(self):
        self.open("claude/n0")
        names = sorted(p.name for p in self.marks.iterdir() if p.name.startswith(("ask.", "declined.")))
        self.assertEqual(names, ["ask.claude.n0", "declined.0", "declined.claude.n0.0"])
        for name in names:
            self.assertEqual(stat.S_IMODE((self.marks / name).stat().st_mode), 0o600, name)

    def test_a_question_mark_that_is_a_link_is_an_error_and_no_question_shows(self):
        kept = Path(self.tmp.name) / "kept.txt"
        kept.write_text("keep")
        os.utime(str(kept), (1000, 1000))
        self.marks.mkdir(parents=True)
        for name in ("ask.claude.sample-project", "declined.0", "declined.5", "declined.claude.sample-project.0",
                     "declined.claude.sample-project.2"):
            with self.subTest(name=name):
                (self.marks / name).symlink_to(kept)
                text = self.open("claude/sample-project", answer=True)
                (self.marks / name).unlink()
                self.assertEqual(text, "the state file %s is a link or not a regular file. Remove it" % (self.marks / name))
                self.assertEqual((kept.read_text(), kept.stat().st_mtime), ("keep", 1000))
                self.assertEqual(self.started, [])
        self.assertEqual(self.asked, [])


class NoWindowTest(Case):
    """A system that is not Windows with WSL and not macOS can show no confirm window."""

    SYSTEMS = (("linux", False, "linux"), ("wsl", True, "linux"), ("macos", False, "darwin"))

    def on(self, helper, wsl, platform, dry="1"):
        stack = contextlib.ExitStack()
        stack.enter_context(mock.patch.dict(os.environ, {
            "BOARD_LAUNCHER_CONFIG": str(self.config), "XDG_STATE_HOME": self.tmp.name + "/s", "BOARD_LAUNCHER_DRY_RUN": dry}))
        stack.enter_context(mock.patch.object(helper, "is_wsl", lambda: wsl))
        stack.enter_context(mock.patch.object(helper, "sys", types.SimpleNamespace(platform=platform, executable=sys.executable)))
        return stack

    def main(self, helper, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = helper.main(list(args))
        return code, out.getvalue()

    def test_only_windows_with_wsl_and_macos_have_a_confirm_window(self):
        helper = module()
        for name, wsl, platform in self.SYSTEMS:
            with self.subTest(system=name), self.on(helper, wsl, platform):
                self.assertIs(helper.has_window(), name != "linux")

    def test_check_names_each_entry_that_cannot_ask_on_a_system_without_a_window(self):
        helper = module()
        self.write(dict(CONFIG, claude={"sample-project": {"cwd": "/srv/sample"}, "quiet": {"cwd": "/srv/sample", "confirm": False}},
                        tmux={"demo": {"confirm": True}, "plain": {}}))
        want = [
            "no confirm window: term/build asks first, and this system can show no window",
            "no confirm window: tmux/demo asks first, and this system can show no window",
            "no confirm window: ssh/lab-vm-01 asks first, and this system can show no window",
            "no confirm window: claude/sample-project asks first, and this system can show no window",
            "no confirm window: ide/sample-project asks first, and this system can show no window",
            'These entries cannot open here. Put "confirm": false in an entry, or use Windows with WSL or macOS.',
            "Edit these entries in %s" % self.config,
        ]
        for name, wsl, platform in self.SYSTEMS:
            with self.subTest(system=name), self.on(helper, wsl, platform):
                code, out = self.main(helper, "--check")
                self.assertEqual(code, 0, out)
                lines = [line for line in out.splitlines() if not line.startswith(("missing folder", "absent program"))]
                if name == "linux":
                    self.assertEqual(lines[-7:], want)
                else:
                    self.assertNotIn("no confirm window", out)
                    self.assertNotIn("cannot open here", out)

    def test_check_adds_no_line_when_no_entry_asks(self):
        helper = module()
        self.write({"terminal": {"argv": ["term", "-e"]}, "term": {"home": {"cwd": "/"}},
                    "claude": {"quiet": {"cwd": "/", "confirm": False}}, "claude_command": ["sh"]})
        with self.on(helper, False, "linux"):
            out = self.main(helper, "--check")[1]
        self.assertEqual(out.splitlines()[2:], [
            'terminal: ["term", "-e"]',
            "opens without a question: claude/quiet",
            'Each of these starts a command as soon as a link asks for it. '
            'Remove "confirm": false from an entry to get a question first.',
        ])

    def test_the_log_says_what_to_do_when_the_system_has_no_window(self):
        helper = module()
        started, asked = [], []
        with self.on(helper, False, "linux", dry="0"), mock.patch.object(helper, "start", started.append), \
                mock.patch.object(helper, "dialog", lambda message, ask: asked.append(message)):
            code, out = self.main(helper, "board-launcher://claude/sample-project")
            text = ('no confirm window is possible on this system. Put "confirm": false in the entry '
                    'claude/sample-project, or use Windows with WSL or macOS')
            self.assertEqual((code, json.loads(out)), (1, {"state": "error", "text": text}))
            log = (Path(self.tmp.name) / "s" / "board-launcher" / "log").read_text()
            self.assertEqual(log.count("\n"), 1)
            self.assertTrue(log.endswith(" error %s\n" % text), log)
            self.assertLessEqual(len(log), helper.LINE_LIMIT + 30)
            self.assertTrue(log.rstrip("\n").isprintable())
            self.assertEqual((started, asked), ([], []), "nothing starts and no window is tried")
            self.assertEqual(self.main(helper, "board-launcher://tmux/demo")[0], 0, "an entry that does not ask still opens")
            self.assertEqual(len(started), 1)

    def test_a_dry_run_reports_the_same_error_when_the_system_has_no_window(self):
        helper = module()
        text = ('no confirm window is possible on this system. Put "confirm": false in the entry '
                'claude/sample-project, or use Windows with WSL or macOS')
        with self.on(helper, False, "linux"):
            code, out = self.main(helper, "board-launcher://claude/sample-project")
            self.assertEqual((code, json.loads(out)), (1, {"state": "error", "text": text}))
            code, out = self.main(helper, "board-launcher://tmux/demo")
            self.assertEqual((code, json.loads(out)["text"]), (0, "started"), "an entry that does not ask has a dry run")
        with self.on(helper, False, "linux", dry="0"), mock.patch.object(helper, "start", lambda argv: None):
            self.assertEqual(json.loads(self.main(helper, "board-launcher://claude/sample-project")[1])["text"], text)
            self.assertEqual(sorted(p.name for p in (Path(self.tmp.name) / "s" / "board-launcher").iterdir()), ["log"],
                             "the refused launch takes no slot")

    def test_a_dry_run_reports_a_state_file_that_is_a_link_and_writes_nothing(self):
        helper = module()
        state = Path(self.tmp.name) / "s" / "board-launcher"
        state.mkdir(parents=True)
        kept = Path(self.tmp.name) / "kept.txt"
        cases = [("tmux/demo", name) for name in ("lock", "last.tmux.demo", "last")]
        cases += [("claude/sample-project", name) for name in (
            "ask.claude.sample-project", "declined.0", "declined.claude.sample-project.0", "asking", "lock")]
        for entry, name in cases:
            with self.subTest(entry=entry, name=name), self.on(helper, True, "linux"), \
                    mock.patch.object(helper, "launch_command", lambda cfg, action, target: ["x"]):
                kept.write_text("keep")
                os.utime(str(kept), (1000, 1000))
                (state / name).symlink_to(kept)
                code, out = self.main(helper, "board-launcher://" + entry)
                (state / name).unlink()
                self.assertEqual((code, json.loads(out)["text"]),
                                 (1, "the state file %s is a link or not a regular file. Remove it" % (state / name)))
                self.assertEqual((kept.read_text(), kept.stat().st_mtime), ("keep", 1000))
                self.assertEqual(sorted(p.name for p in state.iterdir()), ["log"], "a dry run writes no mark")
                self.assertIn(" state-error the state file ", (state / "log").read_text())

    def test_a_window_that_fails_on_a_system_that_has_one_keeps_its_own_text(self):
        helper = module()
        for name, wsl, platform in self.SYSTEMS[1:]:
            with self.subTest(system=name), self.on(helper, wsl, platform, dry="0"), \
                    mock.patch.object(helper, "start", lambda argv: None), \
                    mock.patch.object(helper, "launch_command", lambda cfg, action, target: ["x"]), \
                    mock.patch.object(helper, "dialog", lambda message, ask: None):
                self.assertEqual(json.loads(self.main(helper, "board-launcher://claude/sample-project")[1])["text"],
                                 "could not ask for confirmation")
                os.utime(self.tmp.name + "/s/board-launcher/last", (0, 0))
                os.utime(self.tmp.name + "/s/board-launcher/last.claude.sample-project", (0, 0))


class ScriptTest(unittest.TestCase):
    """The install and uninstall scripts are not run here. These tests read their text."""

    def script(self, name):
        return Path(HELPER).with_name(name).read_text()

    def test_the_install_scripts_print_what_each_entry_runs(self):
        for name in ("install-windows.sh", "install-macos.sh"):
            with self.subTest(name=name):
                self.assertRegex(self.script(name), r'board_launcher\.py" --check')
                self.assertIn("Read what each entry runs", self.script(name))

    def test_the_install_scripts_go_on_after_a_note_and_say_when_the_check_fails(self):
        for name in ("install-windows.sh", "install-macos.sh"):
            with self.subTest(name=name):
                lines = [line.strip() for line in self.script(name).splitlines()]
                self.assertIn('"$python" -I "$dest/board_launcher.py" --check || broken=1', lines)
                self.assertNotIn("--check || true", self.script(name))
                at = lines.index('if [ "$broken" = 1 ]; then')
                self.assertGreater(at, lines.index('"$python" -I "$dest/board_launcher.py" --check || broken=1'))
                self.assertIn("the check found a broken configuration or a file that is not safe", lines[at + 1])
                self.assertEqual(lines[at + 2:at + 4], ["exit 1", "fi"])
                self.assertEqual(lines[-1], "fi", "each other step comes before this end")

    def test_each_install_script_names_the_system_python_by_its_full_path(self):
        windows, macos = self.script("install-windows.sh"), self.script("install-macos.sh")
        self.assertIn("\npython=/usr/bin/python3\n", windows)
        self.assertIn('\npython="/usr/bin/python3"\n', macos)
        for name, text in (("install-windows", windows), ("install-macos", macos)):
            with self.subTest(name=name):
                self.assertNotIn("command -v python", text, "no Python from PATH")
                self.assertEqual(text.count("python="), 1)
                tests = [line for line in text.splitlines() if '[ -x "$python" ]' in line]
                self.assertEqual(len(tests), 1)
                self.assertIn("is absent or not executable", tests[0])
                self.assertRegex(tests[0], r"(fail|exit 1)")
                self.assertLess(text.index(tests[0]), text.index("Dry run: nothing changed"), "the test comes before each change")

    def functions(self, name):
        """The text of the two functions that write the files of an install script."""
        import re
        text = self.script(name)
        found = [re.search(r"^%s\(\) \{\n.*?^\}\n" % function, text, re.M | re.S) for function in ("private_folder", "put")]
        self.assertTrue(all(found), name)
        return "".join(match.group(0) for match in found)

    def test_the_install_scripts_write_each_file_through_a_temporary_file_in_a_private_folder(self):
        windows, macos = self.script("install-windows.sh"), self.script("install-macos.sh")
        self.assertEqual(self.functions("install-windows.sh"), self.functions("install-macos.sh"))
        for name, text in (("install-windows", windows), ("install-macos", macos)):
            with self.subTest(name=name):
                lines = [line.strip() for line in text.splitlines()]
                self.assertNotRegex(text, r"(?m)^\s*install ", "no file is written in place")
                self.assertNotRegex(text, r'> "\$(dest|config)', "no redirect to a file of the install")
                folder = lines.index('private_folder "$dest"')
                helper = lines.index('put 755 "$dest/board_launcher.py" < "$here/board_launcher.py"')
                self.assertLess(lines.index('[ "$dry" = 1 ] && { echo "Dry run: nothing changed."; exit 0; }'), folder)
                self.assertLess(folder, helper, "the folder has mode 700 before a file goes into it")
                self.assertIn('put 600 "$config" < "$here/config.example.json"', text)
        lines = [line.strip() for line in windows.splitlines()]
        saved = [line for line in lines if "install.json" in line and not line.startswith("#")]
        self.assertEqual(saved, ['printf \'{"wt_path": "%s", "powershell": "%s"}\\n\' "$wt" "$powershell" | put 600 "$dest/install.json"'])
        self.assertGreater(lines.index(saved[0]), lines.index('private_folder "$dest"'))

    def test_the_functions_that_write_refuse_a_link_and_leave_no_temporary_file(self):
        """This test runs the two functions alone, on files of the test. It does not run an install script."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        body = 'set -euo pipefail\nfail() { echo "fail: $*" >&2; exit 1; }\n' + self.functions("install-windows.sh") + '"$@"\n'

        def run(*args, text=""):
            done = subprocess.run(["bash", "-c", body, "bash", *args], input=text, capture_output=True, text=True, timeout=20)
            return done.returncode, done.stderr.strip()

        def mode(path):
            return path.stat().st_mode & 0o777

        new = root / "a" / "new"
        self.assertEqual(run("private_folder", str(new)), (0, ""))
        self.assertEqual(mode(new), 0o700)
        wide = root / "wide"
        wide.mkdir()
        wide.chmod(0o777)
        self.assertEqual(run("private_folder", str(wide)), (0, ""))
        self.assertEqual(mode(wide), 0o700, "a folder that was there gets mode 700 too")
        (root / "link").symlink_to(wide)
        code, error = run("private_folder", str(root / "link"))
        self.assertEqual((code, error), (1, "fail: %s is a link. Remove it, then run this script again." % (root / "link")))

        target = new / "install.json"
        self.assertEqual(run("put", "600", str(target), text="one\n"), (0, ""))
        self.assertEqual((target.read_text(), mode(target)), ("one\n", 0o600))
        other = new / "other-name"
        os.link(str(target), str(other))
        self.assertEqual(run("put", "755", str(target), text="two\n"), (0, ""))
        self.assertEqual((target.read_text(), mode(target)), ("two\n", 0o755))
        self.assertEqual(other.read_text(), "one\n", "the rename gives the name a new file and does not write the old one")
        other.unlink()

        kept = root / "kept.txt"
        kept.write_text("keep")
        for name, make in (("a link to a file", lambda: target.symlink_to(kept)),
                           ("a link to nothing", lambda: target.symlink_to(root / "gone.txt")),
                           ("a folder", target.mkdir)):
            with self.subTest(target=name):
                target.unlink()
                make()
                code, error = run("put", "600", str(target), text="planted\n")
                self.assertEqual((code, error), (1, "fail: %s is a link or not a regular file. Remove it, then run this script again." % target))
                self.assertEqual(kept.read_text(), "keep")
                self.assertFalse((root / "gone.txt").exists())
                if target.is_dir() and not target.is_symlink():
                    target.rmdir()
                    target.write_text("")
        self.assertEqual(sorted(p.name for p in new.iterdir()), ["install.json"], "no temporary file stays")
        new.chmod(0o500)
        try:
            if os.access(str(new), os.W_OK):
                self.skipTest("this user can write a folder without the write bit")
            code, error = run("put", "600", str(new / "second"), text="x")
            self.assertEqual((code, error.splitlines()[-1]), (1, "fail: cannot write in %s" % new))
        finally:
            new.chmod(0o700)

    def test_each_script_parses(self):
        for name in ("install-windows.sh", "install-macos.sh", "uninstall-windows.sh", "uninstall-macos.sh"):
            with self.subTest(name=name):
                done = subprocess.run(["bash", "-n", str(Path(HELPER).with_name(name))], capture_output=True, text=True)
                self.assertEqual((done.returncode, done.stderr), (0, ""))

    def test_each_script_starts_python_in_isolated_mode(self):
        windows, macos = self.script("install-windows.sh"), self.script("install-macos.sh")
        self.assertIn('-e $python -I $dest/board_launcher.py \\"%1\\"', windows)
        self.assertIn('quoted form of "$(as_text "$python")" & " -I " & quoted form of "$(as_text "$dest/board_launcher.py")"', macos)
        for text in (windows, macos):
            self.assertNotRegex(text, r'python"? "?\$dest/board_launcher\.py', "no start of the helper without -I")

    def test_the_windows_command_starts_the_helper_without_a_console_window(self):
        windows = self.script("install-windows.sh")
        lines = [line.strip() for line in windows.splitlines()]
        # conhost.exe is a windowless program. With --headless it gives wsl.exe a console that has no window,
        # so Windows opens no console window and no terminal tab for the start of the helper.
        self.assertIn('host="\\"$conhost_win\\" --headless "', lines)
        self.assertIn('command="$host\\"$wsl_win\\" -d $distro -e $python -I $dest/board_launcher.py \\"%1\\""', lines)
        self.assertIn('conhost_win="$(wslpath -w "$(find_exe conhost.exe)")"', lines)
        self.assertEqual(windows.count("%1"), 1, "the URL is one quoted word, one time")
        # A launcher that passes the URL through a shell can run text from the URL as a command.
        self.assertNotRegex("\n".join(line for line in lines if line.startswith("command=")), r"wslg|sh(\.exe)? -l?c\b|cmd(\.exe)? /c",
                            "the registry command has no shell line")
        self.assertEqual([line for line in lines if "shell\\\\open\\\\command" in line],
                         ['"$reg" add "$key\\\\shell\\\\open\\\\command" /ve /d "$command" /f >/dev/null'])
        for word in ("mshta", "start /min", "-WindowStyle"):
            self.assertNotIn(word, windows)

    def test_the_macos_install_opens_a_link_only_for_a_configuration_that_it_created(self):
        lines = [line.strip() for line in self.script("install-macos.sh").splitlines()]
        self.assertIn('[ -e "$config" ] || { put 600 "$config" < "$here/config.example.json"; created=1; }', lines)
        self.assertIn("created=0", lines)
        opens = [i for i, line in enumerate(lines) if line.startswith("open ")]
        self.assertEqual(len(opens), 1)
        branch = [line for line in lines[:opens[0]] if line.startswith(("if ", "elif ", "else"))][-1]
        self.assertEqual(branch, 'elif [ "$created" = 1 ]; then')
        self.assertIn('echo "Test it: open \\"$link\\""', lines)

    def test_uninstall_says_what_stays(self):
        for name in ("uninstall-windows.sh", "uninstall-macos.sh"):
            with self.subTest(name=name):
                text = self.script(name)
                self.assertIn('\\"Always allow\\"', text)
                self.assertIn("Delete browsing data", text)
                self.assertIn("The configuration file stays", text)
        self.assertIn("tccutil reset AppleEvents local.board-launcher", self.script("uninstall-macos.sh"))

    def test_the_macos_install_leaves_no_temporary_file(self):
        text = self.script("install-macos.sh")
        self.assertIn('tmp="$(mktemp -d -t board-launcher)"', text)
        self.assertIn("trap 'rm -rf \"$tmp\"' EXIT", text)
        self.assertNotIn("$(mktemp -t board-launcher).applescript", text)

    def test_the_macos_install_asks_a_plain_question_and_asks_for_no_report(self):
        text = self.script("install-macos.sh")
        self.assertIn('echo "Did an iTerm tab open for $link?"', text)
        self.assertIn('echo "Then check that an iTerm tab opened for $link."', text)
        self.assertIn('"$python" -I "$dest/board_launcher.py" --report', text, "the report line stays")
        for name in ("install-macos.sh", "uninstall-macos.sh"):
            for words in ("send back", "not tested", "not run again", "before this version"):
                self.assertNotIn(words, self.script(name).lower())

    def test_the_windows_install_has_a_switch_for_the_plain_wsl_command(self):
        windows = self.script("install-windows.sh")
        lines = windows.splitlines()
        first, last = lines.index('host="\\"$conhost_win\\" --headless "'), [i for i, line in enumerate(lines) if line.startswith("command=")]
        self.assertEqual(len(last), 1, "one command line for both forms")
        self.assertEqual(lines[first + 1:last[0]], ['[ "${BOARD_LAUNCHER_PLAIN_WSL:-}" = 1 ] && host=""'])
        part = "\n".join(["set -euo pipefail", "conhost_win='C:\\Windows\\System32\\conhost.exe'", "wsl_win='C:\\Windows\\System32\\wsl.exe'",
                          "distro=Sample python=/usr/bin/python3 dest=/home/user/.local/share/board-launcher"]
                         + lines[first:last[0] + 1] + ['printf "%s" "$command"'])
        plain = '"C:\\Windows\\System32\\wsl.exe" -d Sample -e /usr/bin/python3 -I /home/user/.local/share/board-launcher/board_launcher.py "%1"'
        hidden = '"C:\\Windows\\System32\\conhost.exe" --headless ' + plain
        for value, want in ((None, hidden), ("", hidden), ("0", hidden), ("yes", hidden), ("1", plain)):
            with self.subTest(value=value):
                env = {name: text for name, text in os.environ.items() if name != "BOARD_LAUNCHER_PLAIN_WSL"}
                if value is not None:
                    env["BOARD_LAUNCHER_PLAIN_WSL"] = value
                done = subprocess.run(["bash", "-c", part], capture_output=True, text=True, env=env, timeout=20)
                self.assertEqual((done.returncode, done.stdout, done.stderr), (0, want, ""))
        self.assertEqual(subprocess.run(["bash", "-n", str(Path(HELPER).with_name("install-windows.sh"))], capture_output=True).returncode, 0)
        self.assertIn("#   BOARD_LAUNCHER_PLAIN_WSL=1 bash install-windows.sh", windows)

    def test_uninstall_removes_the_mark_of_each_name(self):
        for name in ("uninstall-windows.sh", "uninstall-macos.sh"):
            with self.subTest(name=name):
                self.assertIn(' "$state"/last.*', self.script(name))
                self.assertIn(' "$state"/ask.* "$state"/declined.*', self.script(name))
        # The pattern declined.* covers the marks of each name and the marks of all names.
        own, ceiling, total = module().ask_marks("claude", "sample-project")
        for mark in [own] + ceiling + total:
            self.assertRegex(mark.name, r"^(ask|declined)\.[a-z0-9.-]+$")
        self.assertEqual((len(ceiling), len(total)), (3, 6))


if __name__ == "__main__":
    unittest.main()
