"""Derive the VC 2026 layouts, light and dark themes, and chrome mods."""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import re
import shutil
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
SKIP_NAMES = {"gpui-kit.d.ts", "jsconfig.json", "__pycache__"}

VC_THEME_JS = """import { div, svg, PathBuilder, Background } from "gpui-kit";
import { h_flex } from "gpui-base";
import { run, theme } from "herdr";
import { isLight } from "./look.js";

export function modeButton(t) {
  const day = isLight(t);
  const label = day ? "切换到深色主题" : "切换到浅色主题";
  return h_flex().id("vc-toggle-theme").size(26).flex_none().rounded(4)
    .accessibility_label(label).tooltip(label).cursor_pointer().items_center().justify_center()
    .text_color(day ? "#6841bf" : "#e5ba7d").hover(s => s.bg(t.hover).text_color(t.accent))
    .on_mouse_down("left", (_, cx) => cx.stop_propagation())
    .on_click(() => run("vc-tabs.toggle-theme"))
    .child(svg(day ? "mods/vc-source/moon.svg" : "mods/vc-source/sun.svg").size(16));
}

export const NEON = {
  get start() { return isLight(theme()) ? "#6841bf" : "#9566ff"; },
  get middle() { return theme().accent; },
  get end() { return theme().working; },
  get pink() { return isLight(theme()) ? "#ca2979" : "#fc28a8"; },
  get coral() { return theme().blocked; },
  get badgeInk() { return isLight(theme()) ? "#ffffff" : "#10141b"; },
};

export function grad(a, b, angle = 90) {
  const box = PathBuilder.fill()
    .move_to("0%", "0%").line_to("100%", "0%")
    .line_to("100%", "100%").line_to("0%", "100%")
    .close().build();
  return globalThis.window.paint_path(box, Background.linear_gradient(angle, a, b))
    .absolute().top(0).left(0).size_full();
}

export function triBand(a = NEON.start, b = NEON.middle, c = NEON.end, angle = 90) {
  const half = (from, to) => div().relative().flex_1().h_full().child(grad(from, to, angle));
  return h_flex().absolute().top(0).left(0).size_full()
    .child(half(a, b)).child(half(b, c));
}

export function tabAccentEdge() {
  return div().absolute().left(0).right(0).bottom(0).h(3)
    .child(grad(NEON.pink, NEON.end, 90));
}

export function tabBottomGlow() {
  return h_flex().absolute().left(0).right(0).bottom(0).h(18)
    .child(div().relative().flex_1().h_full().child(grad("#fc28a828", "#fc28a800", 0)))
    .child(div().relative().flex_1().h_full().child(grad("#03edf91c", "#03edf900", 0)));
}

export function navEdge(a = NEON.start, b = NEON.middle, c = NEON.end) {
  return div().absolute().left(0).right(0).bottom(0).h(12)
    .child(h_flex().size_full()
      .child(div().relative().flex_1().h_full().child(grad(`${a}24`, `${a}00`, 0)))
      .child(div().relative().flex_1().h_full().child(grad(`${c}1c`, `${c}00`, 0))))
    .child(div().absolute().left(2).right(2).bottom(0).h(2)
      .child(triBand(a, b, c, 90)));
}

export function selectedWash() {
  return div().absolute().top(0).left(0).size_full()
    .child(h_flex().size_full()
      .child(div().relative().flex_1().h_full().child(grad("#9566ff24", "#478fff1a", 90)))
      .child(div().relative().flex_1().h_full().child(grad("#478fff1a", "#03edf912", 90))))
    .child(div().absolute().top(3).left(0).bottom(3).w(2)
      .child(grad(NEON.start, NEON.end, 180)));
}

function pillCap(side) {
  const path = PathBuilder.fill();
  if (side === "left") {
    path.move_to("100%", "0%").line_to("100%", "100%")
      .cubic_bezier_to("0%", "50%", "44.77%", "100%", "0%", "77.61%")
      .cubic_bezier_to("100%", "0%", "0%", "22.39%", "44.77%", "0%");
  } else {
    path.move_to("0%", "0%")
      .cubic_bezier_to("100%", "50%", "55.23%", "0%", "100%", "22.39%")
      .cubic_bezier_to("0%", "100%", "100%", "77.61%", "55.23%", "100%");
  }
  return path.close().build();
}

function paintShape(path, a, b, angle = 90) {
  return globalThis.window.paint_path(path, Background.linear_gradient(angle, a, b))
    .absolute().top(0).left(0).size_full();
}

export function pillBand() {
  const day = isLight(theme());
  const violet = day ? "#5146b5" : "#6e7bff", blue = day ? "#175fa0" : "#24c0fc";
  const left = div().relative().w(8).h_full().flex_none()
    .child(paintShape(pillCap("left"), NEON.start, violet, 90));
  const mid = h_flex().relative().flex_1().h_full()
    .child(div().relative().flex_1().h_full().child(grad(violet, NEON.middle, 90)))
    .child(div().relative().flex_1().h_full().child(grad(NEON.middle, blue, 90)));
  const right = div().relative().w(8).h_full().flex_none()
    .child(paintShape(pillCap("right"), blue, NEON.end, 90));
  return h_flex().absolute().top(0).left(0).size_full()
    .child(left).child(mid).child(right);
}

export function neonBadge(text) {
  return h_flex().relative().flex_none().items_center().justify_center()
    .min_w(18).h(16)
    .child(pillBand())
    .child(div().relative().px(5).text_color(NEON.badgeInk).font_semibold().text_size(10.5)
      .line_height("15px").child(text));
}

export function blockedBadge(text, compact = false) {
  return h_flex().flex_none().h(17).px(compact ? 4 : 6).items_center().justify_center()
    .rounded(4).bg("#ff7b8624").border_1().border_color("#ff7b8666")
    .text_color(NEON.coral).text_size(10.5).font_semibold().child(text);
}

export function paneFocusEdge() {
  return div().absolute().top(0).left(0).right(0).h(2)
    .child(triBand(NEON.start, NEON.middle, NEON.end, 90));
}
"""

BRAND_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
  <defs>
    <linearGradient id="vc-brand" x1="2" y1="2" x2="22" y2="22" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#9566ff"/>
      <stop offset="50%" stop-color="#478fff"/>
      <stop offset="100%" stop-color="#03edf9"/>
    </linearGradient>
  </defs>
  <rect x="2.5" y="2.5" width="19" height="19" rx="5" fill="#14171f" stroke="url(#vc-brand)" stroke-width="1.5"/>
  <path d="M8 8.5L12.5 12L8 15.5M12.5 15.5H16.5" stroke="url(#vc-brand)" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>
</svg>
"""


def _preview_svg(right: bool) -> str:
    sx = 98 if right else 4
    wx = 4 if right else 50
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 144 92">
  <defs>
    <linearGradient id="vc-tab" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#fc28a8"/>
      <stop offset="100%" stop-color="#03edf9"/>
    </linearGradient>
    <linearGradient id="vc-neon" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#9566ff"/>
      <stop offset="50%" stop-color="#478fff"/>
      <stop offset="100%" stop-color="#03edf9"/>
    </linearGradient>
  </defs>
  <rect width="144" height="92" rx="6" fill="#191a1b"/>
  <rect x="{sx}" y="4" width="42" height="84" rx="2" fill="#1e1f21"/>
  <rect x="{sx + 4}" y="8" width="34" height="5" rx="1.5" fill="#2a2b2c"/>
  <rect x="{sx + 4}" y="17" width="22" height="2" rx="1" fill="#abb2bf" opacity="0.55"/>
  <rect x="{sx + 4}" y="22" width="26" height="2" rx="1" fill="#abb2bf" opacity="0.35"/>
  <rect x="{sx + 4}" y="30" width="34" height="4" rx="1" fill="url(#vc-neon)" opacity="0.8"/>
  <rect x="{sx + 4}" y="37" width="28" height="2" rx="1" fill="#72e3b2" opacity="0.7"/>
  <rect x="{sx + 4}" y="42" width="24" height="2" rx="1" fill="#e5ba7d" opacity="0.7"/>
  <rect x="{sx + 4}" y="47" width="30" height="12" rx="1.5" fill="#202122" stroke="#478fff" stroke-opacity="0.4" stroke-width="0.6"/>
  <rect x="{sx + 4}" y="66" width="22" height="2" rx="1" fill="#abb2bf" opacity="0.5"/>
  <rect x="{sx + 4}" y="71" width="28" height="2" rx="1" fill="#03edf9" opacity="0.6"/>
  <rect x="{wx}" y="15" width="90" height="73" fill="#121314"/>
  <rect x="{wx}" y="4" width="28" height="11" fill="#121314"/>
  <rect x="{wx}" y="13.5" width="28" height="1.5" fill="url(#vc-tab)"/>
  <rect x="{wx + 30}" y="4" width="26" height="11" fill="#191a1b"/>
  <rect x="{wx}" y="15" width="90" height="1" fill="url(#vc-neon)"/>
  <rect x="{wx + 6}" y="24" width="42" height="2.5" rx="1" fill="#9566ff" opacity="0.55"/>
  <rect x="{wx + 6}" y="31" width="58" height="2.5" rx="1" fill="#abb2bf" opacity="0.3"/>
  <rect x="{wx + 6}" y="38" width="46" height="2.5" rx="1" fill="#72e3b2" opacity="0.35"/>
  <rect x="{wx + 6}" y="45" width="52" height="2.5" rx="1" fill="#03edf9" opacity="0.3"/>
</svg>
"""


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")


def _replace_once(text: str, old: str, new: str, label: str) -> str:
    count = text.count(old)
    if count != 1:
        raise ValueError(f"Expected 1 occurrence of {label!r}, found {count}")
    return text.replace(old, new, 1)


def _find_node(node: object, node_id: str) -> dict | None:
    if isinstance(node, dict):
        if node.get("id") == node_id:
            return node
        for child in node.get("children", []):
            found = _find_node(child, node_id)
            if found is not None:
                return found
    return None


def _validate_theme(data: object) -> None:
    if not isinstance(data, dict):
        raise ValueError("Theme root must be a JSON object")
    for key in ("background", "foreground", "selection"):
        val = data.get(key)
        if not isinstance(val, str) or not HEX_COLOR_RE.fullmatch(val):
            raise ValueError(f"Invalid theme color {key!r}: {val!r}")
    if "cursor" in data and (not isinstance(data["cursor"], str) or not HEX_COLOR_RE.fullmatch(data["cursor"])):
        raise ValueError(f"Invalid theme cursor: {data['cursor']!r}")
    ansi = data.get("ansi")
    if not isinstance(ansi, list) or len(ansi) != 16 or not all(
        isinstance(c, str) and HEX_COLOR_RE.fullmatch(c) for c in ansi
    ):
        raise ValueError("Theme ansi must contain 16 #rrggbb colors")
    colors = data.get("colors", {})
    if not isinstance(colors, dict) or not all(
        isinstance(k, str) and isinstance(v, str) and HEX_COLOR_RE.fullmatch(v)
        for k, v in colors.items()
    ):
        raise ValueError("Theme colors must map names to #rrggbb colors")


