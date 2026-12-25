"""The wallpaper CLI must operate on its own cache, never on original images."""

from base64 import b64decode
import json
import os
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
        self.assertEqual(len(list((self.home / "backgrounds").iterdir())), 2)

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

    def test_without_pillow(self):
        self.cli("--gallery", self.pictures, minimal=True)
        active = self.cli("--blur", "5", minimal=True)
        self.assertIn("warning", active)
        self.assertEqual(active["terminalOpacity"], 0.8)
        self.assertEqual((self.home / active["image"]).read_bytes(), PIXEL)

    @unittest.skipIf(Image is None, "Pillow is optional")
    def test_precomposed_background(self):
        self.cli("--gallery", self.pictures)
        active = self.cli("--opacity", "0")
        self.assertEqual(active["terminalOpacity"], 0)
        with Image.open(self.home / active["image"]) as frame:
            self.assertEqual(frame.format, "JPEG")
            self.assertTrue(all(abs(a - b) <= 2 for a, b in zip(frame.getpixel((0, 0)), (18, 19, 20))))

    def test_corrupt_images_and_untrusted_cache_names(self):
        bad = self.root / "broken"
        bad.mkdir()
        (bad / "broken.png").write_bytes(b"broken")
        self.assertIn("warning", self.cli("--gallery", bad))
        self.cli("--gallery", self.pictures)
        state = json.loads(self.state.read_text(encoding="utf-8"))
        for name in ("image", "previous"):
            state[name] = "../" + self.pictures.name + "/first.png"
        self.state.write_text(json.dumps(state), encoding="utf-8")
        self.assertIsNone(self.cli("--current")["image"])
        self.assertIsNotNone(self.cli("--next")["image"])
        self.assertEqual((self.pictures / "first.png").read_bytes(), PIXEL)


if __name__ == "__main__":
    unittest.main()
