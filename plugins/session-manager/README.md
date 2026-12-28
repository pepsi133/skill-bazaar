# session-manager

One session coordinates many others for you: it reads your answers on the decision board, passes them on in your exact words, keeps a list of all sessions and saves a resume command before it closes one. It does not do the work of the sessions.

For a small ad-hoc job, such as "open a session in this folder", use the plugin `session-operator`. This plugin uses its steps to start a session, so install both.

| Plugin | Why |
|---|---|
| `session-operator` | The steps to start a session in tmux |
| `decision-board` | Cards, answers and the page with the session list. Without it, the manager asks in the chat |
| `limit-guard` | Optional. Pauses work at a usage limit |

## Contents

- `skills/session-manager/SKILL.md`: the role, the loop and the rules.
- `skills/session-manager/references/brief-template.md`: the text that starts a new session.
- `skills/session-manager/scripts/sessions.py`: state, relay, read, close and index.
- `skills/session-manager/scripts/session_links.py`: the browser link and the terminal link of a session, as fields for a card.
- `tests/`: tests with stand-ins for Claude Code, tmux and ps.

Requirements: Python 3.9 or later. The terminal link and `read --screen` need tmux. Typed relays and closing need tmux 3.7 or later: an older one does not say if a program takes a bracketed paste, so the script refuses and types nothing.

## Install

```bash
claude plugin marketplace add pepsi133/skill-bazaar
claude plugin install session-manager@skill-bazaar
claude plugin install session-operator@skill-bazaar
```

## Start

1. Make a private folder for the manager, and start a session there.
2. Say "Be the session manager". The script makes `.session-manager/` in that folder and keeps it out of git.
3. If you want, write `.session-manager/config.json`. The script never writes this file. If you make the folder by hand, use `chmod 700`: the script refuses a folder that other users can open.

```json
{
  "protected": ["never-touch-this"],
  "typed_relay": false,
  "first_sentence": "This is the session manager ({manager}).",
  "models": {
    "small: search and read": "<model>, low",
    "middle: clear steps, builds, research": "<model>, medium",
    "large: hard design, unclear faults, security": "<model>, medium"
  },
  "limits": {
    "memory_free_mb": 1500,
    "disks": [{"name": "system", "path": "/", "free_gb": 10}],
    "connections": {"address": "192.0.2.10", "max": 150}
  },
  "timer_minutes": [15, 30, 60],
  "read_after_minutes": 30
}
```

All keys are optional. In `protected`, a session id is safer than a name, because a session can get a new name. `state` lists each entry that matches no running session. The table `models` is yours: model names change, so the skill holds none. `disks` takes a `command` (a list of words that prints the free GB) in place of `path`, for a system that reports a wrong value.

## Cards by place and time

Each card gets one tag for the place where you must be, and one tag for the time that it takes you. With one tab for each place, you see at once what you can do where you are.

The places are yours, so they are in the settings of your board (`.board/config.json`), not in this plugin. An example:

```json
{
  "+tags": [
    {"id": "place-desk", "label": "Place: desk"},
    {"id": "place-workshop", "label": "Place: workshop"},
    {"id": "place-any", "label": "Anywhere, only an answer"},
    {"id": "time-5", "label": "About 5 min"},
    {"id": "time-15", "label": "About 15 min"},
    {"id": "time-30", "label": "About 30 min"},
    {"id": "time-60", "label": "1 hour or more"}
  ],
  "tabs": [
    {"id": "p-desk", "label": "At the desk", "match": {"tags": ["place-desk"]}},
    {"id": "p-workshop", "label": "In the workshop", "match": {"tags": ["place-workshop"]}},
    {"id": "p-any", "label": "Answer anywhere", "match": {"tags": ["place-any"]}},
    {"id": "other", "label": "Other", "rest": true}
  ]
}
```

Use only place tabs and the tab `other`. A tab that matches a `source` takes its cards before a tab that matches a tag.

## Parked topics

Answer a card with "park this" when you do not want to see a topic for now. The manager closes the card and adds the topic to one page on the board, "Parked", with your exact words. It does not remind you and starts no work on it. Ask for the topic when you want it back. If you name a date or a condition, the manager brings it back then.

## How your answers reach a session

Claude Code never takes a message from another session as your consent. So there are two ways:

- **Message between sessions**, for all normal traffic. Claude Code can hold it: by default when only one of the two sessions bypasses permission prompts. `crossSessionInbound: "accept"` in your settings stops that. With `accept`, each local session can give work to each other one, but never an approval.
- **Typed relay**, for an answer that approves a step. The script types the text into the tmux terminal of the session, so the session sees it as typed by you. It is off by default. Set `typed_relay` to `true` to switch it on.

Know the risk before you switch it on: a wrong or false relay then looks like your own word. The text always names its source, so you can check it, and `relays.jsonl` keeps each one. The script refuses when the session works, waits at a prompt, is protected or has text in its input line. It never repeats a text by itself.

The automatic permission mode can still refuse a relayed approval. You can write a rule for it in your own settings that accepts the fixed first sentence. The plugin does not write that rule, and the manager must not ask for it.

## How a result reaches the manager

Sessions often finish without a message to the manager, so nothing depends on one. The manager reads the last answer of a session itself with `sessions.py read`, from the transcript, and the terminal text when it is necessary. A relay without a result, or a task that still runs, shows in `state` as "Read these sessions" after `read_after_minutes`. The default is 30.

Reading types nothing. A session in `protected` is not read, not typed into and not closed. `state` and the session list still show its name and status. After a session ended, its id and each name in the records still protect it from reading, also its tmux name. `state` and `read` save the names. A name that changed after the last of these commands is not known, so the id is the safest entry in `protected`.

## Links to a session

`session_links.py <tmux session name>` prints two fields for a card. It only reads.

- **Browser:** the Remote Control page of the session. It works on a phone. The board needs `claude.ai` in `link_hosts`. The address comes from a record in the transcript that Claude Code does not document, so a later version can change it. The script then gives the terminal link only. It cannot see if Remote Control is still connected. If Claude Code does not list the main session of the pane, but lists a session that it started, the link opens that one.
- **Terminal:** a key for the launcher helper of `decision-board`. The helper opens a name that you listed, or each running session when you set `tmux_running` there.

The address is private. Keep it on the private board.

## Data

The scripts open no network connection. They call `claude`, `tmux`, `ps`, `ss` and the commands that you put into `disks`, and they read the transcripts of your sessions on this computer. For a blocked background session, `state` reads the reason from `jobs/<id>/state.json` in the Claude Code folder. Claude Code does not document that file, so the reason can be absent in a later version. `.session-manager/` holds your words, session names and folders in plain text.
