#!/usr/bin/env bash
# Office Samsung TV: turn power OFF (standby)
set -u
BASE_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source "$BASE_DIR/tv-common.sh"

FORCE=0
[ "${1:-}" = "--force" ] && FORCE=1

TV_IP="$(resolve_tv_ip)"
STATE="$(get_tv_state)"
log "Target TV IP resolved: $TV_IP (MAC: $TV_MAC, last_state=${STATE:-unknown}, force=$FORCE)"

if tv_power off "$TV_IP" "$FORCE"; then
  exit 0
fi
log "ERROR: Failed to turn TV off."
exit 1
