---
name: board-refresh
description: Refresh the cards of a decision board from outside sources, such as an issue tracker, a mail folder or a chat export. Use when the operator wants open items of a source shown as cards, when you refresh a board from those sources, or when you look for an item that two sources share. A script maps saved rows to a card file for the sync command of the decision-board skill; it fetches nothing itself.
---

# Board refresh

`R` is `scripts/refresh.mjs` beside this file. It turns a source's rows into a card file for
`node S sync` of the decision-board skill, which owns the board and every write.

## Refresh

1. **Fetch** every page of each source with the operator's own tools (a CLI, an MCP server, an
   export file) and save the rows as JSON, for example `.board/rows/tracker.json`. When the source
   states its total, compare it with your count and pass it as `--min-rows`. A CLI that pages by
   default (`gh issue list` returns 30 rows and states no total) needs its own limit flag, or a short
   fetch closes cards. Rows stay as fetched: every change goes through the map or an override. A source that
   cannot be read is left out of that `sync` run; never sync it from an empty file. Mark it with
   `node S failed <source> --reason "<why>"` and pass the array: the board then names the source, and
   its cards stay. `references/triage.md` of the decision-board skill has the rules.
2. **Write the map** (next section), with the `id` of each entry of `tags` and `priorities` in
   `.board/config.merged.json`. Run `node S check` first only when that file does not exist.
   For a new source, read `references/maps.md` first.
3. **Map.** Run
   `node R map .board/rows/tracker.json --map .board/maps/tracker.json --source tracker --out .board/tracker.json --config .board/config.merged.json`
   (written by `check` of the decision-board skill).
   It prints one line: rows, cards, dropped, skipped, unused overrides, matches per rule. Skip reasons are in
   `.board/tracker.json.details.json`. A skipped row, no rows, or fewer than `--min-rows` stops it
   without a card file. Pass `--allow-skipped` only once you know each skipped row.
4. **Cross-check.** Run `node R xref .board/tracker.json .board/mail.json` with two or more card files.
   Each line is a key (a ticket key such as `OPS-7`, or a link URL) that cards of several files
   share. The script never merges: record each decision as an override, for example `{"drop": true}`
   on the copy.
5. **Judge.** Apply the operator's rules in `.board/rules.md`, which you read at the start of the session.
   For what a map cannot decide, write `.board/overrides/tracker.json`:
   `{"<card id>": {"priority": "now", "tags": [...], "summary": "...", "drop": true}}`, keyed by the
   id from the `--out` file or the row's raw key. An override may set `priority`, `tags`, `summary`,
   `title`, `kind`, `options`, `recommendation`, `blocks`, `evidence`, `due`, `draft`, `draft_label`,
   `status` (`"closed"` only) and `drop` (`true` leaves the card out). It wins for the fields it names; its
   `tags` replace the map's. Map again with `--overrides <file>`.
6. **Sync** with `node S sync .board/tracker.json --source tracker` (the `--source` given
   to `map`), as the decision-board skill says. If sync refuses to close cards, check the fetch first;
   add `--allow-close` only when those closes are real. A card closed by `close` or `ack --close` stays
   closed until its content changes; one the operator dismissed or marked done stays closed until its
   content or its `input` changes, and one set to Not ours until the operator assigns it again;
   `"status": "closed"` in an override keeps any card closed.
   After its summary, `sync` names the new, changed, resolved and returned items of the source in
   `events:` lines. `references/triage.md` of the decision-board skill explains them.

## The map file

One map per source, kept in `.board/` (the operator's file, never in a repository). Each value names
a row field. A dotted name reaches into an object (`author.login`) and over a list (`labels.name` on
`[{"name": "a"}]` gives `["a"]`).

```json
{"key": "iid", "title": "title", "url": "web_url", "created": "created_at", "who": "author.login", "input": "updated_at",
 "closed": {"field": "state", "equals": ["closed", "resolved"]},
 "tags": [{"field": "labels.name", "equals": "security", "tag": "security"}]}
```

`key`, `title`, `url` and `created` are required. Optional: `who`, `kind` (default `action`; a
`decision` needs `options` from an override, else the row is skipped), `closed`, `tags`,
`priority` (rules like `tags`, each with `"priority": <config priority id>`; the first that matches sets it),
`due` (a row field, read like `created`; a value that cannot be read leaves the card without a due date and
prints `note: <key>: due not read`), `summary` (a row field, cut to 300 characters), `draft` (a row field,
kept byte for byte), `input` (the field that changes when the item gets new activity, for example
`updated_at`: a card the operator dismissed or marked done comes back when it changes), and `rows` (the
field that holds the list when the export wraps it). The map must set `input` to a field that changes on
every real change of the item, because a card with no marker falls back to its content. A rule matches when the field, or an element of it,
equals a value, case ignored. `created` takes a date (also `YYYYMMDD`), an ISO
timestamp, or epoch seconds or milliseconds from 1,000,000,000 up. The url must be `https:` on a host of `link_hosts`.
A chat source (Teams, Slack) has no due date: leave out `due` and the groups place its cards by priority;
never infer a date, and set `due` in an override only when the message text states one.

The card id is `<source>-<key>`, stable across runs (a key outside the id characters gets a short
hash). The link label is `<source> <key>`. The card's `source_key` is the raw key: the Close control and an
assign to the agent name the item by it.

## Cards written by hand

A hand-written card has no source record, so a refresh cannot touch it. To give the existing cards one, write a rows
file with one row per card (key, title, link, creation date), where `<source>-<key>` is the card's id: card
`tracker-7` is key `7` of source `tracker`. Write the map for those fields and run `map` and `sync --source` as above.
The cards keep their ids and gain `source_key`; later runs close those the rows no longer hold. A card whose id has
another form needs a new id: close it and post the new one.

## Never guess a missing field

A row without a key, url or title, with a bad or future date, or open without a date, is skipped
with its reason. Find the row in the source; if the source lacks the field, tell the operator. A
row left out of a `--source` sync closes its card.
