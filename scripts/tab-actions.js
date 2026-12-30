import {
  focused, layout, nextCommand, notify, openOverlay, run, settings, spaces, theme, window,
} from "herdr";
import { isLight, syncLook } from "./look.js";
import { findNode } from "./sidebar.js";
import { closeAllWorkspaceSplits } from "./split-sync.js";

// Windows Codex samples the terminal background at startup. The optional
// ANSI-16 launch leaves the composer on the live terminal background instead.
// Use a child shell so no environment or program defaults are changed.
export function codexArgs(resume) {
  const script = "$env:FORCE_COLOR='1'; $exe = Get-Command codex -CommandType Application -ErrorAction Stop | " +
    "Select-Object -First 1; & $exe.Source --no-daemon" + (resume ? " resume" : "");
  return ["powershell.exe", "-NoLogo", "-NoProfile", "-Command", script];
}

export function smartCopy(focus = focused(), runCmd = run) {
  if (!focus?.terminal && !focus?.shown) return false;
  if (focus.selection) {
    runCmd("terminal.copy");
    runCmd("terminal.clear_selection");
    return true;
  }
  runCmd("terminal.send_key", { keys: "ctrl-c" });
  return false;
}

export function copyOnly(focus = focused(), runCmd = run) {
  if (!focus?.terminal && !focus?.shown) return false;
  if (focus.selection) {
    runCmd("terminal.copy");
    runCmd("terminal.clear_selection");
    return true;
  }
  return false;
}

function startCodex(resume) {
  const space = spaces().find(s => s.active);
  if (!space || space.machine || settings().wsl || window()?.platform !== "windows") {
    notify({title: "跟随明暗的 Codex 启动方式仅支持本机 Windows 终端", level: "warning"});
    return;
  }
  const folder = focused()?.cwd || space.folder;
  run("tab.new", {space: space.id, ...(folder ? {folder} : {}), argv: codexArgs(resume)});
}

function errorTitle(cmd) {
  if (cmd === "toggle-theme") return "切换主题失败";
  if (cmd === "smart-copy") return "智能复制失败";
  if (cmd === "copy-only") return "复制失败";
  if (cmd.startsWith("split-")) return "工作区分屏失败";
  return "打开 Codex 失败";
}

export async function listen() {
  for (;;) {
    const cmd = await nextCommand();
    try {
      if (cmd === "codex-new" || cmd === "codex-resume") {
        startCodex(cmd === "codex-resume");
      } else if (cmd === "smart-copy") {
        smartCopy();
      } else if (cmd === "copy-only") {
        copyOnly();
      } else if (cmd === "split-pick-right" || cmd === "split-pick-down") {
        openOverlay({
          mod: "vc-split",
          kind: "popup",
          width: 260,
          height: 320,
          props: {
            role: "picker",
            targetId: "main",
            direction: cmd === "split-pick-down" ? "down" : "right",
          },
        });
      } else if (cmd === "split-close-all") {
        await closeAllWorkspaceSplits();
      } else if (cmd === "toggle-theme") {
        const name = isLight(theme()) ? "vc-dark" : "vc-light";
        await syncLook(findNode, name);
        // A manual theme pick can override a layout that already had this value.
        if (layout()?.theme !== name) run("app.theme", {name});
      }
    } catch (error) {
      notify({title: errorTitle(cmd), body: String(error), level: "error"});
    }
  }
}
