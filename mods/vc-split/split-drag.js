import { closeOverlay, layout, notify, openOverlay, run, settings } from "herdr";
import {
  SPLIT_SLOT_PREFIX,
  computeWorkspaceRects,
  hitTestWorkspace,
  isNearLayoutDivider,
  layoutSizeSignature,
} from "./split-model.js";
import {
  findVisibleOwner,
  moveOrSwapSlot,
  replaceSlotWithSpace,
  splitSpaceAt,
  swapSlotWithMain,
} from "./split-sync.js";

const DRAG_THRESHOLD = 6;

export class SplitDragController {
  constructor() {
    this.active = null;
    this.target = null;
    this.previewId = null;
    this.previewKey = null;
  }

  begin(payload, startPos) {
    this.cancel();
    if ((!payload?.spaceId && !payload?.terminal) || !startPos) return false;
    const root = layout();
    const vp = globalThis.window?.viewport_size?.();
    const zoom = Number(settings()?.zoom) || 1;
    if (vp && vp.width > 0 && vp.height > 0 && isNearLayoutDivider(root, startPos, vp.width, vp.height, zoom, 9)) {
      return false;
    }
    this.active = {
      ...payload,
      startX: startPos.x,
      startY: startPos.y,
      dragged: false,
      startLayoutSig: layoutSizeSignature(root),
    };
    return true;
  }

  layoutResized() {
    return Boolean(this.active?.startLayoutSig && layoutSizeSignature(layout()) !== this.active.startLayoutSig);
  }

  clearPreview() {
    if (this.previewId) {
      const id = this.previewId;
      this.previewId = null;
      this.previewKey = null;
      closeOverlay(id);
    }
  }

  cancel() {
    this.clearPreview();
    this.active = null;
    this.target = null;
  }

  isActiveWorkspaceDrop() {
    return Boolean(this.active?.dragged && this.target);
  }

  ownerOf(payload) {
    if (!payload) return null;
    if (payload.kind === "slot") return SPLIT_SLOT_PREFIX + String(payload.slotId);
    return findVisibleOwner({
      spaceId: payload.spaceId ?? null,
      terminal: payload.terminal ?? null,
      pinMode: payload.pinMode ?? "workspace",
    });
  }

  computeHit(position) {
    const vp = globalThis.window?.viewport_size?.();
    if (!vp || vp.width <= 0 || vp.height <= 0 || !position) return null;
    const zoom = Number(settings()?.zoom) || 1;
    const rects = computeWorkspaceRects(layout(), vp.width, vp.height, zoom);
    const hit = hitTestWorkspace(rects.workspaces, position);
    if (!hit) return null;
    const owner = this.ownerOf(this.active);
    if (owner && hit.targetId === owner) return null;
    return { hit, zoom, owner };
  }

  move(e) {
    if (!this.active) return false;
    if (e?.pressed_button !== "left" || this.layoutResized()) {
      this.cancel();
      return false;
    }
    const pos = e.position;
    if (!pos) return false;
    if (!this.active.dragged) {
      const dx = pos.x - this.active.startX;
      const dy = pos.y - this.active.startY;
      if (dx * dx + dy * dy < DRAG_THRESHOLD * DRAG_THRESHOLD) return false;
      this.active.dragged = true;
    }
    const found = this.computeHit(pos);
    if (!found) {
      this.target = null;
      this.clearPreview();
      return false;
    }
    const { hit, zoom, owner } = found;
    this.target = hit;
    const key = `${hit.targetId}:${hit.zone}:${owner ?? ""}`;
    if (key !== this.previewKey) {
      this.clearPreview();
      this.previewKey = key;
      const r = hit.previewRect;
      this.previewId = openOverlay({
        mod: "vc-split",
        kind: "window",
        frame: "none",
        at: { x: Math.round(r.x), y: Math.round(r.y) },
        width: Math.max(24, r.width / zoom),
        height: Math.max(24, r.height / zoom),
        props: {
          role: "preview",
          zone: hit.zone,
          label: this.active.label || this.active.spaceId || this.active.terminal,
          targetIsMain: hit.targetId === "main",
          kind: this.active.kind,
          alreadyOpen: Boolean(owner),
          sourceIsMain: owner === "main",
        },
      });
    }
    return true;
  }

