#!/usr/bin/env bash
# Office Samsung TV: turn power OFF (standby)
set -u
SCRIPT_NAME="tv-off"
BASE_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source "$BASE_DIR/tv-common.sh"

FORCE=0
if [ "${1:-}" = "--force" ]; then FORCE=1; fi

TV_IP="$(resolve_tv_ip)"
STATE="$(get_tv_state)"
log "Target TV IP resolved: $TV_IP (MAC: $TV_MAC, last_state=${STATE:-unknown}, force=$FORCE)"

# Prevent double-toggle inversion (API can stay reachable in network standby).
if [ "$FORCE" -eq 0 ] && [ "$STATE" = "off" ]; then
  log "State file says OFF; no action (prevents toggle turning TV back on). Use --force to send toggle anyway."
  exit 0
fi

# If API unreachable, it's already standby/off.
if ! tv_api_reachable "$TV_IP"; then
  set_tv_state "off"
  log "TV already off/unreachable on $TV_IP (marked state=off)"
  exit 0
fi

log "TV API reachable. Sending KEY_POWER toggle once (WS 8002 preferred, HTTP 8060 fallback)."
if ! send_power_toggle "$TV_IP"; then
  log "ERROR: Failed to deliver power toggle to $TV_IP (WS 8002 and HTTP 8060 unavailable)"
  exit 1
fi

# On this model ports may stay up even after successful standby; use state file + delivery result.
set_tv_state "off"
log "Power toggle delivered. Marked state=off. (Ports may remain reachable in network standby; visual confirmation recommended.)"
exit 0
