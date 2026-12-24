#!/usr/bin/env python3
"""bobby-statusline — one status line row for caveman, ste, limit-guard, and the session.

One file, python3 standard library only. Claude Code runs this on every assistant
message, so the whole render must finish in about 50 milliseconds. A second
interpreter start costs more than the render itself, which is why this script
forks nothing: it reads its inputs, imports limit-guard in process, and prints.

Entry points, selected by argv[1]:

  (no args)    Render. Reads the statusline JSON on stdin, prints one row
               (two when the two-row layout is configured).
  install      Prints the settings.json snippet with this file's path filled in.
               Touches no file.
  demo [name]  Renders a fixture at several widths in a throwaway config
               directory, so the row can be looked at before anything is
               installed. Writes nothing outside that directory.
  --selftest   Renders the built-in fixtures and reports p95 render time.
  catch-up     Adds the sessions that no render saw to the spend record, from
               the transcripts under the projects directory. Reads no network.

Design invariants:
  * NEVER raise. A traceback on stdout becomes the status line. Every fallible
    step is wrapped; a broken segment is omitted, and a broken render prints an
    empty line and exits 0.
  * Never echo raw bytes from a file. Flag files and JSON strings are stripped
    of control characters and length-capped before they reach the terminal.
  * Refuse symlinks on every path read. A local attacker who can plant a symlink
    must not be able to have the status line render ~/.ssh/id_rsa every keystroke.
  * limit-guard owns its own cache, state, and pause logic. This script calls it,
    it does not reimplement it.
  * The usage ledger and the spend record are the only things this script
    writes. The ledger runs only when the cost segment shows an estimate, and
    it stops reading at LEDGER_BUDGET_MS. The spend record is one small file
    per session, written by that session only. Every failure in either is
    swallowed.
  * No network. This script imports no module that can open a connection, and
    a render starts no process. The opt-in OAuth usage figures come from a
    cache that a separate command writes. The render only reads that cache.
"""

from __future__ import annotations

import binascii
import glob
import io
import json
import os
import re
import stat
import sys
import time

VERSION = "0.5.0"

# --------------------------------------------------------------------------
# Paths
# --------------------------------------------------------------------------


def config_home() -> str:
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(
        os.path.expanduser("~"), ".claude"
    )


CONFIG_FILE = "bobby-statusline.json"
CAVEMAN_FLAG = ".caveman-active"
STE_FLAG = ".ste-active"


# --------------------------------------------------------------------------
# Safe IO
# --------------------------------------------------------------------------


CONFIG_MAX = 1 << 20  # characters of the configuration file that are read


def read_text(path: str, limit: int = 65536) -> str | None:
    """Read a regular file, refusing symlinks and pipes. None on absence or any error.

    A byte order mark at the start is not part of the text.
    """
    try:
        if os.path.islink(path):
            return None
        fd = open_regular(path)
    except OSError:
        return None
    try:
        with os.fdopen(fd, "r", encoding="utf-8-sig", errors="replace") as fh:
            return fh.read(limit)
    except OSError:
        return None


def read_json(path: str, limit: int = 65536) -> dict | None:
    raw = read_text(path, limit)
    if not raw:
        return None
    try:
        val = json.loads(raw)
    except (ValueError, TypeError, RecursionError):  # RecursionError: brackets thousands deep
        return None
    return val if isinstance(val, dict) else None


# C0, DEL, C1, the direction marks, overrides and isolates, the two line
# separators, and the surrogates. A surrogate alone is no character: an output
# stream cannot encode it, and the row would be lost. C1 matters because 0x9b is a second CSI introducer in some
# terminals, a direction mark can visually reorder a row so that a low
# percentage reads as a high one, and a line separator can break the row.
CONTROL = re.compile(
    r"[\x00-\x1f\x7f\u0080-\u009f\u061c\u200e\u200f\u2028\u2029\u202a-\u202e\u2066-\u2069\ud800-\udfff]"
)


def clean(text, cap: int = 64) -> str:
    """Strip control characters and cap the length. Everything printed passes here."""
    if not isinstance(text, str):
        text = "" if text is None else str(text)
    return CONTROL.sub("", text)[:cap]


# --------------------------------------------------------------------------
# Configuration: defaults < JSON file < environment
# --------------------------------------------------------------------------

PRIORITY = [
    "paused",
    "vim",
    "flags",
    "ctx",
    "five_hour",
    "seven_day",
    "spend",
    "cost",
    "budget",
    "credits",
    "cache",
    "model",
    "effort",
    "mode",
    "agent",
    "pr",
    "worktree",
    "today",
    "month",
    "week",
    "lines",
]

DEFAULTS = {
    "layout": "one-row",  # one-row | two-row
    "billing": "auto",  # auto | plan | cost | both
    "cost_source": "auto",  # auto | payload | estimate
    "glyphs": "ascii",  # ascii | unicode
    "color": True,
    "separator": " | ",
    "segments": {key: True for key in PRIORITY},
    "priority": list(PRIORITY),
    "prices": {},
    "budget": None,  # USD for one budget period, or None
    "reset_day": 1,  # day of the month, in UTC, on which the budget period starts
    "oauth_usage": False,  # show the cached OAuth usage figures. Opt-in
}
DEFAULTS["segments"]["worktree"] = False

ENUMS = {
    "layout": ("one-row", "two-row"),
    "billing": ("auto", "plan", "cost", "both"),
    "glyphs": ("ascii", "unicode"),
    "cost_source": ("auto", "payload", "estimate"),
}

# The two-row layout splits by meaning, not by width: a segment never jumps rows
# because a number grew.
IDENTITY_ROW = ("paused", "vim", "flags", "model", "effort", "mode", "agent", "pr", "worktree")


def load_config() -> dict:
    cfg = json.loads(json.dumps(DEFAULTS))  # deep copy, stdlib only

    stored = read_json(os.path.join(config_home(), CONFIG_FILE), CONFIG_MAX) or {}
    for key in ("layout", "billing", "cost_source", "glyphs", "separator"):
        if isinstance(stored.get(key), str):
            cfg[key] = stored[key]
    if isinstance(stored.get("color"), bool):
        cfg["color"] = stored["color"]
    if isinstance(stored.get("segments"), dict):
        # Sparse: the file lists only what differs from the default.
        for key, val in stored["segments"].items():
            if key in cfg["segments"] and isinstance(val, bool):
                cfg["segments"][key] = val
    if isinstance(stored.get("priority"), list):
        cfg["priority"] = _merge_priority(stored["priority"])
    if isinstance(stored.get("prices"), dict):
        cfg["prices"] = _user_prices(stored["prices"])
    # Opt-in by the file only, and only by the value true: a typo, a string or
    # an environment variable does not turn on a feature that sends a token.
    cfg["oauth_usage"] = stored.get("oauth_usage") is True
    budget = stored.get("budget")
    if isinstance(budget, dict):
        cfg["budget"] = _budget_amount(budget.get("amount"))
        cfg["reset_day"] = _reset_day(budget.get("reset_day"))
    elif budget is not None:
        cfg["budget"] = _budget_amount(budget)

    env = os.environ
    for key in ("layout", "billing", "cost_source", "glyphs", "separator"):
        val = env.get("BOBBY_STATUSLINE_" + key.upper())
        if val:
            cfg[key] = val
    if env.get("BOBBY_STATUSLINE_COLOR"):
        cfg["color"] = env["BOBBY_STATUSLINE_COLOR"] not in ("0", "false", "no")
    if env.get("NO_COLOR"):
        cfg["color"] = False
    # Delta list, not a full set: "+worktree,-agent" turns two segments around
    # and leaves the rest of the configuration alone.
    for item in (env.get("BOBBY_STATUSLINE_SEGMENTS") or "").split(","):
        item = item.strip()
        if len(item) > 1 and item[0] in "+-" and item[1:] in cfg["segments"]:
            cfg["segments"][item[1:]] = item[0] == "+"
    if env.get("BOBBY_STATUSLINE_BUDGET"):
        cfg["budget"] = _budget_amount(env["BOBBY_STATUSLINE_BUDGET"])
    if env.get("BOBBY_STATUSLINE_BUDGET_RESET_DAY"):
        cfg["reset_day"] = _reset_day(env["BOBBY_STATUSLINE_BUDGET_RESET_DAY"])
    if env.get("BOBBY_STATUSLINE_PRIORITY"):
        cfg["priority"] = _merge_priority(
            [p.strip() for p in env["BOBBY_STATUSLINE_PRIORITY"].split(",")]
        )

    # An unknown enum value is a typo, not an instruction. Fall back rather than
    # render something the user did not ask for.
    for key, allowed in ENUMS.items():
        if cfg[key] not in allowed:
            cfg[key] = DEFAULTS[key]
    cfg["separator"] = clean(cfg["separator"], 8) or DEFAULTS["separator"]
    return cfg


def _user_prices(raw: dict) -> dict:
    """The valid rows of the `prices` key. A malformed row is ignored."""
    out = {}
    for key, val in raw.items():
        if not isinstance(key, str) or not key.strip() or len(out) >= 256:
            continue
        row = price_row(val)
        if row is not None:
            out[key.strip().lower()[:128]] = row
    return out


BUDGET_MAX = 10**7  # USD. More is a typo.


def _budget_amount(val):
    """A budget in USD as a float, or None for no budget.

    A number, or a string of one, from the file or the environment. Zero, a
    negative number and anything that is no number mean no budget.
    """
    num = _real(val)
    return num if num is not None and 0 < num <= BUDGET_MAX else None


def _reset_day(val) -> int:
    """The day of the month on which a budget period starts, 1 to 31. 1 when invalid."""
    num = _real(val)
    return int(num) if num is not None and num == int(num) and 1 <= num <= 31 else 1


def _merge_priority(order) -> list:
    """Honor the user's order, then append anything they did not mention.

    A segment missing from a hand-written list must not silently vanish, so it
    lands at the end, which is where the least protected segments live anyway.
    """
    seen = [k for k in order if isinstance(k, str) and k in PRIORITY]
    return seen + [k for k in PRIORITY if k not in seen]


# --------------------------------------------------------------------------
# limit-guard bridge
# --------------------------------------------------------------------------


def limit_guard_gate_path() -> str | None:
    """Locate limit-guard's gate script. Explicit path, sibling, then the cache."""
    explicit = os.environ.get("BOBBY_STATUSLINE_LIMIT_GUARD")
    if explicit:
        return explicit if os.path.isfile(explicit) else None

    here = os.path.dirname(os.path.abspath(__file__))
    sibling = os.path.join(
        os.path.dirname(os.path.dirname(here)), "limit-guard", "hooks", "limit-guard-gate.py"
    )
    if os.path.isfile(sibling):
        return sibling

    # One bounded glob. The plugin cache nests by marketplace and version, and
    # neither is knowable from here.
    pattern = os.path.join(
        config_home(), "plugins", "cache", "*", "limit-guard", "*", "hooks", "limit-guard-gate.py"
    )
    found = glob.glob(pattern)
    if not found:
        return None
    # Highest version, not the lexically last path: plain string order puts
    # "0.9.0" after "0.10.0", which would pin an old copy forever.
    return max(found, key=_version_key)


def _version_key(path: str):
    """Sort key from the version directory in a plugin-cache path."""
    parts = path.split(os.sep)
    version = parts[-3] if len(parts) >= 3 else ""
    numbers = []
    for chunk in re.split(r"[._-]", version):
        numbers.append(int(chunk) if chunk.isdigit() else 0)
    return (numbers, path)


def limit_guard_module():
    """Import limit-guard's gate in this process. None when it is not installed.

    In process, not as a subprocess: a second python3 start measures about 18ms
    on its own, which is more than this whole render is allowed to cost.
    """
    path = limit_guard_gate_path()
    if not path or os.path.islink(path):
        return None
    try:
        import importlib.util

        spec = importlib.util.spec_from_file_location("_lg_gate", path)
        if spec is None or spec.loader is None:
            return None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception:
        return None


def limit_guard_capture(mod, stdin_text: str) -> None:
    """Have limit-guard write its own cache and advance its own pause state.

    `capture` is the badge-free entry point. Older copies of limit-guard only
    have `run_capture`, which also prints a badge, so that output is swallowed
    rather than allowed to land in the middle of our line.
    """
    if mod is None:
        return
    try:
        if hasattr(mod, "capture"):
            mod.capture(stdin_text)
        elif hasattr(mod, "run_capture"):
            import contextlib

            with contextlib.redirect_stdout(io.StringIO()):
                mod.run_capture(stdin_text)
    except Exception:
        pass


def limit_guard_state(mod) -> dict:
    """Read the pause state. Fail open: any doubt means 'not paused'."""
    try:
        if mod is not None and hasattr(mod, "load_state"):
            state = mod.load_state()
            if isinstance(state, dict):
                return state
    except Exception:
        pass
    # limit-guard's own base_dir() honors LIMIT_GUARD_HOME, so a fallback that
    # ignored it would read the wrong file and always report "not paused".
    base = os.environ.get("LIMIT_GUARD_HOME") or os.path.join(config_home(), "limit-guard")
    stored = read_json(os.path.join(base, "state.json")) or {}
    return {
        "paused": bool(stored.get("paused")),
        "manual": bool(stored.get("manual")),
        "until": _num(stored.get("until"), 0.0),
    }


def _num(val, fallback=0.0) -> float:
    try:
        num = float(val)
    except (TypeError, ValueError, OverflowError):  # OverflowError: a 400-digit integer
        return fallback
    # NaN and infinity are not numbers a row can show.
    return num if num - num == 0 else fallback


def _real(val):
    """A number of the payload as a float, or None when it is not a finite number."""
    if isinstance(val, bool) or not isinstance(val, (int, float, str)):
        return None
    try:
        num = float(val)
    except (ValueError, OverflowError):
        return None
    return num if num - num == 0 else None


def _token_count(val) -> float:
    """A token count of the payload, or 0 for a value that is none. A boolean is none."""
    return 0.0 if isinstance(val, bool) else _num(val, 0)


def _clock(ts: float, now: float) -> str:
    """fmt_short, or '' for a time that is no date a row can show.

    That is a time the platform cannot convert, and one more than 400 days
    away: a weekday and an hour say nothing about the year 30 billion.
    """
    if abs(ts - now) > 400 * 86400:
        return ""
    try:
        return fmt_short(ts, now)
    except (ValueError, OverflowError, OSError):
        return ""


