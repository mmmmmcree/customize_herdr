"""SSH identity, host authentication, diagnostics and session transport."""

from dataclasses import dataclass
import ipaddress
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time
from typing import Optional


FINGERPRINT = re.compile(r"SHA256:[A-Za-z0-9+/]{43}=?")
PUBKEY_BLOB = re.compile(r"[A-Za-z0-9+/]{68}")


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


def prepare_key(node, keygen):
    """Create or reuse a dedicated key. Return the path and exportable public line."""
    key = default_key(node)
    public = key.with_suffix(".pub")
    key.parent.mkdir(mode=0o700, exist_ok=True)
    if not key.exists() and not public.exists():
        if not sys.stdin.isatty():
            raise ValueError("Run prepare interactively to choose your SSH key passphrase.")
        subprocess.run([keygen, "-t", "ed25519", "-f", str(key),
                        "-C", "herdr-dflink"], check=True)
    if not key.is_file() or not public.is_file():
        raise ValueError(f"Incomplete key pair at {key}. No files were overwritten.")
    # Export only a validated public line, never copy the identity directory.
    fields = public.read_text(encoding="ascii").split()
    if len(fields) < 2 or fields[0] != "ssh-ed25519" or not PUBKEY_BLOB.fullmatch(fields[1]):
        raise ValueError("Expected an OpenSSH Ed25519 public key.")
    return key, " ".join(fields[:2]) + "\n"


def check_port(port):
    if not 1 <= port <= 65535:
        raise ValueError("Invalid SSH port.")


def check_bind_address(value):
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.lower() == "auto":
        return "auto"
    if "%" in text:
        raise ValueError("Invalid SSH bind address.")
    try:
        addr = ipaddress.ip_address(text)
    except ValueError as err:
        raise ValueError("Invalid SSH bind address.") from err
    if addr.is_unspecified or addr.is_multicast:
        raise ValueError("Invalid SSH bind address.")
    return str(addr)


def local_ipv4_addresses():
    try:
        infos = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
    except OSError:
        return []
    found = set()
    for info in infos:
        raw = info[4][0]
        try:
            addr = ipaddress.ip_address(raw)
        except ValueError:
            continue
        if (addr.version == 4 and not addr.is_loopback and not addr.is_link_local
                and not addr.is_unspecified and not addr.is_multicast):
            found.add(str(addr))
    return sorted(found)


def resolve_bind_address(bind_address, peer_ip, *, local_addresses=None):
    spec = check_bind_address(bind_address)
    if spec is None:
        return None
    target = ipaddress.ip_address(peer_ip)
    if spec == "auto":
        if target.version != 4:
            return None
        candidates = local_ipv4_addresses() if local_addresses is None else local_addresses
        matches = []
        for raw in candidates:
            try:
                cand = ipaddress.ip_address(str(raw).strip())
            except ValueError:
                continue
            if (cand.version != 4 or cand.is_loopback or cand.is_link_local
                    or cand.is_unspecified or cand.is_multicast):
                continue
            bits = 32 - (int(cand) ^ int(target)).bit_length()
            if bits >= 8:
                matches.append((bits, str(cand)))
        if not matches:
            return None
        best = max(bits for bits, _ in matches)
        winners = sorted({ip for bits, ip in matches if bits == best})
        return winners[0] if len(winners) == 1 else None
    addr = ipaddress.ip_address(spec)
    if addr.version != target.version:
        raise ValueError("SSH bind address IP version does not match peer address.")
    return spec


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


def doctor(ip, port, bind_address=None):
    check_port(port)
    bind = resolve_bind_address(bind_address, ip)
    source = (bind, 0) if bind else None
    with socket.create_connection((ip, port), timeout=8, source_address=source) as stream:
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


def probe_host_key(ssh, keygen, alias, address, port, *, bind_address=None):
    """Fetch the remote Ed25519 host key via ssh (avoids ssh-keyscan KEX incompatibilities)."""
    bind = resolve_bind_address(bind_address, address)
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
        ]
        if bind:
            cmd.extend(["-o", "BindAddress=" + bind])
        cmd.append(address)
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
                    bind_address=None, prompt=input, is_tty=None):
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

    if bind_address:
        line, observed_fp = probe_host_key(
            ssh, keygen, alias, address, port, bind_address=bind_address
        )
    else:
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


@dataclass(frozen=True)
class Transport:
    """OpenSSH options shared by the initial login check and later connections."""

    executable: str
    user: str
    port: int
    key: Path
    bind_address: Optional[str] = None

    def __post_init__(self):
        check_port(self.port)
        object.__setattr__(self, "bind_address", check_bind_address(self.bind_address))

    def _command(self, node, address):
        cmd = [
            self.executable, "-T", "-p", str(self.port), "-l", self.user, "-i", str(self.key),
            "-o", "IdentitiesOnly=yes", "-o", "PreferredAuthentications=publickey",
            "-o", "ForwardAgent=no", "-o", "ClearAllForwardings=yes",
            "-o", "HostKeyAlgorithms=ssh-ed25519", "-o", "HostKeyAlias=" + host_key_alias(node),
            "-o", "StrictHostKeyChecking=yes", "-o", "BatchMode=yes",
            "-o", "ConnectTimeout=8", "-o", "ServerAliveInterval=10",
            "-o", "ServerAliveCountMax=3",
        ]
        bind = resolve_bind_address(self.bind_address, address)
        if bind:
            cmd.extend(["-o", "BindAddress=" + bind])
        cmd.append(address)
        return cmd

    def verify(self, node, address, keygen, *, expected_fingerprint=None):
        if not self.key.is_file():
            raise ValueError("No dedicated key. Run prepare or supply --identity.")
        kwargs = {"expected_fingerprint": expected_fingerprint}
        if self.bind_address:
            kwargs["bind_address"] = self.bind_address
        ensure_host_key(self.executable, keygen, node, address, self.port, **kwargs)
        subprocess.run([*self._command(node, address), "echo Herdr-SSH"],
                       check=True, stdin=subprocess.DEVNULL)

    def run(self, node, address, line):
        # Preserve the caller's byte streams and the single final argument.
        return subprocess.call([*self._command(node, address), line])
