import test from "node:test";
import assert from "node:assert/strict";
import {
  SPLIT_ROOT_ID,
  SPLIT_SLOT_PREFIX,
  closeAllSplits,
  closeSplitSlot,
  collectResizableDividers,
  computeWorkspaceRects,
  detectDropZone,
  findNode,
  findOwnerOnScreen,
  findSlotBySpace,
  findSlotByTerminal,
  getSlotMeta,
  hitTestWorkspace,
  isNearLayoutDivider,
  layoutSizeSignature,
  listSplitSlots,
  moveOrSwapSplit,
  pickTerminalForSpace,
  previewRectForZone,
  replaceSplitSlot,
  splitWorkspace,
} from "../mods/vc-split/split-model.js";

function baseLayout({ right = false, sidebarHidden = false, panelHidden = true, wallpaper = null } = {}) {
  const sidebar = {
    id: "sidebar",
    type: "column",
    size: { px: 300 },
    min: 44,
    max: 600,
    hidden: sidebarHidden,
    children: [],
  };
  const sheet = {
    id: "sheet",
    type: "row",
    divider: { width: 1, color: "border" },
    children: [
      {
        id: "main",
        type: "block",
        background: wallpaper ?? "border",
        content: { tab: "active", pane: { background: "background" } },
      },
      {
        id: "panel",
        type: "column",
        size: { px: 368 },
        hidden: panelHidden,
        children: [],
      },
    ],
  };
  const work = {
    id: "work",
    type: "column",
    resizable: false,
    children: [
      { id: "tabs", type: "block", size: { px: 36 }, content: { mod: "vc-tabs" } },
      { id: "work-body", type: "row", resizable: false, children: [sheet] },
    ],
  };
  return {
    id: "root",
    type: "row",
    divider: { width: 1, color: "border" },
    children: right ? [work, sidebar] : [sidebar, work],
  };
}

test("splitWorkspace supports left/right/top/bottom 2-workspace splits and inherits wallpaper", () => {
  const wall = { image: "backgrounds/vc-bg-" + "a".repeat(32) + ".jpg", fit: "cover" };
  for (const [direction, axis, firstId] of [
    ["right", "row", "main"],
    ["left", "row", SPLIT_SLOT_PREFIX + "1"],
    ["bottom", "column", "main"],
    ["top", "column", SPLIT_SLOT_PREFIX + "1"],
  ]) {
    const tree = splitWorkspace(baseLayout({ wallpaper: wall }), {
      targetId: "main",
      direction,
      spaceId: "s2",
      tabId: "t2",
      terminal: "slave-ubuntu/t1",
    });
    const splitRoot = findNode(tree, SPLIT_ROOT_ID);
    assert.equal(splitRoot.type, axis, direction);
    assert.equal(splitRoot.children[0].id, firstId, direction);
    assert.deepEqual(splitRoot.children.map(c => c.size.weight), [1, 1]);
    const slot = findNode(tree, SPLIT_SLOT_PREFIX + "1");
    assert.deepEqual(getSlotMeta(slot), {
      slot: "1",
      space: "s2",
      tab: "t2",
      pinMode: "workspace",
      terminal: "slave-ubuntu/t1",
      wallpaper: wall,
    });
    assert.equal(findNode(tree, "vc-split-term-1").content.terminal, "slave-ubuntu/t1");
  }
});

test("splitWorkspace nests 3 and 4 workspaces, flattens same-axis splits, and preserves live weights", () => {
  let tree = splitWorkspace(baseLayout(), {
    targetId: "main", direction: "right", spaceId: "s2", tabId: "tab-2", terminal: "term-2",
  });
  const live = structuredClone(tree);
  findNode(live, "main").size = { weight: 3 };
  findNode(live, SPLIT_SLOT_PREFIX + "1").size = { weight: 1 };

  tree = splitWorkspace(tree, {
    targetId: SPLIT_SLOT_PREFIX + "1",
    direction: "bottom",
    spaceId: "s3",
    tabId: "tab-3",
    terminal: "term-3",
    liveTree: live,
  });
  assert.equal(findNode(tree, "main").size.weight, 3);
  assert.equal(listSplitSlots(tree).length, 2);

  // Splitting bottom-right slot horizontally creates a nested row inside the right column.
  tree = splitWorkspace(tree, {
    targetId: SPLIT_SLOT_PREFIX + "2",
    direction: "right",
    spaceId: "s4",
    tabId: "tab-4",
    terminal: "term-4",
  });
  assert.equal(listSplitSlots(tree).length, 3);

  // Splitting slot 1 to the right of main flattens into vc-split-root row.
  tree = splitWorkspace(tree, {
    targetId: "main",
    direction: "right",
    spaceId: "s5",
    tabId: "tab-5",
    terminal: "term-5",
  });
  const splitRoot = findNode(tree, SPLIT_ROOT_ID);
  assert.equal(splitRoot.type, "row");
  assert.equal(splitRoot.children.length, 3);
  assert.equal(splitRoot.children[0].id, "main");
  assert.equal(splitRoot.children[1].id, SPLIT_SLOT_PREFIX + "4");
  assert.equal(splitRoot.children[0].size.weight, 1.5);
  assert.equal(splitRoot.children[1].size.weight, 1.5);
});

