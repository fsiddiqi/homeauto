#!/usr/bin/env bash
# Office TV (Samsung UN43NU6900) reliable OFF
# Scope: office TV only (192.168.68.82). Do NOT mix with dining-frame/Roku.
set -u

TV_IP=192.168.68.82

log() {
    echo "$(date '+%Y-%m-%d %H:%M:%S') [tv-off] $*"
}

curl_code() {
    local url="$1"
    local max_time="${2:-2}"
    curl -s -m "$max_time" -o /dev/null "$url" >/dev/null 2>/dev/null
    echo $?
}

port_reachable() {
    # Samsung API quirk: curl exit 52 ("Empty reply") means port open/reachable.
    local port="$1"
    local code
    code=$(curl_code "http://$TV_IP:$port" 2)
    [ "$code" = "0" ] || [ "$code" = "52" ]
}

tv_appears_on() {
    port_reachable 8001 || port_reachable 8002
}

send_key_once_with_retries() {
    # Retry ONLY on transport failure. Never resend after a successful delivery.
    # KEY_POWER is a toggle; duplicate sends would undo the action.
    local key="$1"
    local attempts="${2:-20}"
    local delay_s="${3:-2}"
    local i code
    for i in $(seq 1 "$attempts"); do
        curl -s -m 3 -o /dev/null "http://$TV_IP:8060/keypress/$key" >/dev/null 2>/dev/null
        code=$?
        if [ "$code" = "0" ] || [ "$code" = "52" ]; then
            log "key $key delivered (attempt $i/$attempts, exit=$code)"
            return 0
        fi
        log "key $key not delivered (attempt $i/$attempts, exit=$code)"
        if [ "$i" -lt "$attempts" ]; then
            sleep "$delay_s"
        fi
    done
    return 1
}

wait_for_off() {
    local timeout_s="${1:-30}"
    local elapsed=0
    while [ "$elapsed" -lt "$timeout_s" ]; do
        if ! tv_appears_on; then
            log "TV appears OFF/unreachable (${elapsed}s after KEY_POWER)"
            return 0
        fi
        sleep 2
        elapsed=$((elapsed + 2))
    done
    return 1
}

if ! tv_appears_on; then
    log "TV already off/unreachable (8001/8002 not reachable)"
    exit 0
fi

log "TV appears ON; sending KEY_POWER toggle once"
if ! send_key_once_with_retries "KEY_POWER" 20 2; then
    log "FAILED: could not deliver KEY_POWER (TV still appears on)"
    exit 1
fi

# Give TV time to transition; then verify.
sleep 3
if wait_for_off 30; then
    exit 0
fi

log "FAILED: KEY_POWER delivered but TV still appears reachable on 8001/8002 after 30s (toggle may have been ignored, or TV is slow/stuck)"
exit 1
