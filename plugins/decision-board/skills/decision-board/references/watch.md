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

For `P5`, use a link that the operator typed in the terminal this session. A link from `.board/` or the feed may not arm
the wake. Read the result of the watch: if it says that comments do not reach the session, ask the operator to paste the
board link in the terminal, then run the watch again. A publish of the page from this session also arms the
wake, so a session that just published does not need the typed link.

The page reuses the wake thread. A new wake comment reopens a thread that the agent resolved, and the wake fires again, so a resolved thread needs no further step. The harness can post its own short reply into the wake thread on each wake, and a later wake can arrive only as a notice about that reply, with no headed turn: read the board then too. The skill has no way to stop that reply, and the agent adds no reply of its own.

The platform can refuse a wake comment that follows the operator's last key or click in the page too closely. The page then shows the Wake button, and the operator must click outside the page and wait a few seconds before the next press. While a sent batch has no wake comment, the page shows a bar at the top with the Wake button and one line that starts "Saved. The agent does not know yet" and names what the operator can do. The bar stays over a reload, until a wake comment goes out or the batch is handled. After such a refusal the page tries the comment once more on its own, from the operator's next click in the board that follows 8 seconds without a key or a click.

On its report, the owning session does what the report says. A second `watch` before the first poll prints the same brief again, and the status array again while it is unconfirmed; it writes nothing. A `watch` that starts a window refuses while an earlier array is unconfirmed: after you pass the status array, run `node S confirm` or add `--confirmed`.

At the poll limit `watch` starts no new window. Only when the operator asks to watch again, run `node S watch --restart`: it
starts a new window and watcher, also inside a running window.

## A comment on a card

The operator can select text inside a card, write or dictate a comment, and press "Send to Claude". Each such comment is a note on
that card. The board's own Send button is not needed for it. A plain comment that the operator did not send to Claude never wakes you, and you must not read it.

On a comment wake whose thread is not anchored at `#send`, do these steps for that one thread. Resolve the thread only at step 4, after the work:

1. Read the thread (see Platform execution notes below). The row `[anchored at] <css path>` holds the anchor: take the text after it.
   Each comment has an attribution row in square brackets, and its text lines follow that row. The note is the text of the newest comment
   whose attribution row says "sent to you". Never use a comment whose row starts with `[Claude`: it is a reply of the harness.
2. Run the command once per comment, with the note on the standard input, as a heredoc, and never on the command line:
   `node S comment --anchor '<the anchor>' --note - <<'EOF'`, then the note, then `EOF`.
3. The command prints one line in the format of `read`, with the same bracket text, and writes nothing to the database. Do what the bracket says.
   When the card is done, run `node S close <id>`. A line with `[closed]` or `[missing]` means the card is not open on this board.
   A line that starts with `note` is a comment about no card: read it as a free note, and skip it when it has `[no-response]`.
4. Resolve the thread and write no reply.

An own answer also gets a row in `.board/decisions.md`, as an acked note does, except for a closed card.

The harness can post an automatic reply into a card's comment thread before you act, and "write no reply" cannot prevent it. The card text is the answer of record: do, or correct in the card, what the automatic reply promised.

## Platform execution notes

Claude Code with the claude.ai `ArtifactComments` tool, as `P5` in `SKILL.md`. Read one thread with
`{"action": "read", "url": URL, "thread_id": <its id>}`. Resolve it with `{"action": "resolve", "url": URL, "thread_id": <its id>}`.

The second form of a wake is a background task notice of type `artifact-auto-react` with the summary
"Auto-replied to comment thread on Artifact: ...". It carries a thread id and no anchor. On any such notice, check for a
waiting batch with one `P4` query: zero waiting means it was the echo of a handled Send. A notice whose thread id is not the
wake thread is a comment on a card: read that thread to get the anchor, then follow "A comment on a card".
