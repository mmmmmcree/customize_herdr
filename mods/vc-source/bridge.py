"""JSON CLI for the local Source Control view. Requires Python 3.10+ and Git."""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


def executable(name):
    # Never use Windows' implicit search for git.exe in the current project.
    for entry in os.get_exec_path():
        if os.path.isabs(entry):
            exe = Path(entry) / (name + (".exe" if os.name == "nt" else ""))
            if exe.is_file() and os.access(exe, os.X_OK):
                return str(exe)
    raise ValueError(f"找不到 {name}，请检查 PATH")


def git(root, *args, data=None, raw=False):
    env = {k: v for k, v in os.environ.items() if k not in {
        "GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE",
        "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE",
    }}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0", LC_ALL="C")
    cmd = [executable("git"), "--literal-pathspecs", "-c", "core.fsmonitor=false",
           "-c", "diff.autoRefreshIndex=false", "-c", "color.ui=false", *args]
    timeout = 100 if args[0] in ("pull", "push", "fetch") else 25
    p = subprocess.run(cmd, cwd=root, env=env, input=data or b"", capture_output=True, timeout=timeout)
    if p.returncode:
        detail = (p.stderr or p.stdout).decode("utf-8", "replace").strip()
        raise ValueError(detail[:2000] or f"git {args[0]} 失败")
    return p.stdout if raw else p.stdout.decode("utf-8", "replace")


def top_level(folder):
    return Path(git(folder, "rev-parse", "--show-toplevel").rstrip("\r\n")).resolve()


def read_folders(file):
    """Read only the folders array. Never interpret tasks or workspace settings."""
    if file.stat().st_size > 4 * 1024 * 1024:
        raise ValueError("工作区文件过大")
    text = file.read_text(encoding="utf-8-sig")
    string = r'"(?:[^"\\]|\\.)*"'
    for skip in (r"//[^\r\n]*|/\*.*?\*/", r",(?=\s*[\]}])"):
        text = re.sub(f"{string}|{skip}", lambda m: m[0] if m[0][0] == '"' else " ",
                      text, flags=re.S)
    config = json.loads(text)
    folders = config.get("folders") if isinstance(config, dict) else None
    if not isinstance(folders, list):
        raise ValueError("工作区需要 folders 数组")
    return folders


def manifest(cwd):
    extensions = (".version-control-workspace", ".code-workspace")
    if cwd.is_file():
        if cwd.name.lower().endswith(extensions):
            return cwd
        raise ValueError("无效的工作区文件名")
    for parent in (cwd, *cwd.parents):
        try:
            candidates = [p for p in parent.iterdir()
                          if p.name.lower().endswith(extensions) and p.is_file()]
        except OSError:
            continue
        if candidates:
            def priority(file):
                name = file.name.lower()
                ext = next(ext for ext in extensions if name.endswith(ext))
                return (extensions.index(ext), name != ext, name != parent.name.lower() + ext, name)
            return min(candidates, key=priority)
    return None


def discover(cwd):
    file = manifest(cwd)
    seen, repos, warnings = set(), [], []

    def append(folder, name=None):
        root = top_level(folder)
        if root not in seen:
            seen.add(root)
            repos.append({"name": name or root.name, "root": str(root)})

    if file:
        try:
            for i, item in enumerate(read_folders(file)):
                if isinstance(item, str):
                    item = {"path": item}
                if not isinstance(item, dict) or not isinstance(item.get("path"), str) or not item["path"]:
                    warnings.append(f"folders[{i}] 缺少有效的 path")
                    continue
                path, name = item["path"], item.get("name")
                try:
                    if path.startswith(("//", "\\\\")):
                        raise ValueError("不支持网络目录")
                    append((file.parent / path).resolve(strict=True), name if isinstance(name, str) else None)
                except (OSError, RuntimeError, ValueError):
                    warnings.append(f"无法使用 Git 目录 {name or path}")
        except (OSError, ValueError) as error:
            warnings.append(f"{file.name}: {error}")
    if not repos:
        try:
            append(cwd.parent if cwd.is_file() else cwd)
        except ValueError as error:
            if "not a git repository" not in str(error):
                warnings.append(str(error))
    return {"workspace": str(file) if file else None, "repos": repos, "warnings": warnings}


def file_path(root, path):
    rel = Path(path)
    if (not path or rel.anchor or not rel.parts or ".." in rel.parts
            or any(p.lower() == ".git" for p in rel.parts)
            or (os.name == "nt" and ":" in path)):
        raise ValueError("无效的仓库相对路径")
    file = root / rel
    if not file.resolve().is_relative_to(root):
        raise ValueError("路径位于仓库之外")
    return file


def numstat(root, staged):
    args = ["--cached"] if staged else []
    records = git(root, "diff", "--numstat", "-z", "--no-ext-diff", "--no-textconv",
                  "--find-renames", *args, "--").split("\0")
    stats = {}
    it = iter(records)
    for record in it:
        if record:
            add, delete, path = record.split("\t", 2)
            if not path:  # Renames have two extra NUL-delimited records.
                next(it)
                path = next(it)
            binary = "-" in (add, delete)
            stats[path] = (0, 0, True) if binary else (int(add), int(delete), False)
    return stats


