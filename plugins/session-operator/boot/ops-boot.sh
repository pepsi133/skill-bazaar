#!/usr/bin/env bash
# ops-boot.sh: start or resume the master ops session in tmux. Safe to run twice.
#
# The master ops session is one Claude Code session with code mode on (the default in
# settings.json) and Remote Control on. From it, the operator resumes the other sessions by hand.
#
# Order of work:
#   1. Make sure that a tmux server runs. If none runs, start one in its own systemd
#      scope, so that no service and no Claude process owns it.
#   2. If the ops tmux session exists and Claude runs in it, stop: nothing to do.
#   3. Find the newest transcript whose title is OPS_NAME, and resume it by ID.
#      If none exists, start a new session with that name and the first prompt.
#   4. Make sure that Claude runs in the pane, or exit with an error.
#   5. If the pane shows that Remote Control failed, send /remote-control once by itself,
#      and check that it connected. Never more than once.
#
# Configuration: ~/.config/session-operator/ops.env (see ops.env.example).
set -euo pipefail

CONF="${OPS_CONF:-${XDG_CONFIG_HOME:-$HOME/.config}/session-operator/ops.env}"
# shellcheck disable=SC1090
if [ -f "$CONF" ]; then . "$CONF"; fi

OPS_NAME="${OPS_NAME:-ops}"
OPS_DIR="${OPS_DIR:-$HOME/repos}"
OPS_MODEL="${OPS_MODEL:-claude-haiku-5-5}"
OPS_EFFORT="${OPS_EFFORT:-low}"
OPS_FLAGS="${OPS_FLAGS:---dangerously-skip-permissions}"
OPS_PROMPT_FILE="${OPS_PROMPT_FILE:-}"
OPS_WAIT="${OPS_WAIT:-20}"
OPS_RC="${OPS_RC:-1}"
OPS_RC_WAIT="${OPS_RC_WAIT:-20}"
CLAUDE_PROJECTS="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/projects"
# A tmux socket name for tests. Empty means the default server.
TMUX_SOCKET="${TMUX_SOCKET:-}"

log() { printf 'ops-boot: %s\n' "$*"; }
die() { printf 'ops-boot: ERROR: %s\n' "$*" >&2; exit 1; }
tm() { if [ -n "$TMUX_SOCKET" ]; then tmux -L "$TMUX_SOCKET" "$@"; else tmux "$@"; fi; }

command -v tmux >/dev/null || die "tmux is not installed"
[ -d "$OPS_DIR" ] || die "OPS_DIR does not exist: $OPS_DIR"

# 1. tmux server, independent of this script and of any service.
if ! tm list-sessions >/dev/null 2>&1; then
  if command -v systemd-run >/dev/null && systemctl --user show-environment >/dev/null 2>&1; then
    log "no tmux server: starting one in its own systemd scope"
    sock=()
    if [ -n "$TMUX_SOCKET" ]; then sock=(-L "$TMUX_SOCKET"); fi
    systemd-run --user --scope --collect --quiet \
      --unit="tmux-server-$(date +%s)" --description="tmux server (session-operator)" \
      tmux "${sock[@]}" new-session -d -s "$OPS_NAME" -c "$OPS_DIR"
  else
    log "no tmux server and no systemd user manager: starting tmux directly"
    tm new-session -d -s "$OPS_NAME" -c "$OPS_DIR"
  fi
fi

# 2. The ops tmux session.
if tm has-session -t "=$OPS_NAME" 2>/dev/null; then
  # A new pane shows "tmux" for a moment, until its shell starts.
  for _ in $(seq 10); do
    cmd="$(tm display-message -p -t "=$OPS_NAME:" '#{pane_current_command}')"
    [ "$cmd" = "tmux" ] || break
    sleep 0.5
  done
  if [ "$cmd" = "claude" ]; then
    log "session $OPS_NAME already runs Claude: nothing to do"
    exit 0
  fi
  case "$cmd" in
    bash|zsh|sh|fish) ;;
    *) die "session $OPS_NAME runs '$cmd', not a shell. Not touching it." ;;
  esac
else
  tm new-session -d -s "$OPS_NAME" -c "$OPS_DIR"
  sleep 1
fi

