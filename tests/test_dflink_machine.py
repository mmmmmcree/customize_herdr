"""Exercise the dflink/SSH transport without reading keys or starting any programs."""

from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import dflink_machine as machine


NODE = "0123456789abcdef"
OTHER = "fedcba9876543210"
USER = "Test User"
KEY = str(Path("test keys/identity file").absolute())
LINE = '-c "printf \'%s\' \\"$HOME\\"" && echo %PATH% | more'


def program(name):
    return f"Program Files/{name}.exe"


def peer(**changes):
    return dict({"name": "PC1", "node_id": NODE, "enabled": True, "state": "connected",
                 "connected_addr": "192.0.2.10:24801", "last_ip": "192.0.2.9"}, **changes)


def snapshot(*peers):
    return subprocess.CompletedProcess([], 0, json.dumps({"peers": peers}).encode())


class PeerTests(unittest.TestCase):
    def test_name_for_setup_id_for_reconnect(self):
        peers = [peer(), peer(node_id=OTHER)]
        self.assertEqual(machine.select_peer(peers[:1], "pc1"), (NODE, "192.0.2.10"))
        self.assertEqual(machine.select_peer(peers, NODE, by_id=True), (NODE, "192.0.2.10"))
        for rows, selector, by_id in [
            (peers, "pc1", False), ([peer(), peer()], NODE, True),
            ([peer(node_id=OTHER, name=NODE)], NODE, True),
            ([peer(node_id="malformed")], "pc1", False),
        ]:
            with self.subTest(selector=selector, rows=rows), self.assertRaises(ValueError):
                machine.select_peer(rows, selector, by_id=by_id)

    def test_connected_hostname_and_bracketed_ipv6(self):
        for address, expected in [("pc1.local:24801", "192.0.2.9"),
                                  ("[2001:db8::123]:24801", "2001:db8::123")]:
            with self.subTest(address=address):
                self.assertEqual(machine.select_peer([peer(connected_addr=address)], NODE),
                                 (NODE, expected))

    def test_reject_invalid_destinations(self):
        for address in ("127.0.0.1:22", "0.0.0.0:22", "224.0.0.1:22", "[::1]:22",
                        "[fe80::1%5]:22", "unknown:22"):
            with self.subTest(address=address), self.assertRaises(ValueError):
                machine.select_peer([peer(connected_addr=address, last_ip="invalid")], NODE)


class GreetingTests(unittest.TestCase):
    def test_ssh_greeting_can_be_split_and_preceded_by_a_notice(self):
        stream = Mock()
        stream.recv.side_effect = [b"Welcome\r\nSS", b"H-2.0-OpenSSH_for_Windows\r\n"]
        machine.read_greeting(stream)
        self.assertEqual(stream.recv.call_count, 2)
        stream.sendall.assert_not_called()

    def test_gateway_response_is_not_mistaken_for_an_authentication_error(self):
        stream = Mock()
        stream.recv.side_effect = [b"HTTP/1.1 50", b"2 Bad Gateway\r\n"]
        with self.assertRaisesRegex(ValueError, "HTTP 502 before SSH"):
            machine.read_greeting(stream)
        stream.sendall.assert_not_called()

    def test_eof_and_timeout(self):
        stream = Mock()
        stream.recv.return_value = b""
        with self.assertRaisesRegex(ValueError, "No SSH greeting"):
            machine.read_greeting(stream)
        with self.assertRaises(TimeoutError):
            machine.read_greeting(stream, timeout=0)


