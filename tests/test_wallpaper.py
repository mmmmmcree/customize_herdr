"""The wallpaper CLI must operate on its own cache, never on original images."""

from base64 import b64decode
import json
import os
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

try:
    from PIL import Image
except ImportError:
    Image = None

SCRIPT = Path(__file__).resolve().parents[1] / "mods/vc-source/wallpaper.py"
PIXEL = b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")


class Wallpaper(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir()
        self.state = self.home / ".customize-herdr/wallpaper.json"
        self.pictures = self.root / "测试 pictures"
        self.pictures.mkdir()
        for name in ("first.png", "second.PNG"):
            (self.pictures / name).write_bytes(PIXEL)
        self.config = self.root / "Code/User/settings.json"

    def cli(self, *args, minimal=False):
        cmd = [sys.executable, "-I"] + (["-S"] if minimal else [])
        result = subprocess.run([*cmd, SCRIPT, self.home, *args], check=True, capture_output=True,
                                env={**os.environ, "APPDATA": str(self.root)})
        return json.loads(result.stdout)

    def selected(self):
        return json.loads(self.state.read_text(encoding="utf-8"))["selected"]

    def test_jsonc_and_next_without_repeats(self):
        self.config.parent.mkdir(parents=True)
        self.config.write_text('{\n// default gallery\n"backgroundCover.randomImageFolder": '
                               + json.dumps(str(self.pictures)) + ',\n"preferences": '
                               '{"backgroundCover.blur":5,}, /* compatible */\n}', encoding="utf-8-sig")
        current = self.cli("--current")
        self.assertEqual(current["opacity"], 0.2)
        self.assertEqual(current["blur"], 5)
        self.assertFalse(self.state.exists())
        first = self.cli()
        self.assertTrue((self.home / first["image"]).is_file())
        selected = self.selected()
        self.cli()
        self.assertNotEqual(self.selected(), selected)
        self.cli("--next")
        self.assertEqual(self.selected(), selected)
        self.assertFalse((self.home / first["image"]).exists())
        self.assertFalse((self.home / first["lightImage"]).exists())
        pair_size = len({first["image"], first["lightImage"]})
        self.assertEqual(len(list((self.home / "backgrounds").iterdir())), 2 * pair_size)

    def test_persistence_and_invalid_options(self):
        self.assertIsNone(self.cli()["image"])
        first = self.cli("--gallery", self.pictures)
        selected = self.selected()
        changed = self.cli("--opacity", "0.37")
        self.assertEqual(self.selected(), selected)
        self.assertNotEqual(changed["image"], first["image"])
        blurred = self.cli("--blur", "7")
        self.assertEqual(self.selected(), selected)
        self.assertEqual(blurred["opacity"], 0.37)
        self.assertEqual(blurred["blur"], 7)
        for bad in (("--opacity", "nan"), ("--blur", "-1"), ("--gallery", self.root / "missing")):
            self.assertIn("warning", self.cli(*bad))
            self.assertEqual(self.cli("--current"), blurred)
        self.assertFalse(self.cli("--off")["enabled"])
        self.assertIsNone(self.cli()["image"])
        self.assertTrue(self.cli("--next")["enabled"])
        for original in self.pictures.iterdir():
            self.assertEqual(original.read_bytes(), PIXEL)

    @unittest.skipIf(Image is None, "requires a local Pillow to simulate a wheel without network")
    def test_private_pillow_is_visible_in_isolated_mode(self):
        # -S removes all site packages, so only the mod-local copy can succeed.
        mod = self.home / "mods/vc-source"
        mod.mkdir(parents=True)
        shutil.copyfile(SCRIPT, mod / "wallpaper.py")
        packages = Path(Image.__file__).parent.parent
        for name in ("PIL", "pillow.libs"):
            if (packages / name).is_dir():
                shutil.copytree(packages / name, mod / ".pillow" / name,
                                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        for args in (("--gallery", self.pictures), ("--blur", "5")):
            proc = subprocess.run([sys.executable, "-I", "-S", mod / "wallpaper.py", self.home, *args],
                                  env={**os.environ, "APPDATA": str(self.root)},
                                  check=True, capture_output=True)
            active = json.loads(proc.stdout)
            self.assertNotIn("warning", active)
            self.assertNotEqual(active["image"], active["lightImage"])
            self.assertEqual(active["terminalOpacity"], 0)
        self.assertFalse(list((mod / ".pillow").rglob("*.pyc")))

    def test_without_pillow(self):
        self.cli("--gallery", self.pictures, minimal=True)
        active = self.cli("--blur", "5", minimal=True)
        self.assertIn("warning", active)
        self.assertEqual(active["terminalOpacity"], 0.8)
        self.assertEqual(active["lightImage"], active["image"])
        self.assertEqual(len(list((self.home / "backgrounds").iterdir())), 2)
        self.assertEqual((self.home / active["image"]).read_bytes(), PIXEL)

    @unittest.skipIf(Image is None, "Pillow is optional")
    def test_precomposed_background(self):
        self.cli("--gallery", self.pictures)
        active = self.cli("--opacity", "0")
        self.assertEqual(active["terminalOpacity"], 0)
        self.assertNotEqual(active["image"], active["lightImage"])
        for key, expected in (("image", (18, 19, 20)), ("lightImage", (246, 247, 250))):
            with Image.open(self.home / active[key]) as frame:
                self.assertEqual(frame.format, "JPEG")
                self.assertTrue(all(abs(a - b) <= 2 for a, b in zip(frame.getpixel((0, 0)), expected)))

    def test_upgrade_preserves_selection_then_rotates(self):
        # A previous release stored just one render in the cache.
        old = "backgrounds/vc-bg-" + "0" * 32 + ".png"
        (self.home / "backgrounds").mkdir()
        (self.home / old).write_bytes(PIXEL)
        self.state.parent.mkdir()
        state = dict(image=old, gallery=str(self.pictures), selected="second.PNG",
                     opacity=0.17, blur=3, terminalOpacity=0, enabled=True)
        self.state.write_text(json.dumps(state), encoding="utf-8")
        snapshot = self.state.read_bytes()
        self.assertIsNone(self.cli("--current")["lightImage"])
        self.assertEqual(self.state.read_bytes(), snapshot)

        active = self.cli()
        self.assertEqual(self.selected(), state["selected"])
        self.assertEqual(active["opacity"], 0.17)
        self.assertEqual(active["blur"], 3)
        for k in ("image", "lightImage"):
            self.assertTrue((self.home / active[k]).is_file())
        self.assertTrue((self.home / old).exists())
        self.cli()
        self.assertNotEqual(self.selected(), state["selected"])
        self.assertFalse((self.home / old).exists())

    def test_shutdown_retires_both_frames_and_only_managed_files(self):
        self.cli("--gallery", self.pictures)
        self.cli("--next")
        cache = self.home / "backgrounds"
        sentinel = cache / "original.jpg"
        sentinel.write_bytes(PIXEL)
        unrelated = cache / ("vc-bg-" + "f" * 32 + ".jpg")
        unrelated.write_bytes(PIXEL)
        off = self.cli("--off")
        self.assertIsNone(off["image"])
        self.assertIsNone(off["lightImage"])
        self.assertEqual(off["terminalOpacity"], 1)
        self.assertEqual(set(cache.iterdir()), {sentinel, unrelated})
        self.assertEqual(off, self.cli())

    def test_old_light_frame_cannot_remove_a_current_frame(self):
        first = self.cli("--gallery", self.pictures)
        state = json.loads(self.state.read_text(encoding="utf-8"))
        state["previousLight"] = first["image"]
        state["locked"] = [first["lightImage"], None, "../first.png"]
        self.state.write_text(json.dumps(state), encoding="utf-8")
        self.cli("--next")
        for key in ("image", "lightImage"):
            self.assertTrue((self.home / first[key]).is_file())

    def test_corrupt_images_and_untrusted_cache_names(self):
        bad = self.root / "broken"
        bad.mkdir()
        (bad / "broken.png").write_bytes(b"broken")
        self.assertIn("warning", self.cli("--gallery", bad))
        self.cli("--gallery", self.pictures)
        state = json.loads(self.state.read_text(encoding="utf-8"))
        for name in ("image", "previous", "lightImage", "previousLight"):
            state[name] = "../" + self.pictures.name + "/first.png"
        self.state.write_text(json.dumps(state), encoding="utf-8")
        current = self.cli("--current")
        self.assertIsNone(current["image"])
        self.assertIsNone(current["lightImage"])
        self.assertIsNotNone(self.cli("--next")["image"])
        self.assertEqual((self.pictures / "first.png").read_bytes(), PIXEL)

    def test_fixed_image_pin_and_restart_idempotency(self):
        target = (self.pictures / "second.PNG").resolve()
        pinned = self.cli("--image", target)
        self.assertTrue(pinned["enabled"])
        self.assertEqual(pinned["fixed"], str(target))
        self.assertEqual(pinned["gallery"], str(self.pictures.resolve()))
        self.assertEqual(self.selected(), "second.PNG")
        self.assertTrue((self.home / pinned["image"]).is_file())
        self.assertTrue((self.home / pinned["lightImage"]).is_file())
        for _ in range(3):
            self.assertEqual(self.cli(), pinned)

    def test_fixed_image_style_rerender_and_missing_frame_recovery(self):
        target = (self.pictures / "second.PNG").resolve()
        pinned = self.cli("--image", target)
        changed = self.cli("--opacity", "0.35")
        self.assertEqual(changed["fixed"], str(target))
        self.assertEqual(self.selected(), "second.PNG")
        self.assertNotEqual(changed["image"], pinned["image"])
        self.assertEqual(changed["opacity"], 0.35)
        blurred = self.cli("--blur", "4")
        self.assertEqual(blurred["fixed"], str(target))
        self.assertEqual(self.selected(), "second.PNG")
        self.assertEqual(blurred["blur"], 4)
        self.assertNotEqual(blurred["image"], changed["image"])

        # Removing only one frame or both frames regenerates from fixed.
        (self.home / blurred["image"]).unlink()
        rebuilt_one = self.cli()
        self.assertEqual(rebuilt_one["fixed"], str(target))
        self.assertEqual(self.selected(), "second.PNG")
        self.assertNotEqual(rebuilt_one["image"], blurred["image"])
        for key in ("image", "lightImage"):
            (self.home / rebuilt_one[key]).unlink(missing_ok=True)
        restored = self.cli()
        self.assertEqual(restored["fixed"], str(target))
        self.assertEqual(self.selected(), "second.PNG")
        self.assertTrue((self.home / restored["image"]).is_file())
        self.assertTrue((self.home / restored["lightImage"]).is_file())

    def test_fixed_image_rejects_invalid_targets(self):
        target = (self.pictures / "second.PNG").resolve()
        pinned = self.cli("--image", target)
        corrupt = self.root / "corrupt.png"
        corrupt.write_bytes(b"not-an-image")
        cache_name = self.root / ("vc-bg-" + "a" * 32 + ".png")
        cache_name.write_bytes(PIXEL)
        bad_targets = [self.root / "missing.png", self.pictures, corrupt, cache_name, "relative.png"]
        link = self.root / "link.png"
        try:
            os.symlink(target, link)
            bad_targets.append(link)
        except OSError:
            pass  # Unprivileged Windows hosts may disallow creating symlinks.
        for bad in bad_targets:
            res = self.cli("--image", bad)
            self.assertIn("warning", res)
            self.assertEqual(res["fixed"], str(target))
            self.assertEqual(self.cli("--current"), pinned)

    def test_fixed_image_off_and_exit_on_next_or_gallery(self):
        target = (self.pictures / "second.PNG").resolve()
        self.cli("--image", target)
        off = self.cli("--off")
        self.assertFalse(off["enabled"])
        self.assertEqual(self.cli(), off)

        rolled = self.cli("--next")
        self.assertTrue(rolled["enabled"])
        self.assertEqual(rolled["fixed"], "")
        self.assertNotEqual(self.selected(), "second.PNG")

        self.cli("--image", target)
        gallery = self.cli("--gallery", self.pictures)
        self.assertEqual(gallery["fixed"], "")
        self.assertTrue(gallery["enabled"])

    def test_fixed_image_without_pillow_and_locked_cleanup(self):
        target = (self.pictures / "second.PNG").resolve()
        minimal = self.cli("--image", target, minimal=True)
        self.assertTrue(minimal["enabled"])
        self.assertEqual(minimal["fixed"], str(target))
        self.assertEqual(minimal["image"], minimal["lightImage"])
        self.assertEqual(self.cli(minimal=True), minimal)

        # Retry stale locked entries on bare fixed invocation without clobbering previous.
        stale_name = "backgrounds/vc-bg-" + "e" * 32 + ".png"
        stale_path = self.home / stale_name
        stale_path.write_bytes(PIXEL)
        state = json.loads(self.state.read_text(encoding="utf-8"))
        prev = state["previous"]
        state["locked"] = [stale_name]
        self.state.write_text(json.dumps(state), encoding="utf-8")
        after = self.cli(minimal=True)
        self.assertEqual(after["image"], minimal["image"])
        self.assertFalse(stale_path.exists())
        updated = json.loads(self.state.read_text(encoding="utf-8"))
        self.assertNotIn("locked", updated)
        self.assertEqual(updated["previous"], prev)


if __name__ == "__main__":
    unittest.main()