def _obj(data: dict, key: str) -> dict:
    """A field of the payload that should be an object. Anything else is absent."""
    val = data.get(key)
    return val if isinstance(val, dict) else {}


def _cost(val):
    """The payload cost as a float, or None when it is not a finite number.

    A numeric string counts: the payload is JSON from another program.
    """
    return _real(val)


# --------------------------------------------------------------------------
# Badges
# --------------------------------------------------------------------------

CAVEMAN_MODES = {
    "off", "lite", "full", "ultra", "wenyan-lite", "wenyan", "wenyan-full",
    "wenyan-ultra", "commit", "review", "compress",
}


def caveman_badge() -> str | None:
    """Same hardening as caveman's own script: 64 bytes, whitelist, silent-empty."""
    raw = read_text(os.path.join(config_home(), CAVEMAN_FLAG), limit=64)
    if raw is None:
        return None
    mode = re.sub(r"[^a-z0-9-]", "", raw.strip().lower())
    if mode not in CAVEMAN_MODES:
        return None
    if mode in ("", "full"):
        return "[CAVEMAN]"
    return "[CAVEMAN:%s]" % mode.upper()


def ste_badge() -> str | None:
    """Reads the flag file ste writes. The JSON state file is ste's own business."""
    raw = read_text(os.path.join(config_home(), STE_FLAG), limit=64)
    if raw is None:
        return None
    val = re.sub(r"[^a-z0-9-]", "", raw.strip().lower())
    return "[STE]" if val in ("", "on", "1", "true", "ste") else None


# --------------------------------------------------------------------------
# Formatting
# --------------------------------------------------------------------------

GLYPHS = {
    "ascii": {"reset": ">", "dot": "+", "branch": "git:"},
    "unicode": {"reset": "↻", "dot": "·", "branch": "⎇ "},
}


def fmt_short(ts: float, now: float) -> str:
    """'03:20' when the reset is today, 'Wed 11:00' when it is not.

    A bare '11:00' on a window that resets in three days reads as this morning.
    """
    lt, ln = time.localtime(ts), time.localtime(now)
    if (lt.tm_year, lt.tm_yday) == (ln.tm_year, ln.tm_yday):
        return time.strftime("%H:%M", lt)
    return time.strftime("%a %H:%M", lt)


