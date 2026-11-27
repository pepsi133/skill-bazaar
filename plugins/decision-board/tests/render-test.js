// The DOM code of the page, against a small DOM stub: the tags, links and first ask of a card,
// the reference sanitizer, and the list of places that write HTML. Run: node render-test.js [board.html]. Exits 1 on the first failure.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const { pageFile, cut, load, ok } = require("./_page.js");

// ---- a DOM stub: elements, text, attributes, and a record of every HTML write
const htmlWrites = [];
class Text { constructor(t) { this.nodeType = 3; this.data = t; this.parentNode = null; } get textContent() { return this.data; } remove() { El.prototype.remove.call(this); } }
const holds = (a, b) => { for (; b; b = b.parentNode) if (b === a) return true; return false; };
class El {
  constructor(tag) { this.localName = tag; this.nodeType = 1; this.childNodes = []; this.attrs = new Map(); this.parentNode = null; }
  get attributes() { return Array.from(this.attrs, ([name, value]) => ({ name, value })); }
  setAttribute(n, v) { this.attrs.set(n.toLowerCase(), String(v)); }
  getAttribute(n) { return this.attrs.has(n) ? this.attrs.get(n) : null; }
  hasAttribute(n) { return this.attrs.has(n); }
  removeAttribute(n) { this.attrs.delete(n.toLowerCase()); }
  set className(v) { this.setAttribute("class", v); }
  get firstChild() { return this.childNodes[0] || null; }
  setCustomValidity(m) { this.validationMessage = String(m); }
  get nextSibling() { const p = this.parentNode; return p ? p.childNodes[p.childNodes.indexOf(this) + 1] || null : null; }
  get children() { return this.childNodes.filter((c) => c.nodeType === 1); }
  appendChild(c) { if (c.parentNode) c.remove(); c.parentNode = this; this.childNodes.push(c); return c; }
  append(...k) { k.forEach((c) => this.appendChild(typeof c === "string" ? new Text(c) : c)); }
  insertBefore(c, ref) { if (c.parentNode) c.remove(); c.parentNode = this; const i = ref ? this.childNodes.indexOf(ref) : -1; if (i < 0) this.childNodes.push(c); else this.childNodes.splice(i, 0, c); return c; }
  remove() { const p = this.parentNode; if (p) { if (holds(this, document.activeElement)) document.activeElement = document.body; p.childNodes.splice(p.childNodes.indexOf(this), 1); this.parentNode = null; } }
  get textContent() { return this.childNodes.map((c) => c.textContent).join(""); }
  set textContent(v) { this.childNodes.forEach((c) => (c.parentNode = null)); this.childNodes = []; if (v !== "") this.appendChild(new Text(String(v))); }
  set innerHTML(v) { htmlWrites.push(v); }
  addEventListener(type, fn) { (this.listeners = this.listeners || {})[type] = fn; }
  focus() { document.activeElement = this; }
  get classList() { const el = this, has = () => (el.getAttribute("class") || "").split(" ").filter(Boolean);
    return { contains: (c) => has().includes(c), toggle: (c, on) => { const l = has().filter((x) => x !== c); if (on === undefined ? !has().includes(c) : on) l.push(c); el.setAttribute("class", l.join(" ")); } }; }
  // "tag.class" selectors only, enough for the page's closest("details.grp").
  closest(sel) { const [tag, cls] = sel.split("."); for (let e = this; e && e.nodeType === 1; e = e.parentNode) if (e.localName === tag && (!cls || e.classList.contains(cls))) return e; return null; }
  get isConnected() { return holds(document.body, this); }
  // The data-* attributes, read only.
  get dataset() { const o = {}; for (const [k, v] of this.attrs) if (k.startsWith("data-")) o[k.slice(5)] = v; return o; }
  querySelector(tag) { return this.querySelectorAll(tag)[0] || null; }
  querySelectorAll(tag) { const out = [], walk = (n) => n.children.forEach((c) => { if (c.localName === tag) out.push(c); walk(c); }); walk(this); return out; }
}
// A tiny HTML parser for the sanitizer cases: tags, quoted attributes, text. Enough for the inputs below, nothing more.
const VOID = new Set(["br", "hr", "img", "input", "meta", "link", "col"]);
function parse(html) {
  const body = new El("body"), stack = [body], re = /<!([^>]*)>|<(\/?)([a-zA-Z][\w:-]*)([^>]*)>|([^<]+)/g;
  let m;
  while ((m = re.exec(html))) {
    const top = stack[stack.length - 1];
    if (m[1] !== undefined) continue;
    if (m[5] !== undefined) { top.appendChild(new Text(m[5])); continue; }
    const tag = m[3].toLowerCase();
    if (tag === "html" || tag === "body") continue;
    if (m[2]) { const i = stack.map((e) => e.localName).lastIndexOf(tag); if (i > 0) stack.length = i; continue; }
    const e = new El(tag), ar = /([^\s=/]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+)))?/g;
    let a;
    while ((a = ar.exec(m[4]))) e.setAttribute(a[1], a[2] ?? a[3] ?? a[4] ?? "");
    top.appendChild(e);
    if (!VOID.has(tag) && !/\/\s*$/.test(m[4])) stack.push(e);
  }
  return { body, createElement: (t) => new El(t) };
}
const document = { createElement: (t) => new El(t), createDocumentFragment: () => new El("#fragment"), adoptNode: (n) => n,
  body: new El("body"), activeElement: null, contains(n) { return holds(this.body, n); },
  createTextNode: (t) => new Text(t), querySelector: () => null, documentElement: { style: { setProperty() {} } }, addEventListener() {} };
document.activeElement = document.body;
const DOMParser = class { parseFromString(s) { return parse(s); } };
const ids = {};
const copied = [];
const P = load({ document, DOMParser,
  navigator: { clipboard: { writeText: (s) => { copied.push(s); return Promise.resolve(); } } },
  setTimeout: () => 0, window: {}, cards: new Map(), launchOn: true,
  buildCard: (it) => { const ta = new El("textarea"), el = new El("article"); el.appendChild(ta); return { el, ta }; },
  updateCard: () => {}, brokenCard: () => new El("article"), $: (id) => ids[id] },
  cut("  function h(tag, attrs)", "  function fmt(s)") + cut("  function set(s)", "  // ---- cards. Every DOM id") + cut("  function renderMeta", "  function updateCard") + cut("  // Give focus back to el when a DOM move took it away", "  var blockedKey = null;"));

const find = (n, tag) => n.querySelectorAll(tag);
const card = () => ({ chips: new El("div"), links: new El("div"), launch: new El("div"), asked: new El("div") });

