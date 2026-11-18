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
ok("cardDomId: stable, CSS-safe and reversible for every character an item id can hold", () => {
  const P = load();
  assert.equal(P.cardDomId("disk-size"), "card-disk-size");
  for (const id of ["disk-size", "A", "a.b", "a_b", "a~b", "a:b", "a@b", "a+b", "a._~:@+b", "_", "-", "a..b", "x".repeat(100)]) {
    const dom = P.cardDomId(id);
    assert.match(dom, /^card-[A-Za-z0-9_-]+$/, id);
    assert.equal(P.cardIdOf(dom), id, id);
  }
  assert.equal(P.cardDomId("a._~:@+b"), "card-a_2e_5f_7e_3a_40_2bb");
  for (const dom of ["", "card-", "card-a_", "card-a_zz", "card-a_41", "card-a_2E", "card-a b", "n1", "card-a.b"]) assert.equal(P.cardIdOf(dom), "", dom);
});
ok("the card element takes its id from the item id, not from the render counter", () => {
  const src = fs.readFileSync(require("./_page.js").pageFile, "utf8");
  assert.ok(src.includes('id: cardDomId(it.id), "data-item": it.id'));
  assert.ok(!src.includes('"card-" + c.n'));
});
