// What a note with no option means: no response, a question, or the operator's own answer.
// Run: node notekind-test.js [board.html]. Exits 1 on the first failure.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { load, ok } = require("./_page.js");
const CASES = JSON.parse(fs.readFileSync(path.join(__dirname, "fixtures", "note-kinds.json"), "utf8"));
const card = { id: "a", title: "Which disk?", options: ["Yes", "No"], rev: 1, status: "open" };

ok("noteKind: the shared table of cases", () => {
  const P = load();
  for (const [note, kind] of CASES) assert.equal(P.noteKind(note), kind, JSON.stringify(note));
});
ok("a note with no option: state, counts and Send follow the kind; an option wins over any note", () => {
  const item = load().coerce("item", card);
  for (const [note, kind] of CASES) for (const sent of [false, true]) {
    const items = new Map([["a", item]]), resp = new Map([["a", { itemId: "a", choice: "", note, rev: 1, sent }]]);
    const P = load({ items, resp });
    const want = !kind ? "open" : !sent ? "unsent" : kind === "question" ? "waiting" : "sent";
    assert.equal(P.stateOf(item), want, JSON.stringify(note) + " sent " + sent);
    assert.equal(P.sendable().r.length, !sent && kind ? 1 : 0, JSON.stringify(note));
    assert.equal(P.hasAnswer("a"), !!kind);
    assert.equal(P.isDone(item), kind === "answer" && sent);
    resp.get("a").choice = "Yes";
    assert.equal(P.stateOf(item), sent ? "sent" : "unsent", "an option with the note " + JSON.stringify(note));
  }
});
