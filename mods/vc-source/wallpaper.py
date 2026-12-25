"""Keep this and the previous wallpaper in both light and dark variants."""

import argparse
from contextlib import ExitStack
import json
import math
import os
from pathlib import Path
import random
import re
import shutil
import sys
import tempfile
import uuid

# Herdr uses python -I, so user-site and PYTHONPATH are deliberately ignored.
# Load only this mod's private wheel when the installer supplied one.
private = Path(__file__).resolve().with_name(".pillow")
if private.is_dir():
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(private))

try:
    from PIL import Image, ImageFilter, ImageOps
except (ImportError, OSError):
    Image = None

FORMATS = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}
CACHE = re.compile(r"backgrounds/vc-bg-[0-9a-f]{32}\.(jpg|jpeg|png|bmp|webp)")
DEFAULTS = dict(gallery="", opacity=0.2, blur=0, enabled=False, image=None, lightImage=None, terminalOpacity=1)


def number(value, maximum):
    value = float(value)
    if not math.isfinite(value) or not 0 <= value <= maximum:
        raise ValueError(f"参数应在 0 到 {maximum} 之间")
    return value


def vscode_defaults():
    """Read three optional values once. Code's settings file is JSON with comments."""
    if os.getenv("APPDATA"):
        base = Path(os.environ["APPDATA"])
    elif sys.platform == "darwin":
        base = Path.home() / "Library/Application Support"
    else:
        base = Path(os.getenv("XDG_CONFIG_HOME", Path.home() / ".config"))
    result = DEFAULTS.copy()
    try:
        raw = (base / "Code/User/settings.json").read_text(encoding="utf-8-sig")
        string = r'"(?:[^"\\]|\\.)*"'
        for skip in (r"//[^\r\n]*|/\*.*?\*/", r",(?=\s*[}\]])"):
            raw = re.sub(f"{string}|{skip}", lambda m: m[0] if m[0][0] == '"' else " ", raw, flags=re.S)
        prefs = json.loads(raw)
        if not isinstance(prefs, dict):
            return result
        gallery = prefs.get("backgroundCover.randomImageFolder")
        if isinstance(gallery, str) and gallery and Path(gallery).expanduser().is_absolute():
            result.update(gallery=gallery, enabled=True)
        for key, maximum in (("opacity", 0.8), ("blur", 100)):
            name = "backgroundCover." + key
            # Some settings exports nest numeric tweaks in another settings
            # object. Top-level values always take precedence, including 0.
            fallback = next((v[name] for v in prefs.values()
                             if isinstance(v, dict) and name in v), result[key])
            result[key] = number(prefs.get(name, fallback), maximum)
    except (OSError, ValueError, TypeError, RuntimeError):
        pass  # VS Code is optional.
    return result


def cache_file(home, name):
    # Never use an arbitrary path from a settings file for rotation or cleanup.
    if isinstance(name, str) and CACHE.fullmatch(name):
        path = home / name
        if path.resolve() == path and not path.is_symlink() and path.is_file():
            return path
    return None


def load(home, file):
    if not file.exists():
        return vscode_defaults()
    state = json.loads(file.read_text(encoding="utf-8-sig"))
    if not isinstance(state, dict) or not isinstance(state.get("gallery"), str):
        raise ValueError("无效的壁纸配置")
    state = {**DEFAULTS, **state}
    state["opacity"] = number(state["opacity"], 0.8)
    state["blur"] = number(state["blur"], 100)
    state["terminalOpacity"] = number(state["terminalOpacity"], 1)
    for key in ("image", "lightImage"):
        if not state["enabled"] or not cache_file(home, state[key]):
            state[key] = None
    if not state["image"] and not state["lightImage"]:
        state["terminalOpacity"] = 1
    return state


def save(file, state):
    file.parent.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=file.parent, delete=False) as out:
        tmp = Path(out.name)
        json.dump(state, out, ensure_ascii=False, indent=2)
    try:
        tmp.replace(file)
    finally:
        tmp.unlink(missing_ok=True)


def discard(home, names):
    """Remove only named cache entries. Locked files can be retried next time."""
    locked = []
    for name in set(n for n in names if isinstance(n, str)):
        try:
            path = cache_file(home, name)
            if path:
                path.unlink(missing_ok=True)
        except OSError:
            locked.append(name)
    return locked


