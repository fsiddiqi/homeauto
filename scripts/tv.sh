#!/usr/bin/env bash
# Single control script for the office Samsung TV (UN43NU6900).
# Identity is pinned to MAC; IP is resolved via ARP + /api/v2 verification.
# WS 8002 is the only working key channel on this model (8060 refuses).
#
# Usage:
#   tv.sh on [--mark] [--youtube]   Wake + verify + send KEY_POWERON
#   tv.sh off [--ensure]            Stop player; optionally guard by marker; send OFF
#   tv.sh play                      Play one wall-art video, verify, then exit
#   tv.sh status                    Print resolved TV IP/MAC
set -u

TV_MAC="c0:48:e6:be:03:08"
TV_MODEL_HINT="NU6900"
TV_IP_FALLBACK="192.168.68.87"
TV_IP_CANDIDATES="192.168.68.87 192.168.68.82 192.168.68.75"
MARKER="/home/fs/.tv_on_$(date +%F)"
STOP_FILE="/home/fs/.office_tv_daily.stop"
PID_FILE="/home/fs/.office_tv_daily.pid"
TOKEN_FILE="${TV_TOKEN_FILE:-$HOME/.tv_token}"
[ -r "$TOKEN_FILE" ] || TOKEN_FILE="/home/fs/homeauto/.tv_token"

log() { echo "$(date '+%Y-%m-%d %H:%M:%S') [tv] $*" >&2; }

tv_device_info() {
  curl -s -m 3 "http://$1:8001/api/v2/" 2>/dev/null
}

verify_tv() {
  local ip="$1" info mac model typ
  info="$(tv_device_info "$ip")"
  [ -n "$info" ] || return 1
  read -r mac model typ < <(printf '%s' "$info" | python3 -c '
import json,sys
try:
 d=json.load(sys.stdin); dev=d.get("device") or {}
 print((dev.get("wifiMac") or "").lower(), "|", (dev.get("modelName") or ""), "|", (d.get("type") or ""))
except Exception:
 print("||")
' 2>/dev/null | tr -d '\n' | awk -F'|' '{gsub(/^ +| +$/,"",$1); gsub(/^ +| +$/,"",$2); gsub(/^ +| +$/,"",$3); print $1, $2, $3}')
  case "$typ" in *Samsung*) ;; *) return 1 ;; esac
  [ -n "$model" ] && [[ "$model" != *"$TV_MODEL_HINT"* ]] && return 1
  [ -n "$mac" ] && [ "$mac" != "$TV_MAC" ] && return 1
  log "verified office TV at $ip (model=$model, mac=${mac:-$TV_MAC})"
  return 0
}

arp_ip_for_mac() {
  ip neigh show 2>/dev/null | awk -v mac="$TV_MAC" 'tolower($0) ~ tolower(mac) && $1 ~ /^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$/ {print $1; exit}'
}

resolve_tv_ip() {
  local arp_ip cand seen=""
  arp_ip="$(arp_ip_for_mac)"
  for cand in $arp_ip $TV_IP_CANDIDATES $TV_IP_FALLBACK; do
    [ -n "$cand" ] || continue
    case " $seen " in *" $cand "*) continue ;; esac
    seen="$seen $cand"
    if verify_tv "$cand"; then echo "$cand"; return 0; fi
  done
  # Not verifiable (standby) - return MAC-matched ARP or fallback, but signal unverified via exit 2.
  if [ -n "$arp_ip" ]; then echo "$arp_ip"; return 2; fi
  echo "$TV_IP_FALLBACK"; return 2
}

wake_tv() {
  local mac="$TV_MAC"
  command -v etherwake >/dev/null 2>&1 && { etherwake -i wlan0 "$mac" >/dev/null 2>&1 || etherwake "$mac" >/dev/null 2>&1 || true; }
  TV_WOL_MAC="$mac" python3 - <<'PY' >/dev/null 2>&1 || true
import os, socket
mac=os.environ.get("TV_WOL_MAC","c0:48:e6:be:03:08").replace(":","").lower()
payload=bytes.fromhex("ff"*6 + mac*16)
for addr in ("255.255.255.255","192.168.68.255"):
    try:
        s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); s.setsockopt(socket.SOL_SOCKET,socket.SO_BROADCAST,1)
        s.sendto(payload,(addr,9)); s.close()
    except Exception: pass
