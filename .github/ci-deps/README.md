# CI tool pins

Each folder pins one tool that a workflow installs. Nothing here ships to an
installer of a skill or a plugin.

| Folder | Tool | Used by |
|---|---|---|
| `bandit/` | Bandit with SARIF output | `security.yml`, job `bandit` |
| `shellcheck/` | ShellCheck, through the `shellcheck-py` wheel | `security.yml`, job `shellcheck` |
| `skill-scanner/` | `cisco-ai-skill-scanner` | `security.yml`, job `skill-scan` |
| `claude-cli/` | Claude Code CLI | `claude-plugin.yml` |

The Python lock files carry a hash for every package, and the workflows install
them with `pip install --require-hashes --no-deps`. A package that is not in
the lock file, or a file whose hash changed, stops the install.

Dependabot proposes version bumps for these folders (`.github/dependabot.yml`).
If a Dependabot pull request for a Python folder fails at `--require-hashes`,
write the lock file again with the command below and push it to that branch.
To change a version by hand, edit `requirements.in`, then write the lock file
again from that folder:

```bash
uv pip compile requirements.in --generate-hashes --python-version 3.13 \
  --python-platform x86_64-manylinux_2_28 -o requirements.txt
```

For the Claude Code CLI, edit the version in `claude-cli/package.json`, then run
`npm install --package-lock-only --ignore-scripts` in that folder.

Before you raise the `cisco-ai-skill-scanner` version, read the new release for
network calls on its default path. The `skill-scan` job runs it without
network access, so a release that needs the network fails the job instead of
sending repository content out. See `SECURITY.md`.
