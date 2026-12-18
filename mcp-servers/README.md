# MCP Server Configurations

Shared MCP (Model Context Protocol) server configurations for Claude Code.

## Format

Each server config uses the standard `mcpServers` JSON format:

```json
{
  "mcpServers": {
    "server-name": {
      "command": "npx",
      "args": ["-y", "@some-org/mcp-server"],
      "env": {
        "API_KEY": "${MCP_SERVER_API_KEY}"
      }
    }
  }
}
```

## Where Claude Code reads it

Claude Code reads this format from `.mcp.json` or project config. Most other
MCP-speaking agents read the same `mcpServers` format.

## Rules

1. **Never hardcode secrets.** Use environment variable placeholders: `${VAR_NAME}`
2. **Never hardcode absolute paths.** Use relative paths or env vars.
3. **Include a README** in each server directory explaining setup and required env vars.

## Adding a server config

```bash
mkdir -p mcp-servers/your-server-name
cp templates/mcp-server/mcp.json mcp-servers/your-server-name/mcp.json
```

`templates/mcp-server/TEMPLATE.md` documents the template itself and says why the file is
`mcp.json` rather than `.mcp.json`. Do not copy it across.

See [CONTRIBUTING.md](../CONTRIBUTING.md) for details.
