"""Exercise the dflink/SSH transport without reading keys or starting any programs."""

from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import dflink_machine as machine
from scripts.herdr_remote import discovery, herdr, ssh


NODE = "0123456789abcdef"
OTHER = "fedcba9876543210"
USER = "Test User"
KEY = str(Path("test keys/identity file").absolute())
LINE = '-c "printf \'%s\' \\"$HOME\\"" && echo %PATH% | more'
FP = "SHA256:" + "A" * 43
OTHER_FP = "SHA256:" + "B" * 43
PUB_LINE = "ssh-ed25519 " + "A" * 68
HOST_LINE = f"herdr-dflink-{NODE} ssh-ed25519 " + "C" * 68


def program(name):
    return f"Program Files/{name}.exe"


def peer(**changes):
    return dict({"name": "PC1", "node_id": NODE, "os": "linux", "enabled": True,
                 "state": "connected", "connected_addr": "192.0.2.10:24801",
                 "last_ip": "192.0.2.9"}, **changes)


def snapshot(*peers):
    return subprocess.CompletedProcess([], 0, json.dumps({"peers": peers}).encode())


class PeerTests(unittest.TestCase):
    def test_name_for_setup_id_for_reconnect(self):
        peers = [peer(), peer(node_id=OTHER)]
        self.assertEqual(discovery.select_peer(peers[:1], "pc1"), (NODE, "192.0.2.10"))
        self.assertEqual(discovery.select_peer(peers, NODE, by_id=True), (NODE, "192.0.2.10"))
        for rows, selector, by_id in [
            (peers, "pc1", False), ([peer(), peer()], NODE, True),
            ([peer(node_id=OTHER, name=NODE)], NODE, True),
            ([peer(node_id="malformed")], "pc1", False),
        ]:
            with self.subTest(selector=selector, rows=rows), self.assertRaises(ValueError):
                discovery.select_peer(rows, selector, by_id=by_id)

    def test_connected_hostname_and_bracketed_ipv6(self):
        for address, expected in [("pc1.local:24801", "192.0.2.9"),
                                  ("[2001:db8::123]:24801", "2001:db8::123")]:
            with self.subTest(address=address):
                self.assertEqual(discovery.select_peer([peer(connected_addr=address)], NODE),
                                 (NODE, expected))

    def test_reject_invalid_destinations(self):
        for address in ("127.0.0.1:22", "0.0.0.0:22", "224.0.0.1:22", "[::1]:22",
                        "[fe80::1%5]:22", "unknown:22"):
            with self.subTest(address=address), self.assertRaises(ValueError):
                discovery.select_peer([peer(connected_addr=address, last_ip="invalid")], NODE)


class GreetingTests(unittest.TestCase):
    def test_ssh_greeting_can_be_split_and_preceded_by_a_notice(self):
        stream = Mock()
        stream.recv.side_effect = [b"Welcome\r\nSS", b"H-2.0-OpenSSH_for_Windows\r\n"]
        ssh.read_greeting(stream)
        self.assertEqual(stream.recv.call_count, 2)
        stream.sendall.assert_not_called()

    def test_gateway_response_is_not_mistaken_for_an_authentication_error(self):
        stream = Mock()
        stream.recv.side_effect = [b"HTTP/1.1 50", b"2 Bad Gateway\r\n"]
        with self.assertRaisesRegex(ValueError, "HTTP 502 before SSH"):
            ssh.read_greeting(stream)
        stream.sendall.assert_not_called()

    def test_eof_and_timeout(self):
        stream = Mock()
        stream.recv.return_value = b""
        with self.assertRaisesRegex(ValueError, "No SSH greeting"):
            ssh.read_greeting(stream)
        with self.assertRaises(TimeoutError):
            ssh.read_greeting(stream, timeout=0)


