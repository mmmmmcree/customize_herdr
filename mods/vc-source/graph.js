import { div, PathBuilder } from "gpui-kit";
import { h_flex, v_flex, HoverCard } from "gpui-base";
import { checking, settings, theme } from "herdr";
import { git } from "./service.js";
import { decorations, layoutLanes } from "./lanes.js";
import { band, glow, icon, palette } from "./ui.js";

const laneIndex = { current: 0, local: 0, remote: 2, tag: 1 };
const paint = (path, color) => globalThis.window.paint_path(path.build(), color)
  .absolute().top(0).left(0).size_full();

function card(p, body) {
  return div().relative().w(340).rounded(8).p(1).shadow_lg().overflow_hidden()
    .child(band(p))
    .child(v_flex().relative().rounded(7).overflow_hidden().text_size(13)
      .line_height("19px").text_color(p.cardInk).p(12).gap(8)
      .child(glow(p.card[0], p.card[1], 135)).children(body));
}

const rule = p => div().h(1).w_full().bg(p.divider);
const muted = (p, text) => div().text_size(12).text_color(p.muted).child(text);

export function statsCard(add, del, label, subtitle, p = palette()) {
  const metric = (count, caption, color) => h_flex().gap(4).items_center().text_color(color)
    .child(div().font_semibold().child(count))
    .child(div().text_size(12).child(caption));
  const title = v_flex().gap(2).child(div().font_semibold().child(label));
  if (subtitle) {
    const group = /^\d+ 个文件$/.test(subtitle);
    const source = group && label === "暂存的更改" ? " · HEAD → 暂存区" :
      group && label === "更改" ? " · 暂存区 → 工作区" : "";
    title.child(muted(p, subtitle + source));
  }
  const body = [title];
  if (!Number.isFinite(add) || !Number.isFinite(del)) {
    body.push(muted(p, "二进制文件或无法统计行数的文件"));
  } else {
    const total = add + del;
    body.push(h_flex().gap(16)
      .child(metric("+" + add, "新增行", p.plus))
      .child(metric("−" + del, "删除行", p.minus)),
    h_flex().w_full().h(3).bg(p.divider).rounded(2).overflow_hidden()
      .when(total > 0, bar => bar
        .child(div().h_full().w((100 * add / total) + "%").bg(p.plus))
        .child(div().h_full().flex_1().bg(p.minus))));
  }
  return card(p, [...body, rule(p), muted(p, "已保存内容 · 二进制文件和冲突不计入行数")]);
}

function badge(p, ref, limit, pill = false) {
  const marker = () => ref.kind === "local" ? icon("git-branch", 11) :
    { current: "●", remote: "☁︎", tag: "◇" }[ref.kind];
  return h_flex().items_center().max_w(limit).gap(4).text_color(p.badgeInk)
    .bg(p.lanes[laneIndex[ref.kind]]).font_medium()
    .when(pill, el => el.h(23).px(9).rounded(11).text_size(12))
    .when(!pill, el => el.h(17).px(5).rounded(4).text_size(11)
      .child(div().flex_none().child(marker())))
    .child(div().min_w(0).truncate().child(ref.name));
}

function initials(name) {
  const parts = name.trim().split(/\s+/);
  const first = Array.from(parts[0])[0] || "?";
  const last = parts.length > 1 ? Array.from(parts[parts.length - 1])[0] : "";
  return (first + last).toUpperCase();
}

function when(timestamp, date) {
  if (!timestamp) return date;
  const seconds = Math.floor(Date.now() / 1000 - timestamp);
  if (seconds < 0 || seconds >= 30 * 86400) return date;
  if (seconds < 60) return "刚刚";
  if (seconds < 3600) return Math.floor(seconds / 60) + " 分钟前";
  if (seconds < 86400) return Math.floor(seconds / 3600) + " 小时前";
  return Math.floor(seconds / 86400) + " 天前";
}

// The graph's initial load only asks for metadata. Delay work until the pointer
// rests on one commit and keep a bounded cache across graph refreshes.
const summaries = new Map();
function hoverCommit(over, cx, root, hash, key) {
  const previous = summaries.get(key);
  if (!over) {
    if (previous?.waiting) summaries.delete(key);
    return;
  }
  if (checking() || previous?.stats || (previous?.task && !previous.task.is_done())) return;
  const entry = { waiting: true };
  summaries.set(key, entry);
  if (summaries.size > 96) summaries.delete(summaries.keys().next().value);
  entry.task = cx.spawn(async cx => {
    await cx.sleep(175);
    if (summaries.get(key) !== entry) return;
    entry.waiting = false;
    try {
      entry.stats = await git("commitStats", root, hash);
    } catch {
      entry.error = true;
    }
    delete entry.task;
    cx.notify();
  });
}

function commitCard(p, commit, refs, key) {
  const entry = summaries.get(key);
  const stats = entry?.stats;
  const author = commit.author || "未知作者";
  const avatar = h_flex().size(20).flex_none().items_center().justify_center().rounded_full()
    .bg(p.avatar).text_color(p.avatarInk).text_size(10).font_semibold().child(initials(author));
  const body = [
    h_flex().items_center().gap(7).child(avatar)
      .child(div().min_w(0).truncate().font_semibold().child(author))
      .child(muted(p, when(stats?.timestamp, commit.date)).flex_none()),
    div().child(commit.subject || "（无提交信息）"),
  ];
  if (key) {
    body.push(rule(p), stats ? h_flex().gap(4).items_center().flex_wrap()
      .child(div().child(stats.files + " 个文件已更改，"))
      .child(div().text_color(p.plus).child(stats.add + " 行新增 (+)"))
      .child(div().text_color(p.minus).child(stats.del + " 行删除 (−)")) :
      muted(p, entry?.error ? "暂时无法读取统计" : "正在统计文件更改…"));
  }
  if (refs.length) {
    body.push(rule(p), h_flex().items_center().gap(5).flex_wrap()
      .children(refs.slice(0, 8).map(ref => badge(p, ref, 265, true)))
      .when(refs.length > 8, el => el.child("+" + (refs.length - 8))));
  }
  body.push(rule(p), h_flex().id("copy-" + commit.hash).items_center().gap(7).cursor_pointer()
    .text_size(12).text_color(p.link).accessibility_label("复制提交 ID")
    .hover(s => s.text_color(p.linkHover))
    .on_click((_e, cx) => { cx.stop_propagation(); cx.write_to_clipboard(commit.hash); })
    .child(commit.hash.slice(0, 7)).child(icon("files", 12)));
  return card(p, body);
}

