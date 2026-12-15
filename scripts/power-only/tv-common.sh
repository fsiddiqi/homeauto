#!/usr/bin/env bash
# Office Samsung TV (power-only) shared helpers
# Scope: office TV only. No YouTube / no dining-frame.
#
# Identity is pinned to the TV MAC (c0:48:e6:be:03:08). IP candidates come from
# ARP *only* when the MAC matches, plus the two addresses Home Assistant already
# uses for this TV (192.168.68.82 = samsungtv/WS, 192.168.68.75 = DLNA).
# We never scan arbitrary LAN hosts for an open port: that produced misleading
# "SUCCESS" entries when the command went to the wrong device.
#
# When the TV is reachable, its identity is confirmed with the Samsung
# /api/v2/ device-info response (model + wifiMac). When it is in deep standby,
# the configured HA address is retained so WOL/key delivery can still proceed.

TV_MAC="c0:48:e6:be:03:08"
TV_IP_FALLBACK="192.168.68.82"                 # HA samsungtv configured host
TV_IP_CANDIDATES="192.168.68.82 192.168.68.75" # WS host + DLNA host for this TV
TV_MODEL_HINT="NU6900"                         # UN43NU6900 family
TV_TOKEN_FILE_DEFAULT="$HOME/.tv_token"
TV_STATE_FILE_DEFAULT="$HOME/.tv_power_state"
TV_IP_VERIFIED=0

log() {
  # stderr: never contaminate command-substitution return values (e.g. IP).
  echo "$(date '+%Y-%m-%d %H:%M:%S') [tv] $*" >&2
}

state_file() { echo "${TV_STATE_FILE:-$TV_STATE_FILE_DEFAULT}"; }

get_tv_state() {
  local f; f="$(state_file)"
  if [ -r "$f" ]; then tr -d '[:space:]' < "$f" 2>/dev/null || true; fi
}

set_tv_state() {
  local s="$1" f; f="$(state_file)"
  printf '%s\n' "$s" > "$f" 2>/dev/null || true
}

curl_code() {
  local url="$1" max_time="${2:-2}"
  curl -s -m "$max_time" -o /dev/null "$url" >/dev/null 2>/dev/null
  echo $?
}

is_reachable_code() {
  # Samsung quirk: curl exit 52 (empty reply) means port open/reachable.
  [ "$1" = "0" ] || [ "$1" = "52" ]
}

# ---------------------------------------------------------------------------
# Device identity / power state
# ---------------------------------------------------------------------------

tv_device_info() {
  local ip="$1"
  curl -s -m 3 "http://$ip:8001/api/v2/" 2>/dev/null
}

# Confirm the device at $ip really is our office TV.
verify_tv_device() {
  local ip="$1" info parsed fw_mac fw_model fw_type
  info="$(tv_device_info "$ip")"
  [ -n "$info" ] || { log "verify failed for $ip: no device-info response"; return 1; }
  parsed="$(printf '%s' "$info" | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
    dev = d.get("device") or {}
    print("|".join([
        str(dev.get("wifiMac") or "").lower(),
        str(dev.get("modelName") or ""),
        str(d.get("type") or ""),
    ]))
except Exception:
    print("|||")
' 2>/dev/null)"
  IFS='|' read -r fw_mac fw_model fw_type <<<"$parsed"

  case "$fw_type" in
    *Samsung*) ;;
    *) log "verify failed for $ip: type=${fw_type:-unknown} is not Samsung"; return 1 ;;
  esac
  if [ -n "$fw_mac" ] && [ "$fw_mac" != "$TV_MAC" ]; then
    log "verify failed for $ip: wifiMac=$fw_mac != $TV_MAC"
    return 1
  fi
  if [ -n "$TV_MODEL_HINT" ] && [ -n "$fw_model" ] && [[ "$fw_model" != *"$TV_MODEL_HINT"* ]]; then
    log "verify failed for $ip: modelName=$fw_model lacks '$TV_MODEL_HINT'"
    return 1
  fi
  log "verified office TV at $ip (model=$fw_model, mac=${fw_mac:-configured})"
  return 0
}