ok("a card renders only the valid links, with the parsed href, the label as text and the host after it", () => {
  P.applyConfig({ tz: "UTC", link_hosts: ["example.com"], tags: [{ id: "cost", label: "Costs <b>money</b>" }] });
  const c = card(), label = "<img src=x onerror=alert(1)>";
  P.renderMeta(c, P.coerce("item", { id: "a", tags: ["cost", "nope"], first_asked: { date: "2026-03-01", who: "infra-agent" },
    links: [{ label: "first", url: "http://example.com/" }, { label, url: "https://Wiki.Example.com/a b" }, { label: "", url: "https://example.com/z" },
      { label: "u", url: "https://u:p@example.com/" }, { label: "js", url: "javascript:alert(1)" }] }), Date.UTC(2026, 2, 3));
  const as = find(c.links, "a");
  assert.deepEqual(as.map((a) => [a.getAttribute("href"), a.textContent, a.getAttribute("target"), a.getAttribute("rel")]),
    [["https://wiki.example.com/a%20b", label, "_blank", "noopener noreferrer"], ["https://example.com/z", "example.com", "_blank", "noopener noreferrer"]]);
  assert.deepEqual(find(c.links, "span").filter((s) => s.getAttribute("class") === "small muted").map((s) => s.textContent), [" wiki.example.com"],
    "the host follows a label that differs from it, and only then");
  assert.equal(c.asked.textContent, "First asked 03-01 (infra-agent), 2 days");
  assert.deepEqual(find(c.chips, "span").map((s) => s.textContent), ["Costs <b>money</b>"]);
  assert.deepEqual(htmlWrites, [], "no HTML is written");
  P.applyConfig({ tz: "UTC" });
});
ok("a card renders its valid launch keys as board-launcher links in a new tab, with action/name after a label", () => {
  P.applyConfig({ tz: "UTC" });
  P.launchSeen.clear();                                           // a new visit: the page showed no card yet
  const c = card(), label = "<img src=x onerror=alert(1)>";
  const it = P.coerce("item", { id: "a", launch: [{ action: "tmux", name: "demo", label }, { action: "term", name: "sample-project" },
    { action: "run", name: "demo" }, { action: "ssh", name: "Host" }, { action: "ssh", name: "a/b" }, { action: "ide", name: "x", label: "  " },
    { action: "claude", name: "p", label: "term/home" }] });
  P.renderMeta(c, it, Date.UTC(2026, 2, 3));
  const as = find(c.launch, "a");
  assert.deepEqual(as.map((a) => [a.getAttribute("href"), a.textContent, a.getAttribute("target"), a.getAttribute("rel")]),
    [["board-launcher://tmux/demo", label, "_blank", "noopener noreferrer"], ["board-launcher://term/sample-project", "term/sample-project", "_blank", "noopener noreferrer"],
      ["board-launcher://ide/x", "ide/x", "_blank", "noopener noreferrer"], ["board-launcher://claude/p", "claude/p", "_blank", "noopener noreferrer"]]);
  assert.deepEqual(find(c.launch, "span").filter((s) => s.getAttribute("class") === "small muted key").map((s) => s.textContent), [" tmux/demo"],
    "a label is followed by the real key; a label that reads like another key is not shown");
  assert.equal(c.launch.hidden, false);
  assert.deepEqual(htmlWrites, [], "no HTML is written");
  P.launchOn = false;
  P.renderMeta(c, it, Date.UTC(2026, 2, 3));
  assert.deepEqual([find(c.launch, "a").length, c.launch.hidden], [0, true], "a device with the switch off shows no key");
  P.launchOn = true;
  P.renderMeta(c, it, Date.UTC(2026, 2, 3));
  assert.equal(find(c.launch, "a").length, 4);
  P.renderMeta(c, P.coerce("item", { id: "a" }), Date.UTC(2026, 2, 3));
  assert.deepEqual([c.launch.childNodes.length, c.launch.hidden], [0, true], "a card without launch keys shows none");
});
ok("a launch key that is new on an open card shows the tag changed and is no link for 2 s; the first render shows no tag", () => {
  P.applyConfig({ tz: "UTC" });
  P.launchSeen.clear();                                           // a new visit: the page showed no card yet
  const T = Date.UTC(2026, 2, 3, 12, 0, 0), timers = [], wasTimeout = P.setTimeout, writes = htmlWrites.length;
  let scheduled = 0;
  P.setTimeout = (f, ms) => { timers.push({ f, ms }); return timers.length; };
  P.schedule = () => { scheduled++; };
  const item = (launch) => P.coerce("item", { id: "a", launch });
  // One row per key: [text of the link, href, target, aria-disabled, the tag text, the key after a label].
  const rows = (c) => c.launch.children.map((sp) => { const a = find(sp, "a")[0], cls = (k) => find(sp, "span").filter((x) => x.getAttribute("class") === k).map((x) => x.textContent).join("|");
    return [a.textContent, a.getAttribute("href"), a.getAttribute("target"), a.getAttribute("aria-disabled"), cls("tag soon"), cls("small muted key")]; });
  const live = (text, key, lab) => [text, "board-launcher://" + key, "_blank", null, "", lab ? " " + key : ""];
  const marked = (text, key, lab) => [text, "board-launcher://" + key, "_blank", null, "changed", lab ? " " + key : ""];
  const inert = (text, key, lab) => [text, null, null, "true", "changed", lab ? " " + key : ""];
  const c = card();
  const first = [{ action: "tmux", name: "demo", label: "Open the session" }, { action: "term", name: "home" }];
  P.renderMeta(c, item(first), T);
  assert.deepEqual(rows(c), [live("Open the session", "tmux/demo", true), live("term/home", "term/home")], "the first render: no tag");
  P.renderMeta(c, item(first), T + 60000);
  P.renderMeta(c, item([{ action: "tmux", name: "demo", label: "Attach" }, { action: "term", name: "home", label: "Home" }]), T + 61000);
  assert.deepEqual([rows(c), timers.length], [[live("Attach", "tmux/demo", true), live("Home", "term/home", true)], 0], "another label on the same key is no new key");
  // The same label on another name, and one more key.
  const second = [{ action: "tmux", name: "other", label: "Attach" }, { action: "term", name: "home", label: "Home" }, { action: "ide", name: "x" }];
  const T2 = T + 120000;
  P.renderMeta(c, item(second), T2);
  assert.deepEqual(rows(c), [inert("Attach", "tmux/other", true), live("Home", "term/home", true), inert("ide/x", "ide/x")], "a new key is no link at first");
  assert.equal(find(c.launch, "a").filter((a) => a.hasAttribute("href")).length, 1, "no href: no click, no Enter, no middle click and no menu entry opens it");
  // Without an href an <a> has no role: the page names it a link that is off, for the time of the wait only.
  const roles = (x) => find(x.launch, "a").map((a) => [a.getAttribute("role"), a.getAttribute("aria-disabled"), a.hasAttribute("href")]);
  assert.deepEqual(roles(c), [["link", "true", false], [null, null, true], ["link", "true", false]]);
  assert.deepEqual(timers.map((t) => t.ms >= 2000 && t.ms <= 2100), [true], "one timer to render again after the 2 s");
  P.renderMeta(c, item(second), T2 + 1999);
  assert.deepEqual([rows(c)[0], timers.length], [inert("Attach", "tmux/other", true), 1], "still no link at 1.999 s, and no second timer");
  timers[0].f();
  assert.equal(scheduled, 1, "the timer only asks for a render");
  P.renderMeta(c, item(second), T2 + 2000);
  assert.deepEqual(rows(c), [marked("Attach", "tmux/other", true), live("Home", "term/home", true), marked("ide/x", "ide/x")], "after 2 s the key is a link again and keeps its tag");
  assert.deepEqual(find(c.launch, "a").map((a) => a.getAttribute("rel")), ["noopener noreferrer", "noopener noreferrer", "noopener noreferrer"]);
  assert.deepEqual(roles(c), [[null, null, true], [null, null, true], [null, null, true]], "a link again: no role and no aria-disabled left");
  // A timer that fires early: the render arms a new one.
  P.renderMeta(c, item(second.concat([{ action: "ssh", name: "lab-vm-01" }])), T2 + 10000);
  assert.equal(timers.length, 2);
  timers[1].f();
  P.renderMeta(c, item(second.concat([{ action: "ssh", name: "lab-vm-01" }])), T2 + 11000);
  assert.deepEqual([rows(c)[3], timers.length], [inert("ssh/lab-vm-01", "ssh/lab-vm-01"), 3]);
  // A key that left and came back is new again. A key that stayed keeps its state.
  P.renderMeta(c, item([{ action: "term", name: "home", label: "Home" }]), T2 + 20000);
  assert.deepEqual(rows(c), [live("Home", "term/home", true)]);
  P.renderMeta(c, item(first), T2 + 30000);
  assert.deepEqual(rows(c), [inert("Open the session", "tmux/demo", true), live("term/home", "term/home")]);
  // The switch of the device is no change of the card: keys that come into view by the switch have no tag.
  P.launchSeen.clear();
  const d = card();
  P.launchOn = false;
  P.renderMeta(d, item(first), T);
  assert.deepEqual([d.launch.hidden, rows(d)], [true, []]);
  P.launchOn = true;
  P.renderMeta(d, item(first), T + 500);
  assert.deepEqual(rows(d), [live("Open the session", "tmux/demo", true), live("term/home", "term/home")]);
  // A key that changed while the switch was off is new when it shows.
  P.launchOn = false;
  P.renderMeta(d, item(second), T + 1000);
  P.launchOn = true;
  P.renderMeta(d, item(second), T + 1500);
  assert.deepEqual(rows(d)[0], inert("Attach", "tmux/other", true), "0.5 s after the change");
  P.renderMeta(d, item(second), T + 3000);
  assert.deepEqual(rows(d)[0], marked("Attach", "tmux/other", true));
  assert.equal(htmlWrites.length, writes, "no HTML is written");
  P.setTimeout = wasTimeout; delete P.schedule;
  const src = fs.readFileSync(pageFile, "utf8");
  assert.ok(src.includes("var LAUNCH_WAIT_MS = 2000;"));
});
ok("a launch key that changes while its card is away from the board is new when the card comes back", () => {
  P.applyConfig({ tz: "UTC" });
  const T = Date.UTC(2026, 2, 3, 12, 0, 0), timers = [], wasTimeout = P.setTimeout;
  P.setTimeout = (f, ms) => { timers.push({ f, ms }); return timers.length; };
  P.schedule = () => {};
  const item = (id, launch) => P.coerce("item", { id, launch });
  const rows = (c) => c.launch.children.map((sp) => { const a = find(sp, "a")[0]; return [a.textContent, a.getAttribute("href"), find(sp, "span").filter((x) => x.getAttribute("class") === "tag soon").map((x) => x.textContent).join("|")]; });
  const one = [{ action: "tmux", name: "demo", label: "Open the session" }], other = [{ action: "tmux", name: "other", label: "Open the session" }];
  // The card leaves the card list, and the render drops its element. It comes back with another key: a new element.
  P.renderMeta(card(), item("gone", one), T);
  const back = card();
  P.renderMeta(back, item("gone", other), T + 5000);
  assert.deepEqual(rows(back), [["Open the session", null, "changed"]], "the key under the same label is new: the tag, and no link");
  assert.equal(timers.length, 1, "one timer to render again");
  P.renderMeta(back, item("gone", other), T + 6999);
  assert.deepEqual(rows(back), [["Open the session", null, "changed"]], "still no link at 1.999 s");
  P.renderMeta(back, item("gone", other), T + 7000);
  assert.deepEqual(rows(back), [["Open the session", "board-launcher://tmux/other", "changed"]], "a link again after the wait");
  // The wait does not start again when the card leaves and comes back once more within it.
  P.renderMeta(card(), item("gone2", one), T);
  P.renderMeta(card(), item("gone2", other), T + 5000);
  const again = card();
  P.renderMeta(again, item("gone2", other), T + 6000);
  assert.deepEqual(rows(again), [["Open the session", null, "changed"]], "the same wait goes on in the new element");
  P.renderMeta(again, item("gone2", other), T + 7000);
  assert.equal(rows(again)[0][1], "board-launcher://tmux/other");
  // A card that the page never showed has no tag, also under an id that is a name on Object.prototype.
  for (const id of ["never", "constructor", "__proto__"]) assert.deepEqual(rows((() => { const c = card(); P.renderMeta(c, item(id, one), T); return c; })()), [["Open the session", "board-launcher://tmux/demo", ""]], id);
  P.setTimeout = wasTimeout; delete P.schedule;
});
ok("the page writes a launch link only from the scheme of the schema, and wires the device switch", () => {
  const src = fs.readFileSync(pageFile, "utf8");
  assert.equal(src.split("board-launcher").length - 1, 1, "the scheme is written once, in the schema");
  assert.ok(src.includes('<label id="launchsw" class="small muted" hidden><input type="checkbox" id="launchdev">'));
  assert.ok(src.includes('$("launchdev").addEventListener("change"'));
  assert.ok(src.includes('lv === "1" || (lv !== "0" && window.matchMedia("(hover: hover) and (pointer: fine)").matches)'), "no stored choice: on with a mouse, off on a phone");
});
ok("without valid links, tags or a first ask the boxes are empty and hidden", () => {
  P.applyConfig({ tz: "UTC", link_hosts: ["example.com"] });
  const c = card();
  P.renderMeta(c, P.coerce("item", { id: "b", links: [{ label: "x", url: "https://other.invalid/" }], tags: ["cost"], first_asked: { date: "2026-02-30" } }), Date.UTC(2026, 2, 3));
  assert.deepEqual([c.links.childNodes.length, c.links.hidden, c.chips.hidden, c.asked.textContent, c.asked.hidden], [0, true, true, "", true]);
  P.applyConfig({ tz: "UTC" });
});
ok("sanitizeRef: no script, no on* attribute, no javascript: href, no url() of an unlisted host", () => {
  P.applyConfig({ tz: "UTC", domains: ["docs.example.com"] });
  const out = P.sanitizeRef('<p onclick="alert(1)" class="k">hi<script>alert(1)</script></p><a href="javascript:alert(1)">x</a><a href="https://docs.example.com/a">y</a>' +
    '<svg><rect fill="url(https://evil.invalid/a)" stroke="url(#g)"/><rect fill="url(https://docs.example.com/p.svg)"/></svg>' +
    '<span style="color: red; background-color: url(https://evil.invalid/x)" onmouseover="x()">s</span>');
  const p = find(out, "p")[0], a = find(out, "a"), r = find(out, "rect"), s = find(out, "span")[0];
  assert.deepEqual([p.attributes.map((x) => x.name), p.textContent, find(out, "script").length], [["class"], "hi", 0]);
  assert.deepEqual(a.map((x) => [x.getAttribute("href"), x.getAttribute("target"), x.getAttribute("rel")]),
    [[null, "_blank", "noopener noreferrer"], ["https://docs.example.com/a", "_blank", "noopener noreferrer"]]);
  assert.deepEqual(r.map((x) => [x.getAttribute("fill"), x.getAttribute("stroke")]), [[null, "url(#ref-g)"], ["url(https://docs.example.com/p.svg)", null]]);
  assert.deepEqual([s.getAttribute("style"), s.getAttribute("onmouseover")], ["color: red", null]);
  P.applyConfig({ tz: "UTC" });
});
ok("HTML reaches the page only at the known places, each through fmtText", () => {
  const src = fs.readFileSync(pageFile, "utf8"), js = src.slice(src.indexOf("<script>"));
  const re = /[\w.$[\]"]+(\.(innerHTML|outerHTML)|\[\s*["'](innerHTML|outerHTML)["']\s*\])\s*=[^;]*|insertAdjacentHTML|document\.write|createContextualFragment|Reflect\.set|setHTML|srcdoc|outerHTML/g, sites = js.match(re);
  assert.deepEqual(sites, ["c.summary.innerHTML = fmtText(it.summary)", "c.evBody.innerHTML = fmtText(it.evidence)", "body.innerHTML = fmtText(s.body)"]);
  // The check sees every other way to write HTML.
  const probe = 'e["innerHTML"] = x; e[\'outerHTML\'] = x; Reflect.set(e, "innerHTML", x); e.setHTML(x); f.srcdoc = x; e.outerHTML = x; e.insertAdjacentHTML("beforeend", x); document.write(x); r.createContextualFragment(x);';
  assert.equal(probe.match(re).length, 9, "a positive control for the pattern");
});
ok("the footer always names the zone", () => {
  const src = fs.readFileSync(pageFile, "utf8");
  assert.match(src, /<footer id="foot" class="page-foot"><span id="zone" class="small muted"><\/span>/, "#zone is the first child of #foot");
  assert.ok(!/<span id="zone"[^>]*hidden/.test(src), "#zone is not hidden");
  assert.ok(/<section id="archived" class="notes" hidden aria-label="Archived guides"><\/section>\s*<footer id="foot"/.test(src), "the footer follows the last notes section");
  const render = src.slice(src.indexOf("  function render() {"), src.indexOf("  // The cards of a list in order."));
  assert.ok(render.includes('$("zone").textContent = zoneNote(cfg.tz);'));
  P.applyConfig({ tz: "Europe/Warsaw" });
  assert.equal(P.zoneNote(P.cfg.tz), "Times in Europe/Warsaw");
  P.applyConfig({ tz: "UTC" });
});
ok("the footer names where the settings live", () => {
  const src = fs.readFileSync(pageFile, "utf8");
  assert.ok(src.includes('<footer id="foot" class="page-foot"><span id="zone" class="small muted"></span><span id="settings" class="small muted" hidden></span><label id="launchsw" class="small muted" hidden><input type="checkbox" id="launchdev"> Show launch keys on this device</label></footer>'));
  assert.ok(src.includes('$("settings").textContent = cfg.settings; $("settings").hidden = !cfg.settings;'));
  const Q = load();
  Q.applyConfig({ tz: "UTC", settings: "Settings: .board/config.json" });
  assert.equal(Q.cfg.settings, "Settings: .board/config.json");
  Q.applyConfig({ tz: "UTC", settings: 5 });
  assert.equal(Q.cfg.settings, "");
  Q.applyConfig({ tz: "UTC" });
  assert.equal(Q.cfg.settings, "");
});
ok("CSS: one [hidden] rule hides every element, whatever its display", () => {
  const src = fs.readFileSync(pageFile, "utf8");
  assert.equal(src.split("[hidden] { display: none !important; }").length - 1, 1);
  assert.ok(!/\.donebox\[hidden\]|\.guide\[hidden\]|\.links\[hidden\]/.test(src));
});
ok("CSS: the children of the agent strip may shrink, so a long summary ends in an ellipsis inside the box", () => {
  const src = fs.readFileSync(pageFile, "utf8");
  assert.ok(src.includes(".agentnow summary { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }\n.agentnow > * { min-width: 0; }"));
});
ok("CSS: the Assign select never grows past its row, so a long person label is cut instead of widening the page", () => {
  const src = fs.readFileSync(pageFile, "utf8"), rule = /^\.ctl select \{([^}]*)\}/m.exec(src);
  assert.ok(rule, "the .ctl select rule");
  assert.match(rule[1], /(^|;)\s*max-width: 100%;/);
  assert.match(rule[1], /(^|;)\s*min-width: 0;/);
  assert.match(rule[1], /(^|;)\s*text-overflow: ellipsis;/);
  const row = /^\.ctl \{([^}]*)\}/m.exec(src);
  assert.ok(row, "the .ctl rule");
  assert.match(row[1], /(^|;)\s*min-width: 0;/, "the row may shrink in the card grid, so the select's max-width has a bound");
});
ok("CSS: a refused snooze date shows: the invalid date field has the red border of the now token", () => {
  const src = fs.readFileSync(pageFile, "utf8");
  assert.ok(src.includes(".snz input:invalid { border-color: var(--now); }"));
  assert.ok(src.includes(".tag.now { background: var(--now-bg); color: var(--now); }"), "--now is the red of the now priority tag");
});
ok("CSS: the slim row of a snoozed card may shrink, so its title ends in an ellipsis instead of widening the page", () => {
  const src = fs.readFileSync(pageFile, "utf8"), rule = /^\.card\.slim > \.slimrow \{([^}]*)\}/m.exec(src);
  assert.ok(rule, "the .card.slim > .slimrow rule");
  assert.match(rule[1], /(^|;)\s*min-width: 0;/);
});
ok("CSS: a long launch key wraps inside its card and is never cut: no nowrap, no clip and no ellipsis on the key", () => {
  const src = fs.readFileSync(pageFile, "utf8"), css = src.slice(src.indexOf("<style>"), src.indexOf("</style>"));
  const rules = css.split("\n").filter((l) => /\.key\b/.test(l.split("{")[0]));
  assert.ok(rules.length >= 1, "a rule for the key");
  const key = /^\.launch \.key \{([^}]*)\}/m.exec(css);
  assert.ok(key, "the .launch .key rule");
  assert.match(key[1], /(^|;)\s*overflow-wrap: anywhere;/);
  for (const r of rules) assert.ok(!/nowrap|text-overflow|overflow(-x)?:\s*(hidden|clip)|line-clamp/.test(r), r);
  const link = /^\.launch \.link \{([^}]*)\}/m.exec(css);
  assert.ok(link && /min-width: 0;/.test(link[1]) && /max-width: 100%;/.test(link[1]), "the row of a key may shrink to the card");
  assert.ok(/^\.links \{[^}]*flex-wrap: wrap;[^}]*min-width: 0;/m.test(css), "the keys wrap to the next line");
});
ok("CSS: on a coarse pointer the Needs you button and Keep as a note are 44px high", () => {
  const src = fs.readFileSync(pageFile, "utf8"), css = src.slice(src.indexOf("<style>"), src.indexOf("</style>"));
  const m = /^@media \(pointer: coarse\) \{ ([^{}]*) \{([^}]*)\} \}$/m.exec(css);
  assert.ok(m, "one rule inside @media (pointer: coarse)");
  assert.deepEqual(m[1].split(",").map((x) => x.trim()).sort(), ["#needbox", "button.link.keep"]);
  assert.match(m[2], /(^|;)\s*min-height: 44px;/);
  assert.ok(css.indexOf("@media (pointer: coarse)") > css.indexOf("button.link {"), "after the rule that sets min-height: 0 on a link button");
  assert.ok(src.includes('<button id="needbox" class="need" type="button"'), "the id is on the button");
});
ok("draft: the box shows the field as text, and Copy passes the stored field to the clipboard byte for byte", () => {
  const s = "Hi Sam,\r\n\n  indented\tTab  \n```\nnot a fence\n```\n<b>x</b> — ✓  ", c = {};
  P.buildDraft(c);
  assert.equal(c.draft.hidden, true, "hidden before any render");
  c.it = P.coerce("item", { id: "a", draft: s, draft_label: "Reply <i>here</i>" });
  P.renderDraft(c, c.it);
  assert.equal(c.draft.hidden, false);
  assert.equal(c.dpre.textContent, s);
  assert.equal(c.dlabel.textContent, "Reply <i>here</i>");
  c.dcopy.listeners.click();
  assert.deepEqual(copied, [s]);
  assert.equal(copied[0].length, s.length);
  assert.deepEqual(htmlWrites, []);
  P.renderDraft(c, P.coerce("item", { id: "a" }));
  assert.equal(c.draft.hidden, true);
  assert.equal(c.dpre.textContent, "");
});
ok("groups: a card that moves to a later group while its text box has focus keeps the focus", () => {
  ids.groups = new El("div"); document.body.appendChild(ids.groups);
  const x = P.coerce("item", { id: "x" }), G = (a, b) => [{ id: "ga", label: "A", fold: false, cards: a }, { id: "gb", label: "B", fold: false, cards: b }];
  P.renderGroups(G([x], []));
  const ta = P.cards.get("x").ta; ta.focus();
  assert.equal(document.activeElement, ta);
  P.renderGroups(G([], [x]));
  assert.equal(document.activeElement, ta);
  assert.equal(P.cards.get("x").el.parentNode, P.groupEls.get("gb").list);
  assert.equal(P.groupEls.get("ga").el.hidden, true);
  P.renderGroups(G([x], []));
  assert.equal(document.activeElement, ta);
  assert.deepEqual(htmlWrites, []);
});
ok("groups: one focus snapshot for every group list, and one restore at the end", () => {
  const listA = new El("div"), listB = new El("div"), x = P.coerce("item", { id: "y" });
  document.body.appendChild(listA); document.body.appendChild(listB);
  P.placeCards(listA, [x]);
  const ta = P.cards.get("y").ta; ta.focus();
  P.placeCards(listA, [], ta);
  assert.equal(document.activeElement, document.body, "the move out of listA drops focus");
  P.placeCards(listB, [x], ta);
  assert.equal(document.activeElement, ta, "placeCards restores the focus it was given");
  // renderGroups passes its one snapshot to every placeCards call and restores it once more at the end.
  const real = P.placeCards, seen = [];
  P.placeCards = (cont, list, focused) => { seen.push(focused); real(cont, list, focused); document.activeElement = document.body; };
  try {
    const G = (a, b) => [{ id: "ga", label: "A", fold: false, cards: a }, { id: "gb", label: "B", fold: false, cards: b }];
    P.renderGroups(G([x], []));
    ta.focus();
    seen.length = 0;
    P.renderGroups(G([], [x]));
    assert.equal(seen.length, 2);
    assert.ok(seen.every((f) => f === ta), "every group list gets the snapshot taken before the first");
    assert.equal(document.activeElement, ta, "the end of renderGroups restores the focus");
  } finally { P.placeCards = real; }
  listA.remove(); listB.remove();
});
ok("the side list shows only with two or more groups that hold a card, and never on a guide tab", () => {
  ids.side = new El("nav"); ids.board = new El("div");
  const g = (id, n) => ({ id, label: id, fold: false, cards: Array.from({ length: n }, (_, i) => ({ id: id + i })) });
  P.renderSide([g("a", 2), g("b", 0)], false);
  assert.deepEqual([ids.side.hidden, ids.board.classList.contains("has-side")], [true, false]);
  P.renderSide([g("a", 2), g("b", 1)], false);
  assert.deepEqual([ids.side.hidden, ids.board.classList.contains("has-side"), ids.side.children.length], [false, true, 2]);
  P.renderSide([g("a", 2), g("b", 1)], true);
  assert.equal(ids.side.hidden, true);
});
// A second sandbox for render, updateCard, renderDue and goToCard: the other DOM functions of render are stubs.
const qids = {}, shown = { groups: null, view: [] };
const Q = load({ document, DOMParser, navigator: { clipboard: { writeText: () => Promise.resolve() } }, setTimeout: () => 0, window: {},
  cards: new Map(), cardDocs: new Map(), meta: null, launchOn: false, sending: false, dueKey: null, lastDay: "", lastWeek: 0,
  $: (id) => qids[id] || (qids[id] = new El("div")), fmt: () => "", ready: () => false, saveFilter: () => {}, wakeWaiting: () => false,
  renderGuide: () => {}, renderTabs: () => {}, renderArchived: () => {}, renderBlocked: () => {}, renderSide: () => {}, renderNotes: () => {}, renderSync: () => {},
  renderNow: () => {}, agentStatus: null, seenCards: null, markAllSeen: () => {}, seenOne: () => {}, wakeOutcome: "",
  renderGroups: (g) => { shown.groups = g; }, placeCards: () => {}, bringIntoView: (el) => { shown.view.push(el); },
  lingerUntil: new Map(), LINGER_MS: 4000 },
  cut("  function h(tag, attrs)", "  function fmt(s)") + cut("  function set(s)", "  // ---- cards. Every DOM id") +
  cut("  function setSave(c, t)", "  function updateCard") + cut("  function updateCard(c, it)", "  // A card that fails to render") +
  cut("  function render() {", "  // Give focus back to el") + cut('  // "Due today": a link per card', "  // Scroll an element to just below"));
