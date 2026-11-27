#!/usr/bin/env python3
"""Board Launcher helper: the program behind the board-launcher:// URL scheme.

A URL carries two names, an action and a target: board-launcher://tmux/demo.
The helper looks both up in a configuration file that the operator owns and
refuses everything else. No part of the URL reaches a command line except the
two names, and each name matches [a-z0-9][a-z0-9-]{0,63}.

  board_launcher.py <url>                    called by the operating system
  board_launcher.py --run <action> <target>  called inside the new terminal tab
  board_launcher.py --check                  print what each entry runs, and what cannot open.
                                             Status 1 for a broken configuration or an unsafe file, else 0
  board_launcher.py --report                 print one line about this installation
  board_launcher.py --test-link              print one link for a name that the configuration has

Standard library only. Python 3.8 or later.

The install scripts start this file with python3 -I, the isolated mode. Python then loads no
module from the folder of the helper, from PYTHONPATH or from the user site folder.
"""
import fcntl
import grp
import json
import os
import pwd
import re
import shlex
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

TAB_ACTIONS = ("term", "tmux", "ssh", "claude")
ACTIONS = TAB_ACTIONS + ("ide",)
# A name starts with a letter or a digit, so that no program reads it as an option.
NAME = r"[a-z0-9][a-z0-9-]{0,63}"
URL_RE = re.compile(r"board-launcher://(%s)/(%s)/?" % ("|".join(ACTIONS), NAME))
NAME_RE = re.compile(NAME)
# No dot and no colon: tmux reads them as the separators of a window and a pane.
SESSION_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
DESTINATION_RE = re.compile(r"[A-Za-z0-9_.][A-Za-z0-9_.@-]{0,254}")
DISTRO_RE = re.compile(r"[A-Za-z0-9_.-]{1,64}")
# Words that cross wt.exe and wsl.exe, where quoting is not reliable.
PLAIN_RE = re.compile(r"[A-Za-z0-9_./:@+-]+")
MAX_URL = 128
# Seconds between two launches of any names, and between two launches of the same name.
# The second number is larger, so that a caller who repeats one name cannot hold the slot of all names.
MIN_INTERVAL = 1.0
NAME_INTERVAL = 5.0
NOTE_INTERVAL = 30.0
# The value of "note" in the reply of a dry run. A dry run takes no slot of the message windows and
# shows no window, so it cannot suppress the window of a real failure that comes after it.
DRY_NOTE = "dry-run"
ASK_SECONDS = 30
# A question that got Cancel or no answer stops the next question for that name for ASK_INTERVAL seconds.
# The ceiling counts each name by itself: after ASK_CEILING such questions for one name in ASK_WINDOW
# seconds, that name gets no question. Three permits a Cancel by mistake and two more tries.
# So a caller that repeats one listed name stops that name only, and not the name that the operator clicks.
# The wider ceiling counts all names together: after ASK_CEILING_ALL such questions in ASK_WINDOW
# seconds, no name gets a question. It limits a caller that rotates through the listed names.
# An OK answer takes no slot.
ASK_INTERVAL = 30.0
ASK_CEILING = 3
ASK_CEILING_ALL = 6
ASK_WINDOW = 300.0
# The kinds that start a command, a connection or a project. "term-argv" is a term entry that runs a command.
# --check names each such entry that has "confirm": false.
STARTS_COMMAND = ("term-argv", "ssh", "claude", "ide")
# The default of "confirm" for each kind of entry. This table is the one place to change it.
# A kind that starts a command asks first. A plain shell ("term") and a tmux attach open with one click:
# a tmux entry has a session name and a folder, and no key for a command.
# An explicit true or false in an entry wins over this table.
CONFIRM_DEFAULT = {"term": False, "term-argv": True, "tmux": False, "ssh": True, "claude": True, "ide": True}
LOG_LIMIT = 256 * 1024
# The maximum size of the configuration and of install.json. An entry takes about 100 bytes, so the
# limit holds more than a thousand entries, and a file of that size parses in a moment.
FILE_LIMIT = 256 * 1024
# The bytes at the end of the log that --report reads. A log line has a maximum of about 330 bytes.
LOG_TAIL = 4096
# The shells that can run the command of a tab, by full path. A file name alone does not count:
# a file named bash in a different folder is a different program.
SHELLS = tuple(folder + name for folder in ("/bin/", "/usr/bin/") for name in ("bash", "zsh", "sh", "dash", "ksh"))
LINE_LIMIT = 300
# The state files that the helper opens: these names, and each name with one of these starts.
STATE_NAMES = ("lock", "asking", "log", "note", "last")
STATE_STARTS = ("last.", "ask.", "declined.")

ITERM_SCRIPT = """on run argv
  tell application "iTerm"
    activate
    if (count of windows) = 0 then
      create window with default profile command (item 1 of argv)
    else
      tell current window to create tab with default profile command (item 1 of argv)
    end if
  end tell
end run"""

NOTE_SCRIPT = """on run argv
  display dialog (item 1 of argv) with title "Board Launcher" buttons {"OK"} default button 1 giving up after 15
end run"""
# The text comes from the environment, so that no quoting rule of PowerShell applies to it.
NOTE_POWERSHELL = "(New-Object -ComObject WScript.Shell).Popup($env:BOARD_LAUNCHER_NOTE, 15, 'Board Launcher', 48) | Out-Null"

ASK_SCRIPT = """on run argv
  set answer to display dialog (item 1 of argv) with title "Board Launcher" buttons {"Cancel", "OK"} default button "Cancel" cancel button "Cancel" giving up after %d
  return button returned of answer
end run""" % ASK_SECONDS
# The window has the buttons OK and Cancel (1), a question mark (32), and Cancel as the default button (256).
# No letter key answers it, and Enter and Space press Cancel. Popup returns 1 for OK only.
# PowerShell ends with ASK_OK for that answer. An error of PowerShell ends with 1, so 1 is not a yes.
ASK_OK = 73
ASK_POWERSHELL = ("if ((New-Object -ComObject WScript.Shell).Popup($env:BOARD_LAUNCHER_NOTE, %d, 'Board Launcher', 1 + 32 + 256)"
                  " -eq 1) { exit %d } else { exit 2 }") % (ASK_SECONDS, ASK_OK)

