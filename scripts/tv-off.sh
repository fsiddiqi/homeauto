#!/usr/bin/env bash
# Office TV OFF. Wrapper around the single tv.sh.
#   tv-off.sh           -> force off
#   tv-off.sh ensure    -> cron: off only if today's TV-on marker exists
set -u
BASE_DIR="$(cd "$(dirname "$0")" && pwd)"
exec "$BASE_DIR/tv.sh" off "$@"
