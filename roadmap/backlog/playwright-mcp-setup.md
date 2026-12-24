---
type: plugin
proposed_by: pepsi133
created: 2026-12-24
---

# Playwright MCP setup: a pinned install and three servers

## Problem

The Playwright MCP server (`@playwright/mcp`) gives a session a browser. Today a user sets
it up by hand on each machine. The setup has security-relevant choices that are easy to
get wrong, and nothing records them:

- **Which version runs.** A start line of the form `npx -y <package>@latest` resolves the
  version when the server starts. A new release then runs without a decision by the user.
- **What runs at install time.** `npm install` runs the install scripts of every package
  in the dependency tree unless it is told not to.
- **Which browser profile a server uses.** A persistent profile holds the user's logins.
  A page that the session does not trust must not open in it.
- **Which browser the server attaches to.** The options `--extension` and
  `--cdp-endpoint` connect the server to a browser that already runs, which can be the
  user's own browser with all its sessions.

A user who sets this up a second time makes the same choices again from memory. A user
who sets it up for the first time does not know that the choices exist.

## Proposed approach

Record one setup, as text that an agent can follow and a user can check.

### The install

- A local install in a directory that the user chooses. Its `package.json` pins the exact
  version of `@playwright/mcp`, with no range. Its lock file carries the registry
  integrity hash of every package.
- Install with `npm install --ignore-scripts`. Restore on another machine, or after a
  cleanup, with `npm ci --ignore-scripts`, which installs only what the lock file names.
- The browser is a separate download. The install does not fetch it. Playwright's own
  command fetches it, once for each pinned version, run in the install directory:
  `npx playwright install chromium`. The egress question below decides whether the user
  or a script runs that command.
- Each version is reviewed before it is pinned: install scripts, telemetry, access to
  credentials, and where the browser download comes from. The review is repeated at every
  upgrade. An upgrade is a new pin, a new review, a new lock file and a new browser
  download, in that order.

### Three servers

In the setup that this item records, all three are user-scope MCP servers. The form
question below decides their scope in the deliverable. All three start the same file:
`node <dir>/node_modules/@playwright/mcp/cli.js --browser chromium`. They differ in the
options after that.

| Server | Further options | Profile | Use it for |
|---|---|---|---|
| `playwright` | `--user-data-dir <profile>` | Persistent, visible window | A task that the user wants to watch, or a login that the user completes by hand |
| `playwright-headless` | `--headless --user-data-dir <profile>` | The same profile, so it has the logins | A task that needs a login and no window |
| `playwright-isolated` | `--headless --isolated` | Empty, kept in memory, nothing saved | A page that the session does not trust, a task with no login, or a busy profile |

One profile serves one browser at a time. While the visible server has its browser open,
the headless server on the same profile cannot start one, and the reverse.

The start line belongs to the pinned version. The server's help text lists `chrome`,
`firefox`, `webkit` and `msedge` as the values of `--browser`.
`npx playwright install chromium` fetches the `chromium` build. The deliverable confirms
that the version that it pins accepts `--browser chromium`, and confirms it again at
every upgrade.

`--extension` and `--cdp-endpoint` stay off in all three. The text says why, so that a
later edit does not add them for convenience.

### The rule for a session

- Before the first browser task, the session asks the user: visible or headless. It does
  not ask when the task makes the answer obvious.
- A session that cannot ask (a headless run, a subagent) does not wait for an answer. The
  proposed default: it uses the isolated server, and it uses the headless server only
  when its task names a login that it needs.
- The session uses the isolated server for a page that it does not trust, for a task that
  needs no login, and when the profile is busy.

### Work that the deliverable still needs

- If the answer to the egress question allows it, an install and upgrade script: take a
  new version, stop for the review, write the new lock file. If it does not, the same
  steps as text.
- The Windows variant of the paths and of the step that adds the servers.
- A check for a stale `SingletonLock` in the profile directory. A browser that did not
  exit cleanly can leave the lock behind, and a later start can then report that the
  profile is in use.
- If the form has a place for tests, a test that opens a page with each of the three
  servers. If it has none, the check to run by hand.
- The display environment that a visible browser needs under WSL: `DISPLAY`,
  `WAYLAND_DISPLAY` and `XDG_RUNTIME_DIR` must reach the server process.

## Notes

### A loader fact for both open questions

