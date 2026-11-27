# Triage

A triage board answers one question for the operator: what needs me now. Read this file when you post
cards to a board that the operator opens again and again, such as a board of open work items.

A published page from a template without these features shows none of them. To republish it, read
`references/build.md`, "Change the page".

## Needs you and info

The header of the board shows one count, "Needs you". It counts the cards that are open or changed, that
are not snoozed, and whose `kind` is not `info`. A second grey count, "Info", shows the open info cards.
It hides when there is none.

- Use `kind` `info` for a card that only tells the operator something. Its one option is "Acknowledge".
- Use `decision` or `action` when the operator must choose or do something.
- Never post a question as `info` to keep the count low. The operator trusts the count.
- Never post plain news as a `decision` or an `action`. Each such card raises the count for nothing.
- An answered card, a snoozed card and a card set to Not ours do not count.

"Needs you" is a button. A tap goes to the next card that needs the operator and flashes it. A further
tap goes to the card after it, and after the last card to the first again. The order is the order of the
All tab: group by group, then the `sort` of the config. So the config `groups` and `sort` and the
`priority` of a card decide which card the operator meets first. Put the most urgent work first.

## The card id

Every card shows its id in the row of its tags. The operator sees the card id on the card and can name a
card by it, in a note or in the terminal. So keep an id short and readable, and never change it.

## A source that failed

A refresh reads several sources. When the fetch of one source fails, the cards of that source are not
gone: you only cannot see their items now.

1. Leave the source out of that `sync` run. Never sync it from an empty or a partial file: `sync --source`
   closes every card of the source that the file lacks.
2. Run `node S failed <source> --reason "<why>"` and pass the array. `<source>` is the word you give to
   `sync --source`. You can name several sources. The reason is one short line, at most 200 characters,
   for example `HTTP 503 from the tracker`. Never put a token, a password or a private address in it.
3. Sync the other sources as usual.

The board then shows one bar at the top with a line for each failed source: its name, the time of the
first failure and the reason. The cards of the source stay as they are.

- A source that fails again keeps the time of its first failure. A new `--reason` replaces the old one.
- The next `sync` with that `--source` clears the mark, also when no card changed. You do not clear it
  yourself after a fetch that worked.
- `sync` refuses a file for a marked source when the file lacks an open card of that source. The first
  read after a failure can be partial. Add `--allow-close` only when the fetch held every row.
- The line that reports the cleared mark shows how many cards of the source the `sync` closed.
- `sync` refuses a file without an open card for a marked source, also with `--allow-close`. If the
  source is read again and holds no open item, run `node S failed --clear <source>` first.
- `node S failed --clear <source>` also removes the mark of a source that you no longer read.
- `node S failed` with no argument lists the marked sources and writes nothing.
- `check` prints the same line for every marked source, with the time of its first failure. `read`
  prints one line with the number of marked sources. Fetch a marked source again on the next refresh.
- Every session that writes one board must use the same plugin version. A script that does not know
  failed marks writes the cards without them, and the bar hides until a script that does writes them
  again.
- `sync --source` and `failed` take the same names: 1 to 40 of `a-z 0-9 _ - . ~ @ +`.
  Both refuse the reserved names `__proto__`, `constructor` and `prototype`.

## New, changed, resolved and returned items

After its summary line, `sync` names what changed in each source that it read with `--source`. You do
not compare card files yourself. A sync without `--source` prints no such line.

```
events: tracker baseline, 40 items recorded, none reported as new
events: tracker new 2: ops-41, ops-42
events: tracker changed 1: ops-7
events: tracker resolved 1: ops-3
events: tracker returned 1: ops-9
```

- `baseline`: the first sync of a source that the board does not know. It names no item as new.
- `new`: the board held no card with this id before.
- `changed`: the `input` of the item differs from the stored one. A card without an `input` is changed
  when its content changes. White space at a line end or a field end of `title`, `summary` or
  `evidence` is no content, so such a change keeps `rev` and is no event. `cards.md` states the rule.
