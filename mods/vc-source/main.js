import { View, div } from "gpui-kit";
import { h_flex, v_flex, TextareaState, Textarea } from "gpui-base";
import { checking, focused, layout, nextCommand, run, settings, shared, setShared, spaces, theme, window } from "herdr";
import { findNode, locationKey } from "./model.js";
import { git, wallpaper } from "./service.js";
import { graphView } from "./graph.js";
import { fileGroups } from "./files.js";
import { isLight, actionButton, button, chevron, header, hit, icon, row, symbol, txt } from "./ui.js";

const here = () => locationKey(spaces().find(s => s.active), focused());
const key = "vc-source.";
const block = "source-control";
const remoteActions = {fetch: "提取", pull: "拉取", push: "推送", sync: "同步更改"};
const pauses = [10000, 20000, 45000];

export default class SourceControl extends View {
  init(_, cx) {
    this.folds = new Set();
    this.drafts = new Map();
    this.choices = new Map();
    this.summaries = new Map();
    this.width = 344;
    this.height = 540;
    this.tree = !!shared(key + "tree");
    this.showHistory = shared(key + "graph") !== false;
    this.limit = 60;
    this.input = TextareaState.new({ placeholder: "消息 (Ctrl+Enter 提交)", rows: 1 });
    this.input.set_auto_grow(1, 4);
    this.input.on("change", (_, cx) => {
      if (this.repo) this.drafts.set(this.repo.root, this.input.value());
      cx.notify();
    });
    for (const event of ["focus", "blur"]) {
      this.input.on(event, (_, cx) => { this.typing = event === "focus"; cx.notify(); });
    }
    if (checking()) return;
    this.background(cx);
    cx.spawn(async cx => {
      for (;;) {
        const cmd = await nextCommand();
        if (cmd === "refresh") this.refresh(cx, true);
        if (cmd === "graph") this.toggleGraph(cx);
        if (cmd === "wallpaper") this.menu("wallpaper", cx);
        if (["off", "gallery", "next"].includes(cmd)) this.background(cx, ["--" + cmd]);
      }
    });
    this.refresh(cx, true);
    cx.timer.every(1200, cx => {
      if (!window()?.visible) return;
      if (this.place?.key !== here().key) this.refresh(cx, true);
      else if (window()?.active && Date.now() >= this.due && !this.busy && !this.loading) this.refresh(cx);
    });
  }

  close() { this.input.release(); }

  background(cx, args) {
    cx.spawn(async cx => {
      try {
        this.wall = await wallpaper(args);
        this.wallError = this.wall?.warning;
      } catch (error) { this.wallError = String(error); }
      if (this.wallError) this.menu("wallpaper", cx, true);
      cx.notify();
    });
  }

  sizePanel() {
    if (checking()) return;
    const node = findNode(layout(), block);
    if (!node) return;
    const empty = !this.repos?.length && !this.warning && !this.panel && !this.error && !this.readError;
    const small = empty ? 1 : this.collapsed && !this.panel ? 28 : null;
    const size = node.size || {};
    if (small) {
      if (!size.px || size.px > 28) setShared(key + "size", size);
      if (size.px !== small) run("layout.resize", {id: block, px: small});
    } else if (size.px <= 28) {
      const saved = shared(key + "size");
      run("layout.resize", {id: block, ...(saved?.px > 28 || saved?.weight ? saved : {weight: 3})});
    }
  }

  menu(name, cx, force = false) {
    this.panel = !force && this.panel === name ? null : name;
    this.confirm = null;
    this.sizePanel();
    cx.notify();
  }

  select(repo) {
    if (this.repo?.root === repo?.root) { this.repo = repo; return; }
    this.repo = repo;
    this.input.set_value(this.drafts.get(repo?.root) || "");
    this.data = null;
    this.commits = [];
    this.selected = null;
    this.limit = 60;
    this.confirm = this.error = null;
    if (this.panel !== "wallpaper") this.panel = null;
  }