# 3. Resume by transcript ID, or start new.
# Claude Code names the folder after the path, with each character that is not a letter or
# a digit changed to "-".
slug="$(printf '%s' "$OPS_DIR" | sed 's#[^A-Za-z0-9]#-#g')"
tdir="$CLAUDE_PROJECTS/$slug"
sid=""
if [ -d "$tdir" ]; then
  # Newest file first. The last title in a file is its current title.
  while IFS= read -r f; do
    last="$(grep -oE '"customTitle":"[^"]*"' "$f" | tail -n 1 || true)"
    if [ "$last" = "\"customTitle\":\"$OPS_NAME\"" ]; then
      sid="$(basename "$f" .jsonl)"
      break
    fi
  done < <(ls -t "$tdir"/*.jsonl 2>/dev/null || true)
fi

base="claude --model $(printf %q "$OPS_MODEL") --effort $(printf %q "$OPS_EFFORT") $OPS_FLAGS --remote-control $(printf %q "$OPS_NAME")"
if [ -n "$sid" ]; then
  log "resuming $OPS_NAME from transcript $sid"
  line="$base --resume $sid"
else
  log "no transcript titled $OPS_NAME in $tdir: starting a new session"
  line="$base -n $(printf %q "$OPS_NAME")"
  if [ -n "$OPS_PROMPT_FILE" ]; then
    [ -r "$OPS_PROMPT_FILE" ] || die "OPS_PROMPT_FILE is not readable: $OPS_PROMPT_FILE"
    line="$line $(printf %q "$(cat "$OPS_PROMPT_FILE")")"
  fi
fi

# Send the text as literal keys, then Enter on its own, so that it is not taken as a paste.
tm send-keys -t "=$OPS_NAME:" -l "$line"
sleep 0.5
tm send-keys -t "=$OPS_NAME:" Enter

# The folder-trust prompt blocks the session and Remote Control until someone answers it.
# OPS_DIR is the operator's own folder, so answer "Yes, I trust this folder".
# OPS_TRUST=0 turns this off.
answer_trust() {
  [ "${OPS_TRUST:-1}" = "1" ] || return 0
  for _ in $(seq 10); do
    if grep -q 'Yes, I trust this folder' <<<"$(tm capture-pane -p -t "=$OPS_NAME:")"; then
      log "folder-trust prompt open: answering Yes for $OPS_DIR"
      tm send-keys -t "=$OPS_NAME:" Down
      sleep 0.5
      tm send-keys -t "=$OPS_NAME:" Enter
      sleep 2
      if grep -q 'Yes, I trust this folder' <<<"$(tm capture-pane -p -t "=$OPS_NAME:")"; then
        log "WARNING: the folder-trust prompt is still open in $OPS_NAME. Answer it in the pane."
      fi
      return 0
    fi
    sleep 1
  done
}

# 5. Remote Control. A new start can fail to create the Remote Control session. The pane then
# shows "/rc failed" or "Remote Control disconnected". Sending /remote-control once by itself
# connects it. The script sends it at most once, waits at most 2 x OPS_RC_WAIT seconds, and
# never fails the boot over it. OPS_RC=0 turns this off.
pane() { tm capture-pane -p -t "=$OPS_NAME:"; }
# The text on the input line after the prompt marker. Empty when the line is empty.
input_text() {
  { grep '❯' <<<"$1" || true; } | tail -n 1 |
    sed -e 's/^.*❯//' -e 's/│//g' -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//'
}
rc_state() {
  case "$1" in
    *'/remote-control is active'*) echo active ;;
    *'/rc failed'*|*'Remote Control disconnected'*) echo failed ;;
    *) echo unknown ;;
  esac
}
is_busy() { grep -qE 'esc to interrupt|…[[:space:]]*\([0-9]+s' <<<"$1"; }
has_prompt() { case "$1" in *'❯'*) return 0 ;; *) return 1 ;; esac; }

check_rc() {
  [ "$OPS_RC" = "1" ] || return 0
  local p st=unknown
  p="$(pane)"
  case "$p" in
    *'Yes, I trust this folder'*)
      log "Remote Control not checked: the folder-trust prompt is open"
      return 0 ;;
  esac
  # Wait for the prompt and a Remote Control state. Send only when the session is idle.
  for _ in $(seq "$OPS_RC_WAIT"); do
    p="$(pane)"
    st="$(rc_state "$p")"
    if [ "$st" = active ]; then
      log "Remote Control is active"
      return 0
    fi
    if [ "$st" = failed ] && has_prompt "$p" && ! is_busy "$p"; then break; fi
    sleep 1
  done
  if [ "$st" = unknown ]; then
    log "WARNING: no Remote Control state in the pane after ${OPS_RC_WAIT}s. Read the pane."
    return 0
  fi
  if ! has_prompt "$p" || is_busy "$p"; then
    log "WARNING: Remote Control failed, and the session is not idle. Send /remote-control in $OPS_NAME by hand."
    return 0
  fi
  # Do not type over text on the input line. Read it once more after a pause.
  if [ -n "$(input_text "$p")" ]; then
    sleep 3
    p="$(pane)"
    if [ -n "$(input_text "$p")" ]; then
      log "WARNING: Remote Control failed, and the input line holds text. Not sending. Send /remote-control in $OPS_NAME by hand."
      return 0
    fi
  fi
  log "Remote Control failed: sending /remote-control once"
  tm send-keys -t "=$OPS_NAME:" -l "/remote-control"
  sleep 0.5
  if [ "$(input_text "$(pane)")" != "/remote-control" ]; then
    tm send-keys -t "=$OPS_NAME:" C-u
    log "WARNING: the input line did not show /remote-control. Cleared it, not sent. Send /remote-control in $OPS_NAME by hand."
    return 0
  fi
  tm send-keys -t "=$OPS_NAME:" Enter
  for _ in $(seq "$OPS_RC_WAIT"); do
    sleep 1
    if [ "$(rc_state "$(pane)")" = active ]; then
      log "Remote Control connected after /remote-control"
      return 0
    fi
  done
  log "WARNING: Remote Control still fails after one /remote-control. Not sending it again. Tell the user, and read the pane: tmux capture-pane -p -t \"=$OPS_NAME:\""
  return 0
}

# 4. Check.
for _ in $(seq "$OPS_WAIT"); do
  sleep 1
  if [ "$(tm display-message -p -t "=$OPS_NAME:" '#{pane_current_command}')" = "claude" ]; then
    log "Claude runs in session $OPS_NAME"
    answer_trust
    check_rc
    exit 0
  fi
done
die "Claude did not start in session $OPS_NAME within ${OPS_WAIT}s. Read the pane: tmux capture-pane -p -t \"=$OPS_NAME:\""