PY
  log "WOL sent for $mac"
}

send_key() {
  local ip="$1" key="$2" attempts="${3:-8}" delay_s="${4:-2}" i
  [ -n "$ip" ] || { log "ERROR: empty TV IP for $key"; return 1; }
  [ -r "$TOKEN_FILE" ] || { log "ERROR: no TV token file ($TOKEN_FILE)"; return 1; }
  for i in $(seq 1 "$attempts"); do
    if TV_IP="$ip" TV_KEY="$key" TV_TOKEN_FILE="$TOKEN_FILE" python3 - <<'PY' >/dev/null 2>&1
import base64,json,os,ssl,sys
ip=os.environ['TV_IP']; key=os.environ['TV_KEY']; token=open(os.environ['TV_TOKEN_FILE']).read().strip()
if not token: raise SystemExit(2)
import websocket
name=base64.b64encode(b"homeauto").decode()
url=f"wss://{ip}:8002/api/v2/channels/samsung.remote.control?name={name}&token={token}"
ws=websocket.create_connection(url,timeout=5,sslopt={"cert_reqs":ssl.CERT_NONE})
try:
    try: ws.settimeout(2); ws.recv()
    except Exception: pass
    ws.send(json.dumps({"method":"ms.remote.control","params":{"Cmd":"Click","DataOfCmd":key,"Option":"false","TypeOfRemote":"SendRemoteKey"}}))
    try: ws.settimeout(2); ws.recv()
    except Exception: pass
finally:
    try: ws.close()
    except Exception: pass
PY
    then
      log "key $key delivered to $ip via WS 8002 (attempt $i/$attempts)"
      return 0
    fi
    [ "$i" -lt "$attempts" ] && sleep "$delay_s"
  done
  log "key $key NOT delivered to $ip after $attempts attempts"
  return 1
}

tv_api_reachable() {
  local ip="$1" code
  code=$(curl -s -m 2 -o /dev/null "http://$ip:8001/api/v2/" >/dev/null 2>/dev/null; echo $?)
  [ "$code" = "0" ] || [ "$code" = "52" ]
}

resolve_or_wake() {
  local ip rc elapsed=0
  ip="$(resolve_tv_ip)"; rc=$?
  if [ "$rc" -eq 0 ]; then echo "$ip"; return 0; fi
  log "TV not verified; sending WOL (last candidate $ip)"
  wake_tv
  while [ "$elapsed" -lt 45 ]; do
    sleep 3; elapsed=$((elapsed+3))
    ip="$(resolve_tv_ip)"; rc=$?
    if [ "$rc" -eq 0 ]; then log "TV verified at $ip after ${elapsed}s"; echo "$ip"; return 0; fi
  done
  log "ERROR: TV $TV_MAC not verifiable after WOL (${elapsed}s)"
  return 1
}

stop_player() {
  touch "$STOP_FILE" 2>/dev/null || true
  if [ -f "$PID_FILE" ]; then
    local pid; pid="$(cat "$PID_FILE" 2>/dev/null || true)"
    case "$pid" in ''|*[!0-9]*) ;; *) kill "$pid" 2>/dev/null || true ;; esac
    rm -f "$PID_FILE" 2>/dev/null || true
  fi
  pkill -f '/home/fs/homeauto/scripts/office-tv-daily.py' 2>/dev/null || true
}

mark_on() { printf '%s\n' "$(date '+%F %T')" > "$MARKER" 2>/dev/null || true; }
clear_mark() { rm -f "$MARKER" 2>/dev/null || true; }

youtube_state() {
  curl -s -m 3 "http://$1:8080/ws/apps/YouTube" 2>/dev/null \
    | sed -n 's/.*<state>\([^<]*\)<\/state>.*/\1/p'
}

