#!/usr/bin/env bash
# Office Samsung TV: OFF (manual toggle). Use "ensure" for cron/idempotent.
set -u
BASE_DIR="$(cd "$(dirname "$0")" && pwd)"
MODE="${1:-force}"
exec "$BASE_DIR/tv-toggle.sh" off "$MODE"
