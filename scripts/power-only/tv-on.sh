#!/usr/bin/env bash
# Office Samsung TV: turn power ON (wake from standby/network-standby) - Reliable flow
set -u
SCRIPT_NAME="tv-on"
BASE_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source "$BASE_DIR/tv-common.sh"

TV_IP="$(resolve_tv_ip)"
log "Target TV IP resolved: $TV_IP (MAC: $TV_MAC)"

if tv_api_reachable "$TV_IP"; then
  # On this model API can stay reachable while screen is off. Send discrete POWER ON.
  log "TV API reachable on $TV_IP. Sending KEY_POWERON (discrete) to ensure screen is on..."
  if send_power_on "$TV_IP"; then
    log "SUCCESS: Power-on command delivered to $TV_IP (API was reachable; screen state requires visual confirmation)."
    exit 0
  fi
  log "ERROR: Could not deliver power-on command to reachable TV API at $TV_IP."
  exit 1
fi

log "TV API not reachable. Sending Wake-on-LAN packets..."
wake_tv

# Wait up to 60s for API, sending periodic WOL bursts every 15s
booted=0
while [ "$booted" -lt 60 ]; do
  sleep 3
  booted=$((booted + 3))
  TV_IP="$(resolve_tv_ip)"
  if tv_api_reachable "$TV_IP"; then
    log "TV API reachable on $TV_IP after ${booted}s. Sending KEY_POWERON (discrete)..."
    if send_power_on "$TV_IP"; then
      log "SUCCESS: TV powered on (API reachable after ${booted}s, power-on command delivered)."
      exit 0
    fi
    log "WARN: TV API reachable but power-on command delivery failed; retrying..."
  fi
  if [ "$((booted % 15))" -eq 0 ] && [ "$booted" -lt 60 ]; then
    log "Still waiting (${booted}s)... sending another WOL packet."
    wake_tv
  fi
done

log "ERROR: TV did not become reachable after 60s. May be completely unplugged/powered off rather than in standby."
exit 1