- `resolved`: the source no longer holds the item, and this `sync` closed its card.
- `new` and `changed` name only a card that is open after the `sync`. A card that you closed stays silent.
- `returned`: the card was closed, and this `sync` opened it again. An item that its source holds again
  after it was resolved is returned, not new. The summary line counts the same card as reopened.
- An item has one kind in a `sync`. A returned card is not named as changed too.
- A purged id that its source holds again has no event. Its `note: skipped` line stands beside the
  events lines.
- No line means no event. A list shows at most 20 ids, then the count of the rest.
- `events: 2 earlier syncs of tracker wait, see sync --events` follows the events of a source when
  earlier events of it are not acknowledged. "Events that nobody read" below explains them.
- A `sync` that is refused prints no event and changes no stored one. A source that you left out after
  a failed fetch has no line, so an outage never reads as resolved.
- The board knows a source when the state holds its list of events, also an empty one, or a card of it.
  A state that was lost starts with a baseline again. After `adopt cards`, the cards of the board are
  the baseline.

### Events that nobody read

The state keeps the events of every `sync` until you acknowledge them. A later `sync` adds its events
and replaces none. So the events of a `sync` whose output was lost are still there.

```
events: tracker sync of 2026-02-01T12:00:00+00:00
events: tracker new 1: ops-41
events: tracker sync of 2026-02-01T13:00:00+00:00
events: tracker resolved 1: ops-3
events: mail none
events: stamp 3f9a1c2b7d10 covers every line above. After you handled them: node S sync --events --ack 3f9a1c2b7d10
```

- `node S sync --events` prints the events that are not acknowledged, with every id. It writes nothing.
- A line `events: <source> sync of <time>` stands before the events of each `sync`, oldest first.
- `events: <source> none` means that the board knows the source and no event waits.
- The last line names the stamp of this printing. One stamp covers every source. No stamp line
  means that no event waits.
- `node S sync --events --ack <stamp>` removes the events that the printing with that stamp held. It
  prints `events: acknowledged, 2 syncs of 1 source. The list is empty now`, with its own counts.
- The events of a `sync` that ran after that printing stay. The line then ends with
  `1 later sync stays, see sync --events`. Print again, handle them, and acknowledge the new stamp.
- `--ack` with no stamp is refused. So is a stamp that no printing of the stored events has: the
  stamp is old, a `sync` ran in the same second as the newest printed one, or the list merged its
  oldest entries. A refusal removes nothing. Print the events again and use the new stamp.
- Acknowledge only after you handled every line of that printing. A source stays known after it.
- The state keeps the last 10 syncs with events for each source. An older one merges into the oldest
  kept entry, and no id is lost. The line of that entry then ends with
  `, with 3 earlier syncs merged into it`, and the entry can name one id under two kinds.
- A state with one object for each source reads as one entry with no time. Its line reads
  `events: <source> sync at a time that is not recorded`.

## A card kept as a note

Every card has the link "Keep as a note". One tap adds a free note about the card with the text
`Keep as a note: <card title>`. The note goes out with the next batch. A second tap, or Remove in the
note list, takes it back before the Send. The operator types nothing, and can still write a free note
about the card in the note box.

The page marks the note document with the field `kept: true`. A note that the operator typed does not
have the field. The copy of a note in a batch holds `text` and `item` only, so the batch does not
carry the mark. `read` prints the note as a `note` line with `item "<card id>"`, like every free note
about a card. In a batch only the text tells a kept note from a typed one, and the operator can type
the same words.

- A kept note is not an answer. Never close the card for it, and never treat the card as answered.
  The card stays in "Needs you" or "Info" until the operator answers it.
- It means: the operator wants to keep this item and come back to it. Do with it what `.board/rules.md`
  says for kept notes.
- If the rules name no place for kept notes, ask the operator once where they go, and add the answer to
  the rules as `references/rules.md` says.
- It works on an info card too: the operator can keep the item and acknowledge the card later.
