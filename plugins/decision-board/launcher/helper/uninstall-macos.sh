#!/usr/bin/env bash
# Removes the Board Launcher application and the copied helper.
# It also removes the log and the other state files. It keeps your configuration file.
# Its last lines name what stays on the Mac and how to remove each item.
set -euo pipefail
app="$HOME/Applications/Board Launcher.app"
dest="$HOME/Library/Application Support/board-launcher"
lsregister=/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister
[ -d "$app" ] && { "$lsregister" -u "$app" || true; rm -rf "$app"; echo "Removed $app"; }
rm -f "$dest/board_launcher.py"
rmdir "$dest" 2>/dev/null || true
state="${XDG_STATE_HOME:-$HOME/.local/state}/board-launcher"
rm -f "$state/log" "$state/log.1" "$state/last" "$state"/last.* "$state"/ask.* "$state"/declined.* "$state/note" "$state/lock" "$state/asking"
rmdir "$state" 2>/dev/null || true
echo "Removed the helper and its state files. The configuration file stays: ${XDG_CONFIG_HOME:-$HOME/.config}/board-launcher/config.json"
echo "Chrome keeps your \"Always allow\" choice for board-launcher links. This script cannot remove it."
echo "The choice is active again after a new install. To remove it in Chrome: Delete browsing data,"
echo "All time, Cookies and other site data. That removes the choice for every site and signs you out of sites."
echo "macOS keeps the permission of Board Launcher to control iTerm. To remove it: tccutil reset AppleEvents local.board-launcher"
