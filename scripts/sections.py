"""Add collapsible section headers to the generated sidebar only."""
import json
import re


HEADER = """
  heading(t, title) {
    const id = this.part;
    const key = "vc.section." + vcShared("layout") + "." + id;
    const current = findNode(layout(), id)?.size || {};
    const small = current.px <= 28;
    const toggle = () => {
      const saved = vcShared(key);
      if (!small) vcSetShared(key, current);
      const target = saved?.weight || saved?.px > 28 ? saved : {weight: 1};
      run("layout.resize", {id, ...(small ? target : {px: 28})});
    };
    return h_flex().h(27).flex_none().items_center().justify_between()
      .text_size(12).font_semibold().text_color(t.foreground)
      .child(h_flex().id("vc-section-" + id).h_full().flex_1().gap(5)
        .items_center().cursor_pointer().hover(s => s.bg(t.hover))
        .on_click(toggle).child(icon(small ? "chevron-right" : "chevron-down", 12))
        .child(title));
  }
"""


CAPTIONS = """
  captions(t) {
    const w = window();
    const button = (id, glyph, label, cmd) => h_flex().id(id).w(29).h(28)
      .items_center().justify_center().text_color(t.muted)
      .hover(s => s.bg(id === "vc-close" ? "#B43650" : t.hover).text_color("#FFFFFF"))
      .on_mouse_down("left", (_, cx) => cx.stop_propagation())
      .on_click(() => run(cmd)).tooltip(label).child(vcSvg("mods/tabs/win-" + glyph + ".svg").size(16));
    return h_flex().flex_none().items_center().gap(3)
      .child(button("vc-minimize", "min", "最小化", "window.minimize"))
      .child(button("vc-maximize", w.maximized ? "restore" : "max", "最大化 / 还原", "window.maximize"))
      .child(button("vc-close", "close", "关闭窗口", "window.close"));
  }
"""


def _cached_wallpaper(home):
    # A running layout may survive an upgrade without reinitializing its mods.
    # Carry the current local frame through any structural layout rewrite.
    try:
        state = json.loads((home / ".customize-herdr/wallpaper.json").read_bytes())
        if not isinstance(state, dict) or not state.get("enabled"):
            return None
        image = state.get("image")
        alpha = float(state["terminalOpacity"])
        if not 0 <= alpha <= 1 or not isinstance(image, str) or not re.fullmatch(
                r"backgrounds/vc-bg-[a-f0-9]{32}\.(?:jpg|jpeg|png|bmp|webp)", image):
            return None
        candidate = home / image
        if candidate.is_file() and candidate.resolve() == candidate:
            return image, alpha
    except (OSError, ValueError, TypeError, KeyError):
        return None


def controls(dest, home):
    wallpaper = _cached_wallpaper(home)
    for filename in (dest / "layouts").glob("vc-*.json"):
        tree = json.loads(filename.read_text(encoding="utf-8"))
        stack = [tree]
        while stack:
            node = stack.pop()
            if node.get("id") in ("spaces", "agents"):
                node["min"] = 28
            if node.get("id") == "source-control":
                node["min"] = 1
            if wallpaper and node.get("id") == "main":
                name, alpha = wallpaper
                node["background"] = {"image": name, "fit": "cover"}
                node["content"]["pane"]["background"] = "#12131400"
                tree["terminal_opacity"] = alpha
            stack.extend(node.get("children", []))
        filename.write_text(json.dumps(tree, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    for path in (dest / "mods").glob("vc-*/main.js"):
        source = path.read_text(encoding="utf-8")
        if path.parent.name == "vc-tabs":
            # Window controls belong at the outside edge even when docked right.
            source = source.replace(
                'const captions = w?.buttons ?',
                'const showCaptions = w?.buttons && !(rightSide && !sidebar?.hidden && '
                '(sidebar?.size?.px ?? 344) >= 225 && windows);\n    const captions = showCaptions ?')
            source = source.replace('.when(w?.buttons, el => el.child(h_flex().ml(',
                                    '.when(showCaptions, el => el.child(h_flex().ml(')
            path.write_text(source, encoding="utf-8")
            continue
        start = source.find("  heading(t, title) {")
        stop = source.find("\n  }", start)
        if start < 0 or stop < 0 or "this.agentsTitle(t)" not in source:
            continue
        if "findNode" not in source or "layout.resize" in source[start:stop]:
            continue
        source = 'import { shared as vcShared, setShared as vcSetShared } from "herdr";\n' + (
            source[:start] + HEADER.strip("\n") + source[stop + len("\n  }"):])
        source = source.replace(".mx(4).mt(2).child(sort)", ".mx(4).child(sort)")
        source = 'import { svg as vcSvg } from "gpui-kit";\n' + source
        source = source.replace("  top(t, narrow, mac, width) {", CAPTIONS + "\n  top(t, narrow, mac, width) {")
        source = source.replace('.child(this.search(t, mac, width)).child(toggle);',
                                '.child(this.search(t, mac, width)).child(toggle)'
                                '.when(sidebarOnRight(layout()) && width >= 225 && window()?.buttons && '
                                'window()?.platform === "windows", el => el.child(this.captions(t)));')
        source = source.replace('      .child(settings);', """
      .child(h_flex().gap(5).items_center()
        .child(this.button(t, "vc-gallery", "layers", "背景图片设置", () => run("vc-source.wallpaper")))
        .child(this.button(t, "vc-dock", sidebarOnRight(layout()) ? "panel-left" : "panel-right",
          sidebarOnRight(layout()) ? "侧栏移至左侧" : "侧栏移至右侧",
          () => run("layout.switch", {name: sidebarOnRight(layout()) ? "vc-left" : "vc-right"})))
        .child(settings));""")
        path.write_text(source, encoding="utf-8")