def _build_theme(dest: Path) -> None:
    for name in ("vc-dark", "vc-light"):
        src = ROOT / "themes" / f"{name}.json"
        data = json.loads(_read_text(src))
        _validate_theme(data)
        _write_text(dest / "themes" / src.name, json.dumps(data, indent=2) + "\n")


def _copy_mod_base(src_dir: Path, dst_dir: Path, skip_extra: set[str] | None = None) -> None:
    if not src_dir.is_dir():
        raise FileNotFoundError(f"Missing stock mod directory: {src_dir}")
    skip = SKIP_NAMES | (skip_extra or set())
    dst_dir.mkdir(parents=True, exist_ok=True)
    for item in sorted(src_dir.iterdir()):
        if item.name in skip or item.name.startswith(".") or item.suffix == ".pyc":
            continue
        target = dst_dir / item.name
        if item.is_dir():
            _copy_mod_base(item, target, skip_extra)
        elif item.is_file():
            shutil.copy2(item, target)


def _patch_sidebar_js(text: str) -> str:
    text = _replace_once(
        text,
        "export const DEFAULT_SIDEBAR_WIDTH = 268;",
        "export const DEFAULT_SIDEBAR_WIDTH = 344;",
        "sidebar DEFAULT_SIDEBAR_WIDTH",
    )
    text = _replace_once(
        text,
        'export const hideSidebar = () => { run("layout.hide", SIDEBAR); run("layout.show", MARGIN); };\n'
        'export const showSidebar = () => { run("layout.show", SIDEBAR); run("layout.hide", MARGIN); };',
        'export const hideSidebar = () => {\n'
        '  run("layout.hide", SIDEBAR);\n'
        '  if (findNode(layout(), MARGIN.id)) run("layout.show", MARGIN);\n'
        '};\n'
        'export const showSidebar = () => {\n'
        '  run("layout.show", SIDEBAR);\n'
        '  if (findNode(layout(), MARGIN.id)) run("layout.hide", MARGIN);\n'
        '};\n\n'
        'export function sidebarOnRight(root) {\n'
        '  const children = root?.children;\n'
        '  return Array.isArray(children) && children.length > 0 && children[children.length - 1]?.id === SIDEBAR.id;\n'
        '}',
        "sidebar hide/show & sidebarOnRight",
    )
    return text


def _copy_split_helpers(dst_dir: Path) -> None:
    src_dir = ROOT / "mods" / "vc-split"
    for name in ("split-model.js", "split-sync.js", "split-drag.js"):
        shutil.copyfile(src_dir / name, dst_dir / name)


def _build_vc_split(dest: Path) -> None:
    src_dir = ROOT / "mods" / "vc-split"
    dst_dir = dest / "mods" / "vc-split"
    dst_dir.mkdir(parents=True, exist_ok=True)
    for name in ("mod.json", "main.js"):
        shutil.copyfile(src_dir / name, dst_dir / name)
    _copy_split_helpers(dst_dir)
    _write_text(dst_dir / "vc-theme.js", VC_THEME_JS)
    shutil.copyfile(ROOT / "mods/vc-source/look.js", dst_dir / "look.js")