  refresh(cx, force = false, pick) {
    if (checking()) return;
    const loc = here();
    const moved = loc.key !== this.place?.key;
    if (!moved && !force && (this.loading || this.busy)) return;
    if (moved) {
      this.select(null);
      this.repos = [];
      this.warning = this.error = null;
      this.place = loc;
      this.collapsed = !!shared(key + "collapsed");
    }
    if (pick) {
      this.choices.set(this.workspace || loc.key, pick.root);
      this.select(pick);
      this.collapsed = false;
    }
    const token = this.request = {};
    const valid = () => this.request === token && here().key === loc.key;
    const start = Date.now();
    this.loading = true;
    this.due = start + 60000;
    cx.spawn(async cx => {
      try {
        if (!loc.cwd) { this.select(null); return; }
        if (moved || (force && !pick) || start >= this.discoverAt) {
          const result = await git("discover", loc.cwd);
          if (!valid()) return;
          this.repos = result.repos;
          this.warning = result.warnings?.join(" · ");
          this.workspace = result.workspace;
          this.discoverAt = Date.now() + 45000;
          const selected = this.choices.get(this.workspace || loc.key) || this.repo?.root;
          this.select(this.repos.find(r => r.root === selected) || this.repos[0]);
          this.sizePanel();
          cx.notify();
        }
        if (!this.repo) { this.readError = null; return; }
        if (this.collapsed && !force) return;
        const root = this.repo.root;
        const status = await git("status", root);
        if (!valid()) return;
        this.data = status;
        this.summaries.set(root, {branch: status.branch, count: status.changes.length + status.staged.length + status.conflicts.length, at: Date.now()});
        this.readError = null;
        if (this.showHistory) {
          const result = await git("graph", root, String(this.limit));
          if (!valid()) return;
          this.commits = result.commits;
        }
        cx.notify();
        // Limit background work for multi-root projects. Only the selected repo
        // needs diffs, remotes, file counts by group or a commit graph.
        for (const repo of this.repos) {
          if (!valid() || !window()?.visible) break;
          if (repo.root === root) continue;
          const old = this.summaries.get(repo.root);
          if (old && Date.now() - old.at < 45000 && (!force || pick)) continue;
          try {
            const summary = await git("summary", repo.root);
            if (!valid()) return;
            this.summaries.set(repo.root, {...summary, at: Date.now()});
            cx.notify();
          } catch { this.summaries.delete(repo.root); }
        }
      } catch (error) {
        if (valid()) this.readError = String(error);
      } finally {
        if (valid()) {
          this.loading = false;
          const elapsed = Date.now() - start;
          this.due = Date.now() + pauses[elapsed > 3000 ? 2 : elapsed > 1000 ? 1 : 0];
          this.sizePanel();
          cx.notify();
        }
      }
    });
    cx.notify();
  }

  action(name, args, cx, approved = false) {
    if (!this.repo || this.busy || this.place.key !== here().key) return;
    if (["discard", "sync", "push", "pull", "switch"].includes(name) && !approved) {
      this.panel = null;
      this.confirm = {name, args};
      cx.notify();
      return;
    }
    this.confirm = this.panel = this.error = null;
    const root = this.repo.root;
    const same = () => this.repo?.root === root && this.place.key === here().key;
    this.busy = name;
    this.request = null;
    this.loading = false;
    cx.spawn(async cx => {
      try {
        await git(name, root, ...args);
        if (name === "commit" && this.drafts.get(root) === args[0]) {
          this.drafts.delete(root);
          if (same()) this.input.set_value("");
        }
      } catch (error) {
        if (same()) this.error = String(error);
      } finally {
        this.busy = null;
        if (same() && name !== "code" && name !== "diff") this.refresh(cx, true);
        cx.notify();
      }
    });
    cx.notify();
  }

