#!/usr/bin/env bash
# test-ops-boot-rc.sh: test the Remote Control check of boot/ops-boot.sh against a fake tmux.
# No tmux server, no Claude and no network. A fake "tmux" and a fake "sleep" come first on
# PATH. The fake sleep adds its argument to a counter, so the test also checks the time bound.
# Run: bash plugins/session-operator/tests/test-ops-boot-rc.sh
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
boot="$here/../boot/ops-boot.sh"
work="$(mktemp -d "${TMPDIR:-/tmp}/ops-boot-rc.XXXXXX")"
trap 'rm -rf "$work"' EXIT
bin="$work/bin"
mkdir -p "$bin"

cat >"$bin/tmux" <<'EOF'
#!/usr/bin/env bash
F="$FAKE"
if [ "$1" = "-L" ]; then shift 2; fi
cmd="$1"; shift
case "$cmd" in
  list-sessions|has-session|new-session) exit 0 ;;
  display-message) if [ -f "$F/running" ]; then echo claude; else echo bash; fi ;;
  capture-pane)
    if [ -f "$F/rc-sent" ]; then
      cat "$F/after"
    else
      n=$(( $(cat "$F/n" 2>/dev/null || echo 0) + 1 )); echo "$n" >"$F/n"
      f="$F/start.$n"
      [ -f "$f" ] || f="$(ls "$F"/start.* | sort -t. -k2 -n | tail -n 1)"
      cat "$f"
    fi
    typed="$(cat "$F/typed" 2>/dev/null || true)"
    if [ -n "$typed" ]; then printf '❯ %s\n' "$typed"; fi
    ;;
  send-keys)
    shift 2
    printf '%s\n' "$*" >>"$F/keys"
    case "$1" in
      -l) if [ -f "$F/lose" ] && [ "$2" = /remote-control ]; then printf '%s' "${2:3}" >"$F/typed"; else printf '%s' "$2" >"$F/typed"; fi ;;
      C-u) : >"$F/typed" ;;
      Enter)
        typed="$(cat "$F/typed" 2>/dev/null || true)"
        case "$typed" in
          claude\ *) touch "$F/running" ;;
          /remote-control) touch "$F/rc-sent" ;;
        esac
        : >"$F/typed" ;;
    esac
    ;;
esac
exit 0
EOF
cat >"$bin/sleep" <<'EOF'
#!/usr/bin/env bash
echo "$1" >>"$FAKE/slept"
EOF
chmod +x "$bin/tmux" "$bin/sleep"

idle() { printf '%s\n' "$1" '────' '❯ ' '────' "  Haiku 5.5 | low effort · $2"; }
busy() { printf '%s\n' '✻ Working… (3s · esc to interrupt)' '────' '❯ ' '────' "  Haiku 5.5 | low effort · $1"; }
failed_idle="$(idle 'Remote Control disconnected · Session creation failed' '/rc failed')"
active_idle="$(idle 'Remote Control disconnected · Session creation failed' '/remote-control is active')"

pass=0; fail=0
# run NAME: run ops-boot.sh against the frames in $FAKE. EXPECT_LOG is a pattern that the
# output must hold, EXPECT_RC the number of times /remote-control may be typed.
run() {
  local name="$1" out sends slept
  out="$(PATH="$bin:$PATH" OPS_CONF=/nonexistent OPS_DIR="$work" CLAUDE_CONFIG_DIR="$work/cc" \
    OPS_TRUST=0 OPS_PROMPT_FILE='' bash "$boot" 2>&1)" || { echo "FAIL $name: exit $?"; echo "$out"; fail=$((fail + 1)); return; }
  sends="$(grep -cx -- '-l /remote-control' "$FAKE/keys" || true)"
  slept="$(awk '{s += $1} END {print s + 0}' "$FAKE/slept")"
  if grep -q -- "$EXPECT_LOG" <<<"$out" && [ "$sends" = "$EXPECT_RC" ] && awk -v s="$slept" 'BEGIN {exit !(s <= 70)}'; then
    echo "ok   $name (sends $sends, ${slept}s)"; pass=$((pass + 1))
  else
    echo "FAIL $name: sends $sends (want $EXPECT_RC), slept ${slept}s"; echo "$out"; fail=$((fail + 1))
  fi
}
fresh() { FAKE="$work/fake-$1"; rm -rf "$FAKE"; mkdir -p "$FAKE"; : >"$FAKE/keys"; : >"$FAKE/slept"; export FAKE; }

fresh connects
printf '%s\n' '  Claude Code' >"$FAKE/start.1"
printf '%s\n' "$failed_idle" >"$FAKE/start.2"
printf '%s\n' "$active_idle" >"$FAKE/after"
EXPECT_LOG='connected after /remote-control' EXPECT_RC=1 run connects

fresh still-fails
printf '%s\n' "$failed_idle" >"$FAKE/start.1"
printf '%s\n' "$failed_idle" >"$FAKE/after"
EXPECT_LOG='still fails after one /remote-control' EXPECT_RC=1 run still-fails

fresh already-active
idle '' '/remote-control is active' >"$FAKE/start.1"
EXPECT_LOG='Remote Control is active' EXPECT_RC=0 run already-active

fresh no-state
idle '' '' >"$FAKE/start.1"
EXPECT_LOG='no Remote Control state' EXPECT_RC=0 run no-state

fresh busy-then-idle
busy '/rc failed' >"$FAKE/start.1"
busy '/rc failed' >"$FAKE/start.2"
printf '%s\n' "$failed_idle" >"$FAKE/start.3"
printf '%s\n' "$active_idle" >"$FAKE/after"
EXPECT_LOG='connected after /remote-control' EXPECT_RC=1 run busy-then-idle

fresh busy-forever
busy '/rc failed' >"$FAKE/start.1"
EXPECT_LOG='not idle' EXPECT_RC=0 run busy-forever

fresh user-typing
idle 'Remote Control disconnected' '/rc failed' | sed 's/^❯ $/❯ half a sentence/' >"$FAKE/start.1"
EXPECT_LOG='input line holds text' EXPECT_RC=0 run user-typing

fresh lost-characters
printf '%s\n' "$failed_idle" >"$FAKE/start.1"
touch "$FAKE/lose"
EXPECT_LOG='did not show /remote-control' EXPECT_RC=1 run lost-characters
if ! grep -qx 'C-u' "$FAKE/keys" || [ "$(tail -n 1 "$FAKE/keys")" = "Enter" ]; then
  echo "FAIL lost-characters: input line not cleared, or Enter sent"; fail=$((fail + 1))
fi

fresh disabled
printf '%s\n' "$failed_idle" >"$FAKE/start.1"
OPS_RC=0 EXPECT_LOG='Claude runs in session' EXPECT_RC=0 run disabled
if [ -e "$FAKE/rc-sent" ] || grep -qx -- '-l /remote-control' "$FAKE/keys"; then
  echo "FAIL disabled: /remote-control sent"; fail=$((fail + 1))
fi

echo "passed $pass, failed $fail"
[ "$fail" = 0 ]
