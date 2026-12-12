#!/usr/bin/env bash
# Office Samsung TV: turn power ON (wake from standby/network-standby)
set -u
SCRIPT_NAME="tv-on"
BASE_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source "$BASE_DIR/tv-common.sh"

FORCE=0
if [ "${1:-}" = "--force" ]; then FORCE=1; fi

TV_IP="$(resolve_tv_ip)"
STATE="$(get_tv_state)"
log "Target TV IP resolved: $TV_IP (MAC: $TV_MAC, last_state=${STATE:-unknown}, force=$FORCE)"

if [ "$FORCE" -eq 0 ] && [ "$STATE" = "on" ] && tv_api_reachable "$TV_IP"; then
  log "State file says ON and TV API is reachable; no action. (Use --force to send power command anyway. Use /home/fs/homeauto/scripts/tv-on.sh for YouTube launch.)"
  exit 0
fi

if tv_api_reachable "$TV_IP"; then
  # On this model API can stay reachable while screen is off. Send discrete KEY_POWERON.
  # KEY_POWERON is preferred over toggle (toggle would turn an already-on TV off).
  log "TV API reachable on $TV_IP. Sending KEY_POWERON (discrete)..."
  if send_key_reliable "$TV_IP" "KEY_POWERON" 10 2; then
    set_tv_state "on"
    log "SUCCESS: KEY_POWERON delivered to $TV_IP. Marked state=on (screen needs visual confirmation)."
    exit 0
  fi
  log "WARN: KEY_POWERON not delivered; falling back to KEY_POWER toggle..."
  if send_power_toggle "$TV_IP"; then
    set_tv_state "on"
    log "SUCCESS: KEY_POWER toggle delivered to $TV_IP. Marked state=on."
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
    if send_key_reliable "$TV_IP" "KEY_POWERON" 10 2 || send_power_toggle "$TV_IP"; then
      set_tv_state "on"
      log "SUCCESS: TV powered on (API reachable after ${booted}s, command delivered). Marked state=on."
      exit 0
    fi
    log "WARN: TV API reachable but power command delivery failed; retrying..."
  fi
  if [ "$((booted % 15))" -eq 0 ] && [ "$booted" -lt 60 ]; then
    log "Still waiting (${booted}s)... sending another WOL packet."
    wake_tv
  fi
done

log "ERROR: TV did not become reachable after 60s. May be completely unplugged/powered off rather than in standby."
exit 1
