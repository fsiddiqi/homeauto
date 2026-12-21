#!/usr/bin/env bash
# Office TV ON + best-effort YouTube launch. Wrapper around the single tv.sh.
set -u
BASE_DIR="$(cd "$(dirname "$0")" && pwd)"
exec "$BASE_DIR/tv.sh" on --mark --youtube
