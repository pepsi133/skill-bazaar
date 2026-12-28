# AGENTS.md — Project Rules for AI Agents

This file follows the [AGENTS.md standard](https://agents-md.org). The marketplace
targets Claude Code.

---

## Repository Overview

This is a **curated marketplace** of Claude Code skills, MCP server configs, and
plugin packages. A skill is written to stay portable: its core text keeps to the
SKILL.md format, so another SKILL.md-compatible agent can read it too.

## Directory Conventions

```
skills/<name>/                   — Standalone skills (the portable core)
  ├── SKILL.md                   — The skill itself; portable to any SKILL.md tool
  ├── .claude-plugin/
  │   └── plugin.json            — Packages the skill as a one-skill Claude Code plugin
  ├── hooks/                     — Rare: only under skill rule 10
  └── references/                — Optional supplementary docs
plugins/<name>/                  — Self-contained plugin packages
  ├── .claude-plugin/
  │   └── plugin.json            — Plugin manifest
  ├── .mcp.json                  — Optional: plugin-scoped MCP servers (plugin root)
  ├── skills/                    — Plugin-scoped skills
  ├── commands/<name>.md         — Slash commands. Markdown with frontmatter only
  ├── agents/<name>.md           — Subagents. Markdown with frontmatter only
  └── hooks/                     — Plugin-scoped hooks (tool-specific)
mcp-servers/<name>/              — Shared MCP server configurations
templates/                       — Skeleton files for new contributions
roadmap/{backlog,in-progress,done}/  — Idea tracking (kanban-style)
```

## Skill Authoring Rules

1. **Every skill MUST have valid YAML frontmatter** with `name` and `description` fields.
2. **`name` must match the containing directory name** (lowercase, kebab-case).
3. **`description` must include trigger conditions** — when should the agent activate this skill?
   It is capped at 1024 characters (house style, stricter than the platform's 1536).
4. **Keep SKILL.md self-contained.** Use `references/` for large supplementary docs; keep the main file focused on procedure.
5. **No tool-specific assumptions in the core instructions.** If a skill has tool-specific notes (e.g., "in Claude Code, use WebFetch"), put them in a clearly marked `## Platform execution notes` section at the end.
6. **Include validation steps.** Every non-trivial skill should tell the agent how to verify its output.
7. **Every `skills/<name>/` ships its own `.claude-plugin/plugin.json` and its own entry in
   `.claude-plugin/marketplace.json`.** There is no root bundle plugin — the marketplace
   root is a marketplace, not a plugin, and each skill installs by name
   (`claude plugin install <name>@skill-bazaar`). The manifest's `name` must
   equal the directory name and the SKILL.md `name`; the marketplace entry's `name` must
   equal the manifest's, and its `source` must be `./skills/<name>`.
   `scripts/validate-skills.py` enforces both directions — a manifest with no marketplace
   entry fails, and a marketplace entry with no manifest fails.
8. **The SKILL.md sits at the plugin root**, not under a nested `skills/` directory. Claude
   Code loads a root `SKILL.md` as the plugin's single skill; the manifests here declare
   `"skills": ["."]` to say so explicitly. The layout is what keeps the folder a plain
   portable skill for every other tool.
9. **`references/` holds only material the skill reads while it runs.** Every file there
   is a context cost at use time. Roadmap material for the skill does not belong there:
   measurement records, evidence logs, harness comparisons, open decisions, review notes,
   scoping. Put that in `roadmap/` (a backlog item for the skill), or in a place of your
   own outside this repo. Test: if the agent never needs the file to do the job the skill
   describes, it is not a reference.

10. **A skill ships hooks only when its own subject is a harness mechanism.** The default
    stands: a hook is tool-specific, a skill is portable, and hooks live under
    `plugins/<name>/hooks/`. One exception, and it carries four conditions, all of which must
    hold. The skill's subject must already be harness-specific, so portability is spent
    before the hook arrives. The core text above *Platform execution notes* must stay
    tool-agnostic. The hook must be named in *Platform execution notes*. The skill must read
    correctly for a tool that cannot run the hook, which makes the hook optional rather than
    load-bearing. No skill in the tree uses this exception. Before you use
    it, make sure that the hook does not need a human: an `ask` decision blocks a headless
    session (`claude -p`, an agent driven by another agent), because nobody can answer it.

11. **A `compatibility` claim does not have to be spotless, but it must be deliberate.** The
    Agent Skills spec carries six frontmatter fields: `name`, `description`, `license`,
    `compatibility`, `metadata`, `allowed-tools`. `argument-hint` and
    `disable-model-invocation` are Claude Code's own. Claude Code ignores a key it does not
    know, so the two mix without any error, but a strict packager for another destination can
    reject the file outright. Decide which a skill is and say so, rather than letting the
    combination happen by accident. The case in this tree:
    `plugins/ste/skills/simple-english/SKILL.md` names five harnesses in `compatibility`
    *and* sets
    `disable-model-invocation`, and both stay. Its content is genuinely portable — it ships a
    standalone system-prompt block for harnesses with no SKILL.md support — while the key
    stops Claude Code from auto-invoking a skill its `SessionStart` hook already injects.
    Dropping the claim would deny the portability; dropping the key would double-activate the
    style. If that file is ever packaged for upload elsewhere, strip the Claude-only keys at
    packaging time, not in the repo.

## Plugin Authoring Rules

1. Each plugin is a self-contained directory under `plugins/<name>/`.
2. Must include a `.claude-plugin/plugin.json` manifest with `name`, `description`, and
   `version`, and a matching entry in `.claude-plugin/marketplace.json`.
3. Plugin-scoped skills follow the same rules as top-level skills.
4. Hooks and slash commands are inherently tool-specific — document which tool(s) they target.
5. **Commands and agents load only as `.md` with frontmatter.** Claude Code globs
   `commands/` and `agents/` for `.md` and skips every other file without reporting it, so a
   command shipped as `.toml` or `.yaml` is not rejected — it never registers, and
   `claude plugin validate` still passes the plugin. `scripts/validate-skills.py` is the only
   layer that catches this; run it. A command's name comes from the plugin name plus the file
   name (`commands/install.md` in `my-plugin` is `/my-plugin:install`), and an agent's from
   its file name, which its `name` field must match.
6. **Confirm a component registered, rather than that nothing errored.**
   `claude plugin details <name>` counts skills, agents and hooks; a count of 0 where you
   shipped one means it did not load. No CLI lists commands, so prove a command by loading
   the plugin with `claude --plugin-dir <path>` and running it once.
7. **A plugin of the marketplace owner can live in a repository of its own.** This
   repository then holds its marketplace entry and nothing else of it, and the entry's
   `source` is an object in place of a path. Two forms are accepted:

   ```json
   {"source": "github", "repo": "<owner>/<name>"}
   {"source": "url", "url": "https://<host>/<path>.git"}
   ```

   - **The forms are closed.** The object carries `source`, `repo` or `url`, and an optional `sha`.
     Every other form (`git-subdir` included) and every other key fails, `ref` included.
   - **The entry carries no pin.** It follows the default branch of the outside repository,
     so a version bump there reaches users with no commit here. The same maintainer audits
     both repositories before each publication. A `sha` is optional: when it is there it is
     the full commit hash, 40 lowercase hex characters, and it freezes the plugin at that
     commit until a commit here changes it.
   - **The repository belongs to the marketplace owner.** The validator compares the owner
     in a `github` `repo` with `owner.name` in `marketplace.json`. A `url` has no owner
     field to compare, so the review confirms it. A plugin of another author does not take
     this route: it is vendored under `plugins/<name>/` with its `UPSTREAM.md`.
   - **One name, one home.** No `plugins/<name>/` and no `skills/<name>/` of the entry's
     name exists here. Rules 1 and 2 do not apply to such a plugin: its directory, its
     manifest and its tests are in its own repository, and its version comes from its own
     `plugin.json`.
   - **The entry's `description` equals the manifest's in the outside repository.** The
     validator opens no connection, so it cannot compare the two; when the description
     changes there, change it here.

   For such an entry `scripts/validate-skills.py` checks: `name` in kebab-case, a
   `description` that is present and within the 1024-character cap, the form and its keys,
   a well-formed `repo` (`owner/name`) or `url` (plain `https`, ending in `.git`, with no
   credentials, port, query or fragment), the owner, a `sha` when there is one, and the
   absence of a local folder of the same name. A placeholder fails: a `repo` or `url` that
   contains the word `placeholder`, or a `sha` of 40 zeros. The validator does not check
   that the repository exists.

## MCP Server Config Rules

1. Use the standard `mcpServers` JSON format.
2. Never hardcode absolute paths or secrets — use environment variable placeholders.
3. Include a README explaining what the server does and how to set it up.

## Naming Conventions

- Directory name and SKILL.md `name`: skill rule 2 above is the rule. `plugins/<name>/` and
  `mcp-servers/<name>/` follow the same lowercase kebab-case casing
- Roadmap filenames: [roadmap/README.md](roadmap/README.md)
- Standalone skill layout and manifests: [skills/README.md](skills/README.md)

## Commit Conventions

- Use conventional commits: `feat:`, `fix:`, `docs:`, `chore:`, `refactor:`
- Scope with the contribution type when relevant: `feat(skills): add git-release skill`

## Quality Expectations

- Skills should be **tested by the author** with at least one agent before submitting.
- Every merged skill is **functional**: it does the job its `description` claims. No
  placeholder or stub skills.
- Every skill is **documented**: the `SKILL.md` itself serves as its documentation.
- Before opening a PR, run the structural validator locally:
  `python3 scripts/validate-skills.py`. It checks `SKILL.md` frontmatter (`name` present, kebab-case,
  matching its directory; `description` present and within the 1024-character cap, with a
  warning that does not fail the run when it is over 400 characters), plugin
  manifests, `.claude-plugin/marketplace.json` (each entry's `description` must equal its plugin manifest's; an entry
  that points at an outside repository follows plugin rule 7), roadmap frontmatter (which `roadmap/README.md`
  defines, not this file), and the rule that every file under `commands/` and `agents/` is
  Markdown with frontmatter — the loader silently skips
  anything else. It prints `path: message` for every problem it finds — the same check CI runs on
  every PR and push to `main` (`.github/workflows/validate-skills.yml`). It reads structure
  only: prose quality and the skill's actual behaviour are yours to test.
- Security scanning runs in separate workflows (`security.yml`, `claude-plugin.yml`,
  `scorecard.yml`). [SECURITY.md](SECURITY.md) lists each layer and what it does not cover.
  Locally, run `python3 scripts/check-skill-trees.py`: CI rejects test, build and package
  files inside a skill tree.

## Repo hygiene — this repo is public

**Audit, then push only on confirmation.** Each `git push` MUST be preceded by an audit of
the change, and the user MUST confirm that push before it runs. An agent may run `git push`
only when both conditions hold:
1. The audit passed: `python3 scripts/validate-skills.py` passes, no hook or script holds a
   hardcoded network client or literal URL (except a documentation link, and the two
   exceptions in the network egress policy below), and the change
   holds no secrets, no personal identifiers, and no session identifiers.
2. The user confirms this push in the current session.

Print the audit result before asking for confirmation. An agent may use `--no-verify` only
when the user approves that use for the specific push. A plugin or
skill ships its functionality and its documentation, nothing else: no audit reports, no
process notes, no work logs.

`.githooks/pre-push` lists what a push would publish and asks `Push? [y/N]`. It is off until
you link it in your clone: `ln -s ../../.githooks/pre-push .git/hooks/pre-push`. After the audit
and the user's confirmation, an agent without a terminal runs `PUBLIC_PUSH_OK=1 git push`. Never
export that variable.

Write every file as if it were already public, because it is. Skills here are written from
real work, and that is the leak path: private detail travelling here as context.
De-identify at the point of writing, not in a later sweep.

| Write this | Not this |
|---|---|
| RFC 5737 addresses: `192.0.2.10`, `198.51.100.0/24`, `203.0.113.0/24` | An address from a real network |
| Placeholder hosts and users: `user@lab-vm-01` | A real hostname, login, or device serial |
| The technique, and the shape of the finding | The specific target it was found on |
| A fact about the tool, stated without a date | A dated work log, a session note, or a decision record |

The maintainer's public GitHub identity (`pepsi133`, `@pepsi133` in `CODEOWNERS`) is
deliberate and stays.

The check is manual and runs before every push. Note that a `git ls-files` sweep skips
**untracked** files, which is exactly where new writing lives. Check the file you are about
to add, not only the ones already in.

## Network egress policy — no endpoint the author chose

**The rule:** no skill, plugin, hook, or MCP config in this repo may send data to an endpoint
*its author* chose. Data may go to Anthropic through the user's own Claude Code session or
`claude` CLI (for example a `claude -p` subprocess that summarises or compresses), and to
endpoints **the user themselves** configures or names at use time.

| Allowed — the user chose it | Banned — the author chose it |
|---|---|
| Anthropic, through the user's own session or `claude` CLI | A service run by the plugin's own author, self-hosted or not. A plugin that ships a client for its author's backend is rejected on that ground alone, whatever else it does |
| A host the user supplies at use time — a URL passed to `WebFetch`, their own router in `skills/mikrotik-routeros` | Telemetry, analytics, crash reporting, "sync", any phone-home |
| An MCP server the user installs and configures — `mcp-servers/` and `templates/mcp-server/mcp.json` are configuration the user opts into, not egress | A third-party SaaS baked into a hook or script, keyed or not |

The grep-able floor: **a hook or script shipped in this repo contains no hardcoded network
client and no hardcoded URL other than a documentation link.** No `curl`/`wget`/`nc`, no
`ssh` to a fixed host, no `requests`/`httpx`/`fetch` aimed at a literal address. If the
destination is not something the user typed, configured, or named, it does not belong in the
file. Two exceptions follow below: one for a request to Anthropic, one for the text of a link.

A vendored third-party plugin is reviewed for egress at its pinned commit before it is added,
and again on every pin bump (each plugin's `UPSTREAM.md` carries the procedure). A plugin
that the marketplace serves from an outside repository (plugin rule 7) is not vendored and
carries no pin: this policy applies in its own repository, and the same maintainer audits
that repository before each publication.

CI does not yet assert the floor by grep over hook and script sources, so the check is
manual. The grep is the floor, the review is the check.

Why: Anthropic has already seen everything a Claude session produced, so sending it back is
no new exposure, and an endpoint the user picked is one they already trust. An endpoint the
*author* picked is a new trust boundary the user never agreed to.

### Exception 1: Anthropic, with the user's own Claude Code login

A shipped script may call an Anthropic endpoint directly, outside the Claude Code session,
with the login that Claude Code stored for the user. This is the only exception to the
rule. The grep floor has one more, for the text of a link (exception 2). Every condition below must hold:

- **Anthropic only.** The host is an Anthropic API host, named with the path in the
  plugin's own README. The endpoint is documented by Anthropic, or the README says that it
  is undocumented.
- **The user's own Claude Code login.** The credential is the one that Claude Code stored for
  this user, read from Claude Code's own credential store. Never an Admin API key, never a
  credential that the plugin asks for or keeps, never a third party's.
- **Opt-in and off by default.** Nothing is read and nothing is sent until the user sets an
  explicit configuration key. An environment variable or a default does not turn it on.
- **Read-only.** A request reads the user's own data. It changes nothing on the account.
- **The token stays put.** It is not written to disk, printed, logged, or sent to any other
  host: a redirect is refused.
- **Never in a hot path.** A status line render, a hook on every tool call and the like read a
  local cache. The request runs in a separate command, rate-limited, with a short timeout,
  and a failure keeps the cached value.
- **One script holds the network code.** The literal host appears in no other shipped code,
  and tests prove it. The plugin's README names the host and the path.

Why this exception exists: some figures of the user's own account, such as the
usage-credit spend of a subscription, exist only on the account. No payload field and no
transcript holds them. The request carries the user's own login back to the party that
issued it, the same party that already receives the whole session, and it returns the
user's own figures. No new party learns anything, and nothing on the account changes. An
Admin API key, a third-party service, or any endpoint of the author's choosing is still
banned. The only user today:
`plugins/bobby-statusline/bin/bobby-statusline-usage.py` (`api.anthropic.com/api/oauth/usage`).

### Exception 2: the text of a link to the user's own session

A shipped script may hold the literal prefix `https://claude.ai/code/session_` to print the
link to a session of the user. This is an exception to the grep floor only, not to the rule:
nothing is sent. Every condition below must hold:

- **Text only.** The script prints the link. It never opens or requests it, and it holds no
  network client.
- **The user's own session.** The id comes from Claude Code's own records on the user's computer.
- **This prefix only.** Another host or another path needs its own decision.
- **Private.** The skill says that the link goes only to a private place, never into a tracked
  file, a commit message or a public text. Tests use invented ids.

The only user today:
`plugins/session-manager/skills/session-manager/scripts/session_links.py`.

## Files You Should Not Modify

- `LICENSE` — MIT, do not change
- `CODEOWNERS` — managed by maintainers

`.claude-plugin/marketplace.json` is maintainer-managed, with one exception: adding or
removing **your own** contribution's entry is part of adding or removing the contribution,
and the validator fails if you don't. Change only that entry — never another's, and never
the top-level `name`/`owner`/`description`. An entry carries `name`, `source` and
`description` only, and `source` is `./skills/<name>` or `./plugins/<name>`. The one other
`source` is the object of plugin rule 7, for a plugin of the marketplace owner that
lives in a repository of its own. Maintainer review still applies (see `CODEOWNERS`).