def _build_vc_tabs(home: Path, dest: Path) -> None:
    src_dir = home / "mods" / "sheet-tabs"
    dst_dir = dest / "mods" / "vc-tabs"
    for req in ("main.js", "sidebar.js", "mod.json"):
        if not (src_dir / req).is_file():
            raise FileNotFoundError(f"Missing stock file: {src_dir / req}")

    _copy_mod_base(src_dir, dst_dir, skip_extra={"foot-left.svg", "foot-right.svg", "preview.svg"})
    _write_text(dst_dir / "vc-theme.js", VC_THEME_JS)
    _copy_split_helpers(dst_dir)
    shutil.copyfile(ROOT / "mods/vc-source/look.js", dst_dir / "look.js")
    shutil.copyfile(ROOT / "scripts/tab-actions.js", dst_dir / "tab-actions.js")
    _write_text(dst_dir / "preview-left.svg", _preview_svg(right=False))
    _write_text(dst_dir / "preview-right.svg", _preview_svg(right=True))
    _write_text(
        dst_dir / "mod.json",
        json.dumps({"place": "none", "title": "VC 2026 Tabs", "palette": [{
            "group": "VC 2026", "title": "切换浅色 / 深色主题",
            "words": "toggle theme light dark", "command": "vc-tabs.toggle-theme",
        }, {
            "group": "VC 2026", "title": "向右分屏工作区",
            "words": "split workspace right", "command": "vc-tabs.split-pick-right",
        }, {
            "group": "VC 2026", "title": "向下分屏工作区",
            "words": "split workspace down", "command": "vc-tabs.split-pick-down",
        }, {
            "group": "VC 2026", "title": "关闭所有工作区分屏",
            "words": "close all workspace splits", "command": "vc-tabs.split-close-all",
        }, {
            "group": "VC 2026", "title": "恢复 Codex 会话（跟随明暗，16 色）",
            "words": "resume codex adaptive theme", "command": "vc-tabs.codex-resume",
        }, {
            "group": "VC 2026", "title": "新建 Codex 会话（跟随明暗，16 色）",
            "words": "new codex adaptive theme", "command": "vc-tabs.codex-new",
        }]}, indent=2, ensure_ascii=False) + "\n",
    )
    _write_text(dst_dir / "sidebar.js", _patch_sidebar_js(_read_text(src_dir / "sidebar.js")))

    main_js = _read_text(src_dir / "main.js")
    main_js = _replace_once(
        main_js,
        'import { SIDEBAR, DEFAULT_SIDEBAR_WIDTH, expanded, findNode, railWidth, sidebarMode, sidebarWidthKey, resizeSidebar, rememberWidth, toggleSidebar, hideSidebar, showSidebar } from "./sidebar.js";',
        'import { SIDEBAR, DEFAULT_SIDEBAR_WIDTH, expanded, findNode, railWidth, sidebarMode, sidebarWidthKey, resizeSidebar, rememberWidth, toggleSidebar, hideSidebar, showSidebar, sidebarOnRight } from "./sidebar.js";\n'
        'import { NEON, tabAccentEdge, tabBottomGlow, navEdge } from "./vc-theme.js";\n'
        'import { SplitDragController } from "./split-drag.js";\n'
        'import { pickTerminalForSpace } from "./split-model.js";',
        "vc-tabs imports",
    )
    main_js = _replace_once(
        main_js,
        '    this.pressed = null;\n    this.scroll = ScrollHandle.new();',
        '    this.pressed = null;\n    this.splitDrag = new SplitDragController();\n    this.scroll = ScrollHandle.new();',
        "vc-tabs init splitDrag",
    )
    main_js = _replace_once(
        main_js,
        'return v_flex().id("hidden-tabs").track_focus(this.menu.focus).w_full().min_h(0).p(5).bg(t.popover).text_size(12.8)',
        'return v_flex().id("hidden-tabs").track_focus(this.menu.focus).w_full().min_h(0).p(5).bg(t.popover).border_1().border_color(t.border).rounded(6).text_size(12.5)',
        "vc-tabs hidden menu container",
    )
    main_js = _replace_once(
        main_js,
        'return h_flex().id(`hidden-tab-${tab.id}`).h(31).px(8).gap(9).rounded(7).items_center().flex_none()',
        'return h_flex().id(`hidden-tab-${tab.id}`).h(26).px(8).gap(8).rounded(4).items_center().flex_none()',
        "vc-tabs hidden menu row",
    )
    main_js = _replace_once(
        main_js,
        '    const lightsPadding = w?.platform === "macos" && w.titlebar === "none" && !w.fullscreen && root?.traffic_lights\n'
        '      ? Math.max(0, (root.traffic_lights[0] + 64) / settings().zoom - (sidebar?.hidden ? 0 : sidebar?.size?.px ?? 0))\n'
        '      : 0;',
        '    const rightSide = sidebarOnRight(root);\n'
        '    const lightsPadding = w?.platform === "macos" && w.titlebar === "none" && !w.fullscreen && root?.traffic_lights\n'
        '      ? Math.max(0, (root.traffic_lights[0] + 64) / settings().zoom - (rightSide || sidebar?.hidden ? 0 : sidebar?.size?.px ?? 0))\n'
        '      : 0;',
        "vc-tabs lightsPadding",
    )
    main_js = _replace_once(
        main_js,
        '    const compact = rowWidth - Math.max(11, lightsPadding) - 12 - captions - restore - 28 < 90;\n'
        '    const left = Math.max(compact ? 4 : 11, lightsPadding);\n'
        '    const right = compact ? 4 : 12;',
        '    const compact = rowWidth - Math.max(0, lightsPadding) - 8 - captions - restore - 28 < 90;\n'
        '    const left = Math.max(compact ? 4 : 0, lightsPadding);\n'
        '    const right = compact ? 4 : 8;',
        "vc-tabs padding",
    )
    main_js = _replace_once(
        main_js,
        '    const button = (id, icon, label, action, round = false, size = round ? 22 : 28) => div().id(id).size(size).flex_none().flex().items_center().justify_center()\n'
        '      .rounded(round ? size / 2 : 6).when(round, el => el.bg(t.raised)).text_color(t.muted).hover(s => s.bg(t.hover).text_color(t.foreground))',
        '    const button = (id, icon, label, action, round = false, size = round ? 22 : 26) => div().id(id).size(size).flex_none().flex().items_center().justify_center()\n'
        '      .rounded(round ? size / 2 : 4).when(round, el => el.bg(t.raised)).text_color(t.muted).hover(s => s.bg(t.hover).text_color(t.foreground))',
        "vc-tabs button",
    )
    main_js = _replace_once(
        main_js,
        '    const foot = side => svg(`mods/sheet-tabs/foot-${side}.svg`).size(9).absolute().bottom(0).text_color(sheetColor ?? t.background);\n'
        '    const item = (c, i) => {\n'
        '      const lead = allPanes.find(p => p.tab === c.id && p.program?.agent) ?? allPanes.find(p => p.tab === c.id);\n'
        '      const program = lead?.program;\n'
        '      const name = label(c, lead);\n'
        '      const programSheet = c.active && sheetColor;\n'
        '      const ink = c.active ? sheetInk ?? t.foreground : t.muted;\n'
        '      const squeeze = c.active && narrowTab;\n'
        '      const tab = h_flex().id(`tab-${c.id}`).h(TAB_HEIGHT).px(squeeze ? 4 : 13).gap(squeeze ? 4 : 7).rounded_t(9).items_center().flex_none().text_size(12.5)\n'
        '        .when(c.active, el => el.bg(sheetColor ?? t.background).font_medium()\n'
        '          .when(Number.isFinite(tabWidth), tab => tab.max_w(Math.max(0, tabWidth - (compact ? 0 : 18))).tooltip(name)))\n'
        '        .when(!programSheet, el => el.hover(s => s.bg(t.hover)))\n'
        '        .text_color(ink)',
        '    const item = (c, i) => {\n'
        '      const lead = allPanes.find(p => p.tab === c.id && p.program?.agent) ?? allPanes.find(p => p.tab === c.id);\n'
        '      const program = lead?.program;\n'
        '      const name = label(c, lead);\n'
        '      const programSheet = c.active && sheetColor;\n'
        '      const ink = c.active ? sheetInk ?? t.foreground : t.muted;\n'
        '      const squeeze = c.active && narrowTab;\n'
        '      const tab = h_flex().id(`tab-${c.id}`).relative().overflow_hidden().h(TAB_HEIGHT).px(squeeze ? 6 : 11).gap(squeeze ? 4 : 6)\n'
        '        .items_center().flex_none().text_size(12).border_r(1).border_color(t.border)\n'
        '        .when(c.active, el => el.bg(sheetColor ?? t.background).font_medium()\n'
        '          .when(!programSheet, active => active.child(tabBottomGlow()))\n'
        '          .child(tabAccentEdge())\n'
        '          .when(Number.isFinite(tabWidth), tab => tab.max_w(Math.max(0, tabWidth)).tooltip(name)))\n'
        '        .when(!c.active, el => el.bg(t.chrome))\n'
        '        .when(!programSheet, el => el.hover(s => s.bg(c.active ? t.background : t.hover).text_color(t.foreground)))\n'
        '        .text_color(ink)',
        "vc-tabs tab styling",
    )
    main_js = _replace_once(
        main_js,
        '      return h_flex().id(`tab-slot-${c.id}`).relative().h(TAB_HEIGHT).items_start().flex_none()\n'
        '        .when(c.active && !compact, el => el.px(9))\n'
        '        // A rename or status dot on this or an earlier tab can push the active one out.\n'
        '        .on_size_change((size, cx) => {\n'
        '          this.widths.set(c.id, size.width / settings().zoom);\n'
        '          if (i <= active) { this.scroll.scroll_to_item(active); cx.notify(); }\n'
        '          this.measure(cx);\n'
        '        })\n'
        '        .child(tab)\n'
        '        .when(c.active && !compact, el => el.child(foot("left").left(0)))\n'
        '        .when(c.active && !compact, el => el.child(foot("right").right(0)));',
        '      return h_flex().id(`tab-slot-${c.id}`).relative().h(TAB_HEIGHT).items_start().flex_none()\n'
        '        // A rename or status dot on this or an earlier tab can push the active one out.\n'
        '        .on_size_change((size, cx) => {\n'
        '          this.widths.set(c.id, size.width / settings().zoom);\n'
        '          if (i <= active) { this.scroll.scroll_to_item(active); cx.notify(); }\n'
        '          this.measure(cx);\n'
        '        })\n'
        '        .child(tab);',
        "vc-tabs tab-slot",
    )
    main_js = _replace_once(
        main_js,
        '      .child(h_flex().id(`more-${side}`).h(22).px(7).items_center().rounded(11).text_size(11.5).font_medium()\n'
        '        .bg(t.raised).text_color(t.muted).hover(s => s.bg(t.hover).text_color(t.foreground))\n'
        '        .accessibility_label(`${hidden.length} more tabs`).tooltip(`${hidden.length} more`)\n'
        '        .on_mouse_down("left", stop).on_click(() => openOverlay({ mod: "sheet-tabs", kind: "popup", width: 220,',
        '      .child(h_flex().id(`more-${side}`).h(20).px(7).items_center().rounded_full().text_size(11).font_semibold()\n'
        '        .bg(t.raised).border_1().border_color(t.border).text_color(NEON.end).hover(s => s.bg(t.hover).text_color(t.foreground))\n'
        '        .accessibility_label(`${hidden.length} more tabs`).tooltip(`${hidden.length} more`)\n'
        '        .on_mouse_down("left", stop).on_click(() => openOverlay({ mod: "vc-tabs", kind: "popup", width: 220,',
        "vc-tabs overflow pill",
    )
    main_js = _replace_once(
        main_js,
        '      return h_flex().id(`panel-${id}`).h(28).px(9).gap(6).flex_none().items_center().rounded(7)\n'
        '        .accessibility_label(label).when(!panelLabels, el => el.tooltip(label))\n'
        '        .text_size(12.5).when(on, el => el.bg(t.selected)).text_color(on ? t.foreground : t.muted)\n'
        '        .hover(s => s.bg(t.hover)).on_mouse_down("left", stop)\n'
        '        .on_click((_e, cx) => this.choosePanel(space, on ? null : id, cx)).child(svg(icon).size(14)).when(panelLabels, el => el.child(label));',
        '      return h_flex().id(`panel-${id}`).relative().overflow_hidden().h(24).px(8).gap(5).flex_none().items_center().rounded(4)\n'
        '        .accessibility_label(label).when(!panelLabels, el => el.tooltip(label))\n'
        '        .text_size(12).when(on, el => el.bg(t.selected).child(navEdge(NEON.start, NEON.middle, NEON.end)))\n'
        '        .text_color(on ? t.foreground : t.muted)\n'
        '        .hover(s => s.bg(t.hover).text_color(t.foreground)).on_mouse_down("left", stop)\n'
        '        .on_click((_e, cx) => this.choosePanel(space, on ? null : id, cx)).child(svg(icon).size(13)).when(panelLabels, el => el.child(label));',
        "vc-tabs panelButton",
    )
    main_js = _replace_once(
        main_js,
        '    return h_flex().id("sheet-tab-row").relative().size_full().min_w(0).pl(left).pr(right)',
        '    return h_flex().id("sheet-tab-row").relative().size_full().min_w(0).pl(left).pr(right).bg(t.chrome).border_b(1).border_color(t.border)',
        "vc-tabs root bar",
    )
    main_js = _replace_once(
        main_js,
        '        .on_mouse_down("left", (e, cx) => { cx.stop_propagation(); this.pressed = c.id; if (e.click_count === 2) run("tab.rename", { id: c.id }); })\n'
        '        .on_mouse_up("left", () => {\n'
        '          const from = this.pressed; this.pressed = null;\n'
        '          if (from && from !== c.id && shown.some(tab => tab.id === from)) run("tab.move", { id: from, index: i + 1 });\n'
        '          else run("tab.select", { id: c.id });\n'
        '        })',
        '        .on_mouse_down("left", (e, cx) => {\n'
        '          cx.stop_propagation();\n'
        '          this.pressed = c.id;\n'
        '          if (e.click_count === 2) { this.splitDrag.cancel(); run("tab.rename", { id: c.id }); }\n'
        '          else if (space) {\n'
        '            const picked = pickTerminalForSpace(space, allPanes, c.id);\n'
        '            this.splitDrag.begin({ kind: "tab", spaceId: space.id, tabId: c.id, terminal: picked.terminal, pinMode: c.active ? "workspace" : "terminal", label: `${space.name} · ${name}` }, e.position);\n'
        '          }\n'
        '        })\n'
        '        .on_mouse_up("left", () => {\n'
        '          if (this.splitDrag.isActiveWorkspaceDrop()) return;\n'
        '          this.splitDrag.cancel();\n'
        '          const from = this.pressed; this.pressed = null;\n'
        '          if (from && from !== c.id && shown.some(tab => tab.id === from)) run("tab.move", { id: from, index: i + 1 });\n'
        '          else run("tab.select", { id: c.id });\n'
        '        })',
        "vc-tabs tab drag handlers",
    )
    main_js = _replace_once(
        main_js,
        '      .on_window_mouse_move(e => { if (e.pressed_button !== "left") this.pressed = null; })\n'
        '      .on_mouse_up("left", () => { this.pressed = null; })',
        '      .on_window_mouse_move(e => {\n'
        '        if (e.pressed_button !== "left") { this.pressed = null; this.splitDrag.cancel(); return; }\n'
        '        this.splitDrag.move(e);\n'
        '      })\n'
        '      .on_window_mouse_up("left", e => {\n'
        '        if (this.splitDrag.end(e)) this.pressed = null;\n'
        '      })\n'
        '      .on_mouse_up("left", () => { this.pressed = null; this.splitDrag.cancel(); })',
        "vc-tabs window drag handlers",
    )
    main_js = _replace_once(
        main_js,
        '.child(Button.new("restore-sidebar").size(28).flex_none().flex().items_center().justify_center().rounded(6)',
        '.child(Button.new("restore-sidebar").size(24).flex_none().flex().items_center().justify_center().rounded(4)',
        "vc-tabs restore-sidebar button",
    )
    _write_text(dst_dir / "main.js", main_js)