def fmt_tokens(n: float) -> str:
    n = int(n)
    if n >= 1_000_000:
        text = "%.1fM" % (n / 1_000_000)
        return text.replace(".0M", "M")
    if n >= 1000:
        return "%dk" % (n // 1000)
    return str(n)


# 256-color codes, mid-palette so they read on a light and a dark background.
# Red belongs to exactly one condition: a usage window at 95% or above.
C_OK, C_WARN, C_HOT, C_RED = 108, 179, 173, 160
C_COST, C_AGENT, C_GREY, C_DIM = 109, 110, 245, 244
C_CAVEMAN, C_STE = 173, 109
C_ADD, C_DEL = 108, 174
VIM_COLORS = {"INSERT": 114, "NORMAL": 111, "VISUAL": 176, "VISUAL LINE": 176}
PR_COLORS = {"approved": C_OK, "pending": C_DIM, "changes_requested": C_HOT, "draft": C_DIM}


def usage_color(pct: float) -> int:
    if pct >= 95:
        return C_RED
    if pct >= 90:
        return C_HOT
    if pct >= 70:
        return C_WARN
    return C_OK


def paint(text: str, code: int | None, enabled: bool) -> str:
    if not enabled or code is None:
        return text
    return "\033[38;5;%dm%s\033[0m" % (code, text)


# --------------------------------------------------------------------------
# Prompt cache
# --------------------------------------------------------------------------

# Claude Code sends two TTL values, "5m" and "1h". The pattern accepts any
# "<n>s|m|h" so a third value renders instead of vanishing.
TTL_RE = re.compile(r"^([0-9]{1,4})([smh])$")
TTL_UNIT = {"s": 1, "m": 60, "h": 3600}

# The warm segment turns amber when less than this share of the TTL is left:
# 1 minute of a 5m TTL, 12 minutes of a 1h TTL.
CACHE_WARN_SHARE = 0.2

# Short labels for prompt_cache.last_miss_cause.causes. An unknown cause name
# renders as itself, cleaned, rather than disappearing.
MISS_LABELS = {
    "system_prompt_changed": "system",
    "tools_changed": "tools",
    "defer_loading_changed": "tools",
    "model_changed": "model",
    "fast_mode_changed": "fast",
    "cache_scope_or_ttl_changed": "ttl",
    "betas_changed": "betas",
    "effort_changed": "effort",
    "thinking_mode_changed": "think",
    "thinking_display_changed": "think",
    "auto_mode_changed": "auto",
    "overage_changed": "overage",
    "extra_body_changed": "body",
    "messages_rewritten": "history",
    "ttl_expired_5m": "idle",
    "ttl_expired_1h": "idle",
    "likely_server_side": "server",
    "unknown": "?",
}


def ttl_seconds(ttl: str) -> int | None:
    m = TTL_RE.match(ttl)
    return int(m.group(1)) * TTL_UNIT[m.group(2)] if m else None


def miss_text(cache: dict) -> str:
    """'2 miss: tools' from the miss count and the last miss cause."""
    misses = int(_num(cache.get("misses"), 0))
    if misses <= 0:
        return ""
    cause = cache.get("last_miss_cause")
    names = cause.get("causes") if isinstance(cause, dict) else None
    labels = []
    for name in names if isinstance(names, list) else []:
        if not isinstance(name, str):
            continue
        label = MISS_LABELS.get(name) or re.sub(r"[^a-z0-9_]", "", clean(name, 24).lower())
        if label and label not in labels:
            labels.append(label)
    return "%d miss: %s" % (misses, "/".join(labels[:2])) if labels else "%d miss" % misses


def cache_segment(cache: dict, now: float, g: dict) -> tuple:
    """Text and color for the prompt cache, from Claude Code's prompt_cache object.

    Warm:  'cache 1h warm >17:47 91% 2 miss: tools'   the clock time is the expiry.
    Cold:  'cache 1h cold since 17:47 ~40k'           ~40k is what the next turn re-caches.
    A clock time, not a countdown: Claude Code redraws the row at expires_at, but not
    between, so a countdown would be stale and a clock time is not.
    """
    if "warm" not in cache:
        return "cache ?", C_GREY
    if cache.get("caching_observed") is False:
        # The API reported no cache reads or writes at all.
        return "cache off", C_GREY

    ttl = re.sub(r"[^0-9smh]", "", clean(cache.get("ttl") or "", 8))
    span = ttl_seconds(ttl)
    expires = _num(cache.get("expires_at"))
    # warm is computed when the payload is built. A payload that reaches the
    # renderer after expires_at describes a cache that is already cold.
    warm = bool(cache.get("warm")) and not (expires and now >= expires)

    words = ["cache"]
    if span:
        words.append(ttl)
    if warm:
        words.append("warm")
        if expires:
            words.append("%s%s" % (g["reset"], fmt_short(expires, now)))
    else:
        words.append("cold")
        if expires:
            words.append("since %s" % fmt_short(expires, now))
        recache = cache.get("recache_tokens_if_cold")
        # null means the next turn re-caches a compacted prompt of unknown size.
        if isinstance(recache, (int, float)) and recache > 0:
            words.append("~%s" % fmt_tokens(recache))

    # The first request only writes, so its hit ratio is always 0. Showing it
    # would read as a broken cache.
    ratio = cache.get("hit_ratio")
    requests = cache.get("requests")
    if isinstance(ratio, (int, float)) and not (isinstance(requests, (int, float)) and requests < 2):
        words.append("%d%%" % round(_num(ratio) * 100))

    misses = miss_text(cache)
    if misses:
        words.append(misses)

    if not warm:
        # Amber, never red. A cold cache costs money on the next request; it is
        # not the emergency that a full usage window is.
        return " ".join(words), C_WARN
    if span and expires and expires - now < span * CACHE_WARN_SHARE:
        return " ".join(words), C_WARN
    return " ".join(words), C_OK


# --------------------------------------------------------------------------
# Usage ledger: token totals from the session transcripts
# --------------------------------------------------------------------------

# On some accounts the payload carries no cost at all. The transcripts carry
# the usage of every API response, the subagents included. Reading them whole
# on every render costs far more than the render is allowed, so the ledger
# keeps a byte offset and the running totals for each transcript in a sidecar
# file and reads only what was appended.

# Time for looking at and reading transcripts in one render. The interpreter
# start and the rest of the render leave about this much of the 50 ms.
LEDGER_BUDGET_MS = 5.0
LEDGER_SCHEMA = 3
LEDGER_IDS = 16  # message ids remembered per transcript
LEDGER_IDLE_S = 600  # a transcript this quiet keeps only its newest id
LEDGER_ID_FILES = 32  # transcripts looked at on every render, newest first
LEDGER_PRUNE_S = 30 * 86400
LEDGER_MAX_FILES = 2000
LEDGER_MAX_DIRS = 512
LEDGER_MAX_DEPTH = 3  # subagents/workflows/<id>/agent-*.jsonl
LEDGER_SETTLE_NS = 2 * 10**9  # a directory changed this recently is listed again
LEDGER_CHUNK = 1 << 20
LEDGER_MAX_LINE = 4 << 20  # a longer line is skipped, never held in memory
LEDGER_HEAD = 256  # bytes of a transcript that identify it
LEDGER_MAX_SIDECAR = 8 << 20
LEDGER_MAX_MODELS = 32  # model ids of one transcript
LEDGER_SUM_MODELS = 4 * LEDGER_MAX_MODELS  # model ids of all subagent transcripts together
REQUEST_MAX = 10**9  # tokens in one field of one request. More is not a request.
TOKEN_MAX = 10**15  # one stored number
TOKENS_SANE = 10**12  # a session total above this is not shown
USD_SANE = 100000.0

SESSION_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
SIDECAR_RE = re.compile(r"(?:[A-Za-z0-9_-]{1,64}\.json|\.[A-Za-z0-9_-]{1,64}\.[0-9]+\.tmp)")
# The cheap test for a line that can be an API response. Claude Code writes
# no space around the colon; another writer may.
ASSISTANT_RE = re.compile(rb'"type"\s*:\s*"assistant"')

# A usage tuple: input, output, cache read, cache write 5m, cache write 1h,
# web search requests.
ZERO = (0, 0, 0, 0, 0, 0)

# Totals are kept apart by how a request is priced: normal, fast, above the
# long-prompt threshold of its model, and both.
BUCKETS = ("n", "f", "a", "af")


def open_regular(path: str) -> int:
    """A read-only descriptor of a regular file. OSError for anything else.

    O_NOFOLLOW refuses a symlink. O_NONBLOCK keeps a named pipe from blocking
    the open, and the fstat then refuses it.
    """
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(path, flags)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError("not a regular file: %s" % path)
    except BaseException:
        os.close(fd)
        raise
    return fd


def _tok(val) -> int:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return 0
    return int(val) if 0 <= val < TOKEN_MAX else 0


def usage_tuple(usage: dict) -> list:
    created = _tok(usage.get("cache_creation_input_tokens"))
    detail = usage.get("cache_creation")
    five, hour = created, 0
    if isinstance(detail, dict):
        five = _tok(detail.get("ephemeral_5m_input_tokens"))
        hour = _tok(detail.get("ephemeral_1h_input_tokens"))
        # The top-level number is the authority. A split that does not add up
        # to it, in either direction, counts at the 5m rate, the lower one.
        if five + hour != created:
            five, hour = created, 0
    tools = usage.get("server_tool_use")
    searches = _tok(tools.get("web_search_requests")) if isinstance(tools, dict) else 0
    return [
        _tok(usage.get("input_tokens")),
        _tok(usage.get("output_tokens")),
        _tok(usage.get("cache_read_input_tokens")),
        five,
        hour,
        searches,
    ]


def _absurd(usage: dict) -> bool:
    """True when a field of a request holds a number that no request has.

    The raw values are looked at, before usage_tuple() turns what it cannot
    hold into 0: a field of 1e30, or infinity, is not a request of 0 tokens.
    """
    detail, tools = usage.get("cache_creation"), usage.get("server_tool_use")
    vals = [usage.get(key) for key in (
        "input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")]
    if isinstance(detail, dict):
        vals += [detail.get("ephemeral_5m_input_tokens"), detail.get("ephemeral_1h_input_tokens")]
    if isinstance(tools, dict):
        vals.append(tools.get("web_search_requests"))
    # `not val <= limit` is also True for NaN.
    return any(
        isinstance(val, (int, float)) and not isinstance(val, bool) and not val <= REQUEST_MAX
        for val in vals
    )


def _new_entry() -> dict:
    return {"off": 0, "skip": False, "ino": 0, "mt": 0, "hn": 0, "hc": 0, "t": {}, "ids": {}}


def _checked_int(val, top: int = TOKEN_MAX) -> int:
    if type(val) is not int or not 0 <= val <= top:  # bool is not int here
        raise ValueError("number")
    return val


def _checked_tuple(raw) -> list:
    if type(raw) is not list or len(raw) != 6:
        raise ValueError("tuple")
    for n in raw:
        if type(n) is not int or not 0 <= n <= TOKEN_MAX:
            raise ValueError("number")
    return raw


def _checked_totals(totals, top: int = LEDGER_MAX_MODELS + 1) -> dict:
    if type(totals) is not dict or len(totals) > top:
        raise ValueError("totals")
    for buckets in totals.values():
        if type(buckets) is not dict:
            raise ValueError("buckets")
        for name, tup in buckets.items():
            if name not in BUCKETS:
                raise ValueError("bucket")
            _checked_tuple(tup)
    return totals


def _checked_entry(raw) -> dict:
    """A sidecar entry, or ValueError. A sidecar is trusted only as far as its shape."""
    if type(raw) is not dict or len(raw) != 8:
        raise ValueError("entry")
    ids = raw.get("ids")
    if type(ids) is not dict or len(ids) > LEDGER_IDS:
        raise ValueError("entry")
    if type(raw.get("skip")) is not bool:
        raise ValueError("skip")
    _checked_int(raw.get("off"))
    _checked_int(raw.get("ino"), 2**64)
    _checked_int(raw.get("mt"), 2**63)
    _checked_int(raw.get("hn"), LEDGER_HEAD)
    _checked_int(raw.get("hc"), 2**32)
    _checked_totals(raw.get("t"))
    for tup in ids.values():
        _checked_tuple(tup)
    return raw


def _where(entry) -> tuple:
    """(offset, inode, mtime) of an entry: all that an unchanged transcript needs.

    A session can have a thousand subagent transcripts, and nearly all of them
    are finished. Their entries get this check when they are looked at, and
    the full one only when they are read.
    """
    if type(entry) is not dict:
        raise ValueError("entry")
    off, ino, mt = entry.get("off"), entry.get("ino"), entry.get("mt")
    if type(off) is not int or type(ino) is not int or type(mt) is not int or off < 0:
        raise ValueError("entry")
    return off, ino, mt


def _key_path(session: str, key: str) -> str:
    """The transcript a sidecar key names. ValueError for a key that is no such name.

    A key comes from a file that anyone with access to the configuration
    directory can write, so it must not be able to name a file elsewhere.
    """
    parts = key.split("/")
    if not 1 <= len(parts) <= LEDGER_MAX_DEPTH or any(p in ("", ".", "..") for p in parts):
        raise ValueError("key")
    if "\x00" in key or not (parts[-1].startswith("agent-") and parts[-1].endswith(".jsonl")):
        raise ValueError("key")
    return os.path.join(session, "subagents", *parts)


def ledger_count(entry: dict, line: bytes, threshold) -> None:
    """Add one transcript line to an entry, if it is an API response.

    One response is written as several lines, one per content block, with the
    same message id and the same usage, so an id counts once. A later line of a
    known id adds only what grew. A `user` line can quote the usage of a finished
    subagent; the subagent's own transcript already has it, so only a line whose
    top-level type is `assistant` counts. `threshold` maps a model id to its
    long-prompt threshold, or to None.
    """
    if b'"usage"' not in line:
        return
    if b'"type":"assistant"' not in line and not ASSISTANT_RE.search(line):
        return
    try:
        obj = json.loads(line)
    except (ValueError, RecursionError):
        return
    if not isinstance(obj, dict) or obj.get("type") != "assistant":
        return
    msg = obj.get("message")
    usage = msg.get("usage") if isinstance(msg, dict) else None
    if not isinstance(usage, dict):
        return
    if obj.get("isVirtual") is True or msg.get("model") == "<synthetic>":
        # Code Mode writes a line like this for each tool called inside a
        # script. It is no API request, whatever usage it carries.
        return

    if _absurd(usage):
        # No request has a billion tokens. One broken line must not turn the
        # total of the whole session into "$?", so it is left out, id and all.
        return
    tup = usage_tuple(usage)
    ids = entry["ids"]
    mid = msg.get("id")
    mid = clean(mid, 128) if isinstance(mid, str) and mid else None
    if mid is not None and mid in ids:
        seen = ids.pop(mid)
        delta = [max(0, new - old) for new, old in zip(tup, seen)]
        ids[mid] = [max(new, old) for new, old in zip(tup, seen)]  # newest last
    else:
        delta = tup
        if mid is not None:
            ids[mid] = tup
            while len(ids) > LEDGER_IDS:
                del ids[next(iter(ids))]
    if not any(delta):
        return

    model = msg.get("model")
    model = clean(model, 512) if isinstance(model, str) and model else "?"
    if len(model) > 96:
        # A long id is a provider form, such as an inference profile ARN. Its
        # model is found first; the cut comes after.
        name, fast = model_name(model)
        model = (name + (FAST_TAIL if fast else ""))[:96]
    totals = entry["t"]
    if model not in totals and len(totals) >= LEDGER_MAX_MODELS:
        model = "?"
    # A request is priced on its own: its whole prompt decides its rate.
    limit = threshold(model)
    above = limit is not None and tup[0] + tup[2] + tup[3] + tup[4] > limit
    name = ("a" if above else "") + ("f" if usage.get("speed") == "fast" else "") or "n"
    bucket = totals.setdefault(model, {}).setdefault(name, list(ZERO))
    for i, n in enumerate(delta):
        bucket[i] = min(TOKEN_MAX, bucket[i] + n)


def ledger_scan(path: str, entry: dict, deadline: float, threshold) -> bool:
    """Read what was appended to one transcript. False when the time ran out.

    The offset moves only past complete lines, so a line that Claude Code is
    still writing is read by a later render. The clock is looked at only after
    the offset moved, so every call makes progress, and it is looked at after
    every buffer of up to LEDGER_CHUNK bytes. A line longer than
    LEDGER_MAX_LINE is not held: the `skip` flag and the offset record how far
    into it the scan is, and a later render goes on from there.
    """
    with os.fdopen(open_regular(path), "rb") as fh:
        info = os.fstat(fh.fileno())
        head = fh.read(LEDGER_HEAD)
        if (
            info.st_size < entry["off"]
            or (entry["ino"] and entry["ino"] != info.st_ino)
            or (entry["hn"] and binascii.crc32(head[: entry["hn"]]) != entry["hc"])
        ):
            # Truncated, replaced, or other content under the same name. The
            # totals belong to bytes that are gone.
            entry.clear()
            entry.update(_new_entry())
        entry["ino"], entry["mt"] = info.st_ino, info.st_mtime_ns
        entry["hn"], entry["hc"] = len(head), binascii.crc32(head)
        fh.seek(entry["off"])
        held, size = [], 0
        while True:
            chunk = fh.read(LEDGER_CHUNK)
            if not chunk:
                return True
            if entry["skip"]:
                cut = chunk.find(b"\n")
                if cut < 0:
                    entry["off"] += len(chunk)
                    if time.perf_counter() >= deadline:
                        return False
                    continue
                entry["off"] += cut + 1
                entry["skip"] = False
                chunk = chunk[cut + 1:]
            end = chunk.rfind(b"\n")
            if end < 0:
                held.append(chunk)
                size += len(chunk)
                if size > LEDGER_MAX_LINE:
                    entry["off"] += size
                    entry["skip"] = True
                    held, size = [], 0
                    if time.perf_counter() >= deadline:
                        return False
                continue
            held.append(chunk[:end])
            buf = b"".join(held)
            held, size = [chunk[end + 1:]], len(chunk) - end - 1
            used, whole = 0, len(buf) + 1
            for line in buf.split(b"\n"):
                ledger_count(entry, line, threshold)
                used += len(line) + 1
                if used < whole and time.perf_counter() >= deadline:
                    entry["off"] += used
                    return False
            entry["off"] += whole
            # One long line is one buffer, so the look at the clock between
            # lines never comes for a run of them.
            if time.perf_counter() >= deadline:
                return entry["off"] >= info.st_size  # True: that was the last of it


def _holds_transcript(path: str) -> bool:
    """True when a directory has an agent-*.jsonl file in it."""
    with os.scandir(path) as it:
        return any(
            item.name.startswith("agent-") and item.name.endswith(".jsonl")
            and item.is_file(follow_symlinks=False)
            for item in it
        )


def ledger_files(transcript: str, wall_ns: int, known=()) -> tuple:
    """(keys, cut, dirs): the subagent transcripts of a session.

    `keys` are paths below the `subagents` directory, sorted. `cut` is True
    when transcripts are left out: more than LEDGER_MAX_FILES files, more
    than LEDGER_MAX_DIRS directories, a transcript in a directory below
    LEDGER_MAX_DEPTH, or a directory that cannot be listed. With more files
    than the limit, the ones in `known` stay: a transcript that was counted is
    not put out by a new one, so the number does not go down.
    `dirs` maps each directory that was listed to its modification time, which
    changes when a file is added to it or removed from it, so the next render
    can tell that the list still holds. A symlink is never followed:
    `follow_symlinks=False` makes one neither a directory nor a file here.
    """
    session = transcript[: -len(".jsonl")]
    stack, found, dirs, cut = [(os.path.join(session, "subagents"), "", 1)], [], {}, False
    if os.path.islink(session):
        return [], False, {"": 0}
    while stack:
        if len(dirs) >= LEDGER_MAX_DIRS:
            cut = True
            break
        path, rel, depth = stack.pop()
        try:
            info = os.lstat(path)
            if not stat.S_ISDIR(info.st_mode):  # a symlink is not one to lstat
                dirs[rel] = 0
                continue
            # A change in the same clock tick as this listing would be missed,
            # so a directory that changed just now is listed again next time.
            changed = info.st_mtime_ns
            dirs[rel] = changed if wall_ns - changed > LEDGER_SETTLE_NS else 0
            with os.scandir(path) as it:
                for item in it:
                    name = item.name
                    if item.is_dir(follow_symlinks=False):
                        if depth < LEDGER_MAX_DEPTH:
                            stack.append((item.path, rel + name + "/", depth + 1))
                            continue
                        # Too deep to be read. It is watched all the same, so
                        # that a transcript which appears there brings the mark.
                        if len(dirs) >= LEDGER_MAX_DIRS:
                            cut = True
                            continue
                        deep = item.stat(follow_symlinks=False).st_mtime_ns
                        dirs[rel + name + "/"] = deep if wall_ns - deep > LEDGER_SETTLE_NS else 0
                        if _holds_transcript(item.path):
                            cut = True
                    elif (
                        name.startswith("agent-")
                        and name.endswith(".jsonl")
                        and item.is_file(follow_symlinks=False)
                    ):
                        found.append(rel + name)
        except FileNotFoundError:
            dirs[rel] = 0  # no subagents yet, or gone since it was seen
        except OSError:
            # It is there and cannot be listed. What it holds is not counted.
            dirs[rel] = 0
            cut = True
    found.sort()
    if len(found) > LEDGER_MAX_FILES:
        old = [key for key in found if key in known]
        new = [key for key in found if key not in known]
        found = sorted(old[:LEDGER_MAX_FILES] + new[: max(0, LEDGER_MAX_FILES - len(old))])
        cut = True
    return found, cut, dirs


def ledger_listed(transcript: str, dirs) -> bool:
    """True when no directory changed since the subagent transcripts were listed."""
    if type(dirs) is not dict or not dirs or len(dirs) > LEDGER_MAX_DIRS:
        return False
    session = transcript[: -len(".jsonl")]
    if os.path.islink(session):
        return False
    for rel, changed in dirs.items():
        if type(changed) is not int or changed <= 0 or type(rel) is not str:
            return False
        parts = [p for p in rel.split("/") if p]
        if len(parts) > LEDGER_MAX_DEPTH or any(p in (".", "..") for p in parts):
            return False
        try:
            info = os.lstat(os.path.join(session, "subagents", *parts))
        except OSError:
            return False
        if not stat.S_ISDIR(info.st_mode) or info.st_mtime_ns != changed:
            return False
    return True


def ledger_dir() -> str:
    return os.path.join(config_home(), "bobby-statusline", "usage")


def ledger_dir_ok() -> bool:
    """False when the ledger directory or its parent is something else than a directory."""
    for folder in (os.path.dirname(ledger_dir()), ledger_dir()):
        try:
            if not stat.S_ISDIR(os.lstat(folder).st_mode):  # a symlink is not one to lstat
                return False
        except FileNotFoundError:
            return True  # nothing below it exists either
        except OSError:
            return False
    return True


def _key_list(raw, top: int) -> list:
    if type(raw) is not list or len(raw) > top or not all(type(key) is str for key in raw):
        raise ValueError("keys")
    return raw


def ledger_load(path: str, transcript: str, tiers: list) -> dict | None:
    """The sidecar of a session. None means start from zero.

    The entries of the subagent transcripts are not checked here: see _where().
    """
    try:
        with os.fdopen(open_regular(path), "rb") as fh:
            raw = json.loads(fh.read(LEDGER_MAX_SIDECAR))
        if not isinstance(raw, dict) or raw.get("v") != LEDGER_SCHEMA:
            return None
        # A sidecar is for one transcript. The session id alone is not enough:
        # the same id with another path is another file.
        if raw.get("path") != transcript or type(raw.get("sub")) is not dict:
            return None
        # The thresholds decided which bucket a request went to.
        if raw.get("tiers") != tiers or type(raw.get("cut")) is not bool:
            return None
        if len(raw["sub"]) > LEDGER_MAX_FILES:
            return None
        _key_list(raw.get("live"), 2 * LEDGER_ID_FILES)
        _key_list(raw.get("todo"), LEDGER_MAX_FILES + 1)
        _checked_entry(raw.get("main"))
        _checked_totals(raw.get("sum"), LEDGER_SUM_MODELS)
        return {key: raw.get(key) for key in ("cut", "dirs", "todo", "live", "main", "sub", "sum")}
    except (OSError, ValueError, RecursionError):
        return None


def ledger_save(session_id: str, transcript: str, tiers: list, state: dict) -> None:
    """Write the sidecar: temp file in the same directory, then rename."""
    for folder in (os.path.dirname(ledger_dir()), ledger_dir()):
        try:
            os.mkdir(folder, 0o700)
            os.chmod(folder, 0o700)
        except FileExistsError:
            pass
        if not stat.S_ISDIR(os.lstat(folder).st_mode):
            raise OSError("not a directory: %s" % folder)
    dest = os.path.join(ledger_dir(), session_id + ".json")
    fresh = not os.path.lexists(dest)
    if not fresh and not stat.S_ISREG(os.lstat(dest).st_mode):
        raise OSError("not a regular file: %s" % dest)

    body = dict(state, v=LEDGER_SCHEMA, path=transcript, tiers=tiers)
    body = json.dumps(body, separators=(",", ":")).encode("utf-8")
    tmp = os.path.join(ledger_dir(), ".%s.%d.tmp" % (session_id, os.getpid()))
    try:
        os.unlink(tmp)
    except OSError:
        pass
    # O_EXCL and O_NOFOLLOW: a name that appears between the unlink and this
    # open, a symlink included, makes the open fail. It is never written through.
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(tmp, flags, 0o600)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(body)
        os.replace(tmp, dest)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    if fresh:
        ledger_prune(time.time())


def ledger_prune(wall: float) -> None:
    """Delete sidecars of sessions that ended long ago. Runs once per new session."""
    try:
        with os.scandir(ledger_dir()) as it:
            for item in it:
                try:
                    if not SIDECAR_RE.fullmatch(item.name) or item.is_symlink():
                        continue
                    info = item.stat(follow_symlinks=False)
                    if stat.S_ISREG(info.st_mode) and wall - info.st_mtime > LEDGER_PRUNE_S:
                        os.unlink(item.path)
                except OSError:
                    continue
    except OSError:
        pass


def _merge_totals(into: dict, totals: dict, sign: int = 1, cap: int = 0) -> None:
    """Add `totals` to `into`, or take them away with sign -1.

    With `cap`, `into` never holds more model ids than that: the ones past it
    go to "?", which has no price and brings the mark. What is taken away and
    has no entry of its own went there too.
    """
    for model, buckets in totals.items():
        if model not in into:
            if sign < 0 or (cap and model != "?" and len(into) >= cap - 1):
                model = "?"
            if sign < 0 and model not in into:
                continue
        for name, tup in buckets.items():
            bucket = into.setdefault(model, {}).setdefault(name, list(ZERO))
            for i, n in enumerate(tup):
                bucket[i] = max(0, min(TOKEN_MAX, bucket[i] + sign * n))
        if sign < 0 and not any(any(tup) for tup in into[model].values()):
            del into[model]  # an empty entry would still take a place


def ledger_totals(data: dict, table: dict | None = None) -> dict | None:
    """Token totals of the session: {'main', 'sub', 'partial', 'read'}, or None.

    `main` and `sub` map a model id to its buckets, {'n': tuple, 'f': tuple, ...}.
    `table` is the price table, which holds the long-prompt thresholds. None
    means there is no number to show: no transcript, no usable session id, a
    failure, or a scan that is not complete and cannot keep its progress. This
    function never raises.
    """
    if table is None:
        table = price_table()
    try:
        return _ledger_totals(data, table, False)
    except Exception:
        pass
    try:
        # A sidecar that passed the load and is broken further in. Without it.
        return _ledger_totals(data, table, True)
    except Exception:
        return None


def _walk_start(count: int) -> int:
    """Where the look at the transcripts that are not in work starts in this render."""
    # Not from the clock: a coarse clock gives the same start to every render,
    # and a part of the list would then never get its turn.
    return int.from_bytes(os.urandom(4), "big") % count


def _ledger_totals(data: dict, table: dict, fresh: bool) -> dict | None:
    session_id = data.get("session_id")
    transcript = data.get("transcript_path")
    if not isinstance(session_id, str) or not SESSION_ID_RE.fullmatch(session_id):
        return None
    if not isinstance(transcript, str) or not transcript.endswith(".jsonl"):
        return None
    # Relative to what? The status line does not know the directory that
    # Claude Code meant, so a relative path names no transcript.
    if not os.path.isabs(transcript) or "\x00" in transcript:
        return None
    try:
        if not stat.S_ISREG(os.lstat(transcript).st_mode):
            return None
    except OSError:
        return None
    if not ledger_dir_ok():
        return None

    session = transcript[: -len(".jsonl")]
    tiers = price_tiers(table)
    sidecar = os.path.join(ledger_dir(), session_id + ".json")
    state = None if fresh else ledger_load(sidecar, transcript, tiers)
    dirty = False
    if state is None:
        state = {"cut": False, "dirs": None, "todo": [""], "live": [],
                 "main": _new_entry(), "sub": {}, "sum": {}}
    sub, todo = state["sub"], state["todo"]

    def entry_of(key):
        return sub.get(key) if key else state["main"]

    def path_of(key):
        return _key_path(session, key) if key else transcript

    # 1. Which transcripts exist. A directory's modification time changes when
    # a file is added or removed, so the list is made again only then.
    if not ledger_listed(transcript, state["dirs"]):
        found, cut, dirs = ledger_files(transcript, time.time_ns(), sub)
        names = set(found)
        # A list that is the same as before changes nothing, so it writes
        # nothing: a session with no subagents is listed on every render.
        if (cut, dirs) != (state["cut"], state["dirs"]) or names != set(sub):
            dirty = True
        state["cut"], state["dirs"] = cut, dirs
        for key in [key for key in sub if key not in names]:
            # Gone, or beyond a limit now. Its tokens leave the sum with it, so
            # that the sidecar never holds more entries than it may load.
            gone = sub.pop(key)
            _merge_totals(
                state["sum"], _checked_totals(gone.get("t") if type(gone) is dict else None), -1, LEDGER_SUM_MODELS
            )
        for key in found:
            if key not in sub:
                sub[key] = _new_entry()
                todo.append(key)
        todo[:] = [key for key in dict.fromkeys(todo) if key == "" or key in sub]
        state["live"] = [key for key in state["live"] if key in sub]
    waiting = set(todo)

    # 2. Which of them changed. The main transcript and the ones written last
    # are looked at on every render. That is one lstat each.
    mtimes = {}

    def changed(key) -> bool:
        entry = entry_of(key)
        if entry is None:
            return False
        try:
            info = os.lstat(path_of(key))
        except OSError:
            return False
        if not stat.S_ISREG(info.st_mode):
            return False
        mtimes[key] = info.st_mtime
        off, ino, mt = _where(entry)
        # More or fewer bytes, another file, or the same bytes at another time.
        return info.st_size != off or (ino and ino != info.st_ino) or (mt and mt != info.st_mtime_ns)

    hot = [""] + state["live"]
    for key in reversed(hot):
        if key not in waiting and changed(key):
            todo.insert(0, key)
            waiting.add(key)

    cache = {}

    def threshold(model):
        if model not in cache:
            hit = price_for(model, table)
            cache[model] = hit[0][5][0] if hit and hit[0][5] else None
        return cache[model]

    read, touched = 0, set()

    def scan(key):
        """Read one transcript. True: read to its end. False: the time ran out.
        None: it cannot be read, so what it holds is not in the number."""
        nonlocal read
        entry = entry_of(key)
        if entry is None:
            return True
        _checked_entry(entry)
        before, was = entry["off"], json.loads(json.dumps(entry["t"])) if key else None
        try:
            done = ledger_scan(path_of(key), entry, deadline, threshold)
        except OSError:
            return None
        read += max(0, entry["off"] - before)
        touched.add(key)
        mtimes[key] = entry["mt"] / 1e9
        if key:
            _merge_totals(state["sum"], was, -1, LEDGER_SUM_MODELS)
            _merge_totals(state["sum"], entry["t"], 1, LEDGER_SUM_MODELS)
        return done

    # 3. The reading, inside the time limit. Each transcript in turn: one that
    # is not finished goes to the end of the line, so a transcript that never
    # stops growing cannot keep the others waiting. The first one always moves,
    # whatever the clock says.
    # One that cannot be read stays on the list, which keeps the mark on the
    # row, and does not hold up the ones after it.
    deadline = time.perf_counter() + LEDGER_BUDGET_MS / 1000.0
    moved, blocked = False, set()
    for _ in range(len(todo)):
        if moved and time.perf_counter() >= deadline:
            break
        key = todo.pop(0)
        done = scan(key)
        if done is None:
            todo.append(key)
            blocked.add(key)
            continue
        waiting.discard(key)
        moved = dirty = True
        if not done:
            todo.append(key)
            waiting.add(key)
            break

    # 4. With time left, the other transcripts are looked at. One that
    # changed is seen a few renders late when there are more of them than the
    # time allows. The round starts at another place on every render, so no
    # part of the list waits for ever, and the place is not kept: to keep it
    # would write the whole sidecar on every render.
    if blocked.issuperset(todo) and len(sub) > len(hot) - 1:
        keys = list(sub)
        first = _walk_start(len(keys))
        seen = set(hot)
        for step in range(len(keys)):
            # The clock is not asked before the first 16, so every render
            # gets somewhere.
            if step and step % 16 == 0 and time.perf_counter() >= deadline:
                break
            key = keys[(first + step) % len(keys)]
            if key in seen or key in blocked or not changed(key):
                continue
            dirty = True
            if time.perf_counter() >= deadline:
                todo.append(key)
                break
            done = scan(key)
            if not done:
                todo.append(key)
                if done is None:
                    blocked.add(key)
                    continue
                break

    partial = bool(todo) or state["cut"]
    if dirty:
        # The whole id map is for the transcripts that are being written now.
        # Every other one keeps its newest id, which is the one that the next
        # line of a resumed transcript can still belong to. `live` names the
        # subagent transcripts that have a whole map, and they are the ones
        # looked at on every render. The main transcript always is.
        wall = time.time()

        def idle(key) -> bool:
            return key not in mtimes or wall - mtimes[key] > LEDGER_IDLE_S

        named = touched.union(state["live"])
        named.discard("")
        live = sorted((key for key in named if not idle(key)), key=mtimes.get, reverse=True)
        live = live[:LEDGER_ID_FILES]
        for key in named.difference(live).union([""] if idle("") else []):
            entry = entry_of(key)
            if entry is not None and len(_checked_entry(entry)["ids"]) > 1:
                newest = next(reversed(entry["ids"]))
                entry["ids"] = {newest: entry["ids"][newest]}
        state["live"] = live
        try:
            ledger_save(session_id, transcript, tiers, state)
        except OSError:
            # Without a sidecar the next render starts from zero. A total that
            # was read to the end in this render is right and is shown. One
            # that was not would be another number on every render, lower as
            # often as higher, so it is not shown.
            if todo:
                return None

    return {"main": state["main"]["t"], "sub": state["sum"], "partial": partial, "read": read}


# --------------------------------------------------------------------------
# Prices
# --------------------------------------------------------------------------

# USD per million tokens: input, output, cache read. List prices of the
# Claude API. A partner platform has its own list; the `prices` key of the
# configuration file overrides a row.
PRICES = {
    "claude-fable-5-2": (8, 40, 0.20),
    "claude-fable-5-1": (10, 50, 0.25),
    "claude-fable-5": (10, 50, 1.00),
    "claude-mythos-5-2": (8, 40, 0.20),
    "claude-mythos-5-1": (10, 50, 0.25),
    "claude-mythos-5": (10, 50, 1.00),
    "claude-opus-5-5": (4, 20, 0.20),
    "claude-opus-5": (5, 25, 0.50),
    "claude-opus-4-8": (5, 25, 0.50),
    "claude-opus-4-7": (5, 25, 0.50),
    "claude-opus-4-6": (5, 25, 0.50),
    "claude-sonnet-5-5": (2, 10, 0.10),
    "claude-sonnet-5": (2, 10, 0.20),
    "claude-sonnet-4-6": (3, 15, 0.30),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
    "claude-haiku-4-5": (1, 5, 0.10),
}
# Long-prompt rates: prompt tokens above which a whole request pays them, then
# input, output, cache read. The prompt is input plus cache read plus cache
# writes of that one request.
PRICE_TIERS = {
    "claude-haiku-5-5": (100000, 0.50, 2.50, 0.05),
}
CACHE_WRITE_5M, CACHE_WRITE_1H = 1.25, 2.0  # multiples of the input price
WEB_SEARCH_USD = 0.01  # per request
FAST_FACTOR = 2.0  # on the token prices
PRICE_MAX = 100000.0  # USD per million tokens. Above this a row is a mistake.
THRESHOLD_MAX = 10**9

# What may follow a model id. A date is a real one, 2020 to 2099. A version is
# the `-v1:0` of a Bedrock id, and only there.
DATE_TAIL = re.compile(r"-(20[2-9][0-9])(0[1-9]|1[0-2])([0-3][0-9])$")
MONTH_DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
BEDROCK_TAIL = re.compile(r"-v[0-9]+:[0-9]+$")
LONG_TAIL = "[1m]"
FAST_TAIL = "-fast"


def _rates(inp, out, read) -> tuple:
    return (inp, out, read, inp * CACHE_WRITE_5M, inp * CACHE_WRITE_1H)


def _price_num(val, top: float = PRICE_MAX):
    """A price as a float, or None. NaN and infinity fail the comparison."""
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return None
    try:
        return float(val) if 0 <= val <= top else None
    except OverflowError:
        return None


def _price_keys(raw: dict):
    """Five prices from an object row, or None.

    `input`, `output`, `cacheRead` and `cacheWrite` are the names of Claude
    Code's `modelPricing` setting. That setting has one cache write price;
    `cacheWrite5m` and `cacheWrite1h` give the two apart.
    """
    five = raw.get("cacheWrite5m", raw.get("cacheWrite"))
    hour = raw.get("cacheWrite1h", raw.get("cacheWrite"))
    vals = [_price_num(v) for v in (raw.get("input"), raw.get("output"), raw.get("cacheRead"), five, hour)]
    return None if None in vals else vals


def price_row(val):
    """One row of the `prices` key as (5 prices..., tier), or None when malformed.

    A row is a list of five numbers, or an object. An object can carry a
    `multiplier` on all its prices and an `above` object: a `threshold` in
    prompt tokens and the prices of a request above it.
    """
    if isinstance(val, list):
        vals = [_price_num(v) for v in val]
        return tuple(vals) + (None,) if len(vals) == 5 and None not in vals else None
    if not isinstance(val, dict):
        return None
    vals = _price_keys(val)
    factor = _price_num(val.get("multiplier", 1), 1000.0)
    if vals is None or factor is None:
        return None
    tier = None
    above = val.get("above")
    if above is not None:
        if not isinstance(above, dict):
            return None
        limit = above.get("threshold")
        high = _price_keys(above)
        if isinstance(limit, bool) or not isinstance(limit, int) or high is None:
            return None
        if not 0 < limit <= THRESHOLD_MAX:
            return None
        tier = (limit,) + tuple(p * factor for p in high)
    row = tuple(p * factor for p in vals)
    # The limit is for the price that is used, so after the multiplier.
    if max(row + (tier[1:] if tier else ())) > PRICE_MAX:
        return None
    return row + (tier,)


def _undated(name: str) -> str:
    """`name` without a date at its end, when those eight digits are a real day."""
    found = DATE_TAIL.search(name)
    if not found:
        return name
    year, month, day = (int(part) for part in found.groups())
    # From 2020 to 2099 every fourth year is a leap year.
    last = 29 if month == 2 and year % 4 == 0 else MONTH_DAYS[month - 1]
    return name[: found.start()] if 1 <= day <= last else name


def model_name(model: str) -> tuple:
    """('claude-opus-5-5', fast) from any written form of a model id.

    Lower case, no provider prefix, and at most one each of `[1m]`, a date
    after an `@`, a Bedrock version, a date and `-fast`. Anything else stays in the
    name, so an id like `claude-opus-5-5-12345678` or `...-fast-fast` matches
    no row. `fast` is True for a deployment name that ends in `-fast`.
    """
    name = model.strip().lower()
    cut = name.find("anthropic.")
    if cut >= 0:
        name = name[cut + len("anthropic."):]
    long = name.endswith(LONG_TAIL)
    if long:
        name = name[: -len(LONG_TAIL)]
    head, at, tail = name.partition("@")
    if at and _undated("-" + tail) == "":
        name = head  # `@20260101`. Any other text after an `@` stays, and matches no row.
    if not long and name.endswith(LONG_TAIL):
        name = name[: -len(LONG_TAIL)]
    if cut >= 0:
        name = BEDROCK_TAIL.sub("", name)
    plain = _undated(name)
    fast = plain.endswith(FAST_TAIL)
    if fast:
        plain = plain[: -len(FAST_TAIL)]
        if plain + FAST_TAIL == name:  # no date came off yet: `...-20260101-fast`
            plain = _undated(plain)
    return plain, fast


def normalise_model(model: str) -> str:
    """'us.anthropic.claude-opus-5-5-20260101-v1:0' -> 'claude-opus-5-5'."""
    return model_name(model)[0]


def price_table(user: dict | None = None) -> dict:
    """The built-in rows and the user's rows, ready for price_for().

    A user row is found first by its key as written, then by the model the key
    names, so a key covers the dated and provider forms of its own model and
    no other version. A user row that matches always wins over a built-in row.
    """
    builtin = {}
    for key, base in PRICES.items():
        tier = PRICE_TIERS.get(key)
        builtin[key] = _rates(*base) + (((tier[0],) + _rates(*tier[1:])) if tier else None,)
    exact, named = {}, {}
    for key in sorted(user or {}):
        row = user[key]
        exact[key] = row
        name, fast = model_name(key)
        if fast:
            continue  # a `-fast` key prices that one deployment name only
        if name not in named or key == name:
            named[name] = row
    return {"exact": exact, "named": named, "builtin": builtin, "hits": {}}


def price_tiers(table: dict) -> list:
    """Every long-prompt threshold in the table, in a form a sidecar can hold."""
    out = []
    for kind in ("exact", "named", "builtin"):
        for key, row in table[kind].items():
            # A user row is listed with or without a threshold: it can take
            # the place of a built-in row that has one.
            if row[5] or kind != "builtin":
                out.append([kind, key, row[5][0] if row[5] else 0])
    out.sort()
    return out


def price_for(model: str, table: dict):
    """(row, fast) for a model id, or None when no row is for this model.

    There is no prefix match: `claude-opus-5-1` is not `claude-opus-5`, and an
    unknown model gets no price instead of the price of another one.
    """
    hits = table["hits"]
    if model in hits:
        return hits[model]
    raw = model.strip().lower()
    hit = None
    if raw in table["exact"]:
        hit = (table["exact"][raw], False)
    else:
        name, fast = model_name(raw)
        row = table["named"].get(name) or table["builtin"].get(name)
        if row is not None:
            hit = (row, fast)
    if len(hits) < 256:
        hits[model] = hit
    return hit


def ledger_cost(totals: dict, table: dict) -> tuple:
    """(USD, unknown) for {model: {bucket: tuple}}.

    A model with tokens and no price counts as zero and sets `unknown`. A model
    with no tokens, such as a synthetic message, is ignored.
    """
    usd, unknown = 0.0, False
    for model, buckets in totals.items():
        if not any(any(tup) for tup in buckets.values()):
            continue
        hit = price_for(model, table)
        if hit is None:
            unknown = True
            continue
        row, fast = hit
        for name, tup in buckets.items():
            rates = row[5][1:] if "a" in name and row[5] else row[:5]
            factor = FAST_FACTOR if fast or "f" in name else 1.0
            usd += sum(n * p for n, p in zip(tup[:5], rates)) / 1e6 * factor
            usd += tup[5] * WEB_SEARCH_USD
    return usd, unknown


def _tokens(totals: dict) -> int:
    return sum(sum(tup[:5]) for buckets in totals.values() for tup in buckets.values())


def estimate_text(data: dict, cfg: dict, out: dict | None = None) -> str:
    """'~$1.63+? (sub $0.40)': the total with subagents, then the subagent share.

    `~` marks an estimate, `+` a scan that is not finished, `?` a model with no
    price. With `out`, the total in USD goes to out["usd"] when there is one. '$?' when there is nothing to estimate from, or when the result is
    outside any sane range.
    """
    try:
        table = price_table(cfg.get("prices"))
        result = ledger_totals(data, table)
        if result is None:
            return "$?"
        main, unknown_main = ledger_cost(result["main"], table)
        sub, unknown_sub = ledger_cost(result["sub"], table)
        if _tokens(result["main"]) + _tokens(result["sub"]) > TOKENS_SANE:
            return "$?"
        if not 0 <= main + sub <= USD_SANE:  # NaN fails this too
            return "$?"
        text = "~$%.2f" % (main + sub)
        if out is not None:
            out["usd"] = main + sub
        if result["partial"]:
            text += "+"
        if unknown_main or unknown_sub:
            text += "?"
        if float("%.2f" % sub) >= 0.01:
            text += " (sub $%.2f)" % sub
        return text
    except Exception:
        return "$?"


# --------------------------------------------------------------------------
# Spend record: the cost of every session, by day, across sessions
# --------------------------------------------------------------------------
#
# One file per session, <spend dir>/<session id>.json, written by the renders
# of that session only, so two sessions never write the same file and need no
# lock. A file holds the last cost the session reported and what it added on
# each day, in UTC. The totals are sums over the files. Days that ended do not
# change, so their sums are kept in one cache file, which any render rebuilds
# at the start of a day; every writer of it writes the same content.

SPEND_SCHEMA = 1
SPEND_SOURCES = ("payload", "estimate", "scan")
SPEND_DAYS = 64  # day entries kept in one session file
SPEND_WINDOW_DAYS = 40  # closed days that the cache holds: a budget period and a margin
SPEND_KEEP_S = 62 * 86400  # a session file unchanged for this long is deleted
SPEND_MAX_FILES = 4096  # session files looked at in one pass
SPEND_FILE_MAX = 16384  # bytes of one session file
SPEND_CACHE = ".days.json"
SPEND_LATE_SHARE, SPEND_LATE_USD = 0.1, 0.5  # a drop this small is a late render
SPEND_SETTLE_S = 120  # a cache built this soon after midnight is built again later
SPEND_FILE_RE = re.compile(r"[A-Za-z0-9_-]{1,64}\.json")
SPEND_MARKS = "days"  # days/<day>/<session id>: the sessions that spent on that day
DAY_RE = re.compile(r"20[0-9]{2}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12][0-9]|3[01])")
SPEND_ENABLED = True  # the selftest renders the fixtures with the record off


def spend_dir() -> str:
    return os.path.join(config_home(), "bobby-statusline", "spend")


def utc_day(ts: float) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(ts))