// A card object whose every DOM part is a stub element.
const cardObj = () => new Proxy({}, { get: (o, k) => (k in o || typeof k !== "string" ? o[k] : (o[k] = new El("div"))) });

ok("the device switch for launch keys shows only when a card has a valid launch key, and follows the state of the device", () => {
  Q.applyConfig({ tz: "UTC" });
  Q.items.clear();
  Q.clockMs = () => Date.UTC(2026, 10, 13);
  Q.items.set("a", Q.coerce("item", { id: "a", title: "T", launch: [{ action: "run", name: "x" }] }));
  Q.render();
  assert.equal(qids.launchsw.hidden, true, "no valid key on the board: no switch");
  Q.items.set("b", Q.coerce("item", { id: "b", title: "T", launch: [{ action: "tmux", name: "demo" }] }));
  Q.launchOn = true;
  Q.render();
  assert.deepEqual([qids.launchsw.hidden, qids.launchdev.checked], [false, true]);
  Q.launchOn = false;
  Q.render();
  assert.deepEqual([qids.launchsw.hidden, qids.launchdev.checked], [false, false], "the switch stays in view when it is off");
  Q.items.clear();
});
ok("the due strip and the card due tag use the day of the config tz, not of UTC", () => {
  Q.applyConfig({ tz: "Europe/Warsaw" });
  Q.items.clear();
  const it = Q.coerce("item", { id: "a", title: "Renew", due: "2026-11-14", priority: "soon" });
  Q.items.set("a", it);
  Q.clockMs = () => Date.UTC(2026, 10, 13, 23, 1); // 00:01 on 11-14 in Warsaw, still 11-13 in UTC
  Q.render();
  assert.equal(Q.lastDay, "2026-11-14");
  assert.equal(qids.settings.hidden, true, "#settings is hidden while the config has no settings line");
  assert.equal(qids.due.hidden, false);
  assert.ok(qids.due.textContent.includes("Due today"), qids.due.textContent);
  const c = cardObj();
  Q.buildControls(c);
  Q.updateCard(c, it);
  assert.deepEqual([c.due.textContent, c.due.hidden, c.due.getAttribute("class")], ["Due today", false, "tag now"]);
  htmlWrites.length = 0;
  Q.applyConfig({ tz: "UTC" });
});
ok("the due strip hides when no card is due", () => {
  Q.applyConfig({ tz: "UTC" });
  Q.renderDue([Q.coerce("item", { id: "a", due: "2026-11-13" })], "2026-11-13");
  assert.equal(qids.due.hidden, false);
  Q.renderDue([], "2026-11-13");
  assert.equal(qids.due.hidden, true);
  assert.equal(qids.due.textContent, "");
});
ok("the header counts the cards that need the operator; the info count is apart and hides at zero; an info card is quieter", () => {
  Q.applyConfig({ tz: "UTC" });
  Q.items.clear(); Q.resp.clear();
  Q.clockMs = () => Date.UTC(2026, 10, 13);
  const src = fs.readFileSync(pageFile, "utf8");
  assert.ok(src.includes('<button id="needbox" class="need" type="button" title="Go to the next card that needs you" aria-disabled="true">Needs you <b id="c-need">0</b></button><span id="infobox" class="info" hidden>Info <b id="c-info">0</b></span><span>Unsent <b id="c-unsent">0</b></span>'));
  assert.ok(!src.includes("c-open"), "the old open count is gone from the header");
  Q.render();
  assert.deepEqual([qids["c-need"].textContent, qids.needbox.classList.contains("on"), qids.infobox.hidden], ["0", false, true], "an empty board");
  const dec = Q.coerce("item", { id: "a", title: "T", options: ["Yes", "No"] }), info = Q.coerce("item", { id: "i", title: "News", kind: "info" });
  Q.items.set("a", dec);
  Q.render();
  assert.deepEqual([qids["c-need"].textContent, qids.needbox.classList.contains("on"), qids.infobox.hidden], ["1", true, true], "a board without info cards shows no info count");
  Q.items.set("i", info);
  Q.items.set("act", Q.coerce("item", { id: "act", title: "Do", kind: "action" }));
  Q.render();
  assert.deepEqual([qids["c-need"].textContent, qids["c-info"].textContent, qids.infobox.hidden, qids["c-unsent"].textContent], ["2", "1", false, "0"]);
  const ci = cardObj(), ca = cardObj();
  Q.buildControls(ci); Q.updateCard(ci, info);
  Q.buildControls(ca); Q.updateCard(ca, Q.items.get("act"));
  assert.deepEqual([ci.kind.textContent, ci.kind.getAttribute("class"), ci.kind.hidden, ci.el.classList.contains("info")], ["Info", "tag", false, true]);
  assert.deepEqual([ca.kind.textContent, ca.kind.getAttribute("class"), ca.el.classList.contains("info")], ["Action", "tag now", false]);
  htmlWrites.length = 0;
  Q.items.clear();
});
ok("the bar of failed sources shows one text line per source and hides when none failed", () => {
  Q.applyConfig({ tz: "UTC" });
  Q.items.clear(); Q.cardDocs.clear();
  const src = fs.readFileSync(pageFile, "utf8");
  assert.ok(src.includes('<div id="srcfail" class="srcfail" hidden role="status" aria-label="Sources that could not be read"></div>\n  <section id="agentnow"'), "above the agent strip, hidden at first");
  Q.render();
  assert.deepEqual([qids.srcfail.hidden, qids.srcfail.childNodes.length], [true, 0], "a board without a failed source shows no bar");
  const reason = "<img src=x onerror=alert(1)>";
  Q.cardDocs.set("main", Q.coerce("cards", { cards: [], failed: [{ source: "mail", since: "2026-11-13T09:00:00+00:00", reason }, { source: "tracker", since: "", reason: "" }] }));
  htmlWrites.length = 0;
  Q.render();
  assert.equal(qids.srcfail.hidden, false);
  assert.deepEqual(qids.srcfail.children.map((e) => e.textContent),
    ["Source mail could not be read: " + reason + ". Its cards can be out of date.", "Source tracker could not be read. Its cards can be out of date."]);
  assert.deepEqual(htmlWrites, [], "the reason is text, never HTML");
  Q.cardDocs.set("main", Q.coerce("cards", { cards: [] }));
  Q.render();
  assert.deepEqual([qids.srcfail.hidden, qids.srcfail.childNodes.length], [true, 0], "the bar goes when the source is read again");
  Q.cardDocs.clear();
});
ok("Needs you is a button: a tap goes to the next card that needs the operator with a flash, the next tap to the one after, then to the first again", () => {
  Q.applyConfig({ tz: "UTC" });
  Q.items.clear(); Q.resp.clear(); Q.cards.clear();
  Q.clockMs = () => Date.UTC(2026, 10, 13);
  const src = fs.readFileSync(pageFile, "utf8");
  assert.ok(src.includes('$("needbox").addEventListener("click", goToNeed);'), "a real button with a click: the keyboard reaches it");
  const flashes = [], was = Q.bringIntoView;
  Q.bringIntoView = (el, flash) => { flashes.push([el, flash]); };
  const put = (id, x) => { Q.items.set(id, Q.coerce("item", Object.assign({ id, title: id, options: ["Yes", "No"] }, x))); const el = new El("article"); document.body.appendChild(el); Q.cards.set(id, { el }); return el; };
  const now = put("n1", { priority: "now" }), later = put("l1", { priority: "later" }), soon = put("s1", { priority: "soon" });
  put("i1", { kind: "info", priority: "now", options: undefined }); put("x1", { status: "closed" });
  Q.needAt = "";
  Q.render();
  assert.deepEqual([qids.needbox.getAttribute("aria-disabled"), qids["c-need"].textContent], ["false", "3"]);
  for (let i = 0; i < 4; i++) Q.goToNeed();
  assert.deepEqual(flashes.map((x) => x[0]), [now, soon, later, now], "the order of the All tab; the info card and the closed card are passed over");
  assert.ok(flashes.every((x) => x[1] === true), "every jump flashes the card");
  // The card of the last jump was answered: the next tap starts at the first card that still needs the operator.
  Q.resp.set("n1", Object.assign(Q.coerce("response", { choice: "Yes", sent: false, rev: 1 }), { itemId: "n1" }));
  flashes.length = 0;
  Q.goToNeed();
  assert.deepEqual(flashes.map((x) => x[0]), [soon]);
  // No card needs the operator: the button is off and a call does nothing.
  for (const id of ["s1", "l1"]) Q.resp.set(id, Object.assign(Q.coerce("response", { choice: "Yes", sent: false, rev: 1 }), { itemId: id }));
  // The button keeps the keyboard focus then: it is marked with aria-disabled, never with disabled.
  flashes.length = 0;
  qids.needbox.focus();
  Q.render(); Q.goToNeed();
  assert.deepEqual([qids.needbox.getAttribute("aria-disabled"), qids["c-need"].textContent, flashes.length], ["true", "0", 0]);
  assert.ok(!qids.needbox.disabled && !qids.needbox.hasAttribute("disabled") && document.activeElement === qids.needbox, "the focus stays on the button");
  assert.ok(!/needbox"\)\.disabled/.test(src) && src.includes('.counts button.need[aria-disabled="true"] {'));
  document.activeElement = document.body;
  Q.bringIntoView = was;
  for (const c of Q.cards.values()) c.el.remove();
  Q.items.clear(); Q.resp.clear(); Q.cards.clear();
});
ok("Keep as a note: every card has the button, also an info card; it shows the kept state from the notes", () => {
  Q.applyConfig({ tz: "UTC" });
  Q.items.clear(); Q.notes.clear();
  const src = fs.readFileSync(pageFile, "utf8");
  assert.ok(src.includes('c.keep = h("button", { class: "link small keep", type: "button", text: "Keep as a note" });'));
  assert.ok(src.includes('c.keep.addEventListener("click", function () { keepNote(c.it.id); });'));
  assert.ok(src.includes('h("div", { class: "foot" }, c.save, h("span", null, c.keep, c.about, c.clear))'), "beside the free note link");
  assert.ok(src.includes('h("span", { text: noteLine(x, about) })'), "the note list writes the line as text");
  for (const kind of ["decision", "action", "info"]) {
    const it = Q.coerce("item", { id: "k-" + kind, title: "T", kind, options: kind === "decision" ? ["Yes", "No"] : undefined });
    const c = cardObj(); Q.buildControls(c); Q.updateCard(c, it);
    assert.deepEqual([c.keep.textContent, c.keep.getAttribute("aria-pressed"), c.keep.hidden], ["Keep as a note", "false", undefined], kind);
    Q.notes.set("n0", Q.coerce("note", { id: "n0", text: Q.keepText(it), item: it.id, sent: false }));
    Q.updateCard(c, it);
    assert.deepEqual([c.keep.textContent, c.keep.getAttribute("aria-pressed")], ["Keep as a note", "false"], "a note that the operator typed with the same words is not a kept note: " + kind);
    Q.notes.set("n1", Q.coerce("note", { id: "n1", text: Q.keepText(it), item: it.id, sent: false, kept: true }));
    Q.updateCard(c, it);
    assert.deepEqual([c.keep.textContent, c.keep.getAttribute("aria-pressed")], ["Kept as a note. Undo", "true"], kind);
    Q.notes.get("n1").sent = true;
    Q.updateCard(c, it);
    assert.equal(c.keep.textContent, "Keep as a note", "after the note went out the card can be kept again");
    Q.notes.clear();
  }
  htmlWrites.length = 0;
});
ok("a card shows its id in the tag row: plain text with the full id in title, for every kind, never HTML and never a button", () => {
  Q.applyConfig({ tz: "UTC" });
  Q.items.clear();
  const src = fs.readFileSync(pageFile, "utf8");
  assert.ok(src.includes('c.cid = h("span", { class: "cid" });'), "a span: the text can be selected, it is no button");
  assert.ok(src.includes('h("div", { class: "tags" }, c.dot, c.pri, c.kind, c.due, c.state, c.cid),'), "last in the tag row");
  const css = /\n\.cid \{([^}]*)\}/.exec(src)[1];
  for (const s of ["white-space: nowrap", "overflow: hidden", "text-overflow: ellipsis", "max-width: 100%", "user-select: text", "color: var(--muted)"]) assert.ok(css.includes(s), s);
  htmlWrites.length = 0;
  const long = "tracker-" + "a".repeat(92), html = "<img src=x onerror=alert(1)>&amp;";
  for (const [id, kind] of [["backup-retention", "decision"], ["tracker-7", "action"], ["news:1", "info"], [long, "decision"], [html, "decision"]]) {
    const it = Q.coerce("item", { id, title: "T", kind, status: kind === "info" ? "closed" : "open" });
    const c = cardObj(); Q.buildControls(c); Q.updateCard(c, it);
    assert.deepEqual([c.cid.textContent, c.cid.getAttribute("title"), c.cid.hidden], [id, id, undefined], id);
    assert.equal(c.cid.childNodes.length, 1, "one text node");
  }
  assert.ok(htmlWrites.every((w) => !w.includes("onerror")), "the id reaches the page as text only");
  htmlWrites.length = 0;
});
ok("goToCard unfolds the folded group of the card, then scrolls to it", () => {
  Q.applyConfig({ tz: "UTC" });
  Q.items.clear();
  Q.items.set("d", Q.coerce("item", { id: "d", status: "closed" }));
  const el = new El("article"), fold = new El("details");
  fold.className = "grp"; fold.appendChild(el); document.body.appendChild(fold);
  Q.cards.set("d", { el });
  shown.view.length = 0;
  Q.goToCard("d");
  assert.equal(fold.open, true);
  assert.deepEqual(shown.view, [el]);
  fold.remove();
  Q.items.clear(); Q.cards.clear();
});
// The card controls with this sandbox's stub elements. Not covered here: the look (CSS, the fold fade, 44 px
// targets), the phone pickers of the select and date input, the 4 s linger timer (setTimeout is a stub), and the
// writes of saveControls (this sandbox has no database: a tap changes no response).
ok("card controls: a control the config turns off is hidden; the close switch needs a source_key", () => {
  const ON = { assign: true, snooze: true, dismiss: true, close: true, done: true, tags: true };
  const built = (it) => { const c = cardObj(); c.it = it; c.panelOpen = false; c.snzOpen = false; c.expanded = false; c.undo = null; Q.buildControls(c); Q.updateCard(c, it); return c; };
  Q.applyConfig({ tz: "UTC" }); Q.setCtlDay("2026-11-13");
  let c = built(Q.coerce("item", { id: "k1", title: "K", source: "tracker", source_key: "7" }));
  assert.deepEqual([c.assign.hidden, c.gut.hidden, c.closeSw.hidden, c.dismissSw.hidden, c.snzBtn.hidden, c.ctl.hidden, c.more.hidden], [true, true, true, true, true, true, true]);
  Q.applyConfig({ tz: "UTC", controls: ON });
  c = built(Q.coerce("item", { id: "k2", title: "K" }));
  assert.deepEqual([c.assign.hidden, c.gut.hidden, c.closeSw.hidden, c.dismissSw.hidden, c.ctl.hidden], [false, false, true, false, false]);
  c = built(Q.coerce("item", { id: "k3", title: "K", source: "tracker", source_key: "7" }));
  assert.equal(c.closeSw.hidden, false);
  assert.equal(c.closeSw.lab.textContent, "Close in tracker");
  Q.applyConfig({ tz: "UTC" });
});
ok("card controls: a new snooze folds an expanded card again", () => {
  Q.applyConfig({ tz: "UTC", controls: { snooze: true } }); Q.setCtlDay("2026-11-13");
  Q.items.clear();
  const it = Q.coerce("item", { id: "z1", title: "Z" });
  Q.items.set("z1", it);
  const c = cardObj(); c.it = it; c.undo = null; Q.buildControls(c);
  for (const tap of [() => c.snzDay.listeners.click(), () => c.snzWeek.listeners.click(),
    () => { c.snzDate.value = "2026-11-20"; Q.clockMs = () => Date.UTC(2026, 10, 13, 12); c.snzDate.listeners.change(); }]) {
    c.expanded = true;
    tap();
    assert.equal(c.expanded, false);
  }
  Q.items.clear(); Q.cards.clear();
  Q.applyConfig({ tz: "UTC" });
});
ok("card controls: a lingering Undo stands directly after the control that made the change; the banner keeps only the text", () => {
  const ON = { assign: true, snooze: true, dismiss: true, close: true, done: true, tags: true };
  Q.applyConfig({ tz: "UTC", controls: ON }); Q.setCtlDay("2026-11-13");
  const it = Q.coerce("item", { id: "u1", title: "U", source: "tracker", source_key: "7" });
  const c = cardObj(); c.it = it; c.panelOpen = true; c.snzOpen = false; c.expanded = false; c.undo = null; Q.buildControls(c);
  Q.updateCard(c, it);
  assert.equal(c.undoBtn.hidden, true, "no linger: no Undo");
  assert.deepEqual([c.undoBtn.textContent, c.undoBtn.getAttribute("class")], ["Undo", "undo"]);
  assert.ok(!c.banner.querySelectorAll("button").length, "the banner holds no button");
  const was = Q.lingerOf;
  Q.lingerOf = () => "active";
  const next = (el) => el.parentNode.childNodes[el.parentNode.childNodes.indexOf(el) + 1];
  for (const [at, anchor, row] of [["done", c.gut, c.chead], ["assign", c.assign, c.ctl], ["snooze", c.snzBtn, c.ctl], ["dismiss", c.dismissSw, c.dismissRow], ["close", c.closeSw, c.closeRow]]) {
    c.undo = { [at]: false }; c.undoAt = at;
    Q.updateCard(c, it);
    assert.equal(c.undoBtn.hidden, false, at);
    assert.equal(c.undoBtn.parentNode, row, at);
    assert.equal(next(anchor), c.undoBtn, "directly after the control: " + at);
  }
  // The edit panel closed during a Dismiss linger: the Undo stands in the banner beside the text; opened again, back.
  c.undo = { dismiss: false }; c.undoAt = "dismiss";
  c.panelOpen = false; Q.updateCard(c, it);
  assert.deepEqual([c.panel.hidden, c.undoBtn.parentNode === c.banner, c.undoBtn.hidden], [true, true, false]);
  assert.equal(next(c.bannerText), c.undoBtn, "beside the state text");
  c.panelOpen = true; Q.updateCard(c, it);
  assert.deepEqual([c.panel.hidden, c.undoBtn.parentNode === c.dismissRow, next(c.dismissSw) === c.undoBtn], [false, true, true]);
  assert.deepEqual(Q.undoAt({ done: true }), "done");
  assert.deepEqual([Q.undoAt({ assign: "other" }), Q.undoAt({ snooze: "" }), Q.undoAt({ dismiss: true }), Q.undoAt({ tags_on: [] })], ["assign", "snooze", "dismiss", ""]);
  Q.lingerOf = was;
  Q.applyConfig({ tz: "UTC" });
});
ok("card controls: keyboard focus around Undo: to the restored control, to the Undo after a snooze, to the control when the linger ends", () => {
  const ON = { assign: true, snooze: true, dismiss: true, close: true, done: true, tags: true };
  Q.applyConfig({ tz: "UTC", controls: ON }); Q.setCtlDay("2026-11-13");
  const it = Q.coerce("item", { id: "f1", title: "F" });
  const c = cardObj(); c.it = it; c.panelOpen = true; c.snzOpen = false; c.expanded = false; c.undo = null; Q.buildControls(c);
  const was = [Q.lingerOf, Q.renderGroups];
  Q.lingerOf = () => "active";
  Q.renderGroups = () => Q.updateCard(c, c.it);           // render() reaches this card
  Q.updateCard(c, it);
  const undoBy = (key, at, ctl) => {
    c.undo = { [at]: at === "assign" ? "" : false }; c.undoAt = at; Q.updateCard(c, it);
    document.activeElement = c.undoBtn; Q.keyNav = key;
    c.undoBtn.listeners.click();
    return document.activeElement === ctl;
  };
  for (const [at, ctl] of [["done", c.doneBox], ["assign", c.assign], ["snooze", c.snzBtn], ["dismiss", c.dismissSw]]) {
    assert.equal(undoBy(true, at, ctl), true, "keyboard Undo focuses the control: " + at);
    assert.equal(undoBy(false, at, ctl), false, "a pointer Undo leaves focus alone: " + at);
  }
  // Undo pressed in the state line (the edit panel hidden): focus falls back to the Edit/Hide toggle.
  c.panelOpen = false;
  assert.equal(undoBy(true, "dismiss", c.more), true, "keyboard Undo in the banner focuses Edit");
  assert.equal(c.panel.hidden, true);
  c.panelOpen = true;
  for (const key of [true, false]) {
    document.activeElement = document.body; Q.keyNav = key; c.undo = null;
    c.snzDay.listeners.click();
    assert.equal(document.activeElement === c.undoBtn, key, "after a snooze choice, by keyboard " + key);
  }
  Q.lingerOf = () => ""; Q.schedule = () => {};
  for (const had of [true, false]) {
    c.undo = { dismiss: false }; c.undoAt = "dismiss";
    document.activeElement = had ? c.undoBtn : document.body;
    Q.lingerEnd(c, "f1");
    assert.equal(document.activeElement === c.dismissSw, had, "linger end with the Undo focused: " + had);
    assert.equal(c.undo, null);
  }
  [Q.lingerOf, Q.renderGroups] = was; delete Q.schedule; Q.keyNav = false; document.activeElement = document.body;
  Q.applyConfig({ tz: "UTC" });
});
ok("card controls: a date typed by keyboard snoozes only when complete and in range; out of range it stays, marked invalid", () => {
  Q.applyConfig({ tz: "UTC", controls: { snooze: true } }); Q.setCtlDay("2026-11-13");
  const it = Q.coerce("item", { id: "t1", title: "T" });
  const c = cardObj(); c.it = it; c.undo = null; Q.buildControls(c);
  const calls = [], was = [Q.setControl, Q.clockMs];
  Q.setControl = (cc, patch) => calls.push(patch);
  Q.clockMs = () => Date.UTC(2026, 10, 13, 12);
  const type = (v) => { c.snzOpen = true; c.snzDate.value = v; c.snzDate.listeners.change(); return [c.snzDate.value, c.snzDate.validationMessage !== "", calls.length, c.snzOpen]; };
  // Typing 11/20/2026 passes the years 0002, 0020 and 0202 before 2026.
  // realDate reads a year under 100 as no date (Date.UTC maps it to 19xx): left alone; 0202 is a date out of range.
  for (const [y, bad] of [["0002", false], ["0020", false], ["0202", true]]) assert.deepEqual(type(y + "-11-20"), [y + "-11-20", bad, 0, true], y);
  assert.deepEqual(type(""), ["", false, 0, true], "an incomplete value does nothing");
  for (const d of ["2026-11-13", "2026-11-01", "2027-11-15"]) assert.deepEqual(type(d), [d, true, 0, true], "refused: " + d);
  assert.deepEqual(type("2026-11-20"), ["2026-11-20", false, 1, false], "a complete day in range snoozes once");
  assert.deepEqual(JSON.parse(JSON.stringify(calls)), [{ snooze: "2026-11-20" }]);
  [Q.setControl, Q.clockMs] = was;
  Q.applyConfig({ tz: "UTC" });
});
ok("a card shows its result line by textContent, hidden without a result", () => {
  Q.applyConfig({ tz: "UTC" }); Q.setCtlDay("2026-11-13");
  const was = Q.fmt; Q.fmt = (s) => (s ? "T(" + s + ")" : "");
  const built = (it) => { const c = cardObj(); c.it = it; c.undo = null; Q.buildControls(c); Q.updateCard(c, it); return c; };
  const text = "closed <b>it</b>";
  htmlWrites.length = 0;
  let c = built(Q.coerce("item", { id: "r1", title: "R", result: text, result_at: "2026-11-13T10:00:00+00:00" }));
  assert.deepEqual([c.result.textContent, c.result.hidden], ["Result: closed <b>it</b> · T(2026-11-13T10:00:00+00:00)", false]);
  assert.ok(!htmlWrites.some((x) => String(x).includes("closed <b>")), "no HTML write of the result");
  c = built(Q.coerce("item", { id: "r2", title: "R" }));
  assert.deepEqual([c.result.textContent, c.result.hidden], ["", true]);
  assert.equal(c.dot.hidden, true, "a first visit shows no dot");
  Q.fmt = was;
});

