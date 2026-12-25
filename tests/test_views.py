"""Render post-discovery Source Control states with the installed Herdr CLI."""

import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import install

HERDR = install._herdr()
GUARD = "if (checking()) return;"

# No folders, git commands, or user settings are needed for these views.
FIXTURE = r"""
if (!checking()) throw new Error("Fixtures may only run in herdr-app check");
if (fixtureHome().replace(/\\/g, "/") !== TEST_HOME) throw new Error("Wrong Herdr home");
this.repos = [{name:"App", root:"/demo/app"}, {name:"Library", root:"/demo/lib"}];
this.repo = this.repos[0];
this.data = {
  branch:"main", upstream:"origin/main", ahead:2, behind:1,
  branches:["main", "feature/shader"], remotes:["origin"],
  staged:[{path:"src/main.cpp", status:"M", add:2, del:1, binary:false}],
  changes:[
    {path:"src/main.cpp", status:"M", add:3, del:0, binary:false},
    {path:"src/shaders/光照.ush", status:"U", add:8, del:0, binary:false},
    {path:"assets/old.png", status:"D", add:0, del:0, binary:true},
  ],
  conflicts:[],
};
this.input.set_value("Update shader");
this.showHistory = true;
this.commits = [
  {hash:"a11", parents:["b22","c33"], refs:"HEAD -> main", subject:"Merge feature"},
  {hash:"b22", parents:["d44"], refs:"origin/main", subject:"Update tools"},
  {hash:"c33", parents:["d44"], refs:"feature/shader", subject:"Shader change"},
  {hash:"d44", parents:[], refs:"tag: v1", subject:"Initial commit"},
].map(c => ({...c, author:"Example", date:"2026-01-01"}));
this.limit = this.commits.length;
this.wall = {gallery:"/demo/wallpapers", enabled:true, blur:4, opacity:0.25};
"""

CASES = {
    "list": "this.tree = false;",
    "tree_and_conflicts": """
        this.tree = true;
        this.data.conflicts = [{path:"config.json", status:"C", add:0, del:0, binary:false}];
    """,
    "branches": 'this.panel = "branches";',
    "more": 'this.panel = "more";',
    "wallpaper": 'this.panel = "wallpaper";',
    "discard": 'this.confirm = {name:"discard", args:["src/main.cpp"]};',
    "switch": 'this.confirm = {name:"switch", args:["feature/shader"]};',
    "sync": 'this.confirm = {name:"sync", args:[]};',
    "selected_commit": "this.selected = this.commits[0].hash;",
    "clean_sync": "this.data.staged = []; this.data.changes = [];",
    "empty_history": "this.commits = [];",
    "collapsed": "this.collapsed = true;",
    "compact": "this.width = 110;",
}


@unittest.skipUnless(HERDR, "herdr-app not installed")
class ViewTests(unittest.TestCase):
    def test_source_control_states(self):
        with TemporaryDirectory() as tmp:
            home = Path(tmp).resolve() / "Herdr 测试"
            mod = home / "mods" / "vc-source"
            shutil.copytree(ROOT / "mods" / "vc-source", mod, ignore=shutil.ignore_patterns(
                "__pycache__", "*.pyc", "gpui-kit.d.ts", "jsconfig.json"))
            main = mod / "main.js"
            source = main.read_text(encoding="utf-8")
            self.assertIn(GUARD, source.split("this.background(cx);", 1)[0])
            prefix = 'import { appHome as fixtureHome } from "herdr";\n'
            prefix += f"const TEST_HOME = {json.dumps(home.as_posix())};\n"
            for name, state in CASES.items():
                with self.subTest(view=name):
                    # Replace only the init guard. Keep the real render method
                    # and the remaining checks preventing timers and commands.
                    fixture = FIXTURE + state + "\nreturn;"
                    main.write_text(prefix + source.replace(GUARD, fixture, 1), encoding="utf-8")
                    install._run(home, HERDR, "check", str(mod))


if __name__ == "__main__":
    unittest.main()
