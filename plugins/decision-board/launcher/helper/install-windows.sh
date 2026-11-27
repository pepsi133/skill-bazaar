#!/usr/bin/env bash
# Registers the board-launcher:// scheme for the current Windows user. Run it inside WSL.
# It writes one registry key under HKCU, copies the helper to your home folder and, if you
# have none, creates a configuration file from the example. It needs no administrator rights.
#   bash install-windows.sh [--dry-run]     --dry-run prints the changes and makes none
#   BOARD_LAUNCHER_PLAIN_WSL=1 bash install-windows.sh     registers wsl.exe without conhost.exe --headless in front
set -euo pipefail

dry=0
[ "${1:-}" = "--dry-run" ] && dry=1
here="$(cd "$(dirname "$0")" && pwd)"
dest="${XDG_DATA_HOME:-$HOME/.local/share}/board-launcher"
config="${XDG_CONFIG_HOME:-$HOME/.config}/board-launcher/config.json"
state="${XDG_STATE_HOME:-$HOME/.local/state}/board-launcher"
key='HKCU\Software\Classes\board-launcher'

fail() { echo "install-windows: $*" >&2; exit 1; }
# Makes a folder that only this user can use, before a file goes into it. A link in its place is refused.
private_folder() {
  [ ! -L "$1" ] || fail "$1 is a link. Remove it, then run this script again."
  (umask 077 && mkdir -p "$1") || fail "cannot create $1"
  [ -O "$1" ] || fail "$1 belongs to a different user"
  chmod 700 "$1"
}
# Writes standard input to a file: a temporary file in the same folder, then a rename.
# A rename replaces the name and never writes through a link. A link in the place of the file is refused.
put() {
  local mode="$1" target="$2" tmp
  if [ -L "$target" ] || { [ -e "$target" ] && [ ! -f "$target" ]; }; then
    fail "$target is a link or not a regular file. Remove it, then run this script again."
  fi
  tmp="$(mktemp "$(dirname "$target")/.board-launcher.XXXXXX" 2>/dev/null)" || fail "cannot write in $(dirname "$target")"
  if cat > "$tmp" && chmod "$mode" "$tmp" && mv -f "$tmp" "$target"; then
    return 0
  fi
  rm -f "$tmp"
  fail "cannot write $target"
}
find_exe() { command -v "$1" 2>/dev/null || { [ -x "/mnt/c/Windows/System32/$1" ] && echo "/mnt/c/Windows/System32/$1"; } || fail "$1 not found. Run this inside WSL."; }

reg="$(find_exe reg.exe)"
wsl_win="$(wslpath -w "$(find_exe wsl.exe)")"
conhost_win="$(wslpath -w "$(find_exe conhost.exe)")"
# The registry command names the system Python by its full path. A virtual environment or a
# version manager that is first on PATH must not get into that command.
python=/usr/bin/python3
{ [ -f "$python" ] && [ -x "$python" ]; } || fail "$python is absent or not executable. Install the python3 package of this distribution, then run this script again."
distro="${WSL_DISTRO_NAME:-}"
if [ -z "$distro" ]; then
  root="$(wslpath -w /)"; root="${root%\\}"; distro="${root##*\\}"
fi
# The command line below goes through Windows, where quoting is not reliable.
case "$distro$python$dest" in *[!A-Za-z0-9_./-]*) fail "the distribution name or a path has a space or a special character: $distro $python $dest" ;; esac
[ -n "$distro" ] || fail "cannot find the name of this WSL distribution"