// ---- A third sandbox: Send, the wake comment, the agent strip and the seen marking, against a stub database and a
// stub comments object. Each box is a fresh page; with load: true it also runs the wiring and the start of the page.
// Not covered here: the real comments capability (consent prompt, the gesture window, the thread that a resolve
// leaves), the real database, a phone, the look of the strip, and the order of async replies of a real network.
function stubComments(o = {}) {
  const c = { sent: [], asked: 0,
    anchorFor: (el) => Promise.resolve({ el }),
    canSendToClaude: () => { c.asked++; return Promise.resolve(o.can || "available"); },
    sendToClaude: (t) => { c.sent.push(t); const e = o.reject && o.reject(t); return e ? Promise.reject(e) : Promise.resolve({ threadId: o.thread || "th-1" }); } };
  if (o.noSend) delete c.sendToClaude;
  return c;
}
function wakeBox(o = {}) {
  const els = {}, later = [], writes = [], deletes = [], slow = [], store = Object.assign({}, o.store || {});
  const docSnap = (p) => { const d = (o.metaDocs || {})[p]; return { exists: !!d, data: () => d }; };
  const colSnap = (c) => ({ docs: ((o.cols || {})[c] || []).map((x) => ({ id: x.id, exists: true, data: () => x.data })) });
  const db = {
    doc: (p) => ({
      set: (d) => { writes.push([p, JSON.parse(JSON.stringify(d))]); if (o.slowSet && o.slowSet(p)) return new Promise((done) => slow.push(done)); return o.failSet && o.failSet(p) ? Promise.reject({ code: "refused", message: "no" }) : Promise.resolve(); },
      update: (d) => { writes.push([p, d]); return Promise.resolve(); }, delete: () => { deletes.push(p); return Promise.resolve(); },
      get: () => Promise.resolve(docSnap(p)),
      onSnapshot: (fn, err) => { if (o.configFails && p === "meta/config") err({ code: "refused", message: "no" }); else if (!(o.configNever && p === "meta/config")) fn(docSnap(p)); return () => {}; } }),
    collection: (c) => ({ get: () => Promise.resolve(colSnap(c)), onSnapshot: (fn) => { fn(colSnap(c)); return () => {}; } }),
  };
  const comments = o.comments === undefined ? stubComments() : o.comments;
  const win = o.load ? { addEventListener() {}, claude: { use: (n) => (n === "db" ? Promise.resolve(db) : o.commentsP || Promise.resolve(comments)) } } : {};
  const W = load({ document, DOMParser, navigator: { clipboard: { writeText: () => Promise.resolve() } }, window: win,
    setTimeout: (f, ms) => { later.push({ f, ms, cleared: false }); return later.length; }, clearTimeout: (i) => { if (later[i - 1]) later[i - 1].cleared = true; },
    setInterval: () => 0, requestAnimationFrame: () => 0,
    localStorage: { getItem: (k) => (Object.hasOwn(store, k) ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } },
    cards: new Map(), cardDocs: new Map(), meta: null, launchOn: false, sending: false, dueKey: null, lastDay: "", lastWeek: 0,
    $: (id) => els[id] || (els[id] = new El("div")), fmt: (x) => (x ? "T(" + x + ")" : ""), ready: () => true, saveFilter: () => {},
    renderGuide: () => {}, renderTabs: () => {}, renderArchived: () => {}, renderBlocked: () => {}, renderSide: () => {}, renderNotes: () => {}, renderSync: () => {},
    renderGroups: () => {}, placeCards: () => {}, bringIntoView: () => {}, copyText: () => {}, lingerUntil: new Map(), LINGER_MS: 4000,
    db: o.load ? null : db, comments: o.load ? null : comments, commentsOff: !!o.commentsOff, wakeDoc: null, wakeOutcome: "", wakePress: false, wakeTimer: 0,
    agentStatus: null, seenCards: null, nowKey: null, CKEY: "decision-board-cards-seen-v1",
    timers: new Map(), inflight: new Map(), chains: new Map(), lastDoc: new Map(), totalInflight: 0, lastSaved: "", cardSeq: 0, noteItem: "", rid: () => "abcd" },
    cut("  function h(tag, attrs)", "  function fmt(s)") + cut("  function set(s)", "  // ---- cards. Every DOM id") +
    cut("  function setSave(c, t)", "  function updateCard") + cut("  function updateCard(c, it)", "  // A card that fails to render") +
    cut("  function render() {", "  // Give focus back to el") + cut("  // The agent strip:", '  // "Due today": a link per card') +
    cut('  // "Due today": a link per card', "  // Scroll an element to just below") +
    cut("  function saveCardsSeen()", "  function showMsg(t)") + cut("  function showMsg(t)", "  // ---- pure: start") +
    cut("  var raf = 0;", "  // ---- reads.") + (o.load ? "" : cut("  var KIND = { cards:", "  var COLS = [")) + (o.realReady ? cut("  function ready()", "  function render() {") + cut('  // The one write of the page to "guides"', "  function renderNotes()") + cut("  function renderSync()", "  var raf = 0;") + cut("  function applyConfigDoc(d)", "  function applyStatus(d)") : "") + (o.load ? cut("  // ---- reads.", "})();") : ""));
  return { W, els, later, writes, deletes, slow, store, comments, db };
}
const settle = async () => { for (let i = 0; i < 40; i++) await new Promise((r) => setImmediate(r)); };
const NOWS = () => new Date().toISOString().slice(0, 19) + "+00:00";
// One unsent answer on card a; the page has loaded.
function answered(x, o) {
  Object.assign(x.W.loaded, { items: true, responses: true, notes: true, config: true });
  x.W.applyConfig(Object.assign({ tz: "UTC" }, o || {}));
  x.W.items.set("a", x.W.coerce("item", { id: "a", title: "A", options: ["Yes", "No"], status: "open", rev: 1, updated: "2026-01-01T00:00:00+00:00" }));
  x.W.resp.set("a", Object.assign(x.W.coerce("response", { choice: "Yes", note: "", rev: 1, sent: false, updated: NOWS() }), { itemId: "a" }));
}
const WAKE = "Read the decision board: answers were sent.";
// The bar at the top: [on, its button hidden, its line]. While it shows, the old Wake button and the line under Send are away.
// The line of the bar starts with OWED and then names the remedy; barText gives the whole line.
const OWED = "Saved. The agent does not know yet";
const barText = (x) => { x.W.render(); return x.els.waketext.textContent; };
const bar = (x) => { const t = barText(x); return [x.els.wakebar.classList.contains("on"), x.els.waketop.hidden, t.replace(/^Not sent yet(, \d+ tries)?\. /, "").startsWith(OWED + ": ") || t.includes(OWED + ". ") ? OWED : t]; };
const BAR_ON = [true, false, OWED], BAR_OFF = [false, true, ""];
const under = (x) => { x.W.render(); return [x.els.wakestate.textContent, x.els.wake.hidden]; };
const tests = [];
// A snapshot of the notes collection that holds the note documents ds.
const noteSnap = (...ds) => ({ docs: ds.map((d) => ({ id: d.id, exists: true, data: () => d })) });
const aok = (name, fn) => tests.push([name, fn]);
aok("Keep as a note: one tap writes one note about the card and no response; a second tap removes it; nothing is written before the config", async () => {
  const x = wakeBox(), W = x.W;
  Object.assign(W.loaded, { items: true, responses: true, notes: true, config: false });
  W.applyConfig({ tz: "UTC" });
  const title = "<img src=x onerror=alert(1)> Read the report";
  W.items.set("i", W.coerce("item", { id: "i", title, kind: "info", status: "open", rev: 1 }));
  W.keepNote("i"); await settle();
  assert.deepEqual([x.writes.length, x.els.msg.textContent], [0, "The board still loads. Tap again in a moment."], "no stamp without the config tz");
  W.loaded.config = true;
  W.keepNote("nope"); await settle();
  assert.equal(x.writes.length, 0, "no card: no note");
  W.keepNote("i"); W.keepNote("i"); await settle();
  assert.equal(x.writes.length, 1, "a second tap while the write is in flight adds nothing");
  const [p, d] = x.writes[0];
  assert.match(p, /^notes\/n\d{8}T\d{6}\+0000-abcd$/);
  assert.deepEqual(Object.keys(d).sort(), ["batch", "created", "id", "item", "kept", "sent", "text"]);
  assert.deepEqual([d.id, d.text, d.item, d.sent, d.batch, d.kept], [p.slice(6), "Keep as a note: " + title, "i", false, "", true]);
  assert.deepEqual(Array.from(W.problems("note", d)), [], "the note fits the schema");
  assert.ok(!x.writes.some(([q]) => q.startsWith("responses/")) && !W.resp.has("i"), "it is not an answer");
  assert.deepEqual([x.els.msg.textContent, x.els.msg.hidden], ["", true]);
  // The snapshot brings the note in: the next tap removes that note and writes nothing new.
  W.applySnap(W.notes, noteSnap(d), "notes", false);
  assert.equal(W.stateOf(W.items.get("i")), "open");
  assert.equal(W.unsentCount(), 1, "Send takes the note");
  W.keepNote("i"); await settle();
  assert.deepEqual([x.writes.length, x.deletes], [1, [p]]);
  // A refused write says so.
  const y = wakeBox({ failSet: (q) => q.startsWith("notes/") });
  Object.assign(y.W.loaded, { items: true, responses: true, notes: true, config: true });
  y.W.applyConfig({ tz: "UTC" });
  y.W.items.set("i", y.W.coerce("item", { id: "i", title: "T" }));
  y.W.keepNote("i"); await settle();
  assert.equal(y.els.msg.textContent, "The note was not saved: refused no");
  y.W.keepNote("i"); await settle();
  assert.equal(y.writes.length, 2, "after a failed write a new tap tries again");
});
aok("Keep as a note: a tap never removes a note that the operator typed, also one that starts with the words of a kept note", async () => {
  const x = wakeBox(), W = x.W;
  Object.assign(W.loaded, { items: true, responses: true, notes: true, config: true });
  W.applyConfig({ tz: "UTC" });
  W.items.set("i", W.coerce("item", { id: "i", title: "T" }));
  // The operator types the note about the card: the real addNote writes it.
  W.$("newnote").value = "Keep as a note: T"; W.noteItem = "i";
  W.addNote(); await settle();
  assert.equal(x.writes.length, 1);
  const [tp, typed] = x.writes[0];
  assert.deepEqual([typed.text, typed.item, typed.kept === true], ["Keep as a note: T", "i", false]);
  // A kept note of an older page has the same shape as the typed one: no kept field. The page treats both as typed.
  const old = { id: "n20260101T000000+0000-old1", text: "Keep as a note: T", item: "i", created: "2026-01-01T00:00:00+00:00", sent: false, batch: "" };
  W.applySnap(W.notes, noteSnap(typed, old), "notes", false);
  W.rid = () => "wxyz";
  W.keepNote("i"); await settle();
  assert.deepEqual([x.deletes, x.writes.length], [[], 2], "the tap removes nothing and adds the kept note");
  const [kp, kept] = x.writes[1];
  assert.equal(kept.kept, true);
  W.applySnap(W.notes, noteSnap(typed, old, kept), "notes", false);
  W.keepNote("i"); await settle();
  assert.deepEqual([x.deletes, x.writes.length], [[kp], 2], "the second tap removes the kept note and only that one");
  assert.ok(tp !== kp);
  // Send copies the text and the card of a note into the batch, and nothing else: the batch keeps its shape.
  assert.deepEqual(JSON.parse(JSON.stringify(W.batchDoc("b1", "2026-01-01T00:00:00+00:00", { n: [W.notes.get(kept.id)] }).notes)), { [kept.id]: { text: "Keep as a note: T", item: "i" } });
});
aok("Keep as a note: a tap between the end of a slow write and its snapshot adds no second note", async () => {
  const x = wakeBox({ slowSet: (q) => q.startsWith("notes/") }), W = x.W;
  Object.assign(W.loaded, { items: true, responses: true, notes: true, config: true });
  W.applyConfig({ tz: "UTC" });
  W.items.set("i", W.coerce("item", { id: "i", title: "T" }));
  W.items.set("j", W.coerce("item", { id: "j", title: "U" }));
  W.keepNote("i"); W.keepNote("i"); await settle();
  assert.equal(x.writes.length, 1, "the write is in flight");
  x.slow.shift()(); await settle();
  // The write is done and the notes do not hold the note yet.
  W.keepNote("i"); await settle();
  assert.deepEqual([x.writes.length, x.deletes.length], [1, 0], "no second note, and no delete of a note the page does not hold");
  W.keepNote("j"); await settle();
  assert.equal(x.writes.length, 2, "another card is free");
  // A snapshot without the note, such as a late read, keeps the mark.
  W.applySnap(W.notes, { docs: [] }, "notes", true);
  W.keepNote("i"); await settle();
  assert.equal(x.writes.length, 2);
  // The snapshot with the note frees the card: the next tap is the undo.
  const [p, d] = x.writes[0];
  W.applySnap(W.notes, noteSnap(d), "notes", false);
  W.keepNote("i"); await settle();
  assert.deepEqual([x.writes.length, x.deletes], [2, [p]]);
  // The snapshot can come before the write ends: the mark goes with it.
  W.applySnap(W.notes, noteSnap(x.writes[1][1]), "notes", false);
  W.keepNote("j"); await settle();
  assert.deepEqual([x.writes.length, x.deletes.length], [2, 2], "the tap is the undo, with the write still open");
});
aok("Keep as a note: a note that is removed before the page saw it frees the button with the next live snapshot after the write", async () => {
  const x = wakeBox({ slowSet: (q) => q.startsWith("notes/") }), W = x.W;
  Object.assign(W.loaded, { items: true, responses: true, notes: true, config: true });
  W.applyConfig({ tz: "UTC" });
  W.items.set("i", W.coerce("item", { id: "i", title: "T" }));
  W.keepNote("i"); await settle();
  // A live snapshot without the note while the write is open: the mark stays.
  W.applySnap(W.notes, noteSnap(), "notes", false);
  W.keepNote("i"); await settle();
  assert.equal(x.writes.length, 1, "the write is still in flight");
  x.slow.shift()(); await settle();
  W.keepNote("i"); await settle();
  assert.equal(x.writes.length, 1, "the write is done and no snapshot came since");
  // Another device removed the note, or sent it, before this page saw it: the live snapshot does not hold it.
  W.applySnap(W.notes, noteSnap(), "notes", false);
  assert.equal(x.later.filter((l) => !l.cleared).length, 0, "no timer runs for this");
  W.rid = () => "wxyz";
  W.keepNote("i"); await settle();
  assert.deepEqual([x.writes.length, x.deletes.length], [2, 0], "the button works again: the tap adds a note");
  assert.equal(x.writes[1][1].kept, true);
});
aok("wake: Send posts exactly WAKE_TEXT on a new thread, saves the thread to meta/wake, and the next wake reuses it", async () => {
  const x = wakeBox();
  answered(x);
  x.W.send(); await settle();
  assert.ok(x.writes.some(([p]) => p.startsWith("batches/")), "the batch went out");
  assert.equal(x.comments.sent.length, 1);
  assert.deepEqual(Object.keys(x.comments.sent[0]).sort(), ["anchor", "text"]);
  assert.equal(x.comments.sent[0].text, WAKE);
  assert.equal(x.comments.sent[0].anchor.el, x.els.send, "the anchor of the Send button");
  const mw = x.writes.filter(([p]) => p === "meta/wake");
  assert.deepEqual(mw.map(([, d]) => d.thread), ["th-1"]);
  assert.equal(x.W.wakeOutcome, "sent");
  x.W.wakeDoc = x.W.coerce("wake", mw[0][1]);
  assert.equal(await x.W.wakeAgent(x.W.wakeAnchor()), "sent");
  assert.deepEqual(JSON.parse(JSON.stringify(x.comments.sent[1])), { threadId: "th-1", text: WAKE });
  const mw2 = x.writes.filter(([p]) => p === "meta/wake");
  assert.equal(mw2.length, 2, "every wake records its time");
  assert.deepEqual([mw2[1][1].thread, mw2[1][1].mode, mw2[1][1].updated, typeof mw2[1][1].last], ["th-1", "comment", mw[0][1].updated, "string"], "the same thread keeps its creation time; mode and last are recorded");
  assert.equal(mw[0][1].mode, "comment");
  const y = wakeBox({ comments: stubComments({ thread: "th-2", reject: (t) => (t.threadId ? { code: "not_found" } : null) }) });
  answered(y);
  y.W.wakeDoc = y.W.coerce("wake", { thread: "gone", updated: "" });
  assert.equal(await y.W.wakeAgent(y.W.wakeAnchor()), "sent");
  assert.deepEqual(y.comments.sent.map((t) => t.threadId || "anchor"), ["gone", "anchor"]);
  assert.deepEqual(y.writes.filter(([p]) => p === "meta/wake").map(([, d]) => d.thread), ["th-2"]);
});
aok("wake: a failed meta/wake write says the thread was not saved on a new thread, and the wake time was not saved on a saved one", async () => {
  const x = wakeBox({ failSet: (p) => p === "meta/wake" });
  answered(x);
  assert.equal(await x.W.wakeAgent(x.W.wakeAnchor()), "sent_unsaved");
  x.W.wakeDoc = x.W.coerce("wake", { thread: "th-1", updated: "2026-01-01T00:00:00+00:00" });
  assert.equal(await x.W.wakeAgent(x.W.wakeAnchor()), "sent_time_unsaved");
  x.W.setWakeOutcome("sent_time_unsaved"); x.W.render();
  assert.equal(x.els.wakestate.textContent, "Sent, and the agent was woken. The wake time was not saved.");
});
aok("wake: a Send that fails at the mark stage still wakes; one that fails at the batch or sends nothing does not", async () => {
  let x = wakeBox({ failSet: (p) => p.startsWith("responses/") });
  answered(x);
  x.W.send(); await settle();
  assert.equal(x.comments.sent.length, 1);
  assert.equal(x.W.wakeOutcome, "mark_sent");
  x.W.render();
  assert.equal(x.els.wakestate.textContent, "Sent, but some answers were not marked sent. The agent was woken.");
  x = wakeBox({ failSet: (p) => p.startsWith("batches/") });
  answered(x);
  x.W.send(); await settle();
  assert.deepEqual([x.comments.sent.length, x.W.wakeOutcome], [0, ""]);
  x = wakeBox();
  answered(x);
  x.W.resp.clear();
  x.W.send(); await settle();
  assert.deepEqual([x.comments.sent.length, x.comments.asked, x.W.wakeOutcome], [0, 0, ""], "nothing to send wakes nobody");
});
aok("wake: each outcome shows its notice and the Wake button only where a tap can help; a plain notice clears after 30 s", async () => {
  // The last column: the bar at the top shows, so it carries the one Wake button and the one message.
  const cases = [
    [{ can: "no_session" }, { wake: { mode: "both" } }, "Sent. No agent session takes comments here; the poll every 15 min picks it up.", true, false, true],
    [{ reject: () => ({ code: "claude_unavailable" }) }, {}, "Sent. The wake comment did not go out. Click outside the board, wait a few seconds, then tap Wake the agent.", false, false, true],
    [{ reject: () => ({ code: "consent_required" }) }, {}, "Sent. Allow comments from this page, then tap Wake the agent.", false, false, true],
    [{ reject: () => ({ code: "rate_limited" }) }, {}, "Sent. Too many wakes just now; tap Wake the agent in a minute.", false, false, true],
    [{ reject: () => ({ code: "forbidden" }) }, { wake: { mode: "both" } }, "Sent. No agent session takes comments here; the poll every 15 min picks it up.", true, false, true],
    [{ noSend: true }, { wake: { mode: "both" } }, "Sent. No agent session takes comments here; the poll every 15 min picks it up.", true],
    [{ can: "writers_only" }, { wake: { mode: "comment" } }, "Sent. No agent session takes comments here; tell the agent to read the board.", true, false, true],
    [{}, { wake: { mode: "poll" } }, "Sent. The watcher picks it up within 5 min.", true],
    [{}, { wake: { mode: "off" } }, "Sent. Tell the agent to read the board.", true],
    [null, { wake: { mode: "both" } }, "Sent. This page cannot post comments: ask the agent to republish it. The poll every 15 min picks it up.", true, true],
    [null, {}, "Sent. The wake is not ready yet: tap Wake in a moment.", false, false, true],
    [{}, {}, "Sent, and the agent was woken by a comment.", true],
  ];
  for (const [co, conf, text, hidden, off, owed] of cases) {
    const x = wakeBox({ comments: co ? stubComments(co) : null, commentsOff: off });
    answered(x, conf);
    x.W.send(); await settle();
    assert.equal(x.W.wakeNotice(x.W.cfg.wake, x.W.wakeOutcome, x.W.wakePress), text, "the notice of the outcome: " + JSON.stringify([co, conf]));
    assert.deepEqual([bar(x), under(x)], owed ? [BAR_ON, ["", true]] : [BAR_OFF, [text, hidden]], JSON.stringify([co, conf]));
    const t = x.later.filter((l) => l.ms === 30000);
    assert.equal(t.length, hidden ? 1 : 0, "a timer only for a plain notice: " + text);
    if (conf.wake && conf.wake.mode !== "comment" && conf.wake.mode !== "both" && co) assert.equal(co && x.comments.sent.length, 0, "no comment in mode " + conf.wake.mode);
    if (hidden) { t[0].f(); x.W.render(); assert.deepEqual([x.W.wakeOutcome, x.els.wakestate.textContent], ["", ""], "cleared after 30 s"); }
  }
  const x = wakeBox();
  answered(x);
  x.W.setWakeOutcome("sent"); x.W.setWakeOutcome("gesture");
  assert.equal(x.later.filter((l) => l.ms === 30000)[0].cleared, true, "a new outcome clears the old timer");
});
aok("wake: a refused press on Wake says no Sent, names the remedy and keeps the button; a later Send says Sent again", async () => {
  const tap = (x) => x.W.wakeAgent(x.W.wakeAnchor()).then((o) => x.W.setWakeOutcome(o, true));   // what the #wake click does
  const lines = {
    claude_unavailable: ["Sent. The wake comment did not go out. Click outside the board, wait a few seconds, then tap Wake the agent.",
      "The wake comment did not go out. Click outside the board, wait a few seconds, then tap Wake the agent again."],
    consent_required: ["Sent. Allow comments from this page, then tap Wake the agent.", "Allow comments from this page, then tap Wake the agent."],
    rate_limited: ["Sent. Too many wakes just now; tap Wake the agent in a minute.", "Too many wakes just now; tap Wake the agent in a minute."],
  };
  for (const code of Object.keys(lines)) {
    // No batch waits: the bar is away, so the old button and the line under Send carry the press.
    const x = wakeBox({ comments: stubComments({ reject: () => ({ code }) }) });
    answered(x);
    x.W.resp.clear();
    await tap(x); await settle();
    assert.deepEqual([bar(x), under(x)], [BAR_OFF, [lines[code][1], false]], code + " after Wake");
    assert.equal(x.later.filter((l) => l.ms === 30000).length, 0, "the notice stays until the next press: " + code);
    assert.ok(!/\d/.test(lines[code][1]), "no number of seconds");
    x.W.sentOutcome(x.W.wakeOutcome);
    assert.deepEqual(under(x), [lines[code][0], false], code + ": a Send after a Wake press says Sent again");
    // A batch waits: the bar carries the button, after the Send and after a refused press.
    const y = wakeBox({ comments: stubComments({ reject: () => ({ code }) }) });
    answered(y);
    y.W.send(); await settle();
    assert.deepEqual([bar(y), under(y), y.W.wakeNotice(y.W.cfg.wake, y.W.wakeOutcome, y.W.wakePress)], [BAR_ON, ["", true], lines[code][0]], code + " after Send");
    await tap(y); await settle();
    assert.deepEqual([bar(y), under(y), y.W.wakeNotice(y.W.cfg.wake, y.W.wakeOutcome, y.W.wakePress)], [BAR_ON, ["", true], lines[code][1]], code + " after Wake");
  }
});
aok("wake: a tap before the comments capability resolved says Not ready yet and keeps the Wake button; once it resolved absent the old texts apply", async () => {
  const tap = (x) => x.W.wakeAgent(x.W.wakeAnchor()).then((o) => x.W.setWakeOutcome(o, true));   // what the #wake click does
  for (const mode of ["both", "comment"]) {
    const x = wakeBox({ comments: null, commentsOff: false });
    answered(x, { wake: { mode } });
    await tap(x); await settle();
    x.W.render();
    assert.deepEqual([x.W.wakeOutcome, x.els.wakestate.textContent, x.els.wake.hidden], ["not_ready", "Not ready yet. Try again in a moment.", false], mode);
    assert.equal(x.later.filter((l) => l.ms === 30000).length, 0, "the notice stays until the next press");
    x.W.commentsOff = true;                          // the capability resolved: absent
    await tap(x); await settle();
    x.W.render();
    assert.equal(x.W.wakeOutcome, "no_capability");
    assert.equal(x.els.wakestate.textContent, mode === "both"
      ? "Sent. This page cannot post comments: ask the agent to republish it. The poll every 15 min picks it up."
      : "Sent. This page cannot post comments: ask the agent to republish it, and to read the board.");
    assert.equal(x.els.wake.hidden, true);
  }
});
aok("wake: a Send before the comments capability resolved says it was sent; 30 s after the start it counts as absent until it resolves; a late capability is adopted", async () => {
  const card = { id: "a", title: "A", options: ["Yes", "No"], status: "open", rev: 1, updated: "2026-01-01T00:00:00+00:00" };
  let resolve;
  const commentsP = new Promise((r) => { resolve = r; });
  const x = wakeBox({ load: true, commentsP, metaDocs: { "meta/config": { tz: "UTC" } },
    cols: { cards: [{ id: "main", data: { cards: [card] } }], responses: [{ id: "a", data: { choice: "Yes", note: "", rev: 1, sent: false, updated: NOWS() } }] } });
  await settle();
  const bound = x.later.filter((l) => l.ms === 30000 && !l.cleared);
  assert.equal(bound.length, 1, "one 30 s bound set at the start");
  x.W.send(); await settle();
  x.W.render();
  assert.ok(x.writes.some(([p]) => p.startsWith("batches/")), "the batch went out");
  assert.deepEqual([x.W.wakeOutcome, x.els.wakestate.textContent, x.els.wake.hidden, bar(x)], ["not_ready_sent", "", true, BAR_ON], "the bar carries the Wake button");
  bound[0].f();                                         // 30 s after the start, still unresolved
  x.W.render();
  assert.deepEqual(bar(x), BAR_OFF);
  assert.deepEqual([x.W.commentsOff, x.W.wakeOutcome, x.els.wakestate.textContent, x.els.wake.hidden],
    [true, "no_capability", "Sent. This page cannot post comments: ask the agent to republish it, and to read the board.", true]);
  const late = stubComments();
  resolve(late); await settle();                       // resolves at 31 s: adopted
  assert.equal(x.W.comments, late, "a late capability is adopted");
  assert.equal(late.sent.length, 0, "adopting it wakes nobody");
  x.W.resp.set("a", Object.assign(x.W.coerce("response", { choice: "No", note: "", rev: 1, sent: false, updated: NOWS() }), { itemId: "a" }));
  x.W.send(); await settle();
  x.W.render();
  assert.equal(late.sent.length, 1, "the next Send wakes once");
  assert.deepEqual([x.W.wakeOutcome, x.els.wakestate.textContent, x.els.wake.hidden], ["sent", "Sent, and the agent was woken by a comment.", true]);
  // A capability that resolves to null stays absent.
  const y = wakeBox({ load: true, commentsP: Promise.resolve(null), metaDocs: { "meta/config": { tz: "UTC" } } });
  await settle();
  assert.deepEqual([y.W.comments, y.W.commentsOff], [null, true]);
  assert.equal(await y.W.wakeAgent(y.W.wakeAnchor()), "no_capability");
});
// ---- The bar at the top for "answers saved, agent not woken": the Wake button and one line.
const batchSnap = (x, status) => ({ docs: x.writes.filter(([p]) => p.startsWith("batches/")).map(([p, d]) => ({ id: p.slice(8), exists: true, data: () => Object.assign({}, d, { status }) })) });
aok("wake bar: a Send whose wake comment did not go out shows the bar; it stays over renders, timers and a refused press; a Wake press that goes out clears it", async () => {
  const refusals = [{ reject: () => ({ code: "claude_unavailable" }) }, { reject: () => ({ code: "consent_required" }) }, { reject: () => ({ code: "rate_limited" }) },
    { reject: () => ({ code: "forbidden" }) }, { reject: () => ({ code: "other" }) }, { can: "no_session" }, { can: "writers_only" }];
  for (const r of refusals) {
    const co = Object.assign({}, r), name = JSON.stringify(r.can || r.reject().code);
    const x = wakeBox({ comments: stubComments(co) });
    const tap = () => x.W.wakeAgent(x.W.wakeAnchor()).then((o) => x.W.setWakeOutcome(o, true));   // what a Wake click does
    answered(x);
    assert.deepEqual(bar(x), BAR_OFF, "before a Send: " + name);
    x.W.send(); await settle();
    assert.ok(x.writes.some(([p]) => p.startsWith("batches/")), "the batch went out");
    assert.deepEqual([bar(x), under(x)], [BAR_ON, ["", true]], "after the Send, one button and one message: " + name);
    for (const l of x.later.slice()) if (!l.cleared) l.f();        // every timer fires, also the 30 s end of a plain notice
    await settle();
    assert.deepEqual(bar(x), BAR_ON, "after the timers: " + name);
    await tap(); await settle();
    assert.deepEqual([bar(x), under(x)], [BAR_ON, ["", true]], "after a refused press: " + name);
    delete co.reject; delete co.can;                                // the platform takes the comment now
    await tap(); await settle();
    assert.deepEqual(bar(x), BAR_OFF, "after a press that went out: " + name);
    assert.deepEqual(under(x), ["Sent, and the agent was woken by a comment.", true], "the old line is back: " + name);
    assert.deepEqual(bar(x), BAR_OFF, "it stays away: " + name);
  }
});
aok("wake bar: not shown when the comment went out, when nothing was sent, when the batch failed, in a mode without comments, or when the page cannot post comments", async () => {
  const quiet = [[{}, {}, {}], [{}, {}, { failSet: (p) => p.startsWith("batches/") }], [{ reject: () => ({ code: "claude_unavailable" }) }, { wake: { mode: "poll" } }, {}],
    [{ reject: () => ({ code: "claude_unavailable" }) }, { wake: { mode: "off" } }, {}], [{ noSend: true }, {}, {}], [null, {}, { commentsOff: true }]];
  for (const [co, conf, box] of quiet) {
    const x = wakeBox(Object.assign({ comments: co ? stubComments(co) : null }, box));
    answered(x, conf);
    x.W.send(); await settle();
    assert.deepEqual(bar(x), BAR_OFF, JSON.stringify([co, conf, Object.keys(box)]));
  }
  const n = wakeBox({ comments: stubComments({ reject: () => ({ code: "claude_unavailable" }) }) });
  answered(n);
  n.W.resp.clear();
  n.W.send(); await settle();
  assert.deepEqual(bar(n), BAR_OFF, "nothing to send");
  await n.W.wakeAgent(n.W.wakeAnchor()).then((o) => n.W.setWakeOutcome(o, true)); await settle();
  assert.deepEqual([bar(n), n.els.wake.hidden], [BAR_OFF, false], "a refused Wake press with no batch waiting shows no bar");
  // A Send before the comments capability resolved: the bar shows, and goes when the capability resolves absent.
  const y = wakeBox({ comments: null, commentsOff: false });
  answered(y);
  y.W.send(); await settle();
  assert.deepEqual([y.W.wakeOutcome, bar(y)], ["not_ready_sent", BAR_ON]);
  y.W.commentsLate();
  assert.deepEqual(bar(y), BAR_OFF, "a page that cannot post comments offers no Wake");
  // A Send that fails at the mark stage and whose wake is refused: the batch is there, so the bar shows.
  const m = wakeBox({ failSet: (p) => p.startsWith("responses/"), comments: stubComments({ reject: () => ({ code: "claude_unavailable" }) }) });
  answered(m);
  m.W.send(); await settle();
  assert.deepEqual(bar(m), BAR_ON);
});
aok("wake bar: it goes when the agent handles the waiting batch, or when the batch leaves the database", async () => {
  const mk = async () => { const x = wakeBox({ comments: stubComments({ reject: () => ({ code: "claude_unavailable" }) }) }); answered(x); x.W.send(); await settle(); return x; };
  const x = await mk();
  x.W.applySnap(x.W.batches, { docs: [] }, "batches", false);
  assert.deepEqual(bar(x), BAR_ON, "a snapshot from before the batch changes nothing");
  x.W.applySnap(x.W.batches, batchSnap(x, "sent"), "batches", false);
  assert.deepEqual(bar(x), BAR_ON, "the batch is in the database, not handled");
  x.W.applySnap(x.W.batches, batchSnap(x, "handled"), "batches", false);
  assert.deepEqual(bar(x), BAR_OFF, "handled");
  x.W.applySnap(x.W.batches, batchSnap(x, "sent"), "batches", false);
  assert.deepEqual(bar(x), BAR_OFF, "a late copy does not bring it back in this box, where meta/wake was never read");
  const y = await mk();
  y.W.applySnap(y.W.batches, batchSnap(y, "sent"), "batches", false);
  assert.deepEqual(bar(y), BAR_ON);
  // A late answer of a get that is older than the batch: the bar stays, and the page still holds the batch.
  y.W.applySnap(y.W.batches, { docs: [] }, "batches", true);
  assert.deepEqual([bar(y), y.W.batches.size], [BAR_ON, 1], "a late get without the batch removes nothing");
  y.W.applySnap(y.W.batches, { docs: [] }, "batches", false);
  assert.deepEqual(bar(y), BAR_OFF, "the batch was seen in a live snapshot and is gone in a later one");
  // A get showed the batch, and a live snapshot from before the batch follows: the batch was never seen live.
  const g = await mk();
  g.W.applySnap(g.W.batches, batchSnap(g, "sent"), "batches", true);
  g.W.applySnap(g.W.batches, { docs: [] }, "batches", false);
  assert.deepEqual(bar(g), BAR_ON, "only a live snapshot marks a batch as seen");
  // A get that shows the batch as handled ends the bar: handled does not go back.
  g.W.applySnap(g.W.batches, batchSnap(g, "handled"), "batches", true);
  assert.deepEqual(bar(g), BAR_OFF);
  // Two Sends: the bar stays while one of the two waits.
  const z = await mk();
  z.W.resp.set("a", Object.assign(z.W.coerce("response", { choice: "No", note: "", rev: 1, sent: false, updated: NOWS() }), { itemId: "a" }));
  z.W.rid = () => "efgh";
  z.W.send(); await settle();
  const two = batchSnap(z, "sent");
  assert.equal(two.docs.length, 2);
  z.W.applySnap(z.W.batches, { docs: [{ id: two.docs[0].id, exists: true, data: () => Object.assign(two.docs[0].data(), { status: "handled" }) }, two.docs[1]] }, "batches", false);
  assert.deepEqual(bar(z), BAR_ON);
  z.W.applySnap(z.W.batches, batchSnap(z, "handled"), "batches", false);
  assert.deepEqual(bar(z), BAR_OFF);
});
// The wake of another device ends the bar only when this page sees meta/wake.last change after it wrote the batch.
const REFUSE = () => ({ reject: () => ({ code: "claude_unavailable" }) });
const wakeSnap = (last) => ({ exists: true, data: () => ({ thread: "th-9", updated: "2026-01-01T00:00:00+00:00", mode: "comment", last }) });
const clocked = (o) => { const x = wakeBox(Object.assign({ comments: stubComments(REFUSE()) }, o || {})); x.now = Date.UTC(2026, 1, 1, 12, 0, 0); x.W.clockMs = () => x.now; return x; };
const again = async (x) => { x.now += 60000;
  x.W.resp.set("a", Object.assign(x.W.coerce("response", { choice: "No", note: "", rev: 1, sent: false, updated: x.W.nowStamp() }), { itemId: "a" }));
  x.W.rid = () => "efgh"; x.W.send(); await settle(); };