  commit(cx) {
    const msg = this.input.value();
    if (this.data?.staged.length && msg.trim() && !this.data.conflicts.length)
      this.action("commit", [msg], cx);
  }

  toggleGraph(cx) {
    this.showHistory = !this.showHistory;
    setShared(key + "graph", this.showHistory);
    if (this.showHistory) this.refresh(cx, true);
    cx.notify();
  }

  toggleTree(cx) {
    this.tree = !this.tree;
    setShared(key + "tree", this.tree);
    cx.notify();
  }
  menuView() {
    const t = theme();
    const panel = v_flex().id("vc-menu").flex_1().min_h(0).px(6).py(4).overflow_y_scrollbar();
    const item = (id, label, click, glyph, active) => {
      panel.child(hit(row(26).px(8).rounded(4), "vc-option-" + id, click)
        .child(glyph ? icon(glyph, 14) : div().w(14)).child(txt(label))
        .when(!!active, el => el.child(icon("check", 13))));
    };
    if (this.panel === "wallpaper") {
      const w = this.wall || {opacity: 0.2, blur: 0};
      const set = (...args) => cx => this.background(cx, args);
      item("gallery", "选择背景图库…", set("--gallery"), "folder");
      const sourcePath = w.fixed || w.gallery;
      if (sourcePath) panel.child(div().text_size(11).px(8).text_color(t.muted).truncate().tooltip(sourcePath)
        .child(w.fixed ? "固定：" + sourcePath : sourcePath));
      item("next", "随机换一张", set("--next"), "layers");
      const adjust = (label, id, current, step, max, unit) => {
        const change = sign => set("--" + id, String(Math.round(Math.max(0,
          Math.min(max, current + step * sign)) * 100) / 100));
        panel.child(row(28).px(8).child(txt(label))
          .child(button(id + "-minus", "minus", "减小", change(-1)))
          .child(div().w(48).text_center().text_color(isLight(t) ? t.accent : "#86DFFF")
            .child((unit === "%" ? Math.round(current * 100) : current) + unit))
          .child(button(id + "-plus", "plus", "增大", change(1))));
      };
      adjust("图片不透明度", "opacity", w.opacity, 0.05, 0.8, "%");
      adjust("背景模糊", "blur", w.blur, 1, 100, " px");
      item("off", "关闭背景图片", set("--off"), "x", !w.enabled);
      if (this.wallError) panel.child(div().px(8).text_color(t.blocked).child(this.wallError));
    } else if (this.panel === "branches") {
      for (const branch of this.data?.branches || []) {
        item("branch-" + branch, branch, cx => branch === this.data.branch ?
          this.menu(null, cx) : this.action("switch", [branch], cx), "branch", branch === this.data.branch);
      }
    } else {
      if (this.repo) {
        item("code", "在 VS Code 中打开仓库", cx => this.action("code", [], cx), "files");
        if (this.data) {
          if (this.data.branches.length) item("branches", "切换分支…", cx => this.menu("branches", cx), "branch");
          for (const [name, label] of Object.entries(remoteActions)) {
            item(name, label, cx => this.action(name, [], cx), name === "sync" ? "git-compare" : null);
          }
          if (this.data.changes.length) item("stage", "暂存所有更改", cx => this.action("stage", [], cx), "plus");
          if (this.data.staged.length) item("unstage", "取消暂存所有更改", cx => this.action("unstage", [], cx), "minus");
        }
      }
      const right = shared("layout") === "vc-right";
      item("dock", right ? "将侧栏移至左侧" : "将侧栏移至右侧", () =>
        run("layout.switch", {name: right ? "vc-left" : "vc-right"}), right ? "panel-left" : "panel-right");
      item("wallpaper", "背景图片设置…", cx => this.menu("wallpaper", cx), "layers");
    }
    return panel;
  }

