// Pure layout tree and geometry helpers for multi-workspace splits.
// No `herdr` or `gpui-kit` imports so Node.js tests can import directly.

export const SPLIT_ROOT_ID = "vc-split-root";
export const SPLIT_NODE_PREFIX = "vc-split-node-";
export const SPLIT_SLOT_PREFIX = "vc-split-slot-";
export const SPLIT_HEAD_PREFIX = "vc-split-head-";
export const SPLIT_TERM_PREFIX = "vc-split-term-";
export const SPLIT_HEADER_PX = 30;
export const SASH = {
  width: 1,
  color: "border",
  hover: "#9566ff",
  active: "#03edf9",
};

const DROP_DIRECTIONS = new Set(["left", "right", "top", "bottom"]);
const DEFAULT_SLOT_MIN = 140;

export function clone(value) {
  return value === undefined ? undefined : JSON.parse(JSON.stringify(value));
}

export function findNode(node, id) {
  if (!node || typeof node !== "object") return undefined;
  if (node.id === id) return node;
  for (const child of node.children ?? []) {
    const match = findNode(child, id);
    if (match) return match;
  }
  return undefined;
}

export function findNodeWithParent(node, id, parent = null, index = -1) {
  if (!node || typeof node !== "object") return null;
  if (node.id === id) return { node, parent, index };
  const children = node.children;
  if (!Array.isArray(children)) return null;
  for (let i = 0; i < children.length; i++) {
    const found = findNodeWithParent(children[i], id, node, i);
    if (found) return found;
  }
  return null;
}

export function isSplitSlot(node) {
  return Boolean(
    node && typeof node === "object" && typeof node.id === "string"
    && node.id.startsWith(SPLIT_SLOT_PREFIX),
  );
}

export function isSplitContainer(node) {
  return Boolean(
    node && typeof node === "object" && typeof node.id === "string"
    && (node.id === SPLIT_ROOT_ID || node.id.startsWith(SPLIT_NODE_PREFIX))
    && (node.type === "row" || node.type === "column"),
  );
}

export function isWorkspaceLeaf(node) {
  return Boolean(node && (node.id === "main" || isSplitSlot(node)));
}

export function getSlotMeta(slotNode) {
  if (!isSplitSlot(slotNode)) return null;
  const header = (slotNode.children ?? []).find(
    c => typeof c?.id === "string" && c.id.startsWith(SPLIT_HEAD_PREFIX),
  );
  const body = (slotNode.children ?? []).find(
    c => typeof c?.id === "string" && c.id.startsWith(SPLIT_TERM_PREFIX),
  );
  const hp = header?.content?.props;
  if (!hp?.slot) return null;
  return {
    slot: hp.slot,
    space: hp.space ?? null,
    tab: hp.tab ?? null,
    pinMode: hp.pinMode === "terminal" ? "terminal" : "workspace",
    terminal: typeof body?.content?.terminal === "string"
      ? body.content.terminal
      : (hp.terminal ?? null),
    wallpaper: body?.background && typeof body.background === "object" && body.background.image
      ? clone(body.background)
      : null,
  };
}

export function listSplitSlots(tree) {
  const out = [];
  const walk = node => {
    if (!node || typeof node !== "object") return;
    if (isSplitSlot(node)) {
      const meta = getSlotMeta(node);
      if (meta) out.push({ id: node.id, ...meta });
      return;
    }
    for (const child of node.children ?? []) walk(child);
  };
  walk(tree);
  return out;
}

export function findSlotBySpace(tree, spaceId) {
  if (!tree || !spaceId) return null;
  return listSplitSlots(tree).find(s => s.pinMode !== "terminal" && s.space === spaceId) ?? null;
}

export function findSlotByTerminal(tree, terminal) {
  if (!tree || !terminal) return null;
  return listSplitSlots(tree).find(s => s.terminal === terminal) ?? null;
}

export function findOwnerOnScreen(
  tree,
  { spaceId = null, terminal = null, pinMode = "workspace", mainSpaceId = null, mainTerminal = null } = {},
) {
  if (pinMode === "terminal") {
    if (terminal && mainTerminal && terminal === mainTerminal) return "main";
    if (terminal) return findSlotByTerminal(tree, terminal)?.id ?? null;
    return null;
  }
  if (spaceId && mainSpaceId && spaceId === mainSpaceId) return "main";
  if (spaceId) return findSlotBySpace(tree, spaceId)?.id ?? null;
  if (terminal) {
    if (mainTerminal && terminal === mainTerminal) return "main";
    return findSlotByTerminal(tree, terminal)?.id ?? null;
  }
  return null;
}

