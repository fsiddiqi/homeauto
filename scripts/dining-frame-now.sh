#!/usr/bin/env bash
# Trigger Dining Room Frame random Jellyfin video on usage.
# Usage:
#   /home/fs/homeauto/scripts/dining-frame-now.sh          # play one random clip
#   /home/fs/homeauto/scripts/dining-frame-now.sh --loop    # keep playing random clips continuously
set -euo pipefail
cd /home/fs/homeauto
export DINING_FRAME_CONFIG=/home/fs/homeauto/config/dining-frame.yaml
exec /usr/bin/python3 scripts/dining-frame-daily.py --force 