  repositoryList() {
    const t = theme(), many = this.repos.length > 1;
    const result = v_flex().id("vc-repos").w_full().flex_none()
      .h(Math.min(this.repos.length * 24, 160, Math.max(50, this.height * 0.28))).overflow_y_scrollbar();
    for (const repo of this.repos) {
      const active = repo.root === this.repo?.root;
      const item = row(24).px(8).text_size(12.5).when(active && many, e => e.bg(t.selected))
        .child(hit(h_flex().flex_1().min_w(0).h_full().items_center().gap(5).tooltip(repo.root),
          "repo-" + repo.root, cx => this.refresh(cx, true, repo))
          .child(icon("archive", 14)).child(txt(repo.name)));
      if (active && this.data) {
        const s = this.data;
        const badge = s.behind || s.ahead ? "  " + s.behind + "↓ " + s.ahead + "↑" : "";
        item.child(hit(h_flex().gap(4).items_center().max_w(Math.max(90, this.width * 0.6))
          .text_color(t.muted).tooltip(s.upstream || s.branch), "vc-branch",
          cx => this.menu(s.branches.length ? "branches" : "more", cx))
          .child(icon("branch", 13)).child(div().truncate().child(s.branch + badge)));
      }
      if (!active) {
        const summary = this.summaries.get(repo.root);
        if (summary) item.child(hit(h_flex().gap(4).max_w(this.width * 0.58).text_color(t.dim)
          .items_center().tooltip(repo.root), "vc-switch-" + repo.root, cx => this.refresh(cx, true, repo))
          .child(icon("branch", 13)).child(div().truncate().child(summary.branch))
          .when(summary.count > 0, el => el.child(div().text_color(t.muted).child(String(summary.count)))));
      }
      result.child(item);
    }
    return result;
  }

  changes(t) {
    const s = this.data;
    const body = v_flex().id("vc-changes-" + this.repo.root).flex_1().min_h(0).overflow_y_scrollbar();
    const canCommit = !!(this.input.value().trim() && s.staged.length && !s.conflicts.length);
    const sync = !s.changes.length && !s.staged.length && !s.conflicts.length && !!s.upstream;
    const label = this.busy ? "正在执行…" : sync ? "同步更改  " + s.behind + "↓ " + s.ahead + "↑" : "提交";
    body.child(v_flex().w_full().flex_none().px(10).gap(5).py(6)
      .child(div().id("vc-message").w_full().min_h(28).px(6).py(4).rounded(3)
        .border_1().border_color(this.typing ? t.accent : t.border).bg(t.input)
        .cursor_text().on_mouse_down("left", (_, cx) => cx.stop_propagation())
        .on_key_down((ev, cx) => {
          if (ev.keystroke === "ctrl-enter" || ev.keystroke === "cmd-enter") {
            cx.stop_propagation();
            this.commit(cx);
          }
        })
        .child(Textarea.new(this.input).w_full().text_size(13).text_color(t.foreground)))
      .child(actionButton(label, !this.busy && (canCommit || sync),
        cx => sync ? this.action("sync", [], cx) : this.commit(cx), cx => this.menu("more", cx))));
    body.child(fileGroups(s, {
      tree: this.tree, folds: this.folds, repoKey: this.repo.root,
      action: (name, args, cx) => {
        if (this.data === s) this.action(name, args, cx);
      },
      toggle: (id, cx) => {
        if (this.folds.has(id)) this.folds.delete(id); else this.folds.add(id);
        cx.notify();
      }
    }));
    return body;
  }

