import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { findNode } from "../mods/vc-source/model.js";

const source = path => readFileSync(new URL(path, import.meta.url), "utf8");
const url = text => "data:text/javascript;base64," + Buffer.from(text).toString("base64");

// Run the installed command listener against an in-memory Herdr home.
const api = url(`
  export const appHome = () => "/app";
  export const shared = () => "vc-left";
  export const readTextFile = async path => globalThis.host.files.get(path) ?? null;
  export const writeTextFile = async (...args) => globalThis.host.write(...args);
  export const nextCommand = async () => globalThis.host.next();
  export const focused = () => globalThis.host.focus ?? {cwd: "project with spaces"};
  export const spaces = () => [{id:"s1", active:true, machine:globalThis.host.machine}];
  export const terminals = () => globalThis.host.terminals ?? [];
  export const terminalRows = (...args) => globalThis.host.rows?.(...args) ?? null;
  export const settings = () => ({});
  export const window = () => ({platform:"windows"});
  export const layout = () => globalThis.host.layout("left");
  export const theme = () => ({background:layout().theme === "vc-light" ? "#F6F7FA" : "#121314"});
  export const run = (...args) => globalThis.host.calls.push(args);
  export const openOverlay = spec => { globalThis.host.overlays.push(spec); return "ov-1"; };
  export const notify = msg => globalThis.host.messages.push(msg);
`);
const splitSync = url(`export async function closeAllWorkspaceSplits() { globalThis.host.calls.push(["split-close-all"]); }`);
const look = url(source("../mods/vc-source/look.js").replace('"herdr"', JSON.stringify(api)));
const actions = await import(url(source("../scripts/tab-actions.js")
  .replace('"herdr"', JSON.stringify(api))
  .replace('"./look.js"', JSON.stringify(look))
  .replace('"./sidebar.js"', JSON.stringify(url("export " + findNode.toString())))
  .replace('"./split-sync.js"', JSON.stringify(splitSync))));

const home = side => "/app/layouts/vc-" + side + ".json";
const wall = "/app/.customize-herdr/wallpaper.json";
const frame = digit => "backgrounds/vc-bg-" + digit.repeat(32) + ".jpg";
const initial = {theme:"vc-dark", children:[
  {id:"main", background:"border", content:{pane:{background:"background"}}},
  {id:"vc-split-term-1", background:"background", content:{terminal:"t2"}},
  {id:"source-control", size:{weight:3}},
]};

function createHost() {
  return globalThis.host = {
    calls: [], messages: [], writes: [], overlays: [], terminals: [], focus: undefined, rows: null,
    files: new Map(["left", "right"].map(side => [home(side), JSON.stringify(initial)])),
    layout(side) { return JSON.parse(this.files.get(home(side))); },
    write(path, data, expected) {
      assert.equal(this.files.get(path), expected);
      this.files.set(path, data);
      this.writes.push(path);
    },
    async send(...commands) {
      const done = new Error("no more commands");
      this.next = () => { if (!commands.length) throw done; return commands.shift(); };
      await assert.rejects(actions.listen(), e => e === done);
    },
  };
}

test("light and dark roll together on both sides and keep the same wallpaper", async () => {
  const h = createHost();
  h.files.set(wall, JSON.stringify({ enabled:true, image:frame("a"), lightImage:frame("b"), terminalOpacity:0 }));
  for (const [theme, image] of [["vc-light",frame("b")],["vc-dark",frame("a")]]) {
    await h.send("toggle-theme");
    for (const side of ["left", "right"]) {
      const tree = h.layout(side);
      assert.equal(tree.theme, theme);
      assert.deepEqual(findNode(tree, "main").background, { image, fit:"cover" });
      assert.deepEqual(findNode(tree, "vc-split-term-1").background, { image, fit:"cover" });
      assert.equal(tree.terminal_opacity, 0);
      assert.deepEqual(tree.children[2], initial.children[2]);
    }
  }
  assert.deepEqual(h.writes, ["right","left","right","left"].map(home));
  assert.deepEqual(h.messages, []);
  h.files.delete(wall);
  await h.send("toggle-theme");
  assert.equal(h.layout("left").theme, "vc-light");
  assert.equal(findNode(h.layout("left"), "main").background, "background");
  assert.equal(findNode(h.layout("left"), "vc-split-term-1").background, "background");
  assert.equal(h.layout("left").terminal_opacity, 1);
});

