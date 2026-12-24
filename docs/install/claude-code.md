# Installing Skills — Claude Code

## Prerequisites

- [Claude Code](https://docs.anthropic.com/en/docs/claude-code) installed and configured

## Installation

### Option 1: Symlink individual skills

Clone the marketplace repo, then symlink each skill that you want into a project:

```bash
git clone https://github.com/pepsi133/skill-bazaar.git
mkdir -p /path/to/your-project/.claude/skills
ln -sn "$(pwd)/skill-bazaar/skills/mikrotik-routeros" /path/to/your-project/.claude/skills/mikrotik-routeros
```

The link target must be an absolute path, which `$(pwd)` gives: a relative target makes
a link that points nowhere. With `-n`, a second run fails and does not put a link inside
the clone.

Verified with Claude Code 2.1.358: this project-level symlink in an empty project, then a
`claude -p` run whose skill list shows the skill.

To have the skill in all your projects, link it at the personal level instead:

```bash
mkdir -p ~/.claude/skills
ln -sn "$(pwd)/skill-bazaar/skills/mikrotik-routeros" ~/.claude/skills/mikrotik-routeros
```

The personal-level form is not verified here. The Claude Code
[skills documentation](https://code.claude.com/docs/en/skills) says that a `<skill-name>`
entry in the personal or the project location can be a symlink.

### Option 2: Install from the marketplace (per skill or plugin)

There is no single bundle plugin. **Every entry in the marketplace is installed by
name** — each `skills/<name>/` is packaged as its own plugin, alongside the bundles
under `plugins/<name>/`. Add the marketplace once, then install only what you want:

```bash
# Add the marketplace — a GitHub repo, or a local clone's path
claude plugin marketplace add pepsi133/skill-bazaar
# or: claude plugin marketplace add /path/to/skill-bazaar

# Then install entries by name:
claude plugin install mikrotik-routeros@skill-bazaar  # MikroTik RouterOS design, config, audit and troubleshooting
claude plugin install agent-delegation@skill-bazaar   # Protocol for briefing a subagent that cannot ask you mid-run
claude plugin install limit-guard@skill-bazaar        # Pause a session before it burns the 5-hour or 7-day usage window, resume after the reset
claude plugin install ste@skill-bazaar                # Simple Technical English, bridged to upstream caveman if installed; toggle with /ste:ste on|off|status
claude plugin install korad-ka3305p@skill-bazaar      # Drive a Korad KA3305P power supply through the korad CLI (install the tool from iot-lab)
```

The same commands are available as slash commands inside a session
(`/plugin marketplace add …`, `/plugin install …`).

Verified with Claude Code 2.1.352 from an empty home directory: `claude plugin marketplace add`
in both forms (GitHub `owner/repo` and a local path), then `claude plugin install` of every
entry. CI repeats the local-path form on each pull request
([`claude-plugin.yml`](../../.github/workflows/claude-plugin.yml)).

The authoritative list of what is on offer is
[`.claude-plugin/marketplace.json`](../../.claude-plugin/marketplace.json).
`claude plugin marketplace list` shows the marketplaces you have configured, and
`claude plugin list` the plugins you have installed.

To try a skill without installing it, point Claude Code straight at its directory:

```bash
claude --plugin-dir /path/to/skill-bazaar/skills/mikrotik-routeros
```

## MCP Server Configs

This repository ships no server configuration under `mcp-servers/` yet. The directory
holds only its README, which describes the format.

When a server configuration is there, copy its `mcp.json` into your project as
`.mcp.json`. In the command, replace `SERVER_NAME` with the name of the server's
directory under `mcp-servers/`:

```bash
cp skill-bazaar/mcp-servers/SERVER_NAME/mcp.json .mcp.json
```

Or merge it into your existing `.mcp.json`.

## Updating

A plugin installed from the marketplace: refresh the marketplace, then update the plugin
by the id that `claude plugin list` shows. In the second command, replace `PLUGIN_ID`
with that id. The new version loads in your next session, or after you run
`/reload-plugins` in a running one.

```bash
claude plugin marketplace update skill-bazaar
claude plugin update PLUGIN_ID
```

A symlinked skill: pull the clone. The link follows it.

```bash
cd /path/to/skill-bazaar
git pull
```