  history(t) {
    const list = this.commits || [];
    const title = header("vc-history", "图表", !this.showHistory, cx => this.toggleGraph(cx))
      .border_t(1).border_color(t.border)
      .child(div().text_color(t.muted).font_normal().text_size(11).truncate().child(this.repo.name));
    if (this.showHistory && this.selected && list.some(c => c.hash === this.selected)) {
      title.child(button("vc-copy", "files", "复制提交 ID", cx => cx.write_to_clipboard(this.selected)));
    }
    const node = v_flex().flex_none().w_full().child(title);
    if (this.showHistory) {
      const h = Math.max(54, Math.min(370, Math.round(this.height * 0.32)));
      node.child(div().w_full().h(h).child(graphView(list, {
        selected: this.selected, size: 12.5, width: this.width, viewHeight: h, root: this.repo.root, remotes: this.data.remotes,
        onSelect: (c, cx) => { this.selected = c.hash; cx.notify(); },
        onMore: list.length >= this.limit && this.limit < 500 ? cx => {
          this.limit = Math.min(500, this.limit + 80);
          this.refresh(cx, true);
        } : null
      })));

    }
    return node;
  }

  render(cx) {
    const t = theme();
    if (!checking() && this.place?.key !== here().key) this.refresh(cx, true);
    const ui = v_flex().size_full().min_h(0).overflow_hidden().bg(t.chrome)
      .text_color(t.foreground).text_size(13)
      .on_size_change((size, cx) => {
        const z = settings().zoom || 1;
        this.width = size.width / z;
        this.height = size.height / z;
        cx.notify();
      });
    const repo = this.repo;
    const empty = !repo && !this.warning && !this.error && !this.readError && !this.panel;
    if (!checking() && empty) return ui;
    if (this.width < 145) return ui.child(button("vc-wide", "branch", "展开侧栏",
      () => run("layout.resize", {id:"sidebar", px:344})));
    const close = cx => this.menu(null, cx);
    const title = this.panel === "wallpaper" ? "背景图片" : this.panel === "branches" ? "切换分支" : "源代码管理";
    const top = header("vc-head", title, !this.panel && this.collapsed, cx => {
      if (this.panel) return close(cx);
      this.collapsed = !this.collapsed;
      setShared(key + "collapsed", this.collapsed);
      this.sizePanel();
      if (!this.collapsed) this.refresh(cx, true);
      cx.notify();
    });
    if (this.panel) {
      top.child(button("vc-close", "x", "关闭菜单", close));
      return ui.child(top).child(this.menuView());
    }
    top.child(button("vc-tree", this.tree ? "files" : "layers", this.tree ? "以列表形式查看" : "以树的形式查看", cx => this.toggleTree(cx)))
      .child(button("vc-refresh", this.loading ? "spinner" : symbol("↻", 17), "刷新", cx => this.refresh(cx, true)))
      .child(button("vc-more", symbol("…", 17), "更多操作", cx => this.menu("more", cx)));
    ui.child(top);
    if (this.collapsed) return ui;
    if (this.confirm) {
      const {name, args} = this.confirm;
      const what = name === "discard" ? "放弃未暂存更改？此操作无法撤销。" :
        name === "switch" ? "切换分支？" : remoteActions[name] + "？";
      ui.child(v_flex().w_full().flex_none().p(8).gap(4).bg(t.raised)
        .child(div().text_color(t.foreground).child(what))
        .child(div().truncate().tooltip(args[0] || repo.root).child(repo.name + " · " + (args[0] || this.data.branch)))
        .child(row(24)
          .child(hit(div().px(8).text_color(name === "discard" ? t.blocked : t.accent), "vc-yes",
            cx => this.action(name, args, cx, true)).child("确定"))
          .child(hit(div().px(8), "vc-no", close).child("取消"))));
    }
    const error = this.error || this.readError || this.warning;
    if (error) ui.child(row(26).px(7).text_color(isLight(t) ? "#854000" : "#F6AC82")
      .child(txt(error.split("\n")[0]).tooltip(error)).child(button("vc-dismiss", "x", "关闭", cx => {
        this.readError = this.warning = this.error = null; this.sizePanel(); cx.notify();
      })));
    if (repo) ui.child(this.repositoryList());
    if (!this.data || !repo) return ui;
    ui.child(this.changes(t));
    if (this.height > 185) ui.child(this.history(t));
    return ui;
  }
}