# Keeps the tab open when the command fails, so that the operator sees why.
TAB_SHELL = '"$@"; s=$?; if [ "$s" -ne 0 ]; then echo "board-launcher: the command ended with status $s"; read -r _; fi'


# The answer of read_safe for a path that has no file.
MISSING = "the file does not exist"
LARGE = "the file is larger than %d KB" % (FILE_LIMIT // 1024)
DEEP = "the file is nested too deep or needs too much memory"


class Refused(Exception):
    """The request is not in the configuration, or it is not well formed."""


class Failed(Exception):
    """The configuration or the machine stops a request that is allowed."""


class NoState(Failed):
    """The state folder or one of its files cannot be used. The log has the state "state-error" for it."""


def config_path():
    env = os.environ.get("BOARD_LAUNCHER_CONFIG")
    if env:
        return Path(env)
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "board-launcher" / "config.json"


def state_dir():
    base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(base) / "board-launcher"


def home_folder():
    """The home folder with each link resolved, or None when this user has none."""
    try:
        home = str(Path.home())
    except (RuntimeError, KeyError, OSError):
        return None
    return os.path.realpath(home) if os.path.isabs(home) else None


def private_group(gid):
    """True when the group is the primary group of this user and no other account is in it.

    The member list of the group can hold the name of this user only. No other row of the
    password database can have the group as its primary group, and that database must list this
    user. A lookup that fails, and each answer that is not clear, gives False.
    """
    try:
        me = pwd.getpwuid(os.getuid())
        if me.pw_gid != gid or any(name != me.pw_name for name in grp.getgrgid(gid).gr_mem):
            return False
        mine = [(row.pw_name, row.pw_uid) for row in pwd.getpwall() if row.pw_gid == gid]
        return mine == [(me.pw_name, me.pw_uid)]
    except Exception:
        return False


def folder_rule(info, own):
    """Why a folder above a file that names programs is not safe, or "" when it is. `info` is its fstat result.

    `own` is true for the folder that holds the file: it must belong to this user, and no other
    user can have write access to it. A folder above that one can belong to root, and it can be
    writable by other users when it is sticky, because then no other user can rename its entries.
    A folder above that one can also be writable by its group, when private_group is true for that group.
    """
    if info.st_uid != os.getuid() and (own or info.st_uid != 0):
        return "belongs to a different user"
    if own or not info.st_mode & stat.S_ISVTX:
        if info.st_mode & stat.S_IWOTH or (info.st_mode & stat.S_IWGRP and (own or not private_group(info.st_gid))):
            return "is writable by other users"
    return ""


def open_folder(path):
    """Opens the folder of a file that names programs and returns (descriptor, ""), or (None, why).

    The links in the folder path are resolved first. The walk then starts at the home folder, or
    at the root folder for a path that is not below the home folder. It opens each folder from the
    descriptor of the folder above it and never through a link, and it checks each one with
    folder_rule on that descriptor. So a folder that is renamed after its check changes nothing:
    the walk goes on from the folder that it checked.
    """
    real, home = os.path.realpath(str(path)), home_folder()
    top = home if home and (real == home or real.startswith(home.rstrip("/") + "/")) else "/"
    names = [name for name in real[len(top):].split("/") if name]
    # O_PATH needs no read access to a folder. A system without it opens the folder for reading.
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_PATH", 0)
    fd, where, tried = None, top, top
    try:
        for at, name in enumerate([top] + names):
            # The error of a folder that does not open names that folder.
            tried = os.path.join(where, name) if at else top
            below = os.open(name, flags, dir_fd=fd)
            if fd is not None:
                os.close(fd)
                where = os.path.join(where, name)
            fd = below
            why = folder_rule(os.fstat(fd), at == len(names))
            if why:
                os.close(fd)
                if at < len(names):
                    return None, "the folder %s %s%s" % (where, why, " (chmod go-w)" if "writable" in why else "")
                return None, ("the folder of the file is writable by other users (chmod 700)" if "writable" in why
                              else "the file or its folder belongs to a different user")
        return fd, ""
    except OSError as why:
        if fd is not None:
            os.close(fd)
        return None, MISSING if isinstance(why, FileNotFoundError) else "the folder %s is a link or cannot be opened" % tried


def read_safe(path):
    """Reads a file that names programs. Returns (bytes, ""), or (None, why) when it is not safe to read.

    One descriptor serves the check and the read, so the file that passed the check is the file
    that is read. The open never goes through a link and never waits for a FIFO. The file must be
    a regular file of this user with a maximum of FILE_LIMIT bytes, and no other user can have
    write access to it. open_folder gives the rules for the folders above it. `why` is MISSING
    when no file is at the path.
    """
    folder_, why = open_folder(Path(path).parent)
    if why:
        return None, why
    try:
        fd = os.open(Path(path).name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0), dir_fd=folder_)
    except FileNotFoundError:
        return None, MISSING
    except OSError:
        return None, "the file is a link or not a regular file"
    finally:
        os.close(folder_)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            return None, "the file is a link or not a regular file"
        if info.st_uid != os.getuid():
            return None, "the file or its folder belongs to a different user"
        if info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
            return None, "the file is writable by other users (chmod 600)"
        # The size of the descriptor refuses a large file before a read. The read stops one byte
        # after the limit, for a file that grows after that look.
        data = b""
        while info.st_size <= FILE_LIMIT and len(data) <= FILE_LIMIT:
            part = os.read(fd, FILE_LIMIT + 1 - len(data))
            if not part:
                return data, ""
            data += part
        return None, LARGE
    except OSError:
        return None, "the file cannot be read"
    finally:
        os.close(fd)


