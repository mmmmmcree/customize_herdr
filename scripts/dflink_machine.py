"""Manage Herdr SSH machines discovered through paired dflink devices."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys


HERE = Path(__file__).resolve()
if __package__:
    from .herdr_remote import discovery, herdr, ssh
else:
    # Saved hc commands use python -I. Resolve siblings relative to this file
    # even when hc reconnects from a different working directory.
    if str(HERE.parent) not in sys.path:
        sys.path.insert(0, str(HERE.parent))
    from herdr_remote import discovery, herdr, ssh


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
    if not isinstance(master, str) or not discovery.NODE.fullmatch(master):
        raise ValueError("Missing dflink master node ID.")
    keygen = program("ssh-keygen")
    key, public_line = ssh.prepare_key(node, keygen)
    bundle = HERE.parents[1] / "local" / ("herdr-ssh-" + node)
    bundle.mkdir(parents=True, exist_ok=True)
    pub_out = bundle / "pc0.pub"
    pub_out.write_bytes(public_line.encode("ascii"))

    norm_os = (target_os or "").strip().lower()
    if norm_os == "windows":
        scripts = ["setup-pc1.ps1"]
    elif norm_os in ("linux", "darwin"):
        scripts = ["setup-unix.sh"]
    else:
        scripts = ["setup-pc1.ps1", "setup-unix.sh"]
    copied = [copy_script(name, bundle) for name in scripts]

    subprocess.run([keygen, "-lf", str(pub_out)], check=True)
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
    print(ssh.local_ssh_add_hint(key))


def via_argv(dflink, node, transport):
    # This order and the _via command name are stored in existing hc entries.
    argv = [sys.executable, "-I", str(HERE), "_via"]
    if transport.bind_address:
        argv.extend(["--bind-address", transport.bind_address])
    argv.extend([dflink, transport.executable, node,
                 transport.user, str(transport.port), str(transport.key), "--"])
    return argv


def reconnect(args):
    # The paired node ID is stable, names and addresses may be reassigned.
    _, peers = discovery.snapshot(args.dflink)
    node, address = discovery.select_peer(peers, args.node, by_id=True)
    transport = ssh.Transport(args.ssh, args.user, args.port, args.key,
                              bind_address=args.bind_address)
    return transport.run(node, address, args.line)


def add_machine(args, dflink, node, address):
    machine = herdr.Machine(program("hc"), args.name, args.install)
    key = (args.identity or ssh.default_key(node)).expanduser().absolute()
    transport = ssh.Transport(program("ssh"), args.user, args.port, key,
                              bind_address=args.bind_address)
    # Only persist the connection after host verification and unattended login.
    transport.verify(node, address, program("ssh-keygen"),
                     expected_fingerprint=args.host_fingerprint)
    return machine.add(via_argv(dflink, node, transport))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("status", help="Show paired peers without attempting SSH")
    commands.add_parser("prepare", help="Prepare a dedicated key and remote setup files").add_argument("peer")
    check = commands.add_parser("doctor", help="Check only the selected peer's SSH greeting")
    check.add_argument("peer")
    check.add_argument("--port", default=22, type=int)
    check.add_argument("--bind-address", default=None,
                       help="Local source IP for SSH, or 'auto' to pick the matching LAN interface")
    add = commands.add_parser("add", help="Verify SSH, then register a persistent hc machine")
    add.add_argument("peer")
    add.add_argument("--name", default="slave")
    add.add_argument("--user", required=True, help="Account name running Herdr on the remote peer")
    add.add_argument("--port", default=22, type=int)
    add.add_argument("--bind-address", default=None,
                     help="Local source IP for SSH, or 'auto' to pick the matching LAN interface")
    add.add_argument("--identity", type=Path, help="Use an existing SSH key instead of the prepared one")
    add.add_argument("--host-fingerprint", help="Expected remote ED25519 host fingerprint (SHA256:...)")
    add.add_argument("--install", action="store_true",
                     help="Pass --install to hc machine add to install or upgrade remote herdr-core")
    via = commands.add_parser("_via", help="Internal hc transport")
    via.add_argument("--bind-address", default=None,
                     help="Local source IP for SSH, or 'auto' to pick the matching LAN interface")
    for field in ("dflink", "ssh", "node", "user"):
        via.add_argument(field)
    via.add_argument("port", type=int)
    via.add_argument("key", type=Path)
    via.add_argument("line")
    args = parser.parse_args(argv)
    if args.action == "_via":
        return reconnect(args)

    dflink = program("dflink")
    master, peers = discovery.snapshot(dflink)
    if args.action == "status":
        for peer in peers:
            try:
                _, ip = discovery.select_peer(peers, peer["node_id"], by_id=True)
            except ValueError:
                ip = "-"
            print(peer.get("name") or "-", peer["node_id"], peer.get("os") or "-",
                  peer.get("state") or "-", ip)
        if not peers:
            print("No dflink peers paired.")
        return 0
    node, ip = discovery.select_peer(peers, args.peer)
    if args.action == "prepare":
        matched = discovery.find_peer(peers, node, by_id=True)
        prepare(node, master, target_os=matched.get("os"), peer_name=matched.get("name"))
        return 0
    if args.action == "doctor":
        if args.bind_address:
            ssh.doctor(ip, args.port, bind_address=args.bind_address)
        else:
            ssh.doctor(ip, args.port)
        return 0

    return add_machine(args, dflink, node, ip)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except subprocess.CalledProcessError as error:
        if error.returncode == 255:
            hint = ssh.local_ssh_add_hint("<key>")
            print("SSH failed before Herdr registration. Run doctor for this peer, "
                  "verify the public key is in the remote authorized_keys, "
                  f"and if your key has a passphrase load it via `{hint}`.", file=sys.stderr)
        else:
            print(f"Command failed with exit code {error.returncode}.", file=sys.stderr)
        sys.exit(1)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        print(f"dflink: {error}", file=sys.stderr)
        sys.exit(1)
