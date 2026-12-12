#!/usr/bin/env bash
# Office Samsung TV: turn power OFF (standby) - Reliable flow
set -u
SCRIPT_NAME="tv-off"
BASE_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source "$BASE_DIR/tv-common.sh"

TV_IP="$(resolve_tv_ip)"
log "Target TV IP resolved: $TV_IP (MAC: $TV_MAC)"

# If TV API is not reachable at all, treat as already off/standby.
if ! tv_api_reachable "$TV_IP"; then
  log "TV already off/unreachable on $TV_IP"
  exit 0
fi

log "TV API reachable. Sending KEY_POWEROFF (discrete; WS 8002 preferred, HTTP 8060 fallback)."
if ! send_power_off "$TV_IP"; then
  log "ERROR: Failed to deliver power-off command to $TV_IP (WS 8002 and HTTP 8060 unavailable)"
  exit 1
fi

# Verification: if ports drop, great. If they stay up, command was still delivered (network standby).
log "Power-off command sent. Checking for standby transition (up to 30s)..."
elapsed=0
while [ "$elapsed" -lt 30 ]; do
  sleep 2
  elapsed=$((elapsed + 2))
  if ! tv_api_reachable "$TV_IP"; then
    log "SUCCESS: TV ports dropped after ${elapsed}s. TV is now in STANDBY."
    exit 0
  fi
done

log "SUCCESS: Power-off command delivered. TV API still reachable after ${elapsed}s (network standby can keep ports open). Verify screen is off."
exit 0
