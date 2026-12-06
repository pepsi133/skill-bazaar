---
type: plugin
proposed_by: pepsi133
created: 2026-12-05
---

# Session operator: a plugin for tmux sessions and experimental code mode

## Problem

Claude Code sessions run in tmux panes and Windows Terminal tabs. Starting them, reading
their state, and steering them is manual work. Each start needs the right model, effort,
permission mode and the experimental code-mode flag. Operators keep these choices in
shell aliases and memory, so they drift between machines and between sessions.

## Proposed approach

One plugin, `session-operator`, with:

- A skill, `session-operator`, that starts and drives sessions in tmux. It opens a
  shell first, then sends the Claude command into it. If Claude exits, the session stays
  open at the shell. It opens a Windows Terminal tab when the host is WSL.
- Defaults: Opus 5.5 at low effort, bypass permissions, and
  `CLAUDE_CODE_EXPERIMENTAL_CODE_MODE=1` for worker sessions.
- A controller pattern: one session with code mode off in the same directory, which
  manages the worker sessions and sends them prompts. Its scope is one repository or
  several, set by the first request.
- Deferred, not in 0.1.0: a reference note on experimental code mode in general: what
  the flag changes, how to set it per session, and how to check it on the status line.

## Decisions for review

1. Plugin or skill: the plugin holds the skill and the code-mode reference together.
   The skill alone would not cover the flag outside tmux.
2. Platform: Linux with tmux is required. Windows Terminal tabs are optional, and the
   skill skips them when `wt.exe` is missing.
3. Shell aliases such as `claude-exp-1` and `claude-exp-0` stay in the user's own
   shell config. The plugin does not ship or edit them.
4. Permission mode: bypass is the default. The skill states this in its first section,
   so the user can change it per request.
5. Publishing: the plugin enters the public marketplace only after review. Until then it
   stays local.

## Acceptance criteria

- `python3 scripts/validate-skills.py` passes, or the report names each failure.
- The skill starts a session, the session reaches the model prompt, and the pane shows
  the requested model and effort.
- A worker session shows the flag set to 1, and an ops session shows it set to 0.
- The controller prompt names every session it manages.
- Before a send, the skill reads the pane and does not overtype text the user is typing.

## Notes

The plugin replaces an earlier local copy of the skill once published.
