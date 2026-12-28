---
name: session-operator
description: Start, drive, watch and resume Claude Code sessions in tmux and Windows Terminal tabs, for small ad-hoc work. Use when the user asks to open, start, stop or control a session, to set up a remote controller, or to run work in a code-mode session. For a standing coordinator of many sessions with a decision board, use session-manager. Callable by the user, or by a session that has tmux console access.
license: MIT
---

# Session operator

This skill is for small ad-hoc work: open, drive, watch or resume one or a few sessions. For a standing role over many sessions, with a decision board, relayed answers and a session list, use the skill `session-manager` when it is installed.

## Defaults

- Code mode is on by default in every session. The default lives in `~/.claude/settings.json` (`"CLAUDE_CODE_EXPERIMENTAL_CODE_MODE": "1"`). Do not set the variable on the command line, except to turn code mode off. Use code mode off only when the user names it.
- To start a session with code mode off, add `--settings '{"env":{"CLAUDE_CODE_EXPERIMENTAL_CODE_MODE":"0"}}'` to the Claude command. The prefix form `CLAUDE_CODE_EXPERIMENTAL_CODE_MODE=0 claude ...` also turns code mode off, but shell commands in that session still see `1` from `settings.json`. Use the `--settings` form.
- A session with code mode on shows `Code Mode (experimental) is on` under the start banner. A session with code mode off shows no such line.
- Remote Control is on by default (`--remote-control <name>`) in every session.
- Permissions: bypass (`--dangerously-skip-permissions`) by default.
- An ops session manages the other sessions in its scope: one repository, or all of them. Remote Control on, code mode on, bypass permissions. The user does not need to say this.
- Other sessions: code mode on, Remote Control on, bypass permissions. Use these unless the user names another value.
- Model and effort: there is no default. A model that the user names wins. Otherwise use the user's own rules, then the smallest model that does the task well: small for clear steps and checks, large only for hard design and unclear faults. Say the choice and one short reason. A running session keeps its model.
- Before the first session of a run, check the default: `grep CODE_MODE ~/.claude/settings.json` must show `"1"`. If it shows another value, stop and ask the user.
- Start only the sessions that the user asks for. Do not start extra or paired sessions.

## Scope

Read the first request. Work across repositories when the request names several, or none. Work on one repository when the request names one. Record the scope in the first line of the controller prompt.

## Starting a session

1. Check that the directory exists, and that its repository state is clean enough to start. Report uncommitted changes without touching them.
2. Start a detached tmux session with a unique name. The session opens a shell first:
   `tmux new-session -d -s <name> -c <dir>`
3. Send the Claude command into that shell:
   `tmux send-keys -t "=<name>:" -l 'claude -n <name> --model <model> --effort <effort> --dangerously-skip-permissions --remote-control <name>'`, then `Enter` alone.
   Leave out `--remote-control` only when the user says so. Code mode comes from `settings.json`, not from the command.
   If Claude exits, the session stays open at the shell. Read the pane before you restart Claude.
4. Wait a few seconds, then read the pane with `tmux capture-pane -p -t <name>`.
5. If the folder-trust prompt shows, answer "Yes, I trust this folder" (Down, then Enter) without asking. When the user asks you to open a session in a directory, that request is the consent. The prompt blocks the session and Remote Control. If the user did not name the directory, ask first.
6. Check Remote Control. A new start can fail to create the Remote Control session. The pane then shows `/rc failed` or `Remote Control disconnected`.
   1. Wait until the session is idle and its input line is empty.
   2. Send `/remote-control` by itself, once, in the three steps under *Driving a session*.
   3. Read the pane again, and make sure that it shows `/remote-control is active`.
   4. If it still fails, do not send the command again. Tell the user that Remote Control failed, and give the session name.
7. If `wt.exe` is on the `PATH` (WSL with Windows Terminal), open a tab with `wt.exe -w 0 new-tab wsl.exe tmux attach -t "=<name>"`. Otherwise skip this step, and give the user the command `tmux attach -t "=<name>"`.
8. Confirm the status line shows the model and effort that were asked for, and that the code-mode line under the banner matches the request.

## Driving a session

- Send only when the target is idle: no busy spinner such as `✻ Working… (12s`, and no open dialog. Text sent during a turn waits in a queue, and a slash command can lose its first characters.
- Send in three steps:
  1. Send the text alone, as literal keys: `tmux send-keys -t "=<name>:" -l '<text>'`.
  2. Read the input line after `❯` and compare it with the text. A long text shows only as `[Pasted text #N]`. That is correct, so do not send it again. If the line holds other text, clear it with `tmux send-keys -t "=<name>:" C-u`, then send once more.
  3. Send `Enter` alone: `tmux send-keys -t "=<name>:" Enter`.
- Read output with `tmux capture-pane -p -t <name>`.
- Send one prompt at a time. Wait for the prompt to return before the next one.
- Before every `send-keys`, read the pane. Find the input line after the prompt marker `❯`.
  If it holds text, the user may be typing. Do not send. Wait a few seconds, read the pane again, and repeat once.
  If the line still holds text, ask the user before you send anything.
- Do not send while a dialog is open, such as a permission or trust prompt, unless the step below asks for it.
- Never send a credential through `send-keys`.

## tmux names and reading panes