def saved_install():
    """The file that the install script saved beside the helper: (object, ""), or (None, why it is not used).

    No file there is ({}, "").
    """
    path = Path(__file__).with_name("install.json")
    if not os.path.lexists(str(path)):
        return {}, ""
    data, why = read_safe(path)
    if why:
        return None, "the file does not exist" if why is MISSING else why
    try:
        found = json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError, MemoryError):
        found = None
    return (found, "") if isinstance(found, dict) else (None, "the file is not a JSON object")


def installed():
    """Paths that the install script found on this machine and saved beside the helper."""
    return saved_install()[0] or {}


def windows_program(name, key):
    found = installed().get(key)
    if isinstance(found, str) and os.path.basename(found) == name and os.path.lexists(found):
        return found
    return shutil.which(name)


def is_wsl():
    return sys.platform == "linux" and "microsoft" in os.uname().release.lower()


def has_window():
    """True on a system where the helper can show a window: Windows with WSL, and macOS."""
    return is_wsl() or sys.platform == "darwin"


def need(condition, message):
    if not condition:
        raise Failed("configuration: " + message)


def text(value, where, pattern=None):
    need(isinstance(value, str) and value and "\x00" not in value and "\n" not in value, where + " must be text")
    if pattern is not None:
        need(pattern.fullmatch(value) is not None, where + " has characters that are not allowed")
    return value


def words(value, where):
    need(isinstance(value, list) and value and all(isinstance(w, str) and w for w in value), where + " must be a list of words")
    return list(value)


def ide_path(value, where):
    """A path for the IDE: absolute in the form of Linux, macOS or Windows, so it is never read as an option."""
    text(value, where)
    need(re.match(r"/|~(/|$)|[A-Za-z]:[\\/]|\\\\", value) is not None, where + " must be an absolute path")
    return os.path.expanduser(value) if value.startswith("~") else value


def folder(value, where):
    text(value, where)
    need(value.startswith("/") or value == "~" or value.startswith("~/"), where + " must be an absolute path, or start with ~")
    return os.path.expanduser(value)


def login_shell():
    """The operator's own shell, so that a command finds the same PATH as in their terminal.

    SHELL counts only when it is one of SHELLS. The shell of the user database comes next,
    with the same rule, and then a system shell.
    """
    try:
        saved = pwd.getpwuid(os.getuid()).pw_shell
    except KeyError:
        saved = ""
    for shell in (os.environ.get("SHELL"), saved):
        if shell in SHELLS:
            return shell
    return "/bin/bash" if os.path.exists("/bin/bash") else "/bin/sh"


def load_config():
    path = config_path()
    data, why = read_safe(path)
    if why is MISSING:
        raise Failed("no configuration file at %s" % path)
    need(not why, why)
    try:
        raw = json.loads(data.decode("utf-8"))
    except ValueError:
        raise Failed("configuration: the file is not valid JSON")
    except (RecursionError, MemoryError):
        raise Failed("configuration: " + DEEP)
    need(isinstance(raw, dict), "the top level must be an object")
    known = set(ACTIONS) | {"terminal", "wsl_distro", "wt_path", "ide_command", "claude_command"}
    extra = sorted(set(raw) - known)
    need(not extra, "unknown key %s" % extra[0] if extra else "")
    cfg = {a: {} for a in ACTIONS}
    for action in ACTIONS:
        table = raw.get(action, {})
        need(isinstance(table, dict), action + " must be an object")
        for name, entry in table.items():
            where = "%s.%s" % (action, name)
            need(NAME_RE.fullmatch(name) is not None, where + ": a name uses a-z, 0-9 and '-' only, and starts with a letter or a digit")
            need(isinstance(entry, dict), where + " must be an object")
            cfg[action][name] = check_entry(action, name, entry, where)
    terminal = raw.get("terminal", "windows-terminal" if is_wsl() else "iterm" if sys.platform == "darwin" else None)
    if isinstance(terminal, dict):
        need(set(terminal) == {"argv"}, "terminal as an object takes the one key argv")
        terminal = {"argv": words(terminal["argv"], "terminal.argv")}
    else:
        need(terminal in ("windows-terminal", "iterm", None), "terminal must be windows-terminal, iterm or {argv}")
    cfg["terminal"] = terminal
    cfg["wsl_distro"] = text(raw["wsl_distro"], "wsl_distro", DISTRO_RE) if "wsl_distro" in raw else None
    cfg["wt_path"] = text(raw["wt_path"], "wt_path") if "wt_path" in raw else None
    need(cfg["wt_path"] is None or os.path.basename(cfg["wt_path"]) == "wt.exe", "wt_path must be the path of wt.exe")
    cfg["ide_command"] = words(raw["ide_command"], "ide_command") if "ide_command" in raw else None
    cfg["claude_command"] = words(raw.get("claude_command", ["claude"]), "claude_command")
    return cfg


def kind(action, entry):
    """The key of an entry in CONFIRM_DEFAULT."""
    return "term-argv" if action == "term" and entry.get("argv") else action


def check_entry(action, name, entry, where):
    out = check_fields(action, name, {k: v for k, v in entry.items() if k != "confirm"}, where)
    need("confirm" not in entry or isinstance(entry["confirm"], bool), where + ".confirm must be true or false")
    out["confirm"] = entry["confirm"] if "confirm" in entry else CONFIRM_DEFAULT[kind(action, out)]
    return out