def _month_days(year: int, month: int) -> int:
    leap = year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
    return 29 if month == 2 and leap else MONTH_DAYS[month - 1]


def period_start(now: float, reset_day: int) -> str:
    """The first day of the budget period that holds `now`, in UTC.

    A reset day past the end of a month is that month's last day: 31 is the
    30th in April and the 28th or 29th in February.
    """
    t = time.gmtime(now)
    year, month = t.tm_year, t.tm_mon
    first = min(reset_day, _month_days(year, month))
    if t.tm_mday < first:
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)
        first = min(reset_day, _month_days(year, month))
    return "%04d-%02d-%02d" % (year, month, first)


def _usd(val):
    """A dollar figure of a spend file, or None. Finite, and 0 to USD_SANE."""
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return None
    return float(val) if 0 <= val <= USD_SANE else None  # NaN fails this too


def _spend_dirs_ok(create: bool) -> bool:
    """True when the spend directory and its parent are real directories.

    With `create`, the missing ones are made, mode 0700. A symlink in their
    place is refused, as for the ledger.
    """
    for folder in (os.path.dirname(spend_dir()), spend_dir()):
        try:
            info = os.lstat(folder)
        except FileNotFoundError:
            if not create:
                return False
            try:
                os.mkdir(folder, 0o700)
                os.chmod(folder, 0o700)
            except FileExistsError:
                pass
            except OSError:
                return False
            try:
                info = os.lstat(folder)
            except OSError:
                return False
        except OSError:
            return False
        if not stat.S_ISDIR(info.st_mode):
            return False
    return True


