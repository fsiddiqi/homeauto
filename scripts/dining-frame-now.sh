#!/usr/bin/env bash
# Dining Room Frame (TCL Roku TV) - manual trigger.
#
#   dining-frame-now.sh                 # play one random home video
#   dining-frame-now.sh --loop          # play until end_time (18:00), then TV off
#   dining-frame-now.sh --loop --until 17:00
#   dining-frame-now.sh --dry-run       # pick and log without touching the TV
#
# Cron (weekdays) uses: dining-frame-now.sh --loop
set -euo pipefail

export DINING_FRAME_CONFIG="${DINING_FRAME_CONFIG:-/home/fs/homeauto/config/dining-frame.yaml}"

exec /usr/bin/python3 /home/fs/homeauto/scripts/dining-frame-daily.py "$@"