# Windows Terminal is an alias in the user's WindowsApps folder. That folder is not always on
# PATH when Windows starts the helper, so the script saves the full path beside the helper.
local_app="$(cd /mnt/c 2>/dev/null && "$(find_exe cmd.exe)" /c 'echo %LOCALAPPDATA%' 2>/dev/null | tr -d '\r')"
wt=""
[ -n "$local_app" ] && wt="$(wslpath -u "$local_app")/Microsoft/WindowsApps/wt.exe"
[ -n "$wt" ] && [ -e "$wt" ] || wt="$(command -v wt.exe 2>/dev/null || true)"
[ -n "$wt" ] || fail "Windows Terminal (wt.exe) was not found. Install Windows Terminal, then run this script again."
powershell="$(find_exe WindowsPowerShell/v1.0/powershell.exe 2>/dev/null || command -v powershell.exe 2>/dev/null || true)"
case "$wt$powershell" in *[\"\\]*) fail "a Windows path has a quote or a backslash: $wt $powershell" ;; esac

# -I is the isolated mode of Python: no module comes from the folder of the helper or from PYTHONPATH.
# wsl.exe is a console program. Windows gives a console program a console window, or a tab of the
# default terminal, for as long as it runs. conhost.exe has no window of its own, and with --headless
# it gives wsl.exe a console that has no window. It passes the words after its own to wsl.exe as they are.
# -e runs the program directly with the URL as one argument, and no shell is in between.
# Rule: never replace this command with a launcher that passes the URL through a shell, for example
# wslg.exe, wsl.exe without -e, or bash -c. A shell can run text from the URL as a command.
# BOARD_LAUNCHER_PLAIN_WSL=1 leaves out conhost.exe --headless, for a computer where a security product
# stops that start. The words from wsl.exe to the URL stay the same. A console tab then shows on each launch.
host="\"$conhost_win\" --headless "
[ "${BOARD_LAUNCHER_PLAIN_WSL:-}" = 1 ] && host=""
command="$host\"$wsl_win\" -d $distro -e $python -I $dest/board_launcher.py \"%1\""

echo "Helper:        $dest/board_launcher.py"
echo "Configuration: $config$([ -e "$config" ] && echo ' (exists, not changed)')"
echo "State folder:  $state (mode 700)"
echo "Registry key:  $key"
echo "Command:       $command"
echo "Terminal:      $wt"
[ "$dry" = 1 ] && { echo "Dry run: nothing changed."; exit 0; }

private_folder "$dest"
# The helper keeps its log and its marks in this folder. A folder that was there before gets mode 700 too.
private_folder "$state"
put 755 "$dest/board_launcher.py" < "$here/board_launcher.py"
# The helper reads this file only when no other user can write it or its folder.
printf '{"wt_path": "%s", "powershell": "%s"}\n' "$wt" "$powershell" | put 600 "$dest/install.json"
if [ ! -e "$config" ]; then
  (umask 077 && mkdir -p "$(dirname "$config")")
  put 600 "$config" < "$here/config.example.json"
fi
"$reg" add "$key" /ve /d "URL:Board Launcher" /f >/dev/null
"$reg" add "$key" /v "URL Protocol" /d "" /f >/dev/null
"$reg" add "$key\\shell\\open\\command" /ve /d "$command" /f >/dev/null
echo "Done. Edit $config, then run: $python -I $dest/board_launcher.py --check"
echo "Your configuration allows these entries. Read what each entry runs:"
# The check ends with status 0 when it has notes only: a missing folder, an absent program.
# It ends with status 1 for a broken configuration or a file that is not safe.
broken=0
"$python" -I "$dest/board_launcher.py" --check || broken=1
# The test link uses a name that the installed configuration has. The helper prints it.
if ! link="$("$python" -I "$dest/board_launcher.py" --test-link 2>/dev/null)"; then
  echo "The configuration has an error, so there is no test link. Correct $config, then run the check again."
elif [ -z "$link" ]; then
  echo "Your configuration has no entry, so there is no test link. Add an entry to $config, for example \"term\": {\"home\": {\"cwd\": \"~\"}}."
else
  echo "Test without a browser: (cd /mnt/c && cmd.exe /c start \"\" \"$link\")"
fi
if [ "$broken" = 1 ]; then
  echo "install-windows: the helper is installed, but the check found a broken configuration or a file that is not safe. A line above names it. Correct it, then run: $python -I $dest/board_launcher.py --check" >&2
  exit 1
fi
