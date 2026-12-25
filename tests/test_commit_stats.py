"""Single-commit hover data with no repository access outside the fixture."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "mods/vc-source/bridge.py"


class CommitStats(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.env = {
            **os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "Test Author", "GIT_AUTHOR_EMAIL": "test@example.invalid",
            "GIT_COMMITTER_NAME": "Test Author", "GIT_COMMITTER_EMAIL": "test@example.invalid",
            "GIT_AUTHOR_DATE": "@1650000000 +0000", "GIT_ALLOW_PROTOCOL": "file",
        }
        self.git("init", "-b", "main")
        (self.root / "one.txt").write_bytes(b"first\nsecond\n")
        (self.root / "blob").write_bytes(b"\x00binary")
        self.git("add", ".")
        self.git("commit", "-m", "Initial version")

    def git(self, *args):
        result = subprocess.run(["git", *args], cwd=self.root, env=self.env,
                                capture_output=True, check=True)
        return result.stdout.decode("utf-8").strip()

    def call(self, action, *args, fail=False):
        result = subprocess.run([sys.executable, "-I", SCRIPT, action, self.root, *args],
                                env=self.env, capture_output=True)
        self.assertEqual(result.returncode, int(fail), result.stdout + result.stderr)
        return json.loads(result.stdout)

    def assert_stats(self, files, added, deleted):
        stats = self.call("commitStats", self.git("rev-parse", "HEAD"))
        self.assertEqual(stats, {"files": files, "add": added, "del": deleted,
                                 "timestamp": 1650000000})

    def test_initial_binary_rename_and_empty(self):
        self.assert_stats(2, 2, 0)
        self.git("mv", "one.txt", "renamed 文档.txt")
        self.git("commit", "-m", "Rename only")
        self.assert_stats(1, 0, 0)
        self.git("commit", "--allow-empty", "-m", "Empty")
        self.assert_stats(0, 0, 0)

    def test_merge_uses_first_parent(self):
        self.git("switch", "-c", "topic")
        (self.root / "one.txt").write_bytes(b"first\nthird\nfourth\n")
        self.git("commit", "-am", "Change text")
        self.git("switch", "main")
        self.git("rm", "blob")
        self.git("commit", "-m", "Remove binary")
        self.git("merge", "--no-ff", "topic", "-m", "Merge topic")
        self.assert_stats(1, 2, 1)

    def test_reject_non_commit_and_revisions(self):
        for arg in ("HEAD", "--help", "a" * 39, "z" * 40, self.git("rev-parse", "HEAD:blob")):
            self.assertIn("error", self.call("commitStats", arg, fail=True))

    def test_summary_counts_staged_and_unstaged_sections(self):
        (self.root / "one.txt").write_bytes(b"new")
        self.git("add", ".")
        (self.root / "one.txt").write_bytes(b"unstaged")
        (self.root / "new").write_bytes(b"untracked")
        self.assertEqual(self.call("summary"), {"branch": "main", "count": 3})


if __name__ == "__main__":
    unittest.main()