test("replaceSplitSlot switches content and renders empty fallback when terminal is absent", () => {
  let tree = splitWorkspace(baseLayout(), {
    targetId: "main", direction: "right", spaceId: "s2", tabId: "tab-2", terminal: "term-2",
  });
  tree = replaceSplitSlot(tree, { slotId: "1", spaceId: "s2", tabId: "tab-2b", terminal: "term-2b" });
  assert.equal(findNode(tree, "vc-split-term-1").content.terminal, "term-2b");
  assert.equal(findNode(tree, "vc-split-head-1").content.props.tab, "tab-2b");

  tree = replaceSplitSlot(tree, { slotId: "1", spaceId: "s3", tabId: null, terminal: null });
  assert.deepEqual(findNode(tree, "vc-split-term-1").content, {
    mod: "vc-split",
    props: { role: "empty", slot: "1", space: "s3" },
  });
});

test("moveOrSwapSplit handles self-drop, slot swap, and re-splitting beside main", () => {
  let tree = splitWorkspace(baseLayout(), {
    targetId: "main", direction: "right", spaceId: "s2", tabId: "t2", terminal: "term-2",
  });
  tree = splitWorkspace(tree, {
    targetId: SPLIT_SLOT_PREFIX + "1", direction: "bottom", spaceId: "s3", tabId: "t3", terminal: "term-3",
  });
  assert.equal(moveOrSwapSplit(tree, {
    sourceSlotId: "1", targetId: SPLIT_SLOT_PREFIX + "1", zone: "left",
  }), null);

  const swapped = moveOrSwapSplit(tree, {
    sourceSlotId: "1", targetId: SPLIT_SLOT_PREFIX + "2", zone: "center",
  });
  assert.deepEqual(
    findNode(swapped, SPLIT_ROOT_ID).children[1].children.map(c => c.id),
    [SPLIT_SLOT_PREFIX + "2", SPLIT_SLOT_PREFIX + "1"],
  );

  const moved = moveOrSwapSplit(tree, {
    sourceSlotId: "2", targetId: "main", zone: "top",
  });
  assert.equal(findNode(moved, SPLIT_ROOT_ID).type, "row");
  assert.equal(findNode(moved, SPLIT_ROOT_ID).children[0].children[0].id, SPLIT_SLOT_PREFIX + "2");
  assert.equal(findNode(moved, SPLIT_ROOT_ID).children[0].children[1].id, "main");
  assert.equal(findNode(moved, SPLIT_ROOT_ID).children[1].id, SPLIT_SLOT_PREFIX + "1");
});

test("closeSplitSlot collapses single-child wrappers and closeAllSplits restores bare main", () => {
  let tree = splitWorkspace(baseLayout(), {
    targetId: "main", direction: "right", spaceId: "s2", tabId: "t2", terminal: "term-2",
  });
  tree = splitWorkspace(tree, {
    targetId: SPLIT_SLOT_PREFIX + "1", direction: "bottom", spaceId: "s3", tabId: "t3", terminal: "term-3",
  });
  const afterOne = closeSplitSlot(tree, { slotId: "1" });
  assert.equal(listSplitSlots(afterOne).length, 1);
  assert.equal(findNode(afterOne, SPLIT_ROOT_ID).children[1].id, SPLIT_SLOT_PREFIX + "2");

  const afterAll = closeSplitSlot(afterOne, { slotId: "2" });
  assert.equal(findNode(afterAll, SPLIT_ROOT_ID), undefined);
  assert.equal(findNode(afterAll, "sheet").children[0].id, "main");
  assert.equal(findNode(afterAll, "main").size, undefined);

  const reset = closeAllSplits(tree);
  assert.equal(findNode(reset, SPLIT_ROOT_ID), undefined);
  assert.equal(findNode(reset, "sheet").children[0].id, "main");
  assert.equal(findNode(reset, "sheet").children[1].id, "panel");
  assert.equal(findNode(reset, "main").size, undefined);
});