test("smart-copy copies and clears when selected, sends ctrl-c otherwise, and ignores non-terminals", async () => {
  const h = createHost();
  h.focus = { terminal: "t1", shown: null, selection: { start: { row: 0, col: 0 }, end: { row: 0, col: 3 } } };
  await h.send("smart-copy");
  assert.deepEqual(h.calls, [["terminal.copy"], ["terminal.clear_selection"]]);

  h.calls.length = 0;
  h.focus = { terminal: "t1", shown: null, selection: null };
  h.terminals = [{ address: "t1", selection: { start: { row: 0, col: 0 }, end: { row: 0, col: 4 } } }];
  await h.send("smart-copy");
  assert.deepEqual(h.calls, [["terminal.copy"], ["terminal.clear_selection"]]);

  h.calls.length = 0;
  h.terminals = [];
  h.focus = { terminal: "t1", shown: null, selection: null };
  await h.send("smart-copy");
  assert.deepEqual(h.calls, [["terminal.send_key", { keys: "ctrl-c" }]]);

  h.calls.length = 0;
  h.focus = { terminal: null, shown: "t9", selection: { start: { row: 1, col: 0 }, end: { row: 1, col: 2 } } };
  await h.send("smart-copy");
  assert.deepEqual(h.calls, [["terminal.copy"], ["terminal.clear_selection"]]);

  h.calls.length = 0;
  h.focus = { terminal: null, shown: null, selection: null };
  await h.send("smart-copy");
  assert.deepEqual(h.calls, []);
});

test("copy-only copies and clears when selected, never sends ctrl-c when unselected, and ignores non-terminals", async () => {
  const h = createHost();
  h.focus = { terminal: "t1", shown: null, selection: { start: { row: 0, col: 0 }, end: { row: 0, col: 3 } } };
  await h.send("copy-only");
  assert.deepEqual(h.calls, [["terminal.copy"], ["terminal.clear_selection"]]);

  h.calls.length = 0;
  h.focus = { terminal: "t1", shown: null, selection: null };
  await h.send("copy-only");
  assert.deepEqual(h.calls, [["terminal.copy"], ["terminal.clear_selection"]]);

  h.calls.length = 0;
  h.focus = { terminal: null, shown: "t9", selection: { start: { row: 1, col: 0 }, end: { row: 1, col: 2 } } };
  await h.send("copy-only");
  assert.deepEqual(h.calls, [["terminal.copy"], ["terminal.clear_selection"]]);

  h.calls.length = 0;
  h.focus = { terminal: null, shown: null, selection: null };
  await h.send("copy-only");
  assert.deepEqual(h.calls, []);
});

