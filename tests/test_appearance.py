"""Check the real Herdr layout contract without changing the active profile."""
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import install, sections

HOME = Path(os.getenv("HERDR_APP_HOME") or Path.home() / ".config/herdr-app")


def nodes(root):
    yield root
    for child in root.get("children", []):
        yield from nodes(child)


class ThemeTests(unittest.TestCase):
    def test_light_upgrade_reuses_paired_wallpaper(self):
        with TemporaryDirectory() as directory:
            home = Path(directory).resolve()
            dest = home / "bundle"
            (dest / "layouts").mkdir(parents=True)
            (home / "layouts").mkdir()
            (home / install.STATE).mkdir()
            (home / install.MANIFEST).write_text("{}")
            (home / "layouts/vc-left.json").write_text('{"theme":"vc-light"}')
            dark = "backgrounds/vc-bg-" + "a" * 32 + ".jpg"
            light = dark.replace("a" * 32, "b" * 32)
            (home / "backgrounds").mkdir()
            (home / light).touch()
            (home / dark).touch()
            wall = {"enabled": True, "image": dark, "lightImage": light, "terminalOpacity": 0}
            (home / install.STATE / "wallpaper.json").write_text(json.dumps(wall))
            for side in ("left", "right"):
                (dest / f"layouts/vc-{side}.json").write_text(
                    '{"id":"main","content":{"pane":{}},"theme":"vc-dark"}')
            sections.controls(dest, home)
            for side in ("left", "right"):
                tree = json.loads((dest / f"layouts/vc-{side}.json").read_bytes())
                self.assertEqual(tree["theme"], "vc-light")
                self.assertEqual(tree["background"]["image"], light)
                self.assertEqual(tree["content"]["pane"]["background"], "#f6f7fa00")
                self.assertEqual(tree["terminal_opacity"], 0)


@unittest.skipUnless((HOME / "layouts/main.json").exists(), "Herdr not initialized")
class LayoutTests(unittest.TestCase):
    def test_dock_and_mod_references(self):
        with TemporaryDirectory() as directory:
            dest = Path(directory) / "bundle"
            files = install._package(HOME, dest, install._herdr())
            self.assertFalse(any(k.endswith(("gpui-kit.d.ts", "jsconfig.json", ".pyc")) for k in files))
            self.assertIn("mods/vc-source/icons/LICENSE.txt", files)
            dark = json.loads(files["themes/vc-dark.json"])
            light = json.loads(files["themes/vc-light.json"])
            self.assertEqual(light["background"], "#f6f7fa")
            self.assertEqual(dark["background"], "#121314")
            self.assertEqual(dark["colors"].keys(), light["colors"].keys())
            for item in ("sun", "moon"):
                self.assertIn(f"mods/vc-source/{item}.svg", files)
            actions = json.loads(files["mods/vc-tabs/mod.json"])["palette"]
            self.assertTrue({
                "vc-tabs.toggle-theme",
                "vc-tabs.split-pick-right",
                "vc-tabs.split-pick-down",
                "vc-tabs.split-close-all",
                "vc-tabs.codex-resume",
                "vc-tabs.codex-new",
            } <= {item["command"] for item in actions})
            for split_file in (
                "mods/vc-split/main.js",
                "mods/vc-split/mod.json",
                "mods/vc-split/split-model.js",
                "mods/vc-split/split-sync.js",
                "mods/vc-split/split-drag.js",
            ):
                self.assertIn(split_file, files)
            self.assertIn(b"SplitDragController", files["mods/vc-side/agents.js"])
            self.assertIn(b"agentItems", files["mods/vc-side/menus.js"])
            for mod in ("vc-tabs", "vc-side"):
                self.assertIn(b".child(modeButton(t))", files[f"mods/{mod}/main.js"])
            for side in ("left", "right"):
                tree = json.loads(files[f"layouts/vc-{side}.json"])
                items = list(nodes(tree))
                ids = [n["id"] for n in items if "id" in n]
                self.assertEqual(len(ids), len(set(ids)))
                self.assertEqual(ids.index("sidebar") < ids.index("work"), side == "left")
                lists = next(n for n in items if n.get("id") == "sidebar-lists")
                self.assertEqual([n["id"] for n in lists["children"]],
                                 ["spaces", "agents", "source-control"])
                scm = next(n for n in items if n.get("id") == "source-control")
                self.assertEqual(scm["content"]["mod"], "vc-source")
                self.assertLessEqual(scm.get("min", 0), 1)
                self.assertIn(tree["theme"], ("vc-dark", "vc-light"))
                for n in items:
                    mod = n.get("content", {}).get("mod")
                    if mod and mod.startswith("vc-"):
                        self.assertIn(f"mods/{mod}/main.js", files)
                self.assertIn("main", ids)


if __name__ == "__main__":
    unittest.main()
