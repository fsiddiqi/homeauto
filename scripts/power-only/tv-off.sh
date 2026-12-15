#!/usr/bin/env bash
# Office Samsung TV: OFF.
# - "force": always send the discrete OFF key (manual use).
# - "ensure" (cron): only act if today's birthday run actually requested power-on.
#   This prevents a blind OFF command from ever waking an already-off TV.
set -u
BASE_DIR="$(cd "$(dirname "$0")" && pwd)"
MODE="${1:-force}"
MARKER="/home/fs/.tv_birthday_on_$(date +%F)"

if [ "$MODE" = "ensure" ] && [ ! -f "$MARKER" ]; then
  echo "$(date '+%Y-%m-%d %H:%M:%S') [tv] no birthday power-on marker for today; no OFF action"
  exit 0
fi

"$BASE_DIR/tv-toggle.sh" off "$MODE"
rc=$?
if [ "$rc" -eq 0 ]; then
  rm -f "$MARKER"
fi
exit "$rc"
