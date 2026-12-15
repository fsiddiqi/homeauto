#!/usr/bin/env bash
# Daily 07:55 office Samsung TV wake.
# Gives the TV time to wake before the 08:00 wall-art YouTube player starts.
# This is NOT the birthday routine (that is birthday-morning.sh at 07:00).
set -u
BASE_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source "$BASE_DIR/power-only/tv-common.sh"

log() {
  echo "$(date '+%Y-%m-%d %H:%M:%S') [office-tv-wake] $*" >&2
}

log "daily office TV wake starting"

# tv_power on performs WOL + identity verification. It does not send the ON
# key, so send the discrete key here (never a blind toggle).
if ! tv_power on "" "0"; then
  log "ERROR: office TV could not be verified after WOL"
  exit 1
fi

IP="$TV_IP_RESULT"
if send_key_reliable "$IP" "KEY_POWERON" 10 2; then
  log "KEY_POWERON delivered to $IP"
else
  log "WARN: KEY_POWERON not delivered (TV may already be on)"
fi

# Generic marker: the 18:00 off job uses this for both daily and birthday runs.
printf '%s\n' "$(date '+%F %T')" > "/home/fs/.tv_on_$(date +%F)"
log "daily office TV wake complete"