class HostKeyTests(unittest.TestCase):
    def test_normalize_fingerprint(self):
        self.assertEqual(ssh.normalize_fingerprint(f"  {FP}\n"), FP)
        self.assertEqual(ssh.normalize_fingerprint(FP + "="), FP + "=")
        for bad in ("", "MD5:aa:bb", "SHA256:short", "SHA256:" + "A" * 43 + " extra"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                ssh.normalize_fingerprint(bad)

    def test_probe_host_key_uses_ssh_not_keyscan(self):
        alias = ssh.host_key_alias(NODE)

        def fake_run(cmd, **kwargs):
            self.assertEqual(cmd[0], program("ssh"))
            for opt in (
                "HostKeyAlgorithms=ssh-ed25519",
                "HostKeyAlias=" + alias,
                "GlobalKnownHostsFile=none",
                "StrictHostKeyChecking=accept-new",
                "PreferredAuthentications=none",
                "BatchMode=yes",
            ):
                self.assertIn(opt, cmd)
            self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)
            kh_opt = next(c for c in cmd if c.startswith("UserKnownHostsFile="))
            Path(kh_opt.split("=", 1)[1]).write_bytes((HOST_LINE + "\n").encode("utf-8"))
            return subprocess.CompletedProcess(cmd, 255, b"", b"Permission denied")

        with patch.object(ssh.subprocess, "run", side_effect=fake_run), \
             patch.object(ssh, "fingerprint_of_file", return_value=FP):
            line, fp = ssh.probe_host_key(program("ssh"), program("ssh-keygen"),
                                          alias, "192.0.2.10", 22)
        self.assertEqual(line, HOST_LINE)
        self.assertEqual(fp, FP)

    def test_probe_host_key_passes_bind_address(self):
        alias = ssh.host_key_alias(NODE)
        seen = []

        def fake_run(cmd, **kwargs):
            seen.append(cmd)
            kh_opt = next(c for c in cmd if c.startswith("UserKnownHostsFile="))
            Path(kh_opt.split("=", 1)[1]).write_bytes((HOST_LINE + "\n").encode("utf-8"))
            return subprocess.CompletedProcess(cmd, 255, b"", b"Permission denied")

        with patch.object(ssh.subprocess, "run", side_effect=fake_run), \
             patch.object(ssh, "fingerprint_of_file", return_value=FP):
            ssh.probe_host_key(program("ssh"), program("ssh-keygen"),
                               alias, "192.0.2.10", 36000, bind_address="192.0.2.5")
        self.assertIn("BindAddress=192.0.2.5", seen[0])
        self.assertEqual(seen[0][-1], "192.0.2.10")

    def test_bind_address_validation_and_auto_resolution(self):
        self.assertIsNone(ssh.check_bind_address(None))
        self.assertIsNone(ssh.check_bind_address("  "))
        self.assertEqual(ssh.check_bind_address(" AUTO "), "auto")
        self.assertEqual(ssh.check_bind_address("30.19.39.37"), "30.19.39.37")
        self.assertEqual(ssh.check_bind_address("2001:db8::1"), "2001:db8::1")
        for bad in ("-oProxyCommand=calc", "0.0.0.0", "224.0.0.1", "fe80::1%5", "not-an-ip"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                ssh.check_bind_address(bad)

        self.assertEqual(
            ssh.resolve_bind_address(
                "auto", "30.19.40.84",
                local_addresses=["192.168.160.1", "192.168.255.10", "30.19.39.37"],
            ),
            "30.19.39.37",
        )
        self.assertIsNone(
            ssh.resolve_bind_address("auto", "30.19.40.84", local_addresses=["192.168.255.10"])
        )
        self.assertIsNone(
            ssh.resolve_bind_address("auto", "30.19.40.84", local_addresses=["30.19.39.37", "30.19.39.38"])
        )
        self.assertIsNone(
            ssh.resolve_bind_address("auto", "2001:db8::10", local_addresses=["30.19.39.37"])
        )
        self.assertEqual(ssh.resolve_bind_address("30.19.39.37", "30.19.40.84"), "30.19.39.37")
        with self.assertRaises(ValueError):
            ssh.resolve_bind_address("2001:db8::1", "30.19.40.84")

    def test_ensure_host_key_pins_on_matching_fingerprint_and_rejects_mismatch(self):
        with tempfile.TemporaryDirectory() as td:
            kh = Path(td) / "known_hosts"
            with patch.object(ssh, "probe_host_key", return_value=(HOST_LINE, FP)):
                with self.assertRaisesRegex(ValueError, "fingerprint mismatch"):
                    ssh.ensure_host_key(program("ssh"), program("ssh-keygen"),
                                            NODE, "192.0.2.10", 22,
                                            expected_fingerprint=OTHER_FP, known_hosts=kh)
                self.assertFalse(kh.exists())

                got = ssh.ensure_host_key(program("ssh"), program("ssh-keygen"),
                                              NODE, "192.0.2.10", 22,
                                              expected_fingerprint=FP, known_hosts=kh)
            self.assertEqual(got, FP)
            self.assertEqual(kh.read_bytes(), (HOST_LINE + "\n").encode("utf-8"))

    def test_ensure_host_key_interactive_and_non_interactive_guards(self):
        with tempfile.TemporaryDirectory() as td:
            kh = Path(td) / "known_hosts"
            with patch.object(ssh, "probe_host_key", return_value=(HOST_LINE, FP)):
                with self.assertRaisesRegex(ValueError, "--host-fingerprint " + FP):
                    ssh.ensure_host_key(program("ssh"), program("ssh-keygen"),
                                            NODE, "192.0.2.10", 22,
                                            known_hosts=kh, is_tty=False)
                for ans in ("", "y", "no", "YES"):
                    with self.subTest(ans=ans), self.assertRaisesRegex(ValueError, "declined"):
                        ssh.ensure_host_key(program("ssh"), program("ssh-keygen"),
                                                NODE, "192.0.2.10", 22,
                                                known_hosts=kh, is_tty=True,
                                                prompt=lambda _: ans)
                self.assertFalse(kh.exists())

                got = ssh.ensure_host_key(program("ssh"), program("ssh-keygen"),
                                              NODE, "192.0.2.10", 22,
                                              known_hosts=kh, is_tty=True,
                                              prompt=lambda _: "yes")
            self.assertEqual(got, FP)
            self.assertTrue(kh.is_file())

    def test_ensure_host_key_never_overwrites_existing_pin(self):
        with tempfile.TemporaryDirectory() as td:
            kh = Path(td) / "known_hosts"
            kh.write_bytes((HOST_LINE + "\n").encode("utf-8"))
            with patch.object(ssh, "existing_host_key", return_value=HOST_LINE), \
                 patch.object(ssh, "fingerprint_of_line", return_value=FP), \
                 patch.object(ssh, "probe_host_key") as probe:
                self.assertEqual(
                    ssh.ensure_host_key(program("ssh"), program("ssh-keygen"),
                                            NODE, "192.0.2.10", 22,
                                            expected_fingerprint=FP, known_hosts=kh),
                    FP,
                )
                with self.assertRaisesRegex(ValueError, "NOT overwritten"):
                    ssh.ensure_host_key(program("ssh"), program("ssh-keygen"),
                                            NODE, "192.0.2.10", 22,
                                            expected_fingerprint=OTHER_FP, known_hosts=kh)
            probe.assert_not_called()
            self.assertEqual(kh.read_bytes(), (HOST_LINE + "\n").encode("utf-8"))


class PrepareTests(unittest.TestCase):
    def test_prepare_selects_platform_bundle_and_keeps_lf(self):
        cases = [
            ("windows", {"pc0.pub", "setup-pc1.ps1"}),
            ("linux", {"pc0.pub", "setup-unix.sh"}),
            ("darwin", {"pc0.pub", "setup-unix.sh"}),
            ("", {"pc0.pub", "setup-pc1.ps1", "setup-unix.sh"}),
        ]
        for target_os, expected in cases:
            with self.subTest(target_os=target_os), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                fake_here = root / "scripts" / "dflink_machine.py"
                fake_here.parent.mkdir(parents=True)
                fake_here.write_text("", encoding="utf-8")
                (fake_here.parent / "setup-pc1.ps1").write_text("# win\n", encoding="utf-8")
                (fake_here.parent / "setup-unix.sh").write_bytes(b"#!/usr/bin/env bash\r\necho hi\r\n")
                fake_home = root / "home"
                key = fake_home / ".ssh" / ("herdr-dflink-" + NODE)
                key.parent.mkdir(parents=True)
                key.write_text("PRIVATE\n", encoding="ascii")
                key.with_suffix(".pub").write_text(PUB_LINE + " comment\n", encoding="ascii")
                out = io.StringIO()
                with patch.object(machine, "HERE", fake_here), \
                     patch.object(ssh, "default_key", return_value=key), \
                     patch.object(machine, "program", side_effect=program), \
                     patch.object(machine.subprocess, "run"), \
                     redirect_stdout(out):
                    machine.prepare(NODE, OTHER, target_os=target_os, peer_name="box")
                bundle = root / "local" / ("herdr-ssh-" + NODE)
                self.assertEqual({p.name for p in bundle.iterdir()}, expected)
                self.assertEqual((bundle / "pc0.pub").read_text(encoding="ascii"), PUB_LINE + "\n")
                if "setup-unix.sh" in expected:
                    self.assertNotIn(b"\r", (bundle / "setup-unix.sh").read_bytes())
                if target_os == "darwin":
                    self.assertIn("Remote Login", out.getvalue())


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

    def test_status_includes_peer_os(self):
        self.run.return_value = snapshot(peer(os="darwin"))
        self.assertEqual(machine.main(["status"]), 0)
        self.assertEqual(self.out.getvalue().strip(), f"PC1 {NODE} darwin connected 192.0.2.10")

    def test_status_handles_missing_and_null_peers(self):
        for body in ({}, {"peers": None}, {"peers": []}):
            self.run.return_value = subprocess.CompletedProcess([], 0, json.dumps(body).encode())
            self.assertEqual(machine.main(["status"]), 0)
        self.assertEqual(self.out.getvalue(), "No dflink peers paired.\n" * 3)
        self.call.assert_not_called()

    def test_invalid_discovery_data_never_starts_ssh(self):
        for body in ([], {"peers": False}, {"peers": {}}, {"peers": [None]}, {"peers": [{}]},
                     {"peers": [peer(node_id=42)]}, {"peers": [peer(connected_addr=42)]}):
            with self.subTest(body=body), self.assertRaisesRegex(ValueError, "dflink"):
                self.run.return_value = subprocess.CompletedProcess([], 0, json.dumps(body).encode())
                machine.main(self.via)
        self.call.assert_not_called()
        self.assertEqual(self.out.getvalue(), "")

    def test_prepare_uses_the_controller_identity_and_peer_os(self):
        self.run.return_value = subprocess.CompletedProcess([], 0, json.dumps({
            "node_id": OTHER, "peers": [peer(os="darwin", name="mac-mini")]
        }).encode())
        with patch.object(machine, "prepare") as prepare:
            self.assertEqual(machine.main(["prepare", "mac-mini"]), 0)
            prepare.assert_called_once_with(NODE, OTHER, target_os="darwin", peer_name="mac-mini")

    def test_doctor_only_checks_the_current_address(self):
        self.run.return_value = snapshot(peer())
        with patch.object(ssh, "doctor") as check:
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

    def test_add_pins_identity_runs_unattended_preflight_and_supports_install(self):
        self.run.side_effect = [snapshot(peer()), None]
        with patch.object(ssh, "ensure_host_key", return_value=FP) as ensure:
            self.assertEqual(machine.main([*self.add, "--host-fingerprint", FP, "--install"]), 0)
        ensure.assert_called_once_with(program("ssh"), program("ssh-keygen"),
                                       NODE, "192.0.2.10", 2222, expected_fingerprint=FP)
        status, batch = self.run.call_args_list
        self.assertEqual(status.args[0][0], program("dflink"))
        self.assertIn("StrictHostKeyChecking=yes", batch.args[0])
        self.assertIn("BatchMode=yes", batch.args[0])
        self.assertIn("HostKeyAlias=herdr-dflink-" + NODE, batch.args[0])
        self.assertEqual(batch.kwargs["stdin"], subprocess.DEVNULL)
        self.assertTrue(batch.kwargs["check"])
        argv = [sys.executable, "-I", str(machine.HERE), *self.via[:-1]]
        transport = subprocess.list2cmdline(argv) if os.name == "nt" else shlex.join(argv)
        self.assertNotIn("192.0.2.", transport)
        self.call.assert_called_once_with([program("hc"), "machine", "add", "--name", "slave",
                                           "--install", "--via", transport])

    def test_preflight_and_reconnect_apply_the_same_ssh_options(self):
        self.run.reset_mock()
        self.run.side_effect = [snapshot(peer()), None, snapshot(peer())]
        with patch.object(ssh, "ensure_host_key", return_value=FP):
            self.assertEqual(machine.main(self.add), 0)
        self.assertNotIn("--install", self.call.call_args.args[0])
        self.call.return_value = 23
        self.assertEqual(machine.main(self.via), 23)
        preflight = self.run.call_args_list[1].args[0]
        self.assertEqual(preflight[-1], "echo Herdr-SSH")
        self.assertEqual(self.call.call_args.args[0], preflight[:-1] + [LINE])

    def test_invalid_parameters_do_not_touch_keys_or_register(self):
        for args in (["--name", "t14"], ["--name", "a b"], ["--port", "0"], ["--port", "65536"]):
            with self.subTest(args=args), patch.object(ssh, "ensure_host_key") as ensure:
                self.run.return_value = snapshot(peer())
                with self.assertRaises(ValueError):
                    machine.main([*self.add, *args])
                ensure.assert_not_called()
        self.call.assert_not_called()

    def test_failure_never_registers_machine(self):
        failed = subprocess.CalledProcessError(1, "mock")
        self.run.side_effect = [failed]
        with self.assertRaises(subprocess.CalledProcessError):
            machine.main(self.add)
        self.call.assert_not_called()

        self.run.side_effect = [snapshot(peer())]
        with patch.object(ssh, "ensure_host_key", side_effect=ValueError("bad fp")):
            with self.assertRaises(ValueError):
                machine.main(self.add)
        self.call.assert_not_called()

        self.run.side_effect = [snapshot(peer()), failed]
        with patch.object(ssh, "ensure_host_key", return_value=FP):
            with self.assertRaises(subprocess.CalledProcessError):
                machine.main(self.add)
        self.call.assert_not_called()

    def test_via_command_quotes_windows_and_unix(self):
        argv = [sys.executable, "-I", str(machine.HERE), *self.via[:-1]]
        transport = ssh.Transport(program("ssh"), USER, 2222, Path(KEY))
        self.assertEqual(machine.via_argv(program("dflink"), NODE, transport), argv)
        with patch.object(herdr.os, "name", "nt"):
            self.assertEqual(herdr.quote_command(argv), subprocess.list2cmdline(argv))
        with patch.object(herdr.os, "name", "posix"):
            self.assertEqual(herdr.quote_command(argv), shlex.join(argv))

    def test_bind_address_flows_through_doctor_add_and_via(self):
        self.run.return_value = snapshot(peer())
        with patch.object(ssh, "doctor") as check:
            self.assertEqual(
                machine.main(["doctor", "PC1", "--port", "36000", "--bind-address", "auto"]), 0
            )
            check.assert_called_once_with("192.0.2.10", 36000, bind_address="auto")

        self.run.reset_mock()
        self.run.side_effect = [snapshot(peer()), None, snapshot(peer())]
        with patch.object(ssh, "ensure_host_key", return_value=FP) as ensure, \
             patch.object(ssh, "local_ipv4_addresses", return_value=["198.51.100.2", "192.0.2.5"]):
            self.assertEqual(
                machine.main([*self.add, "--bind-address", "auto", "--host-fingerprint", FP]), 0
            )
            ensure.assert_called_once_with(
                program("ssh"), program("ssh-keygen"), NODE, "192.0.2.10", 2222,
                expected_fingerprint=FP, bind_address="auto",
            )
            preflight = self.run.call_args_list[1].args[0]
            self.assertIn("BindAddress=192.0.2.5", preflight)
            expected_via = [
                sys.executable, "-I", str(machine.HERE), "_via", "--bind-address", "auto",
                *self.via[1:-1],
            ]
            expected_cmd = (subprocess.list2cmdline(expected_via) if os.name == "nt"
                            else shlex.join(expected_via))
            self.call.assert_called_once_with(
                [program("hc"), "machine", "add", "--name", "slave", "--via", expected_cmd]
            )
            self.assertEqual(
                machine.main(["_via", "--bind-address", "auto", *self.via[1:]]), 0
            )
            self.assertIn("BindAddress=192.0.2.5", self.call.call_args.args[0])

        self.call.reset_mock()
        with patch.object(ssh, "ensure_host_key") as ensure:
            self.run.side_effect = [snapshot(peer())]
            with self.assertRaises(ValueError):
                machine.main([*self.add, "--bind-address=-oProxyCommand=calc"])
            ensure.assert_not_called()
        self.call.assert_not_called()


if __name__ == "__main__":
    unittest.main()
