# limit-guard

Stops a Claude Code session — main agent **and** subagents — from burning past the end of
its 5-hour or 7-day usage window, waits for the reset without spending tokens, and resumes
on its own.

Targets: **Claude Code only.** The hooks, the statusline contract and the `ScheduleWakeup`
tool are all Claude Code surfaces.

## Why it exists

Claude Code ships `autoContinueAtUsageLimit`, which waits in the open session and continues
after a reset. This plugin is independent of it, for two reasons:

1. The built-in reacts to the limit being **hit**. limit-guard stops you at a threshold
   *before* the wall, so the last few percent of the window stay available for the summary
   and for whatever the human wants to do next.
2. The built-in gives up in cases the docs list plainly: repeated hits (it re-arms at most
   twice), and a reset more than 24h out. limit-guard covers those two, because it acts on
   a threshold rather than on a hit and it does not re-arm a limited number of times. It
   does **not** cover the other cases the docs list — `-p`, background and teammate
   sessions — see Limitations.

limit-guard can also **observe** the built-in: it logs every `quota_auto_resume_fired` /
`_stale` / `_disabled` notification to `log.jsonl`. That only yields data when the gate is
not doing its job — pausing at 95% means the built-in never gets to fire — so the log fills
up in exactly the sessions where limit-guard is off, disabled, or has no fresh cache.

## How it works

```
statusline JSON ──> limit-guard-statusline.sh ──> ~/.claude/limit-guard/rate_limits.json
   (rate_limits)          │                                    │
                          └──> inner statusline + badge        │
                                                               v
tool call ────────────> PreToolUse: limit-guard-gate.py <──────┘
                          allow (silence)  |  deny + instructions
```

The statusline command's stdin JSON is the only documented machine-readable source of the
live `rate_limits` percentages ([statusline.md]). A plugin cannot set the main `statusLine`
— only `subagentStatusLine` — so **you install the wrapper by hand**; that is the one manual
step, and without it the guard has no data and stays silent (fail-open).

Decision, evaluated on every tool call:

| Condition | Result |
|---|---|
| No cache, or cache older than `MAX_CACHE_AGE_S` (15 min) | allow — no data is not evidence |
| A window whose `resets_at` is past its plausibility horizon (5h→8h, 7d→8d) | discard that window, keep checking the other |
| `five_hour` ≥ `PAUSE_PCT` (95) | pause until its `resets_at`, auto mode |
| `seven_day` ≥ `PAUSE_PCT`, reset ≤ `MAX_AUTO_WAIT_S` (10h) | pause, auto mode |
| `seven_day` ≥ `PAUSE_PCT`, reset > 10h | pause, **manual** mode |
| Paused, and `now ≥ until` | resume |
| Paused, and a *newer* capture shows the window under `RESUME_PCT` (30) | resume |
| Paused, anything else | deny |