def _patch_vc_side_main(text: str) -> str:
    text = _replace_once(
        text,
        'import { SIDEBAR, DEFAULT_SIDEBAR_WIDTH, expanded, findNode, sidebarMode, rememberWidth, toggleSidebar } from "./sidebar.js";',
        'import { SIDEBAR, DEFAULT_SIDEBAR_WIDTH, expanded, findNode, sidebarMode, rememberWidth, toggleSidebar, sidebarOnRight } from "./sidebar.js";\n'
        'import { neonBadge, blockedBadge } from "./vc-theme.js";',
        "vc-side main imports",
    )
    text = _replace_once(
        text,
        '  button(t, id, glyph, label, action) {\n'
        '    return h_flex().id(id).size(26).flex_none().items_center().justify_center().rounded(7)\n'
        '      .text_color(t.dim).hover(s => s.bg(t.hover).text_color(t.foreground)).cursor_pointer().tooltip(label)\n'
        '      .on_mouse_down("left", (_e, cx) => cx.stop_propagation()).on_click(action).child(icon(glyph, 15));\n'
        '  }',
        '  button(t, id, glyph, label, action) {\n'
        '    return h_flex().id(id).size(22).flex_none().items_center().justify_center().rounded(4)\n'
        '      .text_color(t.dim).hover(s => s.bg(t.hover).text_color(t.foreground)).cursor_pointer().tooltip(label)\n'
        '      .on_mouse_down("left", (_e, cx) => cx.stop_propagation()).on_click(action).child(icon(glyph, 14));\n'
        '  }',
        "vc-side button",
    )
    text = _replace_once(
        text,
        '  search(t, mac, width) {\n'
        '    const hint = formatShortcut(keys().find(k => k.section === "global" && k.action === "app.palette")?.keys, mac);\n'
        '    return h_flex().id("sheet-search").h(28).flex_1().min_w(0).items_center().px(9).gap(8).rounded(7)\n'
        '      .bg(t.hover).text_color(t.dim).hover(s => s.bg(t.selected).text_color(t.foreground)).cursor_pointer()\n'
        '      .on_mouse_down("left", (_e, cx) => cx.stop_propagation()).on_click(() => run("app.palette"))\n'
        '      .child(image("frame/welcome/herdr.png").size(16).rounded(4).flex_none())\n'
        '      .child(div().flex_1().min_w(0).truncate().text_size(12.5).child("Search or run"))\n'
        '      .when(Boolean(hint) && width >= 210, el => el.child(div().flex_none().text_size(11).child(hint)));\n'
        '  }',
        '  search(t, mac, width) {\n'
        '    const hint = formatShortcut(keys().find(k => k.section === "global" && k.action === "app.palette")?.keys, mac);\n'
        '    return h_flex().id("sheet-search").h(24).flex_1().min_w(0).items_center().px(8).gap(7).rounded(4)\n'
        '      .bg(t.input).border_1().border_color(t.border).text_color(t.muted)\n'
        '      .hover(s => s.bg(t.hover).border_color(t.accent).text_color(t.foreground)).cursor_pointer()\n'
        '      .on_mouse_down("left", (_e, cx) => cx.stop_propagation()).on_click(() => run("app.palette"))\n'
        '      .child(image("mods/vc-side/brand.svg").size(15).flex_none())\n'
        '      .child(div().flex_1().min_w(0).truncate().text_size(12).child("Search or run"))\n'
        '      .when(Boolean(hint) && width >= 210, el => el.child(div().flex_none().text_size(10.5).text_color(t.dim).child(hint)));\n'
        '  }',
        "vc-side search",
    )
    text = _replace_once(
        text,
        '  top(t, narrow, mac, width) {\n'
        '    const label = narrow ? "Expand sidebar" : sidebarMode() === "hide" ? "Hide sidebar" : "Fold sidebar";\n'
        '    const toggle = this.button(t, "sheet-sidebar-toggle", "sidebar", label,\n'
        '      toggleSidebar);\n'
        '    const hasLights = mac && !window()?.fullscreen;\n'
        '    if (narrow) {\n'
        '      // The bottom expand button stays clear of the native title bar at any zoom.\n'
        '      const rail = h_flex().size_full().justify_center();\n'
        '      return hasLights && window()?.titlebar === "none" ? rail : rail.pt(11).items_center().child(toggle);\n'
        '    }\n\n'
        '    // The window buttons take this row\'s left side, so the search field sits under them.\n'
        '    // pt(11): the row\'s middle meets the tab labels\' (46 - 35/2), one line across the top.\n'
        '    if (hasLights) return h_flex().size_full().pt(11).pr(8).items_center().justify_end().child(toggle);\n'
        '    return h_flex().size_full().pt(11).pl(10).pr(8).gap(3).items_center().child(this.search(t, mac, width)).child(toggle);\n'
        '  }',
        '  top(t, narrow, mac, width) {\n'
        '    const label = narrow ? "Expand sidebar" : sidebarMode() === "hide" ? "Hide sidebar" : "Fold sidebar";\n'
        '    const toggle = this.button(t, "sheet-sidebar-toggle", "sidebar", label, toggleSidebar);\n'
        '    const hasLights = mac && !window()?.fullscreen && !sidebarOnRight(layout());\n'
        '    if (narrow) {\n'
        '      const rail = h_flex().size_full().bg(t.chrome).border_b(1).border_color(t.border).justify_center();\n'
        '      return hasLights && window()?.titlebar === "none" ? rail : rail.items_center().child(toggle);\n'
        '    }\n'
        '    if (hasLights) return h_flex().size_full().px(8).bg(t.chrome).border_b(1).border_color(t.border).items_center().justify_end().child(toggle);\n'
        '    return h_flex().size_full().px(8).gap(5).bg(t.chrome).border_b(1).border_color(t.border).items_center().child(this.search(t, mac, width)).child(toggle);\n'
        '  }',
        "vc-side top",
    )
    text = _replace_once(
        text,
        '  agentsTitle(t) {\n'
        '    const list = agents();\n'
        '    const needs = groupedBySpace() ? list.filter(a => a.status === "blocked").length : 0;\n'
        '    return h_flex().gap(6).items_center().child("Agents")\n'
        '      .when(list.length > 0, el => el.child(div().text_color(t.dim).opacity(0.8).child(String(list.length))))\n'
        '      .when(needs > 0, el => el.child(div().text_color(t.blocked).child(`${needs} ${needs === 1 ? "needs" : "need"} you`)));\n'
        '  }',
        '  agentsTitle(t) {\n'
        '    const list = agents();\n'
        '    const needs = groupedBySpace() ? list.filter(a => a.status === "blocked").length : 0;\n'
        '    return h_flex().gap(6).items_center().child("AGENTS")\n'
        '      .when(list.length > 0, el => el.child(neonBadge(String(list.length))))\n'
        '      .when(needs > 0, el => el.child(blockedBadge(`${needs} ${needs === 1 ? "needs" : "need"} you`)));\n'
        '  }',
        "vc-side agentsTitle",
    )
    text = _replace_once(
        text,
        '  heading(t, title) {\n'
        '    return h_flex().h(30).flex_none().px(8).items_center().justify_between()\n'
        '      .text_size(11.5).font_medium().text_color(t.dim).child(title);\n'
        '  }',
        '  heading(t, title) {\n'
        '    return h_flex().h(26).flex_none().px(7).items_center().justify_between()\n'
        '      .text_size(11).font_semibold().text_color(t.muted).child(title);\n'
        '  }',
        "vc-side heading",
    )
    text = _replace_once(
        text,
        '    const openMachines = () => openOverlay({ mod: "sheet-side", kind: "popup", width: 220, height: 320,',
        '    const openMachines = () => openOverlay({ mod: "vc-side", kind: "popup", width: 220, height: 320,',
        "vc-side openMachines",
    )
    text = _replace_once(
        text,
        '    // A hairline like the one over Agents: a long list ends here instead of running into the footer.\n'
        '    return h_flex().size_full().px(8).items_center().justify_between().border_t(1).border_color(t.border)\n'
        '      .child(h_flex().id("sheet-machines").h(28).min_w(0).px(8).gap(9).items_center().rounded(7)\n'
        '        .text_size(12.5).text_color(t.muted).hover(s => s.bg(t.hover).text_color(t.foreground)).cursor_pointer().on_click(openMachines)\n'
        '        .child(icon(machine ? "server" : "monitor", 15))\n'
        '        .child(div().min_w(0).truncate().child(label)).child(icon("chevron-down", 13)))\n'
        '      .child(settings);',
        '    return h_flex().size_full().px(8).items_center().justify_between().bg(t.chrome).border_t(1).border_color(t.border)\n'
        '      .child(h_flex().id("sheet-machines").h(22).min_w(0).px(6).gap(6).items_center().rounded(4)\n'
        '        .text_size(12).text_color(t.muted).hover(s => s.bg(t.hover).text_color(t.foreground)).cursor_pointer().on_click(openMachines)\n'
        '        .child(icon(machine ? "server" : "monitor", 14))\n'
        '        .child(div().min_w(0).truncate().child(label)).child(icon("chevron-down", 12)))\n'
        '      .child(settings);',
        "vc-side footer",
    )
    text = _replace_once(
        text,
        '    const searchRow = mac && !narrow && !window()?.fullscreen;',
        '    const searchRow = mac && !narrow && !window()?.fullscreen && !sidebarOnRight(layout());',
        "vc-side spaceList searchRow",
    )
    text = _replace_once(
        text,
        '  cancelSpaceDrag(cx) {\n'
        '    if (this.spaces.pressed === null) return;\n'
        '    this.spaces.pressed = this.spaces.over = null;\n'
        '    cx.notify();\n'
        '  }',
        '  cancelSpaceDrag(cx) {\n'
        '    this.spaces.cancelDrag(cx);\n'
        '  }',
        "vc-side cancelSpaceDrag",
    )
    text = _replace_once(
        text,
        '    return v_flex().size_full().min_h(0).text_size(13)\n'
        '      .on_window_mouse_move((e, cx) => {\n'
        '        if (e.pressed_button !== "left") this.cancelSpaceDrag(cx);\n'
        '      })\n'
        '      .when(searchRow, el => el.child(h_flex().flex_none().px(8).child(this.search(t, mac, width))))\n'
        '      .child(this.heading(t, narrow ? "" : "Spaces").mt(1).mx(narrow ? 0 : 8)\n'
        '        .when(narrow, el => el.justify_center().px(0))\n'
        '        .child(this.button(t, "sheet-new-space", "plus", "New space", () => run("space.new"))))\n'
        '      .child(v_flex().id("sheet-spaces").flex_1().min_h(0).px(narrow ? 0 : 8)',
        '    return v_flex().size_full().min_h(0).bg(t.chrome).text_size(12.5)\n'
        '      .on_window_mouse_move((e, cx) => {\n'
        '        this.spaces.onWindowMouseMove(e, cx);\n'
        '      })\n'
        '      .on_window_mouse_up("left", (e, cx) => {\n'
        '        this.spaces.onWindowMouseUp(e, cx);\n'
        '      })\n'
        '      .when(searchRow, el => el.child(h_flex().flex_none().px(6).pt(4).pb(2).child(this.search(t, mac, width))))\n'
        '      .child(this.heading(t, narrow ? "" : "SPACES").mx(narrow ? 0 : 4)\n'
        '        .when(narrow, el => el.justify_center().px(0))\n'
        '        .child(this.button(t, "sheet-new-space", "plus", "New space", () => run("space.new"))))\n'
        '      .child(v_flex().id("sheet-spaces").flex_1().min_h(0).px(narrow ? 0 : 4)',
        "vc-side spaceList container",
    )
    text = _replace_once(
        text,
        '    return v_flex().size_full().min_h(0).text_size(13)\n'
        '      .when(!narrow, el => el.child(this.heading(t, this.agentsTitle(t)).mx(8).mt(6).child(sort)))\n'
        '      .when(!narrow && agents().length === 0, el => el.child(div().px(16).text_size(12).line_height("18px").text_color(t.dim)\n'
        '        .tooltip("Older versions and agents inside tmux may not report it.")\n'
        '        .child("Agents show up here once they report their status.")))\n'
        '      .child(v_flex().id("sheet-agents").flex_1().min_h(0).px(narrow ? 0 : 8)',
        '    return v_flex().size_full().min_h(0).bg(t.chrome).text_size(12.5)\n'
        '      .on_window_mouse_move((e, cx) => {\n'
        '        this.agents.onWindowMouseMove(e, cx);\n'
        '      })\n'
        '      .on_window_mouse_up("left", (e, cx) => {\n'
        '        this.agents.onWindowMouseUp(e, cx);\n'
        '      })\n'
        '      .when(!narrow, el => el.child(this.heading(t, this.agentsTitle(t)).mx(4).mt(2).child(sort)))\n'
        '      .when(!narrow && agents().length === 0, el => el.child(div().px(12).py(4).text_size(11.5).line_height("16px").text_color(t.dim)\n'
        '        .tooltip("Older versions and agents inside tmux may not report it.")\n'
        '        .child("Agents show up here once they report their status.")))\n'
        '      .child(v_flex().id("sheet-agents").flex_1().min_h(0).px(narrow ? 0 : 4)\n'
        '        .on_mouse_up("left", (_e, cx) => this.agents.cancelDrag(cx))',
        "vc-side agentList container",
    )
    return text


