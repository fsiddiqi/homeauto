#!/usr/bin/env bash
# Office Samsung TV: OFF.
# - "force": always send the discrete OFF key (manual use).
# - "ensure" (18:00 cron): act only if a daily wall-art or birthday run wrote
#   today's TV-on marker. Stops the 08:00 YouTube player before powering off.
#   Discrete KEY_POWEROFF cannot turn an already-off TV back on.
set -u
BASE_DIR="$(cd "$(dirname "$0")" && pwd)"
MODE="${1:-force}"
MARKER="/home/fs/.tv_on_$(date +%F)"
STOP_FILE="/home/fs/.office_tv_daily.stop"
PID_FILE="/home/fs/.office_tv_daily.pid"

stop_player() {
  touch "$STOP_FILE"
  if [ -f "$PID_FILE" ]; then
    pid="$(cat "$PID_FILE" 2>/dev/null || true)"
    case "$pid" in
      ''|*[!0-9]*) ;;
      *) kill "$pid" 2>/dev/null || true ;;
    esac
    rm -f "$PID_FILE"
  fi
}

if [ "$MODE" = "ensure" ] && [ ! -f "$MARKER" ]; then
  echo "$(date '+%Y-%m-%d %H:%M:%S') [tv] no TV-on marker for today; no OFF action"
  stop_player
  exit 0
fi

stop_player
"$BASE_DIR/tv-toggle.sh" off "$MODE"
rc=$?
if [ "$rc" -eq 0 ]; then
  rm -f "$MARKER"
fi
exit "$rc"
