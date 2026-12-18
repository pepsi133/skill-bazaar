---
description: Apply only the ticked items of a memory-dream proposal, after a full snapshot; or roll back to a snapshot. Never deletes a file.
argument-hint: "[proposal.md | rollback [--snapshot NAME]] [--memory-dir PATH]"
disable-model-invocation: true
---

Apply a memory-dream proposal. The user's ticks in the proposal file are the approval. Apply
nothing else, and never tick an item for the user.

The helper is `${CLAUDE_PLUGIN_ROOT}/bin/memory_dream.py` (call it `MD` below). Run it with
`python3`. Arguments the user gave: `$ARGUMENTS`.

## Rules

- Change memory files only through `MD apply` and `MD rollback`. Do not edit, move or delete a
  memory file with any other tool in this command.
- Do not edit the proposal file. If an item fails, report it; do not retry it with changes.
- Do not run `rm` on anything under the memory folder or the memory-dream state folder.

## Apply

1. If the arguments start with `rollback`, go to *Rollback*.
2. Run `python3 MD apply --dry-run [<proposal>] [--memory-dir PATH]`. With no proposal path,
   the script takes the newest proposal for the located memory folder.
   - Exit code 3: Claude Code's own consolidation holds `.consolidate-lock`, or another apply
     runs. Tell the user and stop.
   - Exit code 2: show the message and stop.
   - If `ticked` is empty, tell the user that no item is ticked, name the proposal file, and
     stop.
3. Show the user the dry-run plan: what will apply, what fails and why, what is blocked by
   the secret scan, and what stays unticked.
4. Run `python3 MD apply [<proposal>] [--memory-dir PATH]`. Exit code 4 means that some items
   failed or were blocked; the others applied.
5. Report from the JSON output: applied items with their detail, failed and blocked items
   with their reason, the snapshot path and the archive path. Tell the user that
   `/memory-dream:wake rollback` restores the memory folder from that snapshot.

## Rollback

1. Run `python3 MD list [--memory-dir PATH]` and show the snapshots.
2. Run `python3 MD rollback [--snapshot NAME] [--memory-dir PATH]`. Without `--snapshot`, it
   restores the newest snapshot that `apply` took. Rollback first takes a snapshot of the
   current state, and moves files that the snapshot does not hold to the archive folder.
3. Report the restored snapshot, the pre-rollback snapshot and every file moved to the archive.
