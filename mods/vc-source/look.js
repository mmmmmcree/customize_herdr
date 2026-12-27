import { appHome, readTextFile, shared, writeTextFile } from "herdr";

// Use the effective layout colors. Windows may be in light mode for both layouts.
export function isLight(t) {
  const rgb = /^#([a-f\d]{6})(?:[a-f\d]{2})?$/i.exec(t?.background);
  if (!rgb) return false;
  const n = parseInt(rgb[1], 16);
  return 299 * (n >> 16) + 587 * ((n >> 8) & 255) + 114 * (n & 255) >= 128000;
}

function visit(node, fn) {
  if (!node || typeof node !== "object") return;
  fn(node);
  for (const child of node.children ?? []) visit(child, fn);
}

function update(tree, findNode, state, target) {
  const main = findNode(tree, "main");
  if (!main?.content?.pane || !findNode(tree, "source-control")) return false;
  // A switch and the matching wallpaper must reach the renderer together.
  const before = JSON.stringify(tree);
  if (target) tree.theme = target;
  const light = tree.theme === "vc-light";
  const image = state?.enabled && (light ? state.lightImage : state.image);
  const opacity = state?.terminalOpacity;
  const cached = /^backgrounds\/vc-bg-[a-f0-9]{32}\.(?:jpe?g|png|bmp|webp)$/;
  const hasWall = cached.test(image) && Number.isFinite(opacity) && opacity >= 0 && opacity <= 1;
  if (hasWall) {
    main.background = { image, fit: "cover" };
    main.content.pane.background = light ? "#f6f7fa00" : "#12131400";
    tree.terminal_opacity = opacity;
  } else if (cached.test(main.background?.image)) {
    main.background = main.content.pane.background = "background";
    tree.terminal_opacity = 1;
  }
  visit(tree, node => {
    if (typeof node.id !== "string" || !node.id.startsWith("vc-split-term-")) return;
    if (hasWall) node.background = { image, fit: "cover" };
    else if (cached.test(node.background?.image)) node.background = "background";
  });
  return JSON.stringify(tree) !== before;
}

// Both the tab strip (even with a hidden sidebar) and the gallery use this
// writer. Write the inactive side first, since a reload can retire the caller.
export async function syncLook(findNode, target, state) {
  const sides = shared("layout") === "vc-right" ? ["left", "right"] : ["right", "left"];
  for (const side of sides) {
    const file = appHome() + "/layouts/vc-" + side + ".json";
    for (let attempt = 0; ; ++attempt) {
      const source = await readTextFile(file);
      if (!source) break;
      const tree = JSON.parse(source);
      const wall = state ?? JSON.parse(await readTextFile(appHome() + "/.customize-herdr/wallpaper.json") || "null");
      if (!update(tree, findNode, wall, target)) break;
      try {
        await writeTextFile(file, JSON.stringify(tree, null, 2) + "\n", source);
        break;
      } catch (error) {
        // A simultaneous wallpaper change won the compare-and-swap. Rebase once.
        if (attempt || await readTextFile(file) === source) throw error;
      }
    }
  }
}
