#!/usr/bin/env bash
# Office TV (Samsung UN43NU6900) reliable ON (+ best-effort YouTube launch)
# Scope: office TV only. Do NOT mix with dining-frame/Roku.
set -u

TV_IP=192.168.68.82
TV_MAC=c0:48:e6:be:03:08
TV_TOKEN_FILE="/home/fs/homeauto/.tv_token"

log() {
    echo "$(date '+%Y-%m-%d %H:%M:%S') [tv-on] $*"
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

tv_awake() {
    port_reachable 8001 || port_reachable 8002
}

send_key_ws_once() {
    # Single WS attempt. No retry to avoid accidental double-send/toggle side effects.
    local key="$1"
    [ -r "$TV_TOKEN_FILE" ] || return 1
    python3 - "$TV_IP" "$key" "$TV_TOKEN_FILE" <<'PY' >/dev/null 2>/dev/null
import base64, json, ssl, sys
ip, key, token_file = sys.argv[1], sys.argv[2], sys.argv[3]
token = open(token_file).read().strip()
if not token:
    raise SystemExit(2)
import websocket
name = base64.b64encode(b"homeauto").decode()
url = f"wss://{ip}:8002/api/v2/channels/samsung.remote.control?name={name}&token={token}"
ws = websocket.create_connection(url, timeout=5, sslopt={"cert_reqs": ssl.CERT_NONE})
try:
    ws.settimeout(2)
    ws.recv()
except Exception:
    pass
payload = {"method":"ms.remote.control","params":{"Cmd":"Click","DataOfCmd":key,"Option":"false","TypeOfRemote":"SendRemoteKey"}}
ws.send(json.dumps(payload))
try:
    ws.settimeout(2)
    ws.recv()
except Exception:
    pass
try:
    ws.close()
except Exception:
    pass
PY
}

send_key_http() {
    # Retry only on transport failure. Do NOT resend after a successful delivery.
    local key="$1"
    local attempts="${2:-20}"
    local delay_s="${3:-2}"
    local i code
    for i in $(seq 1 "$attempts"); do
        curl -s -m 3 -o /dev/null "http://$TV_IP:8060/keypress/$key" >/dev/null 2>/dev/null
        code=$?
        if [ "$code" = "0" ] || [ "$code" = "52" ]; then
            log "key $key sent via HTTP 8060 (attempt $i/$attempts, exit=$code)"
            return 0
        fi
        log "key $key not delivered via HTTP 8060 (attempt $i/$attempts, exit=$code)"
        if [ "$i" -lt "$attempts" ]; then
            sleep "$delay_s"
        fi
    done
    return 1
}

send_key() {
    # Prefer WS 8002 (proven when 8060 is flaky). Fall back to HTTP 8060.
    # Never send twice after success.
    local key="$1"
    local http_attempts="${2:-20}"
    local delay_s="${3:-2}"
    if send_key_ws_once "$key"; then
        log "key $key sent via WS 8002"
        return 0
    fi
    log "WS 8002 failed for $key; falling back to HTTP 8060"
    send_key_http "$key" "$http_attempts" "$delay_s"
}

launch_youtube_ws_app() {
    # Preferred: launch YouTube app directly over WS channel.
    [ -r "$TV_TOKEN_FILE" ] || return 1
    python3 - "$TV_IP" "$TV_TOKEN_FILE" <<'PY' >/dev/null 2>/dev/null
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
    ws.settimeout(2)
    ws.recv()
except Exception:
    pass
payload = {"method":"ms.channel.emit","params":{"event":"ed.apps.launch","to":"host","data":{"action_type":"DEEP_LINK","appId":"111299001912"}}}
ws.send(json.dumps(payload))
try:
    ws.settimeout(2)
    ws.recv()
except Exception:
    pass
try:
    ws.close()
except Exception:
    pass
PY
}

wake_tv() {
    # Send WOL via etherwake (if available) and python fallback (broadcast + subnet broadcast).
    if command -v etherwake >/dev/null 2>&1; then
        etherwake -i wlan0 "$TV_MAC" >/dev/null 2>&1 || etherwake "$TV_MAC" >/dev/null 2>&1 || true
        log "WOL sent via etherwake"
    fi
    python3 - <<'PY' >/dev/null 2>&1 || true
import socket
mac = 'c0:48:e6:be:03:08'.replace(':', '')
payload = bytes.fromhex('FF' * 6 + mac * 16)
for addr in ('255.255.255.255', '192.168.68.255'):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    try:
        s.sendto(payload, (addr, 9))
    finally:
        s.close()
PY
    log "WOL magic packet sent (python broadcast)"
}

launch_youtube_best_effort() {
    # Best-effort only: TV power-on is the primary success condition.
    # Prefer direct WS app launch (reliable when 8060 is flaky), fallback to keypress.
    sleep 2
    if launch_youtube_ws_app; then
        log "YouTube app launch sent via WS 8002 (appId 111299001912)"
    elif ! send_key "YouTube" 30 2; then
        log "WARN: TV is on but YouTube launch could not be delivered (WS/8060 unavailable?)"
        return 1
    fi
    sleep 15
    if ! send_key "KEY_ENTER" 20 2; then
        log "WARN: TV is on and YouTube launch sent, but profile-picker KEY_ENTER not delivered"
        return 1
    fi
    log "YouTube launch sequence completed (profile picker ENTER sent once)"
    return 0
}

# Already on/reachable?
if tv_awake; then
    log "TV already on/reachable"
    launch_youtube_best_effort || true
    exit 0
fi

log "TV not reachable; attempting WOL"
wake_tv

# Wait for boot (up to 120s), re-send WOL periodically.
booted=0
next_wol=20
while [ "$booted" -lt 120 ]; do
    if tv_awake; then
        log "TV is ON/reachable after WOL (${booted}s)"
        launch_youtube_best_effort || true
        exit 0
    fi
    sleep 2
    booted=$((booted + 2))
    if [ "$booted" -ge "$next_wol" ] && [ "$booted" -lt 120 ]; then
        log "TV still not reachable after ${booted}s; re-sending WOL"
        wake_tv
        next_wol=$((next_wol + 20))
    fi
done

log "FAILED: TV not reachable after 120s (WOL sent). If TV is fully powered off, press physical power once to put it in standby."
exit 1