# Power state from device-info: on | off | unknown
tv_power_state() {
  local ip="$1" info out
  info="$(tv_device_info "$ip")"
  [ -n "$info" ] || { echo "unknown"; return; }
  out="$(printf '%s' "$info" | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
    print(str((d.get("device") or {}).get("PowerState") or "unknown").lower())
except Exception:
    print("unknown")
' 2>/dev/null)"
  [ -n "$out" ] || out="unknown"
  echo "$out"
}

# Resolve the TV IP. Sets TV_IP_VERIFIED=1 only when device-info confirms the TV.
# Falls back to MAC-matched ARP IP, then to the HA-configured address. Never
# picks an arbitrary host just because a port happens to be open.
resolve_tv_ip() {
  local arp_ip="" cand seen="" verified=""
  arp_ip="$(ip neigh show 2>/dev/null | awk -v mac="$TV_MAC" \
      'tolower($0) ~ tolower(mac) && $1 ~ /^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$/ {print $1; exit}')"
  if [ -z "$arp_ip" ]; then
    arp_ip="$(arp -an 2>/dev/null | awk -v mac="$TV_MAC" \
        'tolower($0) ~ tolower(mac) {gsub(/[()]/,"",$2); if ($2 ~ /^[0-9]+\./) {print $2; exit}}')"
  fi

  for cand in $arp_ip $TV_IP_CANDIDATES "$TV_IP_FALLBACK"; do
    [ -n "$cand" ] || continue
    case " $seen " in *" $cand "*) continue ;; esac
    seen="$seen $cand"
    if verify_tv_device "$cand"; then
      verified="$cand"
      break
    fi
  done

  if [ -n "$verified" ]; then
    TV_IP_VERIFIED=1
    echo "$verified"
    return 0
  fi
  TV_IP_VERIFIED=0
  if [ -n "$arp_ip" ]; then
    log "device-info unavailable; using MAC-matched ARP IP $arp_ip (TV in standby)"
    echo "$arp_ip"
    return 0
  fi
  log "device-info unavailable; using HA-configured TV IP $TV_IP_FALLBACK (TV appears off)"
  echo "$TV_IP_FALLBACK"
  return 0
}

# Return a verified IP, sending WOL and waiting if the TV is not responding.
resolve_tv_ip_or_wake() {
  local ip="" elapsed=0
  ip="$(resolve_tv_ip)"
  if [ "$TV_IP_VERIFIED" -eq 1 ]; then
    echo "$ip"
    return 0
  fi
  log "TV not responding at configured addresses; sending WOL for $TV_MAC"
  wake_tv
  while [ "$elapsed" -lt 60 ]; do
    sleep 3
    elapsed=$((elapsed + 3))
    ip="$(resolve_tv_ip)"
    if [ "$TV_IP_VERIFIED" -eq 1 ]; then
      log "TV verified at $ip after ${elapsed}s"
      echo "$ip"
      return 0
    fi
    if [ "$((elapsed % 15))" -eq 0 ] && [ "$elapsed" -lt 60 ]; then
      wake_tv
    fi
  done
  log "ERROR: office TV $TV_MAC did not become verifiable after WOL"
  return 1
}

# ---------------------------------------------------------------------------
# Reachability / key delivery
# ---------------------------------------------------------------------------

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

tv_appears_on() { tv_api_reachable "$1"; }

send_key_once_with_retries() {
  # Retry ONLY on transport failure. Never resend after successful delivery.
  local ip="$1" key="$2" attempts="${3:-15}" delay_s="${4:-2}" i code
  for i in $(seq 1 "$attempts"); do
    curl -s -m 3 -o /dev/null "http://$ip:8060/keypress/$key" >/dev/null 2>/dev/null
    code=$?
    if is_reachable_code "$code"; then
      log "key $key delivered to $ip via HTTP 8060 (attempt $i/$attempts, exit=$code)"
      return 0
    fi
    log "key $key not delivered to $ip via HTTP 8060 (attempt $i/$attempts, exit=$code)"
    [ "$i" -lt "$attempts" ] && sleep "$delay_s"
  done
  return 1
}

