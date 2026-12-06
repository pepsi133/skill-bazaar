#!/usr/bin/env bash
# session-watch.sh: batched state reports for Claude Code sessions in tmux.
# Made for the Monitor tool: every stdout line is one notification.
#
# Opt-in only. Nothing starts it by itself.
# - It stops after WATCH_DURATION seconds (default 3600) or at WATCH_UNTIL (epoch seconds).
# - It prints at most one line per WATCH_WINDOW seconds (default 300). The line lists every
#   session whose state changed since the last report, with its last "●" message.
# - A session that stays "working" is not reported again, so busy sessions do not cost tokens.
# - The Monitor tool stops a watch after 30 minutes. Arm it again with the WATCH_UNTIL value
#   from the first line and the same WATCH_ID. The state file keeps the last report, so the
#   second run does not repeat it.
#
# Settings (environment):
#   WATCH_SESSIONS  comma-separated tmux session names. Empty means all sessions.
#   WATCH_EXCLUDE   comma-separated names to skip. Default: the session that runs this script.
#   WATCH_ID        name of the state file. Default: "default".
set -uo pipefail

WINDOW="${WATCH_WINDOW:-300}"
DURATION="${WATCH_DURATION:-3600}"
UNTIL="${WATCH_UNTIL:-}"
ID="${WATCH_ID:-default}"
SESSIONS="${WATCH_SESSIONS:-}"
EXCLUDE="${WATCH_EXCLUDE:-}"
if [ -z "$EXCLUDE" ] && [ -n "${TMUX_PANE:-}" ]; then
  EXCLUDE="$(tmux display-message -p -t "$TMUX_PANE" '#S' 2>/dev/null || true)"
fi
STATE_DIR="${XDG_RUNTIME_DIR:-/tmp}/session-watch"
STATE="$STATE_DIR/$ID.state"
mkdir -p "$STATE_DIR"

now() { date +%s; }
hm() { date -d "@$1" +%H:%M; }
[ -n "$UNTIL" ] || UNTIL=$(( $(now) + DURATION ))

in_list() { # $1 name, $2 comma list
  local IFS=,; local x
  for x in $2; do [ "$x" = "$1" ] && return 0; done
  return 1
}

# State of one session: "<state>|<last message>".
# States: working, idle, asking (permission dialog), trust (folder-trust prompt),
# shell (Claude exited), other:<program>.
state_of() {
  local s="$1" cmd txt bottom st last
  cmd="$(tmux display-message -p -t "=$s:" '#{pane_current_command}' 2>/dev/null)" || { echo "gone|"; return; }
  case "$cmd" in
    claude) ;;
    bash|zsh|sh|fish) echo "shell|"; return ;;
    *) echo "other:$cmd|"; return ;;
  esac
  # Visible page only. The scrollback can hold secrets that a session printed earlier.
  txt="$(tmux capture-pane -p -t "=$s:" 2>/dev/null | grep -v '^[[:space:]]*$')"
  bottom="$(tail -n 14 <<<"$txt")"
  st=idle
  if grep -q 'Yes, I trust this folder' <<<"$bottom"; then st=trust
  elif grep -qE 'Do you want to|❯ 1\. Yes' <<<"$bottom"; then st=asking
  elif grep -qE '…[[:space:]]*\([0-9]+(m|s)' <<<"$bottom"; then st=working
  fi
  last="$(grep -E '^● ' <<<"$txt" | tail -n 1 | cut -c3- | tr -d '|\r' | cut -c1-140)"
  echo "$st|$last"
}

list_sessions() {
  tmux list-sessions -F '#{session_name}' 2>/dev/null | while IFS= read -r s; do
    [ -n "$EXCLUDE" ] && in_list "$s" "$EXCLUDE" && continue
    [ -n "$SESSIONS" ] && ! in_list "$s" "$SESSIONS" && continue
    printf '%s\n' "$s"
  done
}

declare -A rep=()
load_state() {
  [ -f "$STATE" ] || return 1
  local k v
  while IFS=$'\t' read -r k v; do rep["$k"]="$v"; done < "$STATE"
  return 0
}
save_state() {
  local k
  : > "$STATE.tmp"
  for k in "${!rep[@]}"; do printf '%s\t%s\n' "$k" "${rep[$k]}" >> "$STATE.tmp"; done
  mv "$STATE.tmp" "$STATE"
}

# Baseline: on the first run, report every session once. On a re-armed run, stay quiet.
if ! load_state; then
  parts=()
  while IFS= read -r s; do
    v="$(state_of "$s")"; rep["$s"]="$v"; parts+=("$s=${v%%|*}")
  done < <(list_sessions)
  save_state
  printf '[%s] watch start: %d sessions, one report per %ss at most, ends %s (WATCH_UNTIL=%s WATCH_ID=%s): %s\n' \
    "$(hm "$(now)")" "${#parts[@]}" "$WINDOW" "$(hm "$UNTIL")" "$UNTIL" "$ID" "$(IFS=';'; echo "${parts[*]}")"
fi

report() { # $1 = "final" or ""
  local changes=() s v old st ost last seen=()
  while IFS= read -r s; do
    seen+=("$s")
    v="$(state_of "$s")"; old="${rep[$s]:-new|}"
    st="${v%%|*}"; ost="${old%%|*}"; last="${v#*|}"
    [ "$v" = "$old" ] && continue
    rep["$s"]="$v"
    # Progress inside a busy session is not news.
    [ "$st" = working ] && [ "$ost" = working ] && continue
    changes+=("$s: $ost→$st${last:+ \"$last\"}")
  done < <(list_sessions)
  for s in "${!rep[@]}"; do
    in_list "$s" "$(IFS=,; echo "${seen[*]}")" && continue
    changes+=("$s: gone"); unset 'rep[$s]'
  done
  save_state
  if [ "${#changes[@]}" -gt 0 ]; then
    printf '[%s] %d update(s): %s\n' "$(hm "$(now)")" "${#changes[@]}" "$(IFS='|'; echo "${changes[*]}" | sed 's/|/ | /g')"
  elif [ "$1" = final ]; then
    printf '[%s] no changes since the last report\n' "$(hm "$(now)")"
  fi
}

while :; do
  left=$(( UNTIL - $(now) ))
  [ "$left" -le 0 ] && break
  sleep $(( left < WINDOW ? left : WINDOW ))
  [ $(( UNTIL - $(now) )) -le 0 ] && break
  report ""
done
report final
rm -f "$STATE"
printf '[%s] watch ended\n' "$(hm "$(now)")"