export function nextSplitId(tree, prefix) {
  const used = new Set();
  const walk = node => {
    if (!node || typeof node !== "object") return;
    if (typeof node.id === "string" && node.id.startsWith(prefix)) {
      const tail = Number(node.id.slice(prefix.length));
      if (Number.isInteger(tail) && tail > 0) used.add(tail);
    }
    for (const child of node.children ?? []) walk(child);
  };
  walk(tree);
  let n = 1;
  while (used.has(n)) n++;
  return n;
}

function firstTerminalInTab(allPanes, tabId, excludeTerminal = null) {
  const candidates = allPanes.filter(p => p?.tab === tabId && typeof p.terminal === "string" && p.terminal);
  if (!candidates.length) return null;
  if (excludeTerminal) {
    const other = candidates.find(p => p.focused && p.terminal !== excludeTerminal)
      ?? candidates.find(p => p.terminal !== excludeTerminal);
    if (other) return other;
  }
  return candidates.find(p => p.focused) ?? candidates[0];
}

export function pickTerminalForSpace(space, allPanes = [], preferredTabId = null, excludeTerminal = null) {
  if (!space) return { spaceId: null, tabId: null, terminal: null };
  const tabs = Array.isArray(space.tabs) ? space.tabs : [];
  if (!tabs.length) return { spaceId: space.id, tabId: null, terminal: null };

  const chosen = (preferredTabId && tabs.find(t => t.id === preferredTabId))
    ?? tabs.find(t => t.active)
    ?? tabs[0];

  if (!preferredTabId && excludeTerminal) {
    const chosenPane = firstTerminalInTab(allPanes, chosen.id, null);
    if (!chosenPane || chosenPane.terminal === excludeTerminal) {
      for (const tab of tabs) {
        if (tab.id === chosen.id) continue;
        const alt = firstTerminalInTab(allPanes, tab.id, excludeTerminal);
        if (alt) return { spaceId: space.id, tabId: tab.id, terminal: alt.terminal };
      }
    }
  }

  const pane = firstTerminalInTab(allPanes, chosen.id, preferredTabId ? null : excludeTerminal);
  if (pane) return { spaceId: space.id, tabId: chosen.id, terminal: pane.terminal };

  for (const tab of tabs) {
    if (tab.id === chosen.id) continue;
    const alt = firstTerminalInTab(allPanes, tab.id, null);
    if (alt) return { spaceId: space.id, tabId: tab.id, terminal: alt.terminal };
  }
  return { spaceId: space.id, tabId: chosen.id, terminal: null };
}

export function makeSplitSlot({
  slotId, spaceId, tabId = null, terminal = null, pinMode = "workspace", wallpaper = null, weight = 1,
}) {
  const id = String(slotId);
  const mode = pinMode === "terminal" ? "terminal" : "workspace";
  const bg = wallpaper && typeof wallpaper === "object" && wallpaper.image ? clone(wallpaper) : "background";
  return {
    id: SPLIT_SLOT_PREFIX + id,
    type: "column",
    size: { weight: positiveWeight(weight) },
    min: DEFAULT_SLOT_MIN,
    resizable: false,
    background: "background",
    children: [
      {
        id: SPLIT_HEAD_PREFIX + id,
        type: "block",
        size: { px: SPLIT_HEADER_PX },
        content: {
          mod: "vc-split",
          props: {
            role: "header",
            slot: id,
            space: spaceId,
            tab: tabId,
            pinMode: mode,
            terminal,
          },
        },
      },
      {
        id: SPLIT_TERM_PREFIX + id,
        type: "block",
        size: { weight: 1 },
        background: bg,
        content: terminal
          ? { terminal }
          : {
              mod: "vc-split",
              props: {
                role: "empty",
                slot: id,
                space: spaceId,
              },
            },
      },
    ],
  };
}

function positiveWeight(value) {
  return Number.isFinite(value) && value > 0 ? value : 1;
}

export function preserveLiveWeights(diskTree, liveTree) {
  if (!diskTree || !liveTree) return;
  const walk = node => {
    if (!node || typeof node !== "object") return;
    if (node.id === "main" || (typeof node.id === "string" && (
      node.id === SPLIT_ROOT_ID
      || node.id.startsWith(SPLIT_NODE_PREFIX)
      || node.id.startsWith(SPLIT_SLOT_PREFIX)
    ))) {
      const live = findNode(liveTree, node.id);
      if (live?.size && Number.isFinite(live.size.weight) && live.size.weight > 0) {
        if (node.size && typeof node.size === "object") {
          node.size = { weight: live.size.weight };
        }
      }
    }
    for (const child of node.children ?? []) walk(child);
  };
  walk(diskTree);
}