def _patch_vc_side_spaces(text: str) -> str:
    text = _replace_once(
        text,
        'import { spaces, machines, panes, run, openOverlay, exec, hc, shared, setShared, watchFolder, window, checking, layoutOptions } from "herdr";',
        'import { spaces, machines, panes, layout, run, openOverlay, exec, hc, shared, setShared, watchFolder, window, checking, layoutOptions } from "herdr";\n'
        'import { selectedWash } from "./vc-theme.js";\n'
        'import { SplitDragController } from "./split-drag.js";\n'
        'import { listSplitSlots } from "./split-model.js";\n'
        'import { focusOrOpenInSplit } from "./split-sync.js";',
        "vc-side spaces imports",
    )
    text = _replace_once(
        text,
        '    this.pressed = null;\n    this.over = null;',
        '    this.pressed = null;\n    this.over = null;\n    this.splitDrag = new SplitDragController();',
        "vc-side spaces init splitDrag",
    )
    text = _replace_once(
        text,
        'openOverlay({ mod: "sheet-side", kind: "popup", width: 216, height: 260, props: { menu: "space", space: w.id } });',
        'openOverlay({ mod: "vc-side", kind: "popup", width: 216, height: 340, props: { menu: "space", space: w.id } });',
        "vc-side spaces menu mod",
    )
    text = _replace_once(
        text,
        '  orderingDue(now, ms) {',
        '  cancelDrag(cx) {\n'
        '    this.splitDrag.cancel();\n'
        '    if (this.pressed === null && this.over === null) return;\n'
        '    this.pressed = this.over = null;\n'
        '    cx.notify();\n'
        '  }\n\n'
        '  onWindowMouseMove(e, cx) {\n'
        '    if (this.pressed === null) return;\n'
        '    if (e.pressed_button !== "left") { this.cancelDrag(cx); return; }\n'
        '    if (this.splitDrag.move(e) && this.over !== null) {\n'
        '      this.over = null;\n'
        '      cx.notify();\n'
        '    } else if (!this.splitDrag.active) {\n'
        '      this.cancelDrag(cx);\n'
        '    }\n'
        '  }\n\n'
        '  onWindowMouseUp(e, cx) {\n'
        '    if (this.pressed === null) return;\n'
        '    if (this.splitDrag.end(e)) {\n'
        '      this.pressed = this.over = null;\n'
        '      cx.notify();\n'
        '      return;\n'
        '    }\n'
        '    const b = e?.bounds, p = e?.position;\n'
        '    if (b && p && (p.x < b.x || p.x > b.x + b.width || p.y < b.y || p.y > b.y + b.height)) {\n'
        '      this.cancelDrag(cx);\n'
        '    }\n'
        '  }\n\n'
        '  orderingDue(now, ms) {',
        "vc-side spaces drag methods",
    )
    text = _replace_once(
        text,
        '      .on_mouse_down("left", () => {\n'
        '        this.pressed = w.id;\n'
        '        this.over = w.id;\n'
        '      })',
        '      .on_mouse_down("left", (e) => {\n'
        '        if (!this.splitDrag.begin({ kind: "space", spaceId: w.id, pinMode: "workspace", label: w.name }, e.position)) return;\n'
        '        this.pressed = w.id;\n'
        '        this.over = w.id;\n'
        '      })',
        "vc-side spaces row mouse down",
    )
    text = _replace_once(
        text,
        '      .on_mouse_up("left", (_e, cx) => {\n'
        '        const from = this.pressed;\n'
        '        const over = this.over;\n'
        '        this.pressed = null;\n'
        '        this.over = null;\n'
        '        if (from !== null && over === w.id && from !== w.id) {\n'
        '          const index = spaces().findIndex(s => s.id === w.id);\n'
        '          if (index !== -1) run("space.move", { id: from, index: index + 1 });\n'
        '        } else if (from === w.id) run("space.select", { id: w.id });',
        '      .on_mouse_up("left", (_e, cx) => {\n'
        '        if (this.splitDrag.isActiveWorkspaceDrop()) return;\n'
        '        this.splitDrag.cancel();\n'
        '        const from = this.pressed;\n'
        '        const over = this.over;\n'
        '        this.pressed = null;\n'
        '        this.over = null;\n'
        '        if (from !== null && over === w.id && from !== w.id) {\n'
        '          const index = spaces().findIndex(s => s.id === w.id);\n'
        '          if (index !== -1) run("space.move", { id: from, index: index + 1 });\n'
        '        } else if (from === w.id && !focusOrOpenInSplit({ spaceId: w.id })) run("space.select", { id: w.id });',
        "vc-side spaces row mouse up",
    )
    text = _replace_once(
        text,
        '      .on_click(() => run("space.select", { id: w.id }))\n'
        '      .on_mouse_down("right", () => this.menu(w))',
        '      .on_mouse_down("left", (e) => {\n'
        '        if (!this.splitDrag.begin({ kind: "space", spaceId: w.id, pinMode: "workspace", label: w.name }, e.position)) return;\n'
        '        this.pressed = w.id;\n'
        '        this.over = w.id;\n'
        '      })\n'
        '      .on_mouse_up("left", (_e, cx) => {\n'
        '        if (this.splitDrag.isActiveWorkspaceDrop()) return;\n'
        '        const from = this.pressed;\n'
        '        this.cancelDrag(cx);\n'
        '        if (from === w.id && !focusOrOpenInSplit({ spaceId: w.id })) run("space.select", { id: w.id });\n'
        '      })\n'
        '      .on_mouse_down("right", () => this.menu(w))',
        "vc-side spaces compact drag",
    )
    text = _replace_once(
        text,
        '      .px(8)\n'
        '      .h(tree ? 28 : 30)\n'
        '      .flex_none()\n'
        '      .justify_center()\n'
        '      .rounded(7)\n'
        '      .when(on, (el) => el.bg(t.selected))\n'
        '      .when(!on, (el) => el.hover((s) => s.bg(t.hover)))',
        '      .px(7)\n'
        '      .h(tree ? 24 : 26)\n'
        '      .flex_none()\n'
        '      .justify_center()\n'
        '      .rounded(4)\n'
        '      .overflow_hidden()\n'
        '      .when(on, (el) => el.bg(t.selected).child(selectedWash()))\n'
        '      .when(!on, (el) => el.hover((s) => s.bg(t.hover)))',
        "vc-side spaces row container",
    )
    text = _replace_once(
        text,
        '        h_flex()\n'
        '          .gap(9)\n'
        '          .items_center()\n'
        '          .when(Boolean(tree), el => el.pl(22).child(svg("mods/workspace-chrome/branch.svg").size(13).flex_none().text_color(t.dim)))\n'
        '          .when(!tree && letters, el => el.child(letterMark(w.name, fill, 18, 10.5)))\n'
        '          .when(!tree && !letters, el => el.child(h_flex().w(15).flex_none().items_center().justify_center()\n'
        '            .child(emoji ? div().text_size(13).child(emoji) : div().size(9).rounded(3).bg(fill))))\n'
        '          .child(div().flex_initial().min_w(SIDE_MIN).truncate().text_color(on ? t.foreground : t.muted).child(emoji && !tree ? w.name.slice(emoji.length).trimStart() : w.name))',
        '        h_flex()\n'
        '          .relative()\n'
        '          .gap(7)\n'
        '          .items_center()\n'
        '          .when(Boolean(tree), el => el.pl(18).child(svg("mods/workspace-chrome/branch.svg").size(12).flex_none().text_color(t.dim)))\n'
        '          .when(!tree && letters, el => el.child(letterMark(w.name, fill, 17, 10)))\n'
        '          .when(!tree && !letters, el => el.child(h_flex().w(14).flex_none().items_center().justify_center()\n'
        '            .child(emoji ? div().text_size(12.5).child(emoji) : div().size(8).rounded(2).bg(fill))))\n'
        '          .child(div().flex_initial().min_w(SIDE_MIN).truncate().when(on, el => el.font_medium()).text_color(on ? t.foreground : t.muted).child(emoji && !tree ? w.name.slice(emoji.length).trimStart() : w.name))\n'
        '          .when(this.splitSpaceIds?.has(w.id), el => el.child(div().size(5).rounded_full().bg(t.working).flex_none().tooltip("已在分屏中显示")))',
        "vc-side spaces row content",
    )
    text = _replace_once(
        text,
        '  rows(t, collapsed, sp) {\n'
        '    const ms = machines();',
        '  rows(t, collapsed, sp) {\n'
        '    this.splitSpaceIds = new Set(listSplitSlots(layout()).filter(s => s.pinMode !== "terminal" && s.space).map(s => s.space));\n'
        '    const ms = machines();',
        "vc-side spaces track split slots",
    )
    return text


