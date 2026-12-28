#!/usr/bin/env python3
"""Print the two links that open a running Claude Code session, as fields of a decision board card.

Usage: session_links.py <tmux session name>

The output is a JSON object. "links" holds the Remote Control page of the session on claude.ai, for
any browser and for a phone. "launch" holds the key of the board-launcher helper, which opens a local
terminal tab on the tmux session. Put both fields on the card as they are.

The script only reads: it asks tmux, ps and "claude agents --json", and it reads the transcript of the
session. It opens no connection, writes no file and types nothing. The address is private, so it goes on
a private board only, never into a tracked file.

Exit status: 0 both links, 3 only one of them (the reason is on stderr), 1 no link.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

# No dot and no colon: tmux reads them as the separators of a window and a pane.
SESSION_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
# The narrower pattern of a launch key.
KEY_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
UUID_RE = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")
# Claude Code records the id with the prefix cse_. The page address uses session_ and the same rest.
BRIDGE_RE = re.compile(r"(?:cse|session)_([A-Za-z0-9]{8,64})")
PAGE = "https://claude.ai/code/session_"


class NoLink(Exception):
    pass


def output(*argv, text=None):
    """The output of a program. The text, if there is one, goes to its standard input."""
    source = {"stdin": subprocess.DEVNULL} if text is None else {"input": text}
    try:
        done = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=20, encoding="utf-8", errors="replace", **source)
    except (OSError, subprocess.TimeoutExpired):
        raise NoLink("%s did not answer" % argv[0])
    if done.returncode != 0:
        raise NoLink("%s failed" % " ".join(argv[:2]))
    return done.stdout


def pane_pids(session):
    """The process ids of the panes of the tmux session with exactly this name."""
    pids = set()
    for line in output("tmux", "list-panes", "-a", "-F", "#{pane_pid} #{session_name}").splitlines():
        pid, _, name = line.partition(" ")
        if name == session and pid.isdigit():
            pids.add(int(pid))
    if not pids:
        raise NoLink("no tmux session has exactly this name")
    return pids


def parents():
    """The parent of each process. One option for each column: the ps of BSD reads all text after "=" as a header."""
    parent = {}
    for line in output("ps", "-axo", "pid=", "-o", "ppid=").splitlines():
        pid, ppid = line.split()
        parent[int(pid)] = int(ppid)
    return parent


def nearest(pid, parent, wanted):
    """The first of the wanted process ids on the way from this process up to the root, or None."""
    seen = set()
    while pid in parent and pid not in seen and pid not in wanted:
        seen.add(pid)
        pid = parent[pid]
    return pid if pid in wanted else None


def session_id(panes):
    """The id of the one Claude Code session that runs in these panes.

    The process decides, not the name: a Claude session can have another name than its tmux session.
    """
    parent = parents()
    found = set()
    for agent in json.loads(output("claude", "agents", "--json")):
        if nearest(agent.get("pid"), parent, panes) is not None and UUID_RE.fullmatch(str(agent.get("sessionId"))):
            found.add(agent["sessionId"])
    if len(found) != 1:
        raise NoLink("%d Claude Code sessions run in this tmux session, and the link needs one" % len(found))
    return found.pop()


def page_address(sid):
    """The Remote Control page: the newest id that Claude Code wrote into the transcript of the session."""
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    files = list((home / "projects").glob("*/%s.jsonl" % sid))
    if len(files) != 1:
        raise NoLink("%d transcripts found for the session" % len(files))
    newest = None
    with open(files[0], "rb") as transcript:
        for line in transcript:
            if b'"bridge-session"' not in line:
                continue
            try:
                record = json.loads(line)
            except ValueError:
                continue
            # The same words inside a message are text, so only the type of the record counts.
            if isinstance(record, dict) and record.get("type") == "bridge-session" and record.get("sessionId") == sid:
                newest = record.get("bridgeSessionId")
    match = BRIDGE_RE.fullmatch(newest) if isinstance(newest, str) else None
    if not match:
        raise NoLink("the session has no Remote Control id. Send /remote-control in it first")
    return PAGE + match.group(1)


def card_fields(session):
    """The card fields, and the reasons for a link that is missing."""
    if SESSION_RE.fullmatch(session) is None:
        raise NoLink("a session name uses letters, digits, '-' and '_' only, and starts with a letter or a digit")
    panes = pane_pids(session)
    fields, missing = {}, []
    try:
        fields["links"] = [{"label": "Open the session in the browser", "url": page_address(session_id(panes))}]
    except NoLink as why:
        missing.append("no browser link: %s" % why)
    except (ValueError, TypeError, AttributeError, RecursionError, OSError):
        # A fixed text: the text of the error can hold a private path. The terminal link stays valid.
        missing.append("no browser link: Claude Code or its transcript gave data that this script cannot read")
    if KEY_RE.fullmatch(session):
        fields["launch"] = [{"action": "tmux", "name": session, "label": "Open the session in a terminal tab"}]
    else:
        missing.append("no terminal link: a launch key takes lower-case letters, digits and '-' only")
    return fields, missing


def main(args):
    if len(args) != 1 or args[0].startswith("-"):
        print("usage: session_links.py <tmux session name>", file=sys.stderr)
        return 2
    try:
        fields, missing = card_fields(args[0])
    except NoLink as why:
        print("no link: %s" % why, file=sys.stderr)
        return 1
    for line in missing:
        print(line, file=sys.stderr)
    if fields:
        print(json.dumps(fields, indent=1))
    return 1 if not fields else 3 if missing else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
