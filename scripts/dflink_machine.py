"""Use a paired dflink node's live address for a Herdr SSH machine (Windows)."""

import argparse
import ipaddress
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import socket
import subprocess
import sys
import time


HERE = Path(__file__).resolve()
NODE = re.compile(r"[0-9a-f]{16}")


def program(name):
    path = shutil.which(name)
    if not path:
        raise ValueError(f"{name} not found in PATH")
    return str(Path(path).absolute())


def snapshot(exe):
    result = subprocess.run([exe, "status", "--json"], check=True, timeout=5,
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
    return json.loads(result.stdout)


def status(exe):
    return snapshot(exe).get("peers") or []


def select_peer(peers, selector, *, by_id=False):
    matches = [p for p in peers if p.get("node_id") == selector or
               (not by_id and p.get("name", "").casefold() == selector.casefold())]
    if len(matches) != 1 or not NODE.fullmatch(matches[0].get("node_id", "")):
        raise ValueError("Select exactly one paired dflink node by name or node_id.")
    peer = matches[0]
    if peer.get("enabled") is not True or peer.get("state") != "connected":
        raise ValueError("dflink peer is offline. Waiting for dflink to reconnect.")
    # The active endpoint wins during the short interval before last_ip updates.
    # A DNS endpoint is only a label. Use the IP previously verified by dflink.
    host = (peer.get("connected_addr") or "").rpartition(":")[0]
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = ipaddress.ip_address(str(peer.get("last_ip", "")))
    if address.is_unspecified or address.is_multicast or address.is_loopback or "%" in str(address):
        raise ValueError("Invalid dflink peer address.")
    return peer["node_id"], str(address)


def default_key(node):
    return Path.home() / ".ssh" / ("herdr-dflink-" + node)


def read_greeting(stream, timeout=8):
    """Identify an SSH greeting or an HTTP gateway error without trying any credentials."""
    end = time.monotonic() + timeout
    pending = b""
    while len(pending) < 8192:
        remaining = end - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Timed out waiting for an SSH greeting.")
        stream.settimeout(remaining)
        chunk = stream.recv(1024)
        if not chunk:
            break
        pending += chunk
        for line in pending.splitlines():
            http = re.match(rb"HTTP/[0-9.]+ (\d{3})", line)
            if http:
                code = http[1].decode("ascii")
                raise ValueError(f"HTTP {code} before SSH authentication. Check PC1 sshd, "
                                 "the firewall source address seen on PC1 and the network gateway.")
            if line.startswith((b"SSH-2.0-", b"SSH-1.99-")):
                return
    raise ValueError("No SSH greeting. Check the SSH listener on PC1 and the network path.")


def doctor(ip, port):
    if not 1 <= port <= 65535:
        raise ValueError("Invalid port.")
    with socket.create_connection((ip, port), timeout=8) as stream:
        print(f"PC0 local source {stream.getsockname()[0]} -> peer {ip} port {port}. "
              "PC1 may see a different source through a VPN or NAT.", flush=True)
        read_greeting(stream)
    print("SSH greeting received. Host key and user authentication have not been checked.")


def prepare(node, master):
    if not NODE.fullmatch(master or ""):
        raise ValueError("Missing dflink master node ID.")
    key = default_key(node)
    public = key.with_suffix(".pub")
    key.parent.mkdir(mode=0o700, exist_ok=True)
    if not key.exists() and not public.exists():
        if not sys.stdin.isatty():
            raise ValueError("Run prepare interactively to choose your SSH key passphrase.")
        subprocess.run([program("ssh-keygen"), "-t", "ed25519", "-f", str(key),
                        "-C", "herdr-dflink"], check=True)
    if not key.is_file() or not public.is_file():
        raise ValueError(f"Incomplete key pair at {key}. No files were overwritten.")
    # Export only a validated public line, never copy the identity directory.
    fields = public.read_text(encoding="ascii").split()
    if len(fields) < 2 or fields[0] != "ssh-ed25519" or not re.fullmatch(r"[A-Za-z0-9+/]{68}", fields[1]):
        raise ValueError("Expected an OpenSSH Ed25519 public key.")
    bundle = HERE.parents[1] / "local" / ("herdr-ssh-" + node)
    bundle.mkdir(parents=True, exist_ok=True)
    (bundle / "pc0.pub").write_text(" ".join(fields[:2]) + "\n", encoding="ascii")
    shutil.copyfile(HERE.with_name("setup-pc1.ps1"), bundle / "setup-pc1.ps1")
    subprocess.run([program("ssh-keygen"), "-lf", str(bundle / "pc0.pub")], check=True)
    print(f"Copy ONLY pc0.pub and setup-pc1.ps1 from {bundle} to the peer.")
    print(f"PC1 admin PowerShell: .\\setup-pc1.ps1 -MasterNode {master}")
    print("If you chose a key passphrase, load the key into ssh-agent on PC0:")
    print(f'ssh-add.exe "{key}"')


def ssh_args(ssh, node, address, user, port, key, *, interactive=False):
    return [ssh, "-T", "-p", str(port), "-l", user, "-i", str(key),
            "-o", "IdentitiesOnly=yes", "-o", "PreferredAuthentications=publickey",
            "-o", "ForwardAgent=no", "-o", "ClearAllForwardings=yes",
            "-o", "HostKeyAlgorithms=ssh-ed25519", "-o", "HostKeyAlias=herdr-dflink-" + node,
            "-o", "StrictHostKeyChecking=" + ("ask" if interactive else "yes"),
            "-o", "BatchMode=" + ("no" if interactive else "yes"),
            "-o", "ConnectTimeout=8", "-o", "ServerAliveInterval=10",
            "-o", "ServerAliveCountMax=3", address]


def via_command(dflink, ssh, node, user, port, key):
    # hc appends its remote line as ONE final argument. Never wrap it in a shell.
    argv = [sys.executable, "-I", str(HERE), "_via", dflink, ssh, node,
            user, str(port), str(key), "--"]
    return subprocess.list2cmdline(argv) if os.name == "nt" else shlex.join(argv)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("status", help="Show paired peers without attempting SSH")
    commands.add_parser("prepare", help="Prepare a dedicated key and PC1 setup files").add_argument("peer")
    check = commands.add_parser("doctor", help="Check only the selected peer's SSH greeting")
    check.add_argument("peer")
    check.add_argument("--port", default=22, type=int)
    add = commands.add_parser("add", help="Verify SSH, then register a persistent hc machine")
    add.add_argument("peer")
    add.add_argument("--name", default="slave")
    add.add_argument("--user", required=True, help="Windows account running Herdr on the slave")
    add.add_argument("--port", default=22, type=int)
    add.add_argument("--identity", type=Path, help="Use an existing SSH key instead of the prepared one")
    via = commands.add_parser("_via", help="Internal hc transport")
    for field in ("dflink", "ssh", "node", "user", "port", "key", "line"):
        via.add_argument(field)
    args = parser.parse_args(argv)
    if args.action == "_via":
        node, ip = select_peer(status(args.dflink), args.node, by_id=True)
        command = ssh_args(args.ssh, node, ip, args.user, args.port, args.key)
        # Inherit hc pipes directly. No line conversion, PTY or stdout logging.
        return subprocess.call([*command, args.line])

    dflink = program("dflink")
    current = snapshot(dflink)
    peers = current.get("peers") or []
    if args.action == "status":
        for peer in peers:
            try:
                _, ip = select_peer(peers, peer["node_id"], by_id=True)
            except ValueError:
                ip = "-"
            print(peer["name"], peer["node_id"], peer["state"], ip)
        if not peers:
            print("No dflink peers paired.")
        return 0
    node, ip = select_peer(peers, args.peer)
    if args.action == "prepare":
        prepare(node, current.get("node_id"))
        return 0
    if args.action == "doctor":
        doctor(ip, args.port)
        return 0

    if (not 1 <= args.port <= 65535 or not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,31}", args.name)
            or re.fullmatch(r"t[0-9]+", args.name)):
        raise ValueError("Invalid SSH port or Herdr machine name.")
    ssh, hc = program("ssh"), program("hc")
    key = (args.identity or default_key(node)).expanduser().absolute()
    if not key.is_file():
        raise ValueError("No dedicated key. Run prepare or supply --identity.")
    print("Compare the SSH host fingerprint with PC1 before accepting it.", flush=True)
    params = (ssh, node, ip, args.user, args.port, key)
    # First prompt only in this terminal. The saved command must succeed unattended.
    subprocess.run([*ssh_args(*params, interactive=True), "echo Herdr-SSH"], check=True)
    subprocess.run([*ssh_args(*params), "echo Herdr-SSH"], check=True, stdin=subprocess.DEVNULL)
    transport = via_command(dflink, ssh, node, args.user, args.port, key)
    return subprocess.call([hc, "machine", "add", "--name", args.name, "--via", transport])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except subprocess.CalledProcessError as error:
        if error.returncode == 255:
            print("SSH failed before Herdr registration. Run the doctor command for this peer. "
                  "If SSH already worked once, verify the key is loaded in ssh-agent.", file=sys.stderr)
        else:
            print(f"Command failed with exit code {error.returncode}.", file=sys.stderr)
        sys.exit(1)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        print(f"dflink: {error}", file=sys.stderr)
        sys.exit(1)
