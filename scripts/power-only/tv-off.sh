#!/usr/bin/env bash
# Office Samsung TV: turn power OFF (standby) - Reliable flow
set -u
SCRIPT_NAME="tv-off"
BASE_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source "$BASE_DIR/tv-common.sh"

TV_IP="$(resolve_tv_ip)"
log "Target TV IP resolved: $TV_IP (MAC: $TV_MAC)"

# If TV already appears off, exit 0 (idempotent)
if ! tv_appears_on "$TV_IP"; then
  log "TV already off/unreachable on $TV_IP"
  exit 0
fi

log "TV is ON. Sending KEY_POWER toggle (WS 8002 preferred, HTTP 8060 fallback; no resend after success)."
if ! send_key_power_reliable "$TV_IP" "KEY_POWER"; then
  log "ERROR: Failed to deliver KEY_POWER command to $TV_IP (WS 8002 and HTTP 8060 unavailable)"
  exit 1
fi

# Verification loop: wait up to 30s for TV ports to drop
log "KEY_POWER sent. Verifying TV transitions to standby (wait up to 30s)..."
elapsed=0
while [ "$elapsed" -lt 30 ]; do
  sleep 2
  elapsed=$((elapsed + 2))
  if ! tv_appears_on "$TV_IP"; then
    log "SUCCESS: TV ports dropped after ${elapsed}s. TV is now in STANDBY."
    exit 0
  fi
done

log "WARNING: KEY_POWER was delivered, but TV ports still respond after ${elapsed}s. Screen state needs manual check."
exit 1
