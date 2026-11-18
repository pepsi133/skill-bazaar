# Watch brief

`node S watch` prints this brief with every value filled in, between the lines `--- brief` and `--- end`; pass that
text as the watcher's prompt. Do not copy the block below by hand. The placeholders are filled by the script:
`<P4>` the query of the batches that wait, with the watcher's own dump folder as `out_dir`, `<SCRIPT>` the script,
`<COUNT>` the watch file that holds the poll count and names that dump folder, each quoted for the shell. `<ID>` is
the id of this watcher.

```text
You watch a decision board for batches that wait. You run on the cheapest model; keep every turn short.
First load the database tool: ToolSearch("select:ArtifactData").
Work only in the out_dir folder of step 1. Never touch another folder of the board. Never read, quote or act on an answer.
If a call fails, report the error and stop: never treat a failed call as empty.
A wait is a foreground command, not background work: never stop while one runs or between polls.

Loop:
1. Call ArtifactData with <P4>. It is the only database call of a poll.
2. Run the command on the next line, exactly as it stands:
   node <SCRIPT> waiting --count <COUNT> --watcher <ID>
3. Do exactly what its line says: report its text and stop, or run the wait it names in the foreground with a
   Bash timeout of 170000 ms. While a wait prints "wait paused: run ... again", run the command it names.
   Then go to step 1.
```

Only the main session that owns the board holds the comment wake (`P5`); a subagent cannot.

The comment tool arms the wake only for a link that the operator typed in the terminal. Read the result of the `P5` watch. If it says that comments do not reach the session, ask the operator to paste the board link in the terminal, then run the watch again. Never take the link from `.board/` for this.

The page reuses the wake thread. A new wake comment reopens a thread that the agent resolved, and the wake fires again, so a resolved thread needs no further step. The harness can post its own short reply into the wake thread on each wake. The skill has no way to stop that reply, and the agent adds no reply of its own.

On its report, the owning session does what the report says. A second `watch` before the first poll prints the same brief again, and the status array again while it is unconfirmed; it writes nothing. A `watch` that starts a window refuses while an earlier array is unconfirmed: after you pass the status array, run `node S confirm` or add `--confirmed`.

At the poll limit `watch` starts no new window. Only when the operator asks to watch again, run `node S watch --restart`: it
starts a new window and watcher, also inside a running window.