def _patch_vc_side_agents(text: str) -> str:
    text = _replace_once(
        text,
        'import { agents, terminals, panes, focused, spaces, hc, run, shared, setAgentOrder, window, layoutOptions } from "herdr";',
        'import { agents, terminals, panes, focused, spaces, hc, openOverlay, run, shared, setAgentOrder, window, layoutOptions } from "herdr";\n'
        'import { selectedWash, blockedBadge } from "./vc-theme.js";\n'
        'import { SplitDragController } from "./split-drag.js";\n'
        'import { focusOrOpenInSplit } from "./split-sync.js";',
        "vc-side agents imports",
    )
    text = _replace_once(
        text,
        '    this.restoringPins = new Set();',
        '    this.restoringPins = new Set();\n'
        '    this.pressed = null;\n'
        '    this.splitDrag = new SplitDragController();',
        "vc-side agents init splitDrag",
    )
    text = _replace_once(
        text,
        '  restorePins(all) {',
        '  cancelDrag(_cx) {\n'
        '    this.splitDrag.cancel();\n'
        '    this.pressed = null;\n'
        '  }\n\n'
        '  onWindowMouseMove(e, cx) {\n'
        '    if (!this.pressed) return;\n'
        '    if (e.pressed_button !== "left") { this.cancelDrag(cx); return; }\n'
        '    this.splitDrag.move(e);\n'
        '    if (!this.splitDrag.active) this.pressed = null;\n'
        '  }\n\n'
        '  onWindowMouseUp(e, cx) {\n'
        '    if (!this.pressed) return;\n'
        '    if (this.splitDrag.end(e)) { this.pressed = null; return; }\n'
        '    const b = e?.bounds, p = e?.position;\n'
        '    if (b && p && (p.x < b.x || p.x > b.x + b.width || p.y < b.y || p.y > b.y + b.height)) {\n'
        '      this.cancelDrag(cx);\n'
        '    }\n'
        '  }\n\n'
        '  menu(item) {\n'
        '    openOverlay({ mod: "vc-side", kind: "popup", width: 216, height: item.pane ? 204 : 172,\n'
        '      props: { menu: "agent", ...item } });\n'
        '  }\n\n'
        '  restorePins(all) {',
        "vc-side agents drag methods",
    )
    text = _replace_once(
        text,
        'function mark(t, status, compact = false) {\n'
        '  if (status === "blocked") return h_flex().h(18).px(compact ? 4 : 6).flex_none().items_center().justify_center().rounded(5)\n'
        '    .bg(t.blocked + "26").text_color(t.blocked).text_size(10.5).font_semibold().child(compact ? "!" : "Needs you");',
        'function mark(t, status, compact = false) {\n'
        '  if (status === "blocked") return blockedBadge(compact ? "!" : "Needs you", compact);',
        "vc-side agents blocked mark",
    )
    text = _replace_once(
        text,
        '    return h_flex().id(`agent-${a.address}`).h(30).px(8).gap(7).rounded(7).flex_none().items_center()\n'
        '      .when(a.focused, el => el.bg(t.selected))',
        '    return h_flex().id(`agent-${a.address}`).relative().overflow_hidden().h(26).px(7).gap(6).rounded(4).flex_none().items_center()\n'
        '      .when(a.focused, el => el.bg(t.selected).child(selectedWash()))',
        "vc-side agents row",
    )
    text = _replace_once(
        text,
        '      .on_click(() => run("pane.focus", { pane: a.pane }))\n'
        '      .when(Boolean(pic), el => el.child(div().id(`agent-icon-${a.address}`).flex_none().child(pic)\n'
        '        .when(members.length > 0 && !forced, icon => icon.on_click(toggle))))',
        '      .on_mouse_down("left", (e) => {\n'
        '        const payload = {\n'
        '          kind: "agent", pane: a.pane, spaceId: a.space, tabId: a.tab,\n'
        '          terminal: a.address, listed: true, pinMode: "workspace",\n'
        '          label: [a.space_name, detail || title].filter(Boolean).join(" · "),\n'
        '        };\n'
        '        if (!this.splitDrag.begin(payload, e.position)) return;\n'
        '        this.pressed = payload;\n'
        '      })\n'
        '      .on_mouse_up("left", (_e, cx) => {\n'
        '        if (this.splitDrag.isActiveWorkspaceDrop()) return;\n'
        '        const pressed = this.pressed;\n'
        '        this.cancelDrag(cx);\n'
        '        if (pressed?.terminal === a.address && !focusOrOpenInSplit({ spaceId: a.space, tabId: a.tab, terminal: a.address, pane: a.pane, listed: true })) run("pane.focus", { pane: a.pane });\n'
        '      })\n'
        '      .on_mouse_down("right", (_e, cx) => {\n'
        '        cx.stop_propagation();\n'
        '        this.menu({ space: a.space, tab: a.tab, terminal: a.address, pane: a.pane,\n'
        '          pinned: Boolean(a.pinned), listed: true });\n'
        '      })\n'
        '      .when(Boolean(pic), el => el.child(div().id(`agent-icon-${a.address}`).flex_none().child(pic)\n'
        '        .when(members.length > 0 && !forced, icon => icon.on_mouse_down("left", (_e, cx) => cx.stop_propagation()).on_click(toggle))))',
        "vc-side agents row drag handlers",
    )
    text = _replace_once(
        text,
        '          .on_click(toggle).tooltip(folded ? "Show helpers" : "Hide helpers"))',
        '          .on_mouse_down("left", (_e, cx) => cx.stop_propagation())\n'
        '          .on_click(toggle).tooltip(folded ? "Show helpers" : "Hide helpers"))',
        "vc-side agents helper fold stop drag",
    )
    text = _replace_once(
        text,
        '          .tooltip(a.pinned ? "Unpin" : "Pin to the top")\n'
        '          .on_click((_e, cx) => {',
        '          .tooltip(a.pinned ? "Unpin" : "Pin to the top")\n'
        '          .on_mouse_down("left", (_e, cx) => cx.stop_propagation())\n'
        '          .on_click((_e, cx) => {',
        "vc-side agents pin stop drag",
    )
    text = _replace_once(
        text,
        '  subRow(t, parent, { terminal: k, status, lines }, shown, listed, byPriority) {\n'
        '    const pic = appIcon(k.program, 14, t);\n'
        '    return h_flex().id(`helper-${parent}-${k.address}`).h(26).pl(28).pr(8).rounded(7).flex_none().items_center()\n'
        '      .when(k.address === shown, el => el.bg(t.selected)).hover(s => s.bg(t.hover)).cursor_pointer()\n'
        '      .on_click(() => run(listed.has(k.address) ? "pane.focus" : "terminal.peek", { terminal: k.address }))\n'
        '      .children(lines.map(line => div().self_start().mt(-4).w(9).h(17).mr(4).flex_none()\n'
        '        .when(Boolean(line), el => el.border_l(1.5).border_color(t.input))',
        '  subRow(t, parent, { terminal: k, status, lines }, shown, listed, byPriority, parentAgent) {\n'
        '    const pic = appIcon(k.program, 14, t);\n'
        '    return h_flex().id(`helper-${parent}-${k.address}`).relative().overflow_hidden().h(24).pl(24).pr(7).rounded(4).flex_none().items_center()\n'
        '      .when(k.address === shown, el => el.bg(t.selected).child(selectedWash())).hover(s => s.bg(t.hover)).cursor_pointer()\n'
        '      .on_mouse_down("left", (e) => {\n'
        '        const name = k.name || k.template || k.program?.name || k.address;\n'
        '        const payload = {\n'
        '          kind: "agent", pane: null, spaceId: parentAgent?.space ?? null,\n'
        '          tabId: parentAgent?.tab ?? null, terminal: k.address,\n'
        '          listed: listed.has(k.address), pinMode: listed.has(k.address) ? "workspace" : "terminal", label: name,\n'
        '        };\n'
        '        if (!this.splitDrag.begin(payload, e.position)) return;\n'
        '        this.pressed = payload;\n'
        '      })\n'
        '      .on_mouse_up("left", (_e, cx) => {\n'
        '        if (this.splitDrag.isActiveWorkspaceDrop()) return;\n'
        '        const pressed = this.pressed;\n'
        '        this.cancelDrag(cx);\n'
        '        if (pressed?.terminal === k.address && !focusOrOpenInSplit({ spaceId: parentAgent?.space ?? null, tabId: parentAgent?.tab ?? null, terminal: k.address, pane: null, listed: listed.has(k.address) })) run(listed.has(k.address) ? "pane.focus" : "terminal.peek", { terminal: k.address });\n'
        '      })\n'
        '      .on_mouse_down("right", (_e, cx) => {\n'
        '        cx.stop_propagation();\n'
        '        this.menu({ space: parentAgent?.space ?? null, tab: parentAgent?.tab ?? null,\n'
        '          terminal: k.address, pane: null, pinned: false, listed: listed.has(k.address) });\n'
        '      })\n'
        '      .children(lines.map(line => div().self_start().mt(-4).w(9).h(16).mr(4).flex_none()\n'
        '        .when(Boolean(line), el => el.border_l(1.5).border_color(t.border))',
        "vc-side agents subRow",
    )
    text = _replace_once(
        text,
        '.tooltip(`${a.space_name} · ${a.tab_name}`).on_click(() => run("pane.focus", { pane: a.pane }))',
        '.tooltip(`${a.space_name} · ${a.tab_name}`)\n'
        '      .on_mouse_down("left", (e) => {\n'
        '        const payload = {\n'
        '          kind: "agent", pane: a.pane, spaceId: a.space, tabId: a.tab,\n'
        '          terminal: a.address, listed: true, pinMode: "workspace",\n'
        '          label: [a.space_name, a.program?.name || a.tab_name].filter(Boolean).join(" · "),\n'
        '        };\n'
        '        if (!this.splitDrag.begin(payload, e.position)) return;\n'
        '        this.pressed = payload;\n'
        '      })\n'
        '      .on_mouse_up("left", (_e, cx) => {\n'
        '        if (this.splitDrag.isActiveWorkspaceDrop()) return;\n'
        '        const pressed = this.pressed;\n'
        '        this.cancelDrag(cx);\n'
        '        if (pressed?.terminal === a.address && !focusOrOpenInSplit({ spaceId: a.space, tabId: a.tab, terminal: a.address, pane: a.pane, listed: true })) run("pane.focus", { pane: a.pane });\n'
        '      })\n'
        '      .on_mouse_down("right", (_e, cx) => {\n'
        '        cx.stop_propagation();\n'
        '        this.menu({ space: a.space, tab: a.tab, terminal: a.address, pane: a.pane,\n'
        '          pinned: Boolean(a.pinned), listed: true });\n'
        '      })',
        "vc-side agents rail drag handlers",
    )
    text = _replace_once(
        text,
        '...(folded ? [] : kids.map(k => this.subRow(t, a.address, k, shown, listed, byPriority)))];',
        '...(folded ? [] : kids.map(k => this.subRow(t, a.address, k, shown, listed, byPriority, a)))];',
        "vc-side agents subRow parentAgent arg",
    )
    text = _replace_once(
        text,
        '      const header = h_flex().id(`agent-section-${id}`).mt(4).h(26).px(8).gap(7).flex_none().items_center().text_size(11.5)\n'
        '        .text_color(idle ? t.muted : t[state] ?? t.dim).child(div().font_medium().truncate().child(label))\n'
        '        .when(byPriority || !open, el => el.child(div().text_color(t.dim).child(String(members.length))))\n'
        '        .rounded(7).hover(s => s.bg(t.hover)).cursor_pointer()',
        '      const header = h_flex().id(`agent-section-${id}`).mt(2).h(23).px(7).gap(6).flex_none().items_center().text_size(11)\n'
        '        .text_color(idle ? t.muted : t[state] ?? t.dim).child(div().font_semibold().truncate().child(label))\n'
        '        .when(byPriority || !open, el => el.child(div().text_color(t.dim).child(String(members.length))))\n'
        '        .rounded(4).hover(s => s.bg(t.hover)).cursor_pointer()',
        "vc-side agents section header",
    )
    return text