def check_fields(action, name, entry, where):
    def only(*keys):
        extra = sorted(set(entry) - set(keys))
        need(not extra, "%s: unknown key %s" % (where, extra[0] if extra else ""))

    if action == "term":
        only("cwd", "argv")
        out = {"cwd": folder(entry.get("cwd", "~"), where + ".cwd"), "argv": []}
        if "argv" in entry:
            out["argv"] = words(entry["argv"], where + ".argv")
        return out
    if action == "tmux":
        only("session", "cwd")
        out = {"session": text(entry.get("session", name), where + ".session", SESSION_RE)}
        if "cwd" in entry:
            out["cwd"] = folder(entry["cwd"], where + ".cwd")
        return out
    if action == "ssh":
        only("destination", "port")
        out = {"destination": text(entry.get("destination"), where + ".destination", DESTINATION_RE)}
        if "port" in entry:
            port = entry["port"]
            need(isinstance(port, int) and not isinstance(port, bool) and 0 < port < 65536, where + ".port must be a port number")
            out["port"] = port
        return out
    if action == "claude":
        only("cwd", "args")
        out = {"cwd": folder(entry.get("cwd"), where + ".cwd"), "args": []}
        if "args" in entry:
            out["args"] = words(entry["args"], where + ".args") if entry["args"] else []
        return out
    only("path")
    return {"path": ide_path(entry.get("path"), where + ".path")}


def lookup(cfg, action, target):
    if action not in ACTIONS or NAME_RE.fullmatch(target) is None:
        raise Refused("bad name")
    entry = cfg[action].get(target)
    if entry is None:
        raise Refused("target not listed")
    return entry


def tab_command(cfg, action, target):
    """The command that runs inside the tab, and its working directory."""
    entry = lookup(cfg, action, target)
    if action == "term":
        return entry["argv"], entry["cwd"]
    if action == "tmux":
        return ["tmux", "new-session", "-A", "-s", entry["session"]], entry.get("cwd")
    if action == "ssh":
        port = ["-p", str(entry["port"])] if "port" in entry else []
        return ["ssh"] + port + ["--", entry["destination"]], None
    if action == "claude":
        return cfg["claude_command"] + entry["args"], entry["cwd"]
    raise Refused("bad name")


def entry_folder(action, entry):
    """The folder that an entry needs on this machine, or None."""
    if action == "ide":
        # A path in the form of Windows is not checked from here.
        return entry["path"] if entry["path"].startswith("/") else None
    return entry.get("cwd")


def entry_program(cfg, action, entry):
    """The first word of the command that an entry starts, or None for a plain shell."""
    if action == "term":
        return entry["argv"][0] if entry["argv"] else None
    if action == "claude":
        return cfg["claude_command"][0]
    if action == "ide":
        return cfg["ide_command"][0] if cfg["ide_command"] else None
    return action


def problems(cfg):
    """Entries that cannot open on this machine: (kind, "action/name", detail), in the order of ACTIONS.

    kind is "folder" when the folder of the entry is missing, and "program" when its program
    is not on the PATH of this call. The check starts no program.
    """
    found = []
    for action in ACTIONS:
        for name in sorted(cfg[action]):
            entry = cfg[action][name]
            where = entry_folder(action, entry)
            if where and not os.path.isdir(where):
                found.append(("folder", "%s/%s" % (action, name), where))
            program = entry_program(cfg, action, entry)
            if program and not shutil.which(program):
                found.append(("program", "%s/%s" % (action, name), program))
    return found


def no_window(cfg):
    """The entries that cannot open because they ask first and this system can show no window."""
    if has_window():
        return []
    return ["%s/%s" % (action, name) for action in ACTIONS for name in sorted(cfg[action]) if cfg[action][name]["confirm"]]


def describe(cfg):
    """The lines of --check about the entries: what each one runs, where, and if a question comes first.

    The words are in the form of JSON, so that a space, a control character or a look-alike
    letter in a word cannot hide. The check starts no program.
    """
    lines, open_ = [], []
    for action in ACTIONS:
        for name in sorted(cfg[action]):
            entry, where = cfg[action][name], None
            if action == "ide":
                run = cfg["ide_command"] + [entry["path"]] if cfg["ide_command"] else None
            else:
                run, where = tab_command(cfg, action, name)
            shown = json.dumps(run) if run else "nothing, ide_command is missing" if action == "ide" else "your login shell"
            lines.append("%s/%s  runs: %s  folder: %s  confirm: %s" % (
                action, name, shown, plain(where) if where else "-", "yes" if entry["confirm"] else "no"))
            if not entry["confirm"] and kind(action, entry) in STARTS_COMMAND:
                open_.append("opens without a question: %s/%s" % (action, name))
    terminal = cfg["terminal"]
    lines = lines or ["The configuration has no entry."]
    lines.append("terminal: %s" % (terminal if isinstance(terminal, str) else json.dumps(terminal["argv"]) if terminal else "-"))
    if open_:
        open_.append('Each of these starts a command as soon as a link asks for it. '
                     'Remove "confirm": false from an entry to get a question first.')
    return lines + open_


def unsafe_files():
    """The files that the helper refuses to use, other than the configuration: (path, why).

    These are the file that the install script saved beside the helper, a state folder that is
    a link or belongs to a different user, and each state file with a link or a folder in its place.
    """
    found = []
    why = saved_install()[1]
    if why:
        found.append((Path(__file__).with_name("install.json"), why))
    try:
        info = os.lstat(str(state_dir()))
        if not stat.S_ISDIR(info.st_mode):
            found.append((state_dir(), "the state folder is a link or not a folder"))
        elif info.st_uid != os.getuid():
            found.append((state_dir(), "the state folder belongs to a different user"))
        names = [] if found and found[-1][0] == state_dir() else sorted(os.listdir(str(state_dir())))
    except OSError:
        names = []
    for name in names:
        if name in STATE_NAMES or name.startswith(STATE_STARTS):
            try:
                regular = stat.S_ISREG(os.lstat(str(state_dir() / name)).st_mode)
            except OSError:
                continue
            if not regular:
                found.append((state_dir() / name, "the file is a link or not a regular file"))
    return found


