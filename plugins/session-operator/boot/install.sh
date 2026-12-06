#!/usr/bin/env bash
# install.sh: install the ops boot unit for the current user. Safe to run twice.
# It does not start the ops session. It does not run sudo.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
share="$HOME/.local/share/session-operator"
conf="${XDG_CONFIG_HOME:-$HOME/.config}/session-operator"
units="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"

mkdir -p "$share" "$conf" "$units"
install -m 0755 "$here/ops-boot.sh" "$share/ops-boot.sh"
install -m 0644 "$here/claude-ops-boot.service" "$units/claude-ops-boot.service"
[ -f "$conf/ops.env" ] || install -m 0644 "$here/ops.env.example" "$conf/ops.env"
[ -f "$conf/ops-prompt.txt" ] || install -m 0644 "$here/ops-prompt.example.txt" "$conf/ops-prompt.txt"

systemctl --user daemon-reload
systemctl --user enable claude-ops-boot.service

echo "Installed. Next steps:"
echo "  1. Edit $conf/ops.env (name, folder, model)."
echo "  2. Keep user services alive without a login: sudo loginctl enable-linger $USER"
echo "  3. Start it now, or let the next WSL start do it: systemctl --user start claude-ops-boot.service"
echo "  4. Read the result: journalctl --user -u claude-ops-boot.service -n 20"
