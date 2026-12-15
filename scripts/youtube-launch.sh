#!/usr/bin/env bash
# Office Samsung TV: launch YouTube + select profile (best effort)
# Separate from power toggle. Safe to chain after tv-on.
set -u
BASE_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source "$BASE_DIR/power-only/tv-common.sh"

# Resolve the verified TV IP (same identity check as the power step), waking
# the TV only if it is not discoverable at all.
TV_IP="$(resolve_tv_ip_or_wake)" || { log "YouTube: cannot resolve verified TV IP."; exit 1; }
log "YouTube: verified TV IP resolved: $TV_IP (MAC: $TV_MAC)"

# Wait for TV API to be reachable (in case chained right after power toggle/WOL)
tries=20
while [ "$tries" -gt 0 ]; do
  if tv_api_reachable "$TV_IP"; then break; fi
  sleep 3
  tries=$((tries-1))
done

if ! tv_api_reachable "$TV_IP"; then
  log "YouTube: ERROR TV API not reachable; cannot launch app."
  exit 1
fi

sleep 3

launch_youtube_ws_app() {
  local ip="$1"
  local token_file="${TV_TOKEN_FILE:-$HOME/.tv_token}"
  [ -r "$token_file" ] || token_file="/home/fs/homeauto/.tv_token"
  [ -r "$token_file" ] || return 1
  python3 - "$ip" "$token_file" << "PY" >/dev/null 2>/dev/null
import base64, json, ssl, sys, time
ip, token_file = sys.argv[1], sys.argv[2]
token = open(token_file).read().strip()
if not token:
    raise SystemExit(2)
import websocket
name = base64.b64encode(b"homeauto").decode()
url = f"wss://{ip}:8002/api/v2/channels/samsung.remote.control?name={name}&token={token}"
ws = websocket.create_connection(url, timeout=5, sslopt={"cert_reqs": ssl.CERT_NONE})
def recv():
    try:
        ws.settimeout(2); ws.recv()
    except Exception:
        pass
def send(payload):
    ws.send(json.dumps(payload)); recv()
recv()
# Leave random app / ambiguous state, then go home, then launch YouTube.
send({"method":"ms.remote.control","params":{"Cmd":"Click","DataOfCmd":"KEY_EXIT","Option":"false","TypeOfRemote":"SendRemoteKey"}})
time.sleep(1)
send({"method":"ms.remote.control","params":{"Cmd":"Click","DataOfCmd":"KEY_HOME","Option":"false","TypeOfRemote":"SendRemoteKey"}})
time.sleep(2)
send({"method":"ms.channel.emit","params":{"event":"ed.apps.launch","to":"host","data":{"action_type":"DEEP_LINK","appId":"111299001912"}}})
time.sleep(15)
send({"method":"ms.remote.control","params":{"Cmd":"Click","DataOfCmd":"KEY_ENTER","Option":"false","TypeOfRemote":"SendRemoteKey"}})
time.sleep(3)
send({"method":"ms.remote.control","params":{"Cmd":"Click","DataOfCmd":"KEY_ENTER","Option":"false","TypeOfRemote":"SendRemoteKey"}})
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

# Preferred: one WS session does EXIT->HOME->YouTube launch->ENTER->ENTER
if launch_youtube_ws_app "$TV_IP"; then
  log "YouTube: WS sequence completed (EXIT/HOME/launch/ENTERx2)"
  exit 0
fi

# Fallback path
log "YouTube: WS session sequence failed; falling back to stepwise commands"
send_key "$TV_IP" "KEY_EXIT" 3 1 || true
sleep 1
send_key "$TV_IP" "KEY_HOME" 3 1 || true
sleep 2
send_key "$TV_IP" "KEY_YOUTUBE" 8 2 || send_key "$TV_IP" "YouTube" 8 2 || true
sleep 15
send_key "$TV_IP" "KEY_ENTER" 8 2 || true
sleep 3
send_key "$TV_IP" "KEY_ENTER" 3 1 || true
log "YouTube: fallback sequence finished (best effort)"
exit 0