test("pickTerminalForSpace handles preferred tabs, active-space alternate tab, remote ids, and empty spaces", () => {
  const space = {
    id: "s1",
    tabs: [
      { id: "t1", active: true },
      { id: "t2", active: false },
    ],
  };
  const allPanes = [
    { tab: "t1", terminal: "term-1", focused: true },
    { tab: "t2", terminal: "slave-ubuntu/t1", focused: false },
  ];
  assert.deepEqual(pickTerminalForSpace(space, allPanes), {
    spaceId: "s1", tabId: "t1", terminal: "term-1",
  });
  assert.deepEqual(pickTerminalForSpace(space, allPanes, "t2"), {
    spaceId: "s1", tabId: "t2", terminal: "slave-ubuntu/t1",
  });
  assert.deepEqual(pickTerminalForSpace(space, allPanes, null, "term-1"), {
    spaceId: "s1", tabId: "t2", terminal: "slave-ubuntu/t1",
  });
  assert.deepEqual(pickTerminalForSpace({ id: "empty", tabs: [] }, allPanes), {
    spaceId: "empty", tabId: null, terminal: null,
  });
});

test("computeWorkspaceRects and hitTestWorkspace handle sidebars, panels, zoom, and nested splits", () => {
  // Left sidebar 300px, divider 1px, tabs 36px, viewport 1301x836 at zoom 1.
  const left = computeWorkspaceRects(baseLayout(), 1301, 836, 1);
  assert.deepEqual(left.workspaces.main, { x: 301, y: 36, width: 1000, height: 800 });
  assert.equal(hitTestWorkspace(left.workspaces, { x: 100, y: 200 }), null);
  assert.equal(hitTestWorkspace(left.workspaces, { x: 500, y: 10 }), null);
  assert.equal(hitTestWorkspace(left.workspaces, { x: 800, y: 400 }).zone, "center");
  assert.equal(hitTestWorkspace(left.workspaces, { x: 320, y: 400 }).zone, "left");
  assert.equal(hitTestWorkspace(left.workspaces, { x: 1280, y: 400 }).zone, "right");
  assert.equal(hitTestWorkspace(left.workspaces, { x: 800, y: 50 }).zone, "top");
  assert.equal(hitTestWorkspace(left.workspaces, { x: 800, y: 820 }).zone, "bottom");
  assert.deepEqual(previewRectForZone(left.workspaces.main, "right"), {
    x: 801, y: 36, width: 500, height: 800,
  });
  assert.equal(detectDropZone(left.workspaces.main, { x: 299, y: 400 }), null);

  // Right sidebar + open panel (368px + 1px divider).
  const right = computeWorkspaceRects(baseLayout({ right: true, panelHidden: false }), 1301, 836, 1);
  assert.deepEqual(right.workspaces.main, { x: 0, y: 36, width: 631, height: 800 });

  // Hidden sidebar at zoom 1.25.
  const zoomed = computeWorkspaceRects(baseLayout({ sidebarHidden: true }), 1250, 1000, 1.25);
  assert.deepEqual(zoomed.workspaces.main, { x: 0, y: 45, width: 1250, height: 955 });

  // Nested 3-workspace split.
  let tree = splitWorkspace(baseLayout({ sidebarHidden: true }), {
    targetId: "main", direction: "right", spaceId: "s2", tabId: "t2", terminal: "term-2",
  });
  tree = splitWorkspace(tree, {
    targetId: SPLIT_SLOT_PREFIX + "1", direction: "bottom", spaceId: "s3", tabId: "t3", terminal: "term-3",
  });
  const nested = computeWorkspaceRects(tree, 1001, 836, 1);
  assert.deepEqual(nested.workspaces.main, { x: 0, y: 36, width: 500, height: 800 });
  assert.equal(nested.workspaces[SPLIT_SLOT_PREFIX + "1"].x, 501);
  assert.equal(nested.workspaces[SPLIT_SLOT_PREFIX + "1"].height, 399.5);
  assert.equal(nested.workspaces[SPLIT_SLOT_PREFIX + "2"].y, 436.5);
  assert.equal(hitTestWorkspace(nested.workspaces, { x: 750, y: 700 }).targetId, SPLIT_SLOT_PREFIX + "2");
});