def check():
    """Prints the lines of --check and returns the exit status.

    1: the configuration cannot be read or is not valid, or a file is not safe to use.
    0: each other result. A missing folder, an absent program and an entry that cannot ask are notes.
    """
    status = 0
    try:
        cfg = load_config()
    except Failed as why:
        message = str(why)
        print("configuration error: %s" % plain(message[len("configuration: "):] if message.startswith("configuration: ") else message))
        print("No link opens until you correct %s" % plain(config_path()))
        cfg, status = None, 1
    if cfg is not None:
        print("\n".join(describe(cfg)))
        found = problems(cfg)
        for kind_, entry, detail in found:
            if kind_ == "folder":
                print("missing folder: %s needs %s" % (entry, plain(detail)))
            else:
                print("absent program: %s needs %s, which is not on PATH" % (entry, plain(detail)))
        silent = no_window(cfg)
        for entry in silent:
            print("no confirm window: %s asks first, and this system can show no window" % entry)
        if silent:
            print('These entries cannot open here. Put "confirm": false in an entry, or use Windows with WSL or macOS.')
        if found or silent:
            print("Edit these entries in %s" % config_path())
    for path, why in unsafe_files():
        print("unsafe file: %s: %s" % (plain(path), why))
        status = 1
    return status


def test_link(cfg):
    """A link for one name of the configuration, or "" when the configuration has no entry.

    The order is the order of ACTIONS, so a term entry comes first. An entry that can open
    on this machine comes before an entry that problems() names.
    """
    names = ["%s/%s" % (action, name) for action in ACTIONS for name in sorted(cfg[action])]
    blocked = {entry for _, entry, _ in problems(cfg)}
    able = [name for name in names if name not in blocked] or names
    return "board-launcher://" + able[0] if able else ""


def launch_command(cfg, action, target):
    """The command that the helper starts when the operating system passes a URL."""
    entry = lookup(cfg, action, target)
    if action == "ide":
        if not cfg["ide_command"]:
            raise Failed("configuration: ide_command is missing")
        return cfg["ide_command"] + [entry["path"]]
    # The tab starts this helper again with the two names. The real command
    # never crosses the terminal program's own command line.
    again = [sys.executable or "python3", "-I", os.path.abspath(__file__), "--run", action, target]
    terminal = cfg["terminal"]
    if terminal == "windows-terminal":
        wt = cfg["wt_path"] or windows_program("wt.exe", "wt_path")
        if not wt:
            unsafe = saved_install()[1]
            why = " The file install.json beside the helper was not read: %s." % unsafe if unsafe else ""
            raise Failed("Windows Terminal (wt.exe) was not found.%s Run the install script again, or set wt_path in the configuration" % why)
        distro = cfg["wsl_distro"] or os.environ.get("WSL_DISTRO_NAME", "")
        inner = ["wsl.exe"] + (["-d", distro] if distro else []) + ["-e"] + again
        for word in inner:
            if PLAIN_RE.fullmatch(word) is None:
                raise Failed("the helper path or the distribution name has characters that Windows Terminal can misread")
        return [wt, "-w", "0", "new-tab", "--title", target] + inner
    if terminal == "iterm":
        return ["osascript", "-e", ITERM_SCRIPT, " ".join(shlex.quote(w) for w in again)]
    if isinstance(terminal, dict):
        return terminal["argv"] + again
    raise Failed("configuration: terminal is missing")


def state_ready():
    """Makes the state folder ready and returns its path. A folder that cannot be used is the error NoState.

    A new folder gets mode 700. The folder must belong to this user and must not be a link.
    A folder of this user with a wider mode gets mode 700, and the log gets one line about it.
    The owner and the mode come from the descriptor of the folder, and the change of the mode
    goes to that descriptor.
    """
    path = state_dir()
    try:
        os.makedirs(str(path.parent), exist_ok=True)
        try:
            os.mkdir(str(path), 0o700)
        except FileExistsError:
            pass
        fd = os.open(str(path), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0))
    except OSError as why:
        if os.path.lexists(str(path)) and (os.path.islink(str(path)) or not os.path.isdir(str(path))):
            raise NoState("the state folder %s is a link or not a folder. Remove it" % path)
        raise NoState("the state folder %s cannot be written: %s" % (path, why.strerror or why))
    try:
        info = os.fstat(fd)
        if info.st_uid != os.getuid():
            raise NoState("the state folder %s belongs to a different user" % path)
        wide = stat.S_IMODE(info.st_mode) & ~0o700
        if wide:
            os.fchmod(fd, 0o700)
    except OSError as why:
        raise NoState("the state folder %s cannot be written: %s" % (path, why.strerror or why))
    finally:
        os.close(fd)
    if wide:
        write_log(path, "note the state folder %s had mode %o. It has mode 700 now" % (path, stat.S_IMODE(info.st_mode) & 0o777))
    return path


def open_state(path, flags=os.O_WRONLY, create=True):
    """Opens a state file and returns the descriptor. Never through a link, and never with a wait for a FIFO.

    A link in the place of a state file can point at a different file of this user.
    Without `create`, a file that is not there is the error FileNotFoundError.
    """
    fd = os.open(str(path), flags | (os.O_CREAT if create else 0) | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0), 0o600)
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise OSError("not a regular file")
    return fd


def no_state(path, why):
    """The error for a state file that did not open: a link in its place, or a folder that cannot be written."""
    if os.path.lexists(str(path)) and (os.path.islink(str(path)) or not os.path.isfile(str(path))):
        return NoState("the state file %s is a link or not a regular file. Remove it" % path)
    return NoState("the state folder %s cannot be written: %s" % (path.parent, why.strerror or why))


