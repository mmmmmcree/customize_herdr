import test from "node:test";
import assert from "node:assert/strict";
import { decorations, layoutLanes } from "../mods/vc-source/lanes.js";

const commit = (hash, ...parents) => ({ hash, parents });

test("a single branch needs one continuous lane, including truncated history", () => {
  assert.deepEqual(layoutLanes([]), { width: 1, rows: [] });
  const { width, rows } = layoutLanes([commit("C", "B"), commit("B", "A")]);
  assert.equal(width, 1);
  assert.deepEqual(rows[0].incoming, []);
  assert.deepEqual(rows[1].incoming, [0]);
  assert.deepEqual(rows[0].edges, [{ from: 0, to: 0, color: 0 }]);
  assert.deepEqual(rows[1].edges, rows[0].edges);
});

test("a diamond keeps the first-parent color and rejoins a waiting commit", () => {
  const { width, rows } = layoutLanes([
    commit("M", "A", "B"), commit("B", "R"), commit("A", "R"), commit("R"),
  ]);
  assert.equal(width, 2);
  assert.deepEqual(rows[0].edges, [{ from: 0, to: 0, color: 0 }, { from: 0, to: 1, color: 1 }]);
  assert.equal(rows[1].column, 1);
  assert.equal(rows[2].column, 0);
  assert.deepEqual(rows[2].edges.map(edge => edge.to), [0, 0]);
  assert.deepEqual(rows[3].incoming, [0]);
  assert.equal(rows[3].color, rows[0].color);
  assert.equal(rows[3].edges.length, 0);
});

test("all edges of multiple merges and disconnected histories reach their exact parent", () => {
  const commits = [
    commit("M", "A", "B", "C"), commit("other", "X"), commit("A", "E", "F"),
    commit("B", "C", "F"), commit("X"), commit("C", "R"), commit("F", "E"),
    commit("E", "R"), commit("R"),
  ];
  const { width, rows } = layoutLanes(commits);
  assert.equal(width, 5);
  for (const [i, row] of rows.entries()) {
    const branches = row.edges.filter(e => e.from === row.column);
    assert.equal(branches.length, commits[i].parents.length);
    branches.forEach((edge, p) => {
      let lane = edge.to;
      let j = i + 1;
      while (rows[j].column !== lane) {
        lane = rows[j].edges.find(e => e.from === lane).to;
        j++;
      }
      assert.equal(commits[j].hash, commits[i].parents[p]);
    });
  }
});

test("HEAD, local feature branches, tags and named remotes use separate decorations", () => {
  assert.deepEqual(decorations("HEAD -> main, work/main, feature/ui, tag: v1", ["work"]), [
    { name: "main", kind: "current" }, { name: "work/main", kind: "remote" },
    { name: "feature/ui", kind: "local" }, { name: "v1", kind: "tag" },
  ]);
  assert.deepEqual(decorations("HEAD"), [{ name: "HEAD", kind: "current" }]);
  assert.deepEqual(decorations(""), []);
});
