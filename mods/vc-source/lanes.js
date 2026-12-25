// Read Git's topological order from newest to oldest. Each active lane waits
// for exactly one commit. Other children of that commit join its existing lane.
export function layoutLanes(commits) {
  let active = [];
  let width = 1;
  const rows = [];
  for (const { hash, parents } of commits) {
    const before = active;
    const incoming = before.findIndex(l => l.hash === hash);
    const column = incoming < 0 ? before.length : incoming;
    const occupied = new Set(before.map(l => l.color));
    function nextColor() {
      let color = 0;
      while (occupied.has(color)) color++;
      occupied.add(color);
      return color;
    }

    const color = before[column]?.color ?? nextColor();
    active = before.filter(l => l.hash !== hash);
    let insert = column;
    const targets = [...new Set(parents.filter(Boolean))];
    targets.forEach((parent, i) => {
      const waiting = active.findIndex(l => l.hash === parent);
      // A side branch may already be waiting for the main branch's next
      // commit. Bend the side branch into the trunk, keeping its color stable.
      if (i === 0 && waiting >= column) active.splice(waiting, 1);
      else if (waiting >= 0) return;
      active.splice(insert++, 0, { hash: parent, color: i === 0 ? color : nextColor() });
    });

    // The bottom of one row is exactly the top of its successor. This lets
    // a virtual list paint any slice without walking back to a merge.
    const positions = new Map(active.map((l, i) => [l.hash, i]));
    const edges = [];
    before.forEach((lane, from) => {
      if (from !== column) edges.push({ from, to: positions.get(lane.hash), color: lane.color });
    });
    targets.forEach((parent, i) => {
      const to = positions.get(parent);
      edges.push({ from: column, to, color: i === 0 ? color : active[to].color });
    });
    width = Math.max(width, active.length, column + 1);
    rows.push({ column, color, incoming: before.map(l => l.color), edges });
  }
  return { width, rows };
}

// Short decorations from git log %D. A slash can be part of a local branch.
export function decorations(value, remotes = ["origin", "upstream"]) {
  return (value || "").split(", ").filter(Boolean).map(ref => {
    if (ref === "HEAD" || ref.startsWith("HEAD -> ")) {
      return { name: ref.replace(/^HEAD -> /, ""), kind: "current" };
    }
    if (ref.startsWith("tag: ")) return { name: ref.slice(5), kind: "tag" };
    const remote = remotes.some(r => ref.startsWith(r + "/"));
    return { name: ref, kind: remote ? "remote" : "local" };
  });
}