def atomic_write(folder: str, name: str, body: bytes) -> bool:
    """Write `folder/name` through a temp file and a rename. True when the file is new.

    The temp file is created with O_EXCL and O_NOFOLLOW at mode 0600, so a
    name planted between the unlink and the open makes the open fail and is
    never written through. A reader sees the old file or the new one, never
    a part. OSError on any failure.
    """
    dest = os.path.join(folder, name)
    fresh = not os.path.lexists(dest)
    if not fresh and not stat.S_ISREG(os.lstat(dest).st_mode):
        raise OSError("not a regular file: %s" % dest)
    tmp = os.path.join(folder, ".%s.%d.tmp" % (name[: -len(".json")].lstrip("."), os.getpid()))
    try:
        os.unlink(tmp)
    except OSError:
        pass
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(tmp, flags, 0o600)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(body)
        os.replace(tmp, dest)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return fresh


def _read_small_json(path: str):
    """The JSON value of a small regular file, or None. Refuses symlinks and pipes."""
    try:
        with os.fdopen(open_regular(path), "rb") as fh:
            raw = fh.read(SPEND_FILE_MAX + 1)
        if len(raw) > SPEND_FILE_MAX:
            return None
        return json.loads(raw)
    except (OSError, ValueError, RecursionError):
        return None


def _checked_days(raw, top: int):
    """{day: usd} of a spend or cache file, or None when it has another shape."""
    if type(raw) is not dict or len(raw) > top:
        return None
    out = {}
    for day, val in raw.items():
        usd = _usd(val)
        if not isinstance(day, str) or not DAY_RE.fullmatch(day) or usd is None:
            return None
        out[day] = usd
    return out


def spend_load(path: str) -> dict | None:
    """A session file, or None when it is absent or not of the expected shape."""
    raw = _read_small_json(path)
    if not isinstance(raw, dict) or raw.get("v") != SPEND_SCHEMA:
        return None
    last, days = _usd(raw.get("last")), _checked_days(raw.get("days"), SPEND_DAYS)
    if raw.get("src") not in SPEND_SOURCES or last is None or days is None:
        return None
    rec = {"v": SPEND_SCHEMA, "src": raw["src"], "last": last, "days": days}
    other = raw.get("other", {})
    if type(other) is not dict or len(other) > len(SPEND_SOURCES):
        return None
    for src, val in other.items():
        if src not in SPEND_SOURCES or src == rec["src"] or _usd(val) is None:
            return None
    if other:
        rec["other"] = {src: _usd(val) for src, val in other.items()}
    return rec


def spend_save(session_id: str, rec: dict) -> None:
    """Write one session file. OSError on failure."""
    if len(rec["days"]) > SPEND_DAYS:
        rec["days"] = {d: rec["days"][d] for d in sorted(rec["days"])[-SPEND_DAYS:]}
    body = json.dumps(rec, separators=(",", ":"), sort_keys=True).encode("utf-8")
    if atomic_write(spend_dir(), session_id + ".json", body):
        spend_prune(time.time())


def _marks_dir(day: str) -> str:
    return os.path.join(spend_dir(), SPEND_MARKS, day)


def spend_mark(session_id: str, day: str) -> None:
    """Name a session in the list of the sessions that spent on `day`.

    A render then reads the files of today's sessions only, and looks at no
    other file. An empty file, mode 0600. OSError on failure.
    """
    for folder in (os.path.join(spend_dir(), SPEND_MARKS), _marks_dir(day)):
        try:
            os.mkdir(folder, 0o700)
        except FileExistsError:
            pass
        if not stat.S_ISDIR(os.lstat(folder).st_mode):
            raise OSError("not a directory: %s" % folder)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    try:
        os.close(os.open(os.path.join(_marks_dir(day), session_id), flags, 0o600))
    except FileExistsError:
        pass


def spend_marked(day: str) -> list:
    """The session ids marked for `day`. [] when there are none."""
    try:
        with os.scandir(_marks_dir(day)) as it:
            names = [item.name for item in it if SESSION_ID_RE.fullmatch(item.name)]
    except OSError:
        return []
    return sorted(names)[:SPEND_MAX_FILES]


def spend_mark_days() -> list:
    """The days that have a list of sessions, oldest first."""
    try:
        with os.scandir(os.path.join(spend_dir(), SPEND_MARKS)) as it:
            return sorted(item.name for item in it
                          if DAY_RE.fullmatch(item.name) and item.is_dir(follow_symlinks=False))
    except OSError:
        return []


def spend_unmark(before: str) -> None:
    """Delete the day lists of the days before `before`."""
    root = os.path.join(spend_dir(), SPEND_MARKS)
    try:
        with os.scandir(root) as it:
            old = [item.path for item in it
                   if DAY_RE.fullmatch(item.name) and item.name < before and item.is_dir(follow_symlinks=False)]
    except OSError:
        return
    for folder in old[:SPEND_MAX_FILES]:
        try:
            with os.scandir(folder) as it:
                for item in it:
                    if not item.is_dir(follow_symlinks=False):
                        os.unlink(item.path)
            os.rmdir(folder)
        except OSError:
            continue


def spend_prune(wall: float) -> None:
    """Delete session files and stale temp files unchanged for SPEND_KEEP_S."""
    try:
        with os.scandir(spend_dir()) as it:
            for item in it:
                try:
                    if not SIDECAR_RE.fullmatch(item.name) or item.is_symlink():
                        continue
                    info = item.stat(follow_symlinks=False)
                    if stat.S_ISREG(info.st_mode) and wall - info.st_mtime > SPEND_KEEP_S:
                        os.unlink(item.path)
                except OSError:
                    continue
    except OSError:
        pass