def new_file_stats(root, path):
    try:
        file = file_path(root, path)
        if file.is_file() and not file.is_symlink() and file.stat().st_size <= 2 * 1024 * 1024:
            data = file.read_bytes()
            if b"\0" not in data[:8000]:
                return (data.count(b"\n") + int(bool(data) and not data.endswith(b"\n")), 0, False)
    except (ValueError, OSError):
        pass
    return (0, 0, True)


def porcelain(root):
    records = git(root, "status", "--porcelain=v2", "-z", "--branch",
                  "--untracked-files=all", "--renames").split("\0")
    result = dict(branch="", upstream="", ahead=0, behind=0, staged=[], changes=[], conflicts=[])
    it = iter(records)
    for line in it:
        if not line:
            continue
        if line.startswith("# "):
            key, value = line[2:].split(" ", 1)
            if key == "branch.oid":
                result["branch"] = value[:8]
            elif key == "branch.head" and value != "(detached)":
                result["branch"] = value
            elif key == "branch.upstream":
                result["upstream"] = value
            elif key == "branch.ab":
                a, b = value.split()
                result["ahead"], result["behind"] = int(a), abs(int(b))
        elif line[0] == "?":
            result["changes"].append(dict(path=line[2:], status="U"))
        elif line[0] == "u":
            result["conflicts"].append(dict(path=line.split(" ", 10)[-1], status="C"))
        elif line[0] in ("1", "2"):
            fields = line.split(" ", 8 if line[0] == "1" else 9)
            before = next(it) if line[0] == "2" else None
            for group, marker in zip(("staged", "changes"), fields[1]):
                if marker != ".":
                    row = dict(path=fields[-1], status=marker)
                    if before and marker in ("R", "C"):
                        row["originalPath"] = before
                    result[group].append(row)
    return result


def branches(root):
    return git(root, "for-each-ref", "--format=%(refname:lstrip=2)", "refs/heads/").splitlines()


def status(root):
    result = porcelain(root)
    for group in ("staged", "changes", "conflicts"):
        rows = result[group]
        stats = {}
        if group != "conflicts" and any(r["status"] != "U" for r in rows):
            stats = numstat(root, group == "staged")
        for i, row in enumerate(rows):
            if row["status"] == "U":
                # Bound I/O on projects with large generated trees.
                counts = new_file_stats(root, row["path"]) if i < 500 else (0, 0, True)
            else:
                counts = stats.get(row["path"], (0, 0, False))
            row["add"], row["del"], row["binary"] = counts
    result["branches"] = branches(root)
    result["remotes"] = git(root, "remote").splitlines()
    return result


def graph(root, limit="80"):
    count = min(500, max(1, int(limit)))
    rows = git(root, "log", "--all", "--topo-order", f"--max-count={count}", "--date=short",
               "--decorate=short", "--no-color", "-z", "--format=%H%x00%P%x00%an%x00%ad%x00%D%x00%s")
    fields = iter(rows.split("\0"))
    commits = [dict(hash=h, parents=p.split(), author=a, date=d, refs=r, subject=s)
               for h, p, a, d, r, s in zip(*[fields] * 6)]
    return {"commits": commits}


def commit_stats(root, revision):
    """Count files and text lines against the first parent, including root commits."""
    if not re.fullmatch(r"[0-9a-fA-F]{40}(?:[0-9a-fA-F]{24})?", revision):
        raise ValueError("请指定完整的提交 ID")
    output = git(root, "show", "--format=%at", "--numstat", "--root",
                 "--diff-merges=first-parent", "--find-renames", "-z",
                 "--no-ext-diff", "--no-textconv", "--no-notes", "--no-show-signature",
                 revision + "^{commit}", "--")
    stamp, _, records = output.partition("\0")
    entries = iter(records.lstrip("\n").split("\0"))
    files = added = deleted = 0
    for entry in entries:
        if not entry:
            continue
        add, delete, name = entry.split("\t", 2)
        if not name:  # NUL-separated rename pairs count as one changed file.
            next(entries, None)
            next(entries, None)
        files += 1
        if add != "-" and delete != "-":
            added += int(add)
            deleted += int(delete)
    return {"files": files, "add": added, "del": deleted, "timestamp": int(stamp)}


def find_row(root, path, group):
    file_path(root, path)
    for row in porcelain(root)[group]:
        if row["path"] == path:
            return row
    raise ValueError("文件状态已变更，请刷新")


def change(root, action, path=None):
    group = "staged" if action == "unstage" else "changes"
    if path is None:
        if action == "discard":
            raise ValueError("请指定要放弃更改的文件")
        if action == "stage" and porcelain(root)["conflicts"]:
            raise ValueError("请先在 VS Code 中解决合并冲突")
        paths = ["."]
    else:
        row = find_row(root, path, group)
        paths = [path]
        if row["status"] == "R":
            file_path(root, row["originalPath"])
            paths.append(row["originalPath"])
    if action == "stage":
        git(root, "add", "-A", "--", *paths)
    elif action == "unstage":
        git(root, "reset", "-q", "--", *paths)
    elif row["status"] in ("M", "D", "T"):
        git(root, "restore", "--worktree", "--", *paths)
    else:
        raise ValueError("仅支持放弃已跟踪文件的未暂存修改")


