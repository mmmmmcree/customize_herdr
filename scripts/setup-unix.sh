#!/usr/bin/env bash
set -euo pipefail

# Linux / macOS peer setup helper for Herdr over dflink-resolved SSH.
# Only relies on the installed `dflink` CLI (optional check), OpenSSH, and Herdr Core.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PUBKEY="${SCRIPT_DIR}/pc0.pub"
MASTER_NODE=""
CHECK_ONLY=0
RESTRICT_KEY=1
INSTALL_HERDR=0

usage() {
  cat <<'EOF'
Usage: bash setup-unix.sh [options]

Options:
  --master-node <16-hex>  Optional dflink master node ID to verify
  --pubkey <path>         Path to pc0.pub (default: ./pc0.pub next to this script)
  --check                 Read-only diagnostics (no changes)
  --no-restrict-key       Do not add forwarding restrictions to authorized_keys entry
  --install-herdr         Install herdr-core if missing (runs official installer)
  -h, --help              Show this help
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --master-node)
      [[ $# -ge 2 ]] || { echo "error: --master-node requires a value" >&2; exit 1; }
      MASTER_NODE="$2"
      shift 2
      ;;
    --pubkey)
      [[ $# -ge 2 ]] || { echo "error: --pubkey requires a value" >&2; exit 1; }
      PUBKEY="$2"
      shift 2
      ;;
    --check)
      CHECK_ONLY=1
      shift
      ;;
    --no-restrict-key)
      RESTRICT_KEY=0
      shift
      ;;
    --install-herdr)
      INSTALL_HERDR=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "error: unknown option: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
done

if [[ -n "$MASTER_NODE" && ! "$MASTER_NODE" =~ ^[0-9a-f]{16}$ ]]; then
  echo "error: --master-node must be a 16-char lowercase hex dflink node ID" >&2
  exit 1
fi

OS="$(uname -s)"
CURRENT_USER="$(id -un)"
SSH_HOST_PUB="/etc/ssh/ssh_host_ed25519_key.pub"

find_bin() {
  local name="$1"
  if command -v "$name" >/dev/null 2>&1; then
    command -v "$name"
    return 0
  fi
  local p
  for p in "$HOME/.local/bin/$name" "/opt/homebrew/bin/$name" "/usr/local/bin/$name"; do
    if [[ -x "$p" ]]; then
      printf '%s\n' "$p"
      return 0
    fi
  done
  return 1
}

read_host_fingerprint() {
  if [[ -r "$SSH_HOST_PUB" ]]; then
    ssh-keygen -lf "$SSH_HOST_PUB" | awk '{print $2}'
  fi
}

check_port22_listener() {
  if command -v ss >/dev/null 2>&1; then
    ss -tlnH 2>/dev/null | grep -E ':22([[:space:]]|$)' || true
  elif command -v lsof >/dev/null 2>&1; then
    lsof -nP -iTCP:22 -sTCP:LISTEN 2>/dev/null || true
  fi
}

linux_ssh_service_name() {
  if ! command -v systemctl >/dev/null 2>&1; then
    return 1
  fi
  if systemctl list-unit-files ssh.service >/dev/null 2>&1 && [[ "$(systemctl show -p LoadState --value ssh.service 2>/dev/null)" == "loaded" ]]; then
    printf 'ssh\n'
    return 0
  fi
  if systemctl list-unit-files sshd.service >/dev/null 2>&1 && [[ "$(systemctl show -p LoadState --value sshd.service 2>/dev/null)" == "loaded" ]]; then
    printf 'sshd\n'
    return 0
  fi
  return 1
}

macos_remote_login_active() {
  if launchctl print system/com.openssh.sshd >/dev/null 2>&1; then
    return 0
  fi
  if [[ -n "$(check_port22_listener)" ]]; then
    return 0
  fi
  return 1
}

check_dflink_master() {
  local dflink_bin
  dflink_bin="$(find_bin dflink || true)"
  if [[ -z "$dflink_bin" ]]; then
    echo "dflink: not found in PATH"
    return 2
  fi
  local json
  if ! json="$("$dflink_bin" slave status --json 2>/dev/null)"; then
    echo "dflink: slave status unavailable"
    return 2
  fi
  if command -v python3 >/dev/null 2>&1; then
    python3 - "$MASTER_NODE" "$json" <<'PY'
import json, sys
want = sys.argv[1]
data = json.loads(sys.argv[2])
connected = bool(data.get("master_connected"))
master = str(data.get("connected_master") or "")
print(f"dflink: master_connected={connected} connected_master={master or '-'}")
if want and (not connected or master != want):
    sys.exit(1)
PY
    return $?
  fi
  local connected="false"
  local master=""
  if printf '%s' "$json" | grep -Eq '"master_connected"[[:space:]]*:[[:space:]]*true'; then
    connected="true"
  fi
  master="$(printf '%s' "$json" | sed -nE 's/.*"connected_master"[[:space:]]*:[[:space:]]*"([0-9a-f]{16})".*/\1/p' | head -n 1)"
  echo "dflink: master_connected=${connected} connected_master=${master:-'-'}"
  if [[ -n "$MASTER_NODE" && ( "$connected" != "true" || "$master" != "$MASTER_NODE" ) ]]; then
    return 1
  fi
  return 0
}