test("splitWorkspace and replaceSplitSlot support explicit agent and standalone sub-agent terminals", () => {
  const tree = splitWorkspace(baseLayout(), {
    targetId: "main",
    direction: "right",
    spaceId: null,
    tabId: null,
    terminal: "sub-agent-9",
  });
  assert.deepEqual(getSlotMeta(findNode(tree, SPLIT_SLOT_PREFIX + "1")), {
    slot: "1",
    space: null,
    tab: null,
    pinMode: "workspace",
    terminal: "sub-agent-9",
    wallpaper: null,
  });
  assert.equal(findNode(tree, "vc-split-term-1").content.terminal, "sub-agent-9");

  const replaced = replaceSplitSlot(tree, {
    slotId: "1",
    spaceId: null,
    tabId: null,
    pinMode: "terminal",
    terminal: "slave-ubuntu/t4",
  });
  assert.equal(findNode(replaced, "vc-split-term-1").content.terminal, "slave-ubuntu/t4");
  assert.equal(findNode(replaced, "vc-split-head-1").content.props.space, null);
  assert.equal(getSlotMeta(findNode(replaced, SPLIT_SLOT_PREFIX + "1")).pinMode, "terminal");

  const closed = closeSplitSlot(replaced, { slotId: "1" });
  assert.equal(findNode(closed, SPLIT_ROOT_ID), undefined);
  assert.equal(findNode(closed, "main").size, undefined);
});

test("findOwnerOnScreen deduplicates workspaces vs terminal-pinned slots and prevents mirroring", () => {
  let tree = splitWorkspace(baseLayout(), {
    targetId: "main",
    direction: "right",
    spaceId: "s2",
    tabId: "t2",
    terminal: "term-2",
    pinMode: "workspace",
  });
  tree = splitWorkspace(tree, {
    targetId: SPLIT_SLOT_PREFIX + "1",
    direction: "bottom",
    spaceId: "s1",
    tabId: "t1b",
    terminal: "helper-9",
    pinMode: "terminal",
  });

  // Workspace slot matches s2, never terminal-pinned helper slot claiming s1.
  assert.equal(findSlotBySpace(tree, "s2")?.id, SPLIT_SLOT_PREFIX + "1");
  assert.equal(findSlotBySpace(tree, "s1"), null);
  assert.equal(findSlotByTerminal(tree, "helper-9")?.id, SPLIT_SLOT_PREFIX + "2");

  // Workspace mode deduplicates main space s1 and split space s2.
  assert.equal(findOwnerOnScreen(tree, {
    spaceId: "s1", terminal: "agent-in-s1", pinMode: "workspace", mainSpaceId: "s1", mainTerminal: "term-1",
  }), "main");
  assert.equal(findOwnerOnScreen(tree, {
    spaceId: "s2", terminal: "other-agent-in-s2", pinMode: "workspace", mainSpaceId: "s1", mainTerminal: "term-1",
  }), SPLIT_SLOT_PREFIX + "1");
  assert.equal(findOwnerOnScreen(tree, {
    spaceId: "s3", terminal: "term-3", pinMode: "workspace", mainSpaceId: "s1", mainTerminal: "term-1",
  }), null);

  // Terminal mode deduplicates exact terminal against main and existing terminal slots.
  assert.equal(findOwnerOnScreen(tree, {
    spaceId: "s1", terminal: "term-1", pinMode: "terminal", mainSpaceId: "s1", mainTerminal: "term-1",
  }), "main");
  assert.equal(findOwnerOnScreen(tree, {
    spaceId: "s1", terminal: "helper-9", pinMode: "terminal", mainSpaceId: "s1", mainTerminal: "term-1",
  }), SPLIT_SLOT_PREFIX + "2");
  assert.equal(findOwnerOnScreen(tree, {
    spaceId: "s1", terminal: "term-inactive", pinMode: "terminal", mainSpaceId: "s1", mainTerminal: "term-1",
  }), null);
});