def take_slots(*slots):
    """True when each slot is free. This call then takes them all. A slot is (name, seconds).

    A slot is free when no call took it in its last `seconds`. When one slot is not free, the
    call takes none, so a refused request cannot use up a slot.
    A lock makes the check and the marks one step, so calls at the same moment get one slot.
    A mark with a time in the future counts as free: a clock that moved back must not stop every launch.
    A state folder or a state file that cannot be used is the error NoState, never the answer False.
    """
    folder_, marks = state_ready(), []
    try:
        lock = os.fdopen(open_state(folder_ / "lock"), "w")
    except OSError as why:
        raise no_state(folder_ / "lock", why)
    with lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX)
            now, free = time.time(), True
            for name, seconds in slots:
                old = os.path.lexists(str(folder_ / name))
                try:
                    marks.append(open_state(folder_ / name))
                except OSError as why:
                    raise no_state(folder_ / name, why)
                if old and 0 <= now - os.fstat(marks[-1]).st_mtime < seconds:
                    free = False
                elif not old:
                    # A mark that this call created has the time of this moment. It is free.
                    os.utime(marks[-1], (0, 0))
            for mark in marks if free else []:
                os.utime(mark, (now, now))
            return free
        except OSError as why:
            raise NoState("the state folder %s cannot be written: %s" % (folder_, why.strerror or why))
        finally:
            for mark in marks:
                os.close(mark)


def ask_marks(action, target):
    """The mark of the last declined question for one name, the marks of the ceiling for that name,
    and the marks of the ceiling for all names.

    A name has no dot, so the mark of a name and the mark of a different name never share a file name.
    """
    folder_ = state_dir()
    return (folder_ / ("ask.%s.%s" % (action, target)),
            [folder_ / ("declined.%s.%s.%d" % (action, target, i)) for i in range(ASK_CEILING)],
            [folder_ / ("declined.%d" % i) for i in range(ASK_CEILING_ALL)])


def mark_time(path, now):
    """The time of a mark. 0 when no mark is there, and for a time in the future. A link is an error."""
    try:
        info = os.lstat(str(path))
    except FileNotFoundError:
        return 0
    except OSError as why:
        raise no_state(path, why)
    if not stat.S_ISREG(info.st_mode):
        raise NoState("the state file %s is a link or not a regular file. Remove it" % path)
    return info.st_mtime if info.st_mtime <= now else 0