Claude Code has a package install of its own for a plugin. The
[plugin loading reference](https://code.claude.com/docs/en/plugins/loading) describes it
in the section "Node.js package dependencies":

- Claude Code installs a plugin's Node.js packages when it copies the plugin into its
  cache.
- The install runs only when the plugin's root directory holds both a `package.json` and
  a supported lock file. `package-lock.json` is one.
- The install uses exactly the versions that the lock file pins, and it runs with
  `--ignore-scripts`.
- The install does not run for a relative-path plugin that Claude Code loads in place
  from a marketplace added from a local path.

A plugin with the two files at its root needs no install script of its own: Claude Code
runs `npm` for it. Both questions below name this case. This item does not decide it.

### Open question: the network egress policy

The network egress policy in [AGENTS.md](../../AGENTS.md) decides what this item may ship.
Its allowed column lists "An MCP server the user installs and configures", and it calls
`mcp-servers/` "configuration the user opts into, not egress". Three server definitions
that ship as an `mcp-servers/` entry fit that. The policy does not name a plugin's
`.mcp.json`, so the plugin form needs the maintainer's reading.

The install is the open part. The policy's floor says that a shipped hook or script
"contains no hardcoded network client and no hardcoded URL other than a documentation
link". A shipped script that runs `npm install` makes `npm` contact a package registry.
There are two readings:

- **The author named the endpoint.** The script names the tool and the package. The user
  did not type, configure or name a destination for this script.
- **The user named the endpoint.** The registry comes from the user's own `npm`
  configuration. The script names a package, not a host.

The browser download is a second case, and the second reading does not cover it.
Playwright fetches the browser build from a host that Playwright chooses, not from the
registry in the user's `npm` configuration.

The loader install above is a third case, and only the plugin form has it. No shipped
script runs `npm`. A shipped `package.json` and lock file make Claude Code run it. The
policy does not name this case.

Two ways forward. This item does not choose between them.

1. **The deliverable only prints the commands.** The text gives the `package.json`, the
   `npm` commands, the browser download command and the review steps, and the user runs
   them. No shipped script opens a connection, no shipped file starts the loader install,
   and the policy stands as written. The cost: no install or upgrade script, so the pin
   and the review depend on the user following the text.
2. **The policy states a position on package registries and on the browser download.**
   For example: a script may call the user's own package manager, which uses the registry
   that the user's own configuration names, when the package and its exact version are
   pinned in a shipped lock file and install scripts are off. The position also says
   whether a script may start the browser download. If it may not, the script stops
   before that step and prints the command. The position also says whether a plugin may
   ship a `package.json` and a lock file at its root, which starts the loader install.
   This needs an edit to AGENTS.md by the maintainer before any script is written, and it
   sets a precedent for every later plugin.

A related point for the same decision: the example in
[mcp-servers/README.md](../../mcp-servers/README.md) starts a server with `npx -y`, which
fetches a package at start time. The pinned local install is stricter than that example.

### Open question: skill, plugin, or MCP server entry

The frontmatter says `type: plugin`. That is provisional until this question has an
answer.

- **A skill under `skills/`.** The procedure is text, and text is portable. Skill rule 5
  keeps tool-specific steps (the `claude mcp add` form, the user scope) in *Platform
  execution notes*. A skill cannot register a server by itself. A skill tree also cannot
  hold the `package.json` as a file: `scripts/check-skill-trees.py` rejects that name
  inside a skill tree. A skill gives the `package.json` and the lock file as text. A
  plugin can ship both files outside its skill trees.
- **A plugin under `plugins/` with an `.mcp.json`.** The plugin registers the servers when
  it is enabled. The servers are then plugin-scoped, not user-scoped, and they start for
  every session that has the plugin. The install directory and the profile directory are
  the user's choice, so the config must take them from environment variables: MCP rule 2
  forbids an absolute path. If the plugin ships the `package.json` and the lock file at
  its root, the loader install above applies. The packages are then in the cached copy
  of the plugin, not in a directory that the user chooses. A plugin can also carry the
  session rule as a skill and the tests under `plugins/<name>/tests/`.
- **An entry under `mcp-servers/`.** An `mcp.json` with the three definitions and a README
  with the install and the review. The user copies it. This is the smallest form, and it
  has no place for the session rule.

The forms can combine: an `mcp-servers/` entry for the definitions and a skill for the
procedure and the session rule.

### Other notes

- The profile directory holds login sessions. Treat it as a credential store: it stays
  out of every repository and every synced folder.
- [headed-browser-listings](../../skills/headed-browser-listings/SKILL.md) drives a
  visible Chromium with a profile of its own. It is the fallback when the Playwright MCP
  profile is busy and the task needs a visible browser. This item does not replace it.
- Out of scope: any way around a bot check, and any server that attaches to the user's
  running browser.

## Acceptance criteria

- [ ] The egress question has an answer from the maintainer, for the package registry,
      for the browser download and for the loader install of a plugin. If the answer is
      option 2, AGENTS.md states the position before a script, or a plugin with the two
      files at its root, is merged.
- [ ] The form is chosen: skill, plugin with `.mcp.json`, `mcp-servers/` entry, or a
      combination.
- [ ] A user who follows the deliverable on a machine with no Playwright MCP gets a
      `package.json` with an exact version, a lock file with integrity hashes, and an
      install made with `--ignore-scripts`.
- [ ] The browser download is a separate, documented step, and the review covers it.
- [ ] The `--browser` value in the start line is confirmed against the pinned version:
      each server starts with it and opens a page.
- [ ] A user who follows the deliverable has the three servers in a session, in the way
      that the chosen form adds them. If the form has a place for tests, a test opens a
      page with each of them. If it has none, the text gives the check to run by hand.
- [ ] The visible and the headless server share one profile. The isolated server leaves
      no profile on disk after the session ends.
- [ ] No shipped definition contains `--extension` or `--cdp-endpoint`, and the text says
      why.
- [ ] The upgrade procedure names the review steps (install scripts, telemetry,
      credential access, the source of the browser download) and ends with a new pin, a
      new lock file and a new browser download.
- [ ] The stale `SingletonLock` check is documented or scripted.
- [ ] The WSL display environment is documented. The Windows variant is documented, or
      stated as out of scope.
- [ ] The session rule (ask visible or headless, when to use the isolated server, what a
      session does that cannot ask) is in the skill text if the form includes a skill.
      If it does not, the deliverable says where a session reads the rule.
- [ ] No shipped config holds an absolute path or a secret.
- [ ] `python3 scripts/validate-skills.py` and `python3 scripts/check-skill-trees.py` pass.
