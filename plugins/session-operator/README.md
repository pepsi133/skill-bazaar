# session-operator

Start, drive and watch Claude Code sessions in tmux. Code mode is on by default from `settings.json`, and a session can turn it off.

Contents:

- `skills/session-operator/SKILL.md`: the procedure for starting and driving sessions.
- `.claude-plugin/plugin.json`: the plugin manifest.
- `watch/session-watch.sh`: opt-in, batched state reports for the Monitor tool. At most one report per 5 minutes, stops after 1 hour.
- `boot/`: starts or resumes the master ops session in tmux when WSL starts. See `boot/README.md`.
- `tests/test-ops-boot-rc.sh`: tests the Remote Control check of `boot/ops-boot.sh` against a fake tmux.

Requirements: Linux with tmux. Windows Terminal tabs need `wt.exe` on the WSL host.