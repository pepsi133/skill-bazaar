---
name: ste
disable-model-invocation: true
description: >-
  Turn the Simple Technical English bridge on or off, or report its state,
  together with the caveman mode it defers to. Use when the user types
  "/ste", "/ste on", "/ste off", "/ste status", or "/ste caveman auto|on|off",
  or asks to enable, disable, or check the STE bridge, the simple-english
  style, or plain technical English.
argument-hint: "on|off|status|caveman (auto|on|off)"
license: MIT
---

# /ste

The `ste` plugin's `UserPromptSubmit` hook has **already** applied the command
before you read this. It wrote the new state to `state.json` and, for `on`, it
re-injected the Simple Technical English ruleset into this turn's context.

Do not run a command, edit a file, or read the state yourself.

## What to do

Acknowledge in one line, using the state the hook injected, then answer the rest
of the user's message normally:

- `on` — say that the bridge is on and that the setting persists.
- `off` — say that the bridge is off and that the setting persists.
- `status` (also a bare `/ste` or an unrecognised argument) — report the
  values the hook injected: `ste`, `caveman`, `caveman tracking` and
  `caveman detected`.
- `caveman auto`, `caveman on` or `caveman off` — say what the hook injected
  about caveman tracking. Say that the setting persists only when the hook
  says that it is saved. When the hook says "already", say that nothing
  changed.

Only the exact command changes caveman tracking: `/ste caveman` and one of the
three values, on one line, with nothing after the value. For every other
prompt that starts with `/ste caveman` followed by white space or nothing, the
hook injects a line that says that the switch did not change, and then the
status. Say that the switch did not change and show the exact form.

When the hook could not write the state file, it injects a line that says so
in place of the confirmation. Tell the user that the command did not take
effect. Do not say that the setting is saved.

The hook tracks a caveman mode only while the `caveman tracking` switch allows
it. With `auto`, the default, that is while caveman is installed and enabled
for this user. With `on` it is always, and with `off` it is never. While the
hook does not track caveman it injects `caveman: off`. Report that value as it
is, and do not name a caveman mode.

If no state text appears in this turn's context, the hook did not run. Say that,
and tell the user to check that the `ste` plugin is enabled.
