# ste

Simple Technical English (ASD-STE100) for Claude Code, wired so that it and the caveman
compression plugin stop contradicting each other.

Targets: **Claude Code only.** Hooks and `${CLAUDE_PLUGIN_ROOT}` are Claude Code surfaces.
The ruleset itself (`skills/simple-english/`) is portable and works in any SKILL.md-capable
tool.

## Why it exists

caveman's Auto-Clarity rule tells the model to drop compression for security warnings,
irreversible-action confirmations, multi-step sequences, ambiguity, and when the user asks
to clarify. It then says to "write normal" — which means *unrestricted* English: no limit
on sentence length, no constraint on modal verbs, no guarantee the reader gets one
unambiguous reading. That is the moment where precision matters most, and it is the moment
caveman leaves unspecified.

`AminBlg/SimpleEnglish` already encodes that precision. ASD-STE100 is the controlled
language aerospace uses so that a tired mechanic cannot misread an instruction. Installed
next to caveman unmodified, though, it makes things worse rather than better: caveman's
default says "drop articles, fragments are fine", SimpleEnglish's default says "keep
articles, keep 'that', no contractions", and both inject at `SessionStart` every session
with nothing to reconcile them.

This plugin vendors the ruleset and adds the missing sentence.

## The precedence rule

Stated once, in the text this plugin injects at `SessionStart`. Nothing else restates it:

> **Precedence: caveman wins for ordinary turns. STE wins whenever caveman itself says to
> drop compression** (security warnings, irreversible actions, multi-step sequences,
> ambiguity, or the user asking to clarify).

The bridge does not decide *when* to switch — caveman's own Auto-Clarity list already
decides that. It only decides *what style to switch to*.

When caveman is off, or the bridge does not track it, the injected block says so instead:
STE is the sole style, there is nothing to yield to.

## Install

Register the marketplace once, then install from it:

```
/plugin marketplace add /path/to/skill-bazaar
/plugin install ste@skill-bazaar
```

No manual settings edit. Both hooks are declared in `hooks/hooks.json` and are picked up
when the plugin is enabled.

Default state on a machine that has never used it: **STE on, caveman off.**

## Commands

This plugin ships no `commands/` directory. The toggle is the `ste` skill, so the command
carries the plugin namespace: `/ste:ste`. The rest of this document writes `/ste …` for
brevity.

