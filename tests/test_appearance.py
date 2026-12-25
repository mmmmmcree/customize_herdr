"""Check the real Herdr layout contract without changing the active profile."""
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import install

HOME = Path(os.getenv("HERDR_APP_HOME") or Path.home() / ".config/herdr-app")


def nodes(root):
    yield root
    for child in root.get("children", []):
        yield from nodes(child)


@unittest.skipUnless((HOME / "layouts/main.json").exists(), "Herdr not initialized")
class LayoutTests(unittest.TestCase):
    def test_dock_and_mod_references(self):
        with TemporaryDirectory() as directory:
            dest = Path(directory) / "bundle"
            files = install._package(HOME, dest, install._herdr())
            self.assertFalse(any(k.endswith(("gpui-kit.d.ts", "jsconfig.json", ".pyc")) for k in files))
            self.assertIn("mods/vc-source/icons/LICENSE.txt", files)
            for side in ("left", "right"):
                tree = json.loads(files[f"layouts/vc-{side}.json"])
                items = list(nodes(tree))
                ids = [n["id"] for n in items if "id" in n]
                self.assertEqual(len(ids), len(set(ids)))
                self.assertEqual(ids.index("sidebar") < ids.index("work"), side == "left")
                self.assertLess(ids.index("spaces"), ids.index("source-control"))
                self.assertLess(ids.index("source-control"), ids.index("agents"))
                scm = next(n for n in items if n.get("id") == "source-control")
                self.assertEqual(scm["content"]["mod"], "vc-source")
                self.assertLessEqual(scm.get("min", 0), 1)
                self.assertEqual(tree["theme"], "vc-dark")
                for n in items:
                    mod = n.get("content", {}).get("mod")
                    if mod and mod.startswith("vc-"):
                        self.assertIn(f"mods/{mod}/main.js", files)
                self.assertIn("main", ids)


if __name__ == "__main__":
    unittest.main()
