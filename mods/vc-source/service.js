import { appHome, exec, readTextFile, writeTextFile, pickFolder } from "herdr";
import { PYTHON } from "./runtime.js";
import { findNode } from "./model.js";

async function invoke(script, args, timeout) {
  const path = appHome() + "/mods/vc-source/" + script + ".py";
  const r = await exec(PYTHON, ["-I", path, ...args], { timeout });
  let result;
  try { result = JSON.parse(r.stdout); }
  catch { throw new Error(r.stderr || "无法读取 " + script + " 的响应"); }
  if (result.error || r.code) throw new Error(result.error || r.stderr || "命令失败");
  return result;
}

export function git(action, root, ...args) {
  const network = ["fetch", "push", "pull", "sync"].includes(action);
  return invoke("bridge", [action, root, ...args], network ? 240000 : 90000);
}

// A single Herdr VM spans layout switches. New window, new random image.
// The image paths differ on each roll so the native GPU texture cache reloads.
const session = globalThis[Symbol.for("vc.wallpaper.v1")] ??= {};
export async function wallpaper(args) {
  if (args?.[0] === "--gallery") {
    const folder = await pickFolder({ prompt: "选择背景图库" });
    if (!folder) return session.state;
    args = ["--gallery", folder];
  }
  if (session.loading) return session.state;
  session.loading = true;
  try {
    const state = !args && session.state ? session.state :
      await invoke("wallpaper", [appHome(), ...(args || [])], 60000);
    session.state = state;
    for (const side of ["left", "right"]) {
      const file = appHome() + "/layouts/vc-" + side + ".json";
      const source = await readTextFile(file);
      if (!source) continue;
      const tree = JSON.parse(source);
      const main = findNode(tree, "main");
      if (!main?.content?.pane || !findNode(tree, "source-control")) continue;
      const current = main.background?.image;
      if (!state.image && !current?.startsWith("backgrounds/vc-bg-")) continue;
      if (current === state.image && tree.terminal_opacity === state.terminalOpacity) continue;
      main.background = state.image ? {image: state.image, fit: "cover"} : "background";
      main.content.pane.background = state.image ? "#12131400" : "background";
      tree.terminal_opacity = state.image ? state.terminalOpacity : 1;
      await writeTextFile(file, JSON.stringify(tree, null, 2) + "\n", source);
    }
    return state;
  } finally { session.loading = false; }
}
