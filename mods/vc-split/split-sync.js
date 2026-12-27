import { appHome, focused, layout, notify, panes, readTextFile, run, shared, spaces, writeTextFile } from "herdr";
import {
  SPLIT_SLOT_PREFIX,
  closeAllSplits,
  closeSplitSlot,
  findNode,
  findOwnerOnScreen,
  getSlotMeta,
  moveOrSwapSplit,
  pickTerminalForSpace,
  replaceSplitSlot,
  splitWorkspace,
} from "./split-model.js";

function layoutSides() {
  return shared("layout") === "vc-right"
    ? { active: "vc-right", order: ["left", "right"] }
    : { active: "vc-left", order: ["right", "left"] };
}

export async function mutateSplitLayout(mutator) {
  const { active, order } = layoutSides();
  let changed = false;
  for (const side of order) {
    const name = "vc-" + side;
    const file = appHome() + "/layouts/" + name + ".json";
    for (let attempt = 0; ; attempt++) {
      const source = await readTextFile(file);
      if (!source) break;
      const tree = JSON.parse(source);
      const liveTree = name === active ? layout() : null;
      const next = mutator(tree, liveTree, name);
      if (!next) break;
      const serialized = JSON.stringify(next, null, 2) + "\n";
      if (serialized === source) break;
      try {
        await writeTextFile(file, serialized, source);
        changed = true;
        break;
      } catch (error) {
        if (attempt || await readTextFile(file) === source) throw error;
      }
    }
  }
  return changed;
}

function mainCurrentTerminal(mainSpace, allPanes) {
  const mainTab = mainSpace?.tabs?.find(t => t.active) ?? mainSpace?.tabs?.[0];
  if (!mainTab) return { tabId: null, terminal: null };
  const tabPanes = allPanes.filter(p => p.tab === mainTab.id && p.terminal);
  const f = focused();
  const focusedInTab = f?.terminal && tabPanes.some(p => p.terminal === f.terminal)
    ? f.terminal
    : null;
  const pick = focusedInTab ?? tabPanes.find(p => p.focused)?.terminal ?? tabPanes[0]?.terminal ?? null;
  return { tabId: mainTab.id, terminal: pick };
}

export function mainContext(allSpaces = spaces(), allPanes = panes()) {
  const mainSpace = allSpaces.find(s => s.active) ?? null;
  const mainInfo = mainSpace ? mainCurrentTerminal(mainSpace, allPanes) : { tabId: null, terminal: null };
  return {
    mainSpace,
    mainSpaceId: mainSpace?.id ?? null,
    mainTabId: mainInfo.tabId,
    mainTerminal: mainInfo.terminal,
  };
}

export function findVisibleOwner({ spaceId = null, terminal = null, pinMode = "workspace" } = {}) {
  const ctx = mainContext();
  return findOwnerOnScreen(layout(), {
    spaceId,
    terminal,
    pinMode,
    mainSpaceId: ctx.mainSpaceId,
    mainTerminal: ctx.mainTerminal,
  });
}

export async function splitSpaceAt({
  targetId = "main", direction = "right", spaceId = null, tabId = null, terminal = null, pinMode = "workspace",
}) {
  const allSpaces = spaces();
  const allPanes = panes();
  const ctx = mainContext(allSpaces, allPanes);
  const root = layout();
  let resolvedSpaceId = spaceId;
  let resolvedTabId = tabId;
  let resolvedTerminal = terminal;
  if (resolvedTerminal) {
    const pane = allPanes.find(p => p.terminal === resolvedTerminal);
    if (!resolvedTabId && pane?.tab) resolvedTabId = pane.tab;
    if (!resolvedSpaceId && resolvedTabId) {
      resolvedSpaceId = allSpaces.find(s => s.tabs?.some(t => t.id === resolvedTabId))?.id ?? null;
    }
  } else {
    const space = allSpaces.find(s => s.id === resolvedSpaceId);
    if (!space) return false;
    const picked = pickTerminalForSpace(space, allPanes, resolvedTabId, null);
    resolvedSpaceId = picked.spaceId;
    resolvedTabId = picked.tabId;
    resolvedTerminal = picked.terminal;
  }

  const resolvedMode = pinMode === "terminal" ? "terminal" : "workspace";
  const owner = findOwnerOnScreen(root, {
    spaceId: resolvedSpaceId,
    terminal: resolvedTerminal,
    pinMode: resolvedMode,
    mainSpaceId: ctx.mainSpaceId,
    mainTerminal: ctx.mainTerminal,
  });

  if (owner === "main") {
    if (targetId !== "main" && findNode(root, targetId)) {
      const changed = await mutateSplitLayout((tree, liveTree) => moveOrSwapSplit(tree, {
        sourceId: "main",
        targetId: findNode(tree, targetId) ? targetId : "main",
        zone: direction,
        liveTree,
      }));
      if (resolvedTabId && resolvedTabId !== ctx.mainTabId) {
        run("tab.select", { id: resolvedTabId });
      }
      return changed;
    }
    notify({
      title: "工作区已在当前屏幕显示",
      body: "请拖拽其他工作区进行分屏，或拖拽到其他分屏区域调整位置。",
      level: "info",
    });
    return false;
  }

  if (owner && owner.startsWith(SPLIT_SLOT_PREFIX)) {
    const existingSlotId = owner.slice(SPLIT_SLOT_PREFIX.length);
    const changed = await mutateSplitLayout((tree, liveTree) => {
      let updated = replaceSplitSlot(tree, {
        slotId: existingSlotId,
        spaceId: resolvedSpaceId,
        tabId: resolvedTabId,
        terminal: resolvedTerminal,
        pinMode: resolvedMode,
        liveTree,
      });
      if (!updated) return null;
      if (targetId !== owner && findNode(updated, targetId)) {
        updated = moveOrSwapSplit(updated, {
          sourceSlotId: existingSlotId,
          targetId,
          zone: direction,
        }) ?? updated;
      }
      return updated;
    });
    if (targetId === owner && resolvedTerminal) {
      run("pane.focus", { terminal: resolvedTerminal });
    }
    return changed;
  }

  return mutateSplitLayout((tree, liveTree) => {
    const resolvedTarget = findNode(tree, targetId) ? targetId : "main";
    return splitWorkspace(tree, {
      targetId: resolvedTarget,
      direction,
      spaceId: resolvedSpaceId,
      tabId: resolvedTabId,
      terminal: resolvedTerminal,
      pinMode: resolvedMode,
      liveTree,
    });
  });
}