def _patch_vc_side_menus(text: str) -> str:
    text = _replace_once(
        text,
        'import { coreMachines, DEFAULT_COLOR, PALETTE, markFill, place } from "./spaces.js";',
        'import { coreMachines, DEFAULT_COLOR, PALETTE, markFill, place } from "./spaces.js";\n'
        'import { SPLIT_SLOT_PREFIX } from "./split-model.js";\n'
        'import { closeWorkspaceSplit, findVisibleOwner, focusOrOpenInSplit, splitSpaceAt, swapSlotWithMain } from "./split-sync.js";',
        "vc-side menu imports",
    )
    text = _replace_once(
        text,
        '    if (options.menu !== "space") {\n'
        '      this.scroll = ScrollHandle.new();\n'
        '      cx.spawn(async cx => {\n'
        '        try { this.coreMachines = await coreMachines(); cx.notify(); } catch {}\n'
        '      });\n'
        '      return;\n'
        '    }',
        '    if (options.menu !== "space") {\n'
        '      this.scroll = ScrollHandle.new();\n'
        '      if (options.menu === "machines") {\n'
        '        cx.spawn(async cx => {\n'
        '          try { this.coreMachines = await coreMachines(); cx.notify(); } catch {}\n'
        '        });\n'
        '      }\n'
        '      return;\n'
        '    }',
        "vc-side menu constructor",
    )
    text = _replace_once(
        text,
        '  spaceItems() {',
        '  agentItems() {\n'
        '    const { space, tab, terminal, pane, pinned, listed } = this.options;\n'
        '    const close = () => closeOverlay(props().overlay);\n'
        '    const pinMode = !pane && terminal && !listed ? "terminal" : "workspace";\n'
        '    const owner = findVisibleOwner({ spaceId: space ?? null, terminal, pinMode });\n'
        '    const inSplit = typeof owner === "string" && owner.startsWith(SPLIT_SLOT_PREFIX);\n'
        '    const splitSlotId = inSplit ? owner.slice(SPLIT_SLOT_PREFIX.length) : null;\n'
        '    const splitActions = owner === null ? [\n'
        '      { label: "向右分屏", icon: "panel-right", action: () => {\n'
        '        close();\n'
        '        splitSpaceAt({ targetId: "main", direction: "right", spaceId: space ?? null, tabId: tab ?? null, terminal, pinMode }).catch(() => {});\n'
        '      } },\n'
        '      { label: "向下分屏", icon: "panel-bottom", action: () => {\n'
        '        close();\n'
        '        splitSpaceAt({ targetId: "main", direction: "down", spaceId: space ?? null, tabId: tab ?? null, terminal, pinMode }).catch(() => {});\n'
        '      } },\n'
        '    ] : inSplit ? [\n'
        '      { label: "聚焦分屏", icon: "terminal", action: () => {\n'
        '        close();\n'
        '        focusOrOpenInSplit({ spaceId: space ?? null, tabId: tab ?? null, terminal, pane, listed });\n'
        '      } },\n'
        '      { label: "与主工作区交换", icon: "panel-left", action: () => {\n'
        '        close();\n'
        '        swapSlotWithMain({ slotId: splitSlotId }).catch(() => {});\n'
        '      } },\n'
        '      { label: "关闭分屏", icon: "x", action: () => {\n'
        '        close();\n'
        '        closeWorkspaceSplit(splitSlotId).catch(() => {});\n'
        '      } },\n'
        '    ] : [];\n'
        '    return [\n'
        '      ...splitActions,\n'
        '      ...(!inSplit ? [{ label: "聚焦", icon: "terminal", action: () => {\n'
        '        close();\n'
        '        if (pane) run("pane.focus", { pane });\n'
        '        else run(listed ? "pane.focus" : "terminal.peek", { terminal });\n'
        '      } }] : []),\n'
        '      ...(pane ? [{ label: pinned ? "取消置顶" : "置顶", icon: pinned ? "pin-off" : "pin", separated: true, action: () => {\n'
        '        close();\n'
        '        run("terminal.pin", { terminal, pinned: !pinned });\n'
        '      } }] : []),\n'
        '    ];\n'
        '  }\n\n'
        '  spaceItems() {',
        "vc-side menu agentItems",
    )
    text = _replace_once(
        text,
        '    const menu = this.options.menu === "space" ? this.spaceItems() : this.machines();',
        '    const menu = this.options.menu === "space" ? this.spaceItems() : this.options.menu === "agent" ? this.agentItems() : this.machines();',
        "vc-side menu dispatch",
    )
    text = _replace_once(
        text,
        '      command("Rename", "square-pen", "space.rename"),',
        '      command("Rename", "square-pen", "space.rename"),\n'
        '      ...(() => {\n'
        '        const owner = findVisibleOwner({ spaceId: id, pinMode: "workspace" });\n'
        '        if (owner === "main") return [];\n'
        '        if (typeof owner === "string" && owner.startsWith(SPLIT_SLOT_PREFIX)) {\n'
        '          const slotId = owner.slice(SPLIT_SLOT_PREFIX.length);\n'
        '          return [\n'
        '            { label: "聚焦分屏", icon: "terminal", action: () => {\n'
        '              closeOverlay(props().overlay);\n'
        '              focusOrOpenInSplit({ spaceId: id });\n'
        '            } },\n'
        '            { label: "与主工作区交换", icon: "panel-left", action: () => {\n'
        '              closeOverlay(props().overlay);\n'
        '              swapSlotWithMain({ slotId }).catch(() => {});\n'
        '            } },\n'
        '            { label: "关闭分屏", icon: "x", action: () => {\n'
        '              closeOverlay(props().overlay);\n'
        '              closeWorkspaceSplit(slotId).catch(() => {});\n'
        '            } },\n'
        '          ];\n'
        '        }\n'
        '        return [\n'
        '          { label: "向右分屏", icon: "panel-right", action: () => {\n'
        '            closeOverlay(props().overlay);\n'
        '            splitSpaceAt({ targetId: "main", direction: "right", spaceId: id, pinMode: "workspace" }).catch(() => {});\n'
        '          } },\n'
        '          { label: "向下分屏", icon: "panel-bottom", action: () => {\n'
        '            closeOverlay(props().overlay);\n'
        '            splitSpaceAt({ targetId: "main", direction: "down", spaceId: id, pinMode: "workspace" }).catch(() => {});\n'
        '          } },\n'
        '        ];\n'
        '      })(),',
        "vc-side menu split items",
    )
    text = _replace_once(
        text,
        'return v_flex().id("sheet-side-menu").track_focus(this.focus).w_full().min_h(0).p(5).bg(t.popover).text_size(12.8)',
        'return v_flex().id("sheet-side-menu").track_focus(this.focus).w_full().min_h(0).p(5).bg(t.popover).border_1().border_color(t.border).rounded(6).text_size(12.5)',
        "vc-side menu container",
    )
    text = _replace_once(
        text,
        'const row = h_flex().id(`menu-item-${i}`).h(31).px(8).gap(9).rounded(7).items_center().flex_none()',
        'const row = h_flex().id(`menu-item-${i}`).h(26).px(8).gap(8).rounded(4).items_center().flex_none()',
        "vc-side menu row",
    )
    return text


def _build_vc_side(home: Path, dest: Path) -> None:
    src_dir = home / "mods" / "sheet-side"
    dst_dir = dest / "mods" / "vc-side"
    for req in ("main.js", "spaces.js", "agents.js", "menus.js", "sidebar.js", "mod.json"):
        if not (src_dir / req).is_file():
            raise FileNotFoundError(f"Missing stock file: {src_dir / req}")

    _copy_mod_base(src_dir, dst_dir)
    _write_text(dst_dir / "vc-theme.js", VC_THEME_JS)
    _copy_split_helpers(dst_dir)
    shutil.copyfile(ROOT / "mods/vc-source/look.js", dst_dir / "look.js")
    _write_text(dst_dir / "brand.svg", BRAND_SVG)
    _write_text(
        dst_dir / "mod.json",
        json.dumps({"place": "none", "title": "VC 2026 Sidebar"}, indent=2) + "\n",
    )
    _write_text(dst_dir / "sidebar.js", _patch_sidebar_js(_read_text(src_dir / "sidebar.js")))
    _write_text(dst_dir / "main.js", _patch_vc_side_main(_read_text(src_dir / "main.js")))
    _write_text(dst_dir / "spaces.js", _patch_vc_side_spaces(_read_text(src_dir / "spaces.js")))
    _write_text(dst_dir / "agents.js", _patch_vc_side_agents(_read_text(src_dir / "agents.js")))
    _write_text(dst_dir / "menus.js", _patch_vc_side_menus(_read_text(src_dir / "menus.js")))


def _build_vc_pane(home: Path, dest: Path) -> None:
    src_dir = home / "mods" / "sheet-pane"
    dst_dir = dest / "mods" / "vc-pane"
    for req in ("main.js", "mod.json"):
        if not (src_dir / req).is_file():
            raise FileNotFoundError(f"Missing stock file: {src_dir / req}")

    _copy_mod_base(src_dir, dst_dir)
    _write_text(dst_dir / "vc-theme.js", VC_THEME_JS)
    shutil.copyfile(ROOT / "mods/vc-source/look.js", dst_dir / "look.js")
    _write_text(
        dst_dir / "mod.json",
        json.dumps({"place": "none", "title": "VC 2026 Pane Header"}, indent=2) + "\n",
    )

    main_js = _read_text(src_dir / "main.js")
    main_js = _replace_once(
        main_js,
        'import { panes, props, run, theme, home } from "herdr";',
        'import { panes, props, run, theme, home, window, settings, spaces } from "herdr";\n'
        'import { paneFocusEdge, blockedBadge } from "./vc-theme.js";',
        "vc-pane imports",
    )
    main_js = _replace_once(
        main_js,
        '    return div()\n      .id(id)\n      .p(3)\n      .rounded(4)',
        '    return div()\n      .id(id)\n      .p(2)\n      .rounded(4)',
        "vc-pane button",
    )
    main_js = _replace_once(
        main_js,
        '    return h_flex()\n'
        '      .id(`pane-head-${pane}`)\n'
        '      .size_full()\n'
        '      .px(14)\n'
        '      .gap(8)\n'
        '      .items_center()\n'
        '      .when(!background, el => el.bg(t.background))\n'
        '      .text_size(12.5)',
        '    return h_flex()\n'
        '      .id(`pane-head-${pane}`)\n'
        '      .relative()\n'
        '      .overflow_hidden()\n'
        '      .size_full()\n'
        '      .px(10)\n'
        '      .gap(7)\n'
        '      .items_center()\n'
        '      .when(!background, el => el.bg(t.background).border_b(1).border_color(t.border))\n'
        '      .when(p.focused && !background, el => el.child(paneFocusEdge()))\n'
        '      .text_size(12)',
        "vc-pane header",
    )
    main_js = _replace_once(
        main_js,
        '      .when(st === "blocked", el => el.child(div().flex_none().px(6).h(18).flex().items_center().rounded(5).bg(t.blocked + "26").text_size(10.5).font_semibold().text_color(t.blocked).child("Needs you")))',
        '      .when(st === "blocked", el => el.child(background ? div().flex_none().px(6).h(17).flex().items_center().rounded(4).bg(t.blocked + "26").text_size(10.5).font_semibold().text_color(t.blocked).child("Needs you") : blockedBadge("Needs you")))',
        "vc-pane blocked badge",
    )
    # Keep this target anchored. Hovering reveals the split/close controls
    # to its left, never under a pointer moving towards the resume button.
    close = '        .child(this.button(t, `ph-x-${pane}`, "close", "pane.close", { pane })))'
    main_js = _replace_once(
        main_js,
        close + ";",
        close + "\n" + """      .when(p.focused && (p.app === "codex" || p.program?.key === "codex")
        && window()?.platform === "windows" && !settings().wsl && !spaces().find(s => s.active)?.machine,
        el => el.child(h_flex().id("vc-codex-resume").flex_none().h(20).px(6).items_center().rounded(4)
          .gap(4).text_size(11).text_color(t.accent).cursor_pointer().hover(s => s.bg(t.hover))
          .accessibility_label("恢复 Codex 会话，跟随明暗")
          .tooltip("在新标签页选择要恢复的 Codex 会话，输入框跟随明暗（16 色）")
          .on_click((_e, cx) => { cx.stop_propagation(); run("vc-tabs.codex-resume"); })
          .child(svg("mods/workspace-chrome/terminal.svg").size(13)).child("恢复 · 跟随明暗")));""",
        "vc-pane adaptive Codex shortcut",
    )
    _write_text(dst_dir / "main.js", main_js)


