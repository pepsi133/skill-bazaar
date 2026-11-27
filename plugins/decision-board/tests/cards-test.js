// The cards collection: one document, cards/main; keys, the Done section and the empty text.
// Run: node cards-test.js [board.html]. Exits 1 on the first failure.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const { pageFile, load, ok } = require("./_page.js");
const P = load();
const plain = (x) => JSON.parse(JSON.stringify(x));
// The cards document as the page reads it: through coerce, then cardsOf; the items map is keyed by the card id.
const put = (o) => { const m = P.cardsOf(P.coerce("cards", o)); P.items.clear(); m.forEach((v, k) => P.items.set(k, v)); return m; };

ok("cardsOf: one document; the key is the card id; bad ids and repeats are left out", () => {
  const m = P.cardsOf(P.coerce("cards", { cards: [{ id: "disk", title: "first" }, { id: "disk", title: "again" }, { id: ".." }, { id: "" }, { id: "b:c" }] }));
  assert.deepEqual(Array.from(m.keys()), ["disk", "b:c"]);
  assert.equal(m.get("disk").title, "first", "the first disk wins");
  assert.deepEqual(["cid", "agent"].map((k) => k in m.get("disk")), [false, false]);
  assert.equal(P.cardsOf(undefined).size, 0);
});
ok("cardsOf: a card whose id is __proto__, constructor or prototype is left out, and the board works without it", () => {
  const doc = JSON.parse('{"cards":[{"id":"__proto__","title":"x"},{"id":"constructor","title":"x"},{"id":"prototype","title":"x"},{"id":"disk","title":"kept"}]}');
  const m = put(doc);
  assert.deepEqual(Array.from(m.keys()), ["disk"]);
  P.resp.clear();
  for (const id of ["constructor", "__proto__", "disk"]) P.resp.set(id, Object.assign(P.coerce("response", { choice: "Yes", rev: 1, sent: false, updated: "2026-01-01T00:00:00+00:00" }), { itemId: id }));
  assert.deepEqual(plain(P.sortedItems().map((it) => it.id)), ["disk"]);
  assert.deepEqual([plain(P.sendable().r.map((x) => x.itemId)), P.unsentCount()], [["disk"], 1], "an answer for such an id is not sent");
  assert.deepEqual(Object.keys(plain(P.batchDoc("b1", "t", P.sendable()).answers)), ["disk"]);
  assert.equal(P.stateOf(P.items.get("disk")), "unsent");
  P.resp.clear();
});
ok("Done holds the cards with a sent answer and the closed cards; a changed or unsent card stays out", () => {
  put({ cards: [{ id: "open" }, { id: "sent" }, { id: "closed", status: "closed" }, { id: "changed", rev: 2 }, { id: "unsent" }] });
  P.resp.clear();
  P.resp.set("sent", { choice: "Yes", sent: true });
  P.resp.set("changed", { choice: "Yes", sent: true, rev: 1 });
  P.resp.set("unsent", { choice: "Yes", sent: false });
  assert.deepEqual(plain(P.sortedItems().filter(P.isDone).map((it) => it.id).sort()), ["closed", "sent"]);
  assert.deepEqual(plain(P.sortedItems().filter(P.isActive).map((it) => it.id).sort()), ["changed", "open", "unsent"]);
  P.resp.clear();
});
ok("the empty text: no cards, all answered with the Done count, or an empty tab", () => {
  assert.equal(P.emptyText(0, 0, 0), "No cards yet. The agent adds cards to this board, and they appear here without a reload.");
  assert.equal(P.emptyText(5, 0, 3), "All answered. 3 in Done.");
  assert.equal(P.emptyText(5, 0, 0), "No cards in this tab.");
  assert.equal(P.emptyText(5, 2, 3), "");
});
ok("Refreshed <time> from the refreshed of cards/main", () => {
  const t = (x) => "T" + x.slice(11, 16);
  assert.equal(P.refreshedText(P.coerce("cards", { cards: [], refreshed: "2026-02-01T12:00:00+00:00" }), t), "Refreshed T12:00");
  assert.equal(P.refreshedText(P.coerce("cards", { cards: [] }), t), "");
  assert.equal(P.refreshedText(undefined, t), "");
  assert.ok(fs.readFileSync(pageFile, "utf8").includes("refreshedText(cardDocs.get(SCHEMA.cardsDoc), fmt)"));
});
ok("failed sources of cards/main: one entry per source, a line with the time and the reason", () => {
  const t = (x) => (x ? "T" + x.slice(11, 16) : "");
  const d = P.coerce("cards", { cards: [], failed: [{ source: " Mail ", since: "2026-02-01T12:00:00+00:00", reason: " HTTP 503. " }, { source: "mail", since: "", reason: "again" },
    { source: "", reason: "no name" }, "tracker", { source: 5 }, { source: "tracker", since: 7, reason: ["x"] }] });
  assert.deepEqual(plain(P.failedList(d)), [{ source: "mail", since: "2026-02-01T12:00:00+00:00", reason: "HTTP 503" }, { source: "tracker", since: "", reason: "" }]);
  assert.deepEqual(plain(P.failedList(d)).map((x) => P.failedText(x, t)),
    ["Source mail could not be read since T12:00: HTTP 503. Its cards can be out of date.", "Source tracker could not be read. Its cards can be out of date."]);
  assert.deepEqual(plain(P.failedList(P.coerce("cards", { cards: [] }))), [], "a document without the key: no failed source");
  assert.deepEqual(plain(P.failedList(undefined)), []);
  assert.equal(P.failedList(P.coerce("cards", { failed: Array.from({ length: 60 }, (_, i) => ({ source: "s" + i })) })).length, 50);
  assert.deepEqual(plain(P.problems("cards", { cards: [], refreshed: "", failed: [{ source: "mail", since: "2026-02-01 12:00", reason: "x", extra: 1 }] })),
    ["failed[0].since: not a time with an offset, such as 2026-11-13T13:31:08+01:00", "failed[0].extra: unknown field"]);
});
ok("the page reads the cards collection and shows the cards in groups; Done is a folded group", () => {
  const src = fs.readFileSync(pageFile, "utf8");
  assert.match(src, /var COLS = \[\["cards", cardDocs\],/);
  assert.ok(!/\["items", items\]|collection\("items"\)/.test(src), "the items collection is no longer read");
  assert.ok(src.includes("var groups = groupCards(vis, now);") && src.includes("renderGroups(groups);"));
  assert.ok(src.includes('h("details", { class: "grp" }'), "a group for done cards is folded");
  assert.ok(src.includes('var fold = c.el.closest("details.grp");'), "a tap on a card in a folded group unfolds it");
});
