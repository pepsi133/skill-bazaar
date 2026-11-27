# Launch keys

A launch key is a link on a card that opens something on the operator's computer at once: a terminal
tab in a folder, a tmux session, an ssh tab, a Claude Code session, a project in an IDE. A small
helper program on that computer does the work. It is optional. A board without launch keys works
unchanged.

The helper is in the folder `launcher/` of this plugin, two levels above the skill folder. The
operator installs it by `launcher/README.md`. Never run its install script or its uninstall script:
tell the operator where the folder is.

## When to add one

Add a launch key only when the operator gave you the name, or told you to use the names of the
helper. A name is a key in the operator's own helper configuration. Never invent a name: a name that
the helper does not know opens nothing and shows the operator an error window.

Add a key when the card asks the operator to look at or do something in that place, for example
"attach to the session that waits for you". A card needs no launch key.

## The field

`launch` in a card file is a list of up to 6 keys:

```json
"launch": [
  {"action": "tmux", "name": "demo", "label": "Open the session"},
  {"action": "term", "name": "sample-project"}
]
```

| Field | Rule |
|---|---|
| `action` | One of `term`, `tmux`, `ssh`, `claude`, `ide` |
| `name` | The operator's name for the target: 1 to 64 of `a-z`, `0-9` and `-`. The first character is a letter or a digit |
| `label` | Optional text for the link: one line of at most 60 characters, no hidden, blank or direction characters, single spaces only. It must not read like the `action/name` of another key. The card always shows `action/name` after it |

A key holds names only. You cannot give a URL, a command, a path or a host: the page writes the link
`board-launcher://<action>/<name>` itself, and the helper looks both names up. `sync` refuses a key
with a different action or a name with other characters. It also refuses a label that the page will
not show as written. A URL with another scheme in `links` is refused.

A change of `launch` makes the card a new question, the same as a change of `links`: its revision goes
up and the operator answers again. The operator answered with the old keys in view, so do not change
the keys of an answered card without a reason.

## What the operator sees

- The key shows only on a device where the switch "Show launch keys on this device" at the foot of
  the board is on. A computer with a mouse starts with it on, a phone with it off.
- A click opens a new tab, and the browser asks whether it can open the helper. Chrome usually offers
  a tick box such as "Always allow", and does not ask again after the operator accepts it. Some setups
  ask on each click. Both are normal.
- Each artifact has its own frame address. The browser stores the choice to not ask again for that
  address, so the choice for one board does not cover another artifact.
- The address carries the `<artifact id>` and not the version of the page.
- A blank tab and nothing else means that the helper is not installed on this computer. The browser
  shows no question when the system has no handler for the scheme. The page cannot detect this.
- A key that you add or change while the board is open shows the tag "changed", and for 2 seconds it
  is text and not a link. The operator can then see that the target is not the one from a moment ago.
- The board gets no result from a click. A click is not an answer: never treat a launch key as
  done, and do not wait for it.

A card text can mention the "Always allow" tick box as optional. It must not make the tick box a
required step, because some setups ask on each click.