test("moveOrSwapSplit can reposition main beside an existing slot in 2- and 3-slot trees", () => {
  const two = splitWorkspace(baseLayout(), {
    targetId: "main", direction: "right", spaceId: "s2", tabId: "t2", terminal: "term-2",
  });
  const flipped = moveOrSwapSplit(two, {
    sourceId: "main", targetId: SPLIT_SLOT_PREFIX + "1", zone: "right",
  });
  assert.deepEqual(
    findNode(flipped, SPLIT_ROOT_ID).children.map(c => c.id),
    [SPLIT_SLOT_PREFIX + "1", "main"],
  );

  const three = splitWorkspace(two, {
    targetId: SPLIT_SLOT_PREFIX + "1", direction: "bottom", spaceId: "s3", tabId: "t3", terminal: "term-3",
  });
  const movedMain = moveOrSwapSplit(three, {
    sourceId: "main", targetId: SPLIT_SLOT_PREFIX + "2", zone: "left",
  });
  assert.equal(findNode(movedMain, SPLIT_ROOT_ID).type, "column");
  assert.equal(findNode(movedMain, SPLIT_ROOT_ID).children[0].id, SPLIT_SLOT_PREFIX + "1");
  assert.deepEqual(
    findNode(movedMain, SPLIT_ROOT_ID).children[1].children.map(c => c.id),
    ["main", SPLIT_SLOT_PREFIX + "2"],
  );
  assert.ok(findNode(movedMain, "main"));
});

test("collectResizableDividers, isNearLayoutDivider, and layoutSizeSignature guard divider resizes", () => {
  const layout = baseLayout({ panelHidden: false });
  layout.children[0].resizable = false;
  layout.children[0].children = [{
    id: "sidebar-lists",
    type: "column",
    divider: { width: 1, color: "border" },
    children: [
      { id: "spaces", type: "block", size: { weight: 1 } },
      { id: "agents", type: "block", size: { weight: 1 } },
    ],
  }];
  let tree = splitWorkspace(layout, {
    targetId: "main", direction: "right", spaceId: "s2", tabId: "t2", terminal: "term-2",
  });
  tree = splitWorkspace(tree, {
    targetId: SPLIT_SLOT_PREFIX + "1", direction: "bottom", spaceId: "s3", tabId: "t3", terminal: "term-3",
  });

  // Viewport 1301x836 at zoom 1: sidebar 300px, divider at x=300.5, sheet=1000px (panel=368px, divider=1px -> splitRoot=631px).
  const divs = collectResizableDividers(tree, 1301, 836, 1);
  assert.ok(divs.some(d => d.axis === "vertical" && Math.abs(d.x - 300.5) < 0.1));
  assert.ok(divs.some(d => d.axis === "vertical" && Math.abs(d.x - 616.5) < 0.1)); // main <-> right column
  assert.ok(divs.some(d => d.axis === "horizontal" && Math.abs(d.y - 436) < 0.1)); // slot-1 <-> slot-2
  assert.ok(divs.some(d => d.axis === "vertical" && Math.abs(d.x - 932.5) < 0.1)); // splitRoot <-> panel
  assert.ok(divs.some(d => d.axis === "horizontal" && Math.abs(d.y - 418) < 0.1)); // spaces <-> agents
  // Non-resizable tab bar boundary (y=36) and split header boundary (y=66) are NOT dividers.
  assert.ok(!divs.some(d => d.axis === "horizontal" && Math.abs(d.y - 36) < 1));
  assert.ok(!divs.some(d => d.axis === "horizontal" && Math.abs(d.y - 66) < 1));

  assert.equal(isNearLayoutDivider(tree, { x: 617, y: 100 }, 1301, 836, 1, 9), true);
  assert.equal(isNearLayoutDivider(tree, { x: 750, y: 438 }, 1301, 836, 1, 9), true);
  assert.equal(isNearLayoutDivider(tree, { x: 300, y: 200 }, 1301, 836, 1, 9), true);
  assert.equal(isNearLayoutDivider(tree, { x: 100, y: 418 }, 1301, 836, 1, 9), true);
  assert.equal(isNearLayoutDivider(tree, { x: 750, y: 51 }, 1301, 836, 1, 9), false); // interior of split header
  assert.equal(isNearLayoutDivider(tree, { x: 120, y: 120 }, 1301, 836, 1, 9), false); // interior of spaces list

  // Hidden panel boundary should not count as a divider.
  const hiddenPanel = baseLayout({ panelHidden: true });
  assert.equal(isNearLayoutDivider(hiddenPanel, { x: 932, y: 400 }, 1301, 836, 1, 9), false);

  // Zoom scales coordinates and tolerance.
  assert.equal(isNearLayoutDivider(baseLayout(), { x: 375.5, y: 300 }, 1301, 836, 1.25, 9), true);

  // Signature detects size/weight/hidden changes and ignores identical trees.
  const sig1 = layoutSizeSignature(tree);
  assert.equal(layoutSizeSignature(structuredClone(tree)), sig1);
  findNode(tree, "main").size = { weight: 2 };
  assert.notEqual(layoutSizeSignature(tree), sig1);
});
