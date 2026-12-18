# memory-dream

Clean up a Claude Code auto-memory folder with a human gate. `/memory-dream:dream` reads the
folder and writes a Markdown proposal with one checkbox per item. `/memory-dream:wake`
applies only the items that you ticked, after a full snapshot of the folder. No item deletes
a file.

Targets: **Claude Code only.** The memory folder layout, the slash commands and
`.consolidate-lock` are Claude Code surfaces.

## Why it exists

Claude Code writes memory one fact at a time and does not revise it. Over many sessions the
folder collects duplicates, relative dates that go stale ("recently"), orphan files and
broken index lines. Claude Code has an undocumented background consolidation
(`autoDreamEnabled`). That pass edits and deletes memory files directly, with no proposal
and no review. This plugin is the reviewed alternative:

- The model proposes, you tick, and a script applies.
- The script takes a snapshot first, moves removed files to an archive folder, and can roll
  back.
- A deterministic secret scan blocks any item whose text holds a secret-like string.

Run one consolidator per folder. If you use this plugin, set `"autoDreamEnabled": false` in
your Claude Code settings. The plugin also refuses to run while `.consolidate-lock` in the
memory folder is fresh.

## Commands

| Command | What it does |
|---|---|
| `/memory-dream:dream [--memory-dir PATH] [--remember PATH]` | Scans the memory folder, reads every fact file, and writes a proposal. Changes no memory file. |
| `/memory-dream:wake [proposal.md]` | Shows a dry run, then applies the ticked items. Without a path it takes the newest proposal. |
| `/memory-dream:wake rollback [--snapshot NAME]` | Restores the memory folder from a snapshot. |

Without `--memory-dir`, the memory folder is located the way Claude Code does it:
`autoMemoryDirectory` from the user settings when it is set, else
`~/.claude/projects/<slug>/memory/`, where the slug is the main repository root (shared by
all worktrees) with every non-alphanumeric character replaced by `-`.

`--remember PATH` adds the files of a `.remember/` folder (from the `remember` plugin) as
read-only context. No item can target them.

## The proposal

`dream` writes `DREAM-<UTC timestamp>.md` into the state folder (see *Files*). Each item
has an id, an operation, a title, the rationale, a short description of the change, the new
file content, and a JSON block that `wake` reads. To approve an item, edit its line:

```
- [ ] apply D1      becomes      - [x] apply D1
```

| Operation | Effect |
|---|---|
| `merge` | Writes the merged file. Moves the other sources to the archive folder and removes their `MEMORY.md` lines. A new target gets its index line. |
| `rewrite` | Replaces one file, or `MEMORY.md`, with the new content. |
| `archive` | Moves files to the archive folder and removes their `MEMORY.md` lines. |

There is no delete operation. Items that the model could not support with a check carry an
`[UNVERIFIED]` title prefix. Contradictions that the evidence does not settle appear as
notes, not as items.

## Safety checks in `wake`

For each ticked item, right before it applies:

1. **Structure.** File names are bare `*.md` names inside the memory folder. Symlinks,
   `..` and `MEMORY.md` as a merge or archive target are refused. A fact file must keep
   frontmatter with `name` and `description`.
2. **Drift.** `render` records the sha256 of every file that an item reads. If a file
   changed after the proposal was written, the item fails and the file stays as it is.
3. **Secrets.** The secret scan runs again on every text field of the item, also when
   `render` found nothing. A hit blocks the item. The scan reports the pattern and the line,
   never the value.
4. **Preview.** The new content that `wake` writes comes from the item's JSON block. It
   must equal the content preview that you read. If one of the two was edited, the item
   fails. To change an item, run `dream` again.
5. **Locks.** A fresh `.consolidate-lock` (younger than 1 hour, or
   `MEMORY_DREAM_LOCK_MAX_AGE` seconds) stops the run, also when it appears during the
   run. A second `wake` or `rollback` for the same folder is refused while the first runs.

Only a line `- [x] apply D<n>` under the heading of item `D<n>`, outside a code block,
counts as a tick, once per id. Notes and rationales are quoted, so a tick in their text does
not count. `wake` applies a proposal only from the `proposals/` folder of the memory
folder that the proposal names.

When an item moves a file out, `wake` removes each `MEMORY.md` line whose `.md` links
all point at moved files. A line that also links a file that stays is kept.

The secret scan covers private-key headers, AWS, GitHub, GitLab, Anthropic, OpenAI-style,
Slack, Google, Stripe keys, JWTs, bearer tokens, URLs with credentials, and
`key = value` assignments where the key names a password, token, secret or API key. It is
pattern-based, so it can miss a secret in an unknown format, and it can block prose that
looks like an assignment. If a memory file must hold a secret, remove it from memory by hand:
an item that carries it never applies.

## Files

All state lives outside the memory folder, so Claude Code never loads it as memory:

```
~/.claude/memory-dream/<folder>-<hash>/
├── proposals/DREAM-<ts>.md     proposals, each with a wake log appended after a run
├── snapshots/<ts>/             full copy of the memory folder before each apply
├── snapshots/<ts>-pre-rollback/
├── archive/<ts>/               files that merge, archive or rollback moved out
└── payload-<ts>.json           the model's input to render
```

`MEMORY_DREAM_HOME` moves the root. Nothing is deleted automatically. Remove old snapshots
by hand when you no longer need them.

## Network and data

The plugin's own code opens no connection: no HTTP client, no `claude -p` subprocess, no
service. The reasoning in `/memory-dream:dream` runs in your Claude Code session, so the
memory content that the session reads reaches Anthropic through that session, as any file
read does, and nobody else.

## The helper script

`bin/memory_dream.py` is standard-library Python 3 and runs without Claude Code:

```bash
python3 bin/memory_dream.py locate [--project DIR]
python3 bin/memory_dream.py scan --memory-dir DIR [--remember DIR]
python3 bin/memory_dream.py render --memory-dir DIR payload.json
python3 bin/memory_dream.py apply [--dry-run] [proposal.md]
python3 bin/memory_dream.py rollback --memory-dir DIR [--snapshot NAME]
python3 bin/memory_dream.py list --memory-dir DIR
```

Exit codes: 0 success, 1 error, 2 invalid input, 3 locked, 4 some items failed or blocked.

## Tests

```bash
python3 -m unittest discover -s plugins/memory-dream/tests -v
```

The tests build throwaway memory folders in a temporary directory. They cover the scan, a
render that changes no memory file, apply of ticked items only, drift, the secret block,
fake ticks, the lock refusal, rollback, and a check that no shipped file names a network
client.

## Credits

The dream and wake split, the snapshot before apply and the no-`rm` rule come from
[timoncool/dream-skill](https://github.com/timoncool/dream-skill) (MIT). See
[UPSTREAM.md](UPSTREAM.md).
