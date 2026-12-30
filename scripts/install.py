"""Install two layouts and their private mods into an initialized Herdr home."""

import argparse
import ctypes
from datetime import datetime
from functools import partial
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import uuid


ROOT = Path(__file__).resolve().parents[1]
LAYOUTS = ("vc-left", "vc-right")
ASSETS = {"layouts/vc-left.json", "layouts/vc-right.json", "themes/vc-dark.json", "themes/vc-light.json"}
STATE = ".customize-herdr"
MANIFEST = STATE + "/manifest.json"
KEYS_FILE = "keys.json"
KEYS_BACKUP = STATE + "/originals/keys.json"
PROGRAMS_FILE = "programs.json"
PROGRAMS_BACKUP = STATE + "/originals/programs.json"
SMART_BINDINGS = {"ctrl-c": "vc-tabs.smart-copy"}
COPY_BINDINGS = {
    "ctrl-c": "vc-tabs.copy-only",
    "ctrl-shift-c": {"command": "terminal.send_key", "args": {"keys": "ctrl-c"}},
}
CODEX_COPY_RUN = [
    "codex",
    "--no-daemon",
    "-c",
    "tui.copy_on_select=always",
    "-c",
    "tui.copy_on_select_clear_selection=true",
]
PILLOW = "mods/vc-source/.pillow/"
PILLOW_CHECK = """
import io, sys
if len(sys.argv) > 1:
    sys.path.insert(0, sys.argv[1])
from PIL import Image, ImageFilter, ImageOps
frame = ImageOps.exif_transpose(Image.new("RGB", (2, 2)))
frame.filter(ImageFilter.GaussianBlur(1)).save(io.BytesIO(), "JPEG")
"""


def _herdr():
    exe = shutil.which("herdr-app")
    if not exe and os.environ.get("LOCALAPPDATA"):
        local = Path(os.environ["LOCALAPPDATA"]) / "Programs/herdr-app/herdr-app.exe"
        if local.is_file():
            exe = str(local)
    return exe


def _run(home, exe, *args):
    proc = subprocess.run(
        [exe, *args], env=dict(os.environ, HERDR_APP_HOME=str(home)),
        capture_output=True, encoding="utf-8", errors="replace", timeout=30,
    )
    if proc.returncode:
        raise RuntimeError(f"herdr-app {' '.join(args)} failed. "
                           f"{proc.stderr.strip()} {proc.stdout.strip()}")


def _switch(home, exe, name):
    # Allow the watcher to discover a newly added layout.
    for attempt in range(3):
        try:
            _run(home, exe, "do", "layout.switch", "--name", name)
            return
        except RuntimeError:
            if attempt == 2:
                raise
            time.sleep(0.5)


def _build(home, dest):
    if __package__:
        from . import appearance, sections
    else:
        import appearance, sections
    appearance.build(home, dest)
    sections.controls(dest, home)


def _package(home, dest, exe):
    _build(home, dest)
    source = dest / "mods/vc-source"
    shutil.copytree(ROOT / "mods/vc-source", source,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".git", ".pillow",
                                                  "gpui-kit.d.ts", "jsconfig.json"))
    (source / "runtime.js").write_text(
        f"export const PYTHON = {json.dumps(sys.executable)};\n", encoding="utf-8")

    files = {p.relative_to(dest).as_posix(): p.read_bytes()
             for p in sorted(dest.rglob("*")) if p.is_file() and p.name not in {"gpui-kit.d.ts", "jsconfig.json"}}
    missing = (ASSETS | {"mods/vc-source/main.js", "mods/vc-source/mod.json"}) - files.keys()
    if missing:
        raise ValueError("Missing package files: " + ", ".join(sorted(missing)))
    for key, data in files.items():
        if key in ASSETS or key.endswith("/mod.json"):
            json.loads(data)
    if exe:
        for mod in sorted((dest / "mods").glob("vc-*")):
            _run(home, exe, "check", str(mod))
            print(f"Checked {mod.name}")
    else:
        print("Offline install: herdr-app unavailable, skipped mod checks.", file=sys.stderr)
    return files