def spend_record(data: dict, usd, src: str, now: float) -> None:
    """Add what this session spent since its last render to today's entry.

    `usd` is the session's running total from `src`. The step from the
    stored total is what was spent. Never raises.

    A total that goes down means different things for the two sources:

    * payload: Claude Code's counter. Down to half or less, it started again,
      so all of it is new. Down by at most SPEND_LATE_SHARE of the base, or
      SPEND_LATE_USD, is a render that ran late: it is ignored, and a step it
      hides is lost, at most that much. Between the two, the counter started
      again and already spent: the new total becomes the base and nothing is
      added, so the steps after it still count.
    * estimate: a sum over the transcripts, which goes down only when the
      progress file is read again from the start or a price goes down. The
      stored total stays the base, so the catch-up of a rescan is not counted
      a second time.

    Each source keeps its own base, because the two totals of one session
    differ: the estimate cannot see the requests that are in no transcript.
    A source seen for the first time in a session adds nothing and sets its
    base. A source seen again counts from its own base. So a session that
    goes from one source to the other and back counts every step once.
    """
    if not SPEND_ENABLED:
        return
    try:
        session_id = data.get("session_id")
        if not isinstance(session_id, str) or not SESSION_ID_RE.fullmatch(session_id):
            return
        usd = _usd(usd)
        if usd is None or src not in SPEND_SOURCES or not _spend_dirs_ok(True):
            return
        rec = spend_load(os.path.join(spend_dir(), session_id + ".json"))
        day = utc_day(now)
        stored = None if rec is None else (rec["src"], rec["last"], rec.get("other"))
        if rec is None:
            rec, prev = {"v": SPEND_SCHEMA, "src": src, "last": 0.0, "days": {}}, 0.0
        elif rec["src"] == src:
            prev = rec["last"]
        else:
            other = rec.pop("other", {})
            other[rec["src"]] = rec["last"]
            prev = other.pop(src, None)
            if other:
                rec["other"] = other
            rec["src"], rec["last"] = src, usd if prev is None else prev
            if prev is None:
                prev = usd  # a new source: its base, nothing added
        base = usd
        if usd >= prev:
            add = usd - prev
        elif src == "payload" and usd <= prev / 2:
            add = usd
        elif src == "payload" and prev - usd <= max(prev * SPEND_LATE_SHARE, SPEND_LATE_USD):
            add, base = 0.0, prev
        elif src == "estimate":
            add, base = 0.0, prev
        else:
            add = 0.0
        base = round(base, 6)
        rec["src"], rec["last"] = src, base
        changed = add > 0 or stored != (rec["src"], rec["last"], rec.get("other"))
        if add > 0:
            rec["days"][day] = round(min(USD_SANE, rec["days"].get(day, 0.0) + add), 6)
        if changed or not os.path.lexists(os.path.join(spend_dir(), session_id + ".json")):
            spend_save(session_id, rec)
        # Checked on every render with spend today, so a mark that failed
        # once is made by a later render. One lstat.
        if rec["days"].get(day) and not os.path.lexists(os.path.join(_marks_dir(day), session_id)):
            spend_mark(session_id, day)
    except Exception:
        pass


def _spend_closed(now: float, today: str, day_start: float) -> dict:
    """{day: usd} of the closed days of the window, from the cache or rebuilt."""
    path = os.path.join(spend_dir(), SPEND_CACHE)
    raw = _read_small_json(path)
    if isinstance(raw, dict) and raw.get("v") == SPEND_SCHEMA and raw.get("for") == today:
        built, days = _real(raw.get("built")), _checked_days(raw.get("days"), SPEND_WINDOW_DAYS + 1)
        early = built is not None and built - day_start < SPEND_SETTLE_S <= now - day_start
        if days is not None and built is not None and not early:
            return days
    first = utc_day(now - SPEND_WINDOW_DAYS * 86400)
    sessions = set()
    for day in spend_mark_days():
        if first <= day < today:
            sessions.update(spend_marked(day))
    days = {}
    for session_id in sorted(sessions)[:SPEND_MAX_FILES]:
        rec = spend_load(os.path.join(spend_dir(), session_id + ".json"))
        if rec is None:
            continue
        for day, usd in rec["days"].items():
            if first <= day < today:
                days[day] = days.get(day, 0.0) + usd
    days = {day: round(min(USD_SANE, usd), 6) for day, usd in days.items()}
    body = {"v": SPEND_SCHEMA, "for": today, "built": now, "days": days}
    spend_unmark(utc_day(now - (SPEND_WINDOW_DAYS + 1) * 86400))
    try:
        atomic_write(spend_dir(), SPEND_CACHE, json.dumps(body, separators=(",", ":"), sort_keys=True).encode())
    except OSError:
        pass
    return days


def spend_totals(now: float, reset_day: int) -> dict | None:
    """{'today', 'week', 'month', 'start'} in USD, across sessions. None without a record.

    `week` is today and the six days before it. `month` is the budget
    period, from `start`. Days are UTC days. Never raises.
    """
    if not SPEND_ENABLED:
        return None
    try:
        if not _spend_dirs_ok(False):
            return None
        today = utc_day(now)
        day_start = now - now % 86400
        closed = _spend_closed(now, today, day_start)
        live = 0.0
        for session_id in spend_marked(today):
            rec = spend_load(os.path.join(spend_dir(), session_id + ".json"))
            if rec is not None:
                live += rec["days"].get(today, 0.0)
        week_from, start = utc_day(now - 6 * 86400), period_start(now, reset_day)
        week = live + sum(usd for day, usd in closed.items() if day >= week_from)
        month = live + sum(usd for day, usd in closed.items() if day >= start)
        return {"today": live, "week": week, "month": month, "start": start}
    except Exception:
        return None


def fmt_usd(usd: float) -> str:
    """'4.20' below 100 dollars, '412' from there on."""
    return "%.0f" % usd if usd >= 100 else "%.2f" % usd


# --------------------------------------------------------------------------
# Segments
# --------------------------------------------------------------------------


class Seg:
    """One segment, as a list of (text, color) pieces.

    Most segments are one piece. The badges and the changed-lines count carry
    more than one color, so the row is painted piece by piece rather than by
    special-casing a key at paint time.

    `short` is a second, shorter list of pieces, or None. A row that is too
    wide shows it before it drops the segment. Only the context segment has one.
    """

    __slots__ = ("key", "parts", "short")

    def __init__(self, key: str, parts: list, short: list | None = None):
        self.key = key
        self.parts = parts
        self.short = short

    @property
    def text(self) -> str:
        return "".join(text for text, _ in self.parts)

    def truncated(self, width: int) -> "Seg":
        """A copy cut to `width` visible characters, colors preserved."""
        kept, left = [], width
        for text, color in self.parts:
            if left <= 0:
                break
            kept.append((text[:left], color))
            left -= len(text[:left])
        return Seg(self.key, kept)


# The context segment adds the reported used_percentage as a second figure when
# it is more than this many points above the input tokens as a share of the
# whole window. Neither number is rounded first. An auto-compact window is
# never larger than the whole window, so a reported figure that is not higher
# never gets the label. No state is kept between renders, so with two windows
# of nearly the same size the label can come and go as a session grows.
CTX_SAME_POINTS = 2.5
CTX_COMPACT_LABEL = "compact"


def build_segments(data: dict, cfg: dict, state: dict, now: float) -> list:
    g = GLYPHS[cfg["glyphs"]]
    on = cfg["segments"]
    out = []

    def add(key, text, color=None, short=None):
        """`short` is the (text, color) of the short form, for a segment that has one."""
        if on.get(key) and text:
            out.append(Seg(key, [(text, color)], [short] if short else None))

    def add_parts(key, parts):
        parts = [(t, c) for t, c in parts if t]
        if on.get(key) and parts:
            out.append(Seg(key, parts))

    # PAUSED first and hardest to drop. A session that is not spending tokens
    # must say so; every other segment is information, this one is a state.
    if state.get("paused"):
        tag = "PAUSED(manual)" if state.get("manual") else "PAUSED"
        until = _num(state.get("until"))
        stamp = _clock(until, now) if until else ""
        text = "%s %s%s" % (tag, g["reset"], stamp) if stamp else tag
        add("paused", text, C_RED)

    vim = _obj(data, "vim").get("mode")
    if isinstance(vim, str):
        mode = clean(vim, 12).upper()
        add("vim", mode, VIM_COLORS.get(mode, C_GREY))

    # Both badges live in one segment so they drop together, and each keeps its
    # own color.
    badges = [(caveman_badge(), C_CAVEMAN), (ste_badge(), C_STE)]
    badges = [(text, color) for text, color in badges if text]
    add_parts("flags", [p for pair in badges for p in ((" ", None), pair)][1:])

    ctx = _obj(data, "context_window")
    reported = ctx.get("used_percentage")
    # None for a value that is absent and for one that is no number: a green
    # "0%" for a percentage that could not be read would be a false all-clear.
    pct = _real(reported)
    if pct is not None:
        pct = max(0.0, min(999.0, pct))  # as the spend segment shows its percentage
    size = _token_count(ctx.get("context_window_size"))
    tokens_in = _token_count(ctx.get("total_input_tokens"))
    tokens_out = _token_count(ctx.get("total_output_tokens"))
    used_tokens = tokens_in + tokens_out
    # A count that the row can show: input tokens, and a sum inside a window
    # of a sane size. Everything else is no count: the zeros that the payload
    # carries before the first response and after /compact, a negative or an
    # infinite sum, and a sum above the window, because total_input_tokens
    # includes cache reads and writes and a count larger than the window would
    # read as a fault.
    counted = tokens_in > 0 and tokens_out >= 0 and used_tokens <= size <= TOKENS_SANE
    if not counted or (pct is None and reported is not None):
        # The reported percentage alone, of the limit that Claude Code
        # measured it against, or "?" for one that is absent or unreadable.
        add("ctx", "ctx ?%" if pct is None else "ctx %d%%" % pct,
            C_GREY if pct is None else usage_color(pct))
    else:
        # The percentage beside the count comes from the count. The color of
        # every form is that of the highest figure the form prints, so no
        # figure that is not on the row decides a color.
        share = used_tokens * 100.0 / size
        whole = "ctx %s/%s (%d%%)" % (fmt_tokens(used_tokens), fmt_tokens(size), share)
        if pct is not None and pct - tokens_in * 100.0 / size > CTX_SAME_POINTS:
            # used_percentage is a share of the auto-compact window, which can
            # be smaller than the whole window, and no field gives its size, so
            # it is a second figure with a label of its own. It counts input
            # tokens only, so it is compared with the input share: output
            # tokens cannot switch the label on or off.
            compact = "%s %d%%" % (CTX_COMPACT_LABEL, pct)
            if pct >= share and usage_color(pct) != C_OK:
                # The reported figure is the higher one and carries a warning
                # color, so it is the one that stays.
                short = ("ctx " + compact, usage_color(pct))
            else:
                short = (whole, usage_color(share))
            add("ctx", "%s %s" % (whole, compact), usage_color(max(pct, share)), short=short)
        else:
            add("ctx", whole, usage_color(share))

    limits = _obj(data, "rate_limits")
    show_plan, show_cost = billing_view(cfg["billing"], limits)
    if show_plan:
        for key, label in (("five_hour", "5h"), ("seven_day", "7d")):
            win = limits.get(key) if isinstance(limits.get(key), dict) else None
            if not win and key == "five_hour" and isinstance(limits.get("seven_day"), dict):
                # Ultra has no 5-hour window: the payload carries the 7-day
                # one alone, and a "5h ?%" would wait for ever.
                continue
            if not win:
                add(key, "%s ?%%" % label, C_GREY)
                continue
            wpct = _real(win.get("used_percentage"))
            resets = _num(win.get("resets_at"))
            if wpct is None or (resets and now >= resets):
                # No percentage that can be read, or the window already reset,
                # so the percentage is stale. Claude
                # Code drops such a window from the payload; this covers the gap
                # between the reset and the next render. limit-guard's own badge
                # skips it for the same reason.
                add(key, "%s ?%%" % label, C_GREY)
                continue
            stamp = _clock(resets, now) if resets else ""
            stamp = g["reset"] + stamp if stamp else ""
            add(key, "%s %d%% %s" % (label, wpct, stamp) if stamp else "%s %d%%" % (label, wpct),
                usage_color(wpct))
    spend = limits.get("spend_limit")
    if isinstance(spend, dict):
        add("spend", spend_text(spend, now, g), spend_color(spend, now))

    cost = _cost(_obj(data, "cost").get("total_cost_usd"))
    session_usd, session_src = None, None
    if show_cost and on.get("cost"):
        source = cfg["cost_source"]
        if source == "auto":
            source = "payload" if cost is not None else "estimate"
        if source == "estimate":
            # The only branch that reads transcripts and writes the sidecar.
            found = {}
            add("cost", estimate_text(data, cfg, found), C_COST)
            session_usd, session_src = found.get("usd"), "estimate"
        else:
            add("cost", "$?" if cost is None else "$%.2f" % cost, C_COST)
    if session_usd is None and cost is not None and cfg["cost_source"] != "estimate":
        session_usd, session_src = cost, "payload"
    if session_usd is not None:
        spend_record(data, session_usd, session_src, now)
    if show_cost:
        tally_segments(cfg, limits, now, add, out)
    if cfg["oauth_usage"] and on.get("credits"):
        found = credits_segment(now)
        if found:
            add("credits", found[0], found[1])

    cache = data.get("prompt_cache")
    if isinstance(cache, dict):
        try:
            text, color = cache_segment(cache, now, g)
        except (ValueError, OverflowError, OSError, TypeError):
            # A timestamp outside the platform's range. Unknown, not a blank row.
            text, color = "cache ?", C_GREY
        add("cache", text, color)
    elif on.get("cache"):
        add("cache", "cache ?", C_GREY)

    name = clean(_obj(data, "model").get("display_name") or "", 32)
    add("model", name, C_GREY)

    level = clean(_obj(data, "effort").get("level") or "", 12)
    add("effort", "%s effort" % level if level else "", C_GREY)

    marks = []
    if data.get("fast_mode"):
        marks.append("fast")
    if _obj(data, "thinking").get("enabled"):
        marks.append("think")
    add("mode", g["dot"].join(marks) if marks else "", C_GREY)

    agent = clean(_obj(data, "agent").get("name") or "", 32)
    add("agent", "@%s" % agent if agent else "", C_AGENT)

    pr = _obj(data, "pr")
    if pr.get("number") is not None:
        marker = "!" if pr.get("kind") == "mr" else "#"
        review = clean(pr.get("review_state") or "", 20)
        label = "%s%s" % (marker, clean(str(pr.get("number")), 12))
        add("pr", "%s %s" % (label, review) if review else label, PR_COLORS.get(review, C_DIM))

    tree = _obj(data, "worktree")
    branch = clean(
        tree.get("branch") or tree.get("name") or _obj(data, "workspace").get("git_worktree") or "",
        40,
    )
    add("worktree", "%s%s" % (g["branch"], branch) if branch else "", C_GREY)

    cost_obj = _obj(data, "cost")
    added, removed = cost_obj.get("total_lines_added"), cost_obj.get("total_lines_removed")
    if added is not None or removed is not None:
        add_parts(
            "lines",
            [
                ("+%d" % _num(added), C_ADD),
                ("/", C_GREY),
                ("-%d" % _num(removed), C_DEL),
            ],
        )

    return out


SPEND_PERIODS = {"monthly": "mo", "weekly": "wk", "daily": "day"}


