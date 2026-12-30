"""Black-box checks for the CLI and the isolated command saved by hc."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "dflink_machine.py"


class DflinkCliTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="herdr cli ")
        self.addCleanup(folder.cleanup)
        self.cwd = Path(folder.name)

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, "-I", "-B", str(SCRIPT), *args],
            cwd=self.cwd, stdin=subprocess.DEVNULL, capture_output=True, timeout=15,
        )

    def test_isolated_help_outside_checkout(self):
        for command, options in [
            ("status", []),
            ("doctor", ["--port", "--bind-address"]),
            ("add", ["--name", "--user", "--port", "--bind-address", "--identity", "--host-fingerprint", "--install"]),
        ]:
            with self.subTest(command=command):
                result = self.cli(command, "--help")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(command.encode(), result.stdout)
                for option in options:
                    self.assertIn(option.encode(), result.stdout)

    def test_saved_ssh_via_refuses_disconnected_peer(self):
        # With Python as the fake dflink, "dflink status --json" runs this
        # extensionless file on Windows and Unix, without shell wrappers.
        (self.cwd / "status").write_text(
            'import sys\n'
            'assert sys.argv[1:] == ["--json"]\n'
            'print(\'{"peers":[{"node_id":"0123456789abcdef","enabled":true,'
            '"state":"disconnected","last_ip":"192.0.2.10"}]}\')\n',
            encoding="ascii",
        )
        result = self.cli(
            "_via", sys.executable, str(self.cwd / "missing ssh"), "0123456789abcdef",
            "Test User", "2222", str(self.cwd / "missing key"), "--", '-c "one argument"',
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(b"offline", result.stderr.lower())
        self.assertEqual(result.stdout, b"")


if __name__ == "__main__":
    unittest.main()
