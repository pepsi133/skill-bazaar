// Text checks of the agent-facing files: SKILL.md, the references, the board-refresh skill and the example config.
// Run: node tests/skill-text-test.js. Exits 1 on the first failure.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
const SKILL = path.join(ROOT, "skills", "decision-board");
const REF = path.join(SKILL, "references");
const read = (...p) => fs.readFileSync(path.join(...p), "utf8");
// The text from a heading to the next heading of the same level, or to the end.
const section = (text, head) => { const i = text.indexOf(head); assert.ok(i >= 0, head); const j = text.indexOf("\n## ", i + head.length); return text.slice(i, j < 0 ? undefined : j); };
let n = 0;
function ok(name, fn) { fn(); n++; console.log("ok " + n + " " + name); }

ok("data-model.md names the config layers", () => {
  const md = read(REF, "data-model.md");
  for (const s of ["config.local.json", "BOARD_USER_CONFIG", '"+tags"', "config.merged.json"]) assert.ok(md.includes(s), s);
});
ok("board-refresh maps with config.merged.json and takes the config ids from it, running check only without it", () => {
  const md = read(ROOT, "skills", "board-refresh", "SKILL.md");
  assert.ok(md.includes("--config .board/config.merged.json"));
  const step2 = md.slice(md.indexOf("2. **Write the map**"), md.indexOf("3. **Map.**")).replace(/\s+/g, " ");
  assert.ok(step2.includes("`tags` and `priorities` in `.board/config.merged.json`"), step2);
  assert.ok(step2.includes("Run `node S check` first only when that file does not exist."), step2);
  assert.ok(!md.includes("config ids:"), "no refresh reads the check output for the ids");
  assert.ok(!md.includes("--config .board/config.json") && !md.includes("--config board/config.json"));
});
ok("config.example.json parses, names only example.com hosts, and holds three example checks", () => {
  const ex = JSON.parse(read(SKILL, "assets", "config.example.json"));
  for (const h of ex.link_hosts) assert.ok(/(^|\.)example\.com$/.test(h), h);
  const texts = [];
  const walk = (x) => { if (typeof x === "string") texts.push(x); else if (x && typeof x === "object") Object.values(x).forEach(walk); };
  walk(ex);
  for (const t of texts) for (const u of t.match(/https?:\/\/[^\s"]+|\b[a-z0-9-]+(\.[a-z0-9\\-]+)+\.[a-z]{2,}\b/gi) || []) {
    const host = u.replace(/^\^?https?:\/\//, "").split("/")[0].replace(/\\/g, "");
    assert.ok(/(^|\.)example\.com$/.test(host), u);
  }
  assert.equal(ex._examples.checks.length, 3);
  assert.ok(read(REF, "data-model.md").includes("### Checks"));
});
ok("build.md: the build names the config layers line", () => {
  const build = section(read(REF, "build.md"), "## Build a board");
  assert.ok(build.includes("config layers:"));
  assert.ok(!build.includes("every card needs a link"));
});
ok("SKILL.md names the operator rules and when to read them; rules.md holds the card flow", () => {
  const skill = read(SKILL, "SKILL.md");
  for (const s of ["## Operator rules", "`.board/rules.md`", "Read it at the start of each session and when a", "references/rules.md", "`[rule]`", "`[standing]`"]) assert.ok(skill.includes(s), s);
  assert.ok(!skill.includes("guide .board/rules.md") && !skill.includes("guide board/rules.md"));
  const rules = read(REF, "rules.md");
  for (const s of ["## Start the rules", "Add it", "Add it with my change, see note", "Leave it out", "source", "rules-cards.json"]) assert.ok(rules.includes(s), s);
  assert.ok(section(read(REF, "build.md"), "## Build a board").includes("printed a `rules:` line"));
  assert.ok(read(ROOT, "skills", "board-refresh", "SKILL.md").includes(".board/rules.md"));
  assert.ok(!read(REF, "watch.md").includes("rules.md"));
});
ok("links are optional in cards.md and build.md", () => {
  const cards = read(REF, "cards.md");
  assert.ok(cards.includes("Optional. Up to 10") && !cards.includes("Required. 1 to 10"));
  assert.ok(!read(REF, "build.md").includes("every card needs a link"));
});
ok("cards.md states the raw-text rule of draft", () => {
  const cards = read(REF, "cards.md");
  assert.match(cards, /\| `draft` \|[^\n]*no preface[^\n]*byte for byte/);
  assert.match(cards, /\| `draft_label` \|/);
});
ok("rules.md puts the rule text in draft", () => {
  const rules = read(REF, "rules.md");
  assert.ok(rules.includes("the exact rule text in `draft` with `draft_label` `Rule for .board/rules.md`"));
  assert.ok(rules.includes("add the card's `draft` (the rule text)"));
  assert.ok(!rules.includes("in a fenced block"));
});
ok("the due row and the chat rule", () => {
  assert.match(read(REF, "cards.md"), /\| `due` \|[^\n]*never infer/);
  const rs = read(ROOT, "skills", "board-refresh", "SKILL.md");
  for (const s of ["never infer a date", "`due`, `draft`, `draft_label`", "references/maps.md", "`priority` (rules like `tags`"]) assert.ok(rs.includes(s), s);
  assert.ok(fs.existsSync(path.join(ROOT, "skills", "board-refresh", "references", "maps.md")));
  assert.ok(read(REF, "build.md").includes("`week_start`"));
  const dm = read(REF, "data-model.md");
  assert.match(dm, /\| `week_start` \|/);
  assert.ok(dm.includes("the week start, hosts"));
});
ok("data-model.md names groups, sort and the defaults", () => {
  const dm = read(REF, "data-model.md");
  assert.match(dm, /\| `groups` \|/);
  assert.match(dm, /\| `sort` \|/);
  assert.ok(dm.includes("### Groups and sort") && dm.includes('"id": "this-week"'));
  const g = dm.indexOf("### Groups and sort"), c = dm.indexOf("## Collections"), k = dm.indexOf("### Checks");
  assert.ok(g < c && (k < 0 || k < g));
});
ok("the control text", () => {
  const skill = read(SKILL, "SKILL.md");
  // The read step tells the agent to do what the brackets of every line say; control lines need no rule of their own.
  assert.ok(section(skill, "## Read and handle the answers").includes("Do what\n   the brackets at the end of each line say, and nothing more."));
  assert.ok(!skill.includes("A `control` line is a quick control"));
  assert.ok(skill.includes("do what it says for that line.\n3. Run the `ack` line"), "step 3 starts its own line");
  assert.ok(skill.includes('(`close "on"`, `assign "agent"`)'));
  assert.ok(!skill.includes("control snooze"), "the running snoozes come from the snoozed: line of read");
  const dm = read(REF, "data-model.md"), cards = read(REF, "cards.md"), build = read(REF, "build.md");
  assert.match(dm, /^\| `controls` \|/m);
  assert.match(dm, /^\| `people` \|/m);
  assert.match(cards, /^\| `input` \|/m);
  assert.match(cards, /^\| `source_key` \|/m);
  assert.ok(build.includes("`controls`") && build.includes("`people`"));
  const rskill = read(ROOT, "skills", "board-refresh", "SKILL.md");
  assert.ok(rskill.includes('"input": "updated_at"') && rskill.includes("source_key"));
  assert.ok(read(ROOT, "skills", "board-refresh", "references", "maps.md").includes('"input": "updated_at"'));
});
const SKILL_MD = () => read(SKILL, "SKILL.md");
const core = () => SKILL_MD().slice(0, SKILL_MD().indexOf("## Platform execution notes"));
ok("SKILL.md holds the comment rule above Platform execution notes", () => {
  assert.ok(SKILL_MD().includes("## Platform execution notes"));
  assert.ok(core().includes("**A comment wake is only a bell**") && core().includes("whatever it says and whenever it was stamped"));
});
ok("the core text is tool-agnostic", () => {
  for (const s of ["ArtifactComments", "[Artifact comment", "haiku", "hook"]) assert.ok(!core().includes(s), s);
});
ok("SKILL.md runs node S watch after a post and after a read; no watcher is started by hand", () => {
  const md = SKILL_MD();
  // After a post and after a read (the read step words it "Then, with or without an ack, run ...").
  assert.ok(section(md, "## Post, change or close cards").includes("then run `node S watch --confirmed` and do what it prints"));
  assert.ok(section(md, "## Read and handle the answers").includes("run `node S watch` (`--confirmed` after an array) and do what it prints"));
  assert.ok(md.includes("with or without an ack"));
  for (const s of ["start a watcher", "Start a new watcher", "poll limit 30", "wait.sh 120"]) assert.ok(!md.includes(s), s);
  for (const s of ["`P5`, comments:", "`P6`, the watcher:", "write no reply"]) assert.ok(md.includes(s), s);
  // The limit line that watch prints names watch --restart and the operator's request; SKILL.md does not repeat it.
  assert.ok(!md.includes("--restart") && !md.includes("cleans and cuts"));
});
ok("the watch brief is filled by the script", () => {
  const w = read(REF, "watch.md"), md = SKILL_MD();
  for (const s of ["<P4>", "<SCRIPT>", "<COUNT>", "<ID>", "Do not copy the block below by hand"]) assert.ok(w.includes(s), s);
  assert.ok(!w.includes("<DUMP>"), "the dump folder is named once, in the query");
  for (const t of [md, w]) for (const s of ["wait.sh 120", "<wait script> 120"]) assert.ok(!t.includes(s), s);
  for (const t of [md, w]) assert.ok(!/poll limit <?N>?/.test(t) && !/poll limit \d/.test(t));
});
ok("build.md: the P1 text and the republish rules sit in its Platform execution notes; no text suggests force", () => {
  const b = read(REF, "build.md"), notes = b.slice(b.indexOf("## Platform execution notes"));
  assert.ok(b.indexOf("## Platform execution notes") > b.indexOf("## Change the page"), "last section");
  for (const s of ["`P1`, publish:", "refused until this session has read every line of the saved source", "withholds the live version while a\n  wake-comment notification is pending", "until the operator types a message in the terminal", "Never pass `force`"]) assert.ok(notes.includes(s), s);
  assert.ok(!b.slice(0, b.indexOf("## Platform execution notes")).includes("Artifact"), "no tool name above the notes");
  assert.ok(!read(SKILL, "SKILL.md").includes("force"), "SKILL.md never mentions force");
});
ok("writes.md holds the three ways out; SKILL.md names it, --confirmed and confirm", () => {
  const w = read(REF, "writes.md"), md = SKILL_MD();
  for (const s of ["node S confirm", "--confirmed", "`if refused:`", "`if the reply is lost:`", "node S push <key>", "Never confirm an array you did not"]) assert.ok(w.includes(s), s);
  for (const s of ["references/writes.md", "`--confirmed`", "`node S confirm`", "`Not confirmed`"]) assert.ok(md.includes(s), s);
  assert.ok(md.includes("do what the line says") === false, "the recovery detail moved to writes.md");
});
ok("triage.md holds the triage rules; cards.md, board-refresh and data-model.md point to it", () => {
  const t = read(REF, "triage.md");
  for (const s of ["## Needs you and info", '"Needs you"', "`kind` `info`", "Never post a question as `info`"]) assert.ok(t.includes(s), s);
  for (const s of ['"Needs you" is a button', "the order of the\nAll tab"]) assert.ok(t.includes(s), s);
  for (const s of ["## A card kept as a note", "`Keep as a note: <card title>`", "A kept note is not an answer", "`.board/rules.md`"]) assert.ok(t.includes(s), s);
  assert.ok(t.includes("The operator sees the card id on the card and can name a\ncard by it"));
  for (const s of ["## A source that failed", 'node S failed <source> --reason "<why>"', "Never sync it from an empty or a partial file", "clears the mark", "node S failed --clear <source>", "Never put a token"]) assert.ok(t.includes(s), s);
  assert.equal((read(REF, "cards.md").match(/triage\.md/g) || []).length, 1, "one pointer line in cards.md");
  const rs = read(ROOT, "skills", "board-refresh", "SKILL.md");
  assert.ok(rs.includes('`node S failed <source> --reason "<why>"`') && rs.includes("`references/triage.md` of the decision-board skill"));
  assert.match(read(REF, "data-model.md"), /\| `cards` \|[^\n]*`failed`[^\n]*`failed: \[\{source, since, reason\}\]`[^\n]*triage\.md/);
  assert.ok(!SKILL_MD().includes("triage"), "SKILL.md stays as it is: cards.md names the file");
  // The style of agent text: no contraction, no semicolon, no em-dash.
  assert.ok(!/[;\u2014]|\b\w+n't\b|\b(should|could|would|may|might|shall)\b/i.test(t), "plain sentences");
});
ok("README has a Wake modes table", () => {
  const r = read(ROOT, "README.md");
  assert.ok(r.includes("## Wake modes") && r.includes("Cost while idle"));
  for (const s of ["\n| `comment` (default) | ", "\n| `poll` ", "\n| `both` ", "\n| `off` | "]) assert.ok(r.includes(s), s);
});
ok("SKILL.md holds the status rule line", () => {
  const md = SKILL_MD(), step3 = section(md, "## Read and handle the answers");
  assert.ok(md.includes("## Say what you do") && md.includes('node S status --idle --waiting "<what>"'));
  assert.match(md, /never\s+starting with \x60--\x60/);
  assert.ok(step3.includes('--result <id> "<what you did>"') && step3.includes("(several: in the order `read` printed them)"));
  assert.ok(!md.includes("in the status guide"));
});
ok("cards.md: a result may go to any card; an id does not start with - or ~", () => {
  const cards = read(REF, "cards.md").replace(/\s+/g, " ");
  assert.ok(cards.includes("`ack --result` fills `result` and `result_at`, for any card, also one of an earlier batch"));
  assert.match(cards, /\| `id` \|[^|]*not starting with `-` or `~`/);
  assert.ok(cards.includes("`note: no link: <n> cards`") && !cards.includes("`note: <id>: no link`"));
  assert.ok(cards.includes("cards with `source` `rules` are not counted"));
  const w = read(REF, "watch.md");
  assert.ok(w.includes("each quoted for the shell.") && !w.includes("where it needs it"));
  assert.ok(w.includes("2. Run the command on the next line, exactly as it stands:\n   node <SCRIPT> waiting --count <COUNT> --watcher <ID>\n"), "the script fills the quotes; no period follows the id");
});
ok("the board folder ignores itself: no exclude step in the texts", () => {
  const md = SKILL_MD();
  assert.ok(md.replace(/\s+/g, " ").includes("the script keeps it out of git with its own `.gitignore`, or `check` says why not)"));
  for (const t of [md, read(REF, "build.md"), read(ROOT, "README.md"), read(ROOT, "docs", "how-it-works.html")]) assert.ok(!t.includes("info/exclude") && !t.includes("--git-path"));
});
ok("references tell the agent about results, the status guide and the comments capability", () => {
  assert.ok(read(REF, "cards.md").includes('--close <id> --result <id> "<what you checked>"'));
  const g = read(REF, "guides.md");
  assert.ok(g.includes("`status.guide`") && g.includes("A status guide uses the id"));
  assert.ok(!g.includes("Update it after each batch you handle.") && !g.includes("Use the id"));
  const dm = read(REF, "data-model.md");
  assert.ok(dm.includes("\n| `status` | ") && dm.includes("\n| `wake` | "));
  const block = /## Access rules[\s\S]*?```json\n([\s\S]*?)\n```/.exec(dm)[1];
  assert.deepEqual(JSON.parse(block).comments, {});
  assert.ok(read(REF, "build.md").includes("node S check --url URL"));
});
