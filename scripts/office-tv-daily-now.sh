#!/usr/bin/env bash
# Daily 08:00 office Samsung TV wall-art YouTube player entrypoint.
# NOT birthday-specific. The 07:55 wake job runs before this.
set -u
exec /usr/bin/python3 /home/fs/homeauto/scripts/office-tv-daily.py
