// Tests of the launch key rules of skills/decision-board/scripts/board.mjs: what sync refuses in the launch field of a
// card. Run: node launch-test.mjs. Exits 1 on the first failure. Temporary files go under $TMPDIR, else .ai_local/tmp/
// at the repository root (tests/_tmp.mjs).
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { run } from "../skills/decision-board/scripts/board.mjs";
import { makeTmp, removeTmp } from "./_tmp.mjs";

const FIX = path.join(path.dirname(fileURLToPath(import.meta.url)), "fixtures");
const tmp = makeTmp("launch-test-");
let n = 0, k = 0;
function ok(name, fn) { fn(); n++; console.log("ok " + n + " " + name); }
process.env.BOARD_TEST = "1"; // BOARD_NOW counts only with this
process.env.BOARD_NOW = "2026-02-01T12:00:00Z";
process.env.BOARD_USER_CONFIG = "";
// A fresh board folder with the fixture state and config.
const dir = path.join(tmp, ".board"), state = path.join(dir, "state.json");
fs.mkdirSync(dir);
fs.writeFileSync(path.join(dir, "config.json"), JSON.stringify(Object.assign(JSON.parse(fs.readFileSync(path.join(FIX, "config.json"), "utf8")), { tz: "UTC" })));
fs.copyFileSync(path.join(FIX, "state.json"), state);
// The lines of a sync of one card with the launch keys given.
function sync(launch) {
  const f = path.join(tmp, "c" + ++k + ".json"), lines = [];
  fs.writeFileSync(f, JSON.stringify([{ id: "launch-card", title: "T", options: ["Yes", "No"], first_asked: { date: "2026-01-15", who: "infra-agent" },
    links: [{ label: "Notes", url: "https://wiki.example.com/notes" }], launch }]));
  const code = run(["sync", f, "--state", state, "--confirmed"], (l) => lines.push(...String(l).split("\n")));
  return { code, lines };
}
const bad = (launch) => { const r = sync(launch); assert.notEqual(r.code, 0, r.lines.join("\n")); return r.lines; };

ok("sync: a good key passes", () => {
  const r = sync([{ action: "tmux", name: "demo", label: "Open the session" }, { action: "tmux", name: "0-a", label: "tmux/0-a" }]);
  assert.equal(r.code, 0, r.lines.join("\n"));
});
ok("sync: a name must start with a letter or a digit", () => {
  assert.deepEqual(bad([{ action: "tmux", name: "-demo" }, { action: "tmux", name: "demo-" }, { action: "ssh", name: "-" }]),
    ["launch-card: launch[0].name: start with a letter or a digit", "launch-card: launch[2].name: start with a letter or a digit"]);
});
ok("sync: a label with a blank-looking character is refused", () => {
  const lab = "label: at most 60 characters on one line, no space at an end, no hidden or direction character";
  for (const labels of [["Open\u2800it", "Open\u3164it", "\u115F", "a\u1160b", "ok label"], ["a\uFFA0b", "a\uFFFCb", "a\u3000b", "a  b", "ok label"]])
    assert.deepEqual(bad(labels.map((label) => ({ action: "tmux", name: "demo", label }))), [0, 1, 2, 3].map((i) => `launch-card: launch[${i}].${lab}`));
});
ok("sync: a label of 60 characters outside the basic plane passes, and one of 61 is refused", () => {
  const A = "\u{1F600}";
  const r = sync([{ action: "tmux", name: "demo", label: A.repeat(60) }]);
  assert.equal(r.code, 0, r.lines.join("\n"));
  assert.deepEqual(bad([{ action: "tmux", name: "demo", label: A.repeat(61) }]),
    ["launch-card: launch[0].label: at most 60 characters on one line, no space at an end, no hidden or direction character"]);
});
ok("sync: a label that reads like another key is refused", () => {
  const mim = "label: reads like the action/name of another key";
  assert.deepEqual(bad([{ action: "claude", name: "p", label: "term/home" }, { action: "claude", name: "p", label: "claude/p" }, { action: "claude", name: "p", label: "Run ssh / prod" },
    { action: "tmux", name: "demo", label: "Open the session" }]), [`launch-card: launch[0].${mim}`, `launch-card: launch[2].${mim}`]);
});
removeTmp(tmp);
