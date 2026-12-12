#!/usr/bin/env bash
# Office Samsung TV: turn power OFF (standby) - Reliable flow
set -u
SCRIPT_NAME="tv-off"
BASE_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source "$BASE_DIR/tv-common.sh"

TV_IP="$(resolve_tv_ip)"
log "Target TV IP resolved: $TV_IP (MAC: $TV_MAC)"

if ! tv_api_reachable "$TV_IP"; then
  log "TV already off/unreachable on $TV_IP"
  exit 0
fi

log "TV API reachable. Sending KEY_POWER toggle once (WS 8002 preferred, HTTP 8060 fallback)."
if ! send_power_off "$TV_IP"; then
  log "ERROR: Failed to deliver power-off command to $TV_IP (WS 8002 and HTTP 8060 unavailable)"
  exit 1
fi

# Verification: on this model, ports often drop when truly in standby.
# If ports remain reachable, we cannot prove screen is off (and discrete POWEROFF was unreliable).
log "Power command sent. Checking for standby transition (up to 30s)..."
elapsed=0
while [ "$elapsed" -lt 30 ]; do
  sleep 2
  elapsed=$((elapsed + 2))
  if ! tv_api_reachable "$TV_IP"; then
    log "SUCCESS: TV ports dropped after ${elapsed}s. TV is now in STANDBY."
    exit 0
  fi
done

log "WARN: Power command delivered but TV API still reachable after ${elapsed}s. Screen may still be on (this model can keep API up)."
exit 1