def _spend_numbers(spend: dict, now: float):
    """(pct, used, limit, resets) of a gateway spend limit. pct None: unknown or stale."""
    used, limit = _usd(_real(spend.get("used_usd"))), _usd(_real(spend.get("limit_usd")))
    pct = _real(spend.get("used_percentage"))
    if pct is None and used is not None and limit:
        pct = used / limit * 100
    resets = _num(spend.get("resets_at"))
    if pct is not None and resets and now >= resets:
        pct = None  # the period already reset
    if pct is not None:
        pct = max(0.0, min(999.0, pct))
    return pct, used, limit, resets


def spend_text(spend: dict, now: float, g: dict) -> str:
    """'spend 63% ~$314/$500 mo >Sun 21:43', from rate_limits.spend_limit.

    The gateway computes used_usd from token counts, so it is an estimate.
    """
    pct, used, limit, resets = _spend_numbers(spend, now)
    if pct is None:
        return "spend ?%"
    text = "spend %d%%" % pct
    if used is not None and limit:
        text += " ~$%s/$%s" % (fmt_usd(used), fmt_usd(limit))
    period = spend.get("period")
    if isinstance(period, str) and period:
        text += " " + SPEND_PERIODS.get(period, clean(period, 10))
    stamp = _clock(resets, now) if resets else ""
    return text + (" %s%s" % (g["reset"], stamp) if stamp else "")


def spend_color(spend: dict, now: float) -> int:
    pct = _spend_numbers(spend, now)[0]
    return C_GREY if pct is None else usage_color(pct)


def tally_segments(cfg: dict, limits: dict, now: float, add, out: list) -> None:
    """The budget, today, month and week segments, from the spend record.

    Every figure is an estimate: the payload cost is computed at list price,
    and so is the transcript estimate. On a subscription it is the API price
    of the usage, not a bill, and the last of these segments says so.
    """
    on, budget = cfg["segments"], cfg["budget"]
    if not (on.get("today") or on.get("month") or on.get("week") or (budget and on.get("budget"))):
        return
    totals = spend_totals(now, cfg["reset_day"])
    if totals is None:
        return
    first = len(out)
    if budget:
        pct = totals["month"] / budget * 100
        add("budget", "budget ~$%s/$%s %d%%" % (fmt_usd(totals["month"]), fmt_usd(budget), pct),
            usage_color(pct))
    add("today", "today ~$%s" % fmt_usd(totals["today"]), C_COST)
    add("month", "mo ~$%s" % fmt_usd(totals["month"]), C_COST)
    add("week", "wk ~$%s" % fmt_usd(totals["week"]), C_COST)
    if len(out) > first and (limits.get("five_hour") or limits.get("seven_day")):
        seg = out[-1]
        seg.parts = seg.parts + [(" (not your bill)", C_DIM)]


OAUTH_CACHE = "oauth-usage.json"
OAUTH_STALE_S = 2 * 3600  # older figures carry "old"
CURRENCY_MARKS = {"USD": "$", "EUR": "EUR ", "GBP": "GBP "}


def credits_segment(now: float):
    """(text, color) of the usage credits from the OAuth usage cache, or None.

    'credits $12.30/$50.00 25% unofficial': spend beyond the plan this month,
    and its monthly limit. The figures come from an undocumented service, so
    the label says so. A cache older than OAUTH_STALE_S adds 'old'. Nothing
    here opens a connection: a separate command fills the cache.
    """
    raw = read_json(os.path.join(config_home(), "bobby-statusline", OAUTH_CACHE), 65536)
    if not isinstance(raw, dict) or raw.get("v") != 1:
        return None
    ok, data = _real(raw.get("ok")), raw.get("data")
    extra = data.get("extra") if isinstance(data, dict) else None
    if ok is None or not isinstance(extra, dict):
        return None
    if extra.get("enabled") is not True:
        text, color = "credits off", C_GREY
    else:
        used, limit = _usd(_real(extra.get("used_cents"))), _usd(_real(extra.get("limit_cents")))
        pct = _real(extra.get("pct"))
        cur = extra.get("currency") if extra.get("currency") in CURRENCY_MARKS else "USD"
        mark = CURRENCY_MARKS[cur]
        if used is None:
            return None
        text = "credits %s%.2f" % (mark, used / 100)
        if limit:
            text += "/%s%.2f" % (mark, limit / 100)
            if pct is None:
                pct = used / limit * 100
        if pct is not None:
            pct = max(0.0, min(999.0, pct))
            text += " %d%%" % pct
        color = usage_color(pct) if pct is not None else C_COST
    text += " unofficial"
    if now - ok > OAUTH_STALE_S:
        text += " old"
    return text, color


def billing_view(mode: str, limits: dict):
    """Which of the plan segments and the cost segment this session shows.

    `rate_limits` is present only for Pro, Max and Ultra subscribers, or behind
    a gateway with a spend limit, and only after the first API response. A
    plan window in it, `five_hour` or `seven_day`, is the billing signal. A
    `spend_limit` alone is a gateway, which bills by token cost. One blind
    spot: the first render of a session, where a plan user looks like a
    token-cost user.
    """
    if mode == "plan":
        return True, False
    if mode == "cost":
        return False, True
    if mode == "both":
        return True, True
    has_plan = bool(limits.get("five_hour") or limits.get("seven_day"))
    return has_plan, not has_plan


# --------------------------------------------------------------------------
# Fitting and painting
# --------------------------------------------------------------------------


def columns(fallback: int = 80) -> int:
    """Claude Code sets $COLUMNS before running the script.

    It captures stdout instead of connecting it to the terminal, so `tput cols`
    and every language-level width call see nothing useful.
    """
    try:
        val = int(os.environ.get("COLUMNS", ""))
        return val if val > 0 else fallback
    except ValueError:
        return fallback


def fit(segments: list, width: int, sep: str, order: list) -> list:
    """Drop whole segments, lowest priority first, until the row fits.

    No wrapping, and one abbreviation: a segment that has a short form shows
    it when its turn to go comes, and goes at its next turn. The docs say long
    output "may get truncated or wrap awkwardly", which is undefined behavior
    rather than a layout, so the row is kept inside the width by construction.
    """
    rank = {key: i for i, key in enumerate(order)}
    kept = list(segments)
    while kept:
        if len(sep.join(s.text for s in kept)) <= width:
            return kept
        victim = max(kept, key=lambda s: rank.get(s.key, len(rank)))
        if victim.short:
            kept[kept.index(victim)] = Seg(victim.key, victim.short)
        elif len(kept) > 1:
            kept.remove(victim)
        else:
            break
    if not kept:
        return kept
    # One segment left. If even that does not fit, cut it rather than return an
    # empty row: a truncated PAUSED still tells the user the session is paused,
    # and a blank status line looks like the script crashed.
    return kept if len(kept[0].text) <= width else [kept[0].truncated(width)]


def paint_row(segments: list, sep: str, color: bool) -> str:
    return sep.join(
        "".join(paint(text, code, color) for text, code in seg.parts) for seg in segments
    )


# --------------------------------------------------------------------------
# Render
# --------------------------------------------------------------------------


def render(stdin_text: str, now: float | None = None) -> str:
    """Render the row. `now` exists so a caller can pin the clock.

    The tests pass it, and `demo` anchors it to the fixture so the sample rows
    do not go stale. A live render leaves it unset and reads the real clock.
    """
    try:
        data = json.loads(stdin_text) if stdin_text.strip() else {}
        if not isinstance(data, dict):
            data = {}
    except (ValueError, RecursionError):  # RecursionError: nesting thousands deep
        data = {}

    cfg = load_config()
    if now is None:
        now = time.time()

    mod = limit_guard_module()
    if data:
        limit_guard_capture(mod, stdin_text)
    state = limit_guard_state(mod)

    try:
        segments = build_segments(data, cfg, state, now)
    except Exception:
        # A payload this function has no answer for. The row of a session with
        # no data yet says more than an empty line does.
        segments = build_segments({}, cfg, state, now)
    order = cfg["priority"]
    segments.sort(key=lambda s: order.index(s.key) if s.key in order else len(order))

    width, sep, color = columns(), cfg["separator"], cfg["color"]
    if cfg["layout"] == "two-row":
        top = [s for s in segments if s.key in IDENTITY_ROW]
        bottom = [s for s in segments if s.key not in IDENTITY_ROW]
        rows = [
            paint_row(fit(top, width, sep, order), sep, color),
            paint_row(fit(bottom, width, sep, order), sep, color),
        ]
        return "\n".join(r for r in rows if r)
    return paint_row(fit(segments, width, sep, order), sep, color)


# --------------------------------------------------------------------------
# install
# --------------------------------------------------------------------------

INSTALL_TEXT = """\
bobby-statusline %s

A plugin cannot set the main statusLine: that key is the user's own, and only
`agent` and `subagentStatusLine` are plugin-settable. So this command prints the
snippet and changes nothing.

To have Claude make the edit instead, with the change shown first, run the slash
command /bobby-statusline:install.

Add to %s:

{
  "statusLine": {
    "type": "command",
    "command": "python3 %s"
  },
  "hideVimModeIndicator": true
}

hideVimModeIndicator removes the built-in "-- INSERT --" row, because this
status line renders the vim mode itself. Without it the mode appears twice.

The 5h and 7d countdowns are a snapshot taken when the row was drawn, not a
live clock. Claude Code re-runs this script on events, not on a timer. For a
ticking countdown, add "refreshInterval": 30 next to "command" above, which
costs one python3 start every 30 seconds while the session is idle.

Preferences live in %s. Every key is optional:

{
  "layout": "one-row",
  "billing": "auto",
  "cost_source": "auto",
  "glyphs": "ascii",
  "color": true,
  "separator": " | ",
  "segments": { "worktree": true },
  "priority": [%s],
  "prices": { "claude-opus-5-5": [4, 20, 0.2, 5, 8] }
}

layout is one-row or two-row. billing is auto, plan, cost or both. cost_source
is auto, payload or estimate. glyphs is ascii or unicode.

cost_source decides where the cost segment gets its number. "payload" shows
cost.total_cost_usd from Claude Code, which is absent on some accounts and then
shows as "$?". "estimate" sums the token usage in the session
transcripts, subagents included, against list prices, and shows it as
"~$1.63 (sub $0.40)". "auto" uses the payload number when there is one and the
estimate when there is not. The estimate keeps its progress in
%s
and writes nothing else. "prices" overrides a list price: a model id and five
numbers in USD per million tokens (input, output, cache read, cache write 5m,
cache write 1h). A row covers the dated and provider forms of its model id and
no other version.
"""


def run_install() -> int:
    here = os.path.abspath(__file__)
    sys.stdout.write(
        INSTALL_TEXT
        % (
            VERSION,
            os.path.join(config_home(), "settings.json"),
            here,
            os.path.join(config_home(), CONFIG_FILE),
            ", ".join('"%s"' % k for k in PRIORITY),
            os.path.join(ledger_dir(), "<session id>.json"),
        )
    )
    return 0


# --------------------------------------------------------------------------
# demo
# --------------------------------------------------------------------------

DEMO_WIDTHS = (200, 160, 120, 80, 60)


def fixture_now(payload: str) -> float | None:
    """A clock that makes a fixture's rate-limit windows look live.

    Fixtures carry absolute `resets_at` timestamps. Rendered against the real
    clock they eventually fall in the past, and the row correctly but uselessly
    shows `5h ?%`. Anchoring an hour before the earliest reset keeps the sample
    readable for as long as the fixture exists. Returns None when the payload
    has no window, in which case the real clock is right.
    """
    try:
        limits = (json.loads(payload) or {}).get("rate_limits") or {}
    except (ValueError, AttributeError):
        return None
    resets = [
        win["resets_at"]
        for win in limits.values()
        if isinstance(win, dict) and isinstance(win.get("resets_at"), (int, float))
    ]
    return min(resets) - 3600 if resets else None


def run_demo(argv: list) -> int:
    """Render the fixtures in a throwaway config directory, so nothing is installed.

    Looking at the row before editing settings.json is the point. This builds a
    temporary CLAUDE_CONFIG_DIR, plants sample badge flags in it, and renders
    there, so the real configuration directory is neither read nor written and
    limit-guard's cache is left alone.

    `demo` uses the real terminal size, because a shell does not export COLUMNS
    to a child process. Claude Code does set it, which is why a render trusts it.
    """
    import shutil
    import tempfile

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    wanted = argv[2] if len(argv) > 2 else "full"
    path = os.path.join(root, "tests", "fixtures", "%s.json" % wanted)
    if not os.path.isfile(path):
        names = sorted(
            os.path.basename(f)[:-5]
            for f in glob.glob(os.path.join(root, "tests", "fixtures", "*.json"))
        )
        sys.stderr.write("no such fixture: %s\nfixtures: %s\n" % (wanted, ", ".join(names)))
        return 1
    payload = read_text(path) or "{}"

    with tempfile.TemporaryDirectory(prefix="bobby-statusline-demo-") as tmp:
        os.environ["CLAUDE_CONFIG_DIR"] = tmp
        # An absent path, so the demo never imports limit-guard and never writes
        # a cache. The row still shows the windows: they come from stdin.
        os.environ["BOBBY_STATUSLINE_LIMIT_GUARD"] = os.path.join(tmp, "absent.py")
        for name, content in ((CAVEMAN_FLAG, "full"), (STE_FLAG, "on")):
            with open(os.path.join(tmp, name), "w", encoding="utf-8") as fh:
                fh.write(content)

        real = shutil.get_terminal_size(fallback=(80, 24)).columns
        widths = [real] + [w for w in DEMO_WIDTHS if w != real]
        sys.stdout.write(
            "fixture %s, config dir %s (temporary, removed on exit)\n\n" % (wanted, tmp)
        )
        for width in widths:
            os.environ["COLUMNS"] = str(width)
            label = "%d%s" % (width, " <- this terminal" if width == real else "")
            sys.stdout.write("COLUMNS %s\n" % label)
            for row in render(payload, now=fixture_now(payload)).split("\n"):
                sys.stdout.write("  %s\n" % row)
            sys.stdout.write("\n")
    return 0


# --------------------------------------------------------------------------
# selftest
# --------------------------------------------------------------------------


BUDGET_MS = 50.0


def _percentile(samples: list, fraction: float) -> float:
    return samples[max(0, int(len(samples) * fraction) - 1)]