function mainWallpaper(tree) {
  const main = findNode(tree, "main");
  return main?.background && typeof main.background === "object" && main.background.image
    ? clone(main.background)
    : null;
}

function collapseContainer(node) {
  if (!node || typeof node !== "object" || !Array.isArray(node.children)) return node;
  node.children = node.children.map(collapseContainer);
  if (isSplitContainer(node)) {
    if (node.children.length === 1) {
      const only = node.children[0];
      if (node.size) only.size = clone(node.size);
      return only;
    }
    // Flatten nested split containers sharing the same axis.
    const flattened = [];
    for (const child of node.children) {
      if (isSplitContainer(child) && child.type === node.type && Array.isArray(child.children)) {
        const parentW = positiveWeight(child.size?.weight);
        const total = child.children.reduce((sum, g) => sum + positiveWeight(g.size?.weight), 0) || 1;
        for (const grand of child.children) {
          grand.size = { weight: positiveWeight(grand.size?.weight) * (parentW / total) };
          flattened.push(grand);
        }
      } else {
        flattened.push(child);
      }
    }
    node.children = flattened;
    node.divider = clone(SASH);
  }
  return node;
}

export function normalizeSplitRoot(tree) {
  const sheet = findNode(tree, "sheet");
  if (!sheet || !Array.isArray(sheet.children) || !sheet.children.length) return tree;
  const idx = sheet.children.findIndex(
    c => c?.id === "main" || c?.id === SPLIT_ROOT_ID || isSplitContainer(c) || isSplitSlot(c),
  );
  if (idx < 0) return tree;
  const normalized = collapseContainer(sheet.children[idx]);
  if (normalized.id === "main") {
    delete normalized.size;
  } else if (isSplitContainer(normalized)) {
    normalized.id = SPLIT_ROOT_ID;
    normalized.size = { weight: 1 };
    normalized.divider = clone(SASH);
  }
  sheet.children[idx] = normalized;
  return tree;
}

function insertBeside(tree, targetId, nodeToInsert, direction) {
  if (!DROP_DIRECTIONS.has(direction)) return false;
  const found = findNodeWithParent(tree, targetId);
  if (!found || !found.parent || !Array.isArray(found.parent.children)) return false;
  const { node: target, parent, index } = found;
  const axis = direction === "left" || direction === "right" ? "row" : "column";
  const before = direction === "left" || direction === "top";
  const targetWeight = positiveWeight(target.size?.weight);

  if (isSplitContainer(parent) && parent.type === axis) {
    const half = targetWeight / 2;
    target.size = { weight: half };
    nodeToInsert.size = { weight: half };
    parent.children.splice(before ? index : index + 1, 0, nodeToInsert);
    return true;
  }

  const wrapperId = parent.id === "sheet" && !findNode(tree, SPLIT_ROOT_ID)
    ? SPLIT_ROOT_ID
    : SPLIT_NODE_PREFIX + nextSplitId(tree, SPLIT_NODE_PREFIX);
  const existingSize = parent.id === "sheet" ? { weight: 1 } : clone(target.size ?? { weight: 1 });
  target.size = { weight: 1 };
  nodeToInsert.size = { weight: 1 };
  const pair = before ? [nodeToInsert, target] : [target, nodeToInsert];
  parent.children[index] = {
    id: wrapperId,
    type: axis,
    size: existingSize,
    divider: clone(SASH),
    children: pair,
  };
  return true;
}

export function splitWorkspace(
  tree,
  { targetId = "main", direction = "right", spaceId = null, tabId = null, terminal = null, pinMode = "workspace", liveTree = null },
) {
  if (!tree || (!spaceId && !terminal) || !DROP_DIRECTIONS.has(direction)) return null;
  const next = clone(tree);
  if (liveTree) preserveLiveWeights(next, liveTree);
  if (!findNode(next, targetId)) return null;
  const slotId = String(nextSplitId(next, SPLIT_SLOT_PREFIX));
  const slotNode = makeSplitSlot({
    slotId,
    spaceId,
    tabId,
    terminal,
    pinMode,
    wallpaper: mainWallpaper(next),
    weight: 1,
  });
  if (!insertBeside(next, targetId, slotNode, direction)) return null;
  return normalizeSplitRoot(next);
}

