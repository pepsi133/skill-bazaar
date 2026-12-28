"""Tests of session_links.py. They start no tmux, no Claude and no network: every program is a fake.

Run: python3 -m unittest discover -s plugins/session-manager/tests -p 'test_*.py'
"""

import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SOURCE = Path(__file__).resolve().parent.parent / "skills" / "session-manager" / "scripts" / "session_links.py"
spec = importlib.util.spec_from_file_location("session_links", SOURCE)
links = importlib.util.module_from_spec(spec)
spec.loader.exec_module(links)

# Invented ids. No real session has them.
SID = "00000000-0000-4000-8000-000000000001"
OTHER = "00000000-0000-4000-8000-000000000002"


class SessionLinks(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.project = Path(folder.name) / "projects" / "-home-user-demo"
        self.project.mkdir(parents=True)
        self.panes = "100 demo\n200 demo-two\n300 Lab_1\n400 two words\n"
        self.agents = [{"name": "another name", "pid": 111, "sessionId": SID}, {"name": "demo", "pid": 222, "sessionId": OTHER}]
        self.calls = []
        for patch in (mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": folder.name}), mock.patch.object(links, "output", self.output)):
            patch.start()
            self.addCleanup(patch.stop)
        self.transcript(SID, self.bridge(SID, "cse_01EXAMPLEold"), self.bridge(SID, "cse_01EXAMPLEnew"))
        self.transcript(OTHER, self.bridge(OTHER, "cse_01EXAMPLEother"))

    def output(self, *argv):
        self.calls.append(argv)
        if argv[0] == "tmux":
            return self.panes
        if argv[0] == "ps":
            return "1 0\n100 1\n110 100\n111 110\n200 1\n222 200\n300 1\n"
        return json.dumps(self.agents)

    def bridge(self, sid, value):
        return json.dumps({"type": "bridge-session", "sessionId": sid, "bridgeSessionId": value})

    def transcript(self, sid, *lines):
        (self.project / (sid + ".jsonl")).write_text("\n".join(lines) + "\n", encoding="utf-8")

    def run_main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = links.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_both_links_come_from_the_process_and_the_newest_id(self):
        code, out, err = self.run_main("demo")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(json.loads(out), {
            "links": [{"label": "Open the session in the browser", "url": "https://claude.ai/code/session_01EXAMPLEnew"}],
            "launch": [{"action": "tmux", "name": "demo", "label": "Open the session in a terminal tab"}]})

    def test_a_bad_name_is_refused_before_any_program_starts(self):
        for name in ("demo;ls", "demo:0", "demo.0", "=demo", "a b", "", "$(id)", "../demo", "demo\n", "x" * 65):
            self.assertEqual(self.run_main(name)[0], 1, name)
        self.assertEqual(self.run_main("--help")[0], 2)
        self.assertEqual(self.calls, [])

    def test_a_part_of_a_name_is_no_match(self):
        for name in ("dem", "demo-", "two"):
            code, out, err = self.run_main(name)
            self.assertEqual((code, out), (1, ""))
            self.assertIn("no tmux session has exactly this name", err)

    def test_a_message_that_quotes_a_record_gives_no_id(self):
        quoted = json.dumps({"type": "user", "sessionId": SID, "message": self.bridge(SID, "cse_01EXAMPLEfalse")})
        foreign = self.bridge(OTHER, "cse_01EXAMPLEforeign")
        self.transcript(SID, self.bridge(SID, "cse_01EXAMPLEtrue"), quoted, foreign, '{"type": "bridge-session", broken')
        self.assertEqual(json.loads(self.run_main("demo")[1])["links"][0]["url"], links.PAGE + "01EXAMPLEtrue")

    def test_without_a_good_id_only_the_terminal_link_stays(self):
        for lines in ((), (self.bridge(SID, "cse_01EXAMPLE/../../x"),), (self.bridge(SID, "https://example.com"),), (self.bridge(SID, None),)):
            self.transcript(SID, *lines)
            code, out, err = self.run_main("demo")
            self.assertEqual((code, list(json.loads(out))), (3, ["launch"]))
            self.assertIn("/remote-control", err)

    def test_two_sessions_in_one_tmux_session_give_no_browser_link(self):
        self.agents.append({"pid": 110, "sessionId": OTHER})
        code, out, err = self.run_main("demo")
        self.assertEqual((code, list(json.loads(out))), (3, ["launch"]))
        self.assertIn("2 Claude Code sessions", err)

    def test_a_name_outside_the_key_pattern_has_no_terminal_link(self):
        self.agents.append({"pid": 300, "sessionId": SID})
        code, out, err = self.run_main("Lab_1")
        self.assertEqual((code, list(json.loads(out))), (3, ["links"]))
        self.assertIn("no terminal link", err)

    def test_data_of_another_form_keeps_the_terminal_link_and_shows_no_path(self):
        for agents in ({"error": "x"}, ["text"], [{"pid": [1], "sessionId": SID}], None):
            self.agents = agents
            code, out, err = self.run_main("demo")
            self.assertEqual((code, list(json.loads(out))), (3, ["launch"]), agents)
            self.assertNotIn(str(self.project), err)
        with mock.patch.object(links, "page_address", side_effect=PermissionError(13, "denied", str(self.project))):
            self.agents = [{"pid": 111, "sessionId": SID}]
            code, out, err = self.run_main("demo")
            self.assertEqual((code, list(json.loads(out))), (3, ["launch"]))
            self.assertNotIn(str(self.project), err)

    def test_a_bad_session_id_or_two_transcripts_give_no_browser_link(self):
        self.agents = [{"pid": 111, "sessionId": "../" + SID}]
        self.assertIn("0 Claude Code sessions", self.run_main("demo")[2])
        self.agents = [{"pid": 111, "sessionId": SID}]
        second = self.project.parent / "-home-user-copy"
        second.mkdir()
        (second / (SID + ".jsonl")).write_text(self.bridge(SID, "cse_01EXAMPLEcopy") + "\n", encoding="utf-8")
        self.assertIn("2 transcripts", self.run_main("demo")[2])


class Output(unittest.TestCase):
    def test_a_program_that_is_absent_fails_or_hangs_gives_no_link(self):
        self.assertEqual(links.output(sys.executable, "-c", "print('ok')"), "ok\n")
        for argv in (("no-such-program-demo",), (sys.executable, "-c", "raise SystemExit(1)")):
            self.assertRaises(links.NoLink, links.output, *argv)
        with mock.patch.object(links.subprocess, "run", side_effect=links.subprocess.TimeoutExpired("demo", 20)) as run:
            self.assertRaises(links.NoLink, links.output, "demo")
        self.assertEqual(run.call_args[1]["timeout"], 20)


if __name__ == "__main__":
    unittest.main()