home_is_group_or_world_writable() {
  local mode_str
  mode_str="$(ls -ld "$HOME" 2>/dev/null | awk '{print $1}')"
  if [[ ${#mode_str} -ge 9 ]]; then
    local g="${mode_str:5:1}"
    local o="${mode_str:8:1}"
    [[ "$g" == "w" || "$o" == "w" ]] && return 0
  fi
  return 1
}

print_diagnostics() {
  echo "OS: $OS"
  echo "User: $CURRENT_USER"
  echo "Home: $HOME"
  if home_is_group_or_world_writable; then
    echo "HomeWarning: $HOME is group/world-writable; sshd StrictModes may reject authorized_keys"
  fi

  case "$OS" in
    Linux)
      local svc
      svc="$(linux_ssh_service_name || true)"
      if [[ -n "$svc" ]]; then
        echo "SSHService: ${svc} ($(systemctl is-active "$svc" 2>/dev/null || echo inactive))"
      elif command -v sshd >/dev/null 2>&1; then
        echo "SSHService: sshd binary present (no systemd unit detected)"
      else
        echo "SSHService: not installed"
      fi
      if command -v loginctl >/dev/null 2>&1; then
        echo "SystemdLinger: $(loginctl show-user "$CURRENT_USER" -p Linger 2>/dev/null || echo unknown)"
      fi
      ;;
    Darwin)
      if macos_remote_login_active; then
        echo "RemoteLogin: active"
      else
        echo "RemoteLogin: inactive (enable System Settings -> General -> Sharing -> Remote Login)"
      fi
      if [[ -d "$HOME/.local/share/herdr-core/active/Herdr Core.app" ]]; then
        echo "HerdrCoreBundle: present"
      fi
      if [[ -d "/Applications/Herdr.app" ]]; then
        echo "HerdrApp: present"
      fi
      ;;
    *)
      echo "SSHService: unsupported OS ($OS)"
      ;;
  esac

  local listener
  listener="$(check_port22_listener)"
  if [[ -n "$listener" ]]; then
    echo "Port22Listener: active"
  else
    echo "Port22Listener: none detected"
  fi

  local fp
  fp="$(read_host_fingerprint || true)"
  echo "HostKeyEd25519: ${fp:-missing}"

  local hc_bin
  hc_bin="$(find_bin hc || true)"
  if [[ -n "$hc_bin" ]]; then
    echo "HerdrCore: $hc_bin ($("$hc_bin" --version 2>/dev/null || echo unknown))"
  else
    echo "HerdrCore: not found"
  fi

  if [[ -d "$HOME/.ssh" ]]; then
    echo "SSHDir: $(ls -ld "$HOME/.ssh" | awk '{print $1, $3, $4, $9}')"
  else
    echo "SSHDir: missing"
  fi
  if [[ -f "$HOME/.ssh/authorized_keys" ]]; then
    echo "AuthorizedKeys: $(ls -l "$HOME/.ssh/authorized_keys" | awk '{print $1, $3, $4, $9}')"
  else
    echo "AuthorizedKeys: missing"
  fi

  check_dflink_master || true
}

if [[ "$CHECK_ONLY" -eq 1 ]]; then
  print_diagnostics
  exit 0
fi

if [[ "$(id -u)" -eq 0 ]]; then
  echo "error: do not run this script as root; run as the normal user that owns Herdr." >&2
  exit 1
fi

case "$OS" in
  Linux|Darwin) ;;
  *)
    echo "error: unsupported OS '$OS' (expected Linux or Darwin)." >&2
    exit 1
    ;;
esac

if [[ ! -f "$PUBKEY" ]]; then
  echo "error: public key file not found: $PUBKEY" >&2
  exit 1
fi

KEY_LINE="$(tr -d '\r\n' < "$PUBKEY")"
if [[ ! "$KEY_LINE" =~ ^ssh-ed25519\ [A-Za-z0-9+/]{68}$ ]]; then
  echo "error: expected a single OpenSSH Ed25519 public key in $PUBKEY" >&2
  exit 1
fi
KEY_BLOB="${KEY_LINE#ssh-ed25519 }"

if [[ -n "$MASTER_NODE" ]]; then
  rc=0
  check_dflink_master || rc=$?
  if [[ "$rc" -eq 1 ]]; then
    echo "error: connected dflink master does not match --master-node $MASTER_NODE" >&2
    exit 1
  fi
fi

