#!/usr/bin/env bash
# Office Samsung TV: send one KEY_POWER toggle (reliable on this model)
# Usage:
#   tv-toggle.sh                 # manual: always toggle
#   tv-toggle.sh on|off ensure   # cron/idempotent: toggle only if state != desired
#   tv-toggle.sh on|off force    # always toggle, but record desired state
set -u
BASE_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source "$BASE_DIR/tv-common.sh"

DESIRED="${1:-}"   # on|off|"" 
MODE="${2:-force}" # force|ensure (default force = always toggle)

TV_IP="$(resolve_tv_ip)"
STATE="$(get_tv_state)"
log "Target TV IP resolved: $TV_IP (MAC: $TV_MAC, last_state=${STATE:-unknown}, desired=${DESIRED:-toggle}, mode=$MODE)"

if [ "$MODE" = "ensure" ]; then
  if [ "$DESIRED" = "on" ] && [ "$STATE" = "on" ] && tv_api_reachable "$TV_IP"; then
    log "State says ON and API reachable; no action."
    exit 0
  fi
  if [ "$DESIRED" = "off" ] && [ "$STATE" = "off" ]; then
    log "State says OFF; no action."
    exit 0
  fi
fi

if ! tv_api_reachable "$TV_IP"; then
  log "TV API not reachable. Sending WOL before toggle..."
  wake_tv
  for _ in 1 2 3 4 5 6 7 8 9 10; do
    sleep 3
    TV_IP="$(resolve_tv_ip)"
    tv_api_reachable "$TV_IP" && break
  done
fi

if ! tv_api_reachable "$TV_IP"; then
  log "ERROR: TV API not reachable; cannot send KEY_POWER toggle."
  exit 1
fi

if send_power_toggle "$TV_IP"; then
  if [ -n "$DESIRED" ]; then
    set_tv_state "$DESIRED"
  else
    if [ "$STATE" = "on" ]; then set_tv_state "off"; else set_tv_state "on"; fi
  fi
  log "SUCCESS: KEY_POWER toggle delivered. state=$(get_tv_state)"
  exit 0
fi

log "ERROR: Failed to deliver KEY_POWER toggle."
exit 1
