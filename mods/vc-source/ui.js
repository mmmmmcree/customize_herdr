import { div, svg, PathBuilder, Background } from "gpui-kit";
import { h_flex } from "gpui-base";
import { theme } from "herdr";

export const icon = (name, size = 15) => svg("mods/workspace-chrome/" + name + ".svg").size(size).flex_none();
export const txt = value => div().flex_1().min_w(0).truncate().child(value);
export const row = (height = 24) => h_flex().h(height).w_full().flex_none().items_center().gap(5);
export function hit(el, id, fn) {
  const t = theme();
  return el.id(id).cursor_pointer().hover(s => s.bg(t.hover).text_color(t.foreground))
    .on_mouse_down("left", (_e, cx) => cx.stop_propagation())
    .on_click((_e, cx) => { cx.stop_propagation(); fn(cx); });
}
export function button(id, glyph, label, fn) {
  return hit(h_flex().size(22).flex_none().rounded(4).justify_center().items_center()
    .text_color(theme().muted).tooltip(label).accessibility_label(label), id, fn)
    .child(typeof glyph === "string" ? icon(glyph) : glyph);
}
export const symbol = (s, size = 15) => div().text_size(size).child(s);
export const chevron = folded => icon("chevron-" + (folded ? "right" : "down"), 12);
export function glow(a, b, angle = 90) {
  const box = PathBuilder.fill().move_to("0%", "0%").line_to("100%", "0%")
    .line_to("100%", "100%").line_to("0%", "100%").close().build();
  return globalThis.window.paint_path(box, Background.linear_gradient(angle, a, b))
    .absolute().top(0).left(0).size_full();
}
export function band() {
  const half = (a, b) => div().relative().flex_1().h_full().child(glow(a, b));
  return h_flex().absolute().top(0).left(0).size_full()
    .child(half("#9566FF", "#478FFF")).child(half("#478FFF", "#03EDF9"));
}
// Native paint_path children do not inherit rounded clipping from a parent.
export function counter(value) {
  const label = String(value), radius = 8, width = Math.max(17, label.length * 6.6 + 9);
  const path = PathBuilder.fill()
    .move_to(8, 0).line_to(width - 8, 0)
    .cubic_bezier_to(width, 8, width - 3.58, 0, width, 3.58)
    .cubic_bezier_to(width - 8, 16, width, 12.42, width - 3.58, 16)
    .line_to(8, 16)
    .cubic_bezier_to(0, 8, 3.58, 16, 0, 12.42)
    .cubic_bezier_to(8, 0, 0, 3.58, 3.58, 0).close().build();
  return h_flex().w(width).h(radius * 2).relative().flex_none().items_center().justify_center()
    .child(globalThis.window.paint_path(path, Background.linear_gradient(90, "#9566FF", "#03EDF9"))
      .absolute().top(0).left(0).size_full())
    .child(div().relative().text_color("#10141B").font_semibold().text_size(11).line_height("16px").child(label));
}

export function header(id, title, folded, toggle) {
  const t = theme();
  return row(27).px(7).text_color(t.foreground).text_size(12).font_semibold()
    .child(hit(h_flex().gap(5).min_w(0).flex_1().h_full().items_center(), id, toggle)
      .child(chevron(folded)).child(txt(title)));
}
export function actionButton(label, enabled, fn, menu) {
  const t = theme();
  const main = h_flex().relative().min_w(0).flex_1().h_full().gap(6).items_center().justify_center()
    .when(enabled, el => el.cursor_pointer().id("vc-commit").hover(s => s.bg("#478FFF33"))
      .on_click((_e, cx) => fn(cx)))
    .when(label === "提交", el => el.child(icon("check", 14))).child(label);
  return h_flex().relative().w_full().h(27).p(1).flex_none().rounded(4).overflow_hidden()
    .child(band().opacity(enabled ? 1 : 0.64))
    .child(h_flex().relative().size_full().rounded(3).overflow_hidden().items_center()
      .child(glow(enabled ? "#352A4E" : "#252331", enabled ? "#143744" : "#1F2B33"))
      .text_color(enabled ? "#F3F5FF" : t.muted).child(main)
      .child(hit(h_flex().relative().h_full().w(26).items_center().justify_center()
        .border_l(1).border_color("#478FFF80").tooltip("更多提交操作"), "vc-commit-options", menu).child(chevron(false))));
}
