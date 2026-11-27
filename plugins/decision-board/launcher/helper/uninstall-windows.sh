#!/usr/bin/env bash
# Removes the board-launcher:// scheme of the current Windows user and the copied helper.
# It also removes the log and the other state files. It keeps your configuration file. Run it inside WSL.
# It cannot remove the "Always allow" choice that Chrome stored. Its last lines say how to remove it.
set -euo pipefail
dest="${XDG_DATA_HOME:-$HOME/.local/share}/board-launcher"
key='HKCU\Software\Classes\board-launcher'
reg="$(command -v reg.exe 2>/dev/null || echo /mnt/c/Windows/System32/reg.exe)"
[ -x "$reg" ] || { echo "uninstall-windows: reg.exe not found. Run this inside WSL." >&2; exit 1; }
if "$reg" query "$key" >/dev/null 2>&1; then
  "$reg" delete "$key" /f >/dev/null
  echo "Removed the registry key $key"
else
  echo "No registry key $key"
fi
rm -f "$dest/board_launcher.py" "$dest/install.json"
rmdir "$dest" 2>/dev/null || true
state="${XDG_STATE_HOME:-$HOME/.local/state}/board-launcher"
rm -f "$state/log" "$state/log.1" "$state/last" "$state"/last.* "$state"/ask.* "$state"/declined.* "$state/note" "$state/lock" "$state/asking"
rmdir "$state" 2>/dev/null || true
echo "Removed the helper and its state files. The configuration file stays: ${XDG_CONFIG_HOME:-$HOME/.config}/board-launcher/config.json"
echo "Chrome keeps your \"Always allow\" choice for board-launcher links. This script cannot remove it."
echo "The choice is active again after a new install. To remove it in Chrome: Delete browsing data,"
echo "All time, Cookies and other site data. That removes the choice for every site and signs you out of sites."
