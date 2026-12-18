# herd-forge

Forge and drive a herd in Herdr: one agent per pane, one directory per agent, files as the
channel.

## Why it exists

`Bash` gives you a pipe. A pipe has no controlling terminal, so every interactive program
either refuses to start or runs in a mode that answers nothing. A Herdr pane is a pty, so
a REPL, an `ssh` password prompt, a TUI installer or a serial console all work there, and a
human can watch the same pane while an agent drives it.

More follows from that, and the skill covers each:

- A Claude pane started with `--dangerously-skip-permissions`, so an unattended herd does
  not stop on the first prompt. The forge reads the pane once and confirms the model and
  the permission mode before the pane gets any work.
- A pane per agent program: Claude in one, Codex or Copilot or Gemini in the next, pointed
  at one goal.
- A model and effort choice per role. Judgment work on `fable` or `opus --effort low`. Bulk
  work on `sonnet --effort high`.
- A herd that runs for hours. A pane that has delivered its unit of work is retired and a
  fresh agent takes over from its handover. Compaction is the fallback. A cheap steward
  pane sweeps the herd by reading, proposes each turnover, and runs the close test first.
- A liaison in every herd. The operator talks to it, it writes the herd report, and it
  carries messages when a second herd exists.

## What it is not

It is not a governance protocol. Evidence discipline, review gates and the rest live in
**herd-rigor**, as dials an operator turns on when a wrong answer costs more than a slow
one. herd-forge names no rule the operator did not ask for.

## Layout

| path | holds |
|---|---|
| `skills/herd-forge/SKILL.md` | the core. Read all of it once |
| `skills/herd-forge/reference/briefs.md` | the file you write for each agent |
| `skills/herd-forge/reference/interactive-panes.md` | driving an interactive program, console or device from a pane |
| `skills/herd-forge/reference/running-a-herd.md` | turnover, the steward's sweep, the close test and the compaction fallback |
| `skills/herd-forge/reference/liaison.md` | the liaison: operator front end, the herd report, and the channel between herds |
| `skills/herd-forge/reference/herdr-traps.md` | measured Herdr, compaction and account defects |

## Requirements

This skill drives [Herdr](https://herdr.dev), a terminal multiplexer for coding agents,
through its `herdr` command-line interface. Herdr is a separate tool and is not bundled
here.

- **Herdr**, installed and on your `PATH`, with `HERDR_ENV=1` inside the pane. Source and
  documentation: <https://github.com/herdrdev/herdr>.
- **A coding agent Herdr recognizes.** `herdr agent 2>&1` prints the list your build
  supports. The list goes to stderr, so a stdout-only capture comes back empty, and
  `herdr agent --help` does not print it at all.
- **`git`**, because the forge makes one repository per agent directory.
- **The `herd-delegation` and `agent-delegation` skills**, installed next to this plugin.
  The skill cites them for the single-pane layer and for the delegation protocol, and
  carries no copy. No manifest field loads them for you, so install both:
  `claude plugin install herd-delegation@skill-bazaar` and
  `claude plugin install agent-delegation@skill-bazaar`.

`herdr --skill` prints the Herdr command reference and is the authority on syntax. The
skill points at it rather than copying it.

## Install

```
claude plugin marketplace add /path/to/skill-bazaar
claude plugin install herd-forge@skill-bazaar
```

## Companion plugins

- **herd-rigor**, for evidence labels, absence controls, the review gate and a rule budget.
- **static-analysis-controls**, for counting and absence over a corpus of files or binaries.