| Command | Effect |
|---|---|
| `/ste:ste on` | Turn the bridge on. Re-injects the ruleset immediately, so it applies to the current turn. |
| `/ste:ste off` | Turn the bridge off. `SessionStart` then emits nothing at all. |
| `/ste:ste status` | Report `ste`, the caveman mode the bridge believes is active, the `caveman tracking` switch, and whether the check finds caveman. It reports caveman as off while the bridge does not track it. |
| `/ste:ste caveman auto\|on\|off` | Set the switch that says whether the bridge tracks caveman. See [When the bridge tracks caveman](#when-the-bridge-tracks-caveman). |

A bare `/ste`, or an argument the plugin does not recognise, reports rather than toggles. A
typo must not silently flip the style. Extra words after a good argument (`/ste on junk`) are
ignored, but not in silence: the command runs and the reply names what it dropped.

**`/ste off` makes the caveman half inert.** The plugin then parses no caveman command,
reads none of caveman's files, and writes neither file. The watching that the rest of this
section describes is gated on `ste` being on. The `/ste` commands in the table above are
not: `/ste status` still reads the records of the check, and `/ste caveman on` still
writes `state.json`.

**A command that tries a write and fails says so.** When `/ste on`, `/ste off` or
`/ste caveman …` tries to write `state.json` and the write fails, the reply says that the
state file could not be written, in place of the confirmation. The status flag then stays
as it was. A command for a value that is already set tries no write. The reply to
`/ste caveman …` then says "already" and does not say "saved". The reply to `/ste on` and
`/ste off` still says "saved": see Limitations.

The plugin also *watches* caveman's own commands and natural-language phrases, using the
same patterns caveman's `hooks/caveman-mode-tracker.js` uses, so that both plugins agree on
what a sentence means: `/caveman <mode>`, a bare `/caveman`, `stop caveman`, "turn off
caveman", "normal mode", and the activation phrasings. `/caveman-stats` changes nothing,
exactly as it changes nothing in caveman.

### When the bridge tracks caveman

The caveman patterns match ordinary sentences. "Does caveman have a mode for commit
messages?" matches an activation pattern, although it only mentions caveman. So the plugin
does not trust a prompt to tell it that caveman exists. A switch decides, and it has three
values:

| Command | The bridge tracks caveman |
|---|---|
| `/ste:ste caveman auto` | Only while a check finds caveman installed and enabled for this user. This is the default. |
| `/ste:ste caveman on` | Always, whatever the check finds. Use it for a caveman that the check cannot see. |
| `/ste:ste caveman off` | Never. Use it when caveman is installed but must not change what the bridge says. |

**Only the exact command changes the switch.** The whole prompt must be `/ste` or
`/ste:ste`, the word `caveman`, and one of the three values, on one line. Spaces or tabs
separate the three parts, and spaces or tabs can stand before the command and after the
value. Nothing else follows the value. Letter case does not count, as it does not for
`/ste on` and `/ste off`: `/STE CAVEMAN ON` is the same command. The command is at most
200 characters from the `/` to the end of the value: a longer prompt is never the exact
command, however it is spaced.

Every other prompt changes nothing. That includes a sentence that mentions these words, a
prompt with more words after the value (`/ste caveman on or off?`), a second value, a line
break anywhere in the command, a separator that is not a space or a tab (a no-break space,
for example), punctuation after the value, and a `prompt` field that is not a string. A
prompt that starts with `/ste caveman` followed by white space or nothing, and that is not
the exact form, gets the status, with one line in front that says that the switch did not
change and shows the exact form. A one-line prompt such as `/ste caveman-on` gets the
plain status, as every unknown `/ste` argument on one line does. This is
stricter than `/ste on junk`, which runs and names the words that it dropped: the switch
decides what later prompts can store, so a question about the command must not set it.

The value is `cavemanTracking` in `state.json`, so it applies to every session of this
user, not to one project. The file holds the key only while the value is not `auto`.

**The check that `auto` uses** reads two files of the user and says "yes" when one of
these is true:

- **The caveman plugin is installed at user scope and enabled.** The user settings file
  (`${CLAUDE_CONFIG_DIR:-~/.claude}/settings.json`) sets a `caveman@<marketplace>` id to
  `true` in `enabledPlugins`. `installed_plugins.json` under the plugins root
  (`${CLAUDE_CONFIG_DIR:-~/.claude}/plugins`, or the directory that
  `CLAUDE_CODE_PLUGIN_CACHE_DIR` names) holds an install record for the same id, with the
  scope `user` and an install path that is an absolute path to a directory on disk. The
  marketplace part of the id holds no white space.
- **caveman's standalone hooks are registered.** The user settings file has a
  `SessionStart` hook whose command is `node` and the path of `caveman-activate.js`, or a
  `UserPromptSubmit` hook whose command is `node` and the path of
  `caveman-mode-tracker.js`. caveman's `hooks/install.sh` writes these entries at the
  pinned commit. The check compares the text of the command: a command of another shape
  does not count, also when it names the file. Only an absolute path counts, and only
  when a regular file is at that path. The installer at the pinned commit writes absolute
  paths. A hand-written entry with a path that is not absolute is not detected, also when
  the path starts with `~/`, `$HOME/` or `${HOME}/`: the check expands nothing and does
  not look such a path up. `/ste caveman on` tracks that caveman anyway.

The check reads no settings file of a project. It does not open `.claude/settings.json`
or `.claude/settings.local.json`, and it does not read `CLAUDE_PROJECT_DIR`. It resolves
no relative path against the working directory: a relative install path in the record does
not count, and neither does a relative path in a hook command. The two files of the
check, like `state.json`, are in directories that environment variables choose. See
[Which environment variables choose the files](#which-environment-variables-choose-the-files).

While the bridge does not track caveman:

- The `UserPromptSubmit` hook parses no caveman command. It does not change `caveman` in
  `state.json`, it does not write caveman's `config.json`, and it adds no line to the turn.
- The `SessionStart` block and `/ste status` report caveman as off. They do not name a mode
  that `state.json` holds from an earlier time. The file is not changed, so the bridge
  reports that mode again when it tracks caveman again.
- `/ste on`, `/ste off` and the `ste` value work as before.

The check only reads. It opens no connection and starts no process. It fails closed: a
file that is missing, or that is not a readable JSON object within 1 MiB, means "not
installed", and so does a hook entry whose path is not absolute or names no regular file.
The hooks do not run the check when no outcome depends on it: for a prompt that names
neither caveman nor "normal mode" while no caveman mode is stored, and while the switch is
`on` or `off`. The exceptions are `/ste caveman auto` and the status report in all its
forms, which report what the check finds whatever the switch says. The status report is
the reply to `/ste status`, to a bare `/ste`, to an unknown argument (`/ste foo`,
`/ste caveman-on`) and to a prompt that starts like the switch command and is not the
exact form (`/ste caveman`, `/ste caveman on or off?`). Limitations lists what the check
cannot see.

### What earns a write, and what does not

caveman deletes a session flag; this plugin writes a default that outlives the session. The
two deserve different thresholds, so a phrase caveman treats as session-only is treated as
session-only here as well — this plugin then writes **nothing**, to either file.
"Persisted" below means caveman's `config.json`, the file that decides every later session.

| Prompt | caveman (session) | ste (persisted) |
|---|---|---|
| `/caveman full`, `/caveman off`, `/caveman:caveman off` | sets/clears the flag | writes `defaultMode` |
| `stop caveman` as the whole prompt | clears the flag | writes `defaultMode: "off"` |
| `please stop caveman now` | clears the flag | writes `defaultMode: "off"` |
| `turn off caveman. now fix the test.` | clears the flag | writes `defaultMode: "off"` |
| `ok, please stop caveman and answer normally` | clears the flag | nothing written |
| `can you disable caveman for this file?` | clears the flag | nothing written |
| `normal mode`, `put the printer in normal mode` | clears the flag | nothing written |
| a bare `/caveman`, `activate caveman` | flag at caveman's default | `state.json` only, never `defaultMode` |

The rule: a persistent `off` needs the deactivation to be **the entire trimmed prompt or a
sentence of its own**, with nothing else in that sentence except leading politeness
(`please`, `ok,`) and a trailing `now` / `please` / `thanks`. `normal mode` never names
caveman, so it can never qualify — it is a session-only toggle by design, and this plugin
deliberately does not remember it.

A bare `/caveman` records what caveman is doing this session in `state.json`, but does not
rewrite caveman's own default: the user named no mode, so no new default was asked for.

`/caveman-commit`, `/caveman-review` and `/caveman-compress` are ignored on purpose. caveman
treats them as one-shot modes and keeps them only in its session flag file, never in its
config, so persisting one here would wrongly make it the default style of every later
session. The cost is that `/ste status` cannot see them; see Limitations.

### When caveman's default is off

Because `defaultMode: "off"` is persisted, a later bare `/caveman` or "activate caveman"
resolves that default, gets `off`, and does nothing — in caveman's own tracker, silently.
This plugin says so in one line instead:

> STE-BRIDGE: caveman default is off; run `/caveman <mode>` (full|lite|ultra) — ste will
> remember it. Last mode you chose: `full`.

The last mode is `cavemanLastMode` in `state.json`, updated on every explicit non-`off`
mode, so the hint names a mode that is actually worth going back to.

## How the setting persists

Two files, one for each half, plus a status flag that a status line reads.

```
/ste on|off  ─────────────────> $XDG_CONFIG_HOME/ste/state.json
                                 {"ste": true, "caveman": "off",
                                  "cavemanLastMode": "full"}
                                        │
                                        └──> read by ste-activate.js at SessionStart

/ste caveman on|off ──────────> the same file, one more key:
                                 "cavemanTracking": "on"   (absent for "auto")

/caveman full ────────────────> $XDG_CONFIG_HOME/caveman/config.json
  (also an explicit             {"defaultMode": "full", ...your other keys...}
   "stop caveman")
                                        │
                                        └──> read by caveman-activate.js at ITS SessionStart

/ste on|off, SessionStart ───> ${CLAUDE_CONFIG_DIR:-~/.claude}/.ste-active
                                 "on" while STE is active, absent while it is off
                                        │
                                        └──> read by a status line, for example
                                             bobby-statusline's [STE] badge
```

`$XDG_CONFIG_HOME` falls back to `~/.config` (and to `%APPDATA%` on Windows), matching
caveman's own resolver. A missing state file means the defaults.

### Which environment variables choose the files

| Variable | What it chooses |
|---|---|
| `XDG_CONFIG_HOME` | The directory that holds `ste/state.json` and `caveman/config.json`. |
| `STE_CONFIG_DIR` | A directory that holds `ste/state.json`, in place of `XDG_CONFIG_HOME` for this plugin only. |
| `CLAUDE_CONFIG_DIR` | The directory of the user `settings.json`, of the plugins root and of the `.ste-active` flag. |
| `CLAUDE_CODE_PLUGIN_CACHE_DIR` | The plugins root, which holds `installed_plugins.json`. |
| `CLAUDE_PLUGIN_ROOT` | The plugin directory, from which the hooks read the ruleset. Claude Code sets it. |
| `HOME` (`APPDATA` on Windows) | The fallback for the first three. |

A value counts only when it is an absolute path. The plugin ignores a relative or empty
value, as if the variable were not set: Node resolves a relative path against the working
directory, and the working directory of a hook is the project. For `XDG_CONFIG_HOME` this
is also the rule of the XDG base directory specification. So the plugin reads no file
inside a repository checkout unless one of these variables holds an absolute path into
that checkout. Whoever sets these variables for the hook process chooses the files. The
plugin cannot tell who set them.

**A file that version 0.2.0 can have left behind.** Version 0.2.0 of this plugin wrote
caveman's `config.json` also on a machine without caveman, when a prompt matched a caveman
pattern. This version does not create, change or remove that file while it does not track
caveman. To check, look for `${XDG_CONFIG_HOME:-~/.config}/caveman/config.json`. If you do
not use caveman, you can delete the file. If you install caveman later and keep the file,
caveman starts in the `defaultMode` that the file holds.

**Updating from 0.2.0.** Run `/ste status` once. If you use caveman and the reply says
`caveman detected: no`, run `/ste caveman on`: without it this version reports caveman as
off and does not record caveman's mode changes, also where 0.2.0 did. One such case is a
hand-written hook entry with a path that is not absolute. More differs. `/ste caveman …`
was a status report in 0.2.0 and is now a command. And a relative `XDG_CONFIG_HOME`,
`STE_CONFIG_DIR` or `CLAUDE_CONFIG_DIR` is now ignored, so the plugin uses the default
directories. A `state.json`, a status flag or a caveman `config.json` that 0.2.0 wrote
inside a project stays where it is.

The status flag has the same shape as caveman's `.caveman-active`, so a status line reads
both the same way. It is derived from `state.json` and nothing reads it back. Every state
write that succeeds tries to update it, and the `SessionStart` hook does too, so the badge
is correct also before the first `/ste:ste` command. The update can fail: see "A flag
failure costs only the badge" below. "Off" removes the file. It does not empty it, so a
reader that finds no file shows nothing. The write refuses a symlink at the flag path and
goes through the same temp file and `rename` at `0600` as the other writes. The removal
unlinks a regular file or a symlink, never its target, and leaves a directory alone. A flag
failure costs only the badge: it never stops the hook and never fails the state write.

The caveman half deserves the detail, because it is the part that looks like it should be
fragile and is not. caveman's `SessionStart` hook **always** rewrites the active mode from
`config.json`. So writing `defaultMode` there at toggle time is the whole persistence
mechanism, and it is also why **cross-plugin hook ordering does not matter to this plugin**:
the write happens on a `UserPromptSubmit` turn, and caveman reads it at a `SessionStart`
that is a whole session later. The two never race. This plugin never writes caveman's
session flag file (`~/.claude/.caveman-active`) — caveman's own tracker owns that for the
current session, and two writers on one file would be a bug looking for a place to happen.

The merge preserves every other key in `config.json`: a test writes a config with four keys,
runs a deactivation through the real hook process, and asserts that the key set is unchanged
and that only `defaultMode` differs.

### Reading and writing safely

Both files are read with the hardening caveman's `hooks/caveman-config.js` applies to its
flag file, for the same reason: a predictable path under a config directory is a place a
local attacker can plant a symlink, and every reader here injects what it reads into model
context.

- `lstat` first; a symlink or a non-regular file is refused outright.
- A size cap before the read (4 KiB for `state.json`, 64 KiB for caveman's config).
- A value whitelist. `caveman` must be one of caveman's own `VALID_MODES`; `ste` must be a
  boolean; `cavemanTracking` must be `auto`, `on` or `off`. A bad value falls back per
  field, so one bad field does not discard the other.
- Writes go through a temp file opened `O_EXCL|O_NOFOLLOW` at `0600`, then `rename`. A
  write that fails removes its temp file.
- A parent directory that is itself a symlink is resolved and its ownership checked, so a
  legitimately symlinked `~/.config` still works while an attacker-planted one does not.
- **Two levels, not one.** caveman's `safeWriteFlag` checks only the immediate parent of the
  file it writes. `resolveWritableDir` checks the config directory (`~/.config/ste`,
  `~/.config/caveman`) *and* its own parent (`~/.config`), because a symlink one level up is
  the same attack with one more step. The parent is validated **before** the leaf directory
  is created, so a refusal never leaves an empty directory behind in a foreign-owned tree. A
  test builds exactly that case against a root-owned temp directory.

The two records of Claude Code are read in a different way. `readClaudeRecord` checks
that the path leads to a regular file before it opens anything, because an open has an
effect on the other end of a FIFO or a device. It then opens the file once, without
blocking, and checks the open file again. It reads at most 1 MiB and
one byte more, and that extra byte means "over the cap": the size that a file reports is
not trusted. It follows a symlink, because a `settings.json` that is a link into a dotfiles
repository is common, and the target must be a regular file. Nothing from those files goes
into model context: the plugin keeps one yes-or-no answer.

## The two linters, and why they are not here

Upstream SimpleEnglish ships two advisory linters through one script,
`src/hooks/lint_hook.py`:

- **`PostToolUse` on `Write|Edit`** — lints the `.md` file the model just wrote, prints a
  violation count to stderr, exits 2 (advisory, never blocking).
- **`Stop`** — checks the reply that just ended for sentence count, openers and closers,
  emits a `systemMessage`, always exits 0.

**Neither is vendored. This is a deliberate decision, not an oversight.**

**Against shipping them.** They add a second language runtime: the rest of this plugin is
Node with no dependencies, and `lint_hook.py` needs `python3` plus a second vendored file
(`evals/ste_lint.py`, 208 lines of regex rules) that exists only to serve it. They also
lint against *unconditional* STE, which is exactly the assumption this plugin exists to
break — under the precedence rule an ordinary turn is supposed to be caveman-compressed, so
the `Stop` linter would report a violation on almost every ordinary turn and train the user
to ignore it. The `PostToolUse` linter fires on every `Write` and `Edit` of a `.md` file,
which in a documentation-heavy session is most tool calls, and a plugin whose neighbour
exists to cut token overhead should not add a per-edit process spawn.

**For shipping them.** Advisory feedback is the only thing in the upstream design that
*checks* the output rather than instructing the model. Without it, nothing in this plugin
verifies that a reply actually followed the rules; the model's compliance is taken on
trust. For a user who writes documentation all day and keeps caveman off, the `PostToolUse`
linter is the most valuable part of upstream.

**To add them later**, in order:

1. Vendor two files from the same pinned commit: `src/hooks/lint_hook.py` →
   `hooks/lint_hook.py`, and `evals/ste_lint.py` → `hooks/ste_lint.py`. Fix the
   `sys.path.insert` in `lint_hook.py` that reaches for `evals/`; keep both hashes in
   `UPSTREAM.md`.
2. Gate both on state. The script must read `state.json` through `hooks/ste-config.js`'s
   rules (or a Python port of them) and exit 0 immediately when `ste` is false — otherwise
   `/ste off` stops meaning off.
3. Gate the `Stop` linter on `caveman` being `off` as well, for the reason above.
4. Add to `hooks/hooks.json`:

   ```json
   "PostToolUse": [
     { "matcher": "Write|Edit",
       "hooks": [{ "type": "command",
                   "command": "python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/lint_hook.py\"",
                   "timeout": 10,
                   "statusMessage": "ste: checking the file" }] }
   ],
   "Stop": [
     { "hooks": [{ "type": "command",
                   "command": "python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/lint_hook.py\"",
                   "timeout": 10 }] }
   ]
   ```

5. Budget the cost honestly before enabling: one `python3` process per `Write`/`Edit` of a
   `.md` file, and one per assistant turn. A bare `python3 -c pass` is typically
   20–30 ms of startup, so the visible cost is that much added latency per event,
   plus whatever the regex pass costs on the file. Nothing is added to the model's context
   by the `PostToolUse` path (stderr), but the `Stop` path's `systemMessage` is context.
6. Add tests. `tests/` currently covers only Node; a Python linter needs its own runner,
   and this repo's other plugin (`limit-guard`) uses `unittest` for exactly that.

## Layout

```
plugins/ste/
├── .claude-plugin/plugin.json
├── hooks/
│   ├── hooks.json               SessionStart + UserPromptSubmit
│   ├── ste-config.js            state.json, caveman config.json, status flag, hardened;
│   │                            the check for caveman and the tracking switch
│   ├── ste-activate.js          SessionStart: ruleset + the bridge block
│   └── ste-mode-tracker.js      UserPromptSubmit: /ste, /ste caveman, caveman mirroring
├── skills/
│   ├── ste/SKILL.md             makes /ste resolve as a command
│   └── simple-english/          VENDORED (MIT), one frontmatter patch
├── prompts/system-prompt.md     VENDORED, unmodified (MIT)
├── vendor/LICENSE.SimpleEnglish-MIT
├── vendor/LICENSE.caveman-MIT   for the code from caveman in hooks/
├── tests/                       node:test, no dependencies
└── UPSTREAM.md                  pin, hashes, exclusions, security review
```

## Tests

```
cd plugins/ste && node --test
```

142 tests, no dependencies, no network. Every test runs against a throwaway
`XDG_CONFIG_HOME` and `CLAUDE_CONFIG_DIR` under the OS temp directory and asserts that the
resolved paths are inside it, so no test can touch a real `~/.config/ste`,
`~/.config/caveman` or `~/.claude/.ste-active`, and no test reads the real records of
installed plugins. Each sandbox is removed when the test process exits, so a run leaves no
`ste-test-*` directories behind.

## Verified behavior

Claims checked against the Claude Code docs, against the vendored upstream files, or pinned
by the test suite. Harnesses change: re-check [hooks.md] before you trust a claim on a newer
version.

**`SessionStart` output shape.** [hooks.md] states: "For most events, Claude Code writes
stdout to the debug log and doesn't show it in the transcript. The exceptions are
`UserPromptSubmit`, `UserPromptExpansion`, `SessionStart`, and `PostModelSwitch`, where
Claude Code adds plain-text stdout as context that Claude can see and act on." So the
**plain stdout** this plugin's `SessionStart` hook writes is a documented shape, and it
matches upstream SimpleEnglish's shipping behaviour
(`src/hooks/simple-english-activate.js:61-68`).

**`UserPromptSubmit` output shape.** This plugin emits
`{"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": "..."}}`,
matching caveman's shipping `hooks/caveman-mode-tracker.js:124-127`. [hooks.md] documents
`additionalContext` as a `UserPromptSubmit` output field, and documents `hookSpecificOutput`
carrying `hookEventName` plus that event's fields as the JSON wrapper. Plain stdout would
also work for this event, per the quote above; the JSON form is kept because it is explicit
about which event the context belongs to and because it matches caveman byte for byte.

**Cross-plugin hook ordering is irrelevant here, by construction.** [hooks.md] is silent on
the execution order of hooks contributed by different plugins for the same event, and silent
on whether their outputs are concatenated or one overrides another. That is not a risk for
the persistence path, and the reason is structural rather than lucky: this plugin writes
caveman's `config.json` during a `UserPromptSubmit` turn, and caveman reads it at *its own*
`SessionStart` in a later session. Different events, different sessions, no shared instant
in which order could matter. What ordering could still affect is the *concatenated context*:
if two `SessionStart` outputs were ever truncated under a combined cap, whichever ran last
could be the one cut. That is why the bridge block is at the end of a payload capped at
9,500 characters and phrased as a standing conditional, and it stays **UNVERIFIED**.

**The 9,500-character cap.** [hooks.md] documents no stdout cap for hooks. The number is
upstream SimpleEnglish's, with the comment "Claude Code caps hook stdout at 10,000
characters. Anything above that is written to a file and replaced by a preview, which
defeats the hook." Copied, not verified independently. The `SessionStart` payload with the
vendored prompt and the bridge block measures **6,307 characters with caveman on**
(`caveman: full`) and 5,848 with caveman off; the longest mode label, `wenyan-ultra`,
reaches 6,315. Budget with the largest number, 6,315: that leaves about 3,200 characters of
headroom under the 9,500 cap. A test asserts the payload stays under the cap for every state
combination.

**`timeout` and `statusMessage` are documented hook fields.** [hooks.md] documents `timeout`
in seconds (default 600 for a `command` hook) and `statusMessage` as a custom spinner
message. Each hook is one Node process that reads a few small files and starts nothing else.
The `UserPromptSubmit` hook sets `timeout: 5`. The `SessionStart` hook sets `timeout: 15`,
because on a resume Claude Code starts several SessionStart hooks at once, and a cold
Node start then took over 6 seconds, which killed the hook at 5.

**caveman parity.** The mode whitelist, the resolution order (`CAVEMAN_DEFAULT_MODE`, then
`config.json`, then `full`), and all six prompt patterns were copied from caveman at
`ef6050c5e184` and are covered by tests. A test asserts the whitelist is byte-for-byte
caveman's list at that commit. A newer caveman that adds a mode needs a matching change
here and in that test.

**Where Claude Code records a plugin.** The check for caveman rests on these statements
of the Claude Code documentation:

- [plugins-loading]: `installed_plugins.json` under the plugins root "records each install
  with its `scope`, `installPath`, and `version`", and the plugins root is
  `~/.claude/plugins` unless `CLAUDE_CODE_PLUGIN_CACHE_DIR` is set.
- [plugins-loading]: "Plugins load at session start from `installed_plugins.json` and the
  cache without using the network". So an install path that is not on disk does not count.
- [plugins-install], for the user scope: "the plugin is enabled for you in every project on
  this machine. The entry goes in `enabledPlugins` in `~/.claude/settings.json`."
- [settings-reference]: `enabledPlugins` maps `plugin-name@marketplace-name` to a Boolean,
  and "A marketplace plugin with no entry at any scope stays off".

The documentation does not give the layout of `installed_plugins.json` beyond those three
fields. The check expects the layout that Claude Code writes: a `plugins` object that maps
each id to a list of records. A file of another layout means "not installed".

[plugins-loading] names six sources of `enabledPlugins`. The check reads one, the user
settings file. It does not read a project's two files, `--add-dir`, `--settings` or managed
settings. A project's files follow rules that a hook cannot repeat safely (the repository
root, the main checkout of a worktree, workspace trust), and a checkout controls their
content. The same page says that a plugin synced from a claude.ai account has "no install
record", and that a plugin can load "without an install" from a seed directory or from a
relative path in a marketplace added from a local path. The check sees none of these; the
switch is for them. caveman's plugin name (`caveman`) and the hook entries of its standalone
install were read from caveman at `ef6050c5e184` (`.claude-plugin/plugin.json`,
`hooks/install.sh`, `hooks/install.ps1`).

**Test suite.** `node --test` from `plugins/ste/`, a few seconds. Covers the state
hardening (symlink refusal on read and on write, a symlinked parent directory accepted when
this user owns it and refused when another user does, size cap, per-field fallback,
malformed JSON, a directory in place of the file), the four state combinations for
`SessionStart`, every `/ste` and `/caveman` prompt form including case, spacing and
junk-tail variants, `/caveman-stats` leaving the mode alone, the persistence threshold
(which phrasings write caveman's `defaultMode` and which are session-only, asserted
byte-for-byte on both files), the `ste: false` gate, the check for an installed and enabled
caveman (the install record and its scope, `enabledPlugins` in the user settings, the
standalone hooks and their files on disk, the bounded read, unreadable records, project
files that must change nothing, relative environment values with the working directory in
a project that holds look-alike files), the `/ste caveman` switch with every form that
must not change it, the reply and the status flag when the state file cannot be written,
the temp file of a failed write, the gate in front of
the caveman half, the "default is off" hint, the caveman config merge, and
end-to-end runs of the real hook processes.

**`node --test <directory>` does not work on Node 24.** Passing a directory path
(`node --test plugins/ste/tests/`) makes Node try to load the directory as a module and
fail. Use `node --test` from the plugin directory (auto-discovery), or
`node --test plugins/ste/tests/*.test.js` from the repository root.

**No egress, zero hits.**

```
grep -rnE 'curl|wget|fetch\(|https?://|requests\.|urllib|net\.|http\.|child_process|execFile|spawn|socket' hooks/
```

returns nothing (exit 1). The three hook files import `node:fs`, `node:path` and `node:os`
and nothing else: no network client, no hardcoded URL, no child process, no shell. The only
`execFileSync` in the plugin is in `tests/`, where it runs the plugin's own hooks against a
sandbox directory.

## Limitations

- **A persisted `off` makes caveman's own bare commands no-ops.** This is the price of
  remembering the setting, and it is upstream behaviour, not a bug here. While
  `defaultMode` is `off`, caveman's tracker resolves the default for a bare `/caveman` or
  "activate caveman", gets `off`, and writes no flag — so those two forms do nothing, in
  caveman, silently. `/caveman full|lite|ultra|wenyan-*` works normally and clears the
  condition. This plugin cannot fix caveman's tracker, so it explains it instead: see "When
  caveman's default is off". Design decision: persisting `off` is required —
  caveman should stay off across sessions unless asked for by name — and `off` is in
  caveman's own `VALID_MODES` for exactly this purpose.
- **`/caveman-commit`, `/caveman-review` and `/caveman-compress` are not tracked.** caveman
  keeps those one-shot modes in its session flag only, so this plugin never records them and
  `/ste status` cannot report them. During one of those turns `/ste status` will name
  whatever standing mode it last recorded. Persisting them is the wrong fix — it would make
  a one-shot behaviour the default style of every later session. Every effect here is text injected into
  context. Nothing checks that a reply obeyed the rules — that is what the upstream linters
  did, and they are not vendored (see above).
- **The bridge only knows about caveman mode changes it sees.** It records the mode when a
  caveman command passes through its own `UserPromptSubmit` hook. A mode set before this
  plugin was installed, set through `CAVEMAN_DEFAULT_MODE` in the environment, or set by
  hand-editing caveman's config, is not observed, so `/ste status` can report `caveman: off`
  while caveman is in fact compressing. Running any `/caveman <mode>` command resynchronises
  the two.
- **The automatic check sees two kinds of caveman.** It sees a caveman that is installed at
  user scope and enabled in the user settings file, and one that is registered as
  standalone hooks in that file. It does not see a caveman that is:
  - installed at project or local scope, or enabled only in a project's
    `.claude/settings.json` or `.claude/settings.local.json`;
  - enabled by managed settings, or by a settings file given with `--settings` or
    `--add-dir`;
  - loaded with `--plugin-dir`, from a skills directory or from a seed directory, or listed
    by a relative path in a marketplace that was added from a local path;
  - synced from a claude.ai account;
  - registered as a hook whose command is not `node` and the path of the file, for example
    with another runtime, with a flag after the path, inside a longer command, or with a
    path that holds an escaped quote;
  - registered as a hook whose path is not absolute, for example a hand-written entry
    with a path that starts with `~/`, `$HOME/` or `${HOME}/`. The installer at the
    pinned commit writes absolute paths.

  In each of those cases the bridge reports caveman as off and does not track it, while
  caveman can in fact be compressing. The same happens when a later Claude Code writes
  `installed_plugins.json` in another layout. The remedy is `/ste caveman on`.
- **The automatic check does not see that caveman is off in one project.** A project's
  settings file, a local settings file or managed settings can set a user-scope caveman to
  `false`. The bridge then tracks a caveman that is not loaded there: a prompt that matches
  a caveman pattern can store a mode, and the bridge names that mode. The remedy is
  `/ste caveman off`.
- **The automatic check can see a caveman that does not run.** It says "yes" while the
  user settings set `disableAllHooks`, and for an install directory or a hook file that is
  on disk but is empty or broken. The remedy is `/ste caveman off`.
- **`/ste on` and `/ste off` reply "saved" also when they write nothing.** For a value
  that is already set, these two commands try no write and give the same confirmation, as
  in 0.2.0. So when `state.json` cannot be read and the default applies, `/ste on` says
  "saved" while no file holds the value.
- **The switch is one value for the user.** It is not kept for each project. With
  `/ste caveman on` on a machine where caveman runs in one project only, the bridge also
  tracks caveman in the other projects.
- **caveman's own per-turn reinforcement still fires.** With both plugins on, a turn carries
  caveman's line and this plugin's line. That is two short strings, deliberately: caveman
  cannot state the precedence rule, and this plugin should not restate caveman's rules.
- **No status line of its own.** A plugin cannot set Claude Code's single `statusLine` key. It
  can set only `subagentStatusLine`. This plugin writes the `.ste-active` flag and nothing more. A status
  line that reads it, such as `bobby-statusline`, shows the `[STE]` badge.
- **caveman is not part of this marketplace.** Install it from upstream
  (<https://github.com/JuliusBrussee/caveman>). Install only one copy of caveman. With two copies enabled, caveman's hooks run
  twice: the same ruleset is injected twice and the same reinforcement string comes every
  turn. This plugin's writes stay atomic, but that configuration is not supported.
- **The `Write`/`Edit` linting path is absent**, so `.md` files this plugin's ruleset
  produces are never machine-checked.
- **Symlink checking stops two levels up.** `resolveWritableDir` validates the config
  directory and its parent (`~/.config`), one level deeper than caveman's `safeWriteFlag`,
  which checks the immediate parent only. Neither walks the whole path to the root, so a
  symlink planted at `~` itself is out of scope for both. That is a deliberate stopping
  point: an attacker who can replace a user's home directory has already won.

## Open questions

None of these blocks use.

1. **Hook-output concatenation under a combined cap.** If two plugins' `SessionStart`
   outputs are ever truncated together rather than concatenated whole, the bridge block —
   last in this plugin's payload — is the part that would be cut. Unverified either way; see
   Verified behavior.
2. **Whether a session-only deactivation should still be remembered somewhere.** Today
   "normal mode" and a `stop caveman` buried in a longer sentence write nothing at all, so
   the next session starts in the persisted mode as if they had never happened — which is
   what caveman does, and what makes the two agree. A third state ("off for this session
   only, recorded") would need a session-scoped file this plugin does not have.
3. **Whether the bridge should read caveman's real state instead of its own record.**
   Reading caveman's `config.json` at `SessionStart` would fix the desynchronisation in
   Limitations, at the cost of the "STE on, caveman off" default meaning something different
   on a machine that already has caveman configured. The current answer follows the design
   decision: the state file is the record, and a caveman command resynchronises it.
4. **A fourth copy of Auto-Clarity-adjacent text.** caveman already carries the same rule in
   three places that drift (its `SKILL.md`, its activate fallback, its per-turn paraphrase).
   The bridge block adds a fourth. A shared source of truth would fix all four; nothing here
   attempts it.
5. **Whether the linters should come back, gated.** The decision above is a decision, not a
   verdict. If someone measures the per-edit latency and finds it negligible, step 2's
   state gate is the design that makes them safe to add.
6. **The composite statusline hand-off.** Settled: this plugin writes the
   `${CLAUDE_CONFIG_DIR:-~/.claude}/.ste-active` flag (see "How the setting persists"), and a
   status line reads that flag, not `state.json`. One read path means one hardening routine,
   and `caveman` and `ste` look the same to any status line.

## Licensing

The bridge is MIT, matching this repository. `skills/simple-english/` and
`prompts/system-prompt.md` are vendored from `AminBlg/SimpleEnglish` under MIT
(Copyright (c) 2026 AminBlg), with one frontmatter patch. Pin, per-file hashes, the patch,
exclusions and the security review are in [UPSTREAM.md](UPSTREAM.md). Parts of `hooks/` come
from `JuliusBrussee/caveman` under MIT (Copyright (c) 2026 Julius Brussee): the license is
[vendor/LICENSE.caveman-MIT](vendor/LICENSE.caveman-MIT), and UPSTREAM.md lists the parts.

## References

- [hooks.md]: https://code.claude.com/docs/en/hooks
- [plugins-loading]: https://code.claude.com/docs/en/plugins/loading
- [plugins-install]: https://code.claude.com/docs/en/plugins/install
- [settings-reference]: https://code.claude.com/docs/en/settings-reference
- Upstream ruleset: https://github.com/AminBlg/SimpleEnglish
- ASD-STE100: https://asd-ste100.org

[hooks.md]: https://code.claude.com/docs/en/hooks
[plugins-loading]: https://code.claude.com/docs/en/plugins/loading
[plugins-install]: https://code.claude.com/docs/en/plugins/install
[settings-reference]: https://code.claude.com/docs/en/settings-reference
