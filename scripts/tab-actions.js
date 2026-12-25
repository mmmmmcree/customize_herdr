import {
  focused, layout, nextCommand, notify, run, settings, spaces, theme, window,
} from "herdr";
import { isLight, syncLook } from "./look.js";
import { findNode } from "./sidebar.js";

// Windows Codex samples the terminal background at startup. The optional
// ANSI-16 launch leaves the composer on the live terminal background instead.
// Use a child shell so no environment or program defaults are changed.
export function codexArgs(resume) {
  const script = "$env:FORCE_COLOR='1'; $exe = Get-Command codex -CommandType Application -ErrorAction Stop | " +
    "Select-Object -First 1; & $exe.Source --no-daemon" + (resume ? " resume" : "");
  return ["powershell.exe", "-NoLogo", "-NoProfile", "-Command", script];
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

export async function listen() {
  for (;;) {
    const cmd = await nextCommand();
    try {
      if (cmd === "codex-new" || cmd === "codex-resume") {
        startCodex(cmd === "codex-resume");
      } else if (cmd === "toggle-theme") {
        const name = isLight(theme()) ? "vc-dark" : "vc-light";
        await syncLook(findNode, name);
        // A manual theme pick can override a layout that already had this value.
        if (layout()?.theme !== name) run("app.theme", {name});
      }
    } catch (error) {
      notify({title: cmd === "toggle-theme" ? "切换主题失败" : "打开 Codex 失败",
        body: String(error), level: "error"});
    }
  }
}