  end(e) {
    if (this.layoutResized()) {
      this.cancel();
      return false;
    }
    const active = this.active;
    let target = this.target;
    this.clearPreview();
    this.active = null;
    this.target = null;
    if (!active?.dragged) return false;
    if (!target && e?.position) {
      const vp = globalThis.window?.viewport_size?.();
      if (vp && vp.width > 0 && vp.height > 0) {
        const zoom = Number(settings()?.zoom) || 1;
        const rects = computeWorkspaceRects(layout(), vp.width, vp.height, zoom);
        const hit = hitTestWorkspace(rects.workspaces, e.position);
        const owner = this.ownerOf(active);
        if (hit && !(owner && hit.targetId === owner)) {
          target = hit;
        }
      }
    }
    if (!target) return false;
    this.performDrop(active, target).catch(error => {
      notify({ title: "工作区分屏失败", body: String(error), level: "error" });
    });
    return true;
  }

  async performDrop(active, target) {
    if (active.kind === "slot") {
      await moveOrSwapSlot({
        sourceSlotId: active.slotId,
        targetId: target.targetId,
        zone: target.zone,
      });
      return;
    }
    const pinMode = active.pinMode ?? "workspace";
    const owner = this.ownerOf(active);
    if (owner === "main") {
      if (target.zone === "center" && target.targetId.startsWith(SPLIT_SLOT_PREFIX)) {
        await swapSlotWithMain({ slotId: target.targetId.slice(SPLIT_SLOT_PREFIX.length) });
      } else if (target.zone !== "center") {
        await moveOrSwapSlot({ sourceId: "main", targetId: target.targetId, zone: target.zone });
      }
      return;
    }
    if (owner && owner.startsWith(SPLIT_SLOT_PREFIX)) {
      const sourceSlotId = owner.slice(SPLIT_SLOT_PREFIX.length);
      if (target.zone === "center" && target.targetId === "main") {
        await swapSlotWithMain({ slotId: sourceSlotId });
      } else if (target.zone === "center") {
        await moveOrSwapSlot({ sourceSlotId, targetId: target.targetId, zone: target.zone });
      } else {
        await splitSpaceAt({
          targetId: target.targetId,
          direction: target.zone,
          spaceId: active.spaceId ?? null,
          tabId: active.tabId ?? null,
          terminal: active.terminal ?? null,
          pinMode,
        });
      }
      return;
    }
    if (target.zone === "center") {
      if (target.targetId === "main") {
        if (active.kind === "agent") {
          if (active.pane) run("pane.focus", { pane: active.pane });
          else if (active.terminal) run(active.listed ? "pane.focus" : "terminal.peek", { terminal: active.terminal });
        } else {
          run("space.select", { id: active.spaceId });
          if (active.kind === "tab" && active.tabId) run("tab.select", { id: active.tabId });
        }
      } else if (target.targetId.startsWith(SPLIT_SLOT_PREFIX)) {
        const slotId = target.targetId.slice(SPLIT_SLOT_PREFIX.length);
        await replaceSlotWithSpace({
          slotId,
          spaceId: active.spaceId ?? null,
          tabId: active.tabId ?? null,
          terminal: active.terminal ?? null,
          pinMode,
        });
      }
      return;
    }
    await splitSpaceAt({
      targetId: target.targetId,
      direction: target.zone,
      spaceId: active.spaceId ?? null,
      tabId: active.tabId ?? null,
      terminal: active.terminal ?? null,
      pinMode,
    });
  }
}
