"""Check both SCM palettes without changing the running app's theme."""

from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import install

HERDR = install._herdr()
PROBE = r"""
import { View, div } from "gpui-kit";
import { isLight, palette } from "./ui.js";

function luminance(color) {
  const [r, g, b] = color.slice(1).match(/../g).map(pair => {
    const channel = parseInt(pair, 16) / 255;
    return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function readable(foregrounds, backgrounds, minimum = 4.5) {
  for (const fg of foregrounds) for (const bg of backgrounds) {
    const a = luminance(fg), b = luminance(bg);
    const ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
    if (ratio < minimum) throw new Error(fg + " on " + bg + ": " + ratio);
  }
}

export default class PaletteProbe extends View {
  render() {
    const dark = palette({background:"#121314"});
    if (isLight({background:"#121314"}) || dark.lanes[0] !== "#9566FF") {
      throw new Error("Dark palette changed");
    }
    if (!isLight({background:"#FAF9FF80"})) throw new Error("Light RGBA misclassified");
    const p = palette({background:"#FFFFFF"});
    const surfaces = ["#F5F5F5", "#EBEFF6", "#DEE6F4"];
    readable([...Object.values(p.git), p.detail, p.hoverInk], surfaces);
    readable(p.lanes, surfaces, 3);
    readable([p.badgeInk, p.counterInk], p.lanes);
    readable([p.cardInk, p.muted, p.plus, p.minus, p.link, p.linkHover], p.card);
    readable([p.avatarInk], [p.avatar]);
    readable([p.buttonInk], p.active);
    readable([p.detail], p.inactive);
    return div().child("OK");
  }
}
"""


@unittest.skipUnless(HERDR, "herdr-app not installed")
class PaletteTests(unittest.TestCase):
    def test_light_contrast(self):
        with TemporaryDirectory() as tmp:
            home = Path(tmp)
            mod = home / "mods" / "palette-probe"
            mod.mkdir(parents=True)
            for filename in ("ui.js", "look.js"):
                shutil.copyfile(ROOT / "mods/vc-source" / filename, mod / filename)
            (mod / "mod.json").write_text('{"place":"none"}', encoding="utf-8")
            (mod / "main.js").write_text(PROBE, encoding="utf-8")
            install._run(home, HERDR, "check", str(mod))


if __name__ == "__main__":
    unittest.main()
