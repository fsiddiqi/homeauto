#!/usr/bin/env bash
# Office Samsung TV: turn power ON (wake from standby) - Reliable flow
set -u
SCRIPT_NAME="tv-on"
BASE_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source "$BASE_DIR/tv-common.sh"

TV_IP="$(resolve_tv_ip)"
log "Target TV IP resolved: $TV_IP (MAC: $TV_MAC)"

# If TV already appears on, exit 0
if tv_appears_on "$TV_IP"; then
  log "TV is already ON (ports responsive on $TV_IP)."
  exit 0
fi

log "TV appears OFF/standby. Sending Wake-on-LAN packets..."
wake_tv

# Wait up to 60s for boot, sending periodic WOL bursts every 15s
booted=0
while [ "$booted" -lt 60 ]; do
  sleep 3
  booted=$((booted + 3))
  # Re-resolve IP in case DHCP assigned a new one during boot
  TV_IP="$(resolve_tv_ip)"
  if tv_appears_on "$TV_IP"; then
    log "SUCCESS: TV is ON (ports responsive on $TV_IP after ${booted}s)."
    exit 0
  fi
  if [ "$((booted % 15))" -eq 0 ] && [ "$booted" -lt 60 ]; then
    log "Still waiting (${booted}s)... sending another WOL packet."
    wake_tv
  fi
done

log "ERROR: TV did not become reachable after 60s. May be completely unplugged/powered off rather than in standby."
exit 1