def _user_configured_font(home: Path) -> bool:
    settings_path = home / "settings.json"
    if not settings_path.is_file():
        return False
    try:
        data = json.loads(_read_text(settings_path))
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and isinstance(data.get("font"), str) and bool(data["font"].strip())


def _sfnt_family_names(path: Path) -> set[str]:
    typographic: set[str] = set()
    legacy: set[str] = set()
    try:
        data = path.read_bytes()
        if len(data) < 12:
            return set()
        if data[:4] == b"ttcf":
            num_fonts = struct.unpack_from(">I", data, 8)[0]
            if 12 + num_fonts * 4 > len(data):
                return set()
            offsets = struct.unpack_from(f">{num_fonts}I", data, 12)
        else:
            offsets = (0,)

        for sfnt_off in offsets:
            if sfnt_off + 12 > len(data):
                continue
            num_tables = struct.unpack_from(">H", data, sfnt_off + 4)[0]
            if sfnt_off + 12 + num_tables * 16 > len(data):
                continue
            name_off = None
            name_len = 0
            for idx in range(num_tables):
                rec = sfnt_off + 12 + idx * 16
                if data[rec : rec + 4] == b"name":
                    name_off, name_len = struct.unpack_from(">II", data, rec + 8)
                    break
            if name_off is None or name_off + 6 > len(data) or name_off + name_len > len(data):
                continue
            count, storage_off = struct.unpack_from(">HH", data, name_off + 2)
            storage_base = name_off + storage_off
            if name_off + 6 + count * 12 > len(data):
                continue
            for idx in range(count):
                rec = name_off + 6 + idx * 12
                platform_id, encoding_id, _lang_id, name_id, str_len, str_off = struct.unpack_from(">6H", data, rec)
                if name_id not in (1, 16) or str_len == 0:
                    continue
                start = storage_base + str_off
                end = start + str_len
                if end > len(data):
                    continue
                raw = data[start:end]
                if platform_id in (0, 3):
                    decoded = raw.decode("utf-16-be", errors="ignore")
                elif platform_id == 1 and encoding_id == 0:
                    decoded = raw.decode("mac_roman", errors="ignore")
                else:
                    continue
                cleaned = decoded.replace("\x00", "").strip()
                if not cleaned:
                    continue
                (typographic if name_id == 16 else legacy).add(cleaned)
    except (OSError, struct.error, ValueError):
        return set()
    return typographic or legacy


def _detect_bitstromwera_font() -> str | None:
    font_dirs: list[Path] = []
    if sys.platform == "win32":
        windir = Path(os.environ.get("WINDIR", r"C:\Windows"))
        font_dirs.append(windir / "Fonts")
        if local_app := os.environ.get("LOCALAPPDATA"):
            font_dirs.append(Path(local_app) / "Microsoft" / "Windows" / "Fonts")
    elif sys.platform == "darwin":
        font_dirs.extend([
            Path("/Library/Fonts"),
            Path("/System/Library/Fonts"),
            Path.home() / "Library" / "Fonts",
        ])
    else:
        font_dirs.extend([
            Path("/usr/share/fonts"),
            Path("/usr/local/share/fonts"),
            Path.home() / ".local" / "share" / "fonts",
            Path.home() / ".fonts",
        ])

    families: set[str] = set()
    for base in font_dirs:
        if not base.is_dir():
            continue
        try:
            for item in base.rglob("*"):
                if (
                    item.is_file()
                    and item.suffix.lower() in {".ttf", ".otf", ".ttc"}
                    and "bitstromwera" in item.name.lower()
                ):
                    families.update(_sfnt_family_names(item))
        except OSError:
            continue

    if sys.platform == "win32":
        try:
            import winreg
            style_suffix = re.compile(
                r"(?:\s+(?:Regular|Bold|Italic|Oblique|Medium|Light|SemiBold|ExtraLight|Thin|Black|Condensed))+$",
                re.IGNORECASE,
            )
            reg_suffix = re.compile(r"\s*\((?:TrueType|OpenType)\)\s*$", re.IGNORECASE)
            for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    with winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts") as key:
                        idx = 0
                        while True:
                            try:
                                val_name, _val_data, _val_type = winreg.EnumValue(key, idx)
                            except OSError:
                                break
                            idx += 1
                            if "bitstromwera" in val_name.lower():
                                cleaned = reg_suffix.sub("", val_name).strip()
                                cleaned = style_suffix.sub("", cleaned).strip()
                                if cleaned:
                                    families.add(cleaned)
                except OSError:
                    continue
        except ImportError:
            pass

    if not families:
        return None
    by_lower = {name.lower(): name for name in families}
    for preferred in ("bitstromwera nerd font", "bitstromwera nerd font mono"):
        if preferred in by_lower:
            return by_lower[preferred]
    candidates = sorted(
        (name for name in families if name.lower().startswith("bitstromwera")),
        key=lambda name: ("propo" in name.lower(), len(name), name.lower()),
    )
    return candidates[0] if candidates else None


def _derive_layout(stock_layout: dict, *, right: bool, default_font: str | None = None) -> dict:
    tree = copy.deepcopy(stock_layout)
    sash = {"width": 1, "color": "border", "hover": "#9566ff", "active": "#03edf9"}

    tree["title"] = "VC 2026 (Right)" if right else "VC 2026 (Left)"
    tree["preview"] = "mods/vc-tabs/preview-right.svg" if right else "mods/vc-tabs/preview-left.svg"
    tree["theme"] = "vc-dark"
    tree["titlebar"] = "none"
    tree["traffic_lights"] = [12, 11]
    tree["background"] = "chrome"
    tree["terminal_padding"] = [6, 12]
    tree["divider"] = copy.deepcopy(sash)

    # Preserve user's custom settings.json typography and terminal metrics.
    for user_key in (
        "font", "font_size", "ui_font", "font_weight", "font_weight_bold",
        "terminal_line_height", "terminal_cell_width", "terminal_scroll_speed",
    ):
        tree.pop(user_key, None)
    if default_font:
        tree["font"] = default_font

    pane_gaps = tree.get("options", {}).get("pane_gaps", {}).get("set", {})
    for gap_patch in pane_gaps.values():
        if not isinstance(gap_patch, dict):
            continue
        main_patch = gap_patch.get("main", {}).get("content", {}).get("pane", {})
        if isinstance(main_patch.get("corners"), dict):
            main_patch["corners"]["radii"] = [6, 6, 6, 6]
        panel_patch = gap_patch.get("panel", {})
        if isinstance(panel_patch.get("corners"), dict):
            panel_patch["corners"]["radii"] = [6, 6, 6, 6]

    sidebar = _find_node(tree, "sidebar")
    work = _find_node(tree, "work")
    if sidebar is None or work is None:
        raise ValueError("Stock main.json is missing sidebar or work node")

    sidebar["size"] = {"px": 344}
    sidebar["min"] = 44
    sidebar["max"] = 600
    sidebar["resizable"] = False
    sidebar["children"] = [
        {
            "id": "sidebar-top",
            "type": "block",
            "size": {"px": 36},
            "window_drag": True,
            "content": {"mod": "vc-side", "props": {"part": "top"}},
        },
        {
            "id": "sidebar-lists",
            "type": "column",
            "divider": copy.deepcopy(sash),
            "children": [
                {
                    "id": "spaces",
                    "type": "block",
                    "size": {"weight": 1},
                    "min": 72,
                    "content": {"mod": "vc-side", "props": {"part": "spaces"}},
                },
                {
                    "id": "agents",
                    "type": "block",
                    "size": {"weight": 1},
                    "min": 72,
                    "content": {"mod": "vc-side", "props": {"part": "agents"}},
                },
                {
                    "id": "source-control",
                    "type": "block",
                    "size": {"weight": 3},
                    "min": 1,
                    "content": {"mod": "vc-source"},
                },
            ],
        },
        {
            "id": "sidebar-footer",
            "type": "block",
            "size": {"px": 28},
            "content": {"mod": "vc-side", "props": {"part": "foot"}},
        },
    ]

    tabs = _find_node(work, "tabs")
    sheet = _find_node(work, "sheet")
    main_block = _find_node(work, "main")
    if tabs is None or sheet is None or main_block is None:
        raise ValueError("Stock main.json is missing tabs, sheet, or main node")

    tabs["size"] = {"px": 36}
    tabs["window_drag"] = True
    tabs["content"] = {"mod": "vc-tabs"}

    sheet.pop("corners", None)
    sheet["background"] = "background"
    sheet["divider"] = copy.deepcopy(sash)

    main_block["background"] = "border"
    main_block["content"] = {
        "tab": "active",
        "pane": {
            "gap": 1,
            "background": "background",
            "border": {"width": 1, "color": "background"},
            "focus": {"width": 1, "color": "accent"},
            "focus_lone": False,
            "veil": 0.16,
            "lone": True,
            "header": {
                "content": {"mod": "vc-pane"},
                "program_background": True,
                "height": 28,
            },
        },
    }

    work["resizable"] = False
    work["children"] = [
        tabs,
        {
            "id": "work-body",
            "type": "row",
            "resizable": False,
            "children": [sheet],
        },
    ]

    tree["children"] = [work, sidebar] if right else [sidebar, work]
    return tree


def _build_layouts(home: Path, dest: Path) -> None:
    src = home / "layouts" / "main.json"
    if not src.is_file():
        raise FileNotFoundError(f"Missing stock layout: {src}")
    stock_layout = json.loads(_read_text(src))
    default_font = None if _user_configured_font(home) else _detect_bitstromwera_font()
    for name, right in (("vc-left", False), ("vc-right", True)):
        derived = _derive_layout(stock_layout, right=right, default_font=default_font)
        _write_text(dest / "layouts" / f"{name}.json", json.dumps(derived, indent=2) + "\n")


def build(home: Path, dest: Path) -> None:
    """Derive layouts, theme, and chrome mods into dest from stock Herdr files in home."""
    home = Path(home)
    dest = Path(dest)
    _build_theme(dest)
    _build_layouts(home, dest)
    _build_vc_split(dest)
    _build_vc_tabs(home, dest)
    _build_vc_side(home, dest)
    _build_vc_pane(home, dest)