reset_youtube() {
  # YouTube ignores Lounge play_video when an old autoplay video is active.
  # Force it to a clean stopped state first, then relaunch. Proven on this TV.
  local ip="$1" state="" i
  [ -r "$TOKEN_FILE" ] || { log "No token file; cannot reset YouTube"; return 1; }
  TV_IP="$ip" TV_TOKEN_FILE="$TOKEN_FILE" python3 - <<'PY' >/dev/null 2>&1 || true
import base64,json,os,ssl,time,websocket
ip=os.environ['TV_IP']; token=open(os.environ['TV_TOKEN_FILE']).read().strip()
url="wss://%s:8002/api/v2/channels/samsung.remote.control?name=%s&token=%s" % (
    ip, base64.b64encode(b"homeauto").decode(), token)
ws=websocket.create_connection(url,timeout=6,sslopt={"cert_reqs":ssl.CERT_NONE})
def key(k):
    ws.send(json.dumps({"method":"ms.remote.control","params":{"Cmd":"Click","DataOfCmd":k,"Option":"false","TypeOfRemote":"SendRemoteKey"}}))
    try: ws.settimeout(2); ws.recv()
    except Exception: pass
try: ws.settimeout(2); ws.recv()
except Exception: pass
for k in ("KEY_EXIT","KEY_EXIT","KEY_HOME","KEY_EXIT"):
    key(k); time.sleep(1)
try: ws.close()
except Exception: pass
PY
  for i in $(seq 1 12); do
    state="$(youtube_state "$ip")"
    if [ "$state" = "stopped" ]; then
      log "YouTube reset to stopped state (after ${i}s)"
      return 0
    fi
    sleep 1
  done
  log "WARN: YouTube not confirmed stopped (state=${state:-unknown}); continuing"
  return 0
}

launch_youtube() {
  local ip="$1" code
  code="$(curl -s -m 10 -o /dev/null -w '%{http_code}' -X POST \
    "http://$ip:8080/ws/apps/YouTube" -H 'Content-Type: application/json' \
    --data '{}' 2>/dev/null)"
  if [ "$code" = "201" ] || [ "$code" = "200" ]; then
    log "YouTube launched via DIAL ($ip, http=$code)"
    return 0
  fi
  log "WARN: YouTube DIAL launch returned http=$code"
  return 1
}

cmd_on() {
  local do_mark=0 do_yt=0
  for a in "$@"; do
    case "$a" in --mark) do_mark=1 ;; --youtube) do_yt=1 ;; esac
  done
  local ip
  ip="$(resolve_or_wake)" || return 1
  send_key "$ip" "KEY_POWERON" 8 2 || log "WARN: KEY_POWERON not delivered (TV may already be on)"
  [ "$do_mark" -eq 1 ] && mark_on
  if [ "$do_yt" -eq 1 ]; then
    sleep 5
    ip="$(resolve_tv_ip)" || return 1
    if launch_youtube "$ip"; then log "YouTube launch sent to $ip"; else log "WARN: YouTube launch failed"; fi
  fi
  log "ON complete (ip=$ip)"
}

cmd_off() {
  local ensure=0
  for a in "$@"; do case "$a" in --ensure|ensure) ensure=1 ;; esac; done
  log "OFF requested (ensure=$ensure, mac=$TV_MAC)"
  if [ "$ensure" -eq 1 ] && [ ! -f "$MARKER" ]; then
    log "no TV-on marker for today; no OFF action"
    stop_player
    clear_mark
    exit 0
  fi
  stop_player
  local ip rc
  ip="$(resolve_tv_ip)"; rc=$?
  if [ "$rc" -ne 0 ]; then
    log "Cannot verify office TV identity; refusing power toggle"
    return 1
  fi
  if ! tv_api_reachable "$ip"; then
    log "TV not reachable at $ip; already off/unreachable"
    clear_mark
    exit 0
  fi
  # This NU6900 ignores KEY_POWEROFF but accepts KEY_POWER toggle.
  # Safe because we only run when explicitly requested / marker-gated and player is stopped.
  if send_key "$ip" "KEY_POWER" 8 2; then
    clear_mark
    log "OFF complete (key delivered to $ip)"
    exit 0
  fi
  log "FAILED: OFF key not delivered to $ip"
  exit 1
}

