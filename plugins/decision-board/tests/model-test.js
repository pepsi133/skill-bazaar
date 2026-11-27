// Schema, card states, what Send takes, and the batch it writes. Run: node model-test.js [board.html]. Exits 1 on the first failure.
const assert = require("node:assert/strict");
const { load, ok } = require("./_page.js");
const P = load();
const plain = (x) => JSON.parse(JSON.stringify(x));
// A card as the page holds it: coerced, keyed by its id.
const item = (id, x) => P.coerce("item", Object.assign({ id, title: "Q " + id, options: ["Yes", "No"], status: "open" }, x || {}));
const response = (id, x) => Object.assign(P.coerce("response", Object.assign({ choice: "Yes", sent: false }, x || {})), { itemId: id });
function board(list, responses, noteList) {
  P.items.clear(); P.resp.clear(); P.notes.clear();
  list.forEach((it) => P.items.set(it.id, it));
  Object.entries(responses || {}).forEach(([id, r]) => P.resp.set(id, response(id, r)));
  (noteList || []).forEach((n) => P.notes.set(n.id, P.coerce("note", n)));
}

ok("coerce: a value of the wrong type becomes the empty value of its type", () => {
  const x = P.coerce("item", { id: "a", title: { toString: null }, options: ["a", 5, null, "b"], rev: "0x10", blocks: ["x"], extra: 1, area: "x" });
  assert.equal(x.title, ""); assert.deepEqual(plain(x.options), ["a", "b"]); assert.equal(x.rev, 1); assert.equal(x.blocks, ""); assert.equal("extra" in x, false); assert.equal("area" in x, false);
  assert.equal("options" in P.coerce("item", { id: "b" }), false, "absent options stay absent, so the kind defaults apply");
  const b = P.coerce("batch", { itemIds: "notarray", noteIds: [1, "n1"], answers: { a: { answer: 5 }, b: "x" } });
  assert.deepEqual(plain(b.itemIds), []); assert.deepEqual(plain(b.noteIds), ["n1"]);
  assert.deepEqual(plain(b.answers), { a: { answer: "", note: "", rev: 1 } });
  assert.deepEqual(plain(P.coerce("response", null).history), []);
  assert.equal("for" in P.coerce("response", { for: "x" }), false);
  assert.deepEqual(plain(P.coerce("batch", {}).controlIds), []);
  assert.deepEqual(plain(P.coerce("batch", {}).controls), {});
  assert.equal("controls" in P.coerce("response", {}), false);
});
ok("problems: the strict check names unknown fields, wrong types and long text", () => {
  assert.deepEqual(plain(P.problems("item", { id: "a", title: "ok", rev: 2, options: ["x"] })), []);
  assert.deepEqual(plain(P.problems("item", { recomendation: "x", rev: "2", options: "x", title: "t".repeat(301) })),
    ["recomendation: unknown field", "rev: not a whole number", "options: not a list of short texts", "title: longer than 300"]);
  assert.deepEqual(plain(P.problems("guide", { sections: [{ id: "a", body: 1 }] })), ["sections[0].body: not text"]);
});
ok("default options per kind: action and info have them, a card's own list wins", () => {
  assert.deepEqual(plain(P.optionsOf(P.coerce("item", { kind: "action" }))), ["Done", "Done in part, see note", "Later", "Other, see note"]);
  assert.deepEqual(plain(P.optionsOf(P.coerce("item", { kind: "info" }))), ["Acknowledge"]);
  assert.deepEqual(plain(P.optionsOf(P.coerce("item", { kind: "decision" }))), []);
  assert.deepEqual(plain(P.optionsOf(P.coerce("item", { kind: "action", options: [] }))), []);
});
ok("states: open, unsent, sent, waiting on agent, changed, closed; counts come from the data", () => {
  board([item("o"), item("u"), item("s"), item("q"), item("c", { rev: 2 }), item("x", { status: "closed" }), item("n", { options: [] }), item("a", { status: "answered" })],
    { u: {}, s: { sent: true }, q: { choice: "", note: "why?", sent: true }, c: { sent: true, rev: 1 }, n: { choice: "", note: "fine", sent: true } });
  assert.deepEqual(plain(["o", "u", "s", "q", "c", "x", "n", "a"].map((id) => P.stateOf(P.items.get(id)))),
    ["open", "unsent", "sent", "waiting", "changed", "closed", "sent", "open"], "answered is no status any more");
  assert.deepEqual(plain(["o", "u", "s", "q", "c", "x", "n", "a"].map((id) => P.isDone(P.items.get(id)))), [false, false, true, false, false, true, true, false]);
  assert.equal(P.openCount(), 3);
  assert.equal(P.unsentCount(), 1);
});
ok("needs you: active cards that are open or changed and not of kind info; open info cards count apart", () => {
  board([item("o"), item("i", { kind: "info", options: undefined }), item("i2", { kind: "info", options: undefined }), item("act", { kind: "action", options: undefined }),
    item("u"), item("s"), item("c", { rev: 2 }), item("ic", { kind: "info", rev: 2 }), item("x", { status: "closed" }), item("ix", { kind: "info", status: "closed" }), item("k", { kind: "unknown" })],
    { u: {}, s: { sent: true }, c: { sent: true, rev: 1 }, ic: { sent: true, rev: 1 }, i2: { choice: "Acknowledge", sent: true } });
  const need = (id) => P.needsYou(P.items.get(id));
  assert.deepEqual(["o", "i", "i2", "act", "u", "s", "c", "ic", "x", "ix", "k"].map(need), [true, false, false, true, false, false, true, false, false, false, true],
    "an unknown kind reads as the default kind, a decision");
  assert.deepEqual([P.needCount(), P.infoCount(), P.openCount()], [4, 2, 6], "the open count is the sum of both");
  assert.deepEqual([P.isInfo(P.items.get("i")), P.isInfo(P.items.get("o")), P.isInfo(P.items.get("k"))], [true, false, false]);
  assert.deepEqual(["decision", "action", "info"].map(P.kindClass), ["", " now", ""], "the kind tag of an info card is plain");
  // A snoozed card and a card set to Not ours need nobody now.
  P.applyConfig({ controls: { snooze: true, assign: true } }); P.setCtlDay("2026-11-13");
  board([item("z"), item("n"), item("o")], { z: { choice: "", controls: { rev: 1, snooze: "2026-11-20" } }, n: { choice: "", controls: { rev: 1, assign: "other" } } });
  assert.deepEqual([P.needCount(), P.infoCount()], [1, 0]);
  P.applyConfig(null);
  board([], {});
  assert.deepEqual([P.needCount(), P.infoCount()], [0, 0]);
  // The jump order: the cards that need the operator, group by group as the All tab shows them; then around again.
  board([item("b", { priority: "soon" }), item("a", { priority: "now" }), item("i", { kind: "info", priority: "now" }), item("z", { priority: "later", blocks: "the release" }), item("s", { priority: "now" })], { s: { sent: true } });
  const order = plain(P.needOrder(P.sortedItems(), Date.UTC(2026, 10, 13)));
  assert.deepEqual(order, ["z", "a", "b"], "the blocked group comes first, the answered card and the info card are left out");
  assert.deepEqual(["", "z", "a", "b", "gone"].map((last) => P.nextNeed(order, last)), ["z", "a", "b", "z", "z"]);
  assert.equal(P.nextNeed([], "a"), "");
  board([], {});
});
ok("keep as a note: the note text names the card, the note is no answer, and Send takes it", () => {
  const it = item("k", { title: "  Renew the <b>cert</b>  ", kind: "info", options: undefined });
  assert.equal(P.keepText(it), "Keep as a note: Renew the <b>cert</b>");
  assert.equal(P.keepText(item("k2", { title: " " })), "Keep as a note: k2", "a card without a title: its id");
  const note = (id, x) => Object.assign({ id, text: P.keepText(it), item: "k", created: "2026-11-13T10:00:00+00:00", sent: false, batch: "", kept: true }, x);
  board([it, item("o")], {}, [note("n1", { text: "typed by hand", kept: undefined }), note("n2", { sent: true }), note("n3"), note("n4", { item: "o" }), note("n5", { item: "" })]);
  const list = Array.from(P.notes.values());
  assert.equal(P.keptNote(list, "k").id, "n3", "the unsent kept note of this card: not a typed note, not a sent one, not another card's");
  assert.equal(P.keptNote(list, "o").id, "n4");
  assert.equal(P.keptNote(list, "nope"), null);
  assert.equal(P.keptNote([P.coerce("note", note("n6", { text: "Keep as a note: an older title" }))], "k").id, "n6", "a title that changed keeps its note");
  // The kept field decides, never the text. A note that the operator typed is theirs, whatever it starts with.
  const typed = P.coerce("note", note("n7", { kept: undefined }));
  assert.deepEqual([typed.text, typed.kept, P.isKeep(typed), P.keptNote([typed], "k")], ["Keep as a note: Renew the <b>cert</b>", false, false, null], "typed with the same words: not a kept note");
  for (const v of ["true", 1, null, {}, false]) assert.equal(P.isKeep(P.coerce("note", note("n8", { kept: v }))), false, "kept must be true: " + JSON.stringify(v));
  assert.equal(P.isKeep(P.coerce("note", note("n9", { text: "other words" }))), true, "the text does not matter");
  assert.deepEqual(Array.from(P.problems("note", note("n3"))), [], "the schema knows the field");
  assert.equal(P.noteLine(typed, it), "About “  Renew the <b>cert</b>  ”: Keep as a note: Renew the <b>cert</b>", "a typed note gets the About prefix like every typed note");
  assert.deepEqual([P.isKeep(P.notes.get("n3")), P.isKeep(P.notes.get("n1")), P.isKeep(P.notes.get("n5")), P.isKeep(null)], [true, false, false, false]);
  // It is not an answer: the card stays open and counts as before. Send takes the unsent notes.
  assert.deepEqual([P.stateOf(it), P.hasAnswer("k"), P.infoCount(), P.needCount()], ["open", false, 1, 1]);
  const s = P.sendable();
  assert.deepEqual([s.r.length, s.c.length, plain(s.n.map((x) => x.id))], [0, 0, ["n1", "n3", "n4", "n5"]]);
  assert.deepEqual(plain(P.batchDoc("b1", "2026-11-13T10:05:00+00:00", { n: [P.notes.get("n3")] }).notes), { n3: { text: "Keep as a note: Renew the <b>cert</b>", item: "k" } });
  // The list under the note box: a kept note names its card itself, a typed note gets the About prefix.
  assert.equal(P.noteLine(P.notes.get("n3"), it), "Keep as a note: Renew the <b>cert</b>");
  assert.equal(P.noteLine(P.notes.get("n1"), it), "About “  Renew the <b>cert</b>  ”: typed by hand");
  assert.equal(P.noteLine(P.notes.get("n1"), undefined), "typed by hand", "a note about no card, or about a card that is gone");
  board([], {});
});
ok("Send takes only answers of cards that exist, are not closed and did not change after the draft", () => {
  board([item("ok"), item("closed", { status: "closed" }), item("newer", { rev: 3 }), item("same", { rev: 2 })],
    { ok: {}, closed: {}, ghost: {}, newer: { rev: 2 }, same: { rev: 2 }, empty: { choice: "" } },
    [{ id: "n1", text: "hi", sent: false }, { id: "n2", text: "", sent: false }, { id: "n3", text: "old", sent: true }]);
  const s = P.sendable();
  assert.deepEqual(plain(s.r.map((x) => x.itemId).sort()), ["ok", "same"]);
  assert.deepEqual(plain(s.n.map((x) => x.id)), ["n1"]);
  assert.equal(P.stateOf(P.items.get("newer")), "changed");
});
ok("the batch carries a copy of the answers and notes", () => {
  const s = { r: [response("x", { choice: "No", note: "n", rev: 2 })], n: [P.coerce("note", { id: "n1", text: "hi", item: "x" })] };
  assert.deepEqual(plain(P.batchDoc("b1", "t", s)), { id: "b1", created: "t", itemIds: ["x"], noteIds: ["n1"], controlIds: [],
    answers: { x: { answer: "No", note: "n", rev: 2 } }, notes: { n1: { text: "hi", item: "x" } }, controls: {}, status: "sent" });
  // A missing list is empty. Field by field, so a field added to the schema later does not break this.
  const empty = plain(P.batchDoc("b1", "t", {}));
  assert.deepEqual(empty.itemIds, []);
  assert.deepEqual(empty.noteIds, []);
  assert.deepEqual(empty.answers, {});
  assert.deepEqual(empty.notes, {});
  assert.equal(empty.status, "sent");
  const odd = P.batchDoc("b2", "t", { r: [response("__proto__")], n: [] });
  assert.deepEqual(plain(Object.keys(odd.answers)), ["__proto__"]);
});
ok("a newer copy wins over a stale read; a tie keeps the database copy", () => {
  const db = { updated: "2026-01-01T10:00:00.000+00:00" }, mine = { updated: "2026-01-01T11:00:01.000+01:00" };
  assert.equal(P.newerDoc(db, mine), mine);
  assert.equal(P.newerDoc(mine, db), mine);
  assert.equal(P.newerDoc(db, { updated: db.updated }), db);
  assert.equal(P.newerDoc(undefined, mine), mine);
  assert.equal(P.newerDoc(db, undefined), db);
  const tie = { updated: "2026-01-01T09:00:00.000+00:00" };
  assert.equal(P.newerDoc(tie, { updated: "2026-01-01T10:00:00.000+01:00" }), tie, "a tie across zones keeps the database copy");
});
ok("a batch is handled when its status is handled", () => {
  assert.equal(P.isHandled({ status: "handled" }), true);
  assert.deepEqual(["sent", "new", "done", "delivered", undefined].map((status) => P.isHandled({ status })), [false, false, false, false, false]);
  assert.deepEqual(plain(P.SCHEMA.batchStatuses), ["sent", "handled"]);
});