export async function replaceSlotWithSpace({
  slotId, spaceId = null, tabId = null, terminal = null, pinMode = "workspace",
}) {
  const allSpaces = spaces();
  const allPanes = panes();
  const ctx = mainContext(allSpaces, allPanes);
  const space = spaceId ? allSpaces.find(s => s.id === spaceId) : null;
  let resolvedTab = tabId;
  let resolvedTerminal = terminal;
  if (!resolvedTerminal && space) {
    const picked = pickTerminalForSpace(space, allPanes, tabId);
    resolvedTab = picked.tabId;
    resolvedTerminal = picked.terminal;
  }
  const resolvedMode = pinMode === "terminal" ? "terminal" : "workspace";
  const selfId = SPLIT_SLOT_PREFIX + String(slotId);
  const owner = findOwnerOnScreen(layout(), {
    spaceId,
    terminal: resolvedTerminal,
    pinMode: resolvedMode,
    mainSpaceId: ctx.mainSpaceId,
    mainTerminal: ctx.mainTerminal,
  });
  if (owner === "main") {
    return swapSlotWithMain({ slotId });
  }
  if (owner && owner !== selfId && owner.startsWith(SPLIT_SLOT_PREFIX)) {
    const otherSlotId = owner.slice(SPLIT_SLOT_PREFIX.length);
    return mutateSplitLayout((tree, liveTree) => {
      const updated = replaceSplitSlot(tree, {
        slotId: otherSlotId,
        spaceId,
        tabId: resolvedTab,
        terminal: resolvedTerminal,
        pinMode: resolvedMode,
        liveTree,
      });
      if (!updated) return null;
      return moveOrSwapSplit(updated, {
        sourceSlotId: otherSlotId,
        targetId: selfId,
        zone: "center",
      }) ?? updated;
    });
  }
  return mutateSplitLayout((tree, liveTree) => replaceSplitSlot(tree, {
    slotId,
    spaceId,
    tabId: resolvedTab,
    terminal: resolvedTerminal,
    pinMode: resolvedMode,
    liveTree,
  }));
}

export async function swapSlotWithMain({ slotId }) {
  const root = layout();
  const slotNode = findNode(root, SPLIT_SLOT_PREFIX + String(slotId));
  const meta = getSlotMeta(slotNode);
  const allSpaces = spaces();
  const mainInfo = mainContext(allSpaces, panes());
  if (!meta?.space || !mainInfo.mainSpace) return false;
  const changed = await mutateSplitLayout((tree, liveTree) => replaceSplitSlot(tree, {
    slotId,
    spaceId: mainInfo.mainSpaceId,
    tabId: mainInfo.mainTabId,
    terminal: mainInfo.mainTerminal,
    pinMode: "workspace",
    liveTree,
  }));
  if (changed && allSpaces.some(s => s.id === meta.space)) {
    run("space.select", { id: meta.space });
    if (meta.tab) run("tab.select", { id: meta.tab });
  }
  return changed;
}

export function focusOrOpenInSplit({
  spaceId = null, tabId = null, terminal = null, pane = null, listed = true,
} = {}) {
  const pinMode = !pane && terminal && !listed ? "terminal" : "workspace";
  const owner = findVisibleOwner({ spaceId, terminal, pinMode });
  if (owner && owner.startsWith(SPLIT_SLOT_PREFIX)) {
    const meta = getSlotMeta(findNode(layout(), owner));
    if (terminal && meta?.terminal !== terminal) {
      replaceSlotWithSpace({
        slotId: meta.slot,
        spaceId: spaceId ?? meta.space,
        tabId: tabId ?? meta.tab,
        terminal,
        pinMode: meta.pinMode,
      }).catch(() => {});
    } else if (meta?.terminal) {
      run("pane.focus", { terminal: meta.terminal });
    }
    return true;
  }
  return false;
}

export async function moveOrSwapSlot({ sourceId = null, sourceSlotId = null, targetId, zone }) {
  if (zone === "center" && targetId === "main" && (sourceSlotId != null || sourceId?.startsWith(SPLIT_SLOT_PREFIX))) {
    return swapSlotWithMain({ slotId: sourceSlotId ?? sourceId.slice(SPLIT_SLOT_PREFIX.length) });
  }
  if (zone === "center" && sourceId === "main" && typeof targetId === "string" && targetId.startsWith(SPLIT_SLOT_PREFIX)) {
    return swapSlotWithMain({ slotId: targetId.slice(SPLIT_SLOT_PREFIX.length) });
  }
  return mutateSplitLayout((tree, liveTree) => moveOrSwapSplit(tree, {
    sourceId,
    sourceSlotId,
    targetId,
    zone,
    liveTree,
  }));
}

export async function closeWorkspaceSplit(slotId) {
  return mutateSplitLayout((tree, liveTree) => closeSplitSlot(tree, { slotId, liveTree }));
}

export async function closeAllWorkspaceSplits() {
  return mutateSplitLayout(tree => closeAllSplits(tree));
}