cmd_play() {
  local ip
  ip="$(resolve_or_wake)" || return 1
  # Cron wakes before this, but a manual play may find the TV asleep.
  send_key "$ip" "KEY_POWERON" 8 2 || log "WARN: KEY_POWERON not delivered (TV may already be on)"
  mark_on
  # A stale autoplay video causes Lounge play_video to be silently ignored.
  # Reset YouTube to a clean state before launching/playing.
  reset_youtube "$ip"
  if launch_youtube "$ip"; then
    log "YouTube launched at $ip"
  else
    log "WARN: YouTube launch failed; continuing"
  fi

  PYTHONPATH="$(cd "$(dirname "$0")" && pwd)${PYTHONPATH:+:$PYTHONPATH}" TV_IP="$ip" python3 - <<'PY'
import asyncio, json, os, random, time, urllib.parse, urllib.request, xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
import yaml
from office_playback import verify_progress, wait_for_playing
from pyytlounge import EventListener, YtLoungeApi

NS = "urn:dial-multiscreen-org:schemas:dial"
CONFIG = Path(os.environ.get("OFFICE_TV_DAILY_CONFIG", "/home/fs/homeauto/config/office-tv-daily.yaml"))
IP = os.environ["TV_IP"]

def log(msg):
    print(datetime.now().strftime("%Y-%m-%d %H:%M:%S") + " [tv-play] " + msg, flush=True)

def parse_start(value):
    text = str(value or "").strip()
    if not text:
        return 0
    if text.endswith("s"):
        text = text[:-1]
    try:
        return int(float(text))
    except ValueError:
        pass
    total = 0
    try:
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total
    except ValueError:
        return 0

def parse_video(entry):
    url = str((entry or {}).get("url", "")).strip()
    parsed = urllib.parse.urlparse(url)
    query = urllib.parse.parse_qs(parsed.query)
    vid = (query.get("v") or [None])[0]
    if not vid and parsed.netloc.endswith("youtu.be"):
        vid = parsed.path.strip("/").split("/")[0]
    if not vid:
        return None
    start = parse_start((query.get("t") or [None])[0] or entry.get("start_seconds"))
    return {"url": url, "id": vid, "start": start}

def load_history(path):
    try:
        data = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return []
    if isinstance(data, dict):
        return data.get("plays") or []
    return data if isinstance(data, list) else []

def record_play(choice, path, keep_last):
    history = load_history(path)
    history.append({"url": choice["url"], "id": choice["id"],
                    "played_at": datetime.now().isoformat(timespec="seconds")})
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps({"plays": history[-keep_last:]}, indent=2) + "\n")
    tmp.replace(path)

cfg = yaml.safe_load(CONFIG.read_text()) or {}
if not cfg.get("enabled", True):
    log("config disabled; no play")
    raise SystemExit(1)
videos = [v for v in (parse_video(e) for e in (cfg.get("videos") or [])) if v]
if not videos:
    log("no valid videos in config")
    raise SystemExit(1)
rotation = cfg.get("rotation") or {}
history_path = Path(rotation.get("history_file", "/home/fs/.office_tv_youtube_history.json"))
keep_last = int(rotation.get("keep_last", 200) or 200)
recent_n = int(rotation.get("avoid_last_n", 3) or 0)
history = load_history(history_path)
recent = history[-recent_n:] if recent_n else []
recent_urls = {str(h.get("url") or "") for h in recent}
recent_ids = {str(h.get("id") or "") for h in recent}
pool = [v for v in videos if v["url"] not in recent_urls and v["id"] not in recent_ids]
if not pool:
    pool = [v for v in videos if v["url"] not in recent_urls] or videos
choice = random.choice(pool)
log("selected %s (id=%s start=%ss)" % (choice["url"], choice["id"], choice["start"]))

screen_id = ""
for attempt in range(15):
    try:
        root = ET.fromstring(urllib.request.urlopen("http://%s:8080/ws/apps/YouTube" % IP, timeout=5).read())
        screen_id = (root.findtext(".//{%s}screenId" % NS) or "").strip()
    except Exception:
        screen_id = ""
    if screen_id:
        log("YouTube screenId ready after %ss" % (attempt * 2))
        break
    time.sleep(2)
if not screen_id:
    log("no YouTube screenId after 30s; cannot play")
    raise SystemExit(1)

