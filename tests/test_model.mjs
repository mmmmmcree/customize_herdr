import test from "node:test";
import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { entries, findNode, iconFor, locationKey, totals } from "../mods/vc-source/model.js";

test("ordinary source files, engine metadata and shaders refer to shipped icons", () => {
  for (const [path, expected] of Object.entries({
    "Source/HUD.cpp": "cpp", "Source\\Shader.HPP": "hpp", "Generated.generated.h": "h",
    "Shaders/Post.usf": "shader", "Effects/lighting.USH": "shader", "fx.cginc": "shader",
    "module.uplugin": "json", "game.uproject": "json", "game.Build.cs": "csharp",
    "CMakeLists.txt": "cmake", ".gitignore": "git", "README.md": "markdown",
    "test.version-control-workspace": "json", ".code-workspace": "json",
    "Dockerfile.dev": "docker", "index.tsx": "react_ts", "test.d.ts": "typescript",
    "a/b/not-known.xyz": "file", "src.ts/no_extension": "file", "__proto__": "file",
  })) {
    assert.equal(iconFor(path), expected, path);
    assert.ok(existsSync(new URL("../mods/vc-source/icons/" + expected + ".svg", import.meta.url)));
  }
});

const files = [
  { path: "src/tools/a.cpp", add: 12, del: 1 },
  { path: "src/a.cpp", add: 1, del: 8 },
  { path: "icon.png", binary: true },
  { path: "test/tools/a.cpp", add: 0, del: 3 },
];

test("a flat list keeps original file references and disambiguates equal names", () => {
  const flat = entries(files, false);
  assert.deepEqual(flat.find(e => e.file === files[0]), {
    file: files[0], name: "a.cpp", dir: "src/tools", depth: 0,
  });
  assert.equal(flat.find(e => e.file === files[2]).dir, "");
  assert.deepEqual(totals(files), { add: 13, del: 12 });
  assert.deepEqual(totals([]), { add: 0, del: 0 });
  assert.deepEqual(entries([], true), []);
});

test("tree rows use full folder keys, folders first and recursive totals across folds", () => {
  assert.deepEqual(entries(files, true, path => path === "src/tools/"), [
    { folder: "src/", name: "src", depth: 0, add: 13, del: 9 },
    { folder: "src/tools/", name: "tools", depth: 1, add: 12, del: 1 },
    { file: files[1], name: "a.cpp", depth: 1, dir: "" },
    { folder: "test/", name: "test", depth: 0, add: 0, del: 3 },
    { folder: "test/tools/", name: "tools", depth: 1, add: 0, del: 3 },
    { file: files[3], name: "a.cpp", depth: 2, dir: "" },
    { file: files[2], name: "icon.png", depth: 0, dir: "" },
  ]);
  assert.equal(entries(files, true, () => true).length, 3);
  assert.equal(entries(files, true).length, 8);
});

test("layout lookup and context identity distinguish spaces and exclude remote paths", () => {
  const child = { id: "source" };
  const layout = { id: "all", children: [{}, { children: [child] }] };
  assert.equal(findNode(layout, "source"), child);
  assert.equal(findNode(layout, "all"), layout);
  assert.equal(findNode(layout, "missing"), undefined);
  const space = { id: "one", machine: null, folder: "/home" };
  const focus = { cwd: "/repo" };
  assert.equal(locationKey(space, null).cwd, "/home");
  assert.deepEqual(locationKey(space, focus), { cwd: "/repo", key: '["one",null,"/repo"]' });
  assert.notEqual(locationKey(space, focus).key, locationKey({ ...space, id: "two" }, focus).key);
  assert.equal(locationKey({ ...space, machine: "ssh" }, focus).cwd, "");
  assert.equal(locationKey(null, null).cwd, "");
});
