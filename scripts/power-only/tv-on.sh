#!/usr/bin/env bash
# Office Samsung TV: ON (uses same proven KEY_POWER toggle path)
set -u
BASE_DIR="$(cd "$(dirname "$0")" && pwd)"
exec "$BASE_DIR/tv-toggle.sh" on 0