Two overrides sit in front of that table: the global one allows every session, and a
per-session one allows a single session. Both end by themselves. See [Overrides](#overrides).

A window whose `resets_at` has passed counts as 0% — Claude Code drops a window after its
reset, and a stale copy of a full window must not pin the session shut.

**Auto mode** tells the model to write a 3-line summary and then `ScheduleWakeup` with
`delaySeconds = min(3600, until − now + 60)`, waking to run `limit-guard status` first. The
3600s cap means a long wait is a chain of cheap hops rather than one long sleep, and each
hop re-checks reality instead of trusting a timestamp. The deny text carries an explicit
fallback — *if `ScheduleWakeup` is unavailable or errors, write the summary, send one
`PushNotification`, end the turn* — because the tool is documented as internal to the
`/loop` skill and its behaviour outside `/loop` is unverified (see Verified behavior).

**Manual mode** (7-day reset more than 10h out) tells the model *not* to schedule anything:
send one `PushNotification`, write the summary, end the turn. Hourly hops across 30 hours
would cost more than the pause saves. A human runs `limit-guard resume`.

Exempt from the gate, because they are how the model obeys a deny: `ScheduleWakeup`,
`PushNotification`, and any `Bash` command that is *entirely* one of these `limit-guard`
subcommands, bare or run as `${CLAUDE_PLUGIN_ROOT}/bin/limit-guard`: `status`, `selftest`,
`version`, `help`, `off`, `on`, `off --session`, `on --session`. The whole command must
match — anything chained, redirected, or otherwise carrying a shell metacharacter is denied
like any other tool call. `limit-guard resume` is deliberately **not** exempt.

## Overrides

A paused session stays paused until the window resets. When the user wants to go on
anyway, there are two overrides, and they differ in scope:

| Command | Scope | Ends |
|---|---|---|
| `limit-guard off --session` | the Claude Code session that runs it; every other session stays paused | with the pause it was taken in: at that pause's reset, or as soon as that pause ends early (a later pause needs a new yes). Taken with no pause, at the 5-hour reset, or after 5 hours without one. Early with `limit-guard on --session` |
| `limit-guard off` | every session on this machine | by the same rule: with the pause it was taken in, or, taken with no pause, at the 5-hour reset, or after 5 hours without one. In every case no later than `OVERRIDE_MAX_DAYS` days after it was set (default 7). Early with `limit-guard on` |

**The rule: a session runs either override only after the user has explicitly confirmed
that scope in this session, for this pause, and then tells the user which scope it
used.** A confirmation covers the current pause only: a yes given for an earlier pause
does not count. Without that
confirmation it runs neither. The rule is in the skill's core text and in every deny
message, which names both commands with their scopes and tells the model what to ask. A
paused model can therefore act on the user's answer: the exact commands above pass the
gate while paused.

The gate cannot see the conversation, so it cannot check that the user confirmed. The rule
is an instruction to the model, not a mechanism, and nothing in the plugin answers it
automatically. You can always run `limit-guard off` yourself in a terminal;
`--session` needs the session's id, so it runs inside that session.

**How a session is identified.** The gate reads `session_id` from its `PreToolUse` hook
input ([hooks.md]). The CLI reads `CLAUDE_CODE_SESSION_ID`, which Claude Code sets in Bash
tool subprocesses; [env-vars.md] documents that it matches the hook input's `session_id`
and changes on `/clear`. So `limit-guard off --session`, run by the session's own Bash
tool, writes `sessions/<session_id>.json`, and the gate finds that file for the same
session's tool calls and for no other session's. The gate takes the id from the hook
input only; a hook input without `session_id` gets no session override. A session id that is not a plain
`[A-Za-z0-9_-]` string is refused, so it cannot name a file outside `sessions/`. Outside
Claude Code, with no `CLAUDE_CODE_SESSION_ID`, `--session` exits 1 and changes nothing.
After `/clear` the session has a new id and the override no longer applies, which errs on
the side of the pause.

**A planted or edited session file does not open the gate.** The gate fails open on its
own errors, but not here: a symlinked, unreadable or non-regular session file, or a
symlinked `sessions/`, counts as no override, and the pause holds. An expiry more than
eight days out (from now, or from when the override was set) is ignored, and so is a file
with a number that is not finite.

**The global override ends by itself.** `limit-guard off` stores when it was set, when it
ends, and the pause it was taken in. The gate applies the session rule to it, and a hard
cap on top: `OVERRIDE_MAX_DAYS` days after it was set (default 7; a value above 8 counts
as 8). An override that has ended is no override, and the pause applies. Before 0.4.0 the
global override lasted until `limit-guard on`.

`limit-guard off` in a pause ties the override to that pause by the pause's start time
(`since`). When `state.json` records an active pause with no usable `since` (missing,
zero, negative, NaN, infinite or out of range for the clock), `off` refuses, writes
nothing and exits 1. `off --session` applies the same test. The message names the field
and says that the user can clear the pause with `limit-guard resume` in a terminal. A
pause whose `until` is unusable counts as no pause, as it does in the gate.

**`off` decides before it writes.** `off` builds the content of the file in memory and
passes it through the functions that the gate uses to read and to test an override, with
the state and the configuration that `off` itself sees. If the gate would not honour the
override, `off` writes no override, leaves a file that is already there as it is, prints
the reason and exits 1. The global `off` prints "override set" only for an override that
applies. `off --session` has no such test (see Limitations). Two configurations give
this refusal: a `MAX_SEVEN_DAY_HORIZON_S` of zero or below, which disables every
override, global and per session, and a cap so small that the override would end at
once. The cap comes from `OVERRIDE_MAX_DAYS` and from a positive
`MAX_SEVEN_DAY_HORIZON_S`, and it counts from the whole second in which the override is
set. With a cap below one second, `off` refuses when that end is already past.
Otherwise it prints "override set" for an override that ends within the same second.
A refusal that begins with "limit-guard: off refused" or "limit-guard: off --session
refused" ends with the statement that the command set no override, and that a new run
needs a new confirmation from the user. A `state.json`, `config.json` or
`rate_limits.json` that is not a regular file gives such a refusal too, in both scopes,
and so does a `config.json` that is a symlink or cannot be opened. These texts stop
`off` too and do not end with it: the two symlink refusals ("state dir is a symlink,
refusing" and "override is a symlink, refusing"), a text that begins with "off failed" or
"off --session failed", the text of `off --session` for a missing session id, and a usage
error.

**Set the keys that bound an override in `config.json`.** These are `OVERRIDE_MAX_DAYS`,
`MAX_FIVE_HOUR_HORIZON_S` and `MAX_SEVEN_DAY_HORIZON_S`. The hook and a terminal then
read the same values. A smaller value that only the hook's environment holds is unknown
to `off` in a terminal. The gate then ends an override tied to a pause at its own,
smaller cap, sooner than `off` printed. For an override tied to no pause, `off` can
write an end past the gate's limit, and the gate refuses that file as implausible.

**Only `limit-guard off` and `limit-guard on` change the `override` file.** The gate and
`limit-guard status` read it and never write, rename or remove it. The gate logs an
ignored file with the reason (`cap`, `time`, `pause_ended`, `horizon`, `not_yet_valid`)
or with the error; Security posture says when a repeated line is suppressed.
`limit-guard status` reports a file that has expired, ended with its pause, is malformed
or is ignored for another reason, and names `limit-guard on` as the command that removes
it. `limit-guard on` refuses a symlinked file and a symlinked state directory, and cannot
remove a directory; `status` then says that instead, for an active override too.
`limit-guard off` replaces the file.

**Two forms of the file are valid.** The new form holds `set_at`, `until` and
`pause_since`, all finite numbers. The old form is what an older version wrote: a
zero-length file, or an object whose only time field is a finite `set_at`. It holds no
end time. It stays valid after an upgrade and ends at the cap, counted from its `set_at`,
or from the file's modification time when the file is empty. Every other content is
malformed and never opens the gate: text that is not JSON, JSON that is not an object,
bytes other than JSON whitespace after the object, an unusable `set_at`, more than 4096
bytes.

The hardening of the session file applies to `override` too. A symlinked, unreadable or
non-regular file is no override. Nor is a new-form file whose end lies further out than
`limit-guard off` writes: more than eight days after its set time when it is tied to a
pause, and more than the five-hour horizon after it when it is tied to none. That horizon
is `MAX_FIVE_HOUR_HORIZON_S` or five hours, whichever is longer, and never more than the
cap. The pause holds.

A file whose set time lies more than five minutes ahead of the clock is ignored until
the clock is within five minutes of that time, and counts from then on. See Limitations.

**Concurrency.** Each session writes only its own file, and every write is a temp file
plus a rename in the same directory, so sessions that set overrides at the same time
cannot tear or lose each other's. `limit-guard status` removes session files that are
invalid or that expired more than an hour ago.

`limit-guard status` shows both scopes: `override (global): ACTIVE until <time> …`, `off`, or
`off — the override file …` with the reason for a file that does not apply; one
`override (session): <id> until <time>` line per live session override, and, inside a
session, a `this session: <id> — allowed …` or `— no override; the pause applies` line.

## Install

1. Register the marketplace once, then enable the plugin:

   ```
   /plugin marketplace add /path/to/skill-bazaar
   /plugin install limit-guard@skill-bazaar
   ```

2. Add the statusline wrapper to `~/.claude/settings.json` **by hand** (the plugin will not
   edit your settings, and `limit-guard install` only prints this):

   ```json
   {
     "statusLine": {
       "type": "command",
       "command": "bash /path/to/skill-bazaar/plugins/limit-guard/hooks/limit-guard-statusline.sh"
     }
   }
   ```

   **The path must be literal.** `settings.json` is JSON, not shell: it expands no globs and
   no `~`, so a `*` or a tilde in that string is a path that does not exist and a statusline
   that silently does nothing. Point it at a clone of this repo (stable across plugin
   updates) or at the resolved plugin-cache path — `limit-guard install` prints the exact
   string for your machine. If you use the cache path, note that
   `${CLAUDE_PLUGIN_ROOT}` changes when the plugin updates, so re-run `limit-guard install`
   and re-paste after an upgrade.

   **Already have a statusline?** Keep it — chaining is **opt-in**, and the wrapper never
   executes anything you have not named. Set `LIMIT_GUARD_INNER` to its command and the
   wrapper prints its output and appends the badge.

   `statusLine` has no `env` field, but its `command` runs in a shell ([statusline.md]), so
   set the variable inline in the same string:

   ```json
   {
     "statusLine": {
       "type": "command",
       "command": "LIMIT_GUARD_INNER='bash /path/to/caveman/hooks/caveman-statusline.sh' bash /path/to/skill-bazaar/plugins/limit-guard/hooks/limit-guard-statusline.sh"
     }
   }
   ```

   The example chains the caveman statusline. caveman is not part of this marketplace. Get
   it from upstream (<https://github.com/JuliusBrussee/caveman>) and point at a clone of that repo.

   Point it at a stable path you control — a clone of this repo, or your own script. Not at
   `~/.claude/plugins/cache/...`: that path moves on every plugin update, and pointing a
   statusline at an auto-updating cache means executing whatever landed there this morning.

   The value is split on whitespace and run as an argv vector — never through a shell — so
   metacharacters in it are inert and **paths containing spaces are not supported**; wrap
   anything more elaborate in your own script and point at that. The inner statusline runs
   *after* the capture and under a 5-second `timeout`, so a slow or hung one costs you its
   own output, never the rate-limit data the gate depends on. `LIMIT_GUARD_INNER=none` is
   accepted as an explicit "no chaining" and is the same as leaving it unset.

3. Verify:

   ```
   limit-guard selftest
   limit-guard status
   ```

   While the gate has no usable capture, `limit-guard status` prints a line that starts
   with `blind:`. See [CLI](#cli).

## Requirements

- **`python3` on `PATH`.** The hooks in `hooks/hooks.json` invoke `python3` by name.
  Claude Code substitutes only its own `${CLAUDE_*}` variables in a hook command, so
  `LIMIT_GUARD_PYTHON` — which the CLI and the statusline wrapper do honour — cannot be
  used there. If your `python3` lives somewhere unusual, edit the three `command` strings
  in `hooks/hooks.json`. Python 3.9+, stdlib only, no third-party packages.
- **bash 5** for the wrapper and the CLI.
- **The deny protocol assumes `limit-guard` is on `PATH`.** Claude Code adds a plugin's
  `bin/` to the Bash tool's `PATH` while the plugin is enabled, which is what makes the
  `limit-guard status` instruction in the deny text runnable. Two consequences: the deny
  text is only actionable while the plugin is enabled, and **a plugin with a `bin/`
  directory cannot be distributed through claude.ai org settings** ([plugins-reference.md]).
  Marketplace and local installs are unaffected.

## Configuration

Every threshold is settable by environment variable (`LIMIT_GUARD_<KEY>`) or by
`~/.claude/limit-guard/config.json`. The file overrides the defaults below, and the
environment overrides the file. The default `PAUSE_PCT` of 95 leaves a margin before the
hard limit for anyone who has no config file. To pause later, at 99%, write:

```json
{"PAUSE_PCT": 99}
```

`limit-guard status` prints the thresholds in force.

A value that cannot be read as a number is skipped, for every key: text, a list, an
integer too large for a float. `log.jsonl` gets a `config_bad_value` line with the key,
the source, the type of the value and the reason, and never the value. The lower source
stays in force: a bad environment value leaves the value of the file, and a bad file
value leaves the default. `null` and an empty string count as not set and write no line.

NaN, Infinity and -Infinity are bad values for every key and write the same line, with
the reason `not_finite` (`not_positive` for `OVERRIDE_MAX_DAYS` of NaN or -Infinity).
They are skipped too, except where the default would allow a call that the value denies.
The table names each value that stays in force. "The lower source" there is the value of
the file for a bad environment value, and the default for a bad file value.

| Key | Default | Meaning |
|---|---|---|
| `PAUSE_PCT` | 95 | pause at or above this used-percentage. -Infinity stays in force: every window that the capture holds pauses, whatever its percentage, except one that is ignored for its reset time. An absent window never pauses, also at zero or below. With -Infinity, `RESUME_PCT` counts as -Infinity too, so no percentage ends a pause. After the reset of a window, the gate can deny and allow calls in turn until a new capture arrives. With a finite value below `RESUME_PCT`, a usage between the two starts a pause and a fresh capture ends it, so the gate can deny and allow calls in turn |
| `RESUME_PCT` | 30 | resume early once a fresh capture is below this. NaN and -Infinity stay in force: no capture ends a pause early |
| `MAX_AUTO_WAIT_S` | 36000 | 7-day resets further out than this go to manual mode |
| `MAX_CACHE_AGE_S` | 900 | a capture older than this counts as no data. NaN and Infinity stay in force: no capture is too old |
| `MAX_FIVE_HOUR_HORIZON_S` | 28800 | a 5h window resetting further out than this is ignored as implausible. Infinity stays in force for windows: no reset time that the clock accepts is too far out. With NaN and -Infinity, the lower source limits the windows. While one of the three is the last value read, `off` and `off --session` with no pause active write an override of at most 5 hours. The gate then refuses a new-form global override that is tied to no pause and claims more |
| `MAX_SEVEN_DAY_HORIZON_S` | 691200 | a 7d window resetting further out than this is ignored as implausible. No override ends further out than this either. Zero or below switches the 7-day window off and disables every override. Infinity stays in force for windows, and the lower source limits the overrides. -Infinity still disables every override, and the lower source limits the windows. With NaN, the lower source limits both |
| `WAKE_CAP_S` | 3600 | cap on a single `ScheduleWakeup` hop |
| `WAKE_PAD_S` | 60 | wake this long after the reset |
| `OVERRIDE_MAX_DAYS` | 7 | the global override ends this many days after it was set, at the latest. A value above 8 counts as 8. A boolean, zero, a negative value, NaN and Infinity are skipped like a value that is not a number (see above). A tiny positive value is accepted, and `limit-guard off` then refuses because the override would end at once. `MAX_SEVEN_DAY_HORIZON_S` bounds the cap too |
| `DISABLED` | 0 | `1` turns the gate off entirely |
| `UNICODE` | 0 | `1` draws the badge with `↻`, `⏸`, and `→`. Off by default: those glyphs are ambiguous-width, and some terminals paint them over the next character. ASCII is `5h 24% >14:05` and `[PAUSED >14:05]` |

Also: `LIMIT_GUARD_HOME` (state directory), `LIMIT_GUARD_PYTHON`, `LIMIT_GUARD_INNER`,
`NO_COLOR` / `LIMIT_GUARD_NO_COLOR`.

`limit-guard off` writes the global override file, which makes the gate allow every
session and log that it did, until the override ends; `limit-guard on` removes it. Both
overrides are described in [Overrides](#overrides).

## CLI

| Command | Does |
|---|---|
| `limit-guard status` | one-line status, raw per-window numbers, cache age, thresholds, overrides. Prints a `blind:` line when the gate cannot start a pause and no pause is active: no capture exists, the last one is older than both `MAX_CACHE_AGE_S` and one wake hop (`WAKE_CAP_S` + `WAKE_PAD_S`), or a fresh one holds neither usage window. A capture between those two ages shows as `(STALE)` on the cache line and gets no `blind:` line. A capture stamped in the future counts as fresh. The line is a statement, not an instruction. Reports an `override` file that does not apply and changes nothing at the global `override` path; it removes session override files that are invalid or expired more than an hour ago. Always exits 0 — the model is told to run it on every wake, and a non-zero exit reads there as a failed command. |
| `limit-guard resume` | clear a pause. **Not exempt from the gate**: this is the human's escape hatch, and a paused model that could run it would have no pause. |
| `limit-guard off` / `on` | set / clear the **global** override: every session on this machine. `off` prints when it ends, or refuses with exit 1 and the reason (see [Overrides](#overrides)). `on` also removes an expired or ignored `override` file |
| `limit-guard off --session` / `on --session` | set / clear the override for **this session only**; needs `CLAUDE_CODE_SESSION_ID`, so it runs inside a Claude Code session. `off --session` refuses the same pause that `off` refuses |
| `limit-guard install` | print the settings.json snippet — edits nothing |
| `limit-guard selftest` | run the decision function over built-in fixtures; touches no state |

## Public contract for other status lines

`hooks/limit-guard-gate.py` exposes one function another status line may import and call in
its own process, rather than paying for a second `python3` start:

```python
capture(stdin_text: str) -> tuple | None
```

It writes `rate_limits.json`, unpauses a window whose reset time has passed, saves
`state.json`, and rewrites `status.md`. It prints nothing and never raises. It returns
`(cache, state, now)`, or `None` when the capture could not complete.

`run_capture()` keeps its previous behavior: it calls `capture()` and then prints the badge.
The `--capture` command line is unchanged, so a user running limit-guard alone sees no
difference.

`bobby-statusline` in this marketplace is the first caller. Renaming or changing the
signature of `capture()` breaks it, and a test on that side fails when it does. Added in
0.2.0.

## State

`~/.claude/limit-guard/`, every file mode 0600, every write atomic (tmp + rename), every
path refused if it is a symlink. One exception: a symlinked state directory that
`LIMIT_GUARD_HOME` names with a trailing `/` or `/.` (see Limitations).

| File | Contents |
|---|---|
| `rate_limits.json` | last statusline capture: `captured_at`, `rate_limits` (per window: `used_percentage`, `resets_at`), `context_window`, `model`, `version` |
| `state.json` | `paused`, `since`, `until`, `window`, `manual`, `notified`, `pct`, `reason` |
| `status.md` | one human-readable line, rewritten on every state change and every statusline run |
| `log.jsonl` | one JSON line per transition, override, error, and quota notification |
| `config.json` | optional overrides (you create it) |
| `override` | global override: `set_at`, `until`, `pause_since` (the pause it was taken in, 0 for none). A file of an older version is zero-length or holds only `set_at`. Only `off` and `on` change it |
| `sessions/<session_id>.json` | per-session override: `session_id`, `set_at`, `until`, `pause_since` (the pause it was taken in, 0 for none) |

## Security posture

- The gate **fails open**. Corrupt JSON, a symlinked state file, an unreadable directory, a
  missing interpreter — every one of them logs a line and lets the tool call through. A
  guard that bricks a session is worse than no guard.
- **A file that is not a regular file never blocks the gate or the CLI.** With a FIFO, a
  socket, a device or a directory at `state.json`, `config.json` or `rate_limits.json`,
  the gate decides as it does for that file with corrupt content: no stored pause, the
  defaults, or no capture. `log.jsonl` gets a `file_not_regular` line that names the
  file, by the rule for standing conditions below. `off` and `off --session` refuse
  instead, name the file, write no override and exit 1. `status` names each such file,
  and `resume` names `state.json`. With such a `state.json`, the first line of `status`
  says `unknown` in place of `running`, because the pause state is unknown. A symlink is
  refused as before. `status` names a `config.json` that is a symlink or does not open,
  with the reason that `off` gives.
- **A directory at `state.json` keeps the gate from saving a pause.** The gate then takes
  the pause again from the capture on every call. Each denial asks for the one
  `PushNotification` of a manual pause again, because the gate cannot record that it was
  sent, and each denial can write a `paused_*` line to `log.jsonl`. The user must remove
  the directory: `resume` cannot clear such a pause.
- "Allow" is *silence*, never `permissionDecision: "allow"`. An explicit allow would
  override your own permission rules; the gate has no business doing that.
- The statusline wrapper cannot fail: fallible steps run in `set -euo pipefail` subshells
  whose failure is swallowed, and it always `exit 0`. The worst case is a missing badge.
- Nothing read from disk reaches the terminal without control bytes stripped and length
  capped — the same reasoning as caveman's statusline: a local attacker who can plant a
  file should not be able to render ANSI escapes into your status bar on every keystroke.
- Nothing edits `settings.json`. `install` prints.
- **The deny text is built only from fixed labels and computed numbers.**
  `permissionDecisionReason` goes straight into the model's context, and the state file is
  writable by anything that can write your home directory — the same threat model that
  motivates the symlink refusals. An unrecognised `window` value renders as `usage`, never
  as its own contents, so the state file is not a prompt-injection channel.
- **The `limit-guard` exemption matches the whole command, not its first word.** Anything
  carrying a shell metacharacter is not exempt, so `limit-guard status; <anything>` is
  denied like any other tool call during a pause.
- **Exactly two spellings are exempt**: the bare name (Claude Code puts the plugin's `bin/`
  on the Bash tool's `PATH`) and the absolute `${CLAUDE_PLUGIN_ROOT}/bin/limit-guard`. A
  path-prefix pattern would exempt *any* executable named `limit-guard` anywhere on the
  disk, so `/tmp/evil/limit-guard status` would buy a bypass to whoever can drop a file.
- **`resume` is deliberately not exempt, and the deny text does not name it.**
  `permissionDecisionReason` goes straight into the model's context, and `resume` clears
  the pause for every session.
- **`off` and `on`, in both scopes, are exempt since 0.3.0**, so a paused session can carry
  out an override the user confirmed. The deny text names them together with the rule that
  the model runs one only on the user's explicit confirmation of that scope. This is a
  trade: a model that ignores the rule can now lift its own pause, where before 0.3.0 the
  gate stopped it. The scope a session can give itself without touching others is
  `--session`.
- **The global override ends by itself.** It ends with the pause it was taken in, and
  never later than `OVERRIDE_MAX_DAYS` days after it was set. A forgotten `limit-guard off`
  cannot switch the guard off for good. A symlinked, non-regular, unreadable or malformed
  `override` file never opens the gate. Neither the gate nor `status` writes to that file.
- **A stored pause with an unusable time is handled, not raised.** Unusable means NaN,
  infinite or out of range for the clock. An unusable `until` does not hold the pause:
  the tool call goes through, the pause is cleared, and the cache decides from the next
  call on. An unusable `since` next to a usable `until` holds the pause until `until`:
  no capture ends it early, and `off` refuses because no override can be tied to it. In
  both cases `log.jsonl` gets one `state_bad_value` line, and `limit-guard status` prints
  all of its lines and names the field. A `since` that is missing, zero, negative or not
  a number is not unusable in this sense. It reads as no start time, as in 0.3.0: the
  pause holds until `until`, every capture counts as newer than the pause, so a capture
  below `RESUME_PCT` can end it early, and no line is logged.
- **A number in the capture that is not finite never lifts a pause.** A window with such a
  reset time, or with one that is out of range for the clock, counts as absent. A
  percentage of NaN or -Infinity never ends a pause, and it starts one only at a
  `PAUSE_PCT` of -Infinity. A percentage of Infinity counts as over the threshold. A
  `captured_at` that is not finite is never newer than a pause, so the capture cannot end
  one early. With -Infinity the capture is older than every finite `MAX_CACHE_AGE_S`. With
  NaN or Infinity it is never too old, so it can start a pause. `log.jsonl` gets a
  `cache_bad_value` line with the names of the fields, by the rule for standing
  conditions below.
- **A window claiming to reset absurdly far out is ignored** — more than eight hours for
  `five_hour`, more than eight days for `seven_day`. A corrupt or planted cache should not
  be able to pin a session behind an unbounded wakeup chain, or behind a manual pause that
  only a human can lift.
- **Chaining to another statusline is opt-in.** With `LIMIT_GUARD_INNER` unset the wrapper
  executes nothing but its own capture. It never discovers a script to run, and it never
  runs one out of an auto-updating plugin cache.
- **The cache stores only the fields the plugin reads, nested ones included.** Five keys at
  the top (`captured_at`, `rate_limits`, `context_window`, `model`, `version`), and inside
  `rate_limits` only `used_percentage` and `resets_at` per window, at most eight windows.
  The statusline payload also carries `cwd`, `transcript_path`, session ids and repo/PR
  metadata; none of it is kept. The cache is read back and rendered into the status bar, so
  "only what we read" has to hold for the nested objects too.
- `log.jsonl` suppresses consecutive identical events and rotates to `log.jsonl.1` at 1 MB,
  so a standing override or a persistent error cannot fill the disk one tool call at a
  time. A standing condition (an ignored override, a bad config, state or capture value, a
  file that is not a regular file) is not written again while its line is the most recent
  one of its family in the last 4 KB of the log. The families are the global override, each
  configuration key per source, the stored pause, the numbers of the capture, and each file
  that is not a regular file. So such a line cannot alternate with another repeating event,
  it is written again after 4 KB of other lines, and a condition that returns after another
  event of its family is logged again. An `override_expired` or `override_not_yet_valid`
  line carries the set time of the file (`set_at`), a validated number. For a zero-length
  file that is its modification time. The log is opened only when `log.jsonl` is a regular
  file or absent, without following a link and without waiting. With a FIFO, a directory or
  a symlink at that path the line is dropped, and the gate decides as usual.
- `LIMIT_GUARD_INNER` is executed as an argv vector, never `bash -c`. An environment
  variable should not be an arbitrary-command surface.

## Limitations — read these before trusting it

- **`rate_limits` only exists for claude.ai Pro/Max sessions, and only after the first API
  response.** The first turn of every session is unguarded. This is a property of the data
  source, not a bug here.
- **The data is only as fresh as the last statusline render.** Claude Code re-runs the
  statusline on each new assistant message, on `/compact`, on permission-mode changes, on a
  `refreshInterval` timer, and when a rate-limit window's `resets_at` passes. A long
  single tool call sees a slightly stale number — hence a 95% threshold rather than 99%.
- **Without the manual `statusLine` step, the plugin does nothing.** By design: no data,
  no pause. `limit-guard status` says so in a `blind:` line. The line names two causes
  that it cannot tell apart: the wrapper is not configured, or this session renders no
  status line. A capture older than `MAX_CACHE_AGE_S` but younger than one wake hop
  leaves the gate without data too, and `status` shows that only as `(STALE)`. No hook
  says it, and nothing says it at session start.
- **No statusline means no guard — so `-p`, background and teammate sessions are
  uncovered.** The gate's only data source is the JSON Claude Code pipes to
  `statusLine.command`. A session that renders no statusline produces no capture, the cache
  goes stale within `MAX_CACHE_AGE_S`, and the gate fails open. These are cases the
  built-in `autoContinueAtUsageLimit` also gives up on, and limit-guard does not rescue
  them. Nothing here catches you there.
- **The `quota_auto_resume_*` log is evidence only when the gate is not working.** If
  limit-guard pauses you at 95%, the built-in never reaches its trigger and never fires a
  notification. Those log lines therefore appear only while the gate is off (`limit-guard
  off`), `DISABLED=1`, or blind for want of a fresh capture.
- The `spend_limit` window is captured and shown in `status`, but is not a pause trigger.
- **The override rule is not enforced by code.** The gate cannot see whether the user
  confirmed a scope; it relies on the model following the deny text and the skill.
- **The override files are not authenticated.** Whatever can write the state directory can
  write an override. A new-form `override` is held to what `limit-guard off` writes. An
  old-form one ends at the cap, but the cap of a zero-length file counts from the file's
  modification time, and any process of the user can reset that time.
- **An `override` with a set time in the future comes alive later.** The gate ignores it
  until the clock is within five minutes of that time. It writes nothing, so it cannot
  retire the file. `limit-guard off` run while the clock is ahead, followed by a clock
  correction, produces this case. `limit-guard status` reports such a file, and
  `limit-guard on` removes it.
- **`off` checks an override with the configuration that it sees.** A key that only the
  hook's environment holds is not part of that check. Keep the keys in `config.json`.
- **An integer too large for a float in the environment converts to an infinity.** The
  reason in its log line is then `not_finite`, or `not_positive` for a negative one in
  `OVERRIDE_MAX_DAYS`. For a JSON integer in `config.json` the
  reason is `too_large`, and the value is always skipped. A string of digits there gives
  `not_finite`, as in the environment.
- **`off --session` does not test its override before it writes.** With a
  `MAX_SEVEN_DAY_HORIZON_S` shorter than the time left in the pause, it prints "override
  set" for an override that the gate ignores, as in 0.3.0. The global `off` works in
  that configuration.
- **A symlinked state directory is refused only under its plain name.** With the plain
  name in `LIMIT_GUARD_HOME`, the gate cannot save a pause and fails open, and `off`,
  `on` and `resume` refuse. With a trailing `/`, the gate and `resume` work in the
  directory behind the link, and `off` and `on` still refuse. With a trailing `/.`,
  every command works in that directory.
- Wake turns are billed. A chain of hourly hops across a long wait costs real tokens, just
  far less than continuing to work would.

## Open questions

None of these blocks use. Each is a thing to settle with evidence rather than an argument.

- **`MAX_CACHE_AGE_S = 900` is a guess.** No documented number says how often the statusline
  re-renders during a long tool call, so the staleness cutoff was picked, not measured.
  Re-tune it once a real session has produced a `log.jsonl`.
- **A composite statusline could absorb this wrapper.** Until one exists,
  `limit-guard-statusline.sh` is what you put in `statusLine.command`, and chaining is how
  anything else gets a look at the JSON.
- **No real pause and auto-resume has been observed yet**, and no `quota_auto_resume_*`
  line in `log.jsonl`. That line is what would settle whether `autoContinueAtUsageLimit`
  fires at all. See Limitations for why it only appears while the gate is off or blind.

## Verified behavior

Claims checked against the Claude Code docs or pinned by the test suite. Harnesses change:
re-check the documents in References before you trust a claim on a newer version.

**Hook and plugin schema.** The `PreToolUse` denial shape is
`hookSpecificOutput: {hookEventName, permissionDecision: "deny", permissionDecisionReason}`
([hooks.md]). The plugin `hooks/hooks.json` shape and the `${CLAUDE_PLUGIN_ROOT}`
substitution match [plugins-reference.md]. The default `command` hook timeout is 600s. This
plugin sets 10s, which is generous: the gate is one stdlib Python process that reads two
small files.

**A `PreToolUse` deny reaches subagent tool calls: documented, not observed live.**
[hooks.md] states: *"Hooks from settings files, managed policy settings, and plugins also
run inside subagents. When a subagent calls a tool, tool events such as `PreToolUse` and
`PostToolUse` fire the same configured hooks as in the main conversation, and the input
carries the `agent_id` and `agent_type` common input fields that identify the subagent."*
The gate logs `agent_type` on every transition, so `log.jsonl` answers the question the
first time a subagent trips it (`tests/test_gate.py::test_subagent_fields_are_logged` covers
the logging path). To observe it live, about two minutes:

1. `limit-guard off` (so a mistake cannot strand you), then enable the plugin.
2. Write a fake capture that forces a pause a few minutes out:
   ```bash
   python3 - <<'EOF'
   import json, time, os
   d = os.path.expanduser("~/.claude/limit-guard"); os.makedirs(d, mode=0o700, exist_ok=True)
   p = os.path.join(d, "rate_limits.json")
   json.dump({"captured_at": int(time.time()),
              "rate_limits": {"five_hour": {"used_percentage": 99,
                                            "resets_at": time.time() + 300}}}, open(p, "w"))
   os.chmod(p, 0o600)
   EOF
   ```
3. `limit-guard on`, then ask the main session to spawn a trivial subagent that reads one
   file (`Explore` will do).
4. Expected if the docs hold: the subagent's `Read` is denied with the limit-guard reason,
   and `~/.claude/limit-guard/log.jsonl` gains a line whose `agent_type` names the subagent.
5. Clean up: `limit-guard resume` and delete `~/.claude/limit-guard/rate_limits.json`.

**`ScheduleWakeup` outside `/loop`: not observed live. This is the load-bearing uncertainty
in auto mode.** The tool is present in an interactive session's toolset with `delaySeconds`
(clamped 60–3600) and `prompt` fields. [scheduled-tasks.md] describes it as the mechanism
behind the `/loop` skill and does not document a direct call from an ordinary turn. Whether
a wakeup scheduled from a plain denied turn fires is not verified. Auto-resume therefore
carries an UNCONFIRMED-LIVE label until someone watches one fire.

The design does not depend on it being reliable. If the call is unavailable or errors, the
deny text tells the model to fall back to the manual path — one `PushNotification`, a
written summary, end of turn. The worst case of a wakeup that never fires is the manual
case: a paused session with a summary written, waiting for a human. That is the outcome
without this plugin, minus the summary.

**Statusline re-run at `resets_at`: documented, not observed live.** [statusline.md] lists
"a rate-limit window in the data your script last received reaches its `resets_at` time"
among the refresh triggers, which is what makes a pause lift without a tool call. It cannot
be forced in a test. As a safety net the gate also unpauses on `now ≥ until` on the next
tool call, so a missed refresh delays the badge, not the resume.

**Test suite.** 207 tests, `python3 -m unittest discover -s plugins/limit-guard/tests`, no
network, every test against a throwaway `HOME` / `CLAUDE_CONFIG_DIR`. Covers all decision
branches, the deny text, exemptions, corrupt and symlinked state, files that are not
regular files, numbers that are not finite, fail-open, file modes, the badge,
inner-statusline chaining, the CLI, and both override scopes (session isolation, expiry,
the end and the cap of the global override, planted override files, status output,
concurrent writers). Runs in about 75s. One test waits on a
deliberately hung inner statusline and skips itself where coreutils `timeout` is missing.

**`statusLine` settings shape.** `statusLine` accepts `type`, `command`, `padding`,
`refreshInterval` and `hideVimModeIndicator` — there is **no `env` field**. Its `command`
"runs in a shell" ([statusline.md]), which is why `LIMIT_GUARD_INNER=... bash
.../limit-guard-statusline.sh` in the one `command` string is the documented way to chain.

**Properties pinned by tests.** Each of these has a test that fails if it regresses:

- `resume` is not an exempt subcommand, and the deny text does not name it.
- A per-session override allows only the session whose id wrote it; other sessions and a
  hook input with no id stay paused. It expires with the pause it was taken in, does not
  carry into a later pause, and `on --session` ends it.
- A symlinked, unreadable, FIFO or far-future session file is no override: the pause holds.
- A global override ends with the pause it was taken in: at that pause's reset, or when
  that pause ends early. It does not carry into a later pause.
- A global override never outlasts `OVERRIDE_MAX_DAYS` after its set time, whatever the
  file says. A configured value above 8 days is clamped to 8. A boolean, zero or a
  negative value is skipped with one `config_bad_value` line.
- A configuration value that cannot be converted, a 400-digit integer in `config.json`
  included, is a bad value for every key. The gate does not fail open on it, and `status`
  and `off` work.
- An `override` file of the old form (zero-length, or only a finite `set_at`) ends at the
  cap, counted from its `set_at` or its modification time. Any other content is
  malformed and is no override. That includes bytes other than whitespace after a valid
  object, and a complete new form with a NaN or an infinite number.
- An `override` whose set time is more than five minutes in the future is ignored until
  the clock is within five minutes of that time, and counts from then on.
- An `override` tied to no pause is refused when its end lies past the five-hour horizon.
  What `limit-guard off` writes stays inside it.
- A symlinked, FIFO, directory, unreadable or malformed `override` is no override: the
  pause holds. Neither the gate nor `status` changes the file. `status` names
  `limit-guard on` only when that command would remove the file; `off`, `on` and that
  wording recognise a symlinked state directory with a trailing slash too.
- With a symlinked state directory and a `LIMIT_GUARD_HOME` that ends in `/`, the gate
  works in the directory behind the link: a capture above the threshold pauses, and a
  stored pause holds.
- An ignored override is logged once, with its reason, also when another event repeats
  on every call. A condition that returns after another event of its family is logged
  again, so the log does not end in `override_allow` while the gate denies.
- A session file with a number that is not finite is no override. A `state.json` with an
  unusable `until` lets the call through, logs one line and does not cut `status` short.
  With only an unusable `since` the pause holds until its `until`.
- `limit-guard off` and `off --session` refuse, and write no override, when the recorded
  pause has no usable start time. A pause with an unusable `until` is no pause for them.
- `limit-guard off` decides before it writes. When the gate would not honour the
  override (a 7-day horizon of zero or below, or a cap so small that the override ends
  at once), it exits 1, writes no override, and leaves an override of another command as
  it is. An accepted `off` is honoured by the next gate call, unless the cap is below one
  second: such an override can end before that call.
- A FIFO, a socket or a directory at `state.json`, `config.json` or `rate_limits.json`
  does not block the gate or a CLI command. The gate decides as for corrupt content, and
  `off` refuses in both scopes.
- A configuration value, a stored time or a number in the capture that is not finite
  never makes the gate allow a call that the default value, or the absent field, denies.
  The same holds for a bad environment value and the value of the file. Both hold for
  one call on the same files. Over several calls, `PAUSE_PCT` of -Infinity can start a
  pause on the 5-hour window where the default pauses on the 7-day window. After the
  5-hour reset passes, the gate can then allow calls that the default denies.
- With `PAUSE_PCT` of -Infinity, no percentage ends a pause.
- In a pause, `WAKE_CAP_S` of NaN or an infinity gives the deny text of the lower source.
- With `state.json` not a regular file, the first line of `status` says `unknown` and
  not `running`. `status` and `off` give the same reason for a `config.json` that cannot
  be read.
- A FIFO, a directory or a symlink at `log.jsonl` does not block the gate: it answers
  within five seconds, denies, and leaves that path alone.
- `status` and `off` name the cap as the end when it cuts before the pause does, say
  "ended with its pause" for an override whose pause is over, and print the date for a
  time more than six days away.
- `limit-guard status` prints one `blind:` line when no capture exists, when the last one
  is older than `MAX_CACHE_AGE_S` and one wake hop, or when a fresh one holds neither
  usage window. It prints no `blind:` line of any kind during a pause, and none after a
  fresh capture with a window. The line holds no instruction.
- The exact override commands pass the gate while paused; the same commands with anything
  chained to them do not.
- Every deny text names both override commands with their scopes and the confirmation
  rule, and says that a confirmation covers the current pause only.
- Concurrent `off --session` writers leave one whole file per session and no temp files.
- The CLI exemption matches the whole command and refuses shell metacharacters, so
  `limit-guard status; <anything>` is denied during a pause.
- The exemption applies only to this plugin's own `bin/limit-guard`, not to any file of that
  name elsewhere on disk.
- `state["window"]` is cleaned before it reaches `permissionDecisionReason`, so the state
  file is not a prompt-injection channel into the model's context.
- The wrapper captures first and runs the inner statusline second, under a timeout, so a
  hung inner statusline cannot cost the capture.
- The wrapper never auto-detects or executes a third-party statusline. The inner command is
  opt-in through `LIMIT_GUARD_INNER`.
- Each window has a plausibility horizon, so a corrupt `resets_at` cannot wedge a manual
  pause.
- A pause with no `until` expires.
- `rate_limits` is filtered to the fields the plugin reads before it is cached.
- Resume-by-percentage ignores a capture whose `rate_limits` is `null` (every session's
  first turn), so a pause survives a restart.

## References

- Statusline: https://code.claude.com/docs/en/statusline.md
- Hooks: https://code.claude.com/docs/en/hooks.md
- Plugins reference: https://code.claude.com/docs/en/plugins-reference.md
- Environment variables (`CLAUDE_CODE_SESSION_ID`): https://code.claude.com/docs/en/env-vars.md
- Scheduled tasks, wakeups and their cost: https://code.claude.com/docs/en/scheduled-tasks.md
- Auto-continue behaviour: https://code.claude.com/docs/en/interactive-mode.md

[statusline.md]: https://code.claude.com/docs/en/statusline.md
[hooks.md]: https://code.claude.com/docs/en/hooks.md
[plugins-reference.md]: https://code.claude.com/docs/en/plugins-reference.md
[env-vars.md]: https://code.claude.com/docs/en/env-vars.md
[scheduled-tasks.md]: https://code.claude.com/docs/en/scheduled-tasks.md