def question_free(action, target):
    """Raises Refused when a declined question stops a new question for this name now."""
    now = time.time()
    own, ceiling, total = ask_marks(action, target)
    # Each mark is read, so a mark that is a link is an error also when a mark before it is free.
    full = [all([now - mark_time(mark, now) < ASK_WINDOW for mark in marks]) for marks in (ceiling, total)]
    if now - mark_time(own, now) < ASK_INTERVAL:
        why = Refused("asked too soon")
        why.note = "%s/%s was not opened: its last question got Cancel or no answer. Wait %d seconds, then click again." % (
            action, target, ASK_INTERVAL)
    elif full[0]:
        why = Refused("this key was declined too often")
        why.note = "%s/%s was not opened: %d questions for this key got Cancel or no answer. Wait %d minutes, then click again." % (
            action, target, ASK_CEILING, ASK_WINDOW // 60)
    elif full[1]:
        why = Refused("too many questions were declined")
        why.note = "%s/%s was not opened: %d questions for all keys together got Cancel or no answer. Wait %d minutes, then click again." % (
            action, target, ASK_CEILING_ALL, ASK_WINDOW // 60)
    else:
        return
    why.entry = "%s/%s" % (action, target)
    raise why


def question_declined(action, target):
    """Records a question that got Cancel or no answer: the mark of the name, the oldest mark of the
    ceiling of the name, and the oldest mark of the ceiling of all names.

    The caller holds the lock of the question, so one call at a time writes these marks.
    """
    now = time.time()
    own, ceiling, total = ask_marks(action, target)
    oldest = lambda marks: min(marks, key=lambda mark: mark_time(mark, now))
    for path in (own, oldest(ceiling), oldest(total)):
        try:
            mark = open_state(path)
            try:
                os.utime(mark, (now, now))
            finally:
                os.close(mark)
        except OSError as why:
            raise no_state(path, why)


def dialog(message, ask):
    """Shows a message window, or asks a question with the buttons OK and Cancel. Returns True for OK.

    Returns None when no window can show. Each other result is False: Cancel, a closed window,
    the end of the wait, and an error of the program that shows the window.
    """
    env = dict(os.environ)
    if is_wsl():
        powershell = windows_program("powershell.exe", "powershell")
        if not powershell:
            return None
        argv = [powershell, "-NoProfile", "-NonInteractive", "-Command", ASK_POWERSHELL if ask else NOTE_POWERSHELL]
        # The text goes through the environment, so that no quoting rule of PowerShell applies to it.
        env["BOARD_LAUNCHER_NOTE"] = message
        env["WSLENV"] = ":".join(filter(None, [env.get("WSLENV"), "BOARD_LAUNCHER_NOTE"]))
    elif sys.platform == "darwin":
        argv = ["osascript", "-e", ASK_SCRIPT if ask else NOTE_SCRIPT, message]
    else:
        return None
    try:
        # The helper waits, because its end can take the window with it.
        done = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              env=env, timeout=ASK_SECONDS + 30, cwd="/mnt/c" if is_wsl() and os.path.isdir("/mnt/c") else None)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.returncode == ASK_OK if is_wsl() else done.stdout.strip() == b"OK"


def confirmed(action, target, slots=lambda: None):
    """Asks the operator before a launch of an entry whose confirm is on. One question at a time.

    An answer that is not OK takes the question slot of the name and one slot of each ceiling.
    `slots` takes the launch slots. It runs with the lock of the question held, so a request
    that finds a question open is refused before it takes a launch slot.
    """
    path = state_ready() / "asking"
    try:
        asking = os.fdopen(open_state(path), "w")
    except OSError as why:
        raise no_state(path, why)
    with asking:
        try:
            fcntl.flock(asking, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            # A different call holds the question.
            why = Refused("a question is open")
            why.note = "%s/%s was not opened: a question of the launcher is open. Answer it, then click again." % (action, target)
            why.entry = "%s/%s" % (action, target)
            raise why
        # A second look with the lock held: the question before this one can have ended a moment ago.
        question_free(action, target)
        slots()
        reply = dialog("A link asks to open %s/%s on this computer.\nOpen it?" % (action, target), True)
        if reply is False:
            question_declined(action, target)
    if reply is None:
        raise Failed("could not ask for confirmation")
    return reply


def plain(value, limit=LINE_LIMIT):
    """Text for the log and for a window: no control character and a maximum length."""
    return "".join(c if c.isprintable() else "?" for c in str(value))[:limit]


def log(line):
    """Writes one line to the log. A state folder or a log that cannot be used stops no request here."""
    try:
        write_log(state_ready(), line)
    except Failed:
        pass


def log_ready():
    """Raises NoState when the state folder cannot be used, or when the log is a link or not a regular file."""
    path = state_ready() / "log"
    try:
        os.close(open_state(path, os.O_WRONLY | os.O_APPEND))
    except OSError as why:
        raise no_state(path, why)


def state_files_ready(action, target, ask):
    """Raises NoState when a state file that a launch of this name opens is a link or not a regular file.

    A dry run calls it in place of the slots. It looks at each file and writes nothing.
    """
    names = ["lock", "last.%s.%s" % (action, target), "last"]
    if ask:
        own, ceiling, total = ask_marks(action, target)
        names = [own.name] + [mark.name for mark in ceiling + total] + ["asking"] + names
    for name in names:
        mark_time(state_dir() / name, 0)


def write_log(folder_, line):
    try:
        path = folder_ / "log"
        fd = open_state(path, os.O_WRONLY | os.O_APPEND)
        # The size comes from the descriptor of the regular file, so a link is never measured and never moved.
        if os.fstat(fd).st_size > LOG_LIMIT:
            os.close(fd)
            os.replace(str(path), str(path.with_name("log.1")))
            fd = open_state(path, os.O_WRONLY | os.O_APPEND)
        with os.fdopen(fd, "a", encoding="utf-8") as out:
            out.write("%s %s\n" % (time.strftime("%Y-%m-%dT%H:%M:%S%z"), plain(line)))
    except OSError:
        pass


def note_slot():
    """A failure shows a message window, because the page that holds the link gets no result.
    At most one window in NOTE_INTERVAL seconds, so that a page cannot fill the screen.
    No window shows when the state folder cannot hold the mark of that limit."""
    try:
        return "shown" if take_slots(("note", NOTE_INTERVAL)) else "limited"
    except Failed:
        return "limited"


def notify(message):
    if os.environ.get("BOARD_LAUNCHER_DRY_RUN") != "1":
        dialog(message, False)


def start(argv):
    if os.environ.get("BOARD_LAUNCHER_DRY_RUN") == "1":
        return
    try:
        child = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        raise Failed("could not start %s" % os.path.basename(argv[0]))
    try:
        # A terminal program hands the tab to its running window and ends at once.
        if child.wait(timeout=3) != 0:
            raise Failed("%s ended with status %d" % (os.path.basename(argv[0]), child.returncode))
    except subprocess.TimeoutExpired:
        pass


def from_url(args):
    if len(args) != 1 or len(args[0]) > MAX_URL:
        raise Refused("bad url")
    match = URL_RE.fullmatch(args[0])
    if match is None:
        raise Refused("bad url")
    action, target = match.group(1), match.group(2)
    dry = os.environ.get("BOARD_LAUNCHER_DRY_RUN") == "1"
    # A window shows the two names only after the lookup found them in the configuration.
    # Before that point the caller chose them, so the window has a fixed text.
    try:
        cfg = load_config()
    except Failed as why:
        why.note = "A link asked for a key, but the configuration has an error.\n%s" % plain(why)
        raise
    try:
        argv = launch_command(cfg, action, target)
    except Refused as why:
        why.note = "A link asked for a key that is not in your configuration."
        why.entry = "%s/%s" % (action, target)
        raise
    except Failed as why:
        why.note = "Could not open %s/%s.\n%s" % (action, target, plain(why))
        raise
    # Only a request for a listed name takes a launch slot. A request for other names cannot use one up.
    # Each listed name has its own slot, and one more slot limits all names together.
    ask = lookup(cfg, action, target)["confirm"]
    # An entry that cannot ask takes no slot, and a dry run reports the same error.
    if ask and not has_window():
        raise Failed('no confirm window is possible on this system. Put "confirm": false in the entry '
                     '%s/%s, or use Windows with WSL or macOS' % (action, target))
    try:
        # A launch that the log cannot record does not start, and a dry run reports the same error.
        log_ready()
        if dry:
            state_files_ready(action, target, ask)
    except NoState as why:
        why.note = "Could not open %s/%s.\n%s" % (action, target, plain(why))
        raise
    if dry:
        # A dry run starts nothing. It takes no slot, writes no mark, asks no question and is never too fast.
        # It reports each error of the configuration and of the state files that a launch finds before it asks or starts.
        return action, target, argv, ask
    def slots():
        if not take_slots(("last.%s.%s" % (action, target), NAME_INTERVAL), ("last", MIN_INTERVAL)):
            why = Refused("too fast")
            why.note = "%s/%s was not opened: it came too soon after a launch. Wait %d seconds, then click again." % (action, target, NAME_INTERVAL)
            why.entry = "%s/%s" % (action, target)
            raise why

    try:
        if ask:
            # A name whose question is stopped, and a request that finds a question open, take no
            # launch slot, so they cannot hold the slot of all names.
            question_free(action, target)
            declined = not confirmed(action, target, slots)
        else:
            slots()
            declined = False
    except NoState as why:
        why.note = "Could not open %s/%s.\n%s" % (action, target, plain(why))
        raise
    if declined:
        why = Refused("not confirmed")
        why.entry = "%s/%s" % (action, target)
        raise why
    try:
        start(argv)
    except Failed as why:
        why.note = "Could not open %s/%s.\n%s" % (action, target, plain(why))
        raise
    return action, target, argv, ask


def run_in_tab(args):
    if len(args) != 2:
        raise Refused("bad name")
    argv, cwd = tab_command(load_config(), args[0], args[1])
    # No command: the tab is a plain login shell in the folder.
    argv = [login_shell(), "-lc", TAB_SHELL, "sh"] + argv if argv else [login_shell(), "-l"]
    dry = os.environ.get("BOARD_LAUNCHER_DRY_RUN") == "1"
    if cwd:
        try:
            # A dry run looks at the folder and stays where it is.
            if dry and not os.path.isdir(cwd):
                raise NotADirectoryError(cwd)
            if not dry:
                os.chdir(cwd)
        except OSError:
            raise Failed("the folder %s does not exist. Edit the entry %s/%s in %s" % (cwd, args[0], args[1], config_path()))
    if dry:
        return argv, cwd
    os.execvp(argv[0], argv)


def last_line():
    """The last line of the log for --report. The read takes the last LOG_TAIL bytes of a regular file only."""
    try:
        fd = open_state(state_dir() / "log", os.O_RDONLY, create=False)
    except FileNotFoundError:
        return "no launch yet"
    except OSError:
        return "the log is a link or not a regular file"
    try:
        os.lseek(fd, max(0, os.fstat(fd).st_size - LOG_TAIL), os.SEEK_SET)
        lines = os.read(fd, LOG_TAIL).decode("utf-8", "replace").strip().splitlines()
    except OSError:
        lines = []
    finally:
        os.close(fd)
    # The log is a file on disk, so the line goes through the same filter as each other output.
    return plain(lines[-1], 200) if lines else "no launch yet"


def report():
    """One line that says what this installation can do. It is a diagnostic for the operator."""
    try:
        cfg = load_config()
        config = "ok(%s)" % ",".join("%s=%d" % (a, len(cfg[a])) for a in ACTIONS)
        terminal = cfg["terminal"] if isinstance(cfg["terminal"], str) else "custom" if cfg["terminal"] else "none"
    except Failed as why:
        config, terminal = "bad(%s)" % plain(why, 160), "?"
        folders = programs = "?"
    else:
        found = problems(cfg)
        missing = [entry for kind, entry, _ in found if kind == "folder"]
        absent = [entry for kind, entry, _ in found if kind == "program"]
        folders = "missing(%s)" % ",".join(missing) if missing else "ok"
        programs = "absent(%s)" % ",".join(absent) if absent else "ok"
    if is_wsl():
        system = "wsl"
        program = "wt=%s" % ("found" if windows_program("wt.exe", "wt_path") else "missing")
    elif sys.platform == "darwin":
        system = "macos-" + os.uname().release
        apps = ("/Applications/iTerm.app", str(Path.home() / "Applications" / "iTerm.app"))
        program = "iterm=%s handler=%s" % (
            "found" if any(os.path.isdir(a) for a in apps) else "missing",
            "found" if os.path.isdir(str(Path.home() / "Applications" / "Board Launcher.app")) else "missing")
    else:
        system, program = sys.platform, "-"
    return "board-launcher report: os=%s python=%d.%d %s tmux=%s terminal=%s config=%s folders=%s programs=%s last=[%s]" % (
        system, sys.version_info[0], sys.version_info[1], program,
        "found" if shutil.which("tmux") else "absent", terminal, config, folders, programs, last_line())


def answer(state, message, **more):
    reply = dict(state=state, text=message, **more)
    print(json.dumps(reply))
    return {"ok": 0, "error": 1, "refused": 2}[state]


def main(args):
    dry = os.environ.get("BOARD_LAUNCHER_DRY_RUN") == "1"
    try:
        if args[:1] == ["--check"]:
            return check()
        if args[:1] == ["--report"]:
            print(report())
            return 0
        if args == ["--test-link"]:
            link = test_link(load_config())
            if link:
                print(link)
            return 0
        if args[:1] == ["--run"]:
            argv, cwd = run_in_tab(args[1:])
            return answer("ok", "dry run", argv=argv, cwd=cwd)
        action, target, argv, ask = from_url(args)
        # The log names a dry run, so that it does not read as a launch.
        log("%s %s/%s" % ("dry-run" if dry else "ok", action, target))
        return answer("ok", "started", **({"argv": argv, "confirm": ask} if dry else {}))
    except Refused as why:
        # The input is not trusted. The log keeps the two names only when they passed the name rule,
        # and the length of every other input, never its text.
        entry = getattr(why, "entry", None)
        log("refused (%s) %s" % (why, entry) if entry else
            "refused (%s) %d argument(s), %d character(s)" % (why, len(args), sum(len(a) for a in args)))
        note = (DRY_NOTE if dry else note_slot()) if getattr(why, "note", None) else None
        window = "%s\nLog: %s" % (why.note, state_dir() / "log") if note else None
        code = answer("refused", str(why), **({"note": note, "window": window} if dry and note else {}))
        if note == "shown":
            notify(window)
        return code
    except Failed as why:
        log("%s %s" % ("state-error" if isinstance(why, NoState) else "error", why))
        if getattr(why, "note", None):
            note = DRY_NOTE if dry else note_slot()
            window = "%s\nLog: %s" % (why.note, state_dir() / "log")
            answer("error", str(why), **({"note": note, "window": window} if dry else {}))
            if note == "shown":
                notify(window)
            return 1
        if args[:1] == ["--run"]:
            sys.stderr.write("board-launcher: %s\n" % plain(why))
            if sys.stdin.isatty():
                sys.stdin.readline()
        return answer("error", str(why))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
