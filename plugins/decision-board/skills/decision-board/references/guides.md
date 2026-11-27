# Guides

A guide is a page in its own tab: steps, an explanation, reference material or your status. It
asks nothing; a question goes on a card.

## Post a guide

1. Write the guide as Markdown, for example `.board/status.md`: `# Title`, then one `## ` heading per section.
2. Dump `guides` with versions. Run
   `node S guide .board/status.md --id status --kind status --dump .board/dump --reply -`
   and pass the array. `--kind text` is for steps; `--item <card id>` links a card.
3. When the work of a guide is done, run the same command with `--archive` (or `--delete`) in place of the
   file, and pass the array.

## The Markdown file

- The first line `# Title` sets the tab label; keep it short. Without it the label is the id.
- Each `## Heading` starts a section; text before the first heading is a section without a title.
- The section id comes from the heading: keep a heading stable, so only a changed section shows a
  new "updated" time.
- Section text uses the card text format (`references/cards.md`), or HTML for `--kind reference`.
- Labels: `Do: <topic>` for steps, `Learn: <topic>` for an explanation.

Post several guides one full round per guide: the guide command, pass its array, confirm. A second guide command
before the confirm is refused. Dump `guides` into its own folder (`--dump`), never the folder that a pending `ack`
needs: the dump step starts with `rm -rf`.

## The reply for `--reply -`

Pass the text of the `P2` reply as it came back. It holds one line per guide:
`- "backlog"  1204 bytes  version 2  ".board/dump/guides/backlog.json"`. Only such a line gives the script a
version. Never write a reply yourself: `[]` and JSON are no reply.

- The collection is empty: `P2` returns no guide line, and `--reply -` takes that text. A guide that is not in the
  dump is new, and the command prints a `set` with no `if_version`. The board refuses it if the guide exists: run the
  `if refused:` line.
- A guide that is in the dump needs its line. Without it the command stops.

## Kinds

| `--kind` | Use | Archive button |
|---|---|---|
| `text` | Steps or an explanation (default) | Yes |
| `status` | What you do and what waits on the operator. Its tab comes first and shows a dot when it changed since the operator looked | No |
| `reference` | Tables and inline SVG, for example a site record. Change it with the script only | Yes |

## The status guide

Keep one only when the config sets `status.guide` to `true`; the script then prints a `status guide:` line after `ack` and `guide --archive` that says when and how to update it. A status guide uses the id `status` and these four sections:

```markdown
# Status

## Blocked on you
- What waits on the operator, with the card title.

## Done
- What you finished since the last update.

## Agent does next
- What you do next, without the operator.

## Held
- What waits on something else, and on what.
```

## Reference HTML

The page keeps only this allowlist and drops the rest:

- Elements: text structure (`p`, `div`, `span`, `h1` to `h6`, lists, `pre`, `code`, `details`),
  inline marks, tables, and SVG shapes (`svg`, `g`, `path`, `rect`, `circle`, `line`, `polyline`,
  `polygon`, `text`, `defs`, `marker`, gradients, `use`). Any other element goes with its content.
- Attributes: layout and presentation attributes, `class`, `title`, `id`, `style`. A value with a
  backslash or `/*` goes, and so does any function except `url()`, `rgb()`, `rgba()`, `hsl()`,
  `hsla()`, and the SVG transform functions in `transform`.
- `url()` stays for a `#id` in the guide or an `https:` host on the config list `domains`. claude.ai
  blocks images from every outside host, so draw with inline SVG and `url(#id)`.
- `style` keeps only `color`, `background-color`, `border` and its parts, `margin`, `padding`,
  `width`, `height`, `max-width`, `min-width`, `font-size`, `font-weight`, `font-style`,
  `text-align`, `text-decoration`, `vertical-align`, `white-space`, `line-height`, `fill`,
  `stroke`, `stroke-width` and `display`, with plain values: no quotes, and no function except
  `rgb()`, `rgba()`, `hsl()`, `hsla()`.
- Links: `href` on `a` only, for `https:`, `http:`, `#` and relative targets, never `//host`.
  Elsewhere, such as on `use`, only a `#` target or a host on `domains`. Ids get the prefix `ref-`.
- A wide table scrolls in its own box. Use colours that read on light and dark, or `currentColor`.
