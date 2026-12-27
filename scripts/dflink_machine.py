"""Use a paired dflink node's live address for a Herdr SSH machine (Windows, Linux, macOS)."""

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
import tempfile
import time


HERE = Path(__file__).resolve()
NODE = re.compile(r"[0-9a-f]{16}")
FINGERPRINT = re.compile(r"SHA256:[A-Za-z0-9+/]{43}=?")
PUBKEY_BLOB = re.compile(r"[A-Za-z0-9+/]{68}")
POSIX_BIN_DIRS = (
    Path.home() / ".local" / "bin",
    Path("/opt/homebrew/bin"),
    Path("/usr/local/bin"),
)


def program(name):
    path = shutil.which(name)
    if path:
        return str(Path(path).absolute())
    if os.name != "nt":
        for folder in POSIX_BIN_DIRS:
            candidate = folder / name
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return str(candidate.absolute())
    raise ValueError(f"{name} not found in PATH")


def snapshot(exe):
    result = subprocess.run([exe, "status", "--json"], check=True, timeout=5,
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
    return json.loads(result.stdout)


def status(exe):
    return snapshot(exe).get("peers") or []


def find_peer(peers, selector, *, by_id=False):
    matches = [p for p in peers if p.get("node_id") == selector or
               (not by_id and p.get("name", "").casefold() == selector.casefold())]
    if len(matches) != 1 or not NODE.fullmatch(matches[0].get("node_id", "")):
        raise ValueError("Select exactly one paired dflink node by name or node_id.")
    return matches[0]


def select_peer(peers, selector, *, by_id=False):
    peer = find_peer(peers, selector, by_id=by_id)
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


def peer_os(peers, node_id):
    for peer in peers:
        if peer.get("node_id") == node_id:
            return str(peer.get("os") or "").strip().lower()
    return ""


def default_key(node):
    return Path.home() / ".ssh" / ("herdr-dflink-" + node)


def known_hosts_path():
    return Path.home() / ".ssh" / "known_hosts"


def host_key_alias(node):
    return "herdr-dflink-" + node


def normalize_fingerprint(value):
    text = (value or "").strip()
    if not FINGERPRINT.fullmatch(text):
        raise ValueError("Expected an Ed25519 fingerprint like SHA256:<base64>.")
    return text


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
                raise ValueError(f"HTTP {code} before SSH authentication. Check the remote peer sshd, "
                                 "any firewall source restriction, and the network gateway.")
            if line.startswith((b"SSH-2.0-", b"SSH-1.99-")):
                return
    raise ValueError("No SSH greeting. Check the SSH listener on the remote peer and the network path.")


def doctor(ip, port):
    if not 1 <= port <= 65535:
        raise ValueError("Invalid port.")
    with socket.create_connection((ip, port), timeout=8) as stream:
        print(f"Local source {stream.getsockname()[0]} -> peer {ip} port {port}. "
              "The remote peer may see a different source through a VPN or NAT.", flush=True)
        read_greeting(stream)
    print("SSH greeting received. Host key and user authentication have not been checked.")


def local_ssh_add_hint(key):
    if os.name == "nt":
        return f'ssh-add.exe "{key}"'
    if sys.platform == "darwin":
        return f'ssh-add --apple-use-keychain "{key}"'
    return f'ssh-add "{key}"'


def copy_script(name, dst_dir):
    src = HERE.with_name(name)
    dst = dst_dir / name
    data = src.read_bytes()
    if name.endswith(".sh"):
        data = data.replace(b"\r\n", b"\n")
    dst.write_bytes(data)
    if os.name != "nt" and name.endswith(".sh"):
        dst.chmod(0o755)
    return dst


def prepare(node, master, *, target_os="", peer_name=""):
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
    if len(fields) < 2 or fields[0] != "ssh-ed25519" or not PUBKEY_BLOB.fullmatch(fields[1]):
        raise ValueError("Expected an OpenSSH Ed25519 public key.")
    bundle = HERE.parents[1] / "local" / ("herdr-ssh-" + node)
    bundle.mkdir(parents=True, exist_ok=True)
    pub_out = bundle / "pc0.pub"
    pub_out.write_bytes((" ".join(fields[:2]) + "\n").encode("ascii"))

    norm_os = (target_os or "").strip().lower()
    if norm_os == "windows":
        scripts = ["setup-pc1.ps1"]
    elif norm_os in ("linux", "darwin"):
        scripts = ["setup-unix.sh"]
    else:
        scripts = ["setup-pc1.ps1", "setup-unix.sh"]
    copied = [copy_script(name, bundle) for name in scripts]

    subprocess.run([program("ssh-keygen"), "-lf", str(pub_out)], check=True)
    label = peer_name or node
    names = " and ".join(["pc0.pub", *scripts])
    print(f"Copy ONLY {names} from {bundle} to the peer (keep the private key here).")
    transfer_files = " ".join([f'"{pub_out}"', *(f'"{p}"' for p in copied)])
    print(f"Transfer via dflink: dflink cp {transfer_files} {label}:~/")
    if norm_os in ("windows", ""):
        print(f"Windows admin PowerShell: .\\setup-pc1.ps1 -MasterNode {master}")
    if norm_os in ("linux", "darwin", ""):
        print(f"Linux/macOS shell: bash setup-unix.sh --master-node {master}")
    if norm_os == "darwin":
        print("macOS note: enable System Settings -> General -> Sharing -> Remote Login first.")
    print("If you chose a key passphrase, load the key into ssh-agent:")
    print(local_ssh_add_hint(key))


def fingerprint_of_file(keygen, path):
    result = subprocess.run([keygen, "-lf", str(path)], check=True,
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True)
    match = FINGERPRINT.search(result.stdout or "")
    if not match:
        raise ValueError(f"Could not parse SSH Ed25519 fingerprint from {path}.")
    return match.group(0)


def fingerprint_of_line(keygen, line):
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td) / "host.pub"
        tmp.write_bytes((line.strip() + "\n").encode("utf-8"))
        return fingerprint_of_file(keygen, tmp)


