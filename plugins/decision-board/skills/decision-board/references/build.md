# Build a board, change the page

Read this only to build a board or to change or republish the page. `S`, `P1` to `P4` and `URL` are as in `SKILL.md`.

## Build a board

1. Read `references/data-model.md`, then write `.board/config.json`. `title` is required: the board's own name, never
   "Decision Board". `link_hosts` are the hosts of the links your cards carry (a card needs no link; a link it carries
   must point to one of them); leave it out when there are none. `tz` defaults to `UTC`; set `tz` to change it.
   Private values that hold for all the operator's boards on this machine (`tz`, `week_start`, `link_hosts`, `tags`,
   `checks`, `people`) go in the user file instead, outside every repository: its path is on the `config layers:`
   line of `check` (data-model.md, "The config"). All quick controls (`controls`) are off by default; turn on only
   what the operator asked for.
2. Run `node S page`. It writes `.board/board.html` titled `<title> [DB]` and refuses a missing or generic title.
3. Publish it with `P1`, passing the title the script printed. Record the URL.
4. Run `node S check --url URL` and pass the array. It makes the state, merges the config layers and prints the layer of
   each key, checks the config and the cards, and writes `meta/config`. Run it again after every config change.
5. Write the URL into `.board/README.md` and give it to the operator (a signed-in claude.ai session).
6. If `check` printed a `rules:` line, do what it says.

## Change the page

Database text reaches the page only through `textContent`, `fmtText` or `sanitizeRef`; the fields are in `SCHEMA`,
which the script reads.

1. An existing board gets its page republished before this version of the script is used on it. An older page labels the
   note box "Note or question", while `read` now takes a note without `?` as the operator's own answer, and its comment
   anchors are `card-<n>`, not `card-<id>`.
2. Republish only when the page file changes. `node S page` copies `assets/board.html` with the title set, and nothing
   else: cards, answers, guides and the config live in the database (the page reads `meta/config` live), so they never
   need a republish. A new plugin version or a new title does.
3. From the plugin root (`../..` from the skill folder) run `for t in tests/*-test.*; do node "$t" || break; done`; all must pass.
4. Keep one long-lived session as the one that republishes a board. A session that published the live version, from
   the same file path, needs no read for its next publish; the publishes of its own subagents pass too. This is measured.
5. A session that did not publish the live version hands the republish to one subagent, which does every step itself:
   the reader must be the publisher. Measured: such a subagent republished a 2490-line page and the main context paid
   nothing for the page. The steps: run `node S page`, publish with `P1` and `url: URL`, without `icon`, and take the
   refusal. It saves the full live source to a file and names it, and puts no page text in the context. If it names no
   saved file, call `action: "read"` once, then read the saved file. Read that file to its last line, merge your change
   onto it so no published content is lost (never rebuild from memory or a truncated copy), then publish again. A second
   publish without that read is refused again. Do not call `action: "read"` first: it returns about 700 lines inline on
   top of the saved file, and a `read` with `path` does not count as viewed. Never pass `force`.
6. `P1` passes the `capabilities` from `references/data-model.md`. Measured: a republish that omitted them kept the
   declaration, and the live source differed from the published file only by the platform's wrapper lines.

## Platform execution notes

Claude Code with the claude.ai `Artifact` tool.

- `P1`, publish: before the call, load the built-in skill `artifact-capabilities` once in the session; it is the authority
  on the syntax of the `capabilities` block and its access rules. Then `Artifact` with `file_path` the absolute path of
  `.board/board.html`, `title` the title `node S page` printed, `icon: "checklist"` (on the first publish only; leave it out on a republish, which keeps the icon), a one-sentence `description`, and
  `capabilities` from `references/data-model.md`, "Access rules". Keep the artifact private (the default).
- A republish to an existing `url` is refused until this session has read every line of the saved source of the live
  version, as step 5 says. While a comment notification for the artifact is pending, the refusal withholds the live
  source ("The live content was withheld here: a comment notification for this artifact is pending ... Read it with Artifact
  {action: "read"}"): then one `read` action saves it. The tool also withholds the live version while a
  wake-comment notification is pending, until the operator types a message in the terminal. Never pass `force`.