send_key_ws_once() {
  # Single WS attempt. No retry, to avoid accidental double-toggle/double-send.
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
    try: ws.recv()
    except Exception: pass
    payload = {"method":"ms.remote.control","params":{"Cmd":"Click","DataOfCmd":key,"Option":"false","TypeOfRemote":"SendRemoteKey"}}
    ws.send(json.dumps(payload))
    try:
        ws.settimeout(2); ws.recv()
    except Exception:
        pass
finally:
    try: ws.close()
    except Exception: pass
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
  local ip="$1" key="$2" http_attempts="${3:-15}" http_delay="${4:-2}"
  if send_key_ws_once "$ip" "$key"; then return 0; fi
  log "Falling back to HTTP 8060 for $key..."
  send_key_once_with_retries "$ip" "$key" "$http_attempts" "$http_delay"
}

send_power_toggle() {
  local ip="$1"
  send_key_reliable "$ip" "KEY_POWER" 10 2
}

# ---------------------------------------------------------------------------
# Consolidated power action
# ---------------------------------------------------------------------------

tv_power() {
  # Usage: tv_power on|off [unused-ip] [force:0|1]
  # The IP argument is ignored: always resolve/verify the TV ourselves.
  # ON: WOL -> verify PowerState -> discrete KEY_POWERON -> verified toggle
  #     fallback. Never turn the TV off because of a stale state file.
  # OFF: only toggle when PowerState says ON (or state file says ON).
  local desired="$1" force="${3:-0}" state ip pstate
  state="$(get_tv_state)"

  if ! ip="$(resolve_tv_ip_or_wake)"; then
    return 1
  fi

  if [ "$desired" = "on" ]; then
    pstate="$(tv_power_state "$ip")"
    if [ "$pstate" = "on" ]; then
      set_tv_state "on"
      log "SUCCESS: office TV already ON at $ip (PowerState=on; WOL/discovery succeeded)"
      return 0
    fi
    log "PowerState=$pstate at $ip; sending discrete KEY_POWERON"
    if send_key_reliable "$ip" "KEY_POWERON" 10 2; then
      sleep 5
      if [ "$(tv_power_state "$ip")" = "on" ]; then
        set_tv_state "on"
        log "SUCCESS: KEY_POWERON turned office TV ON at $ip"
        return 0
      fi
      log "KEY_POWERON was accepted but PowerState is not on; trying verified toggle once"
    else
      log "KEY_POWERON not delivered; trying verified toggle once"
    fi
    if [ "$pstate" = "off" ]; then
      if send_power_toggle "$ip"; then
        sleep 5
        if [ "$(tv_power_state "$ip")" = "on" ]; then
          set_tv_state "on"
          log "SUCCESS: KEY_POWER toggle turned office TV ON at $ip"
          return 0
        fi
      fi
    else
      log "PowerState unknown; refusing blind toggle (could turn TV off)"
    fi
    log "ERROR: could not confirm office TV is ON at $ip"
    return 1
  fi

  # desired = off
  pstate="$(tv_power_state "$ip")"
  if [ "$pstate" = "off" ] || { [ "$pstate" != "on" ] && [ "$state" = "off" ] && [ "$force" -eq 0 ]; }; then
    set_tv_state "off"
    log "Office TV already OFF at $ip (PowerState=$pstate); no toggle sent"
    return 0
  fi
  if [ "$pstate" = "unknown" ] && [ "$force" -eq 0 ]; then
    log "ERROR: PowerState unknown at $ip; refusing blind OFF toggle"
    return 1
  fi
  log "Sending KEY_POWER toggle to verified office TV $ip for OFF (PowerState=$pstate)"
  if send_power_toggle "$ip"; then
    set_tv_state "off"
    log "SUCCESS: OFF toggle delivered to verified TV $ip. state=off"
    return 0
  fi
  log "ERROR: OFF toggle not delivered to $ip"
  return 1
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