def run_selftest() -> int:
    """Measure the render, then measure what Claude Code actually pays.

    Two numbers, because they answer different questions. The in-process figure
    says whether the rendering logic is cheap. The end-to-end figure includes
    the python3 start, which is the larger half of the cost and the reason this
    plugin forks nothing during a render. The budget applies to the second one.
    """
    import tempfile

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    paths = sorted(glob.glob(os.path.join(root, "tests", "fixtures", "*.json")))
    if not paths:
        sys.stderr.write("no fixtures found under %s\n" % root)
        return 1

    # Every render below calls limit-guard's capture, which writes its cache and
    # advances its pause state. Point that at a throwaway directory, for the
    # in-process renders and, through the inherited environment, for the child
    # processes. CLAUDE_CONFIG_DIR stays real: it is only read, and locating
    # limit-guard through it is part of what is measured.
    previous = os.environ.get("LIMIT_GUARD_HOME")
    with tempfile.TemporaryDirectory(prefix="bobby-statusline-selftest-") as tmp:
        home = os.path.join(tmp, "limit-guard")
        os.environ["LIMIT_GUARD_HOME"] = home
        sys.stdout.write("limit-guard state %s (temporary, removed on exit)\n" % home)
        global SPEND_ENABLED
        # A fixture can carry a session id, and the in-process renders use the
        # real configuration directory. Its cost is no spending of the user.
        saved, SPEND_ENABLED = SPEND_ENABLED, False
        try:
            return _measure(root, paths)
        finally:
            SPEND_ENABLED = saved
            if previous is None:
                os.environ.pop("LIMIT_GUARD_HOME", None)
            else:
                os.environ["LIMIT_GUARD_HOME"] = previous


def _measure(root: str, paths: list) -> int:
    inner = []
    for path in paths:
        payload = read_text(path) or "{}"
        pinned = fixture_now(payload)
        for _ in range(20):
            start = time.perf_counter()
            render(payload, now=pinned)
            inner.append((time.perf_counter() - start) * 1000)
    inner.sort()
    sys.stdout.write(
        "render only     fixtures=%d runs=%d  median=%.2fms  p95=%.2fms\n"
        % (len(paths), len(inner), inner[len(inner) // 2], _percentile(inner, 0.95))
    )

    # Only the selftest forks. A render never does.
    import subprocess

    def timed(payload: str, env: dict | None = None) -> tuple:
        start = time.perf_counter()
        done = subprocess.run(
            [sys.executable, os.path.abspath(__file__)],
            input=payload, capture_output=True, text=True, env=env,
        )
        return (time.perf_counter() - start) * 1000, done.stdout

    payload = read_text(os.path.join(root, "tests", "fixtures", "full.json")) or "{}"
    outer = sorted(timed(payload)[0] for _ in range(30))
    worst = _percentile(outer, 0.95)
    sys.stdout.write(
        "end to end      runs=%d  median=%.1fms  p95=%.1fms  max=%.1fms\n"
        % (len(outer), outer[len(outer) // 2], worst, outer[-1])
    )
    for label, runs in _measure_estimate(timed):
        runs.sort()
        if not runs:
            sys.stderr.write("FAIL: no %s render was measured\n" % label)
            return 1
        p95 = _percentile(runs, 0.95)
        note = ""
        if label == SCAN_LABEL:
            # A render that still reads happens a few times in a session, while
            # the estimate catches up. It is shown and it is not part of the
            # verdict: the verdict is for the render of every keystroke.
            note = "  catch-up only, over budget" if p95 > BUDGET_MS else "  catch-up only"
        else:
            worst = max(worst, p95)
        sys.stdout.write(
            "%-15s runs=%d  median=%.1fms  p95=%.1fms  max=%.1fms%s\n"
            % (label, len(runs), runs[len(runs) // 2], p95, runs[-1], note)
        )
    if worst > BUDGET_MS:
        sys.stderr.write("FAIL: p95 %.1fms exceeds the %.0fms budget\n" % (worst, BUDGET_MS))
        return 1
    sys.stdout.write("OK: p95 within the %.0fms budget\n" % BUDGET_MS)
    return 0


SCAN_LABEL = "estimate scan"


def _measure_estimate(timed) -> list:
    """Time the estimate end to end on a synthetic session.

    The fixtures have no transcript, so they never reach the ledger, and the
    estimate is the slower path. This builds one main and three subagent
    transcripts, 16 MB in all, in a throwaway directory and points
    CLAUDE_CONFIG_DIR at it, so the sidecar lands there too. A render that
    still reads ("+" in the row) and a render that finds nothing new are
    measured apart. The second one counts for the budget.
    """
    import tempfile

    line = json.dumps(
        {
            "type": "assistant",
            "message": {
                "id": "msg_%d",
                "model": "claude-opus-5-5",
                "usage": {"input_tokens": 1000, "output_tokens": 200, "cache_read_input_tokens": 50000},
            },
        },
        separators=(",", ":"),
    )
    filler = json.dumps({"type": "user", "message": {"content": "x" * 20000}})
    scanning, steady, row = [], [], ""
    with tempfile.TemporaryDirectory(prefix="bobby-statusline-selftest-") as tmp:
        session = "selftest-session"
        project = os.path.join(tmp, "projects", "sample")
        agents = os.path.join(project, session, "subagents")
        os.makedirs(agents)
        transcript = os.path.join(project, session + ".jsonl")
        names = [transcript] + [os.path.join(agents, "agent-%d.jsonl" % i) for i in range(3)]
        for n, name in enumerate(names):
            with open(name, "w", encoding="utf-8") as fh:
                for i in range(200):
                    fh.write(filler + "\n" + line % (n * 1000 + i) + "\n")
        env = dict(
            os.environ,
            CLAUDE_CONFIG_DIR=tmp,
            BOBBY_STATUSLINE_COST_SOURCE="estimate",
            BOBBY_STATUSLINE_BILLING="cost",
            NO_COLOR="1",
        )
        payload = json.dumps({"session_id": session, "transcript_path": transcript})
        for _ in range(400):
            ms, row = timed(payload, env)
            if "+" not in row:
                break
            scanning.append(ms)
        for _ in range(20):
            ms, row = timed(payload, env)
            steady.append(ms)
    if "~$14.40 (sub $10.80)" not in row:
        sys.stderr.write("FAIL: the estimate row is wrong: %s\n" % clean(row, 120))
        return [("estimate", [])]
    return [(SCAN_LABEL, scanning), ("estimate idle", steady)]


# --------------------------------------------------------------------------
# catch-up
# --------------------------------------------------------------------------

CATCH_UP_USAGE = """\
usage: bobby-statusline.py catch-up [--days N] [--dry-run]

Adds to the spend record the sessions that no render of this status line saw:
sessions started with claude -p, sessions from before the install, sessions
with another status line. It reads the transcripts under the projects
directory of the Claude configuration directory that changed in the last N
days (default %d, at most %d), prices them like the estimate, and writes one
session file for each. A session that already has a file is left alone.
It opens no connection.
""" % (SPEND_WINDOW_DAYS, SPEND_WINDOW_DAYS + 22)


def _lines(fh):
    """The lines of a binary file, without the newline. A line longer than
    LEDGER_MAX_LINE is skipped, never held."""
    held, size, skip = [], 0, False
    while True:
        chunk = fh.read(LEDGER_CHUNK)
        if not chunk:
            tail = b"".join(held)
            if tail and not skip:
                yield tail
            return
        start = 0
        while True:
            cut = chunk.find(b"\n", start)
            if cut < 0:
                if not skip:
                    held.append(chunk[start:])
                    size += len(chunk) - start
                    if size > LEDGER_MAX_LINE:
                        held, size, skip = [], 0, True
                break
            if not skip and size + cut - start <= LEDGER_MAX_LINE:
                held.append(chunk[start:cut])
                yield b"".join(held)
            held, size, skip = [], 0, False
            start = cut + 1


def scan_session(paths: list, table: dict, fallback_day: str) -> tuple:
    """({day: usd}, unknown) of the transcripts of one session.

    A request counts on the UTC day of its timestamp. The lines that Code Mode
    writes for the tools inside a script (isVirtual, model <synthetic>) are no
    requests and are skipped. A message id counts once per transcript.
    """
    cache = {}

    def threshold(model):
        if model not in cache:
            hit = price_for(model, table)
            cache[model] = hit[0][5][0] if hit and hit[0][5] else None
        return cache[model]

    per_day = {}
    for path in paths:
        ids = {}
        try:
            with os.fdopen(open_regular(path), "rb") as fh:
                for line in _lines(fh):
                    if b'"usage"' not in line or not ASSISTANT_RE.search(line):
                        continue
                    try:
                        obj = json.loads(line)
                    except (ValueError, RecursionError):
                        continue
                    if not isinstance(obj, dict) or obj.get("isVirtual") is True:
                        continue
                    msg = obj.get("message")
                    if isinstance(msg, dict) and msg.get("model") == "<synthetic>":
                        continue
                    stamp = obj.get("timestamp")
                    day = stamp[:10] if isinstance(stamp, str) and DAY_RE.fullmatch(stamp[:10]) else fallback_day
                    entry = per_day.setdefault(day, {"t": {}, "ids": ids})
                    entry["ids"] = ids  # one id map for the whole transcript
                    ledger_count(entry, line, threshold)
        except OSError:
            continue
    out, unknown = {}, False
    for day, entry in per_day.items():
        usd, miss = ledger_cost(entry["t"], table)
        unknown = unknown or miss
        if usd > 0:
            out[day] = min(USD_SANE, usd)
    return out, unknown


def run_catch_up(argv: list) -> int:
    days, dry = SPEND_WINDOW_DAYS, False
    args = argv[2:]
    while args:
        arg = args.pop(0)
        if arg == "--dry-run":
            dry = True
        elif arg == "--days" and args and args[0].isdigit() and 1 <= int(args[0]) <= SPEND_WINDOW_DAYS + 22:
            days = int(args.pop(0))
        else:
            sys.stderr.write(CATCH_UP_USAGE)
            return 2
    now = time.time()
    first = utc_day(now - (days - 1) * 86400)
    since = now - now % 86400 - (days - 1) * 86400
    root = os.path.join(config_home(), "projects")
    if not os.path.isdir(root) or os.path.islink(root):
        sys.stderr.write("no projects directory: %s\n" % root)
        return 1
    if not dry and not _spend_dirs_ok(True):
        sys.stderr.write("the spend directory is not a directory: %s\n" % spend_dir())
        return 1
    table = price_table(load_config().get("prices"))
    added, seen, total, unknown = 0, 0, 0.0, False
    with os.scandir(root) as projects:
        folders = sorted(p.path for p in projects if p.is_dir(follow_symlinks=False))
    for folder in folders:
        try:
            with os.scandir(folder) as it:
                names = sorted(
                    (item.name, item.stat(follow_symlinks=False).st_mtime) for item in it
                    if item.name.endswith(".jsonl") and item.is_file(follow_symlinks=False)
                )
        except OSError:
            continue
        for name, mtime in names:
            session_id = name[: -len(".jsonl")]
            if not SESSION_ID_RE.fullmatch(session_id):
                continue
            if os.path.lexists(os.path.join(spend_dir(), session_id + ".json")):
                seen += 1
                continue
            transcript = os.path.join(folder, name)
            if mtime < since and not os.path.isdir(transcript[: -len(".jsonl")]):
                continue  # old, and no subagents that could be newer
            try:
                keys = ledger_files(transcript, time.time_ns())[0]
            except OSError:
                keys = []
            paths = [transcript] + [_key_path(transcript[: -len(".jsonl")], key) for key in keys]
            # A subagent can write after the main transcript went quiet.
            for path in paths[1:]:
                try:
                    mtime = max(mtime, os.lstat(path).st_mtime)
                except OSError:
                    continue
            if mtime < since:
                continue
            by_day, miss = scan_session(paths, table, utc_day(mtime))
            unknown = unknown or miss
            kept = {day: round(usd, 6) for day, usd in by_day.items() if day >= first}
            if not kept:
                continue
            added += 1
            total += sum(kept.values())
            if dry:
                continue
            rec = {"v": SPEND_SCHEMA, "src": "scan", "last": round(min(USD_SANE, sum(by_day.values())), 6),
                   "days": kept}
            try:
                spend_save(session_id, rec)
                for day in kept:
                    spend_mark(session_id, day)
            except OSError as exc:
                sys.stderr.write("cannot write %s: %s\n" % (session_id, exc))
    if not dry:
        try:
            os.unlink(os.path.join(spend_dir(), SPEND_CACHE))  # the closed days changed
        except OSError:
            pass
    sys.stdout.write(
        "%s %d sessions, ~$%.2f, since %s (UTC). %d sessions already had a record.%s\n"
        % ("would add" if dry else "added", added, total, first, seen,
           " A model with no price counted as zero." if unknown else "")
    )
    if not dry:
        totals = spend_totals(now, load_config()["reset_day"])
        if totals:
            sys.stdout.write("today ~$%.2f, last 7 days ~$%.2f, this period ~$%.2f (from %s)\n"
                             % (totals["today"], totals["week"], totals["month"], totals["start"]))
    return 0


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------


def read_stdin() -> str:
    """The payload. A byte that is not UTF-8 becomes U+FFFD, whatever the locale is."""
    stream = sys.stdin
    try:
        raw = stream.buffer
    except AttributeError:  # a stream of text only
        return stream.read()
    return raw.read().decode("utf-8", "replace")


def emit(text: str) -> None:
    """Write the row. A character that the output cannot encode becomes `?`.

    With an ASCII or Latin-1 output, one such character in a model name would
    otherwise raise, and the whole row would be lost.
    """
    stream = sys.stdout
    try:
        raw, encoding = stream.buffer, stream.encoding
    except AttributeError:  # a stream of text only
        stream.write(text)
        return
    stream.flush()
    raw.write(text.encode(encoding or "utf-8", "replace"))
    raw.flush()


def main(argv: list) -> int:
    arg = argv[1] if len(argv) > 1 else ""
    if arg == "install":
        return run_install()
    if arg == "demo":
        return run_demo(argv)
    if arg == "--selftest":
        return run_selftest()
    if arg == "catch-up":
        return run_catch_up(argv)
    if arg in ("--version", "-V"):
        sys.stdout.write("bobby-statusline %s\n" % VERSION)
        return 0

    try:
        stdin_text = read_stdin()
    except Exception:
        stdin_text = ""
    try:
        emit(render(stdin_text) + "\n")
    except Exception:
        # An empty status line is a small loss. A traceback rendered into the
        # status bar on every keystroke is not.
        sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
