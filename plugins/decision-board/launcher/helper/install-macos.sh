#!/usr/bin/env bash
# Registers the board-launcher:// scheme for the current macOS user.
# Read it before you run it.
# It builds a small AppleScript application in ~/Applications that receives the URL and
# passes it to the helper, copies the helper to your home folder and, if you have none,
# creates a configuration file from the example.
#   bash install-macos.sh [--dry-run]
# When the script created the configuration from the example in this run, it opens the test link
# board-launcher://term/home. An iTerm tab in your home folder is the expected result. tmux is
# not necessary. When a configuration was there before, the script opens no link, because the
# link can start a command of that configuration. It prints the command for the test.
# The script prints one report line.
# The report line and the lines after it name each entry with a missing folder or an absent program.
set -euo pipefail

dry=0
[ "${1:-}" = "--dry-run" ] && dry=1
here="$(cd "$(dirname "$0")" && pwd)"
dest="$HOME/Library/Application Support/board-launcher"
config="${XDG_CONFIG_HOME:-$HOME/.config}/board-launcher/config.json"
state="${XDG_STATE_HOME:-$HOME/.local/state}/board-launcher"
app="$HOME/Applications/Board Launcher.app"
python="/usr/bin/python3"

fail() { echo "install-macos: $*" >&2; exit 1; }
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

[ "$(uname)" = "Darwin" ] || { echo "install-macos: this script is for macOS" >&2; exit 1; }
# The application names the system Python by its full path, never a Python from PATH.
{ [ -f "$python" ] && [ -x "$python" ]; } || { echo "install-macos: $python is absent or not executable" >&2; exit 1; }
# Without the Command Line Tools, /usr/bin/python3 is a stub that shows an install offer on each click.
xcode-select -p >/dev/null 2>&1 || { echo "install-macos: /usr/bin/python3 needs the Command Line Tools. Run: xcode-select --install" >&2; exit 1; }
echo "Helper:        $dest/board_launcher.py"
echo "Configuration: $config$([ -e "$config" ] && echo ' (exists, not changed)')"
echo "State folder:  $state (mode 700)"
echo "Application:   $app"
[ "$dry" = 1 ] && { echo "Dry run: nothing changed."; exit 0; }

private_folder "$dest"
# The helper keeps its log and its marks in this folder. A folder that was there before gets mode 700 too.
private_folder "$state"
(umask 077 && mkdir -p "$(dirname "$config")")
mkdir -p "$HOME/Applications"
put 755 "$dest/board_launcher.py" < "$here/board_launcher.py"
created=0
[ -e "$config" ] || { put 600 "$config" < "$here/config.example.json"; created=1; }

# The application quotes the URL with "quoted form of" before the shell sees it.
# The helper then accepts the URL only if it is board-launcher://<action>/<name>.
# -I is the isolated mode of Python: no module comes from the folder of the helper or from PYTHONPATH.
# A path goes into an AppleScript text, where a backslash and a double quote need a backslash before them.
as_text() { printf '%s' "$1" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g'; }
# The script file is in a folder of its own, and the folder goes when this script ends.
tmp="$(mktemp -d -t board-launcher)"
trap 'rm -rf "$tmp"' EXIT
script="$tmp/handler.applescript"
cat > "$script" <<APPLESCRIPT
on open location theURL
  do shell script quoted form of "$(as_text "$python")" & " -I " & quoted form of "$(as_text "$dest/board_launcher.py")" & " " & quoted form of theURL & " >/dev/null 2>&1 &"
end open location
APPLESCRIPT
rm -rf "$app"
osacompile -o "$app" "$script"

plist="$app/Contents/Info.plist"
buddy=/usr/libexec/PlistBuddy
"$buddy" -c "Add :CFBundleIdentifier string local.board-launcher" "$plist" 2>/dev/null || "$buddy" -c "Set :CFBundleIdentifier local.board-launcher" "$plist"
"$buddy" -c "Add :LSUIElement bool true" "$plist" 2>/dev/null || true
"$buddy" -c "Add :CFBundleURLTypes array" "$plist"
"$buddy" -c "Add :CFBundleURLTypes:0 dict" "$plist"
"$buddy" -c "Add :CFBundleURLTypes:0:CFBundleURLName string Board Launcher" "$plist"
"$buddy" -c "Add :CFBundleURLTypes:0:CFBundleURLSchemes array" "$plist"
"$buddy" -c "Add :CFBundleURLTypes:0:CFBundleURLSchemes:0 string board-launcher" "$plist"
codesign --force --sign - "$app"
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$app"
# The test link uses a name that the installed configuration has. The helper prints it.
if ! link="$("$python" -I "$dest/board_launcher.py" --test-link 2>/dev/null)"; then
  echo "Installed. The configuration has an error, so no test link opens. Correct $config, then run this script again."
elif [ -z "$link" ]; then
  echo "Installed. Your configuration has no entry, so no test link opens. Add an entry to $config, for example \"term\": {\"home\": {\"cwd\": \"~\"}}."
elif [ "$created" = 1 ]; then
  # Only the example configuration, which this run created, is opened without a question.
  echo "Installed. Opening the test link $link ..."
  open "$link" || echo "install-macos: the system did not accept the link"
  sleep 6
  echo "Did an iTerm tab open for $link?"
else
  echo "Installed. Your configuration was there before this run, so the script opens no link."
  echo "Test it: open \"$link\""
  echo "Then check that an iTerm tab opened for $link."
fi
"$python" -I "$dest/board_launcher.py" --report
# What each entry runs. A line for each entry that cannot open yet follows.
echo "Your configuration allows these entries. Read what each entry runs:"
# The check ends with status 0 when it has notes only: a missing folder, an absent program.
# It ends with status 1 for a broken configuration or a file that is not safe.
broken=0
"$python" -I "$dest/board_launcher.py" --check || broken=1
if [ "$broken" = 1 ]; then
  echo "install-macos: the helper is installed, but the check found a broken configuration or a file that is not safe. A line above names it. Correct it, then run: $python -I \"$dest/board_launcher.py\" --check" >&2
  exit 1
fi
