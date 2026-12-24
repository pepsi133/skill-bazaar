# Security

## Report a vulnerability

Report a vulnerability in a skill, a plugin, a hook or a script of this
repository through GitHub private vulnerability reporting: the **Report a
vulnerability** button on the repository's **Security** tab. Do not open a
public issue for it.

A plugin that the marketplace serves from a repository of its own (for
example `decision-board`) takes reports in that repository.

## What CI scans

A skill is text that an agent reads and acts on, and a hook is a command that
Claude Code runs without a prompt. CI scans both halves.

| Layer | Where | What it finds |
|---|---|---|
| Secret scanning and push protection | Repository settings | Keys and tokens in a commit. Push protection refuses the push. |
| Dependabot alerts, security updates and version updates | Repository settings, `.github/dependabot.yml` | Vulnerable or old versions of the pinned actions and CI tools. |
| ShellCheck | `security.yml`, job `shellcheck` | Unquoted expansions, unsafe `rm`, and other shell defects in every tracked shell script. A warning fails the job. |
| Bandit | `security.yml`, job `bandit` | `shell=True`, `eval`, unsafe temporary files and other Python defects. Medium and high findings go to code scanning. A high-severity finding fails the job. |
| CodeQL default setup | Repository settings | Data-flow defects in Python, JavaScript and TypeScript, and in the workflow files. |
| Skill text scanner | `security.yml`, job `skill-scan` | Prompt injection, exfiltration instructions and credential harvesting in `SKILL.md` text and in the scripts next to it. Findings go to code scanning. |
| Skill-tree file check | `security.yml`, job `skill-trees` | Test, build and package files inside a skill tree. See below. |
| `claude plugin validate` and a clean install | `claude-plugin.yml` | A manifest that the Claude Code CLI refuses, or an entry that does not install from an empty home directory. |
| OpenSSF Scorecard | `scorecard.yml` | Weak repository posture: unpinned actions, broad token permissions, missing branch protection. |

Every action is pinned to a full commit SHA. Every tool package that a
workflow installs is pinned in a lock file under `.github/ci-deps/`. The Python
and Node runtimes follow their minor version (`3.13`, `24`). One job,
`bobby-statusline tests` in `plugin-tests.yml`, runs on Python `3.14`.

## What the scans do not cover

- **CodeQL does not read shell scripts.** A green CodeQL check says nothing
  about a hook written in bash. ShellCheck is the only layer that reads them.
- **The skill text scanner runs offline, with no LLM judge.** It uses
  `cisco-ai-skill-scanner` with its static rules, YARA rules, pipeline taint
  analysis and behavioral dataflow analysis. Its LLM, VirusTotal, AI Defense and OSV analyzers send content to
  an outside service, which the repository's egress policy forbids, so they
  stay off. The job runs the scanner in a network namespace with no network
  interface. These analyzers miss an instruction that is harmful only in
  context, and they also report harmless example text.
- **A skill text finding does not fail the job.** The scanner exits 0 when
  it finds something, and its findings go to the
  Security tab. GitHub fails the code scanning check of a pull request when the
  pull request adds a new alert at or above the threshold set under
  *Settings → Code security*.
- **A pull request from a fork gets no code scanning upload**, because its
  token is read-only. The Bandit, ShellCheck and skill-tree gates still run.
- **A plugin served from its own repository** is scanned there, not here.
- **Vendored plugins** are reviewed at each pin bump (see each plugin's
  `UPSTREAM.md`). The scanners here are a second check, not the first.

## No test or build files inside a skill tree

A skill tree is `skills/<name>/` or `plugins/<plugin>/skills/<name>/`. Skill
scanners skip test and build files, and a test runner or an IDE runs them on
the installer's machine. So `scripts/check-skill-trees.py` rejects these
files inside a skill tree, in any letter case: `conftest.py`, `test_*.py`,
`*_test.py`, `*.test.*`, `*.spec.*`, `__tests__/`, `.vscode/`,
`*.config.{js,cjs,mjs,ts,cts,mts}`, `package.json`, `setup.py`,
`pyproject.toml`, `pytest.ini`, `tox.ini`, `noxfile.py`, `Makefile`,
`GNUmakefile` and `.envrc`. It also rejects any symlink in a skill tree, and a
symlinked skill tree.

Put tests for a plugin in `plugins/<plugin>/tests/`. `plugin-tests.yml` runs a
plugin's suite only when it has a job for that suite, so add the job with the
suite. Put tests for repository tooling in `scripts/tests/`:
`validate-skills.yml` runs every test there. Run the check locally:

```bash
python3 scripts/check-skill-trees.py
```