def render(source, outputs, opacity, blur):
    if source.stat().st_size > 100 * 1024 * 1024:
        raise ValueError("图片文件过大")
    if Image is None:
        # Use the renderer's terminal background alpha on a minimal install.
        with source.open("rb") as f:
            signature = f.read(12)
            if not (signature.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"BM"))
                    or (signature.startswith(b"RIFF") and signature[8:] == b"WEBP")):
                raise ValueError("无法识别图片")
            f.seek(0)
            shutil.copyfileobj(f, outputs[0])
        return round(1 - opacity, 4)

    with Image.open(source) as src:
        if src.width * src.height > 50_000_000:
            raise ValueError("图片分辨率过大")
        src.thumbnail((3840, 3840))
        oriented = ImageOps.exif_transpose(src)
        # Blur once, in premultiplied alpha for images with transparent edges.
        alpha = "A" in oriented.getbands() or "transparency" in oriented.info
        pixels = oriented.convert("RGBA" if alpha else "RGB")
        if blur:
            if alpha:
                pixels = pixels.convert("RGBa")
            pixels = pixels.filter(ImageFilter.GaussianBlur(blur))
            if alpha:
                pixels = pixels.convert("RGBA")
        for stream, color in zip(outputs, ("#121314", "#F6F7FA")):
            base = Image.new("RGB", pixels.size, color)
            content = pixels
            if alpha:
                content = base.copy()
                content.paste(pixels, mask=pixels.getchannel("A"))
            Image.blend(base, content, opacity).save(stream, "JPEG", quality=91)
    return 0


def choose(home, state, keep):
    folder = Path(state["gallery"]).expanduser()
    if not state["gallery"] or not folder.is_absolute() or not folder.is_dir():
        raise ValueError("请先选择可用的壁纸目录")
    folder = folder.resolve()
    choices = [f for f in folder.iterdir() if f.suffix.lower() in FORMATS and f.is_file()
               and not f.is_symlink() and not CACHE.fullmatch("backgrounds/" + f.name)]
    random.shuffle(choices)
    # Leave a single usable file as a fallback even if all the others are bad.
    choices.sort(key=lambda f: (f.name == state.get("selected")) != keep)
    cache = home / "backgrounds"
    for source in choices:
        suffix = ".jpg" if Image is not None else source.suffix.lower()
        cache.mkdir(exist_ok=True)
        names, streams = [], []
        try:
            with ExitStack() as stack:
                for _ in range(1 if Image is None else 2):
                    name = "backgrounds/vc-bg-" + uuid.uuid4().hex + suffix
                    streams.append(stack.enter_context((home / name).open("xb")))
                    names.append(name)
                opacity = render(source, streams, state["opacity"], state["blur"])
        except Exception:
            discard(home, names)
            continue  # Skip corrupt images. Never publish a partially rendered pair.
        state.update(gallery=str(folder), selected=source.name, image=names[0],
                     lightImage=names[-1], terminalOpacity=opacity)
        return
    raise ValueError("目录中没有可用的 JPG、PNG、BMP 或 WebP 图片")


def update(home, file, old, args):
    if args.current:
        return old
    state = old.copy()
    if args.off:
        state.update(enabled=False, image=None, lightImage=None, terminalOpacity=1)
    if args.gallery is not None:
        state.update(gallery=str(Path(args.gallery).expanduser().resolve()), enabled=True)
    if args.next:
        state["enabled"] = True
    if args.opacity is not None:
        state["opacity"] = number(args.opacity, 0.8)
    if args.blur is not None:
        state["blur"] = number(args.blur, 100)
    if state["enabled"]:
        # Preserve the original selection when upgrading a single-image cache.
        upgrade = old["enabled"] and bool(old["image"]) and not old["lightImage"]
        keep = args.opacity is not None or args.blur is not None
        choose(home, state, keep or (upgrade and not args.next and args.gallery is None))
    elif not args.off and state == old:
        if not any(old.get(k) for k in ("locked", "previous", "previousLight")):
            return old

    # Publish a complete pair before retiring anything the window might use.
    stale = [old.get("previous"), old.get("previousLight")]
    locked = state.pop("locked", [])
    if isinstance(locked, list):
        stale.extend(locked[:16])
    state.update(previous=old["image"], previousLight=old["lightImage"])
    if not state["enabled"]:
        stale.extend([old["image"], old["lightImage"]])
        state.update(previous=None, previousLight=None)
    keep = [state[k] for k in ("image", "lightImage", "previous", "previousLight")]
    try:
        save(file, state)
    except OSError:
        discard(home, [state["image"], state["lightImage"]])
        raise
    retry = discard(home, (name for name in stale if name not in keep))
    if retry:
        state["locked"] = retry[:16]
        try:
            save(file, state)
        except OSError:
            pass  # The new wallpaper itself has already been saved.
    return state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("home", type=Path)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--gallery")
    options.add_argument("--current", action="store_true")
    options.add_argument("--off", action="store_true")
    options.add_argument("--next", action="store_true")
    options.add_argument("--opacity")
    options.add_argument("--blur")
    args = parser.parse_args()
    state = DEFAULTS.copy()
    result = {}
    try:
        home = args.home.resolve(strict=True)
        file = home / ".customize-herdr/wallpaper.json"
        for target in (file, home / "backgrounds"):
            if target.resolve() != target or target.is_symlink():
                raise ValueError("壁纸缓存和配置必须位于 Herdr 主目录")
        state = load(home, file)
        state = update(home, file, state, args)
    except (OSError, ValueError, RuntimeError, TypeError) as error:
        result["warning"] = str(error)
    result.update({key: state[key] for key in DEFAULTS})
    if Image is None and state["image"] and state["blur"]:
        result.setdefault("warning", "暂时无法使用模糊，已保留透明度。联网后重新运行安装脚本即可重试")
    print(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()