export function replaceSplitSlot(
  tree,
  { slotId, spaceId = null, tabId = null, terminal = null, pinMode = "workspace", liveTree = null },
) {
  if (!tree || slotId == null || (!spaceId && !terminal)) return null;
  const next = clone(tree);
  if (liveTree) preserveLiveWeights(next, liveTree);
  const slotNode = findNode(next, SPLIT_SLOT_PREFIX + String(slotId));
  if (!slotNode || !Array.isArray(slotNode.children)) return null;
  const header = slotNode.children.find(c => c?.id === SPLIT_HEAD_PREFIX + String(slotId));
  const body = slotNode.children.find(c => c?.id === SPLIT_TERM_PREFIX + String(slotId));
  if (!header || !body) return null;
  header.content = {
    mod: "vc-split",
    props: {
      role: "header",
      slot: String(slotId),
      space: spaceId,
      tab: tabId,
      pinMode: pinMode === "terminal" ? "terminal" : "workspace",
      terminal,
    },
  };
  body.content = terminal
    ? { terminal }
    : {
        mod: "vc-split",
        props: {
          role: "empty",
          slot: String(slotId),
          space: spaceId,
        },
      };
  return next;
}

function removeNode(tree, id) {
  const found = findNodeWithParent(tree, id);
  if (!found || !found.parent || !Array.isArray(found.parent.children)) return null;
  const [removed] = found.parent.children.splice(found.index, 1);
  return removed;
}

export function moveOrSwapSplit(tree, { sourceId = null, sourceSlotId = null, targetId, zone, liveTree = null }) {
  const resolvedSourceId = sourceId ?? (sourceSlotId != null ? SPLIT_SLOT_PREFIX + String(sourceSlotId) : null);
  if (!tree || !resolvedSourceId || !targetId) return null;
  if (resolvedSourceId === targetId) return null;
  const next = clone(tree);
  if (liveTree) preserveLiveWeights(next, liveTree);
  const sourceFound = findNodeWithParent(next, resolvedSourceId);
  const targetFound = findNodeWithParent(next, targetId);
  if (!sourceFound || !targetFound) return null;

  if (zone === "center") {
    if (!isSplitSlot(sourceFound.node) || !isSplitSlot(targetFound.node)) return null;
    const sourceSize = clone(sourceFound.node.size);
    const targetSize = clone(targetFound.node.size);
    sourceFound.parent.children[sourceFound.index] = targetFound.node;
    targetFound.parent.children[targetFound.index] = sourceFound.node;
    if (targetSize) targetFound.node.size = sourceSize;
    else delete targetFound.node.size;
    if (sourceSize) sourceFound.node.size = targetSize;
    else delete sourceFound.node.size;
    return normalizeSplitRoot(next);
  }

  if (!DROP_DIRECTIONS.has(zone)) return null;
  const removed = removeNode(next, resolvedSourceId);
  if (!removed) return null;
  normalizeSplitRoot(next);
  if (!insertBeside(next, targetId, removed, zone)) return null;
  return normalizeSplitRoot(next);
}

export function closeSplitSlot(tree, { slotId, liveTree = null }) {
  if (!tree || slotId == null) return null;
  const next = clone(tree);
  if (liveTree) preserveLiveWeights(next, liveTree);
  if (!removeNode(next, SPLIT_SLOT_PREFIX + String(slotId))) return null;
  return normalizeSplitRoot(next);
}

export function closeAllSplits(tree) {
  if (!tree) return null;
  const next = clone(tree);
  const sheet = findNode(next, "sheet");
  const main = findNode(next, "main");
  if (!sheet || !Array.isArray(sheet.children) || !main) return null;
  const idx = sheet.children.findIndex(
    c => c?.id === SPLIT_ROOT_ID || isSplitContainer(c),
  );
  if (idx < 0) return next;
  delete main.size;
  sheet.children[idx] = main;
  return next;
}

function normalizePadding(padding, zoom) {
  if (typeof padding === "number" && Number.isFinite(padding)) {
    const p = padding * zoom;
    return [p, p, p, p];
  }
  if (Array.isArray(padding) && padding.length === 2) {
    const v = (Number(padding[0]) || 0) * zoom;
    const h = (Number(padding[1]) || 0) * zoom;
    return [v, h, v, h];
  }
  if (Array.isArray(padding) && padding.length === 4) {
    return padding.map(n => (Number(n) || 0) * zoom);
  }
  return [0, 0, 0, 0];
}

