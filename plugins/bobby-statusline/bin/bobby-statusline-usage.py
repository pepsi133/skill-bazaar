#!/usr/bin/env python3
"""bobby-statusline-usage: refresh the cached usage figures from Anthropic's OAuth usage service.

OPT-IN, OFF BY DEFAULT. This is the only file of the plugin that opens a
connection, and it opens one only when the configuration file holds
"oauth_usage": true. The status line never runs this file. It reads the
cache that this file writes, and it opens no connection itself.

  refresh [--force] [--verbose]
      One GET request to https://api.anthropic.com/api/oauth/usage with the
      login token that Claude Code stored, at most once in MIN_INTERVAL_S
      (--force: at most once in FORCE_INTERVAL_S). The answer is cut down to
      a few numbers and written to the cache. Any failure keeps the cached
      figures and is silent: the exit code is 0. --verbose prints one line.
  status
      Prints what the cache holds and when it was fetched. No connection.

The endpoint is undocumented. Its shape comes from open-source clients that
call it, not from Anthropic, and it can change or go away without notice.

The token: read from Claude Code's own credential store only after the
setting was checked: the macOS keychain item that Claude Code writes, else
<config dir>/.credentials.json. It is held in memory for the one request.
It is never written, printed, logged, or sent to another host: a redirect
is refused, so the Authorization header cannot follow one.
"""

from __future__ import annotations

import importlib.util
import json
import os
import stat
import sys
import time

HOST = "api.anthropic.com"
URL = "https://" + HOST + "/api/oauth/usage"
BETA = "oauth-2025-04-20"
TIMEOUT_S = 5  # one connect or one read
TOTAL_S = 10  # the whole request, the name lookup included
SIZE_CAP = 65536
MIN_INTERVAL_S = 300
FORCE_INTERVAL_S = 30
LOCK_STALE_S = 60
CACHE_NAME = "oauth-usage.json"
LOCK_NAME = ".oauth-usage.lock"
CACHE_SCHEMA = 1
KEYCHAIN_SERVICE = "Claude Code-credentials"
TOKEN_MAX = 4096

USAGE = """\
usage: bobby-statusline-usage.py refresh [--force] [--verbose]
       bobby-statusline-usage.py status

Opt-in. Set "oauth_usage": true in the bobby-statusline configuration file
first; without it, this command reads no credential and opens no connection.
"""


class Failed(Exception):
    """A short reason, never with the token in it."""


