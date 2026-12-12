#!/usr/bin/env bash
# Office TV (Samsung UN43NU6900) reliable OFF (standby toggle)
# Scope: office TV only. Do NOT mix with dining-frame/Roku.
set -u

TV_IP_DEFAULT="192.168.68.82"
TV_MAC="c0:48:e6:be:03:08"
TV_TOKEN_FILE="/home/fs/homeauto/.tv_token"

log() {
    echo "$(date '+%Y-%m-%d %H:%M:%S') [tv-off] $*"
}

curl_code() {
    local url="$1"
    local max_time="${2:-2}"
    curl -s -m "$max_time" -o /dev/null "$url" >/dev/null 2>/dev/null
    echo $?
}

is_reachable_code() {
    [ "$1" = "0" ] || [ "$1" = "52" ]
}

resolve_tv_ip() {
    local ip=""
    ip=$(ip neigh show 2>/dev/null | awk -v mac="$TV_MAC" 'tolower($0) ~ tolower(mac) {print $1; exit}')
    if [ -z "$ip" ]; then
        ip=$(arp -an 2>/dev/null | awk -v mac="$TV_MAC" 'tolower($0) ~ tolower(mac) {gsub(/[()]/,"",$2); print $2; exit}')
    fi
    local cand c1 c2
    for cand in $ip $(ip neigh show 2>/dev/null | awk '/^[0-9]+\./ {print $1}') "$TV_IP_DEFAULT"; do
        [ -n "$cand" ] || continue
        c1=$(curl_code "http://$cand:8001/api/v2/" 1)
        c2=$(curl_code "http://$cand:8002/api/v2/" 1)
        if is_reachable_code "$c1" || is_reachable_code "$c2"; then
            echo "$cand"
            return 0
        fi
    done
    if [ -n "$ip" ]; then echo "$ip"; else echo "$TV_IP_DEFAULT"; fi
}

TV_IP="$(resolve_tv_ip)"

port_reachable() {
    local port="$1"
    local code
    code=$(curl_code "http://$TV_IP:$port" 2)
    is_reachable_code "$code"
}

tv_appears_on() {
    port_reachable 8001 || port_reachable 8002
}

send_key_ws_once() {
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
    ws.settimeout(2); ws.recv()
except Exception:
    pass
ws.send(json.dumps({"method":"ms.remote.control","params":{"Cmd":"Click","DataOfCmd":key,"Option":"false","TypeOfRemote":"SendRemoteKey"}}))
try:
    ws.settimeout(2); ws.recv()
except Exception:
    pass
try: ws.close()
except Exception: pass
PY
}

send_key_http_once_with_retries() {
    # Retry ONLY on transport failure. Never resend after a successful delivery.
    local key="$1" attempts="${2:-15}" delay_s="${3:-2}" i code
    for i in $(seq 1 "$attempts"); do
        curl -s -m 3 -o /dev/null "http://$TV_IP:8060/keypress/$key" >/dev/null 2>/dev/null
        code=$?
        if is_reachable_code "$code"; then
            log "key $key delivered via HTTP 8060 (attempt $i/$attempts, exit=$code)"
            return 0
        fi
        log "key $key not delivered via HTTP 8060 (attempt $i/$attempts, exit=$code)"
        [ "$i" -lt "$attempts" ] && sleep "$delay_s"
    done
    return 1
}

send_key_power_reliable() {
    local key="$1"
    if send_key_ws_once "$key"; then
        log "key $key delivered via WS 8002"
        return 0
    fi
    log "WS 8002 failed for $key; falling back to HTTP 8060"
    send_key_http_once_with_retries "$key" 15 2
}

wait_for_off() {
    local timeout_s="${1:-30}" elapsed=0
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

log "Target TV IP resolved: $TV_IP (MAC: $TV_MAC)"

if ! tv_appears_on; then
    log "TV already off/unreachable (8001/8002 not reachable)"
    exit 0
fi

log "TV appears ON; sending KEY_POWER toggle once (WS preferred, HTTP fallback)"
if ! send_key_power_reliable "KEY_POWER"; then
    log "FAILED: could not deliver KEY_POWER (TV still appears on)"
    exit 1
fi

sleep 3
if wait_for_off 30; then
    exit 0
fi

log "FAILED: KEY_POWER delivered but TV still appears reachable on 8001/8002 after 30s (manual check needed)"
exit 1
