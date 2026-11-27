# Clean up

Read this only when the operator asks for a clean up, or at the start of a working session. `S`, `P2` and `P3` are as
in `SKILL.md`.

`close` keeps a card on the board as closed; `purge` removes old closed cards. The routine rule: purge the cards that
closed before today, at the start of a working session or after a handled batch. The board then shows the open cards
and what closed today. Use `--closed-before <date 30 days ago>` only on a board where closed cards serve as a record.
An answer stays in `.board/decisions.md` either way, and `.board/purged/` keeps a copy of every card and row.

1. Dump `responses` and `batches` with versions.
2. Run `node S purge --closed-before <today> --dump .board/dump --reply -` with the replies of step 1 on
   stdin; `--ids <id>...` in place of `--closed-before` takes the named cards off even when open. Pass each array
   (confirm after the last one). The purge prints its deletes in batches of up to 50 writes: pass every batch. It first
   copies every card and row to `.board/purged/`; the cards stay in the state until `adopt` sees them gone.
3. Run `rm -rf .board/dump`, dump `cards` with versions (`P2`), then
   `node S adopt cards --dump .board/dump --dumped --reply -` with that reply on stdin, and pass its array if it prints one. Without
   this step the purged cards stay in the state, off the board.
4. If a purge write is refused or its reply lost, do what the `if refused:` or `if the reply is lost:` lines under
   that array say, in order: the purge first, then `cards`. If adopt stops and names a card, the operator changed
   its answer since the dump; the card stays on the board. Run the purge again later.

A purged id is retired for good: `sync` refuses a card file that carries it ("this id was purged; choose a new id"),
so an answer given once never attaches to another question. Post a new question under a new id. A `--source` file
(`board-refresh`) skips the row of a retired id with a `note: skipped` line, so one returning item does not block the
rest. When the source shows that item open again, post it under a new id, such as the old id with `-2`.

`check` prints the count of retired ids. Every command also adds to the ledger each id in `.board/purged/*/cards/`
that is not a card of the state, and remembers the folders it has read. So cards purged earlier are retired too.
Deleting those folders together with the state loses the ledger.

The id of a closed card that is still on the board stays free: post the refined question under that id.