function allocateChildren(children, available, zoom) {
  const sizes = new Array(children.length).fill(0);
  const flex = [];
  let fixedTotal = 0;

  for (let i = 0; i < children.length; i++) {
    const child = children[i];
    if (child.size && Number.isFinite(child.size.px)) {
      let px = child.size.px * zoom;
      if (Number.isFinite(child.min)) px = Math.max(px, child.min * zoom);
      if (Number.isFinite(child.max)) px = Math.min(px, child.max * zoom);
      sizes[i] = Math.max(0, px);
      fixedTotal += sizes[i];
    } else {
      flex.push(i);
    }
  }

  let remaining = Math.max(0, available - fixedTotal);
  const open = new Set(flex);
  while (open.size > 0) {
    let totalWeight = 0;
    for (const i of open) totalWeight += positiveWeight(children[i].size?.weight);
    if (totalWeight <= 0) totalWeight = open.size;
    let clamped = false;
    for (const i of [...open]) {
      const child = children[i];
      const w = positiveWeight(child.size?.weight);
      const share = remaining * (w / totalWeight);
      const min = Number.isFinite(child.min) ? child.min * zoom : 0;
      const max = Number.isFinite(child.max) ? child.max * zoom : Infinity;
      if (share < min) {
        sizes[i] = min;
        remaining = Math.max(0, remaining - min);
        open.delete(i);
        clamped = true;
      } else if (share > max) {
        sizes[i] = max;
        remaining = Math.max(0, remaining - max);
        open.delete(i);
        clamped = true;
      }
    }
    if (!clamped) {
      let totalW = 0;
      for (const i of open) totalW += positiveWeight(children[i].size?.weight);
      for (const i of open) {
        const w = positiveWeight(children[i].size?.weight);
        sizes[i] = remaining * (w / totalW);
      }
      break;
    }
  }
  return sizes;
}

export function computeWorkspaceRects(root, viewportWidth, viewportHeight, zoom = 1) {
  const workspaces = {};
  let sidebar = null;
  let sheet = null;
  const k = Number.isFinite(zoom) && zoom > 0 ? zoom : 1;

  const walk = (node, rect) => {
    if (!node || typeof node !== "object" || node.hidden) return;
    if (node.id === "sidebar") sidebar = { ...rect };
    if (node.id === "sheet") sheet = { ...rect };
    if (isWorkspaceLeaf(node)) {
      workspaces[node.id] = { ...rect };
      return;
    }
    if (node.type !== "row" && node.type !== "column") return;
    const children = (node.children ?? []).filter(c => c && !c.hidden);
    if (!children.length) return;
    const [pt, pr, pb, pl] = normalizePadding(node.padding, k);
    const ix = rect.x + pl;
    const iy = rect.y + pt;
    const iw = Math.max(0, rect.width - pl - pr);
    const ih = Math.max(0, rect.height - pt - pb);
    const divider = Number(node.divider?.width) > 0 ? Number(node.divider.width) * k : 0;
    const gap = Number(node.gap) > 0 ? Number(node.gap) * k : 0;
    const sep = divider + gap;
    const isRow = node.type === "row";
    const available = Math.max(0, (isRow ? iw : ih) - sep * Math.max(0, children.length - 1));
    const sizes = allocateChildren(children, available, k);
    let cursor = isRow ? ix : iy;
    for (let i = 0; i < children.length; i++) {
      const childRect = isRow
        ? { x: cursor, y: iy, width: sizes[i], height: ih }
        : { x: ix, y: cursor, width: iw, height: sizes[i] };
      walk(children[i], childRect);
      cursor += sizes[i] + sep;
    }
  };

  if (root && viewportWidth > 0 && viewportHeight > 0) {
    walk(root, { x: 0, y: 0, width: viewportWidth, height: viewportHeight });
  }
  return { workspaces, sidebar, sheet };
}

export function detectDropZone(rect, point) {
  if (!rect || !point || rect.width <= 0 || rect.height <= 0) return null;
  const rx = (point.x - rect.x) / rect.width;
  const ry = (point.y - rect.y) / rect.height;
  if (rx < 0 || rx > 1 || ry < 0 || ry > 1) return null;
  if (rx >= 0.30 && rx <= 0.70 && ry >= 0.30 && ry <= 0.70) return "center";
  const distances = [
    ["left", rx],
    ["right", 1 - rx],
    ["top", ry],
    ["bottom", 1 - ry],
  ];
  distances.sort((a, b) => a[1] - b[1]);
  return distances[0][0];
}

