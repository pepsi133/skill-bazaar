# Skill Bazaar

<p align="center">
  <img src="docs/images/skill-bazaar-header.png" width="800"
       alt="Pixel-art shop screen titled Skill Bazaar. A one-eyed shopkeeper behind a counter, three adventurers browsing, and a grid of stall items with Polish bazaar names: katana, petardy, apteczka, bimber.">
</p>

A curated library of skills, plugins and MCP server configurations for
[Claude Code](https://docs.anthropic.com/en/docs/claude-code).

Every skill under `skills/` follows the open SKILL.md format, so another SKILL.md tool can
also read it.

## Quick Start

Install through the Claude Code marketplace. There is no single bundle plugin — **every
entry installs by name**. Each `skills/<name>/` is packaged as its own plugin, alongside
the bundles under `plugins/<name>/`.

```bash
# Add the marketplace from GitHub
claude plugin marketplace add pepsi133/skill-bazaar
# Or from a local clone:
# claude plugin marketplace add /path/to/skill-bazaar

claude plugin install mikrotik-routeros@skill-bazaar
```

[`.claude-plugin/marketplace.json`](.claude-plugin/marketplace.json) is the full list of
entries. [docs/install/claude-code.md](docs/install/claude-code.md) holds the install
commands for some of them, the clone and symlink route for one skill, the copy step for
an MCP server config and the update commands.

## Repository Structure

```
skill-bazaar/
├── skills/                 # Standalone skills (the portable core), one plugin each
├── plugins/                # Self-contained plugin packages (skills + mcp + hooks)
├── mcp-servers/            # Shared MCP server configurations
├── templates/              # Skeleton files for new contributions
├── roadmap/                # Kanban-style idea/progress tracking
├── docs/install/           # Installation guide for Claude Code
├── .claude-plugin/         # marketplace.json — one entry per skill/plugin, here or in an outside repository
└── .github/workflows/      # CI: validates SKILL.md/plugin/roadmap frontmatter on every PR
```

### What goes where?

- **Standalone skills** → `skills/<skill-name>/SKILL.md` (see [skills/README.md](skills/README.md)), plus a
  `skills/<skill-name>/.claude-plugin/plugin.json` and a matching entry in
  `.claude-plugin/marketplace.json`
- **Plugin packages** (bundled skills + MCP + hooks) → `plugins/<plugin-name>/`
- **Shared MCP server configs** → `mcp-servers/<server-name>/`
- **Ideas for future work** → `roadmap/backlog/`

## Philosophy

**Skills are the core.** Every skill follows the open `SKILL.md` format
([agentskills.io](https://agentskills.io)), and Claude Code is the tool it is written and
tested for.

**MCP configs use the standard format.** Each config under `mcp-servers/` uses the
`mcpServers` JSON format that Claude Code reads.

**Plugin wrappers are thin.** A standalone skill's own `.claude-plugin/plugin.json` sits
beside its `SKILL.md` and adds only metadata. It never duplicates the skill content.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for how to add skills, plugins, and MCP server configs.

## License

[MIT License](LICENSE) for this repository's own code and docs. Vendored third-party
plugins keep their upstream license alongside their files (e.g.
`plugins/ste/vendor/LICENSE.SimpleEnglish-MIT`, MIT, © AminBlg, and
`plugins/ste/vendor/LICENSE.caveman-MIT`, MIT, © Julius Brussee); each such directory has an `UPSTREAM.md` naming the pin and license.
