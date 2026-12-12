#!/usr/bin/env bash
# Office Samsung TV (power-only) shared helpers
# Scope: office TV only. No YouTube / no dining-frame.

TV_MAC="c0:48:e6:be:03:08"
TV_IP_FALLBACK="192.168.68.82"
TV_TOKEN_FILE_DEFAULT="$HOME/.tv_token"

log() {
  echo "$(date '+%Y-%m-%d %H:%M:%S') [tv] $*"
}

curl_code() {
  local url="$1"
  local max_time="${2:-2}"
  curl -s -m "$max_time" -o /dev/null "$url" >/dev/null 2>/dev/null
  echo $?
}

is_reachable_code() {
  # Samsung quirk: curl exit 52 (empty reply) means port open/reachable.
  [ "$1" = "0" ] || [ "$1" = "52" ]
}

resolve_tv_ip() {
  # 1) ARP/neigh by MAC
  local ip=""
  ip=$(ip neigh show 2>/dev/null | awk -v mac="$TV_MAC" 'tolower($0) ~ tolower(mac) {print $1; exit}')
  if [ -z "$ip" ]; then
    ip=$(arp -an 2>/dev/null | awk -v mac="$TV_MAC" 'tolower($0) ~ tolower(mac) {gsub(/[()]/,"",$2); print $2; exit}')
  fi

  # 2) Probe candidates (MAC-mapped IP, then neighbor table, then fallback) for Samsung API response
  local cand c1 c2
  for cand in $ip $(ip neigh show 2>/dev/null | awk '/^[0-9]+\./ {print $1}') "$TV_IP_FALLBACK"; do
    [ -n "$cand" ] || continue
    c1=$(curl_code "http://$cand:8001/api/v2/" 1)
    c2=$(curl_code "http://$cand:8002/api/v2/" 1)
    if is_reachable_code "$c1" || is_reachable_code "$c2"; then
      echo "$cand"
      return 0
    fi
  done

  # 3) last resort: MAC-mapped IP or fallback
  if [ -n "$ip" ]; then
    echo "$ip"
  else
    echo "$TV_IP_FALLBACK"
  fi
}

port_reachable() {
  local ip="$1" port="$2" code
  code=$(curl_code "http://$ip:$port/" 2)
  is_reachable_code "$code"
}

tv_api_reachable() {
  # NOTE: On this Samsung model, API ports can remain reachable while screen is off.
  # Treat as "API reachable", not definitive "screen on".
  local ip="$1"
  port_reachable "$ip" 8001 || port_reachable "$ip" 8002
}

tv_appears_on() {
  # Back-compat name; actually means API reachable.
  tv_api_reachable "$1"
}

send_key_once_with_retries() {
  # Retry ONLY on transport failure. Never resend after successful delivery.
  local ip="$1" key="$2" attempts="${3:-15}" delay_s="${4:-2}"
  local i code
  for i in $(seq 1 "$attempts"); do
    curl -s -m 3 -o /dev/null "http://$ip:8060/keypress/$key" >/dev/null 2>/dev/null
    code=$?
    if is_reachable_code "$code"; then
      log "key $key delivered to $ip via HTTP 8060 (attempt $i/$attempts, exit=$code)"
      return 0
    fi
    log "key $key not delivered to $ip via HTTP 8060 (attempt $i/$attempts, exit=$code)"
    if [ "$i" -lt "$attempts" ]; then
      sleep "$delay_s"
    fi
  done
  return 1
}

send_key_ws_once() {
  # Single WS attempt. No retry to avoid accidental double-toggle/double-send.
  local ip="$1" key="$2"
  local token_file="${TV_TOKEN_FILE:-$TV_TOKEN_FILE_DEFAULT}"
  [ -r "$token_file" ] || token_file="/home/fs/homeauto/.tv_token"
  if [ ! -r "$token_file" ]; then
    log "WS $key: no token file; cannot use WS control"
    return 1
  fi

  if python3 - "$ip" "$key" "$token_file" <<'PY' >/dev/null 2>/dev/null
import base64, json, ssl, sys
ip, key, token_file = sys.argv[1], sys.argv[2], sys.argv[3]
token = open(token_file).read().strip()
if not token:
    raise SystemExit(2)
try:
    import websocket  # type: ignore
except Exception:
    raise SystemExit(3)

name = base64.b64encode(b"homeauto").decode()
url = f"wss://{ip}:8002/api/v2/channels/samsung.remote.control?name={name}&token={token}"
ws = websocket.create_connection(url, timeout=5, sslopt={"cert_reqs": ssl.CERT_NONE})
try:
    ws.settimeout(2)
    try:
        ws.recv()
    except Exception:
        pass
    payload = {
        "method": "ms.remote.control",
        "params": {
            "Cmd": "Click",
            "DataOfCmd": key,
            "Option": "false",
            "TypeOfRemote": "SendRemoteKey",
        },
    }
    ws.send(json.dumps(payload))
    try:
        ws.settimeout(2)
        ws.recv()
    except Exception:
        pass
finally:
    try:
        ws.close()
    except Exception:
        pass
PY
  then
    log "key $key delivered to $ip via WS 8002"
    return 0
  fi

  log "key $key not delivered to $ip via WS 8002"
  return 1
}

send_key_reliable() {
  # Prefer WS 8002 (works when 8060 is flaky). Fall back to HTTP 8060.
  # Never send a second command after a successful delivery.
  local ip="$1" key="$2" http_attempts="${3:-15}" http_delay="${4:-2}"
  if send_key_ws_once "$ip" "$key"; then
    return 0
  fi
  log "Falling back to HTTP 8060 for $key..."
  send_key_once_with_retries "$ip" "$key" "$http_attempts" "$http_delay"
}

send_power_on() {
  # Discrete ON first (avoids toggle inversion when API stays reachable while screen is off).
  local ip="$1"
  if send_key_reliable "$ip" "KEY_POWERON" 10 2; then
    return 0
  fi
  log "WARN: KEY_POWERON not delivered; falling back to KEY_POWER toggle"
  send_key_reliable "$ip" "KEY_POWER" 10 2
}

send_power_off() {
  # Discrete OFF first (avoids toggle inversion when API stays reachable).
  local ip="$1"
  if send_key_reliable "$ip" "KEY_POWEROFF" 10 2; then
    return 0
  fi
  log "WARN: KEY_POWEROFF not delivered; falling back to KEY_POWER toggle"
  send_key_reliable "$ip" "KEY_POWER" 10 2
}

wake_tv() {
  local mac="$TV_MAC"
  if command -v etherwake >/dev/null 2>&1; then
    etherwake -i wlan0 "$mac" >/dev/null 2>&1 || etherwake "$mac" >/dev/null 2>&1 || true
    log "WOL sent via etherwake ($mac)"
  fi

  TV_WOL_MAC="$mac" python3 - <<'PY' >/dev/null 2>&1 || true
import os, socket
mac = os.environ.get("TV_WOL_MAC", "c0:48:e6:be:03:08").replace(":", "").lower()
payload = bytes.fromhex("ff" * 6 + mac * 16)
for addr in ("255.255.255.255", "192.168.68.255"):
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        s.sendto(payload, (addr, 9))
        s.close()
    except Exception:
        pass
PY
  log "WOL magic packet sent (python broadcast, mac=$mac)"
}