def load_render():
    """The status line script, for its paths, its safe readers and its writer."""
    here = os.path.dirname(os.path.abspath(__file__))
    spec = importlib.util.spec_from_file_location("bobby_statusline", os.path.join(here, "bobby-statusline.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def enabled(render) -> bool:
    """True only for "oauth_usage": true in the configuration file. No other value."""
    stored = render.read_json(os.path.join(render.config_home(), render.CONFIG_FILE), render.CONFIG_MAX) or {}
    return stored.get("oauth_usage") is True


def state_dir(render) -> str:
    return os.path.join(render.config_home(), "bobby-statusline")


def ensure_dir(folder: str) -> None:
    try:
        os.mkdir(folder, 0o700)
        os.chmod(folder, 0o700)
    except FileExistsError:
        pass
    if not stat.S_ISDIR(os.lstat(folder).st_mode):
        raise Failed("not a directory: %s" % folder)


# --------------------------------------------------------------------------
# The token
# --------------------------------------------------------------------------


def _token_of(text: str, now: float) -> str:
    """The access token of Claude Code's stored login, or Failed."""
    try:
        raw = json.loads(text)
    except (ValueError, RecursionError):
        raise Failed("the credential store holds no JSON")
    oauth = raw.get("claudeAiOauth") if isinstance(raw, dict) else None
    token = oauth.get("accessToken") if isinstance(oauth, dict) else None
    if not isinstance(token, str) or not token or len(token) > TOKEN_MAX:
        raise Failed("no Claude login in the credential store")
    if not all(33 <= ord(ch) < 127 for ch in token):
        raise Failed("the stored token has characters a header cannot carry")
    expires = oauth.get("expiresAt")
    if isinstance(expires, (int, float)) and not isinstance(expires, bool) and expires / 1000 <= now:
        # Claude Code refreshes it on its next request. This file never does.
        raise Failed("the stored login token expired")
    return token


def _keychain_services(render) -> list:
    """The keychain items Claude Code uses: one per configuration directory."""
    import hashlib
    import unicodedata

    raw = os.environ.get("CLAUDE_SECURESTORAGE_CONFIG_DIR", os.environ.get("CLAUDE_CONFIG_DIR", ""))
    if raw:
        digest = hashlib.sha256(unicodedata.normalize("NFC", raw).encode("utf-8")).hexdigest()[:8]
        return ["%s-%s" % (KEYCHAIN_SERVICE, digest)]
    return [KEYCHAIN_SERVICE]


def _keychain(render, now: float):
    """The token from the macOS keychain, or None. Never on another platform.

    An expired login in the keychain is Failed: the file is not tried then,
    because on macOS the keychain is where Claude Code keeps the current one.
    """
    if sys.platform != "darwin":
        return None
    import subprocess

    for service in _keychain_services(render):
        try:
            done = subprocess.run(
                ["/usr/bin/security", "find-generic-password", "-s", service, "-w"],
                capture_output=True, text=True, timeout=3,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        if done.returncode == 0 and done.stdout.strip():
            return _token_of(done.stdout.strip(), now)
    return None


def read_token(render, now: float) -> str:
    token = _keychain(render, now)
    if token:
        return token
    path = os.path.join(render.config_home(), ".credentials.json")
    try:
        with os.fdopen(render.open_regular(path), "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read(SIZE_CAP + 1)
    except OSError:
        raise Failed("no Claude Code credential file")
    if len(text) > SIZE_CAP:
        raise Failed("the credential file is too large")
    return _token_of(text, now)


# --------------------------------------------------------------------------
# The request
# --------------------------------------------------------------------------


def give_up() -> None:
    os._exit(0)  # the request took too long: silent, the cache is unchanged


def fetch(token: str, url: str = URL, context=None) -> bytes:
    """One GET request. The body, or Failed. No redirect is followed.

    url and context exist for the tests, against a listener on 127.0.0.1.
    The command line never sets them. The proxy comes from the environment,
    as for any program of the user; the token then goes through it.
    """
    import http.client
    import ssl
    import threading
    import urllib.error
    import urllib.request

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            raise urllib.error.HTTPError(req.full_url, code, "redirect refused", headers, fp)

    if context is None:
        held = os.environ.pop("SSLKEYLOGFILE", None)  # no key log of this session
        try:
            context = ssl.create_default_context()
        finally:
            if held is not None:
                os.environ["SSLKEYLOGFILE"] = held
        context.keylog_filename = None
    # The limit on the whole request ends the process, so it is armed for the
    # real request only. A test against a local listener passes its own
    # context, and its own timeouts hold it.
    timer = threading.Timer(TOTAL_S, give_up)
    timer.daemon = True
    if url == URL:
        timer.start()
    try:
        opener = urllib.request.build_opener(NoRedirect(), urllib.request.HTTPSHandler(context=context))
        request = urllib.request.Request(url, method="GET", headers={
            "Authorization": "Bearer " + token,
            "anthropic-beta": BETA,
            "Accept": "application/json",
            "User-Agent": "bobby-statusline",
        })
        with opener.open(request, timeout=TIMEOUT_S) as resp:
            body = resp.read(SIZE_CAP + 1)
    except urllib.error.HTTPError as err:
        err.close()
        raise Failed("HTTP %d" % err.code)
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as err:
        raise Failed("request failed: %s" % type(err).__name__)
    finally:
        timer.cancel()
    if len(body) > SIZE_CAP:
        raise Failed("the answer is larger than %d bytes" % SIZE_CAP)
    return body


def _cents(val):
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return None
    return float(val) if 0 <= val <= 10**9 else None  # NaN fails this too


def _pct(val):
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return None
    return float(val) if 0 <= val <= 1000 else None


def parse(body: bytes) -> dict:
    """The few numbers this plugin shows, or Failed. Nothing else is kept."""
    try:
        raw = json.loads(body)
    except (ValueError, RecursionError):
        raise Failed("the answer is not JSON")
    if not isinstance(raw, dict):
        raise Failed("the answer is not an object")
    out = {}
    for key in ("five_hour", "seven_day"):
        win = raw.get(key)
        if isinstance(win, dict) and _pct(win.get("utilization")) is not None:
            out[key] = _pct(win.get("utilization"))
    extra = raw.get("extra_usage")
    if isinstance(extra, dict):
        cur = extra.get("currency")
        out["extra"] = {
            "enabled": extra.get("is_enabled") is True,
            "used_cents": _cents(extra.get("used_credits")),
            "limit_cents": _cents(extra.get("monthly_limit")),
            "pct": _pct(extra.get("utilization")),
            "currency": cur if isinstance(cur, str) and len(cur) == 3 and cur.isalpha() and cur.isupper() else "USD",
        }
    if not out:
        raise Failed("the answer holds none of the expected fields")
    return out


# --------------------------------------------------------------------------
# The cache
# --------------------------------------------------------------------------


def read_cache(render) -> dict:
    raw = render.read_json(os.path.join(state_dir(render), CACHE_NAME), SIZE_CAP)
    if not isinstance(raw, dict) or raw.get("v") != CACHE_SCHEMA:
        return {"v": CACHE_SCHEMA}
    return raw


def write_cache(render, cache: dict) -> None:
    body = json.dumps(cache, separators=(",", ":"), sort_keys=True).encode("utf-8")
    render.atomic_write(state_dir(render), CACHE_NAME, body)


def take_lock(render, now: float) -> bool:
    """One refresh at a time. A lock older than LOCK_STALE_S is from a crash."""
    path = os.path.join(state_dir(render), LOCK_NAME)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    for _ in range(2):
        try:
            os.close(os.open(path, flags, 0o600))
            return True
        except FileExistsError:
            try:
                info = os.lstat(path)
                if now - info.st_mtime < LOCK_STALE_S:
                    return False
                os.unlink(path)
            except OSError:
                return False
    return False


def drop_lock(render) -> None:
    try:
        os.unlink(os.path.join(state_dir(render), LOCK_NAME))
    except OSError:
        pass


def refresh(render, force: bool, now: float, say) -> None:
    """Fetch and cache, or keep the cache. Never raises Failed."""
    try:
        ensure_dir(state_dir(render))
    except (OSError, Failed):
        say("skipped: no state directory")
        return
    cache = read_cache(render)
    tried = cache.get("tried")
    gap = FORCE_INTERVAL_S if force else MIN_INTERVAL_S
    if isinstance(tried, (int, float)) and not isinstance(tried, bool) and 0 <= now - tried < gap:
        say("skipped: the last try was %d s ago" % (now - tried))
        return
    if not take_lock(render, now):
        say("skipped: another refresh runs")
        return
    try:
        # Another refresh can have taken a stale lock at the same moment and
        # finished. Its "tried" is newer than what this one read.
        cache = read_cache(render)
        tried = cache.get("tried")
        if isinstance(tried, (int, float)) and not isinstance(tried, bool) and 0 <= now - tried < gap:
            say("skipped: the last try was %d s ago" % (now - tried))
            return
        cache["tried"] = now
        try:
            write_cache(render, cache)  # before the request: a second caller waits its turn
            data = parse(fetch(read_token(render, now)))
        except Failed as err:
            cache["error"] = str(err)[:80]
            say("kept the cached figures: %s" % cache["error"])
        else:
            cache.update(data=data, ok=now)
            cache.pop("error", None)
            say("refreshed")
        try:
            write_cache(render, cache)
        except OSError:
            say("could not write the cache")
    except OSError:
        say("could not write the cache")
    finally:
        drop_lock(render)


def status(render, now: float, out) -> None:
    cache = read_cache(render)
    ok, data = cache.get("ok"), cache.get("data")
    if not isinstance(ok, (int, float)) or not isinstance(data, dict):
        out.write("no figures cached\n")
    else:
        out.write("fetched %d s ago (unofficial): %s\n" % (now - ok, render.clean(json.dumps(data, sort_keys=True), 400)))
    if cache.get("error"):
        out.write("last try failed: %s\n" % render.clean(cache["error"], 80))


def main(argv: list, out=None) -> int:
    out = out or sys.stdout
    args = argv[1:]
    command = args.pop(0) if args else ""
    flags = set(args)
    if command not in ("refresh", "status") or not flags <= {"--force", "--verbose"} or (command == "status" and flags):
        sys.stderr.write(USAGE)
        return 2
    render = load_render()
    now = time.time()
    if not enabled(render):
        # Nothing read, nothing sent.
        if "--verbose" in flags or command == "status":
            out.write('off: set "oauth_usage": true in %s to turn it on\n'
                      % os.path.join(render.config_home(), render.CONFIG_FILE))
        return 0
    if command == "status":
        status(render, now, out)
        return 0
    verbose = "--verbose" in flags

    def say(text):
        if verbose:
            out.write(text + "\n")

    refresh(render, "--force" in flags, now, say)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