- Session names can contain spaces, such as `lab board 01`. Quote every name in every tmux call, and target it with `=` for an exact match: `tmux capture-pane -p -t "=lab board 01:"`. Or use the session ID, such as `$5`, from `tmux list-sessions -F '#{session_id} #{session_name}'`.
- Never split a list of session names on spaces. Read `tmux list-sessions -F '#{session_name}'` one line at a time (`while IFS= read -r s`).
- Read only the visible page: `tmux capture-pane -p -t <target>`, without `-S`. Read the scrollback only when the user asks. The scrollback can hold secrets that a session printed earlier.

## Acting on your own session

- A slash command that you type into your own pane (`tmux send-keys -t "$TMUX_PANE"`) is queued. It runs only after your turn ends, so no later step of the same turn can depend on it.
- To read the newest skill text, read this `SKILL.md` file again. You do not need `/reload-plugins` or `/reload-skills` for that.
- If you must run a slash command on yourself and then continue, use this order:
  1. Start a background timer: a shell command that runs in the background and starts your next turn when it ends, such as `sleep 60; echo follow-up`. See *Platform execution notes*.
  2. Queue the slash command into your own pane.
  3. End your turn.
  The queued command runs first. When the timer ends, its completion notice starts your next turn, and you continue there.
- To compact yourself, use the same order. The compaction takes about 20 seconds:
  1. Start the background timer. Its output tells the next turn what to do: `sleep 120; echo 'After compaction: read SKILL.md of session-operator first, then give the user a brief status of the open sessions'`. If the timer ends during the compaction, its notice waits until the compaction is done.
  2. Write the `/compact` instructions as one line, with no line breaks: a line break sends Enter early. Leave out apostrophes, or put the text in a file and send `"$(cat <file>)"`, because a quote mark breaks the shell quoting.
  3. Send it with `tmux send-keys -t "$TMUX_PANE" -l '/compact <instructions>'`, then `Enter` alone. Literal keys are not taken as a paste, so the command runs.
  4. End your turn.
  5. In the turn that the timer starts, do these steps in order:
     1. Read this `SKILL.md` file again, before anything else.
     2. Make sure that the pane shows "Compacted" and that the context figure on the status line went down.
     3. Give the user a brief status of the open sessions: one short line each, with the name, the state (working, idle, waiting for an answer, or stopped) and the last result.
- Do not type plain follow-up prompts into your own pane. A background timer does the same job, and it cannot mix with text that the user is typing.

## Controller prompt

A controller prompt says: this session manages other sessions in the named scope. It must list the sessions it manages, their directories and their flags. It must state that it does not change files in the managed repositories itself. It must state that device changes and pushes need the user.

## Watching sessions (opt-in)

Do not watch sessions unless the user asks. A watch costs tokens for each report.

- Run `watch/session-watch.sh` from this plugin with a tool that turns each output line into a notification. See *Platform execution notes*.
- It reports at most once per 5 minutes, in one line that lists every session whose state changed, with its last message. A session that stays busy is not reported again.
- It stops after 1 hour by default. If the notification tool stops it earlier, arm it once more with the `WATCH_UNTIL` and `WATCH_ID` values from the first line. The second run does not repeat the last report.
- Limit it with `WATCH_SESSIONS=a,b`. The ops session's own tmux session is skipped.
- Pass the user's wishes as environment values: `WATCH_WINDOW` (seconds between reports) and `WATCH_DURATION` (seconds in total).

## Boot and resume

One session, the master ops session, starts or resumes in tmux when WSL starts. The other sessions do not resume by themselves. The user resumes them through the ops session.

- `boot/ops-boot.sh` in this plugin does the start or the resume. `boot/README.md` explains how to install it and its limits.
- To resume another session, find its transcript ID first. The transcripts are in `~/.claude/projects/<folder>/<id>.jsonl`. The folder name is the session directory path with each character that is not a letter or a digit changed to `-`.
- Then run `claude --resume <id>` in a shell in its tmux session, with the same model, effort and flags as the original, and with code mode on by default from `settings.json`. Add `--remote-control <name>` again.
- After the resume, check Remote Control as in step 6 of *Starting a session*. A resume reattaches to the Remote Control session of the transcript. If that session was ended, the pane shows `Remote Control disconnected` with code 4090, and one `/remote-control` creates a new one.
- A resume keeps a session that ran with code mode off on the ordinary tools. The pane then shows `Code Mode is on, but this session isn't using it`. Shell commands in it see `1`. You do not need a code-mode setting on the command line for this.
- Do not resume a code-mode session with code mode off. The session moves to the ordinary tools and stays on them.
- When a code-mode session exits, it prints `CLAUDE_CODE_EXPERIMENTAL_CODE_MODE=1 claude --resume <id>`. The prefix is not necessary while `settings.json` sets `"1"`.
- Start every session with `-n <name>`, so that its transcript has a title to find.
- Never start the tmux server from a service or from a Claude process. `ops-boot.sh` starts it in its own systemd scope.

## Rules

- Before any action on a session, read its pane. After the action, read it again and confirm the result.
- Ask before you stop or kill a session that has work in progress.
- Do not commit or push unless the user asks. Follow each repository's own rules.
- Report what you started, its name and its flags, in one short list.

## Platform execution notes

Claude Code:

- Background timer: the Bash tool with `run_in_background: true`. Its completion notice starts your next turn. Give the timer a description with the same words as its output, so that the notice tells the next turn what to do.
- Reading this skill again: the Read tool on this `SKILL.md` file.
- Watching sessions: the Monitor tool with `timeout_ms: 1800000`. The Monitor tool stops after 30 minutes, so a 1-hour watch needs a second run.
