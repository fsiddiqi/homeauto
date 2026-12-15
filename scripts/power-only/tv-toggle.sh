#!/usr/bin/env bash
# Office Samsung TV: power control via the consolidated, verified tv_power().
# Usage:
#   tv-toggle.sh on|off ensure   # cron/idempotent: ON is idempotent, OFF guarded by PowerState
#   tv-toggle.sh on|off force    # force the action
#   tv-toggle.sh                 # manual: legacy single KEY_POWER toggle
set -u
BASE_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source "$BASE_DIR/tv-common.sh"

DESIRED="${1:-}"   # on|off|""
MODE="${2:-force}" # force|ensure (default force)

if [ -n "$DESIRED" ]; then
  FORCE=0
  [ "$MODE" = "force" ] && FORCE=1
  log "power request: desired=$DESIRED mode=$MODE (verified TV, MAC $TV_MAC)"
  if tv_power "$DESIRED" "" "$FORCE"; then
    log "SUCCESS: desired=$DESIRED satisfied. state=$(get_tv_state)"
    exit 0
  fi
  log "ERROR: could not satisfy desired=$DESIRED"
  exit 1
fi

# Manual bare toggle: still requires a verified TV target.
ip="$(resolve_tv_ip_or_wake)" || exit 1
if send_power_toggle "$ip"; then
  state="$(get_tv_state)"
  if [ "$state" = "on" ]; then set_tv_state "off"; else set_tv_state "on"; fi
  log "SUCCESS: manual toggle delivered to verified TV $ip. state=$(get_tv_state)"
  exit 0
fi
log "ERROR: Failed to deliver manual toggle."
exit 1