def vscode():
    if os.name != "nt":
        return [executable("code")]
    # Avoid code.cmd: cmd.exe expands metacharacters embedded in filenames.
    for entry in os.get_exec_path():
        if os.path.isabs(entry):
            base = Path(entry).parent
            if (base / "Code.exe").is_file() and (Path(entry) / "code.cmd").is_file():
                return [str(base / "Code.exe")]
    return [executable("code")]


def open_code(path):
    subprocess.Popen([*vscode(), "--reuse-window", str(path)], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def prepare_diff(root, path, group, directory):
    row = find_row(root, path, group)
    staged = group == "staged"
    old_name = row.get("originalPath", path)
    old_revision = ("HEAD:" if staged else ":") + old_name
    before = directory / ("HEAD" if staged else "Index") / Path(old_name).name
    before.parent.mkdir()
    before.write_bytes(b"" if row["status"] in ("A", "U") else
                       git(root, "cat-file", "blob", old_revision, raw=True))
    after = file_path(root, path)
    if staged or row["status"] == "D":
        after = directory / ("Index" if staged else "Deleted") / Path(path).name
        after.parent.mkdir()
        after.write_bytes(b"" if row["status"] == "D" else
                          git(root, "cat-file", "blob", ":" + path, raw=True))
    return before, after


def show_diff(root, path, group):
    if group == "conflicts":
        open_code(file_path(root, path))
        return
    if group not in ("changes", "staged"):
        raise ValueError("无效的分组")
    directory = Path(tempfile.mkdtemp(prefix="herdr-diff-"))
    try:
        before, after = prepare_diff(root, path, group, directory)
        # Keep the snapshots alive only while the diff is open. Run the waiting
        # CLI in a separate process so it doesn't block other panel actions.
        cmd = vscode()
        env = os.environ.copy()
        if os.name == "nt":
            base = Path(cmd[0]).parent
            scripts = [base / "resources/app/out/cli.js", *base.glob("*/resources/app/out/cli.js")]
            cli = next((p for p in scripts if p.is_file()), None)
            if not cli:
                raise ValueError("找不到 VS Code CLI")
            cmd.append(str(cli))
            env["ELECTRON_RUN_AS_NODE"] = "1"
        worker = (
            "import sys, subprocess, shutil\n"
            "try: subprocess.run(sys.argv[2:])\n"
            "finally: shutil.rmtree(sys.argv[1], ignore_errors=True)\n"
        )
        subprocess.Popen([sys.executable, "-I", "-c", worker, str(directory), *cmd,
                          "--reuse-window", "--wait", "--diff", str(before), str(after)],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, env=env)
    except Exception:
        shutil.rmtree(directory, ignore_errors=True)
        raise


def dispatch(action, folder, *args):
    root = Path(folder).resolve(strict=True)
    if action == "discover" and not args:
        return discover(root)
    if not root.is_dir() or top_level(root) != root:
        raise ValueError("请指定 Git 仓库根目录")
    if action == "commitStats" and len(args) == 1:
        return commit_stats(root, args[0])
    if action == "summary" and not args:
        info = porcelain(root)
        return {"branch": info["branch"],
                "count": sum(len(info[g]) for g in ("staged", "changes", "conflicts"))}
    if action == "status" and not args:
        return status(root)
    if action == "graph" and len(args) <= 1:
        return graph(root, *args)
    if action in ("stage", "unstage", "discard") and len(args) <= 1:
        change(root, action, *args)
    elif action == "commit" and len(args) == 1 and args[0].strip():
        git(root, "commit", "-F", "-", data=args[0].encode("utf-8"))
    elif action == "switch" and len(args) == 1 and not args[0].startswith("-"):
        if args[0] not in branches(root):
            raise ValueError("只能切换到已有本地分支")
        git(root, "switch", "--no-guess", "--", args[0])
    elif action in ("pull", "push", "sync", "fetch") and not args:
        if action == "fetch":
            git(root, "fetch")
        if action in ("pull", "sync"):
            git(root, "pull", "--ff-only")
        if action in ("push", "sync"):
            git(root, "push")
    elif action == "code" and len(args) <= 1:
        open_code(file_path(root, args[0]) if args else root)
    elif action == "diff" and len(args) == 2:
        show_diff(root, *args)
    else:
        raise ValueError("无效的操作或参数")
    return {"ok": True}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        if len(sys.argv) < 3 or not sys.argv[2]:
            raise ValueError("需要操作名及工作目录")
        result = dispatch(*sys.argv[1:])
        output = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
        if len(output.encode("utf-8")) >= 8 * 1024 * 1024:
            raise ValueError("Git 数据超过 Herdr 的 8 MiB 限制，请在 VS Code 中查看")
        print(output)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