test("copy-only forwards ctrl-c only for Codex selection prompts without native selection", async () => {
  const mkRows = lines => ({
    total: 40,
    rows: lines.map(text => ({ cells: [...text].map(ch => ({ text: ch, wide: false })), wrapped: false })),
  });
  const h = createHost();
  h.focus = { terminal: "t1", shown: null, selection: null };
  h.terminals = [{ address: "t1", program: { key: "codex" } }];
  h.rows = (addr, from, count) => {
    assert.equal(addr, "t1");
    assert.deepEqual([from, count], from === 0 ? [0, 1] : [16, 24]);
    return mkRows(["foo", "esc) copy · enter copy & follow · esc clear"]);
  };
  await h.send("copy-only");
  assert.deepEqual(h.calls, [["terminal.send_key", { keys: "ctrl-c" }]]);

  h.calls.length = 0;
  h.terminals = [{ address: "t1", report: { app: "codex" } }];
  h.rows = () => mkRows(["enter copy+↓ · esc"]);
  await h.send("copy-only");
  assert.deepEqual(h.calls, [["terminal.send_key", { keys: "ctrl-c" }]]);

  // Native Shift+drag selection wins over Codex prompt.
  h.calls.length = 0;
  h.focus = { terminal: "t1", shown: null, selection: { start: { row: 1, col: 0 }, end: { row: 1, col: 4 } } };
  await h.send("copy-only");
  assert.deepEqual(h.calls, [["terminal.copy"], ["terminal.clear_selection"]]);

  // Prose containing similar words mid-line does not send ctrl-c.
  h.calls.length = 0;
  h.focus = { terminal: "t1", shown: null, selection: null };
  h.rows = () => mkRows(["You can press enter copy & follow · esc clear inside docs."]);
  await h.send("copy-only");
  assert.deepEqual(h.calls, [["terminal.copy"], ["terminal.clear_selection"]]);

  // Non-Codex terminals never receive ctrl-c from copy-only.
  h.calls.length = 0;
  h.terminals = [{ address: "t1", program: { key: "claude" } }];
  h.rows = () => mkRows(["enter copy & follow · esc clear"]);
  await h.send("copy-only");
  assert.deepEqual(h.calls, [["terminal.copy"], ["terminal.clear_selection"]]);
});

test("workspace split palette commands open picker overlays or close all splits", async () => {
  const h = createHost();
  await h.send("split-pick-right", "split-pick-down", "split-close-all");
  assert.deepEqual(h.overlays.map(o => [o.mod, o.props.role, o.props.targetId, o.props.direction]), [
    ["vc-split", "picker", "main", "right"],
    ["vc-split", "picker", "main", "down"],
  ]);
  assert.deepEqual(h.calls, [["split-close-all"]]);
  assert.deepEqual(h.messages, []);
});

test("a concurrent layout edit survives a toggle, without a wallpaper", async () => {
  const h = createHost(), original = h.write;
  h.write = function(path) {
    this.write = original;
    this.files.set(path, JSON.stringify({...initial, font_size: 17}));
    throw new Error("stale");
  };
  await h.send("toggle-theme");
  assert.deepEqual(h.layout("right"), {...initial, theme:"vc-light", font_size:17});
  assert.deepEqual(h.layout("left"), {...initial, theme:"vc-light"});
  assert.deepEqual(h.messages, []);
});

test("adaptive Codex launch is opt-in and always leaves the old terminal untouched", async () => {
  const h = createHost();
  await h.send("codex-new", "codex-resume");
  assert.equal(h.calls.length, 2);
  for (const [i, [action, options]] of h.calls.entries()) {
    assert.equal(action, "tab.new");
    assert.equal(options.folder, "project with spaces");
    assert.equal(options.space, "s1");
    const script = options.argv.at(-1);
    assert.match(script, /FORCE_COLOR='1'/);
    assert.match(script, /--no-daemon -c tui\.copy_on_select=always -c tui\.copy_on_select_clear_selection=true/);
    assert.equal(script.endsWith(" resume"), i === 1);
    assert.doesNotMatch(script, /"| --last|project with spaces/);
  }
  h.machine = "remote";
  await h.send("codex-resume");
  assert.equal(h.calls.length, 2);
  assert.equal(h.messages.length, 1);
  assert.deepEqual(h.writes, []);
});

test("light ANSI colors remain legible over a 20% black wallpaper", () => {
  const theme = JSON.parse(source("../themes/vc-light.json"));
  const brightness = (hex, amount) => hex.slice(1).match(/../g).reduce((sum, pair, i) => {
    const c = Math.floor(parseInt(pair, 16) * amount) / 255;
    return sum + [0.2126,0.7152,0.0722][i] * (c <= 0.04045 ? c/12.92 : ((c+0.055)/1.055)**2.4);
  }, 0.05);
  for (const fg of [theme.foreground, ...theme.ansi]) {
    assert.ok(brightness(theme.background, 0.8) / brightness(fg, 1) >= 4.5, fg);
  }
});