class Listener(EventListener):
    def __init__(self):
        super().__init__()
        self.ready = asyncio.Event()
        self.seen = asyncio.Event()
        self.updates = asyncio.Queue()
    async def now_playing_changed(self, event):
        # Any now-playing event (even Stopped) means the Lounge session is live.
        self.ready.set()
        # Only accept confirmation for the video we actually requested; stale
        # events from the previous video must not count.
        state = getattr(event, "state", None)
        state_name = str(getattr(state, "name", state)).upper()
        video_id = str(getattr(event, "video_id", "") or "")
        self.updates.put_nowait(event)
        if state_name == "PLAYING" and video_id == choice["id"]:
            self.seen.set()

    async def playback_state_changed(self, event):
        self.ready.set()

listener = Listener()

async def main():
    async with YtLoungeApi("homeauto-play", listener) as api:
        if not await api.pair_with_screen_id(screen_id):
            raise RuntimeError("Lounge pairing failed")
        if not await api.connect():
            raise RuntimeError("Lounge connect failed")
        sub = asyncio.create_task(api.subscribe())
        # A freshly launched YouTube ignores play_video until its player is
        # live. Wait for any Lounge event first (Stopped is fine).
        try:
            await asyncio.wait_for(listener.ready.wait(), timeout=15)
            log("Lounge session ready")
        except asyncio.TimeoutError:
            log("WARN: no Lounge ready event; attempting play anyway")
        confirmed = False
        for attempt in range(3):
            listener.seen.clear()
            ok = await api.play_video(choice["id"])
            log("play_video(%s) attempt %d -> %s" % (choice["id"], attempt + 1, ok))
            if ok:
                try:
                    await asyncio.wait_for(wait_for_playing(api, listener.seen), timeout=25)
                    confirmed = True
                    break
                except asyncio.TimeoutError:
                    log("no playback event after attempt %d; retrying" % (attempt + 1))
            await asyncio.sleep(3)
        if not confirmed:
            raise RuntimeError("play_video never confirmed after 3 attempts")
        position = await verify_progress(api, listener.updates, choice["id"], choice["start"])
        log("verified post-seek playback at %.1fs" % position)
        record_play(choice, history_path, keep_last)
        sub.cancel()

try:
    asyncio.run(asyncio.wait_for(main(), 150))
except Exception as exc:
    log("PLAY FAILED: %s: %s" % (type(exc).__name__, str(exc)[:180]))
    raise SystemExit(1)
log("PLAY OK %s" % choice["url"])
PY
  local rc=$?
  if [ "$rc" -eq 0 ]; then log "play complete"; else log "play failed (rc=$rc)"; fi
  return "$rc"
}

cmd_status() {
  local ip rc
  ip="$(resolve_tv_ip)"; rc=$?
  echo "mac=$TV_MAC ip=$ip verified=$([ $rc -eq 0 ] && echo yes || echo no) reachable=$(tv_api_reachable "$ip" && echo yes || echo no) marker=$([ -f "$MARKER" ] && echo yes || echo no) player=$( [ -f "$PID_FILE" ] && echo pid:$(cat "$PID_FILE" 2>/dev/null) || echo no )"
}

# Scheduled wake and play share the switch. Manual and birthday power stay independent.
if [[ "${1:-}" == play || "${1:-}" == scheduled-wake ]]; then
  python3 - "${OFFICE_TV_DAILY_CONFIG:-/home/fs/homeauto/config/office-tv-daily.yaml}" <<'PYCONFIG'
import sys
import yaml
with open(sys.argv[1]) as file:
    cfg = yaml.safe_load(file)
if cfg.get("enabled", True) is False:
    sys.exit(3)
if cfg.get("enabled", True) is not True or not cfg.get("videos"):
    sys.exit("Invalid office schedule or empty video list")
PYCONFIG
  case $? in
    0) ;;
    3) log "office schedule disabled"; exit 0 ;;
    *) log "invalid office schedule"; exit 2 ;;
  esac
fi

case "${1:-}" in
  scheduled-wake) cmd_on --mark ;;
  on) shift; cmd_on "$@" ;;
  off) shift; cmd_off "$@" ;;
  play) shift; cmd_play "$@" ;;
  status) shift; cmd_status "$@" ;;
  *) echo "Usage: $0 {on|off|play|status} [--mark] [--youtube] [--ensure]" >&2; exit 2 ;;
esac