function tracks(lanes, row, columns, available, height, head, merge, background) {
  // Use percentages so the strokes and node stay aligned at fractional zoom.
  const gap = Math.min(12, (available - 20) / Math.max(1, columns - 1));
  const width = 20 + (columns - 1) * gap;
  const x = i => 10 + i * gap;
  const pct = i => (x(i) / width * 100) + "%";
  const paths = new Map();
  const weight = Math.min(1.7, Math.max(0.8, gap / 4)) * settings().zoom;
  function line(color) {
    if (!paths.has(color)) paths.set(color, PathBuilder.stroke(weight));
    return paths.get(color);
  }
  row.incoming.forEach((color, i) => line(color).move_to(pct(i), "0%").line_to(pct(i), "50%"));
  for (const { from, to, color } of row.edges) {
    const path = line(color).move_to(pct(from), "50%");
    if (from === to) path.line_to(pct(to), "100%");
    else path.cubic_bezier_to(pct(to), "100%", pct(from), "78%", pct(to), "72%");
  }
  const ink = lanes[row.color % lanes.length];
  const dot = (radius, color) => div().absolute().size(radius * 2).rounded_full()
    .top(height / 2 - radius).left(x(row.column) - radius).bg(color);
  return div().relative().w(width).h(height).flex_none()
    .children([...paths].map(([color, path]) => paint(path, lanes[color % lanes.length])))
    .when(head, el => el.child(dot(7, ink)).child(dot(5.5, background)))
    .child(dot(4, ink))
    .when(merge, el => el.child(dot(2.2, background)));
}

// The bridge replaces the entire array on refresh. Reuse its topology during
// selection changes and other redraws, without retaining old repositories.
const graphs = new WeakMap();

export function graphView(commits, {
  onSelect, selected, onMore, size = 13, width = 300, remotes, root, viewHeight = 180,
} = {}) {
  const t = theme(), p = palette(t);
  if (!commits.length) {
    return div().size_full().text_size(size).text_color(t.muted).px(12).py(6).child("尚无提交");
  }
  if (!graphs.has(commits)) graphs.set(commits, layoutLanes(commits));
  const graph = graphs.get(commits);
  const height = Math.max(22, Math.ceil(size + 9));
  const graphWidth = Math.max(24, Math.min(width * 0.30, 132));
  function rowAt(index) {
    const commit = commits[index];
    if (!commit) {
      return h_flex().id("history-more").w_full().h(height).px(12).items_center()
        .text_color(t.accent).text_size(size).cursor_pointer().hover(s => s.bg(t.hover))
        .on_click((_e, cx) => onMore(cx)).child("加载更多提交…");
    }
    const refs = decorations(commit.refs, remotes);
    const head = refs.some(r => r.kind === "current");
    const picked = selected === commit.hash;
    const id = "history-" + commit.hash;
    const title = commit.subject || "（无提交信息）";
    const key = root ? JSON.stringify([root, commit.hash]) : null;
    const label = [title, commit.author, commit.date, commit.refs].filter(Boolean).join(" · ");
    const trigger = h_flex().id(id).h(height).w_full().items_center().pl(5).pr(10).gap(5)
      .text_size(size).text_color(t.foreground).accessibility_label(label)
      .when(picked, el => el.bg(t.selected))
      .when(!picked, el => el.hover(s => s.bg(t.hover)))
      .when(!!root, el => el.on_hover((over, cx) => hoverCommit(over, cx, root, commit.hash, key)))
      .when(!!onSelect, el => el.cursor_pointer().on_click((_e, cx) => onSelect(commit, cx)))
      .child(tracks(p.lanes, graph.rows[index], graph.width, graphWidth, height, head,
        commit.parents.length > 1, picked ? t.selected : t.chrome))
      .child(div().min_w(0).truncate().when(head, el => el.font_semibold()).child(title))
      .when(refs.length > 0 && width >= 160, el => el.child(div().flex_none().child(
        badge(p, refs.find(r => r.kind === "current") || refs[0], Math.min(width * 0.3, 112)))))
      .when(width > (refs.length ? 350 : 235), el => el.child(
        div().text_size(size - 1).text_color(p.detail || t.dim).truncate().min_w(0).child(commit.author)));
    return HoverCard.new(id + "-tip").open_delay(350).close_delay(140)
      .trigger(trigger).content(commitCard(p, commit, refs, key));
  }

  const count = commits.length + (onMore ? 1 : 0);
  // The native virtual-list layout pass cannot reliably size a HoverCard.
  // Keep a fixed scrolling viewport and build only this page of history.
  return v_flex().id("history-" + (root || "list")).w_full().h(viewHeight)
    .overflow_y_scrollbar().mode("hover")
    .children(Array.from({ length: count }, (_, index) => div().w_full().h(height).flex_none().child(rowAt(index))));
}
