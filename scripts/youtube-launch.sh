#!/usr/bin/env bash
# Office Samsung TV: launch YouTube + select profile (best effort)
# Separate from power toggle. Safe to chain after tv-on.
set -u
BASE_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source "$BASE_DIR/power-only/tv-common.sh"

TV_IP="$(resolve_tv_ip)"
log "YouTube: Target TV IP resolved: $TV_IP (MAC: $TV_MAC)"

# Wait for TV API to be reachable (in case chained right after power toggle/WOL)
tries=20
while [ "$tries" -gt 0 ]; do
  if tv_api_reachable "$TV_IP"; then break; fi
  sleep 3
  TV_IP="$(resolve_tv_ip)"
  tries=$((tries-1))
done

if ! tv_api_reachable "$TV_IP"; then
  log "YouTube: ERROR TV API not reachable; cannot launch app."
  exit 1
fi

# Give UI time to settle after power-on
sleep 5

launch_youtube_ws_app() {
  local ip="$1"
  local token_file="${TV_TOKEN_FILE:-$HOME/.tv_token}"
  [ -r "$token_file" ] || token_file="/home/fs/homeauto/.tv_token"
  [ -r "$token_file" ] || return 1
  python3 - "$ip" "$token_file" << "PY" >/dev/null 2>/dev/null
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
  local ip="$1" key="$2" attempts="${3:-10}" delay="${4:-2}"
  if send_key_ws_once "$ip" "$key"; then
    log "YouTube: key $key sent via WS 8002"
    return 0
  fi
  log "YouTube: WS failed for $key, trying HTTP 8060"
  if send_key_once_with_retries "$ip" "$key" "$attempts" "$delay"; then
    return 0
  fi
  return 1
}

# 1) Try to get to a known state (HOME), then launch YouTube.
send_key "$TV_IP" "KEY_HOME" 3 1 || true
sleep 2

if launch_youtube_ws_app "$TV_IP"; then
  log "YouTube: app launch sent via WS 8002 (111299001912)"
else
  log "YouTube: WS app launch failed; trying key launch"
  send_key "$TV_IP" "KEY_YOUTUBE" 8 2 || send_key "$TV_IP" "YouTube" 8 2 || {
    log "YouTube: ERROR could not launch app"
    exit 1
  }
fi

# 2) Profile picker / prompt handling: wait, then ENTER once. Retry once if needed.
sleep 15
if send_key "$TV_IP" "KEY_ENTER" 8 2; then
  log "YouTube: ENTER sent once (profile picker attempt 1)"
else
  log "YouTube: WARN could not send ENTER (attempt 1)"
fi

# Optional second attempt (helps if UI was slow). Still limited to 2 total ENTERs.
sleep 5
if send_key "$TV_IP" "KEY_ENTER" 3 1; then
  log "YouTube: ENTER sent (attempt 2)"
  log "YouTube: SUCCESS launch sequence completed"
  exit 0
fi

log "YouTube: SUCCESS/partial (launch sent; ENTER may not have been delivered twice)"
exit 0