class TransportTests(unittest.TestCase):
    def setUp(self):
        def use(context):
            value = context.__enter__()
            self.addCleanup(context.__exit__, None, None, None)
            return value

        self.out = use(redirect_stdout(io.StringIO()))
        self.run = use(patch.object(machine.subprocess, "run"))
        self.call = use(patch.object(machine.subprocess, "call", return_value=0))
        use(patch.object(machine, "program", side_effect=program))
        use(patch.object(Path, "is_file", return_value=True))
        self.via = ["_via", program("dflink"), program("ssh"), NODE, USER, "2222", KEY, "--", LINE]
        self.add = ["add", "PC1", "--user", USER, "--identity", KEY, "--port", "2222"]

    def test_prepare_uses_the_controller_identity_instead_of_a_vpn_ip(self):
        self.run.return_value = subprocess.CompletedProcess([], 0, json.dumps({
            "node_id": OTHER, "peers": [peer()]
        }).encode())
        with patch.object(machine, "prepare") as prepare:
            self.assertEqual(machine.main(["prepare", "PC1"]), 0)
            prepare.assert_called_once_with(NODE, OTHER)

    def test_doctor_only_checks_the_current_address(self):
        self.run.return_value = snapshot(peer())
        with patch.object(machine, "doctor") as check:
            self.assertEqual(machine.main(["doctor", "PC1"]), 0)
            check.assert_called_once_with("192.0.2.10", 22)
        self.call.assert_not_called()

    def test_each_connection_resolves_the_same_node_again_without_touching_streams(self):
        self.run.side_effect = [snapshot(peer()), snapshot(peer(connected_addr="192.0.2.88:24801"))]
        self.call.side_effect = [0, 23]
        for code, ip in [(0, "192.0.2.10"), (23, "192.0.2.88")]:
            self.assertEqual(machine.main(self.via), code)
            self.run.assert_called_with([program("dflink"), "status", "--json"], check=True,
                                        timeout=5, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
            args, kwargs = self.call.call_args
            self.assertEqual(kwargs, {})  # Inherit hc stdin/stdout, no shell or PTY.
            self.assertEqual(len(args), 1)
            cmd = args[0]
            self.assertIsInstance(cmd, list)
            self.assertEqual(cmd[:8], [program("ssh"), "-T", "-p", "2222", "-l", USER, "-i", KEY])
            self.assertEqual(cmd[-2:], [ip, LINE])
            for option in ("HostKeyAlias=herdr-dflink-" + NODE, "StrictHostKeyChecking=yes",
                           "BatchMode=yes", "IdentitiesOnly=yes", "ForwardAgent=no"):
                self.assertIn(option, cmd)
        self.assertEqual(self.run.call_count, 2)
        self.assertEqual(self.out.getvalue(), "")

    def test_never_ssh_to_a_replacement_or_stale_ip(self):
        for row in (peer(state="disconnected", connected_addr=""), peer(state="connecting"),
                    peer(enabled=False), peer(node_id=OTHER), peer(node_id=OTHER, name=NODE)):
            self.run.return_value = snapshot(row)
            with self.subTest(row=row), self.assertRaises(ValueError):
                machine.main(self.via)
        self.call.assert_not_called()
        self.assertEqual(self.out.getvalue(), "")

    def test_add_pins_identity_not_address_and_requires_both_preflights(self):
        self.run.side_effect = [snapshot(peer()), None, None]
        self.assertEqual(machine.main(self.add), 0)
        status, interactive, batch = self.run.call_args_list
        self.assertEqual(status.args[0][0], program("dflink"))
        self.assertIn("StrictHostKeyChecking=ask", interactive.args[0])
        self.assertIn("StrictHostKeyChecking=yes", batch.args[0])
        self.assertIn("BatchMode=yes", batch.args[0])
        self.assertEqual(batch.kwargs["stdin"], subprocess.DEVNULL)
        for step in (interactive, batch):
            self.assertIn("HostKeyAlias=herdr-dflink-" + NODE, step.args[0])
            self.assertTrue(step.kwargs["check"])
        argv = [sys.executable, "-I", str(machine.HERE), *self.via[:-1]]
        transport = subprocess.list2cmdline(argv) if os.name == "nt" else shlex.join(argv)
        self.assertNotIn("192.0.2.", transport)
        self.call.assert_called_once_with([program("hc"), "machine", "add", "--name", "slave",
                                           "--via", transport])

    def test_failure_never_registers_machine(self):
        failed = subprocess.CalledProcessError(1, "mock")
        for steps in ([failed], [snapshot(peer()), failed], [snapshot(peer()), None, failed]):
            self.run.side_effect = steps
            with self.subTest(failure_at=len(steps)), self.assertRaises(subprocess.CalledProcessError):
                machine.main(self.add)
            self.call.assert_not_called()


if __name__ == "__main__":
    unittest.main()
