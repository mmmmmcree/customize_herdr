import { div, image } from "gpui-kit";
import { band, icon } from "./ui.js";
import { h_flex, v_flex, HoverCard } from "gpui-base";
import { theme } from "herdr";
import { entries, iconFor, totals } from "./model.js";
import { statsCard } from "./graph.js";

const groups = [["conflicts", "合并更改"], ["staged", "暂存的更改"], ["changes", "更改"]];
const labels = { A: "已添加", U: "未跟踪", M: "已修改", D: "已删除", R: "已重命名", C: "冲突", T: "类型已更改" };
const colors = {
  A: "#73C991", U: "#73C991", M: "#E5BA7D", T: "#E5BA7D",
  D: "#F48771", C: "#F48771", R: "#73C991",
};

const pageSize = 40;
const viewState = new WeakMap();
const prepared = new WeakMap();

function rowsFor(files, tree, folds, prefix) {
  // Status refresh replaces the file array. Pointer movement reuses the same
  // sorted rows and folder totals until this group changes view or folds.
  const key = tree ? JSON.stringify([...folds].filter(id => id.startsWith(prefix))) : "list";
  let cached = prepared.get(files);
  if (!cached || key !== cached.key) {
    cached = { key, rows: entries(files, tree, folder => folds.has(prefix + folder)) };
    prepared.set(files, cached);
  }
  return cached.rows;
}

function material(name) {
  return image("mods/vc-source/icons/" + name + ".svg").size(16).flex_none();
}

function badge(count) {
  return h_flex().relative().flex_none().items_center().justify_center()
    .min_w(18).h(17).rounded_full().overflow_hidden().bg("#478FFF")
    .child(band())
    .child(div().relative().px(5).text_color("#10141B").font_semibold().text_size(11)
      .line_height("16px").child(String(count)));
}

function hover(trigger, id, values, label, detail) {
  const { binary, add, del } = values;
  return HoverCard.new(id + ":stats").open_delay(400).close_delay(120)
    .trigger(trigger)
    .content(statsCard(binary ? null : add, binary ? null : del, label, detail));
}

export function fileGroups(status, { tree, folds, action, toggle, repoKey }) {
  const t = theme();
  if (!viewState.has(folds)) viewState.set(folds, { hovered: null, pages: new Map() });
  const state = viewState.get(folds);

  function button(id, name, label, icon, args) {
    return h_flex().id(id + ":" + name).size(20).flex_none().items_center().justify_center()
      .rounded(4).text_color(t.foreground).cursor_pointer().accessibility_label(label).tooltip(label)
      .hover(s => s.bg(t.selected).text_color(name === "discard" ? colors.D : "#FFFFFF"))
      .on_mouse_down("left", (_event, cx) => cx.stop_propagation())
      .on_click((_event, cx) => {
        cx.stop_propagation();
        action(name, args, cx);
      }).child(icon);
  }

  function row(id, indent, label, click) {
    return h_flex().id(id).w_full().flex_none().h(23).items_center().pl(indent).pr(10)
      .text_size(13).text_color(t.foreground).cursor_pointer().accessibility_label(label)
      .hover(s => s.bg(t.hover))
      .on_hover((over, cx) => {
        const next = over ? id : state.hovered === id ? null : state.hovered;
        if (state.hovered !== next) {
          state.hovered = next;
          cx.notify();
        }
      })
      .on_click((_event, cx) => click(cx));
  }

  function fileRow(entry, group, prefix) {
    const { file, name, depth, dir } = entry;
    const id = prefix + file.path;
    const marker = file.status;
    const description = labels[marker] || marker;
    const label = file.path + " · " + description;
    const color = colors[marker] || t.foreground;
    const trigger = row(id, 25 + Math.min(depth, 8) * 11, label,
      cx => action("diff", [file.path, group], cx))
      .child(material(iconFor(file.path)))
      .child(h_flex().flex_1().min_w(0).px(5).gap(6).items_center().overflow_hidden()
        .child(div().min_w(0).truncate().text_color(color)
          .when(marker === "D", el => el.line_through()).child(name))
        .when(!!dir, el => el.child(div().min_w(0).truncate().text_color(t.dim).text_size(12).child(dir))));
    if (state.hovered === id) {
      const args = [file.path];
      if (marker !== "D") trigger.child(button(id, "code", "在 VS Code 中打开文件", icon("file-text"), args));
      if (group === "changes") {
        if (["M", "T", "D"].includes(marker)) {
          trigger.child(button(id, "discard", "放弃更改", div().text_size(17).child("↶"), args));
        }
        trigger.child(button(id, "stage", "暂存更改", icon("plus", 18), args));
      } else if (group === "staged") {
        trigger.child(button(id, "unstage", "取消暂存更改", icon("minus", 18), args));
      }
    }
    trigger.child(div().w(16).flex_none().text_center().text_size(12).font_semibold().text_color(color)
      .child(group === "conflicts" ? "!" : marker));
    return hover(trigger, id, file, name, description + (dir ? " · " + dir : ""));
  }

  function folderRow(entry, prefix) {
    const id = prefix + entry.folder, closed = folds.has(id);
    const trigger = row(id, 10 + Math.min(entry.depth, 8) * 11, entry.folder, cx => toggle(id, cx))
      .child(icon(closed ? "chevron-right" : "chevron-down", 15))
      .child(material(closed ? "folder" : "folder-open"))
      .child(div().ml(5).min_w(0).truncate().child(entry.name));
    return hover(trigger, id, entry, entry.name, entry.folder);
  }

  const list = v_flex().w_full().flex_none();
  for (const [group, title] of groups) {
    const files = status[group];
    if (!files?.length) continue;
    const id = repoKey + ":" + group;
    const closed = folds.has(id);
    const header = row(id, 7, title, cx => toggle(id, cx))
      .child(icon(closed ? "chevron-right" : "chevron-down", 16))
      .child(div().ml(3).flex_1().min_w(0).truncate().child(title));
    if (state.hovered === id && group !== "conflicts") {
      const staged = group === "staged";
      header.child(button(id, staged ? "unstage" : "stage", staged ? "取消暂存所有更改" : "暂存所有更改",
        icon(staged ? "minus" : "plus", 18), []));
    }
    header.child(div().flex_none().ml(5).child(badge(files.length)));
    list.child(hover(header, id, totals(files), title, files.length + " 个文件"));
    if (closed) continue;

    const rows = rowsFor(files, tree, folds, id + ":dir:");
    const limit = state.pages.get(id) || pageSize;
    for (const entry of rows.slice(0, limit)) {
      list.child(entry.file ? fileRow(entry, group, id + ":file:") : folderRow(entry, id + ":dir:"));
    }
    if (rows.length > limit) {
      list.child(row(id + ":next", 25, "加载更多", cx => {
        state.pages.set(id, limit + pageSize);
        cx.notify();
      }).text_color(t.accent).child("加载更多…  还有 " + (rows.length - limit) + " 项"));
    }
  }
  return list;
}