export function previewRectForZone(rect, zone) {
  if (!rect || !zone) return null;
  if (zone === "left") return { x: rect.x, y: rect.y, width: rect.width / 2, height: rect.height };
  if (zone === "right") return { x: rect.x + rect.width / 2, y: rect.y, width: rect.width / 2, height: rect.height };
  if (zone === "top") return { x: rect.x, y: rect.y, width: rect.width, height: rect.height / 2 };
  if (zone === "bottom") return { x: rect.x, y: rect.y + rect.height / 2, width: rect.width, height: rect.height / 2 };
  return { ...rect };
}

export function collectResizableDividers(root, viewportWidth, viewportHeight, zoom = 1) {
  const dividers = [];
  const k = Number.isFinite(zoom) && zoom > 0 ? zoom : 1;

  const walk = (node, rect) => {
    if (!node || typeof node !== "object" || node.hidden) return;
    if (node.type !== "row" && node.type !== "column") return;
    const children = (node.children ?? []).filter(c => c && !c.hidden);
    if (!children.length) return;
    const [pt, pr, pb, pl] = normalizePadding(node.padding, k);
    const ix = rect.x + pl;
    const iy = rect.y + pt;
    const iw = Math.max(0, rect.width - pl - pr);
    const ih = Math.max(0, rect.height - pt - pb);
    const divider = Number(node.divider?.width) > 0 ? Number(node.divider.width) * k : 0;
    const gap = Number(node.gap) > 0 ? Number(node.gap) * k : 0;
    const sep = divider + gap;
    const isRow = node.type === "row";
    const available = Math.max(0, (isRow ? iw : ih) - sep * Math.max(0, children.length - 1));
    const sizes = allocateChildren(children, available, k);
    let cursor = isRow ? ix : iy;
    for (let i = 0; i < children.length; i++) {
      const childRect = isRow
        ? { x: cursor, y: iy, width: sizes[i], height: ih }
        : { x: ix, y: cursor, width: iw, height: sizes[i] };
      walk(children[i], childRect);
      if (i < children.length - 1 && node.resizable !== false) {
        const edge = cursor + sizes[i] + sep / 2;
        dividers.push(
          isRow
            ? { axis: "vertical", x: edge, y1: iy, y2: iy + ih }
            : { axis: "horizontal", y: edge, x1: ix, x2: ix + iw },
        );
      }
      cursor += sizes[i] + sep;
    }
  };

  if (root && viewportWidth > 0 && viewportHeight > 0) {
    walk(root, { x: 0, y: 0, width: viewportWidth, height: viewportHeight });
  }
  return dividers;
}

export function isNearLayoutDivider(root, point, viewportWidth, viewportHeight, zoom = 1, marginPx = 9) {
  if (!root || !point || viewportWidth <= 0 || viewportHeight <= 0) return false;
  const k = Number.isFinite(zoom) && zoom > 0 ? zoom : 1;
  const tol = marginPx * k;
  for (const d of collectResizableDividers(root, viewportWidth, viewportHeight, k)) {
    if (d.axis === "vertical") {
      if (Math.abs(point.x - d.x) <= tol && point.y >= d.y1 - tol && point.y <= d.y2 + tol) return true;
    } else if (Math.abs(point.y - d.y) <= tol && point.x >= d.x1 - tol && point.x <= d.x2 + tol) {
      return true;
    }
  }
  return false;
}

export function layoutSizeSignature(root) {
  const entries = [];
  const walk = node => {
    if (!node || typeof node !== "object") return;
    if (typeof node.id === "string") {
      entries.push([
        node.id,
        node.hidden ? 1 : 0,
        Number.isFinite(node.size?.px) ? node.size.px : null,
        Number.isFinite(node.size?.weight) ? node.size.weight : null,
      ]);
    }
    for (const child of node.children ?? []) walk(child);
  };
  walk(root);
  return JSON.stringify(entries);
}

export function hitTestWorkspace(workspaces, point) {
  if (!workspaces || !point) return null;
  for (const [targetId, rect] of Object.entries(workspaces)) {
    const zone = detectDropZone(rect, point);
    if (zone) {
      return {
        targetId,
        targetRect: rect,
        zone,
        previewRect: previewRectForZone(rect, zone),
      };
    }
  }
  return null;
}
