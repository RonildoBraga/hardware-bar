#!/bin/bash
# Start the hardware bar at login on macOS, or stop doing so.
#
# This writes a per-user LaunchAgent, which launchd reads at the next login. It
# never loads or unloads the agent, so a bar that is running now is left alone
# (a second launch would close it). No sudo needed.
#
# There is no KeepAlive on purpose: Exit in the bar's menu should close it until
# the next login. Re-run this after moving the project folder.
#
# Usage:
#   ./scripts/install/install-bar-autostart.sh
#   ./scripts/install/install-bar-autostart.sh --ct
#   ./scripts/install/install-bar-autostart.sh --ct-startup
#   ./scripts/install/install-bar-autostart.sh --uninstall
set -euo pipefail

LABEL="com.ronildo.hardware-bar.bar"
PLIST="${HOME}/Library/LaunchAgents/${LABEL}.plist"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PYTHON="${ROOT}/.venv/bin/python"
LOG="/tmp/hardware-bar-launch.log"   # same file as launchers/mac/run.command

if [[ "${EUID}" -eq 0 ]]; then
  echo "Run this without sudo: it installs for the current user." >&2
  exit 1
fi

if (( $# > 1 )); then
  echo "Choose one login option." >&2
  exit 2
fi
case "${1:-}" in
  ""|--ct|--ct-startup) ;;
  -u|--uninstall)
    rm -f "${PLIST}"
    echo "The bar will no longer start at login."
    exit 0
    ;;
  *)
    echo "Usage: $0 [--ct|--ct-startup|--uninstall]" >&2
    exit 2
    ;;
esac

if [[ ! -x "${PYTHON}" ]]; then
  echo "Python not found at ${PYTHON}" >&2
  echo "Create it first: python3.13 -m venv .venv && .venv/bin/pip install -r requirements.txt" >&2
  exit 1
fi

mkdir -p "$(dirname "${PLIST}")"
# plistlib escapes characters such as & in the project path.
"${PYTHON}" -I - "${PLIST}" "${LABEL}" "${PYTHON}" "${ROOT}" "${LOG}" "${1:-}" <<'PY'
import plistlib
import sys

path, label, python, root, log, mode = sys.argv[1:]
args = [python, "-m", "bar"]
if mode:
    args.append(mode)
with open(path, "wb") as f:
    plistlib.dump({
        "Label": label,
        "ProgramArguments": args,
        "WorkingDirectory": root,
        "RunAtLoad": True,
        "ProcessType": "Interactive",
        "StandardOutPath": log,
        "StandardErrorPath": log,
    }, f)
PY

echo "Installed: ${PLIST}"
echo "The bar will start at your next login."
