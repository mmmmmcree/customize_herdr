import { View, div, svg } from "gpui-kit";
import { h_flex, v_flex, ScrollHandle } from "gpui-base";
import {
  agents, checking, closeOverlay, focused, layout, machines, openOverlay,
  panes, props, run, shared, spaces, terminals, theme,
} from "herdr";
import { isLight } from "./look.js";
import { NEON, paneFocusEdge } from "./vc-theme.js";
import { SPLIT_SLOT_PREFIX, findOwnerOnScreen, findSlotBySpace } from "./split-model.js";
import {
  closeWorkspaceSplit, mainContext, replaceSlotWithSpace, splitSpaceAt, swapSlotWithMain,
} from "./split-sync.js";
import { SplitDragController } from "./split-drag.js";

const SPACE_PALETTE = {
  ansi6: "#1b8a7e",
  ansi3: "#c8653a",
  ansi4: "#3f74d9",
  ansi5: "#7461e0",
  ansi2: "#2f8f55",
  ansi1: "#c24f84",
};

function spaceFill(t, spaceId) {
  const token = shared("space.colors")?.[spaceId] ?? "ansi6";
  if (typeof token === "string" && /^#[0-9a-f]{6}$/i.test(token)) return token;
  return SPACE_PALETTE[token] ?? t[token] ?? t.accent;
}

function zoneText(p) {
  const label = p.label || "工作区";
  switch (p.zone) {
    case "left": return `${p.alreadyOpen ? "← 移到左侧" : "← 左侧分屏"} · ${label}`;
    case "right": return `${p.alreadyOpen ? "移到右侧 →" : "右侧分屏 →"} · ${label}`;
    case "top": return `${p.alreadyOpen ? "↑ 移到上方" : "↑ 上方分屏"} · ${label}`;
    case "bottom": return `${p.alreadyOpen ? "↓ 移到下方" : "↓ 下方分屏"} · ${label}`;
    default:
      if (p.sourceIsMain || (p.targetIsMain && p.kind === "slot")) return `⇄ 与主工作区交换 · ${label}`;
      if (p.targetIsMain) return `切换到主工作区 · ${label}`;
      if (p.kind === "slot" || p.alreadyOpen) return `⇄ 交换分屏 · ${label}`;
      return `替换此分屏 · ${label}`;
  }
}

function tabLabel(tab, lead) {
  if (tab.named && tab.name) return tab.name;
  return lead?.program?.name || tab.name || String(tab.index);
}

export default class WorkspaceSplit extends View {
  init(_props, cx) {
    const p = props() ?? {};
    this.drag = new SplitDragController();
    this.expectNewTab = null;
    this.reconciling = false;
    this.lastMainSpaceId = null;
    if (p.role === "picker") {
      this.at = 0;
      this.focus = cx.focus_handle();
      this.focus.focus();
      this.scroll = ScrollHandle.new();
    }
  }

  runReconcile(fn) {
    if (checking() || this.reconciling) return;
    this.reconciling = true;
    Promise.resolve(fn())
      .catch(() => {})
      .finally(() => { this.reconciling = false; });
  }

  actionButton(t, id, iconPath, label, action) {
    return h_flex().id(id).size(20).flex_none().items_center().justify_center().rounded(4)
      .text_color(t.dim).hover(s => s.bg(t.hover).text_color(t.foreground)).cursor_pointer()
      .tooltip(label).accessibility_label(label)
      .on_mouse_down("left", (_e, cx) => cx.stop_propagation())
      .on_click((_e, cx) => { cx.stop_propagation(); action(); })
      .child(svg(iconPath).size(12.5));
  }

  renderPreview(t, p) {
    const light = isLight(t);
    const close = () => { if (p.overlay) closeOverlay(p.overlay); };
    return h_flex().id("vc-split-preview").size_full().items_center().justify_center()
      .rounded(6).border_2().border_color(NEON.end)
      .bg(light ? "#3f74d926" : "#478fff2b")
      .on_mouse_down("left", (_e, cx) => cx.stop_propagation())
      .on_window_mouse_up("left", close)
      .on_window_mouse_move(e => { if (e.pressed_button !== "left") close(); })
      .child(h_flex().px(12).py(6).rounded(6).bg(t.popover)
        .border_1().border_color(NEON.middle)
        .text_size(12).font_semibold().text_color(t.foreground)
        .child(zoneText(p)));
  }

  renderPicker(t, p) {
    const allSpaces = spaces();
    const allPanes = panes();
    const root = layout();
    const ctx = mainContext(allSpaces, allPanes);
    const spaceList = allSpaces.filter(space => !findOwnerOnScreen(root, {
      spaceId: space.id,
      pinMode: "workspace",
      mainSpaceId: ctx.mainSpaceId,
      mainTerminal: ctx.mainTerminal,
    }));
    const agentList = agents().filter(agent => !findOwnerOnScreen(root, {
      spaceId: agent.space ?? null,
      terminal: agent.address,
      pinMode: "workspace",
      mainSpaceId: ctx.mainSpaceId,
      mainTerminal: ctx.mainTerminal,
    }));
    const entries = [
      ...spaceList.map(space => ({ kind: "space", space })),
      ...agentList.map(agent => ({ kind: "agent", agent })),
    ];
    if (this.at >= entries.length) this.at = Math.max(0, entries.length - 1);
    const close = () => { if (p.overlay) closeOverlay(p.overlay); };
    const pick = entry => {
      close();
      if (entry.kind === "agent") {
        const a = entry.agent;
        splitSpaceAt({
          targetId: p.targetId ?? "main",
          direction: p.direction ?? "right",
          spaceId: a.space ?? null,
          tabId: a.tab ?? null,
          terminal: a.address,
          pinMode: "workspace",
        }).catch(() => {});
        return;
      }
      splitSpaceAt({
        targetId: p.targetId ?? "main",
        direction: p.direction ?? "right",
        spaceId: entry.space.id,
        pinMode: "workspace",
      }).catch(() => {});
    };
    const statusDot = (status) => {
      if (status === "working") {
        return svg("mods/workspace-chrome/spinner.svg").size(11).flex_none().text_color(t.working).spin(900);
      }
      const color = status === "blocked" ? t.blocked : status === "done" ? t.done : t.dim;
      return div().size(7).flex_none().rounded_full().bg(color);
    };
    const rows = [];
    if (!entries.length) {
      rows.push(div().px(8).py(12).text_size(12).text_color(t.dim).child("所有工作区均已在当前屏幕显示"));
    }
    if (agentList.length > 0 && spaceList.length > 0) {
      rows.push(div().px(8).pt(2).pb(2).text_size(10).font_semibold().text_color(t.dim).child("SPACES"));
    }
    spaceList.forEach((space, idx) => {
      rows.push(h_flex().id(`vc-split-pick-${space.id}`)
        .h(28).px(8).gap(7).rounded(4).flex_none().items_center().cursor_pointer()
        .when(idx === this.at, el => el.bg(t.selected))
        .hover(s => s.bg(t.hover))
        .on_click(() => pick({ kind: "space", space }))
        .child(div().size(8).flex_none().rounded(2).bg(spaceFill(t, space.id)))
        .child(div().flex_1().min_w(0).truncate().text_color(t.foreground).child(space.name))
        .when(Boolean(space.machine), el => el.child(div().flex_none().px(4).py(1).rounded(3)
          .bg(t.raised).text_size(10).text_color(t.dim).child(space.machine)))
        .child(div().flex_none().text_size(10.5).text_color(t.dim).child(`${space.tabs?.length ?? 0}`)));
    });
    if (agentList.length > 0) {
      rows.push(div().px(8).pt(6).pb(2).text_size(10).font_semibold().text_color(t.dim).child("AGENTS"));
      agentList.forEach((agent, j) => {
        const idx = spaceList.length + j;
        const machine = agent.address.includes("/") ? agent.address.split("/")[0] : null;
        const name = [agent.space_name, agent.program?.name || agent.tab_name].filter(Boolean).join(" · ");
        rows.push(h_flex().id(`vc-split-pick-agent-${agent.address}`)
          .h(28).px(8).gap(7).rounded(4).flex_none().items_center().cursor_pointer()
          .when(idx === this.at, el => el.bg(t.selected))
          .hover(s => s.bg(t.hover))
          .on_click(() => pick({ kind: "agent", agent }))
          .child(statusDot(agent.status))
          .child(div().flex_1().min_w(0).truncate().text_color(t.foreground).child(name || agent.address))
          .when(Boolean(machine), el => el.child(div().flex_none().px(4).py(1).rounded(3)
            .bg(t.raised).text_size(10).text_color(t.dim).child(machine))));
      });
    }
    const title = p.direction === "down" ? "向下分屏选择工作区或 Agent" : "向右分屏选择工作区或 Agent";
    return v_flex().id("vc-split-picker").track_focus(this.focus).w_full().min_h(0).p(5)
      .bg(t.popover).border_1().border_color(t.border).rounded(6).text_size(12.5)
      .on_key_down((e, cx) => {
        if (e.key === "escape") close();
        else if ((e.key === "up" || e.key === "down") && entries.length) {
          this.at = (this.at + (e.key === "down" ? 1 : entries.length - 1)) % entries.length;
          this.scroll.scroll_to_item(this.at);
        } else if (e.key === "enter" && entries[this.at]) {
          pick(entries[this.at]);
        } else return;
        cx.stop_propagation();
        cx.notify();
      })
      .child(div().px(8).py(4).text_size(11).font_semibold().text_color(t.muted).child(title))
      .child(v_flex().id("vc-split-picker-list").flex_1().min_h(0)
        .when(rows.length > 7, el => el.h(240).overflow_y_scrollbar().mode("hover").track_scroll(this.scroll))
        .children(rows));
  }

  renderEmpty(t, p) {
    const allSpaces = spaces();
    const space = allSpaces.find(s => s.id === p.space);
    const ms = machines();
    const allReady = allSpaces.length > 0 && ms.every(m => m.layout === "ready");
    if (space) {
      const hasTerm = panes().some(pane => space.tabs?.some(tab => tab.id === pane.tab) && pane.terminal);
      if (hasTerm) {
        this.runReconcile(() => replaceSlotWithSpace({ slotId: p.slot, spaceId: space.id }));
      }
    }
    const waiting = !space && !allReady;
    return v_flex().id(`vc-split-empty-${p.slot ?? "0"}`).size_full().items_center().justify_center()
      .gap(10).bg(t.background).text_size(12.5).text_color(t.muted)
      .child(div().child(waiting ? "正在连接工作区…" : "工作区暂无终端"))
      .when(!waiting, el => el.child(h_flex().gap(8).items_center()
        .when(Boolean(space), row => row.child(h_flex().id(`vc-split-new-${p.slot}`).h(26).px(10)
          .items_center().rounded(4).bg(t.raised).border_1().border_color(t.border)
          .text_color(t.foreground).cursor_pointer().hover(s => s.bg(t.hover))
          .on_click(() => run("tab.new", { space: space.id, focus: false }))
          .child("新建终端")))
        .child(h_flex().id(`vc-split-close-empty-${p.slot}`).h(26).px(10)
          .items_center().rounded(4).bg(t.raised).border_1().border_color(t.border)
          .text_color(t.muted).cursor_pointer().hover(s => s.bg(t.hover).text_color(t.foreground))
          .on_click(() => { if (p.slot) closeWorkspaceSplit(p.slot).catch(() => {}); })
          .child("关闭分屏"))));
  }

  reconcileHeader(p, space, allSpaces, allPanes) {
    if (!p.slot || checking() || this.reconciling) return;
    const activeSpace = allSpaces.find(s => s.active);
    if (activeSpace && activeSpace.id !== p.space) {
      this.lastMainSpaceId = activeSpace.id;
    }
    const pinMode = p.pinMode === "terminal" ? "terminal" : "workspace";
    if (pinMode === "workspace" && space?.active) {
      const prev = this.lastMainSpaceId;
      const canSwap = Boolean(
        prev && prev !== space.id
        && allSpaces.some(s => s.id === prev)
        && !findSlotBySpace(layout(), prev),
      );
      if (canSwap) {
        this.runReconcile(() => replaceSlotWithSpace({ slotId: p.slot, spaceId: prev, pinMode: "workspace" }));
      } else {
        this.runReconcile(() => closeWorkspaceSplit(p.slot));
      }
      return;
    }
    if (pinMode === "terminal" && p.terminal) {
      const ctx = mainContext(allSpaces, allPanes);
      if (ctx.mainTerminal && ctx.mainTerminal === p.terminal) {
        this.runReconcile(() => closeWorkspaceSplit(p.slot));
        return;
      }
    }
    if (this.expectNewTab && Date.now() - this.expectNewTab.at < 5000 && space) {
      const known = this.expectNewTab.known;
      const fresh = (space.tabs ?? []).find(tab => !known.has(tab.id));
      const pane = fresh && allPanes.find(pn => pn.tab === fresh.id && pn.terminal);
      if (fresh && pane) {
        this.expectNewTab = null;
        this.runReconcile(() => replaceSlotWithSpace({
          slotId: p.slot, spaceId: space.id, tabId: fresh.id, terminal: pane.terminal, pinMode,
        }));
        return;
      }
    } else if (this.expectNewTab && Date.now() - this.expectNewTab.at >= 5000) {
      this.expectNewTab = null;
    }

    const ms = machines();
    const allReady = allSpaces.length > 0 && ms.every(m => m.layout === "ready");
    if (!space) {
      if (!p.space && p.terminal) {
        const allTerms = terminals();
        const termAlive = allPanes.some(pn => pn.terminal === p.terminal)
          || allTerms.some(tm => tm.address === p.terminal);
        if (allReady && allTerms.length > 0 && !termAlive) {
          this.runReconcile(() => closeWorkspaceSplit(p.slot));
        }
        return;
      }
      if (allReady) this.runReconcile(() => closeWorkspaceSplit(p.slot));
      return;
    }
    if (p.terminal) {
      const alive = allPanes.some(pn => pn.terminal === p.terminal)
        || terminals().some(tm => tm.address === p.terminal);
      if (!alive) {
        if (pinMode === "terminal") {
          this.runReconcile(() => closeWorkspaceSplit(p.slot));
        } else {
          this.runReconcile(() => replaceSlotWithSpace({ slotId: p.slot, spaceId: space.id, pinMode: "workspace" }));
        }
      }
    }
  }

  renderHeader(t, p) {
    const allSpaces = spaces();
    const allPanes = panes();
    const space = allSpaces.find(s => s.id === p.space);
    const agent = p.terminal ? agents().find(a => a.address === p.terminal) : null;
    const helperTerm = p.terminal && !allPanes.some(pn => pn.terminal === p.terminal)
      ? terminals().find(tm => tm.address === p.terminal)
      : null;
    this.reconcileHeader(p, space, allSpaces, allPanes);
    const isFocused = Boolean(p.terminal && focused()?.terminal === p.terminal);
    const tabs = space?.tabs ?? [];
    const slotId = p.slot ?? "0";
    const helperLabel = helperTerm
      ? (helperTerm.name || helperTerm.template || helperTerm.program?.name || p.terminal)
      : null;
    const titleText = space?.name ?? helperLabel ?? p.space ?? p.terminal ?? "Workspace";
    const openSplitPicker = direction => {
      openOverlay({
        mod: "vc-split",
        kind: "popup",
        width: 260,
        height: 320,
        props: { role: "picker", targetId: SPLIT_SLOT_PREFIX + String(slotId), direction },
      });
    };

    return h_flex().id(`vc-split-header-${slotId}`).relative().overflow_hidden()
      .size_full().px(8).gap(6).items_center().bg(t.chrome)
      .border_b(1).border_color(t.border).text_size(11.5)
      .on_mouse_down("left", e => {
        if (!p.slot || (!p.space && !p.terminal)) return;
        const lp = e?.local_position;
        const b = e?.bounds;
        if (lp && b && (lp.y < 6 || lp.x < 8 || lp.x > b.width - 8)) return;
        this.drag.begin({
          kind: "slot",
          slotId: p.slot,
          spaceId: p.space ?? null,
          tabId: p.tab ?? null,
          terminal: p.terminal ?? null,
          label: titleText,
        }, e.position);
      })
      .on_window_mouse_move(e => { this.drag.move(e); })
      .on_window_mouse_up("left", e => {
        const wasArmed = Boolean(this.drag.active);
        const handled = this.drag.end(e);
        if (wasArmed && !handled && p.terminal && e?.bounds && e.position
          && e.position.x >= e.bounds.x && e.position.x <= e.bounds.x + e.bounds.width
          && e.position.y >= e.bounds.y && e.position.y <= e.bounds.y + e.bounds.height) {
          run("pane.focus", { terminal: p.terminal });
        }
      })
      .when(isFocused, el => el.child(paneFocusEdge()))
      .child(h_flex().flex_none().gap(5).items_center().max_w(160)
        .child(div().size(8).flex_none().rounded(2).bg(spaceFill(t, p.space)))
        .child(div().min_w(0).truncate().font_semibold()
          .text_color(isFocused ? t.foreground : t.muted)
          .child(titleText))
        .when(agent?.status === "working", el => el.child(svg("mods/workspace-chrome/spinner.svg").size(11).flex_none().text_color(t.working).spin(900)))
        .when(agent?.status === "blocked" || agent?.status === "done", el => el.child(div().size(6).flex_none().rounded_full().bg(t[agent.status])))
        .when(Boolean(space?.machine), el => el.child(div().flex_none().px(4).py(1).rounded(3)
          .bg(t.raised).text_size(10).text_color(t.dim).child(space.machine))))
      .when(Boolean(space && helperLabel), el => el.child(div().flex_none().max_w(120).truncate()
        .px(5).py(1).rounded(3).bg(t.raised).text_size(10).text_color(t.muted).child(helperLabel)))
      .child(h_flex().flex_initial().min_w(0).gap(3).items_center().overflow_x_scroll()
        .children(tabs.map(tab => {
          const tabPanes = allPanes.filter(pn => pn.tab === tab.id && pn.terminal);
          const lead = tabPanes.find(pn => pn.program?.agent) ?? tabPanes[0];
          const active = tab.id === p.tab;
          const paneIdx = active ? tabPanes.findIndex(pn => pn.terminal === p.terminal) : -1;
          const label = tabLabel(tab, lead)
            + (active && tabPanes.length > 1 && paneIdx >= 0 ? ` ${paneIdx + 1}/${tabPanes.length}` : "");
          return h_flex().id(`vc-split-tab-${slotId}-${tab.id}`).h(20).pl(6).pr(3).gap(4)
            .flex_none().items_center().rounded(4).cursor_pointer()
            .when(active, el => el.bg(t.selected).text_color(t.foreground).font_medium())
            .when(!active, el => el.text_color(t.dim).hover(s => s.bg(t.hover).text_color(t.foreground)))
            .on_mouse_down("left", (_e, cx) => cx.stop_propagation())
            .on_mouse_down("middle", (_e, cx) => {
              cx.stop_propagation();
              run("tab.close", { id: tab.id });
            })
            .on_mouse_down("right", (_e, cx) => {
              cx.stop_propagation();
              if (!space) return;
              openOverlay({ mod: "menu", kind: "popup", width: 200, props: { tab: "tab", target: { id: tab.id, space: space.id } } });
            })
            .on_click((_e, cx) => {
              cx.stop_propagation();
              if (!p.slot || !space) return;
              const nextPane = active && tabPanes.length > 1
                ? tabPanes[(Math.max(0, paneIdx) + 1) % tabPanes.length]
                : (tabPanes.find(pn => pn.focused) ?? tabPanes[0]);
              replaceSlotWithSpace({
                slotId: p.slot,
                spaceId: space.id,
                tabId: tab.id,
                terminal: nextPane?.terminal ?? null,
              }).catch(() => {});
            })
            .child(div().max_w(110).truncate().child(label))
            .child(h_flex().id(`vc-split-tab-close-${slotId}-${tab.id}`).size(15).flex_none()
              .items_center().justify_center().rounded(3)
              .text_color(t.dim).hover(s => s.bg(t.raised).text_color(t.foreground)).cursor_pointer()
              .tooltip("关闭标签页").accessibility_label("关闭标签页")
              .on_mouse_down("left", (_e, cx) => cx.stop_propagation())
              .on_click((_e, cx) => {
                cx.stop_propagation();
                run("tab.close", { id: tab.id });
              })
              .child(svg("mods/pane/close.svg").size(10.5)));
        })))
      .when(Boolean(space), el => el.child(this.actionButton(
        t, `vc-split-add-${slotId}`, "mods/workspace-chrome/plus.svg", "在此工作区新建标签页",
        () => {
          this.expectNewTab = { known: new Set(tabs.map(tb => tb.id)), at: Date.now() };
          run("tab.new", { space: space.id, focus: false });
        },
      )))
      .child(div().flex_1())
      .child(h_flex().flex_none().gap(2).items_center()
        .child(this.actionButton(
          t, `vc-split-swap-${slotId}`, "mods/workspace-chrome/panel-left.svg", "与主工作区交换",
          () => { if (p.slot) swapSlotWithMain({ slotId: p.slot }).catch(() => {}); },
        ))
        .child(this.actionButton(
          t, `vc-split-right-${slotId}`, "mods/pane/split-right.svg", "在右侧分屏工作区",
          () => openSplitPicker("right"),
        ))
        .child(this.actionButton(
          t, `vc-split-down-${slotId}`, "mods/pane/split-down.svg", "在下方分屏工作区",
          () => openSplitPicker("down"),
        ))
        .child(this.actionButton(
          t, `vc-split-close-${slotId}`, "mods/pane/close.svg", "关闭分屏（保留工作区终端）",
          () => { if (p.slot) closeWorkspaceSplit(p.slot).catch(() => {}); },
        )));
  }

  render() {
    const t = theme();
    const p = props() ?? {};
    if (p.role === "preview") return this.renderPreview(t, p);
    if (p.role === "picker") return this.renderPicker(t, p);
    if (p.role === "empty") return this.renderEmpty(t, p);
    return this.renderHeader(t, p);
  }
}