if home_is_group_or_world_writable; then
  echo "warning: $HOME is group/world-writable; sshd StrictModes may ignore ~/.ssh/authorized_keys." >&2
  echo "         fix with: chmod go-w \"$HOME\"" >&2
fi

echo "Authorize SSH public key for user '$CURRENT_USER' on $OS:"
ssh-keygen -lf "$PUBKEY"
read -r -p "Compare this fingerprint with your master PC. Type YES to continue: " ANSWER
if [[ "$ANSWER" != "YES" ]]; then
  echo "Cancelled."
  exit 0
fi

if [[ "$OS" == "Linux" ]]; then
  if ! command -v sshd >/dev/null 2>&1 && [[ ! -x /usr/sbin/sshd ]]; then
    echo "error: OpenSSH server (sshd) is not installed." >&2
    if command -v apt >/dev/null 2>&1; then
      echo "  Install with: sudo apt update && sudo apt install -y openssh-server" >&2
    elif command -v dnf >/dev/null 2>&1; then
      echo "  Install with: sudo dnf install -y openssh-server" >&2
    elif command -v pacman >/dev/null 2>&1; then
      echo "  Install with: sudo pacman -S --needed openssh" >&2
    else
      echo "  Install OpenSSH Server with your distribution package manager." >&2
    fi
    exit 1
  fi

  if [[ ! -f "$SSH_HOST_PUB" ]]; then
    echo "Generating missing SSH host keys..."
    sudo ssh-keygen -A
  fi

  SVC="$(linux_ssh_service_name || true)"
  if [[ -n "$SVC" ]]; then
    if ! systemctl is-active --quiet "$SVC"; then
      echo "Enabling and starting $SVC..."
      sudo systemctl enable --now "$SVC"
    fi
  else
    echo "warning: systemctl unit for ssh/sshd not found; ensure sshd is running." >&2
  fi

  if command -v loginctl >/dev/null 2>&1; then
    LINGER="$(loginctl show-user "$CURRENT_USER" -p Linger 2>/dev/null || true)"
    if [[ "$LINGER" != "Linger=yes" ]]; then
      echo "Enabling systemd linger for $CURRENT_USER so Herdr terminals survive logout..."
      sudo loginctl enable-linger -- "$CURRENT_USER"
    fi
  fi
else
  if ! macos_remote_login_active || [[ ! -r "$SSH_HOST_PUB" ]]; then
    echo "error: macOS Remote Login (SSH) is not active or Ed25519 host key is missing." >&2
    echo "  Enable: System Settings -> General -> Sharing -> Remote Login (allow '$CURRENT_USER')," >&2
    echo "  then re-run: bash setup-unix.sh${MASTER_NODE:+ --master-node $MASTER_NODE}" >&2
    exit 1
  fi
fi

mkdir -p "$HOME/.ssh"
chmod 700 "$HOME/.ssh"
touch "$HOME/.ssh/authorized_keys"
chmod 600 "$HOME/.ssh/authorized_keys"

if grep -qF "$KEY_BLOB" "$HOME/.ssh/authorized_keys"; then
  echo "Public key already present in ~/.ssh/authorized_keys (unchanged)."
else
  if [[ "$RESTRICT_KEY" -eq 1 ]]; then
    ENTRY="no-agent-forwarding,no-port-forwarding,no-X11-forwarding ${KEY_LINE} herdr-dflink"
  else
    ENTRY="${KEY_LINE} herdr-dflink"
  fi
  printf '%s\n' "$ENTRY" >> "$HOME/.ssh/authorized_keys"
  echo "Added restricted public key to ~/.ssh/authorized_keys."
fi

HC_BIN="$(find_bin hc || true)"
if [[ -z "$HC_BIN" ]]; then
  if [[ "$INSTALL_HERDR" -eq 1 ]]; then
    echo "Installing herdr-core..."
    curl -fsSL https://releases.herdr.dev/core/install.sh | sh
    HC_BIN="$(find_bin hc || true)"
  else
    echo "note: herdr-core (hc) was not found yet."
    echo "  Install it manually with: curl -fsSL https://releases.herdr.dev/core/install.sh | sh"
    echo "  Or pass --install during 'dflink_machine.py add'."
  fi
fi

HOST_FP="$(read_host_fingerprint || true)"
echo
echo "Setup complete."
echo "  Account (--user): $CURRENT_USER"
echo "  Ed25519 host fingerprint: ${HOST_FP:-unknown}"
if [[ -n "$HC_BIN" ]]; then
  echo "  Herdr Core: $HC_BIN ($("$HC_BIN" --version 2>/dev/null || echo unknown))"
fi
if [[ -n "$HOST_FP" ]]; then
  echo "Run on your master PC (replace <peer> with this machine's dflink name or node ID):"
  echo "  python scripts/dflink_machine.py add <peer> --user '${CURRENT_USER}' --name slave --host-fingerprint '${HOST_FP}'"
fi
