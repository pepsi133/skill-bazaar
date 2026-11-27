// Links, tags and the first ask of a card, as the page checks and shows them. Run: node fields-test.js [board.html]. Exits 1 on the first failure.
const assert = require("node:assert/strict");
const { load, ok } = require("./_page.js");
const P = load();
const plain = (x) => JSON.parse(JSON.stringify(x));
const shown = (links) => plain(P.validLinks(P.coerce("item", { id: "a", links })));

ok("config: link_hosts keeps hosts with two labels or more, lower case, like domains; tags follow the idList rules", () => {
  P.applyConfig({ link_hosts: [" Example.COM ", "invalid", "a..b", 5, "wiki.invalid"], tags: [{ id: "cost", label: "Costs money" }, { id: "cost", label: "again" }, { id: " sec " }, { label: "x" }, "y"] });
  assert.deepEqual(plain(P.cfg.link_hosts), ["example.com", "wiki.invalid"]);
  assert.deepEqual(plain(P.cfg.tags), [{ id: "cost", label: "Costs money" }, { id: "sec", label: "sec" }]);
  assert.deepEqual(plain(P.cfg.domains), [], "link_hosts does not open reference guides");
  P.applyConfig({ link_hosts: ["2.10", "192.0.2.10", "192.0.2.300", "a1.b2", "a.b2", "abc.invalid", "ab.cd.invalid", "x.invalid"], domains: ["a1.b2", "203.0.113.5"] });
  assert.deepEqual(plain(P.cfg.link_hosts), ["192.0.2.10", "abc.invalid", "ab.cd.invalid", "x.invalid"], "an entry of digits is a full IPv4 address; two short labels look like a public suffix");
  assert.deepEqual(plain(P.cfg.domains), ["203.0.113.5"]);
  assert.equal(P.linkProblem("https://192.0.2.10/x"), "");
  assert.equal(P.hostOk("1.192.0.2.10", P.cfg.link_hosts), false, "an IPv4 entry has no subdomains");
  assert.equal(P.hostOk("wiki.x.invalid", P.cfg.link_hosts), true);
  P.applyConfig(null);
  assert.deepEqual([plain(P.cfg.link_hosts), plain(P.cfg.tags)], [[], [{ id: "alert", label: "Alert" }, { id: "incident", label: "Incident" }]]);
});
ok("a launch key is an action of the list and a name of a-z 0-9 -; the page builds the URL, at most max.launch", () => {
  const key = (action, name) => P.launchProblem({ action, name });
  for (const a of ["term", "tmux", "ssh", "claude", "ide"]) assert.equal(key(a, "demo-1"), "");
  const act = "action: not one of term, tmux, ssh, claude, ide", nm = "name: use 1 to 64 of a-z 0-9 -";
  for (const a of ["", "TMUX", "run", "https", "tmux/x", "vscode", 5, undefined]) assert.equal(key(a, "demo"), act, String(a));
  for (const n of ["", "Demo", "a b", "a/b", "a.b", "a_b", "../x", "a?x=1", "a#b", "a%20b", "user@host", "a;id", "$(id)", "a".repeat(65), 5, undefined]) assert.equal(key("tmux", n), nm, String(n));
  assert.equal(key("tmux", "a".repeat(64)), "");
  assert.equal(P.launchProblem("board-launcher://tmux/demo"), "not an object");
  const shown = (launch) => plain(P.validLaunch(P.coerce("item", { id: "a", launch })));
  assert.deepEqual(shown([{ action: "tmux", name: "demo", label: " Open " }, { action: "ssh", name: "lab-vm-01" }, { action: "x", name: "y" }, "tmux/demo",
    { action: "tmux", name: "demo", url: "vscode://file/x", href: "https://example.com/" }]),
    [{ href: "board-launcher://tmux/demo", text: "Open", key: "tmux/demo", labelled: true }, { href: "board-launcher://ssh/lab-vm-01", text: "ssh/lab-vm-01", key: "ssh/lab-vm-01", labelled: false },
      { href: "board-launcher://tmux/demo", text: "tmux/demo", key: "tmux/demo", labelled: false }], "a url or href field of a key is not read");
  assert.deepEqual(shown([{ action: "claude", name: "p", label: "term/home" }]), [{ href: "board-launcher://claude/p", text: "claude/p", key: "claude/p", labelled: false }],
    "a label that reads like another key is not shown");
  assert.equal(shown([{ action: "tmux", name: "demo", label: "tmux/demo" }])[0].labelled, true, "also a label equal to the key");
  assert.equal(P.launchLabel("x".repeat(200)).length, 60);
  assert.equal(P.launchLabel("  Open\n the\t session  "), "Open the session");
  assert.equal(P.launchLabel("term/home\u202Eemoh/mret"), "term/home emoh/mret", "a direction override becomes a space");
  assert.equal(P.launchLabel("a\u200Bb\u200D\uFEFFc\u2066d\u2069\u00AD"), "a b c d");
  assert.equal(P.launchLabel("\u200B\u202E"), "", "only hidden characters: no label");
  assert.equal(P.launchLabel(5), "");
  assert.equal(shown(Array.from({ length: 9 }, (_, i) => ({ action: "term", name: "n" + i }))).length, 6);
  assert.deepEqual(shown("tmux/demo"), []);
  for (const k of P.validLaunch(P.coerce("item", { id: "a", launch: [{ action: "tmux", name: "demo" }] }))) assert.match(k.href, /^board-launcher:\/\/[a-z]+\/[a-z0-9-]+$/);
});
ok("a launch key name starts with a letter or a digit", () => {
  const key = (name) => P.launchProblem({ action: "tmux", name });
  for (const n of ["-demo", "-", "--", "-" + "a".repeat(63)]) assert.equal(key(n), "name: start with a letter or a digit", n);
  for (const n of ["a", "0", "a-", "0-a", "a--b", "a" + "-".repeat(63)]) assert.equal(key(n), "", n);
  assert.equal(key("a" + "-".repeat(64)), "name: use 1 to 64 of a-z 0-9 -");
  assert.deepEqual(plain(P.validLaunch(P.coerce("item", { id: "a", launch: [{ action: "tmux", name: "-demo" }, { action: "tmux", name: "demo" }] }))).map((k) => k.key), ["tmux/demo"]);
});
ok("launchLabel: a blank-looking character becomes a space, and runs of spaces become one", () => {
  const blanks = ["\u2800", "\u3164", "\u115F", "\u1160", "\uFFA0", "\u180E", "\u034F", "\u17B4", "\uFFFC", "\uFE0F", "\u3000", "\u1680", "\u2003", "\u{E0020}", "\u{1D159}", "\u{1D173}", "\uE000", "\uD800"];
  for (const ch of blanks) assert.equal(P.launchLabel("a" + ch + "b"), "a b", "U+" + ch.codePointAt(0).toString(16));
  assert.equal(P.launchLabel(blanks.join("")), "", "only blank-looking characters: no label");
  assert.equal(P.launchLabel("Open\u2800\u2800 \u3164the   session\u2800"), "Open the session");
  assert.equal(P.launchLabel("Open" + "\u2800".repeat(80) + "tmux/demo"), "Open tmux/demo", "blanks cannot push text out of the 60 characters");
  assert.equal(P.launchLabel("Zażółć gęślą jaźń 日本語 ok"), "Zażółć gęślą jaźń 日本語 ok", "letters of any script stay");
  const shown = (label) => plain(P.validLaunch(P.coerce("item", { id: "a", launch: [{ action: "claude", name: "p", label }] })))[0];
  assert.deepEqual(shown("\u2800\u3164"), { href: "board-launcher://claude/p", text: "claude/p", key: "claude/p", labelled: false });
  assert.deepEqual(shown("term\u2800/\u3164home"), { href: "board-launcher://claude/p", text: "claude/p", key: "claude/p", labelled: false }, "blanks inside a key-like label do not hide it");
});
ok("launchLabel: the cut at 60 characters counts code points and never splits a pair", () => {
  const A = "\u{1F600}", B = "\u{20BB7}";
  assert.equal(P.launchLabel(A.repeat(60)), A.repeat(60), "60 characters outside the basic plane stay whole");
  const cut = P.launchLabel(A.repeat(59) + B + A + "x");
  assert.equal(cut, A.repeat(59) + B);
  assert.deepEqual([Array.from(cut).length, cut.length], [60, 120]);
  assert.ok(!/[\uD800-\uDBFF]$/.test(P.launchLabel("x" + A.repeat(80))), "no lone half of a pair at the end");
  assert.equal(Array.from(P.launchLabel("x" + A.repeat(80))).length, 60);
  assert.equal(P.launchLabel("x".repeat(59) + " y"), "x".repeat(59), "a space at the cut goes");
});
ok("launchMimic: a label that reads like the action/name of another key", () => {
  const yes = [["term/home", "claude/p"], ["Term / Home", "claude/p"], ["\uFF54\uFF45\uFF52\uFF4D\uFF0F\uFF48\uFF4F\uFF4D\uFF45", "claude/p"], ["term\u2215home", "claude/p"], ["term\u2044home", "claude/p"],
    ["term\\home", "claude/p"], ["tmux/demo2", "tmux/demo"], ["tmux/dem", "tmux/demo"], ["run ssh/prod now", "tmux/demo"], ["tmux/demo or ide/x", "tmux/demo"], ["(claude/q)", "claude/p"], ["ide/", "ide/x"]];
  for (const [label, key] of yes) assert.equal(P.launchMimic(label, key), true, label + " on " + key);
  const no = [["tmux/demo", "tmux/demo"], ["Open tmux/demo now", "tmux/demo"], ["TMUX / demo", "tmux/demo"], ["Open the session", "tmux/demo"], ["xterm/home", "claude/p"], ["and/or", "claude/p"],
    ["term home", "claude/p"], ["", "claude/p"]];
  for (const [label, key] of no) assert.equal(P.launchMimic(label, key), false, label + " on " + key);
  for (const a of P.SCHEMA.launchActions) assert.equal(P.launchMimic(a + "/zz", "tmux/demo"), true, a);
});
ok("a link is valid for https:, no user name or password, a listed host or a subdomain, on any port", () => {
  P.applyConfig({ link_hosts: ["example.com", "invalid", "wiki.invalid"] });
  assert.equal(P.linkProblem("https://example.com/a"), "");
  assert.equal(P.linkProblem("https://a.b.example.com:8443/x"), "", "a subdomain on another port");
  assert.equal(P.linkProblem("http://example.com/"), "not an https: URL");
  assert.equal(P.linkProblem("javascript:alert(1)"), "not an https: URL");
  assert.equal(P.linkProblem("https://user@example.com/"), "has a user name or password");
  assert.equal(P.linkProblem("https://:pw@example.com/"), "has a user name or password");
  assert.equal(P.linkProblem("https://other.invalid/"), "host \"other.invalid\" is not on link_hosts");
  assert.equal(P.linkProblem("https://notwiki.invalid/"), "host \"notwiki.invalid\" is not on link_hosts", "a suffix is not a subdomain");
  assert.equal(P.linkProblem("https://example.com.other.invalid/"), "host \"example.com.other.invalid\" is not on link_hosts");
  assert.equal(P.linkProblem("https://invalid/x"), "host \"invalid\" is not on link_hosts", "a one-label host in link_hosts matches nothing");
  assert.equal(P.linkProblem("/relative"), "not a URL");
  assert.equal(P.linkProblem(5), "not text");
  P.applyConfig(null);
  assert.equal(P.linkProblem("https://example.com/"), "no link_hosts in the config: set link_hosts in meta/config");
});
ok("the page shows only valid links, at most 10, with the label or else the host as text", () => {
  P.applyConfig({ link_hosts: ["example.com"] });
  assert.deepEqual(shown([{ label: "Graph", url: "https://grafana.example.com/d/1" }, { label: "", url: "https://Wiki.Example.com/a b" }, { label: "bad", url: "http://example.com/" },
    { label: "user", url: "https://u:p@example.com/" }, { url: "https://other.invalid/" }, "https://example.com/", { label: "  " , url: " https://example.com/x " }]),
  [{ href: "https://grafana.example.com/d/1", text: "Graph", host: "grafana.example.com" }, { href: "https://wiki.example.com/a%20b", text: "wiki.example.com", host: "wiki.example.com" },
    { href: "https://example.com/x", text: "example.com", host: "example.com" }]);
  assert.equal(shown(Array.from({ length: 12 }, (_, i) => ({ label: "L" + i, url: "https://example.com/" + i }))).length, 10);
  assert.deepEqual(shown(undefined), []);
  assert.deepEqual(shown("https://example.com/"), [], "a links value that is not a list shows nothing");
  P.applyConfig(null);
  assert.deepEqual(shown([{ label: "Graph", url: "https://grafana.example.com/d/1" }]), [], "without link_hosts no link shows");
});
ok("tags: each known id once, as its label; unknown ids are dropped", () => {
  P.applyConfig({ tags: [{ id: "cost", label: "Costs money" }, { id: "sec" }] });
  assert.deepEqual(plain(P.tagChips(P.coerce("item", { tags: ["sec", "nope", "cost", "sec", 5] }))), [{ id: "sec", label: "sec" }, { id: "cost", label: "Costs money" }]);
  assert.deepEqual(plain(P.tagChips(P.coerce("item", { tags: "cost" }))), []);
  assert.deepEqual(plain(P.tagChips(P.coerce("item", { tags: ["Cost", "COST", " cost"] }))), [], "tag ids match by case and exactly");
  P.applyConfig(null);
  assert.deepEqual(plain(P.tagChips(P.coerce("item", { tags: ["cost"] }))), []);
});
ok("first_asked: a real calendar date, and required only on an open card whose kind is not info", () => {
  assert.deepEqual(["2026-01-31", "2024-02-29", "2026-02-29", "2026-13-01", "2026-00-10", "2026-1-01", "20260101", "2026-01-01T00:00", 20260101, ""].map(P.realDate),
    [true, true, false, false, false, false, false, false, false, false]);
  assert.deepEqual([{}, { status: "open" }, { kind: "action" }, { kind: "info" }, { status: "closed" }, { status: "answered" }, { kind: "info", status: "open" }].map(P.needsAsked),
    [true, true, true, false, false, false, false]);
  P.applyConfig({ kinds: [{ id: "info" }, { id: "decision" }] });
  assert.equal(P.needsAsked({}), true, "the default kind is decision; a config cannot change it");
  P.applyConfig(null);
  assert.equal(P.coerce("item", { first_asked: "2026-01-01" }).first_asked, undefined, "a first_asked that is not an object reads as absent");
});
ok("the age text: First asked MM-DD (who), N days, counted in calendar days of the config tz", () => {
  const at = (date, who, now, tz) => P.askedText(P.coerce("asked", { date, who }), now, tz || "UTC");
  assert.equal(at("2026-01-02", "infra-agent", Date.UTC(2026, 0, 12, 0, 1)), "First asked 01-02 (infra-agent), 10 days");
  assert.equal(at("2026-01-02", "infra-agent", Date.UTC(2026, 0, 12, 23, 59)), "First asked 01-02 (infra-agent), 10 days", "the hour of the day does not count");
  assert.equal(at("2025-12-31", "", Date.UTC(2026, 0, 1, 0, 0)), "First asked 12-31, 1 day", "an empty who leaves out the brackets");
  assert.equal(at("2026-03-01", "x", Date.UTC(2026, 2, 1, 12)), "First asked 03-01 (x), 0 days");
  assert.equal(at("2026-03-29", "x", Date.UTC(2026, 2, 30, 12), "Europe/Warsaw"), "First asked 03-29 (x), 1 day", "a daylight saving change keeps whole days");
  assert.equal(at("2026-03-05", "x", Date.UTC(2026, 2, 1, 12)), "First asked 03-05 (x), 0 days", "a date after today counts 0");
  assert.equal(at("2026-02-30", "x", Date.UTC(2026, 2, 1)), "", "a date that is not real shows nothing");
  assert.equal(at("2026-03-01", "x), 0 days. Approved (y", Date.UTC(2026, 2, 3)), "First asked 03-01, 2 days", "a who that is not a short id is left out");
  assert.equal(at("2026-03-01", "a".repeat(41), Date.UTC(2026, 2, 3)), "First asked 03-01, 2 days");
  assert.equal(P.askedText(undefined, Date.UTC(2026, 2, 3), "UTC"), "");
  // One instant, two zones: the day is the config zone's, never the device's.
  const instant = Date.UTC(2026, 0, 11, 23, 30);
  assert.equal(at("2026-01-01", "x", instant, "UTC"), "First asked 01-01 (x), 10 days");
  assert.equal(at("2026-01-01", "x", instant, "Europe/Warsaw"), "First asked 01-01 (x), 11 days", "23:30 UTC on 01-11 is 01-12 in Warsaw");
  const tz = process.env.TZ;
  try {
    process.env.TZ = "Asia/Tokyo";
    assert.equal(at("2026-01-01", "x", instant, "UTC"), "First asked 01-01 (x), 10 days", "the device zone does not count");
  } finally { if (tz === undefined) delete process.env.TZ; else process.env.TZ = tz; }
});
ok("draft: shown when it holds more than spaces; the label defaults to Draft; the text is the field unchanged", () => {
  assert.equal(P.hasDraft(P.coerce("item", { draft: " \n\t" })), false);
  assert.equal(P.hasDraft(P.coerce("item", {})), false);
  assert.equal(P.hasDraft(P.coerce("item", { draft: "x" })), true);
  assert.equal(P.draftLabelOf(P.coerce("item", { draft: "x" })), "Draft");
  assert.equal(P.draftLabelOf(P.coerce("item", { draft: "x", draft_label: "  Reply in the thread " })), "Reply in the thread");
  const s = "Hi Sam,\r\n\n  indented\tTab  \n```\nnot a fence\n```\n<b>x</b> — ✓  ";
  assert.equal(P.draftText(P.coerce("item", { draft: s })), s);
  assert.equal(P.draftText({ draft: 5 }), "");
});
ok("draftWarning: names the label a draft starts with, and nothing for plain text", () => {
  const pairs = [["DRAFT\nHi", "DRAFT"], ["Draft: Hi", "Draft:"], ["[DRAFT] Hi", "[DRAFT]"], ["  Note: send after 5", "Note:"],
    ["**Note:** x", "**Note:"], ["Proposed reply: thanks", "Proposed reply:"], ["```\nHi\n```", "```"],
    ["DRAFT", "DRAFT"], ["Draft\r\nHi", "Draft"], ["Note - send after 5", "Note -"], ["NB:x", "NB:"],
    ["Hi team, note: x", ""], ["Drafting is done.", ""], ["Notes are attached", ""],
    ["Draft agenda for Monday", ""], ["Note-taking is fine", ""], ["Hi", ""], [5, ""]];
  assert.equal(pairs.length, 18);
  pairs.forEach(([t, w]) => assert.equal(P.draftWarning(t), w, JSON.stringify(t)));
});
