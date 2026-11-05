#!/bin/bash
# Install (or remove) the privileged powermetrics sampler as a LaunchDaemon.
#
# This is the macOS analogue of scripts/install/register-lhm-task.bat: it grants
# the bar the GPU%/power data Apple gates behind root, by running a tiny stdlib
# sampler (macos/powermetrics_daemon.py) as root at boot and writing samples to
# /tmp/hardware-bar-powermetrics.json, which the user-level bar reads.
#
# The daemon runs from a root-owned copy, never from this repo: a root process
# running a file the user can edit hands root to anything running as that user.
# Re-run this installer after changing macos/powermetrics_daemon.py.
#
# Temperatures and fan RPM do NOT need this — the bar reads those without
# privileges. Install this only if you also want GPU load and CPU/GPU power.
#
# Usage:
#   sudo ./scripts/install/install-powermetrics-daemon.sh
#   sudo ./scripts/install/install-powermetrics-daemon.sh --uninstall
set -euo pipefail
umask 022

LABEL="com.ronildo.hardware-bar.powermetrics"
PLIST="/Library/LaunchDaemons/${LABEL}.plist"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
SOURCE="${ROOT}/macos/powermetrics_daemon.py"
INSTALL_DIR="/usr/local/libexec/hardware-bar"
DAEMON="${INSTALL_DIR}/powermetrics_daemon.py"
LOG="/var/log/hardware-bar-powermetrics-daemon.log"
OUT_FILE="/tmp/hardware-bar-powermetrics.json"
PYTHON="/usr/bin/python3"   # system python: stdlib-only daemon, no venv needed

if [[ "${EUID}" -ne 0 ]]; then
  echo "This installer must run as root. Re-run with: sudo $0 $*" >&2
  exit 1
fi

# bootout can return while the old job is still exiting, and bootstrap then fails
# with "5: Input/output error", so wait until launchd has really dropped it.
stop_service() {
  launchctl bootout "system/${LABEL}" 2>/dev/null || true
  for _ in {1..30}; do
    launchctl print "system/${LABEL}" >/dev/null 2>&1 || return 0
    sleep 1
  done
  echo "${LABEL} was still running after 30 seconds." >&2
  exit 1
}

# launchctl can succeed for a job that never works, so judge by a real sample.
wait_for_sample() {
  for _ in {1..30}; do
    [[ "${OUT_FILE}" -nt "${PLIST}" ]] && return 0
    sleep 1
  done
  echo "No new sample after 30 seconds. Check ${LOG}." >&2
  exit 1
}

uninstall() {
  echo "Removing ${LABEL}..."
  stop_service
  rm -f "${PLIST}" "${DAEMON}" "${LOG}"
  rmdir "${INSTALL_DIR}" 2>/dev/null || true
  rm -f "${OUT_FILE}"
  echo "Uninstalled."
}

# The copy is only safe if nothing but root can replace it or any folder above it.
assert_root_only() {
  local dir="$1"
  while :; do
    if [[ "$(stat -f '%Su' "${dir}")" != "root" || -n "$(find "${dir}" -maxdepth 0 -perm +022)" ]]; then
      echo "Refusing to install: ${dir} must be owned by root and writable only by root." >&2
      exit 1
    fi
    [[ "${dir}" == "/" ]] && return 0
    dir="$(dirname "${dir}")"
  done
}

if [[ "${1:-}" == "--uninstall" || "${1:-}" == "-u" ]]; then
  uninstall
  exit 0
fi

if [[ ! -f "${SOURCE}" ]]; then
  echo "Daemon not found at ${SOURCE}" >&2
  exit 1
fi

echo "Installing ${LABEL}"
echo "  python : ${PYTHON}"
echo "  daemon : ${DAEMON}"
echo "  log    : ${LOG}"

install -d -o root -g wheel -m 755 "${INSTALL_DIR}"
assert_root_only "${INSTALL_DIR}"

# Stop first, so the old daemon can't write a sample that passes for the new one's.
stop_service
install -o root -g wheel -m 555 "${SOURCE}" "${DAEMON}"

# -I: ignore PYTHON* env vars, user site-packages and the script's directory.
# The log lives in /var/log because launchd opens it as root.
cat > "${PLIST}" <<PLIST_EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>${LABEL}</string>
    <key>ProgramArguments</key>
    <array>
        <string>${PYTHON}</string>
        <string>-I</string>
        <string>${DAEMON}</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>StandardOutPath</key>
    <string>${LOG}</string>
    <key>StandardErrorPath</key>
    <string>${LOG}</string>
    <key>ProcessType</key>
    <string>Background</string>
</dict>
</plist>
PLIST_EOF

chown root:wheel "${PLIST}"
chmod 644 "${PLIST}"

launchctl bootstrap system "${PLIST}"
wait_for_sample

echo
echo "Installed and started. Verify with:"
echo "  cat /tmp/hardware-bar-powermetrics.json   # should show gpu_pct / power within ~2s"
echo "  sudo ${PYTHON} -I ${DAEMON} --dump        # inspect raw powermetrics keys"
echo
echo "The bar picks up GPU%/power automatically on its next tick."
