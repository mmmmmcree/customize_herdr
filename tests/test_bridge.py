"""Exercise the JSON bridge with disposable repositories and a local bare remote."""

from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "mods" / "vc-source" / "bridge.py"
spec = spec_from_file_location("vc_bridge", SCRIPT)
bridge = module_from_spec(spec)
spec.loader.exec_module(bridge)


def git(root, *args):
    return subprocess.run(["git", *args], cwd=root, capture_output=True, check=True,
                          encoding="utf-8").stdout.strip()


class SourceControl(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.repo = self.base / "my project"
        config = patch.dict(os.environ, {
            "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.invalid",
            "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.invalid",
            "GIT_ALLOW_PROTOCOL": "file",
        })
        config.start()
        self.addCleanup(config.stop)
        git(self.base, "init", "-b", "main", str(self.repo))

    def run_action(self, action, *args):
        return bridge.dispatch(action, self.repo, *args)

    def save(self, message="first"):
        self.run_action("stage")
        self.run_action("commit", message)

    def test_cli_workspace_priority_and_deduplication(self):
        other = self.base / "lib"
        git(self.base, "init", "-b", "main", str(other))
        sub = self.repo / "src"
        sub.mkdir()
        vscode = self.base / "example.code-workspace"
        vscode.write_text('{"folders":[{"path":"lib"}]}', encoding="utf-8")
        self.assertEqual(self.run_action("discover")["repos"][0]["name"], "lib")
        config = self.base / "example.version-control-workspace"
        config.write_text('''{
            "folders": [ // order and aliases matter
                {"name":"应用 // /* ok */", "path":"my project",},
                {"path":"lib"}, /* second */
                {"path":"my project/src"},
                {"path":"missing"},
            ],
            "tasks":{"tasks":[{"command":"ignored"}]},
        }''', encoding="utf-8-sig")
        p = subprocess.run([sys.executable, "-I", str(SCRIPT), "discover", str(sub)],
                           capture_output=True, encoding="utf-8", check=True)
        self.assertEqual(len(p.stdout.splitlines()), 1)
        result = json.loads(p.stdout)
        self.assertEqual(result["workspace"], str(config))
        self.assertEqual(result["repos"], [
            {"name": "应用 // /* ok */", "root": str(self.repo)},
            {"name": "lib", "root": str(other)},
        ])
        self.assertEqual(len(result["warnings"]), 1)
        (self.base / ".version-control-workspace").write_text("broken")
        result = self.run_action("discover")
        self.assertTrue(result["warnings"])
        self.assertEqual(result["repos"][0]["root"], str(self.repo))

    def test_initial_commit_and_partial_staging(self):
        self.assertFalse(bridge.dispatch("discover", self.base)["repos"])
        self.assertFalse(self.run_action("graph")["commits"])
        filename = "-hello [1] & 中文.txt"
        file = self.repo / filename
        file.write_bytes(b"1\n2")
        self.assertEqual(self.run_action("status")["changes"][0]["add"], 2)
        self.run_action("stage", filename)
        self.assertEqual(self.run_action("status")["staged"][0]["add"], 2)
        self.run_action("unstage", filename)
        self.assertEqual(self.run_action("status")["changes"][0]["status"], "U")
        self.save()
        file.write_bytes(b"1\n2\n3\n")
        self.run_action("stage", filename)
        file.write_bytes(b"1\n2\n3\n4\n5\n")
        result = self.run_action("status")
        self.assertEqual(result["staged"][0]["del"], 1)
        self.assertEqual(result["changes"][0]["add"], 2)
        for group, before, after in [
            ("staged", b"1\n2", b"1\n2\n3\n"),
            ("changes", b"1\n2\n3\n", b"1\n2\n3\n4\n5\n"),
        ]:
            folder = self.base / group
            folder.mkdir()
            pair = bridge.prepare_diff(self.repo, filename, group, folder)
            self.assertEqual(tuple(p.read_bytes() for p in pair), (before, after))
        self.run_action("commit", "-仅提交暂存内容\n\n第二行")
        self.assertEqual(git(self.repo, "show", "HEAD:" + filename), "1\n2\n3")
        self.assertTrue(self.run_action("status")["changes"])
        self.run_action("discard", filename)
        self.assertEqual(file.read_bytes(), b"1\n2\n3\n")
        self.assertEqual(self.run_action("graph", "1")["commits"][0]["subject"], "-仅提交暂存内容")

    def test_binary_rename_delete_and_literal_paths(self):
        for name in ("foo[1]", "foo1"):
            (self.repo / name).write_bytes(b"raw\0data")
        self.run_action("stage", "foo[1]")
        result = self.run_action("status")
        self.assertTrue(result["staged"][0]["binary"])
        self.assertEqual(result["changes"][0]["path"], "foo1")
        self.run_action("unstage")
        self.save()
        git(self.repo, "mv", "foo1", "renamed")
        self.assertEqual(self.run_action("status")["staged"][0]["originalPath"], "foo1")
        self.run_action("unstage", "renamed")
        self.assertFalse(self.run_action("status")["staged"])
        self.run_action("discard", "foo1")
        self.assertEqual((self.repo / "foo1").read_bytes(), b"raw\0data")
        with self.assertRaises(ValueError):
            self.run_action("discard", "renamed")
        self.assertTrue((self.repo / "renamed").exists())

    def test_graph_and_local_remote(self):
        file = self.repo / "a"
        file.write_text("base")
        self.save()
        git(self.repo, "branch", "feature")
        self.run_action("switch", "feature")
        (self.repo / "new file").write_text("new")
        self.save("topic")
        self.run_action("switch", "main")
        git(self.repo, "merge", "--no-ff", "-m", "merge", "feature")
        commits = self.run_action("graph")["commits"]
        self.assertEqual(len(commits[0]["parents"]), 2)
        self.assertIn(commits[1]["hash"], commits[0]["parents"])
        self.assertIn("HEAD -> main", commits[0]["refs"])
        bare = self.base / "remote.git"
        git(self.base, "init", "--bare", "-b", "main", str(bare))
        git(self.repo, "remote", "add", "origin", str(bare))
        git(self.repo, "push", "-u", "origin", "main")
        other = self.base / "other"
        git(self.base, "clone", str(bare), str(other))
        (other / "a").write_text("from remote")
        git(other, "commit", "-am", "upstream")
        git(other, "push")
        self.run_action("fetch")
        result = self.run_action("status")
        self.assertEqual(result["behind"], 1)
        self.assertEqual(result["upstream"], "origin/main")
        self.assertIn("origin", result["remotes"])
        self.run_action("pull")
        self.assertEqual(file.read_text(), "from remote")
        for command in ("push", "sync"):
            file.write_text(command)
            self.save(command)
            self.assertEqual(self.run_action("status")["ahead"], 1)
            self.run_action(command)
            self.assertEqual(git(bare, "show", "HEAD:a"), command)

    def test_conflicts_are_not_auto_staged(self):
        file = self.repo / "a"
        file.write_text("base\n")
        self.save()
        git(self.repo, "checkout", "-b", "other")
        file.write_text("other\n")
        self.save("other")
        self.run_action("switch", "main")
        file.write_text("main\n")
        self.save("main")
        with self.assertRaises(subprocess.CalledProcessError):
            git(self.repo, "merge", "other")
        self.assertEqual(self.run_action("status")["conflicts"][0]["path"], "a")
        with self.assertRaises(ValueError):
            self.run_action("stage")
        with patch.object(bridge, "open_code") as opened:
            self.run_action("diff", "a", "conflicts")
            opened.assert_called_once_with(file)

    def test_refuse_unsafe_commands(self):
        folder = self.repo / "nested"
        folder.mkdir()
        with self.assertRaises(ValueError):
            bridge.dispatch("stage", folder)
        for command in (("stage", "../outside"), ("code", str(self.repo)),
                        ("discard",), ("discard", ""), ("switch", "--detach"),
                        ("commit", " "), ("push", "--force"), ("unknown",)):
            with self.subTest(command=command), self.assertRaises(ValueError):
                self.run_action(*command)
        p = subprocess.run([sys.executable, "-I", str(SCRIPT), "discard", str(self.repo), ".git/config"],
                           capture_output=True, encoding="utf-8")
        self.assertEqual(p.returncode, 1)
        self.assertIn("error", json.loads(p.stdout))
        self.assertFalse(p.stderr)


if __name__ == "__main__":
    unittest.main()
