#!/usr/bin/env bash
# Daily office TV wake (cron 07:55). Wrapper around the single tv.sh.
set -u
BASE_DIR="$(cd "$(dirname "$0")" && pwd)"
exec "$BASE_DIR/tv.sh" scheduled-wake