def existing_host_key(keygen, alias, known_hosts):
    if not known_hosts.is_file():
        return ""
    result = subprocess.run([keygen, "-F", alias, "-f", str(known_hosts)],
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True)
    for raw in (result.stdout or "").splitlines():
        line = raw.strip()
        if line and not line.startswith("#") and " ssh-ed25519 " in line:
            return line
    return ""


def probe_host_key(ssh, keygen, alias, address, port):
    """Fetch the remote Ed25519 host key via ssh (avoids ssh-keyscan KEX incompatibilities)."""
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td) / "known_hosts"
        cmd = [
            ssh, "-T", "-p", str(port),
            "-o", "HostKeyAlgorithms=ssh-ed25519",
            "-o", "HostKeyAlias=" + alias,
            "-o", "UserKnownHostsFile=" + str(tmp),
            "-o", "GlobalKnownHostsFile=none",
            "-o", "StrictHostKeyChecking=accept-new",
            "-o", "PreferredAuthentications=none",
            "-o", "BatchMode=yes",
            "-o", "ConnectTimeout=8",
            address,
        ]
        result = subprocess.run(cmd, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        lines = []
        if tmp.is_file():
            for raw in tmp.read_text(encoding="utf-8", errors="replace").splitlines():
                line = raw.strip()
                if line.startswith(alias + " ") and " ssh-ed25519 " in line:
                    lines.append(line)
        if len(lines) != 1:
            detail = (result.stderr or b"").decode("utf-8", "replace").strip()
            suffix = f" ({detail})" if detail else ""
            raise ValueError(
                f"Could not retrieve Ed25519 host key from {address}:{port}{suffix}. "
                "Run doctor for this peer."
            )
        fp = fingerprint_of_file(keygen, tmp)
        return lines[0], fp


def pin_host_key(alias, line, known_hosts):
    known_hosts.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    lines = []
    if known_hosts.is_file():
        lines = known_hosts.read_text(encoding="utf-8").splitlines()
    if any(existing.strip().startswith(alias + " ") for existing in lines):
        return
    lines.append(line.strip())
    known_hosts.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    if os.name != "nt":
        known_hosts.chmod(0o600)


def ensure_host_key(ssh, keygen, node, address, port, *,
                    expected_fingerprint=None, known_hosts=None,
                    prompt=input, is_tty=None):
    alias = host_key_alias(node)
    kh = known_hosts or known_hosts_path()
    expected = normalize_fingerprint(expected_fingerprint) if expected_fingerprint else None

    existing = existing_host_key(keygen, alias, kh)
    if existing:
        existing_fp = fingerprint_of_line(keygen, existing)
        if expected and existing_fp != expected:
            raise ValueError(
                f"Pinned SSH host key mismatch for {alias} in {kh}: "
                f"expected {expected}, pinned {existing_fp}. Existing entry was NOT overwritten."
            )
        return existing_fp

    line, observed_fp = probe_host_key(ssh, keygen, alias, address, port)
    if expected:
        if observed_fp != expected:
            raise ValueError(
                f"SSH host fingerprint mismatch for {alias} ({address}:{port}): "
                f"expected {expected}, got {observed_fp}."
            )
    else:
        interactive = sys.stdin.isatty() if is_tty is None else is_tty
        if not interactive:
            raise ValueError(
                f"Host key for {alias} ({address}:{port}) is not pinned yet (observed {observed_fp}). "
                "Verify it on the remote peer with `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`, "
                f"then re-run with --host-fingerprint {observed_fp}."
            )
        print(f"Host alias: {alias} ({address}:{port})", flush=True)
        print(f"ED25519 key fingerprint: {observed_fp}", flush=True)
        answer = prompt(
            "Compare this fingerprint with the remote peer. Type yes to pin and continue: "
        )
        if answer.strip() != "yes":
            raise ValueError("Host key verification declined.")
    pin_host_key(alias, line, kh)
    return observed_fp


def ssh_args(ssh, node, address, user, port, key, *, interactive=False):
    return [ssh, "-T", "-p", str(port), "-l", user, "-i", str(key),
            "-o", "IdentitiesOnly=yes", "-o", "PreferredAuthentications=publickey",
            "-o", "ForwardAgent=no", "-o", "ClearAllForwardings=yes",
            "-o", "HostKeyAlgorithms=ssh-ed25519", "-o", "HostKeyAlias=" + host_key_alias(node),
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
    commands.add_parser("prepare", help="Prepare a dedicated key and remote setup files").add_argument("peer")
    check = commands.add_parser("doctor", help="Check only the selected peer's SSH greeting")
    check.add_argument("peer")
    check.add_argument("--port", default=22, type=int)
    add = commands.add_parser("add", help="Verify SSH, then register a persistent hc machine")
    add.add_argument("peer")
    add.add_argument("--name", default="slave")
    add.add_argument("--user", required=True, help="Account name running Herdr on the remote peer")
    add.add_argument("--port", default=22, type=int)
    add.add_argument("--identity", type=Path, help="Use an existing SSH key instead of the prepared one")
    add.add_argument("--host-fingerprint", help="Expected remote ED25519 host fingerprint (SHA256:...)")
    add.add_argument("--install", action="store_true",
                     help="Pass --install to hc machine add to install or upgrade remote herdr-core")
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
            print(peer["name"], peer["node_id"], peer.get("os") or "-", peer["state"], ip)
        if not peers:
            print("No dflink peers paired.")
        return 0
    node, ip = select_peer(peers, args.peer)
    if args.action == "prepare":
        matched = find_peer(peers, node, by_id=True)
        prepare(node, current.get("node_id"),
                target_os=peer_os(peers, node), peer_name=matched.get("name", ""))
        return 0
    if args.action == "doctor":
        doctor(ip, args.port)
        return 0

    if (not 1 <= args.port <= 65535 or not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,31}", args.name)
            or re.fullmatch(r"t[0-9]+", args.name)):
        raise ValueError("Invalid SSH port or Herdr machine name.")
    ssh, keygen, hc = program("ssh"), program("ssh-keygen"), program("hc")
    key = (args.identity or default_key(node)).expanduser().absolute()
    if not key.is_file():
        raise ValueError("No dedicated key. Run prepare or supply --identity.")
    ensure_host_key(ssh, keygen, node, ip, args.port,
                    expected_fingerprint=args.host_fingerprint)
    # Require unattended public-key login before saving the transport in Herdr.
    subprocess.run([*ssh_args(ssh, node, ip, args.user, args.port, key), "echo Herdr-SSH"],
                   check=True, stdin=subprocess.DEVNULL)
    transport = via_command(dflink, ssh, node, args.user, args.port, key)
    add_cmd = [hc, "machine", "add", "--name", args.name]
    if args.install:
        add_cmd.append("--install")
    add_cmd.extend(["--via", transport])
    return subprocess.call(add_cmd)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except subprocess.CalledProcessError as error:
        if error.returncode == 255:
            hint = local_ssh_add_hint("<key>")
            print("SSH failed before Herdr registration. Run doctor for this peer, "
                  "verify the public key is in the remote authorized_keys, "
                  f"and if your key has a passphrase load it via `{hint}`.", file=sys.stderr)
        else:
            print(f"Command failed with exit code {error.returncode}.", file=sys.stderr)
        sys.exit(1)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        print(f"dflink: {error}", file=sys.stderr)
        sys.exit(1)