def _read(path):
    try:
        return path.read_bytes() if path.exists() else None
    except PermissionError as err:
        if os.name == "nt":
            raise PermissionError(
                f"Access denied reading {path}. This usually happens after an elevated install "
                f"with restricted Windows ACLs. Run `icacls \"{path.parent}\" /reset /T /C` "
                "or re-run install.py once in an Administrator PowerShell."
            ) from err
        raise


if os.name == "nt":
    from ctypes import wintypes

    _advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _GetNamedSecurityInfoW = _advapi32.GetNamedSecurityInfoW
    _GetNamedSecurityInfoW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    _GetNamedSecurityInfoW.restype = wintypes.DWORD
    _GetSecurityDescriptorControl = _advapi32.GetSecurityDescriptorControl
    _GetSecurityDescriptorControl.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(wintypes.WORD),
        ctypes.POINTER(wintypes.DWORD),
    ]
    _GetSecurityDescriptorControl.restype = wintypes.BOOL
    _LocalFree = _kernel32.LocalFree
    _LocalFree.argtypes = [ctypes.c_void_p]
    _LocalFree.restype = ctypes.c_void_p


def _has_protected_dacl(path):
    """Report whether an existing Windows file blocks inherited NTFS permissions."""
    if os.name != "nt" or not path.exists():
        return False
    sd = ctypes.c_void_p()
    rc = _GetNamedSecurityInfoW(str(path), 1, 4, None, None, None, None, ctypes.byref(sd))
    if rc != 0 or not sd:
        return False
    try:
        control = wintypes.WORD()
        revision = wintypes.DWORD()
        if not _GetSecurityDescriptorControl(sd, ctypes.byref(control), ctypes.byref(revision)):
            return False
        return bool(control.value & 0x1000)
    finally:
        _LocalFree(sd)


