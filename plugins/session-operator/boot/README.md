# Boot and resume the master ops session

These files start one Claude Code session, the master ops session, in tmux when WSL starts.
If a transcript with the same title exists, they resume it. You then use that session to
resume the other sessions. Nothing else starts automatically.

## Files

| File | Purpose |
|---|---|
| `ops-boot.sh` | Starts or resumes the ops session. Safe to run twice. |
| `claude-ops-boot.service` | systemd user unit that runs `ops-boot.sh` once at start. |
| `ops.env.example` | Configuration: name, folder, model, effort, flags, first prompt. |
| `ops-prompt.example.txt` | First prompt for a new ops session. |
| `install.sh` | Copies the files into place and enables the unit. Does not use sudo. |

## Install

1. Run `boot/install.sh`.
2. Edit `~/.config/session-operator/ops.env`.
3. Run `sudo loginctl enable-linger $USER`.
4. Run `systemctl --user start claude-ops-boot.service`, then read `journalctl --user -u claude-ops-boot.service`.

## How it works

- **The tmux server is independent.** If no tmux server runs, the script starts one with
  `systemd-run --user --scope`. The server then lives in its own scope. It is not part of the
  boot unit, and it is not a child of any Claude process. If you restart or stop the unit, the
  server and all its sessions stay. If a server already runs, for example from a terminal tab,
  the script uses it.
- **Resume by ID, not by name.** The script finds the newest transcript in the folder whose last
  `customTitle` equals `OPS_NAME`, and runs `claude --resume <id>`. A name that matches more
  than one session opens a picker, which blocks an unattended start. The transcript folder is
  `~/.claude/projects/<folder>`. Its name is `OPS_DIR` with each character that is not a letter
  or a digit changed to `-`.
- **New sessions get a name.** A new ops session starts with `-n OPS_NAME`, so the next boot
  finds it.
- **Code mode on by default, Remote Control on.** The ops session runs with the code-mode
  default from `~/.claude/settings.json` (`"1"`), and with `--remote-control OPS_NAME`. The
  script sets no code-mode variable on the command line. A transcript that ran with code mode
  off stays on the ordinary tools after the resume, so the script does not need to know the old
  mode. A resume with code mode off does the opposite. It moves a code-mode session to the
  ordinary tools, and the session stays on them.
- **Shell first.** The tmux session opens a shell, and the script types the Claude command into
  it. If Claude exits, the pane stays at the shell, and the next run of the script resumes it.
- **Folder trust.** The trust prompt blocks the session and Remote Control. A bypass-permissions
  start does not skip it. The script answers "Yes, I trust this folder" for `OPS_DIR`, and
  only for it. Set `OPS_TRUST=0` to answer it by hand.
- **Bypass permissions.** `OPS_FLAGS` defaults to `--dangerously-skip-permissions`. The script
  passes it on resume too, because a resume otherwise restores the mode stored in the transcript.
- **Remote Control check.** After Claude starts or resumes, the script reads the pane. If it
  shows `/rc failed` or `Remote Control disconnected`, the script waits until the session is
  idle and the input line is empty. Then it sends `/remote-control` once, by itself, and reads
  the pane again for `/remote-control is active`. It never sends the command a second time. The
  check takes at most about twice `OPS_RC_WAIT` seconds (default 20), so the whole boot stays
  within the unit's 90-second start timeout with the default `OPS_WAIT` and `OPS_RC_WAIT`. A larger `OPS_RC_WAIT` can pass that timeout. The result goes to the journal. A failure there is
  a line that starts with `WARNING`, and the script still exits 0, because Claude runs. Set
  `OPS_RC=0` to skip the check.
- **It never takes over a pane.** If the ops tmux session runs a program that is not Claude and
  not a shell, the script stops with an error.

## Limits

- **Remote Control on a new start.** A new session can show `Session creation failed` and
  `/rc failed` in the pane. A resume reattaches to the Remote Control session of the
  transcript. If that session was ended, the pane shows `Remote Control disconnected` with
  code 4090. In both cases the script sends `/remote-control` once. If the journal shows
  `WARNING: Remote Control still fails`, or a warning that the script did not send, open the
  pane and send `/remote-control` by hand. The script does not send it while the session works
  on its first prompt for longer than `OPS_RC_WAIT`, or while the input line holds text.
- **Linger.** Without `loginctl enable-linger`, the user manager stops when the last login
  session ends. That stops the tmux scope and all sessions in it.
- **WSL must run.** On WSL, nothing starts until WSL starts, usually when you open the first
  terminal tab. WSL can also stop the distribution when no `wsl.exe` process is attached.
  To keep it running without a tab, a Windows logon task must hold one `wsl.exe` process open,
  for example `wsl.exe -d <distro> --exec sleep infinity`. That process uses no CPU, but the
  VM and the Claude processes in it keep running, which costs battery on a laptop. This plugin
  does not ship that task.
- **Windows programs from a boot-started pane.** A pane that systemd started can lack
  `WSL_INTEROP`, so `wt.exe` and `powershell.exe` can fail in it. Test `wt.exe` from the ops
  session after a boot start. In tmux, `set -ga update-environment ' WSL_INTEROP'` refreshes the
  value for panes that open after you attach.

## Tests

`../tests/test-ops-boot-rc.sh` runs the Remote Control check of `ops-boot.sh` against a fake
tmux and a fake `sleep`. It needs no tmux server, no Claude and no network.
