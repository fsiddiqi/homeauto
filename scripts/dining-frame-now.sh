#!/usr/bin/env bash
# Trigger Dining Room Frame random Jellyfin video on usage.
# Usage:
#   /home/fs/homeauto/dining-frame-now.sh          # play one random clip
#   /home/fs/homeauto/dining-frame-now.sh --loop    # keep playing random clips continuously
set -euo pipefail
cd /home/fs/homeauto
exec /usr/bin/python3 /home/fs/homeauto/dining-frame-daily.py --force ""