def _digest(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None


def _find_main_node(node):
    if isinstance(node, dict):
        if node.get("id") == "main":
            return node
        for child in node.get("children", []):
            found = _find_main_node(child)
            if found is not None:
                return found
    return None


def _canonicalize_splits(node):
    if isinstance(node, list):
        for i, item in enumerate(node):
            if isinstance(item, dict) and item.get("id") == "vc-split-root":
                main = _find_main_node(item)
                if main is not None:
                    main.pop("size", None)
                    node[i] = main
                    continue
            _canonicalize_splits(item)
    elif isinstance(node, dict):
        for value in node.values():
            _canonicalize_splits(value)


def _installed_digest(key, data):
    # Herdr rewrites layout JSON as the wallpaper changes or workspace splits
    # open. Those values are managed live without flagging hand edits.
    if data is None or not key.startswith("layouts/"):
        return _digest(data)
    try:
        layout = json.loads(data)
    except ValueError:
        return _digest(data)  # Archive a malformed local edit, too.
    if isinstance(layout, dict):
        _canonicalize_splits(layout)
        # Canonicalize to the original dark value for old manifests too.
        if layout.get("theme") == "vc-light":
            layout["theme"] = "vc-dark"
        layout.pop("terminal_opacity", None)
        nodes = [layout]
        while nodes:
            node = nodes.pop()
            if isinstance(node, list):
                nodes.extend(node)
            elif isinstance(node, dict):
                if node.get("id") == "main":
                    node.pop("background", None)
                    content = node.get("content")
                    if isinstance(content, dict) and isinstance(content.get("pane"), dict):
                        content["pane"].pop("background", None)
                nodes.extend(node.values())
    return _digest(json.dumps(layout, sort_keys=True).encode())


def _path(home, name):
    """Never follow redirects into another mod or an external folder."""
    path = home / name
    if not path.is_relative_to(home) or path.resolve() != path:
        raise ValueError(f"Unsafe path: {path}")
    return path


def _owned(home, key):
    p = Path(key)
    if key not in ASSETS and not (
        len(p.parts) >= 3 and p.parts[0] == "mods" and p.parts[1].startswith("vc-")
        and p.as_posix() == key and ".." not in p.parts and ":" not in key
    ):
        raise ValueError(f"Unexpected file in package or manifest: {key}")
    return _path(home, key)


def _pillow_works(folder=None):
    """Match the isolated wallpaper process. Never mistake user-site PIL for a usable install."""
    cmd = [sys.executable, "-I", "-B"]
    if folder is not None:
        cmd.append("-S")  # Test only the private copy, even if a system copy exists.
    cmd.extend(["-c", PILLOW_CHECK])
    if folder is not None:
        cmd.append(str(folder))
    try:
        return subprocess.run(cmd, capture_output=True, timeout=15).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _pillow_files(home, work, old, offline):
    """Stage an optional wheel alongside the mod, using normal install/rollback ownership."""
    cached = {k: _read(_owned(home, k)) for k in old if k.startswith(PILLOW)}
    if cached and all(data is not None and _digest(data) == old[k]["installed"]
                      for k, data in cached.items()) and _pillow_works(_path(home, PILLOW)):
        print("Reusing private Pillow for wallpapers.")
        return cached
    if _pillow_works():
        print("Using Pillow from the selected Python interpreter.")
        return {}
    reason = "offline mode"
    if not offline:
        print("Installing private Pillow for wallpapers...", flush=True)
        target = work / "pillow"
        cmd = [sys.executable, "-I", "-m", "pip", "install", "--disable-pip-version-check",
               "--no-input", "--retries", "1", "--timeout", "10", "--only-binary=:all:",
               "--no-deps", "--no-compile", "--target", str(target), "Pillow>=10"]
        try:
            result = subprocess.run(cmd, capture_output=True, timeout=90)
            if result.returncode == 0 and _pillow_works(target):
                return {PILLOW + p.relative_to(target).as_posix(): p.read_bytes()
                        for p in sorted(target.rglob("*")) if p.is_file()}
            reason = "pip or wheel verification failed"
        except (OSError, subprocess.TimeoutExpired) as exc:
            reason = type(exc).__name__
    print(f"Warning: Pillow unavailable ({reason}). Using native wallpaper opacity without "
          "blur. Rerun the installer when online to retry.", file=sys.stderr)
    return {}


def _load_keys_object(path, data):
    if data is None:
        return {}
    parsed = json.loads(data)
    if not isinstance(parsed, dict):
        raise ValueError(f"Expected JSON object in {path}")
    terminal = parsed.get("terminal")
    if terminal is not None and not isinstance(terminal, dict):
        raise ValueError(f"Expected 'terminal' object in {path}")
    return parsed


def _restore_managed_keys(data, managed, created_terminal):
    terminal = data.get("terminal")
    if not isinstance(terminal, dict):
        return
    for key, info in managed.items():
        if key in terminal and terminal[key] == info["applied"]:
            if info["prev_present"]:
                terminal[key] = info["prev_value"]
            else:
                del terminal[key]
    if created_terminal and terminal == {}:
        data.pop("terminal", None)


def _plan_keys(home, saved_ctrl_c, target_mode, remove):
    keys_path = _path(home, KEYS_FILE)
    backup_path = _path(home, KEYS_BACKUP)
    current = _read(keys_path)
    backup = _read(backup_path)
    changes = {}

    if remove or target_mode == "off":
        if saved_ctrl_c is None:
            return changes, None
        if not isinstance(saved_ctrl_c, dict):
            raise ValueError("Unsupported ctrl_c metadata in manifest.")
        if saved_ctrl_c["had_file"]:
            if _digest(backup) != saved_ctrl_c["original_digest"]:
                raise ValueError(f"Missing or modified backup: {backup_path}")
        elif backup is not None:
            raise ValueError(f"Unexpected backup file: {backup_path}")
        if current is not None:
            applied_digest = saved_ctrl_c.get("applied_digest")
            if applied_digest is not None and _digest(current) == applied_digest:
                changes[keys_path] = backup if saved_ctrl_c["had_file"] else None
            else:
                data = _load_keys_object(keys_path, current)
                _restore_managed_keys(
                    data,
                    saved_ctrl_c.get("managed", {}),
                    bool(saved_ctrl_c.get("created_terminal")),
                )
                restored = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
                if restored != current:
                    changes[keys_path] = restored
        if backup is not None:
            changes[backup_path] = None
        return changes, None

    bindings = SMART_BINDINGS if target_mode == "smart" else COPY_BINDINGS
    data = _load_keys_object(keys_path, current)
    if saved_ctrl_c is None:
        if backup is not None:
            raise ValueError(f"Untracked backup already exists: {backup_path}")
        had_file = current is not None
        original_digest = _digest(current)
        created_terminal = "terminal" not in data
        managed = {}
        was_dirty = False
        if had_file:
            changes[backup_path] = current
    else:
        if not isinstance(saved_ctrl_c, dict):
            raise ValueError("Unsupported ctrl_c metadata in manifest.")
        if saved_ctrl_c["had_file"]:
            if _digest(backup) != saved_ctrl_c["original_digest"]:
                raise ValueError(f"Missing or modified backup: {backup_path}")
        elif backup is not None:
            raise ValueError(f"Unexpected backup file: {backup_path}")
        had_file = saved_ctrl_c["had_file"]
        original_digest = saved_ctrl_c["original_digest"]
        created_terminal = bool(saved_ctrl_c.get("created_terminal"))
        managed = {k: dict(v) for k, v in saved_ctrl_c.get("managed", {}).items()}
        prev_applied = saved_ctrl_c.get("applied_digest")
        was_dirty = prev_applied is None or _digest(current) != prev_applied

    terminal = data.get("terminal")
    if isinstance(terminal, dict) and saved_ctrl_c is not None and saved_ctrl_c.get("mode") == target_mode:
        if all(k in terminal and terminal[k] == val for k, val in bindings.items()) and set(managed) == set(bindings):
            if current is not None and _has_protected_dacl(keys_path):
                changes[keys_path] = current
            if backup is not None and _has_protected_dacl(backup_path):
                changes[backup_path] = backup
            return changes, saved_ctrl_c

    terminal = data.setdefault("terminal", {})
    for old_key in list(managed):
        if old_key not in bindings:
            info = managed.pop(old_key)
            if old_key in terminal and terminal[old_key] == info["applied"]:
                if info["prev_present"]:
                    terminal[old_key] = info["prev_value"]
                else:
                    del terminal[old_key]
    for key, val in bindings.items():
        if key not in managed:
            managed[key] = {
                "prev_present": key in terminal,
                "prev_value": terminal.get(key),
                "applied": val,
            }
        else:
            managed[key]["applied"] = val
        terminal[key] = val

    new_bytes = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    if current != new_bytes or (current is not None and _has_protected_dacl(keys_path)):
        changes[keys_path] = new_bytes
        applied_bytes = new_bytes
    else:
        applied_bytes = current
    if backup is not None and backup_path not in changes and _has_protected_dacl(backup_path):
        changes[backup_path] = backup
    applied_digest = None if was_dirty else _digest(applied_bytes)
    meta = {
        "mode": target_mode,
        "had_file": had_file,
        "original_digest": original_digest,
        "applied_digest": applied_digest,
        "created_terminal": created_terminal,
        "managed": managed,
    }
    return changes, meta


def _load_programs_object(path, data):
    if data is None:
        return {}
    parsed = json.loads(data)
    if not isinstance(parsed, dict):
        raise ValueError(f"Expected JSON object in {path}")
    programs = parsed.get("programs")
    if programs is not None:
        if not isinstance(programs, dict):
            raise ValueError(f"Expected 'programs' object in {path}")
        codex = programs.get("codex")
        if codex is not None and not isinstance(codex, dict):
            raise ValueError(f"Expected 'programs.codex' object in {path}")
    return parsed


def _restore_managed_programs(data, meta):
    programs = data.get("programs")
    if not isinstance(programs, dict):
        return False
    codex = programs.get("codex")
    if not isinstance(codex, dict) or codex.get("run") != meta.get("applied_run"):
        return False
    if meta.get("prev_run_present"):
        codex["run"] = meta["prev_run"]
    else:
        codex.pop("run", None)
    if meta.get("created_codex") and codex == {}:
        programs.pop("codex", None)
    if meta.get("created_programs") and programs == {}:
        data.pop("programs", None)
    return True


def _plan_programs(home, saved_codex_copy, target_mode, explicit, remove, keep_opt_out):
    programs_path = _path(home, PROGRAMS_FILE)
    backup_path = _path(home, PROGRAMS_BACKUP)
    current = _read(programs_path)
    backup = _read(backup_path)
    changes = {}

    if saved_codex_copy is not None and (
        not isinstance(saved_codex_copy, dict)
        or saved_codex_copy.get("mode") not in ("on", "off")
    ):
        raise ValueError("Unsupported codex_copy metadata in manifest.")

    active_saved = (
        saved_codex_copy
        if isinstance(saved_codex_copy, dict) and saved_codex_copy.get("mode") == "on"
        else None
    )

    if remove or target_mode == "off":
        next_meta = {"mode": "off", "explicit": True} if (not remove and keep_opt_out) else None
        if active_saved is None:
            return changes, next_meta
        if active_saved["had_file"]:
            if _digest(backup) != active_saved["original_digest"]:
                raise ValueError(f"Missing or modified backup: {backup_path}")
        elif backup is not None:
            raise ValueError(f"Unexpected backup file: {backup_path}")
        if current is not None:
            applied_digest = active_saved.get("applied_digest")
            if applied_digest is not None and _digest(current) == applied_digest:
                changes[programs_path] = backup if active_saved["had_file"] else None
            else:
                data = _load_programs_object(programs_path, current)
                if _restore_managed_programs(data, active_saved):
                    if not active_saved["had_file"] and data == {}:
                        changes[programs_path] = None
                    else:
                        restored = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
                        if restored != current:
                            changes[programs_path] = restored
        if backup is not None:
            changes[backup_path] = None
        return changes, next_meta

    data = _load_programs_object(programs_path, current)
    if active_saved is None:
        if backup is not None:
            raise ValueError(f"Untracked backup already exists: {backup_path}")
        had_file = current is not None
        original_digest = _digest(current)
        programs_obj = data.get("programs")
        created_programs = not isinstance(programs_obj, dict)
        codex_obj = programs_obj.get("codex") if isinstance(programs_obj, dict) else None
        created_codex = not isinstance(codex_obj, dict)
        prev_run_present = isinstance(codex_obj, dict) and "run" in codex_obj
        prev_run = codex_obj.get("run") if prev_run_present else None
        was_dirty = False
        if had_file:
            changes[backup_path] = current
    else:
        if active_saved["had_file"]:
            if _digest(backup) != active_saved["original_digest"]:
                raise ValueError(f"Missing or modified backup: {backup_path}")
        elif backup is not None:
            raise ValueError(f"Unexpected backup file: {backup_path}")
        had_file = active_saved["had_file"]
        original_digest = active_saved["original_digest"]
        created_programs = bool(active_saved.get("created_programs"))
        created_codex = bool(active_saved.get("created_codex"))
        prev_run_present = bool(active_saved.get("prev_run_present"))
        prev_run = active_saved.get("prev_run")
        prev_applied = active_saved.get("applied_digest")
        was_dirty = prev_applied is None or _digest(current) != prev_applied

    programs_obj = data.get("programs")
    codex_obj = programs_obj.get("codex") if isinstance(programs_obj, dict) else None
    if (
        active_saved is not None
        and isinstance(codex_obj, dict)
        and active_saved.get("applied_run") == list(CODEX_COPY_RUN)
        and codex_obj.get("run") == list(CODEX_COPY_RUN)
    ):
        if current is not None and _has_protected_dacl(programs_path):
            changes[programs_path] = current
        if backup is not None and _has_protected_dacl(backup_path):
            changes[backup_path] = backup
        if bool(active_saved.get("explicit")) == bool(explicit):
            return changes, active_saved
        return changes, {
            **active_saved,
            "explicit": bool(explicit),
            "applied_digest": None if was_dirty else _digest(current),
        }

    programs_obj = data.setdefault("programs", {})
    codex_obj = programs_obj.setdefault("codex", {})
    codex_obj["run"] = list(CODEX_COPY_RUN)
    new_bytes = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    if current != new_bytes or (current is not None and _has_protected_dacl(programs_path)):
        changes[programs_path] = new_bytes
        applied_bytes = new_bytes
    else:
        applied_bytes = current
    if backup is not None and backup_path not in changes and _has_protected_dacl(backup_path):
        changes[backup_path] = backup
    applied_digest = None if was_dirty else _digest(applied_bytes)
    meta = {
        "mode": "on",
        "explicit": bool(explicit),
        "had_file": had_file,
        "original_digest": original_digest,
        "applied_digest": applied_digest,
        "created_programs": created_programs,
        "created_codex": created_codex,
        "prev_run_present": prev_run_present,
        "prev_run": prev_run,
        "applied_run": list(CODEX_COPY_RUN),
    }
    return changes, meta


def _plan(home, old, files, previous, *, ctrl_c_meta=None, codex_copy_meta=None, extra_changes=None):
    """Write only changed files. Keep the pre-install copy across upgrades."""
    changes = {}
    managed = {}
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    # Herdr hot-reloads files. Install dependencies before views and layouts,
    # and detach layouts before removing their mods.
    keys = sorted(old.keys() | files.keys(),
                  key=lambda k: (k.startswith("layouts/"), k.endswith("/main.js"), k),
                  reverse=not files)
    for key in keys:
        path = _owned(home, key)
        backup = _path(home, f"{STATE}/originals/{key}")
        current = _read(path)
        original = _read(backup)
        current_digest = _installed_digest(key, current)
        if key in old:
            if current is not None and current_digest != old[key]["installed"]:
                if not key.startswith("layouts/"):
                    raise ValueError(f"Local edits in {path}. Save them separately and restore "
                                     "the installed version before trying again.")
                archive = _path(home, f"{STATE}/edits/{stamp}/{key}")
                if archive.exists():
                    raise ValueError(f"Backup already exists: {archive}")
                changes[archive] = current
            if _digest(original) != old[key]["original"]:
                raise ValueError(f"Missing or modified backup: {backup}")
        elif original is not None:
            raise ValueError(f"Untracked backup already exists: {backup}")
        elif current is not None:
            original = current
            changes[backup] = original

        if key in files:
            data = files[key]
            digest = _installed_digest(key, data)
            managed[key] = {"installed": digest, "original": _digest(original)}
            if key in old and digest == current_digest and not (
                    key.startswith("layouts/") and b"backgrounds/vc-bg-" in data and
                    b"backgrounds/vc-bg-" not in (current or b"")):
                if current is not None and _has_protected_dacl(path):
                    changes[path] = current  # Heal Windows ACL while preserving live layout edits.
                if original is not None and backup not in changes and _has_protected_dacl(backup):
                    changes[backup] = original
                continue  # Preserve the wallpaper when no structural updates are required.
            if original is not None and backup not in changes and _has_protected_dacl(backup):
                changes[backup] = original
        else:
            data = original
            if original is not None:
                changes[backup] = None
        if current != data or (data is not None and _has_protected_dacl(path)):
            changes[path] = data

    if extra_changes:
        changes.update(extra_changes)

    manifest = _path(home, MANIFEST)
    manifest_data = {"version": 1, "previous": previous, "files": managed}
    if ctrl_c_meta is not None:
        manifest_data["ctrl_c"] = ctrl_c_meta
    if codex_copy_meta is not None:
        manifest_data["codex_copy"] = codex_copy_meta
    content = (
        json.dumps(manifest_data, indent=2, sort_keys=True).encode()
        if (managed or ctrl_c_meta or codex_copy_meta)
        else None
    )
    if _read(manifest) != content or (content is not None and _has_protected_dacl(manifest)):
        changes[manifest] = content
    return changes


def _write(path, data):
    if data is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(exist_ok=True, parents=True)
    # Create the sibling temp file directly in path.parent so Windows NTFS
    # inherits normal folder permissions instead of TemporaryDirectory's 0o700 DACL.
    tmp = path.parent / f".vc-tmp-{os.getpid()}-{uuid.uuid4().hex}"
    try:
        with tmp.open("xb") as handle:
            handle.write(data)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def _apply(home, changes, activate):
    # Roll back files on write errors and rejected layout switches.
    before = {}
    try:
        for path, data in changes.items():
            before[path] = _read(path)
            _write(path, data)
        if activate:
            activate()
    except BaseException:
        for path, data in reversed(before.items()):
            if _read(path) == changes[path]:
                _write(path, data)
        raise
    finally:
        for path in before:
            parent = path.parent
            while parent != home and parent not in (home / "mods", home / "layouts", home / "themes"):
                try:
                    parent.rmdir()  # Never remove a non-empty directory.
                except OSError:
                    break
                parent = parent.parent


def deploy(
    home: Path,
    *,
    remove=False,
    side=None,
    no_switch=False,
    offline=False,
    ctrl_c=None,
    codex_copy=None,
):
    home = home.expanduser().resolve()
    if not (home / "layouts/main.json").is_file():
        raise ValueError(f"Missing {home / 'layouts/main.json'}. Start Herdr once first.")
    manifest = _path(home, MANIFEST)
    if remove and not manifest.exists():
        print(f"No installation found in {home}")
        return
    exe = _herdr()
    if not exe and not no_switch:
        raise ValueError("Add herdr-app to PATH or pass --no-switch for an offline installation.")
    if not remove and ctrl_c is not None and ctrl_c not in ("smart", "copy", "off"):
        raise ValueError(f"Unsupported --ctrl-c mode: {ctrl_c}")
    if not remove and codex_copy is not None and codex_copy not in ("on", "off"):
        raise ValueError(f"Unsupported --codex-copy mode: {codex_copy}")
    with TemporaryDirectory(dir=home, prefix=".vc-stage-") as temp:
        work = Path(temp)
        files = {} if remove else _package(home, work / "bundle", exe)
        shared = json.loads(_read(home / "shared.json") or b"{}")
        if not isinstance(shared, dict):
            raise ValueError(f"Invalid shared state in {home / 'shared.json'}")
        active = shared.get("layout") or "main"
        saved = json.loads(manifest.read_bytes()) if manifest.exists() else {
            "version": 1, "files": {}, "previous": active if active not in LAYOUTS else "main",
        }
        if saved["version"] != 1 or not isinstance(saved["files"], dict):
            raise ValueError(f"Unsupported manifest: {manifest}")
        saved_ctrl_c = saved.get("ctrl_c")
        if remove:
            effective_ctrl_c = "off"
        elif sys.platform == "darwin":
            if ctrl_c in ("smart", "copy"):
                print("macOS separates Cmd+C and Ctrl+C natively; skipping --ctrl-c keybinding.",
                      file=sys.stderr)
            effective_ctrl_c = "off"
        elif ctrl_c is not None:
            effective_ctrl_c = ctrl_c
        elif isinstance(saved_ctrl_c, dict) and saved_ctrl_c.get("mode") in ("smart", "copy"):
            effective_ctrl_c = saved_ctrl_c["mode"]
        else:
            effective_ctrl_c = "off"
        saved_codex_copy = saved.get("codex_copy")
        if remove:
            effective_codex_copy, codex_copy_explicit, keep_opt_out = "off", False, False
        elif codex_copy == "on":
            effective_codex_copy, codex_copy_explicit, keep_opt_out = "on", True, False
        elif codex_copy == "off":
            effective_codex_copy, codex_copy_explicit, keep_opt_out = (
                "off",
                True,
                effective_ctrl_c in ("smart", "copy"),
            )
        elif (
            isinstance(saved_codex_copy, dict)
            and saved_codex_copy.get("mode") == "off"
            and saved_codex_copy.get("explicit")
        ):
            effective_codex_copy, codex_copy_explicit, keep_opt_out = (
                "off",
                True,
                effective_ctrl_c in ("smart", "copy"),
            )
        elif (
            isinstance(saved_codex_copy, dict)
            and saved_codex_copy.get("mode") == "on"
            and saved_codex_copy.get("explicit")
        ):
            effective_codex_copy, codex_copy_explicit, keep_opt_out = "on", True, False
        elif effective_ctrl_c in ("smart", "copy"):
            effective_codex_copy, codex_copy_explicit, keep_opt_out = "on", False, False
        else:
            effective_codex_copy, codex_copy_explicit, keep_opt_out = "off", False, False
        if not remove:
            files.update(_pillow_files(home, work, saved["files"], offline))
        keys_changes, ctrl_c_meta = _plan_keys(home, saved_ctrl_c, effective_ctrl_c, remove)
        programs_changes, codex_copy_meta = _plan_programs(
            home,
            saved_codex_copy,
            effective_codex_copy,
            codex_copy_explicit,
            remove,
            keep_opt_out,
        )
        changes = _plan(
            home,
            saved["files"],
            files,
            saved["previous"],
            ctrl_c_meta=ctrl_c_meta,
            codex_copy_meta=codex_copy_meta,
            extra_changes={**keys_changes, **programs_changes},
        )
        activate = None
        if remove:
            if not no_switch and active in LAYOUTS:
                previous = saved["previous"]
                if Path(previous).name != previous or not (home / "layouts" / f"{previous}.json").is_file():
                    previous = "main"
                _switch(home, exe, previous)
        else:
            target = "vc-" + (side or ("right" if active == "vc-right" else "left"))
            if not no_switch:
                activate = partial(_switch, home, exe, target)
        _apply(home, changes, activate)
    for path in changes:
        if path.is_relative_to(home / STATE / "edits"):
            print(f"Saved customized layout: {path}")
    print(f"{'Uninstalled from' if remove else 'Installed in'} {home}")
    if not remove:
        print(f"State and original files: {home / STATE}")
        if no_switch:
            print(f"Activate with: herdr-app do layout.switch --name {target}")


def main(remove=False):
    parser = argparse.ArgumentParser(description="Remove customize_herdr" if remove else __doc__)
    default_home = os.environ.get("HERDR_APP_HOME") or Path.home() / ".config/herdr-app"
    parser.add_argument("--home", type=Path, default=default_home, help="Herdr configuration directory")
    parser.add_argument("--no-switch", action="store_true", help="Skip the layout switch")
    if not remove:
        parser.add_argument("--offline", action="store_true", help="Use existing Pillow only, without downloads")
        parser.add_argument("--side", choices=("left", "right"), help="Dock Spaces on this side")
        parser.add_argument(
            "--ctrl-c",
            choices=("smart", "copy", "off"),
            default=None,
            help="Windows/Linux Ctrl+C mode: smart (copy when selected, interrupt otherwise), copy, or off",
        )
        parser.add_argument(
            "--codex-copy",
            choices=("on", "off"),
            default=None,
            help="Inject Codex copy_on_select launch flags into Herdr's programs.json (auto-enabled with --ctrl-c smart/copy)",
        )
    try:
        deploy(remove=remove, **vars(parser.parse_args()))
    except (KeyError, ValueError, TypeError, OSError, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
