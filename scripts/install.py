"""Install two layouts and their private mods into an initialized Herdr home."""

import argparse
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


ROOT = Path(__file__).resolve().parents[1]
LAYOUTS = ("vc-left", "vc-right")
ASSETS = {"layouts/vc-left.json", "layouts/vc-right.json", "themes/vc-dark.json", "themes/vc-light.json"}
STATE = ".customize-herdr"
MANIFEST = STATE + "/manifest.json"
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
    return path.read_bytes() if path.exists() else None


def _digest(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None


def _installed_digest(key, data):
    # Herdr rewrites layout JSON as the wallpaper changes. Those values are
    # rebuilt from wallpaper.json when the source control mod starts.
    if data is None or not key.startswith("layouts/"):
        return _digest(data)
    try:
        layout = json.loads(data)
    except ValueError:
        return _digest(data)  # Archive a malformed local edit, too.
    if isinstance(layout, dict):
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


def _plan(home, old, files, previous):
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
                continue  # Preserve the wallpaper when no structural updates are required.
        else:
            data = original
            if original is not None:
                changes[backup] = None
        if current != data:
            changes[path] = data

    manifest = _path(home, MANIFEST)
    content = json.dumps({"version": 1, "previous": previous, "files": managed},
                         indent=2, sort_keys=True).encode() if managed else None
    if _read(manifest) != content:
        changes[manifest] = content
    return changes


def _write(path, data, scratch):
    if data is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(exist_ok=True, parents=True)
    scratch.write_bytes(data)
    scratch.replace(path)


def _apply(home, work, changes, activate):
    # Roll back files on write errors and rejected layout switches.
    before = {}
    scratch = work / "pending"
    try:
        for path, data in changes.items():
            before[path] = _read(path)
            _write(path, data, scratch)
        if activate:
            activate()
    except BaseException:
        for path, data in reversed(before.items()):
            if _read(path) == changes[path]:
                _write(path, data, scratch)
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


def deploy(home: Path, *, remove=False, side=None, no_switch=False, offline=False):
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
        if not remove:
            files.update(_pillow_files(home, work, saved["files"], offline))
        changes = _plan(home, saved["files"], files, saved["previous"])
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
        _apply(home, work, changes, activate)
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
    try:
        deploy(remove=remove, **vars(parser.parse_args()))
    except (KeyError, ValueError, TypeError, OSError, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
