---
type: plugin
proposed_by: pepsi133
created: 2026-11-27
---

# Decision board launcher: an independent security assessment by execution on macOS

## Problem

The helper behind `board-launcher://<action>/<name>` is a path from a web page to local commands.
A page that the operator did not write can ask the browser to open a key. The text of a card comes
from an agent, and that text can be hostile.

The guardrails and tests of the helper are not independent evidence. A reviewer who did not write
the code must attack the helper and show that only configured commands can run.

## Guardrails of the helper

Each point is in `helper/board_launcher.py`, and `tests/helper_test.py` covers it.

- Names only in the URL. The helper accepts one argument of at most 128 characters that matches
  `board-launcher://<action>/<name>` as a whole. A name matches `[a-z0-9][a-z0-9-]{0,63}`.
- An allowlist that the operator owns. The action and the name are keys for a lookup in the
  configuration file. A name that is not listed is refused. The helper checks each value of the
  file when it loads it.
- Argument lists, no shell line from input. The helper starts each program with a list of words.
  The terminal tab starts the helper again with the two names, and the helper then replaces itself
  with the configured command.
- Rate and popup limits. One launch each second for all names, the same name one time each
  5 seconds, and one message window each 30 seconds, with a file lock around the check. A request
  for a name that is not listed does not use a launch slot.
- File ownership checks. The helper refuses a configuration file that is a link, that belongs to a
  different user, or that other users can write. The same holds for its folder, and for the file
  that the install script saves beside the helper.
- Confirm. An entry that starts a command opens only after the operator clicks OK in a window,
  unless the entry has `"confirm": false`. A `tmux` entry and a plain `term` entry open with one
  click by default. One question shows at a time.
- The log keeps the length of a refused input, not its text.

## What the assessment must attack

- URL parsing: encoded characters, Unicode look-alikes, a newline at the end, case, length, empty
  parts, and the form in which each operating system and browser passes the URL.
- Each path from a name to a shell. Three places compose a command line: the registry command
  on Windows, `do shell script` in the macOS handler application, and the quoted command text that
  the helper gives to iTerm. The fixed `sh -c` script that keeps a failed tab open is a fourth place.
- The second argument on Windows. A caller other than the browser can add quotes to the URL. Check
  that `--run`, `--check` and `--report` give such a caller nothing.
- Trust in the configuration file and in `install.json`: symbolic links, a race between the check
  and the read, a parent folder higher in the path that other users can write, the environment
  variables that move the configuration and the state folder.
- The state folder: a link in place of the lock, the mark files or the log, and a state folder that
  cannot be written.
- Repeated and parallel calls from a hostile page: the launch limit, the message window limit, the
  confirm window, and a page that times its call to a real click of the operator.
- The confirm window: its text, its default button, its timeout, and a failure of the window
  program.
- The handler registration on each operating system: who can replace the registry key or the
  application, the ad hoc signature on macOS, and a second handler for the same scheme.
- The install and uninstall scripts: each path that they write, quoting of paths with special
  characters, and a second run over an existing installation.
- Entries whose command takes arguments: `term` with `argv`, `claude` with `args`, `ide_command`,
  `claude_command` and a `terminal` given as words. Check that no value can be read as an option
  where a path or a host is expected.
- The `ssh` action: the destination pattern and the port against option injection.
- Environment that the launched command inherits, and the login shell that starts it.

## Scope

- An assessment by execution on macOS: the handler application and its `do shell script` line, the
  quoted command text for iTerm, the ad hoc signature, a second handler for the same scheme, and
  the install and uninstall scripts.
- The confirm window: the OK path, and which window has the focus when it shows.
- Real `ssh`, `claude` and `ide` launches.
- A race between the check and the read of the configuration file, and the environment variables
  that move the configuration and the state folder.
- The Windows install and uninstall scripts by execution.
- A second user account on the same computer.
- The address that a different account sees for a shared artifact.

## Acceptance criteria

- [ ] A reviewer who did not write the helper does the assessment by execution on macOS.
- [ ] Each point of the attack list and of the scope has a result: holds, or a finding
      with a reproduction.
- [ ] Each finding has a fix and a test, or a limit in "Known limits" in the README of the launcher.
- [ ] The README of the launcher states each limit as a fact about the helper, with no account of
      the assessment.