aok("wake bar: it goes when the page sees the wake of another device after its Send, and comes back for a later Send", async () => {
  const mk = async () => { const x = clocked(); answered(x); x.W.send(); await settle(); return x; };
  // The batches collection has not shown the batch yet: the page wrote it, so it knows it.
  const x = await mk();
  assert.equal(x.writes.filter(([p]) => p.startsWith("batches/"))[0][1].created, "2026-02-01T12:00:00.000+00:00");
  assert.deepEqual(bar(x), BAR_ON);
  x.W.applyWake(wakeSnap("2026-02-01T11:59:59+00:00"));
  assert.deepEqual(bar(x), BAR_ON, "the first live snapshot is the state at the load, not a wake");
  x.W.applyWake({ exists: false, data: () => undefined });
  assert.deepEqual(bar(x), BAR_ON, "no meta/wake is no wake");
  x.W.applyWake(wakeSnap("soon"));
  assert.deepEqual(bar(x), BAR_ON, "an unreadable wake time is no wake");
  x.W.applyWake(wakeSnap("2026-02-01T12:00:05+00:00"));
  assert.deepEqual([bar(x), under(x)], [BAR_OFF, ["", true]], "the wake of another device: no bar, and no notice or Wake button under Send");
  assert.equal(x.comments.sent.length, 1, "the page itself sends nothing more");
  x.W.applySnap(x.W.batches, batchSnap(x, "sent"), "batches", false);
  assert.deepEqual(bar(x), BAR_OFF, "it stays away when the batch shows, not handled yet");
  assert.equal(x.W.wakeRetry({ isTrusted: true, target: { closest: () => null } }), false, "and no click retries the comment");
  // A later Send of this page whose comment is refused: the bar is back, also under a wake time that is ahead of it.
  x.W.applyWake(wakeSnap("2026-02-01T12:30:00+00:00"));
  await again(x);
  assert.deepEqual(bar(x), BAR_ON, "the wake was seen before the new batch");
  x.W.applySnap(x.W.batches, batchSnap(x, "sent"), "batches", false);
  assert.deepEqual(bar(x), BAR_ON);
  // The clock of the other device runs behind: its wake has a time before the batch. The page saw it happen, so the bar goes and stays away.
  const y = await mk();
  y.W.applyWake(wakeSnap("2026-02-01T11:00:00+00:00"));
  y.W.applySnap(y.W.batches, batchSnap(y, "sent"), "batches", false);
  assert.deepEqual(bar(y), BAR_ON);
  y.W.applyWake(wakeSnap("2026-02-01T11:30:00+00:00"));
  assert.deepEqual(bar(y), BAR_OFF, "a change that the page sees, whatever its time");
  y.W.applySnap(y.W.batches, batchSnap(y, "sent"), "batches", false);
  assert.deepEqual(bar(y), BAR_OFF, "the rule of the stamps does not bring it back");
  // In flight, the answer does not change: the bar stays for the press that is on the way.
  const z = await mk();
  z.W.applyWake(wakeSnap("2026-02-01T11:00:00+00:00"));
  assert.deepEqual(bar(z), BAR_ON);
  let open; z.comments.sendToClaude = () => new Promise((done) => { open = done; });
  const press = z.W.wakeAgent(z.W.wakeAnchor()).then((o) => z.W.setWakeOutcome(o, true));
  await settle();
  z.W.applyWake(wakeSnap("2026-02-01T12:00:05+00:00"));
  assert.deepEqual(bar(z), BAR_ON, "while the press is in flight");
  open({ threadId: "th-1" }); await press; await settle();
  assert.deepEqual(bar(z), BAR_OFF);
});
aok("wake bar: a meta/wake.last that the page held before its batch does not end the bar, however new its time is", async () => {
  // The clock of the other device runs ten minutes ahead, or its wake went out just before this Send.
  const x = clocked();
  x.W.applyWake(wakeSnap("2026-02-01T11:00:00+00:00"));
  x.W.applyWake(wakeSnap("2026-02-01T12:10:00+00:00"));
  answered(x); x.W.send(); await settle();
  assert.deepEqual(bar(x), BAR_ON, "the wake is newer by its time, and it came before the batch");
  x.W.applySnap(x.W.batches, batchSnap(x, "sent"), "batches", false);
  assert.deepEqual(bar(x), BAR_ON, "the batch shows: still no wake for it");
  x.W.applyWake(wakeSnap("2026-02-01T12:10:00+00:00"));
  assert.deepEqual(bar(x), BAR_ON, "the same wake once more is no change");
  x.W.applyWake(wakeSnap("2026-02-01T12:10:00.000+00:00"));
  x.W.applyWake(wakeSnap("2026-02-01T13:10:00+01:00"));
  assert.deepEqual(bar(x), BAR_ON, "the same instant in another text is no change");
  x.W.applyWake(wakeSnap("2026-02-01T12:20:00+00:00"), true);
  assert.deepEqual(bar(x), BAR_ON, "the answer of a get is not a live snapshot: it ends nothing");
  x.W.applyWake(wakeSnap("2026-02-01T12:10:00+00:00"));
  assert.deepEqual(bar(x), BAR_ON, "and a live snapshot is not compared with it");
  x.W.applyWake(wakeSnap("2026-02-01T12:10:30+00:00"));
  assert.deepEqual(bar(x), BAR_OFF, "a new wake that the page sees ends it");
  // The only snapshot of meta/wake comes after the batch and is the first one of the visit: the state at the load.
  const f = clocked();
  answered(f); f.W.send(); await settle();
  f.W.applySnap(f.W.batches, batchSnap(f, "sent"), "batches", false);
  f.W.applyWake(wakeSnap("2026-02-01T12:10:00+00:00"));
  assert.deepEqual(bar(f), BAR_ON, "a first snapshot is not a change");
  // A wake that the page sees while the write of its batch is on the way came before the page knew the batch.
  const s = clocked({ slowSet: (p) => p.startsWith("batches/") });
  s.W.applyWake(wakeSnap("2026-02-01T11:00:00+00:00"));
  answered(s); s.W.send(); await settle();
  assert.equal(s.slow.length, 1, "the write of the batch is open");
  s.W.applyWake(wakeSnap("2026-02-01T12:10:00+00:00"));
  s.slow.shift()(); await settle();
  assert.deepEqual([s.comments.sent.length, bar(s)], [1, BAR_ON]);
  // The wake time that this page wrote comes back in a live snapshot after a later Send: it is not a wake of another device.
  const co = {}, o = clocked({ comments: stubComments(co) });
  o.W.applyWake(wakeSnap("2026-02-01T11:00:00+00:00"));
  answered(o); o.W.send(); await settle();
  const own = o.writes.filter(([p]) => p === "meta/wake")[0][1].last;
  assert.deepEqual(bar(o), BAR_OFF, "the comment of this page went out");
  o.W.applySnap(o.W.batches, batchSnap(o, "sent"), "batches", false);
  assert.deepEqual(bar(o), BAR_OFF, "its batch does not wait, with the same instant on both");
  co.reject = REFUSE().reject;
  await again(o);
  assert.deepEqual(bar(o), BAR_ON);
  o.W.applyWake(wakeSnap(own));
  assert.deepEqual(bar(o), BAR_ON, "the own wake of before covers no later batch");
  o.W.applyWake(wakeSnap("2026-02-01T12:05:00+00:00"));
  assert.deepEqual(bar(o), BAR_OFF);
});
aok("wake bar: its one line names the remedy of the outcome, and a refused press changes the line each time", async () => {
  const tapOf = (x) => () => x.W.wakeAgent(x.W.wakeAnchor()).then((o) => x.W.setWakeOutcome(o, true));
  const REM = { claude_unavailable: ": click outside the board, wait a few seconds, then tap Wake the agent.", consent_required: ": allow comments from this page, then tap Wake the agent.",
    rate_limited: ": too many wakes just now. Tap Wake the agent in a minute.", forbidden: ". No agent session takes comments here: tell the agent to read the board.",
    other: ". No agent session takes comments here: tell the agent to read the board." };
  for (const code of Object.keys(REM)) {
    const co = { reject: () => ({ code }) }, x = wakeBox({ comments: stubComments(co) }), tap = tapOf(x), seen = new Set();
    answered(x);
    x.W.send(); await settle();
    assert.equal(barText(x), OWED + REM[code], code + " after the Send");
    seen.add(barText(x));
    for (const l of x.later.slice()) if (!l.cleared) l.f();        // the 30 s end of a plain notice does not take the remedy away
    assert.equal(barText(x), OWED + REM[code], code + " after 30 s");
    await tap(); await settle();
    assert.equal(barText(x), "Not sent yet. " + OWED + REM[code], code + " after a refused press");
    await tap(); await settle();
    assert.equal(barText(x), "Not sent yet, 2 tries. " + OWED + REM[code], code + " after a second refused press");
    await tap(); await settle();
    assert.equal(barText(x), "Not sent yet, 3 tries. " + OWED + REM[code]);
    // Another refusal: the remedy follows the new outcome.
    co.reject = () => ({ code: code === "rate_limited" ? "consent_required" : "rate_limited" });
    await tap(); await settle();
    assert.equal(barText(x), "Not sent yet, 4 tries. " + OWED + REM[code === "rate_limited" ? "consent_required" : "rate_limited"]);
    // A new Send whose wake is refused starts the count again.
    x.W.resp.set("a", Object.assign(x.W.coerce("response", { choice: "No", note: "", rev: 1, sent: false, updated: NOWS() }), { itemId: "a" }));
    x.W.rid = () => "efgh"; co.reject = () => ({ code });
    x.W.send(); await settle();
    assert.equal(barText(x), OWED + REM[code], code + " after a second Send");
    delete co.reject;
    await tap(); await settle();
    assert.deepEqual([barText(x), under(x)], ["", ["Sent, and the agent was woken by a comment.", true]]);
  }
  const s = wakeBox({ comments: stubComments({ can: "no_session" }) });
  answered(s, { wake: { mode: "both" } });
  s.W.send(); await settle();
  assert.equal(barText(s), OWED + ". No agent session takes comments here: the poll every 15 min picks it up.");
  const n = wakeBox({ comments: null, commentsOff: false });
  answered(n);
  n.W.send(); await settle();
  assert.equal(barText(n), OWED + ". The wake is not ready yet: tap Wake in a moment.");
  await tapOf(n)(); await settle();
  assert.equal(barText(n), "Not sent yet. " + OWED + ". The wake is not ready yet: tap Wake in a moment.");
  // The page cannot post comments: no bar and no button, the line under Send says what to do.
  n.W.commentsLate();
  assert.deepEqual([bar(n), under(n)], [BAR_OFF, ["Sent. This page cannot post comments: ask the agent to republish it, and to read the board.", true]]);
});
aok("one Wake button: in every state exactly one of the two buttons shows when a tap can help, and the bar stays while its press is in flight", async () => {
  const REMEDY = /(tap Wake the agent\.|Tap Wake the agent in a minute\.|tap Wake in a moment\.|tell the agent to read the board\.)$/;
  const one = (x, name) => { x.W.render(); assert.ok(x.els.waketop.hidden || x.els.wake.hidden, "never two buttons: " + name);
    assert.ok(!(x.els.wakebar.classList.contains("on") && x.els.wakestate.textContent), "never two messages: " + name);
    if (x.els.wakebar.classList.contains("on")) assert.ok(x.els.waketext.textContent.includes(OWED) && REMEDY.test(x.els.waketext.textContent), "the one message holds a remedy: " + name + " " + x.els.waketext.textContent); };
  const helps = ["gesture", "consent_required", "rate_limited", "not_ready", "not_ready_sent"];
  const all = helps.concat(["", "sent", "sent_unsaved", "sent_time_unsaved", "mark_sent", "no_capability", "unavailable", "forbidden", "no_session", "none"]);
  for (const waits of [true, false]) for (const o of all) for (const press of [true, false]) {
    const x = wakeBox();
    answered(x);
    if (waits) x.W.wakeMine.set("b1", { shown: false, gone: false, seq: x.W.wakeSeq });
    x.W.wakeOutcome = o; x.W.wakeLast = o; x.W.wakePress = press; x.W.wakeTries = press ? 1 : 0;
    const name = JSON.stringify([waits, o, press]);
    one(x, name);
    if (waits) assert.deepEqual([bar(x), under(x)], [BAR_ON, ["", true]], "a wake is owed: the bar has the button: " + name);
    else assert.deepEqual([bar(x), x.els.wake.hidden], [BAR_OFF, !helps.includes(o)], "no wake is owed: the old button as before: " + name);
  }
  // A press on the bar whose answer from the platform is slow: the bar stays, and the old button and line stay away.
  let open;
  const gate = new Promise((r) => { open = r; });
  const co = { reject: () => ({ code: "claude_unavailable" }) }, x = wakeBox({ comments: stubComments(co) });
  answered(x);
  x.W.send(); await settle();
  assert.deepEqual([bar(x), under(x)], [BAR_ON, ["", true]]);
  delete co.reject;
  const ask = x.comments.canSendToClaude;
  x.comments.canSendToClaude = () => gate.then(ask);
  const done = x.W.wakeAgent(x.W.wakeAnchor()).then((o) => x.W.setWakeOutcome(o, true));
  await settle();
  assert.deepEqual([x.W.wakeBusy, bar(x), under(x)], [1, BAR_ON, ["", true]], "in flight");
  open(); await done; await settle();
  assert.deepEqual([bar(x), under(x)], [BAR_OFF, ["Sent, and the agent was woken by a comment.", true]]);
});
aok("wake bar: no bar while a Send or a wake is in flight", async () => {
  const x = wakeBox({ slowSet: (p) => p.startsWith("responses/") });
  answered(x);
  x.W.wakeLoaded = true; x.W.loaded.batches = true;
  x.W.send(); await settle();
  assert.equal(x.W.sending, true, "the mark of the answer is held");
  x.W.applySnap(x.W.batches, batchSnap(x, "sent"), "batches", false);
  assert.deepEqual(bar(x), BAR_OFF, "the batch is in the database and its wake has not been tried yet");
  x.slow.shift()(); await settle();
  assert.deepEqual([x.W.sending, x.comments.sent.length, bar(x)], [false, 1, BAR_OFF], "the comment went out");
});
aok("wake bar: after a reload the bar comes from the database: a sent batch newer than meta/wake.last, in a mode with comments", async () => {
  const card = { id: "a", title: "A", options: ["Yes", "No"], status: "open", rev: 1, updated: "2026-01-01T00:00:00+00:00" };
  const batch = (id, created, status) => ({ id, data: { id, created, itemIds: ["a"], noteIds: [], controlIds: [], controls: {}, answers: { a: { answer: "Yes", note: "", rev: 1 } }, notes: {}, status, handled_at: "" } });
  const wake = (last) => ({ thread: "th-1", updated: "2026-01-01T00:00:00+00:00", mode: "comment", last });
  const D1 = "2026-01-02T00:00:00+00:00", D2 = "2026-01-03T00:00:00+00:00", D3 = "2026-01-04T00:00:00+00:00";
  const open = async (o) => { const x = wakeBox({ load: true, metaDocs: Object.assign({ "meta/config": Object.assign({ tz: "UTC" }, o.conf || {}) }, o.wake ? { "meta/wake": o.wake } : {}),
    cols: { cards: [{ id: "main", data: { cards: [card] } }], batches: o.batches }, commentsP: o.commentsP }); await settle(); return x; };
  const cases = [
    ["a sent batch after the last wake", { wake: wake(D2), batches: [batch("b1", D1, "handled"), batch("b2", D3, "sent")] }, BAR_ON],
    ["a sent batch and no meta/wake", { batches: [batch("b2", D3, "sent")] }, BAR_ON],
    ["a sent batch and a meta/wake without last", { wake: { thread: "th-1", updated: D1 }, batches: [batch("b2", D3, "sent")] }, BAR_ON],
    ["a sent batch before the last wake", { wake: wake(D2), batches: [batch("b1", D1, "sent")] }, BAR_OFF],
    ["a sent batch of the same instant as the last wake", { wake: wake("2026-01-04T01:00:00+01:00"), batches: [batch("b2", D3, "sent")] }, BAR_ON],
    ["a handled batch after the last wake", { wake: wake(D2), batches: [batch("b2", D3, "handled")] }, BAR_OFF],
    ["no batch", { wake: wake(D2), batches: [] }, BAR_OFF],
    ["mode poll", { conf: { wake: { mode: "poll" } }, wake: wake(D2), batches: [batch("b2", D3, "sent")] }, BAR_OFF],
    ["mode off", { conf: { wake: { mode: "off" } }, batches: [batch("b2", D3, "sent")] }, BAR_OFF],
    ["mode both", { conf: { wake: { mode: "both" } }, wake: wake(D2), batches: [batch("b2", D3, "sent")] }, BAR_ON],
    ["a page without the comments capability", { commentsP: Promise.resolve(null), wake: wake(D2), batches: [batch("b2", D3, "sent")] }, BAR_OFF],
  ];
  for (const [name, o, want] of cases) { const x = await open(o); assert.deepEqual(bar(x), want, name); assert.equal(x.comments.sent.length, 0, "a load wakes nobody: " + name); }
  // The button of the bar is the Wake press: the comment goes out on the saved thread and the bar goes.
  const x = await open({ wake: wake(D2), batches: [batch("b2", D3, "sent")] });
  assert.deepEqual([bar(x), x.els.wake.hidden, x.els.wakestate.textContent], [BAR_ON, true, ""], "no notice under Send after a reload");
  assert.equal(barText(x), "Saved. The agent does not know yet: tap Wake the agent.", "no outcome is known after a reload");
  x.els.waketop.listeners.click(); await settle();
  assert.deepEqual(JSON.parse(JSON.stringify(x.comments.sent)), [{ threadId: "th-1", text: WAKE }]);
  assert.ok(x.writes.some(([p, d]) => p === "meta/wake" && typeof d.last === "string"), "the wake time is recorded");
  assert.deepEqual(bar(x), BAR_OFF);
  // A batch that this page did not write follows the times alone. A wake from another device arrives as a new
  // meta/wake: the bar goes when its time is after the batch, and a late get() without the batch does not hide the bar.
  const y = await open({ wake: wake(D2), batches: [batch("b2", D3, "sent")] });
  assert.deepEqual(bar(y), BAR_ON);
  y.W.applySnap(y.W.batches, { docs: [] }, "batches", true);
  assert.deepEqual(bar(y), BAR_ON, "a late get without the batch");
  y.W.applyWake({ exists: true, data: () => wake(D1) });
  assert.deepEqual(bar(y), BAR_ON, "a change to a time before the batch");
  y.W.applyWake({ exists: true, data: () => wake(D3) });
  assert.deepEqual(bar(y), BAR_ON, "the same instant: in doubt, the bar shows");
  y.W.applyWake({ exists: true, data: () => wake("2026-01-04T00:00:01+00:00") });
  assert.deepEqual(bar(y), BAR_OFF);
  y.W.applySnap(y.W.batches, { docs: [batch("b3", "2026-01-05T00:00:00+00:00", "sent")].map((b) => ({ id: b.id, exists: true, data: () => b.data })) }, "batches", false);
  assert.deepEqual(bar(y), BAR_ON, "a Send from another device whose wake did not go out");
});
aok("wake bar: the markup is a real button and a status line, and the page reads meta/wake into the render", async () => {
  const src = fs.readFileSync(pageFile, "utf8");
  assert.ok(src.includes('<div id="wakebar" class="wakebar"><button id="waketop" type="button" hidden>Wake the agent</button><span id="waketext" role="status"></span></div>'));
  assert.ok(src.indexOf('id="wakebar"') < src.indexOf('id="ttl"'), "the bar is the first row of the sticky header");
  assert.ok(src.includes('db.doc("meta/wake").onSnapshot(applyWake'));
  assert.ok(/\.wakebar\.on \{[^}]*var\(--soon-bg\)/.test(src) && /\.wakebar button \{[^}]*var\(--now\)/.test(src), "the colours are tokens of the page");
});
// ---- One automatic retry of a refused wake comment, from the next click inside the board. The clock is a stub.
// A box after a Send at 12:00:00 whose wake comment the platform refused as too close to the last input.
async function refusedBox(code = "claude_unavailable") {
  const co = { reject: () => ({ code }) }, x = wakeBox({ comments: stubComments(co) });
  x.co = co; x.now = Date.UTC(2026, 1, 1, 12, 0, 0);
  x.W.clockMs = () => x.now;
  answered(x);
  x.W.noteInput();                                    // the pointer goes down on Send
  x.W.send(); await settle();
  assert.deepEqual([bar(x), x.comments.sent.length], [BAR_ON, 1]);
  // A click inside the board after ms: the pointer goes down, then the click event arrives.
  x.spy = [];
  x.click = (ms, target, trusted = true) => { x.now += ms; x.W.noteInput();
    return x.W.wakeRetry({ isTrusted: trusted, target: target || { closest: () => null }, preventDefault: () => x.spy.push("pd"), stopPropagation: () => x.spy.push("sp"), stopImmediatePropagation: () => x.spy.push("sip") }); };
  return x;
}
const inside = (id) => ({ closest: (sel) => (sel.split(", ").includes(id) ? {} : null) });
aok("wake retry: the next click 8 s after the refusal tries the comment once more; a refused retry keeps the bar and is the only one", async () => {
  const x = await refusedBox();
  assert.equal(x.W.WAKE_RETRY_MS, 8000);
  const timers = x.later.length;
  assert.equal(x.click(3000), false, "3 s after the refusal is too soon");
  assert.equal(x.click(4999), false, "7.999 s after the refusal, and 4.999 s after the last click");
  await settle();
  assert.equal(x.comments.sent.length, 1);
  assert.equal(x.click(8000), true, "8 s after the last click");
  assert.equal(x.comments.sent.length, 1, "the click handler has returned before the comment goes out");
  await settle();
  assert.equal(x.comments.sent.length, 2, "one comment for the click");
  assert.equal(x.comments.sent[1].anchor.el, x.els.send, "the anchor was read in the click");
  assert.deepEqual([bar(x), under(x)], [BAR_ON, ["", true]], "refused again: the bar stays");
  assert.deepEqual([x.spy, x.later.length], [[], timers], "the click is not stopped, and no timer was set");
  for (const ms of [8000, 20000, 600000]) assert.equal(x.click(ms), false, "no second automatic retry");
  await settle();
  assert.equal(x.comments.sent.length, 2);
  // A press on Wake is a new start: after its refusal one more automatic retry is allowed, and this one goes out.
  await x.W.wakeAgent(x.W.wakeAnchor()).then((o) => x.W.setWakeOutcome(o, true)); await settle();
  assert.equal(x.comments.sent.length, 3);
  delete x.co.reject;
  assert.equal(x.click(9000), true);
  await settle();
  assert.deepEqual([x.comments.sent.length, bar(x), x.els.wakestate.textContent], [4, BAR_OFF, "Sent, and the agent was woken by a comment."]);
  assert.equal(x.click(9000), false, "nothing waits");
  await settle();
  assert.equal(x.comments.sent.length, 4);
});
aok("wake retry: only after 8 s without a key or a click, never from Send, Wake or a link, and only from a real click", async () => {
  let x = await refusedBox();
  x.now += 6000; x.W.noteInput();                     // a key 6 s after the refusal
  assert.equal(x.click(6000), false, "12 s after the refusal and 6 s after the key");
  assert.equal(x.click(7999), false);
  assert.equal(x.click(8000), true, "8 s of quiet before the click");
  x = await refusedBox();
  for (const id of ["#send", "#wake", "#waketop", "a[href]"]) assert.equal(x.click(9000, inside(id)), false, id);
  assert.equal(x.click(9000, null, false), false, "a click that a script made");
  assert.equal(x.W.wakeRetry(undefined), false);
  await settle();
  assert.equal(x.comments.sent.length, 1, "none of these spent the retry");
  assert.equal(x.click(9000), true);
  // A refusal that came 5 s after the press on Send: the wait counts from the refusal.
  x = await refusedBox();
  x.W.wakeRefusedAt = x.now + 5000;
  assert.equal(x.click(12999), false, "12.999 s after the press and 7.999 s after the refusal");
  x.now += 1; x.W.inputAt = x.now; x.W.inputGap = 13000;
  assert.equal(x.W.wakeRetry({ isTrusted: true, target: { closest: () => null } }), true, "8 s after the refusal");
  // A click whose pointer event the page did not see counts from the last input.
  x = await refusedBox();
  x.now += 9000; x.W.noteInput();                     // a key
  x.now += 2000;
  assert.equal(x.W.wakeRetry({ isTrusted: true, target: { closest: () => null } }), false, "2 s after the key");
  x.now += 6000;
  assert.equal(x.W.wakeRetry({ isTrusted: true, target: { closest: () => null } }), true, "8 s after the key");
});
aok("wake retry: none for another refusal, with no refusal in this visit, while a Send runs, or when the batch is handled", async () => {
  for (const code of ["consent_required", "rate_limited", "forbidden"]) {
    const x = await refusedBox(code);
    assert.equal(x.click(9000), false, code);
    await settle();
    assert.equal(x.comments.sent.length, 1, code);
  }
  // A refused retry with another code: the notice names it, and no further retry follows.
  let x = await refusedBox();
  x.co.reject = () => ({ code: "rate_limited" });
  assert.equal(x.click(9000), true);
  await settle();
  assert.deepEqual([bar(x), under(x), x.W.wakeOutcome], [BAR_ON, ["", true], "rate_limited"]);
  // The bar from the database alone, as after a reload: no refusal in this visit.
  const y = wakeBox();
  y.W.clockMs = () => Date.UTC(2026, 1, 1, 12, 0, 0);
  answered(y);
  y.W.wakeLoaded = true; y.W.loaded.batches = true;
  y.W.batches.set("b1", y.W.coerce("batch", { id: "b1", created: "2026-02-01T11:00:00+00:00", status: "sent" }));
  assert.deepEqual(bar(y), BAR_ON);
  y.W.noteInput();
  assert.equal(y.W.wakeRetry({ isTrusted: true, target: { closest: () => null } }), false);
  await settle();
  assert.equal(y.comments.sent.length, 0);
  x = await refusedBox();
  x.W.sending = true;
  assert.equal(x.click(9000), false, "a Send runs");
  x.W.sending = false;
  x.W.applySnap(x.W.batches, batchSnap(x, "handled"), "batches", false);
  assert.equal(x.click(9000), false, "the batch is handled");
  await settle();
  assert.equal(x.comments.sent.length, 1);
});
aok("wake retry: the wiring is one capture listener for the click and two for the last input", async () => {
  const src = fs.readFileSync(pageFile, "utf8");
  assert.ok(src.includes('  document.addEventListener("click", wakeRetry, true);'));
  assert.ok(src.includes('  document.addEventListener("keydown", noteInput, true);') && src.includes('  document.addEventListener("pointerdown", noteInput, true);'));
  const i = src.indexOf("  function wakeRetry(e) {"), body = src.slice(i, src.indexOf("\n  }\n", i));
  assert.ok(i >= 0 && !/setTimeout|setInterval|requestAnimationFrame|preventDefault|stopPropagation|stopImmediatePropagation/.test(body), "no timer, and the click goes on");
});
aok("the page wakes only from a click: the wired handlers of Send, Wake, the bar and the retry read the anchor inside the click and post one comment each; nothing else posts", async () => {
  // The wiring of the page runs here, and the test calls the listeners that it registered. The document stub records its listeners for this box.
  const docL = [], wasAdd = document.addEventListener, anchors = [];
  const co = { reject: () => ({ code: "claude_unavailable" }) }, comments = stubComments(co), anchorFor = comments.anchorFor;
  comments.anchorFor = (el) => { anchors.push(el); return anchorFor(el); };
  const card = { id: "a", title: "A", options: ["Yes", "No"], status: "open", rev: 1, updated: "2026-01-01T00:00:00+00:00" };
  document.addEventListener = (type, fn, capture) => { docL.push({ type, fn, capture: capture === true }); };
  let x;
  try {
    x = wakeBox({ load: true, comments, metaDocs: { "meta/config": { tz: "UTC" } },
      cols: { cards: [{ id: "main", data: { cards: [card] } }], responses: [{ id: "a", data: { choice: "Yes", note: "", rev: 1, sent: false, updated: NOWS() } }] } });
  } finally { document.addEventListener = wasAdd; }
  x.now = Date.now() + 1000; x.W.clockMs = () => x.now;
  await settle();
  const posted = () => [comments.sent.length, anchors.length];
  // No click: the start, every timer, a refresh, a render and a key or pointer press post nothing and read no anchor.
  for (const l of x.later.slice()) if (!l.cleared) l.f();
  x.W.refresh(); x.W.render();
  const inputs = docL.filter((l) => l.fn === x.W.noteInput);
  assert.deepEqual(inputs.map((l) => [l.type, l.capture]).sort(), [["keydown", true], ["pointerdown", true]]);
  inputs.forEach((l) => l.fn({ isTrusted: true }));
  await settle();
  assert.deepEqual([posted(), comments.asked, x.W.unsentCount()], [[0, 0], 0, 1]);
  // The click on Send: the anchor is read before the handler returns, and one comment goes out after the batch.
  x.els.send.listeners.click({ isTrusted: true });
  assert.deepEqual([anchors.length, anchors[0] === x.els.send, comments.sent.length], [1, true, 0], "the anchor inside the click, before any wait");
  await settle();
  assert.ok(x.writes.some(([p]) => p.startsWith("batches/")));
  assert.deepEqual([posted(), JSON.parse(JSON.stringify(comments.sent[0].text)), bar(x)], [[1, 1], WAKE, BAR_ON]);
  // The button of the bar, then the button beside Send: one anchor inside the click and one comment each.
  for (const [id, n] of [["waketop", 2], ["wake", 3]]) {
    x.els[id].listeners.click({ isTrusted: true });
    assert.equal(anchors.length, n, "#" + id + ": the anchor inside the click");
    await settle();
    assert.deepEqual(posted(), [n, n], "#" + id);
  }
  // The capture listener of the document is the retry. It posts from a real click only, once.
  const clicks = docL.filter((l) => l.type === "click" && l.capture);
  assert.deepEqual([clicks.length, clicks[0].fn === x.W.wakeRetry], [1, true]);
  const click = (isTrusted) => clicks[0].fn({ isTrusted, target: { closest: () => null } });
  x.now += 20000;
  click(false); await settle();
  assert.deepEqual(posted(), [3, 3], "a click that a script made posts nothing");
  click(true);
  assert.equal(anchors.length, 4, "the retry reads the anchor inside the click");
  await settle();
  assert.deepEqual(posted(), [4, 4]);
  x.now += 20000;
  click(true); await settle();
  assert.deepEqual(posted(), [4, 4], "one retry for each press");
  // Afterwards: timers, snapshots and renders post nothing more.
  for (const l of x.later.slice()) if (!l.cleared) l.f();
  x.W.applyWake({ exists: false, data: () => undefined }); x.W.applySnap(x.W.batches, batchSnap(x, "sent"), "batches", false); x.W.render();
  await settle();
  assert.deepEqual([posted(), bar(x)], [[4, 4], BAR_ON]);
});
aok("load: the page starts, reads the board and wakes nobody and sends nothing", async () => {
  const card = { id: "a", title: "A", options: ["Yes", "No"], status: "open", rev: 1, updated: "2026-01-01T00:00:00+00:00" };
  const comments = stubComments();
  const x = wakeBox({ load: true, comments, metaDocs: { "meta/config": { tz: "UTC" } },
    cols: { cards: [{ id: "main", data: { cards: [card] } }], responses: [{ id: "a", data: { choice: "Yes", note: "", rev: 1, sent: false, updated: NOWS() } }] } });
  await settle();
  for (const l of x.later.slice()) if (!l.cleared) l.f();         // every timer the page set while it started fires
  await settle();
  x.W.render();
  assert.equal(x.W.comments, comments, "the comments capability resolved");
  assert.equal(x.W.unsentCount(), 1, "an unsent answer is there to send");
  assert.deepEqual([comments.sent.length, comments.asked, x.W.wakeOutcome], [0, 0, ""]);
  assert.ok(!x.writes.some(([p]) => p.startsWith("batches/") || p.startsWith("responses/") || p === "meta/wake"), JSON.stringify(x.writes));
  assert.deepEqual(Object.keys(x.W.seenCards), ["a"], "the first visit set the baseline");
});
aok("seen: the first render sets the baseline, so a first visit shows no dot; a later change shows one", async () => {
  const x = wakeBox();
  answered(x);
  assert.equal(x.W.seenCards, null);
  x.W.render();
  assert.deepEqual(JSON.parse(x.store["decision-board-cards-seen-v1"]), { a: "2026-01-01T00:00:00+00:00" });
  assert.equal(x.W.dotCount(), 0);
  x.W.items.set("a", Object.assign({}, x.W.items.get("a"), { updated: "2026-01-02T00:00:00+00:00" }));
  assert.equal(x.W.dotCount(), 1);
  x.W.seenOne("a");
  assert.equal(x.W.dotCount(), 0, "an answer or a control marks that card seen");
  const y = wakeBox({ store: { "decision-board-cards-seen-v1": JSON.stringify({ a: "2025-12-01T00:00:00+00:00" }) } });
  answered(y);
  y.W.seenCards = y.W.seenFrom(y.store["decision-board-cards-seen-v1"]);
  y.W.render();
  assert.equal(y.W.dotCount(), 1, "a stored map is no first visit");
});
aok("strip: hidden before the config loads; Mark all seen shows while a dot shows and clears it; the fold stays open over a render", async () => {
  const x = wakeBox();
  answered(x);
  x.W.loaded.config = false;
  x.W.renderNow();
  assert.equal(x.els.agentnow.hidden, true);
  x.W.loaded.config = true;
  x.W.seenCards = x.W.seenFrom(JSON.stringify({ a: "2025-12-01T00:00:00+00:00" }));
  x.W.renderNow();
  assert.equal(x.els.agentnow.hidden, false);
  const btn = () => x.els.agentnow.querySelectorAll("button").find((b) => b.textContent === "Mark all seen");
  assert.ok(x.els.agentnow.textContent.includes("No status from the agent yet"));
  assert.ok(btn(), "one dot: the button shows");
  btn().listeners.click();
  assert.equal(x.W.dotCount(), 0);
  x.W.renderNow();
  assert.equal(btn(), undefined, "no dot: no button");
  const d1 = x.els.agentnow.querySelector("details");
  d1.open = true;
  x.W.agentStatus = x.W.coerce("status", { now: "Build", next: ["Mail"], waiting: "", updated: NOWS() });
  x.W.renderNow();
  const d2 = x.els.agentnow.querySelector("details");
  assert.ok(d2 !== d1 && d2.open === true, "rebuilt and still open");
  assert.ok(x.els.agentnow.textContent.includes("Now: Build") && x.els.agentnow.textContent.includes("Mail"));
});
aok("config wait: before meta/config loads, a save, a note, a Send, a control and a guide status write nothing; once it loads they write with the config offset", async () => {
  const x = wakeBox({ realReady: true }), W = x.W;
  Object.assign(W.loaded, { items: true, responses: true, notes: true, config: false });
  const it = W.coerce("item", { id: "a", title: "A", options: ["Yes", "No"], status: "open", rev: 1, updated: "2026-01-01T00:00:00+00:00" });
  W.items.set("a", it);
  W.resp.set("a", Object.assign(W.coerce("response", { choice: "Yes", note: "", rev: 1, sent: false, updated: "2026-01-01T00:00:00+00:00" }), { itemId: "a" }));
  W.guides.set("g", W.coerce("guide", { id: "g", title: "G", status: "active" }));
  const c = { it, broken: false, undo: null, fs: { querySelector: () => ({ value: "No" }) }, ta: { value: "typed" }, save: new El("span") };
  W.cards.set("a", c);
  const tryAll = () => { W.saveResponse("a"); W.$("newnote").value = "hello"; W.addNote(); W.send(); W.setControl(c, { done: true }, null); W.setGuideStatus("g", "archived"); };
  W.renderSync();
  assert.equal(W.$("sync").textContent, "Loading", "the sync text says the page still loads");
  tryAll(); await settle();
  assert.deepEqual(x.writes, [], "nothing before the config");
  assert.deepEqual([W.timers.has("a"), W.isPending("a"), W.$("newnote").value, W.$("notestate").textContent], [true, true, "hello", "Saving"], "the answer stays pending, the note stays in its box");
  W.renderSync();
  assert.equal(W.$("sync").textContent, "Loading", "a held answer does not read as Saving");
  assert.deepEqual([W.$("msg").textContent, W.$("msg").hidden], ["The board is still loading. Try again in a moment.", false], "the guide click says why nothing happened");
  W.$("newnote").value = "hello again";                 // typed on while the note waits: the latest text wins
  W.applyConfigDoc({ exists: true, data: () => ({ tz: "Asia/Kolkata", controls: { done: true } }) });
  await settle();
  const n1 = x.writes.filter(([p]) => p.startsWith("notes/"));
  assert.ok(n1.length === 1 && n1[0][1].text === "hello again" && /\+05:30$/.test(n1[0][1].created), "the waiting note is added once the config is in: " + JSON.stringify(x.writes));
  assert.equal(W.$("newnote").value, "");
  for (const l of x.later.slice()) if (!l.cleared && l.ms === 700) l.f();   // the held answer saves itself
  await settle();
  const r1 = x.writes.find(([p]) => p === "responses/a");
  assert.ok(r1 && r1[1].choice === "No" && r1[1].note === "typed" && /\+05:30$/.test(r1[1].updated), JSON.stringify(x.writes));
  x.writes.length = 0;
  tryAll(); await settle();
  const by = (pre) => x.writes.filter(([p]) => p.startsWith(pre));
  assert.ok(by("notes/").length === 1 && /^notes\/n\d{8}T\d{6}\+0530-abcd$/.test(by("notes/")[0][0]) && /\+05:30$/.test(by("notes/")[0][1].created), JSON.stringify(x.writes));
  assert.ok(by("batches/").length === 1 && /\+0530-abcd$/.test(by("batches/")[0][0]) && /\+05:30$/.test(by("batches/")[0][1].created), JSON.stringify(x.writes));
  assert.ok(by("responses/a").some(([, d]) => d.controls && d.controls.done === true && /\+05:30$/.test(d.updated)), JSON.stringify(x.writes));
  assert.ok(by("guides/g").length === 1 && /\+05:30$/.test(by("guides/g")[0][1].updated), JSON.stringify(x.writes));
  assert.equal(W.$("newnote").value, "", "the note was saved and its box cleared");
  // loaded.config is set also when meta/config does not exist, or its read fails.
  for (const o of [{ load: true }, { load: true, configFails: true }]) { const y = wakeBox(o); y.W.loaded.config = false; await settle(); assert.equal(y.W.loaded.config, true, JSON.stringify(o)); }
  // meta/config never arrives: after 10 s the sync line says so, though the cards and answers loaded.
  const z = wakeBox({ load: true, configNever: true, realReady: true });
  z.W.loaded.config = false;                // the page starts with it false; the sandbox default is true
  await settle();
  assert.equal(z.W.loaded.config, false);
  for (const l of z.later.slice()) if (!l.cleared && l.ms === 10000) l.f();
  assert.equal(z.W.$("sync").textContent, "Cannot reach the database yet");
  z.W.renderSync();                                    // as the retry of a held answer does
  assert.equal(z.W.$("sync").textContent, "Cannot reach the database yet", "the text stays until the data is in");
  z.W.applyConfigDoc(null); z.W.renderSync();
  assert.notEqual(z.W.$("sync").textContent, "Cannot reach the database yet", "the data is in");
  // A note queued before the config, then its box emptied: nothing is added and the note state clears.
  const e = wakeBox({ realReady: true });
  Object.assign(e.W.loaded, { items: true, responses: true, notes: true, config: false });
  e.W.$("newnote").value = "x"; e.W.addNote();
  assert.equal(e.W.$("notestate").textContent, "Saving");
  e.W.$("newnote").value = "";
  e.W.applyConfigDoc(null); await settle();
  assert.deepEqual([e.writes, e.W.$("notestate").textContent], [[], ""]);
});
(async () => {
  let k = 0;
  for (const [name, fn] of tests) { await fn(); console.log("ok async " + ++k + " " + name); }
})().catch((e) => { console.error(e); process.exit(1); });
