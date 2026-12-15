#!/usr/bin/env bash
# Office TV (Samsung UN43NU6900): reliable ON + best-effort YouTube launch
# Scope: office TV only. Do NOT mix with dining-frame/Roku.
set -u

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# Reuse hardened power helpers (WS 8002 first, HTTP 8060 fallback, WOL, state guard)
# shellcheck source=/dev/null
source "$SCRIPT_DIR/power-only/tv-common.sh"

log() {
    # stderr: avoid contaminating command-substitution values (verified IP).
    echo "$(date '+%Y-%m-%d %H:%M:%S') [tv-on] $*" >&2
}

launch_youtube_ws_app() {
    # Preferred: direct WS app launch (works when 8060 is flaky)
    local ip="$1"
    local token_file="${TV_TOKEN_FILE:-$HOME/.tv_token}"
    [ -r "$token_file" ] || token_file="/home/fs/homeauto/.tv_token"
    [ -r "$token_file" ] || return 1
    python3 - "$ip" "$token_file" <<'PY' >/dev/null 2>/dev/null
import base64, json, ssl, sys
ip, token_file = sys.argv[1], sys.argv[2]
token = open(token_file).read().strip()
if not token:
    raise SystemExit(2)
import websocket
name = base64.b64encode(b"homeauto").decode()
url = f"wss://{ip}:8002/api/v2/channels/samsung.remote.control?name={name}&token={token}"
ws = websocket.create_connection(url, timeout=5, sslopt={"cert_reqs": ssl.CERT_NONE})
try:
    ws.settimeout(2); ws.recv()
except Exception:
    pass
payload = {"method":"ms.channel.emit","params":{"event":"ed.apps.launch","to":"host","data":{"action_type":"DEEP_LINK","appId":"111299001912"}}}
ws.send(json.dumps(payload))
try:
    ws.settimeout(2); ws.recv()
except Exception:
    pass
try: ws.close()
except Exception: pass
PY
}

send_key() {
    # No double-send after success. WS preferred.
    local ip="$1" key="$2" http_attempts="${3:-20}" http_delay="${4:-2}"
    if send_key_ws_once "$ip" "$key"; then
        log "key $key sent via WS 8002"
        return 0
    fi
    log "WS 8002 failed for $key; falling back to HTTP 8060"
    if send_key_once_with_retries "$ip" "$key" "$http_attempts" "$http_delay"; then
        log "key $key sent via HTTP 8060"
        return 0
    fi
    return 1
}

launch_youtube_best_effort() {
    local ip="$1"
    # Give TV UI a moment after power-on.
    sleep 3

    # Direct app launch first (most consistent).
    if launch_youtube_ws_app "$ip"; then
        log "YouTube app launch sent via WS 8002 (appId 111299001912)"
    else
        log "WS app launch failed; trying YouTube key..."
        if ! send_key "$ip" "KEY_HOME" 5 1; then
            log "WARN: could not send KEY_HOME before YouTube key"
        fi
        sleep 1
        if ! send_key "$ip" "KEY_YOUTUBE" 10 2 && ! send_key "$ip" "YouTube" 10 2; then
            log "WARN: YouTube launch could not be delivered"
            return 1
        fi
    fi

    # Profile picker appears after launch; send ONE ENTER only after wait.
    sleep 15
    if ! send_key "$ip" "KEY_ENTER" 10 2; then
        log "WARN: YouTube launched but profile-picker KEY_ENTER not delivered"
        return 1
    fi
    log "YouTube launch sequence completed (ENTER sent once)"
    return 0
}

# Resolve IP for power step (tv_power re-resolves too, but we want logs/context)
# Uses the verified resolver (MAC + device-info), never a LAN-wide port scan.
TV_IP="$(resolve_tv_ip_or_wake)" || { log "FAILED: cannot resolve verified TV IP"; exit 1; }
log "Verified TV IP resolved: $TV_IP (MAC: $TV_MAC)"

# Ensure the network wake path was exercised, then send the discrete ON key.
# This TV has no PowerState feedback and can answer device-info in standby, so
# neither API reachability nor a state file proves the screen is actually on.
if ! tv_power on "$TV_IP" "0"; then
    log "FAILED: TV power-on target could not be verified"
    exit 1
fi
wake_tv
if send_key_reliable "$TV_IP" "KEY_POWERON" 10 2; then
    log "Discrete KEY_POWERON sent to $TV_IP"
else
    log "WARN: KEY_POWERON not delivered (continuing with app launch)"
fi
sleep 5

# Refresh verified IP after wake
TV_IP="$(resolve_tv_ip_or_wake)" || { log "WARN: cannot refresh verified TV IP; skipping YouTube launch"; exit 0; }
launch_youtube_best_effort "$TV_IP" || true
exit 0
