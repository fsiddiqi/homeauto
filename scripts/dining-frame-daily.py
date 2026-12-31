#!/usr/bin/env python3
"""Dining Room Frame: weekday random Jellyfin home videos (4:00-6:00 PM).

Scope: the TCL Roku TV named "Dining room frame" only (ECP on port 8060).
It never touches the office Samsung TV.

Typical use (cron, weekdays):
    dining-frame-now.sh --loop

Manual:
    dining-frame-now.sh                 # one random video
    dining-frame-now.sh --loop          # until end_time (18:00)
    dining-frame-now.sh --loop --until 17:00
    dining-frame-now.sh --dry-run

Behaviour:
  * wakes the TV (Wake-on-WLAN, then ECP power fallbacks) if asleep
  * skips the day when the TV is already in use (unless --force)
  * plays random videos from the configured Jellyfin library, back-to-back
  * mutes the TV
  * backs off immediately if someone pauses/exits/turns the TV off
  * powers the TV off when the loop reaches end_time
"""

import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import random
import re
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

CFG_PATH = (
    os.environ.get("DINING_FRAME_CONFIG")
    or "/home/fs/homeauto/config/dining-frame.yaml"
)
STATE_PATH = os.environ.get("DINING_FRAME_STATE") or "/home/fs/homeauto/dining-frame-state.json"
LOCK_PATH = os.environ.get("DINING_FRAME_LOCK") or "/home/fs/homeauto/.dining-frame.lock"

ECP_PORT = 8060
ROKU_IP = "192.168.68.59"
JELLYFIN_CHANNEL = "592369"

PLAY, PAUSE, BUFFER, CLOSED = "play", "pause", "buffering", "close"

# Per Roku's ECP docs, power-mode is "PowerOn" only while the TV is on. A TV
# in standby reports "Ready" and, with Fast TV Start, keeps answering ECP.
# "DisplayOff"/"Headless" are also not-on states.
ON_MODES = ("PowerOn",)
OFF_MODES = ("Ready", "DisplayOff", "Headless", "Off")

# The Roku home screen shows up as either the "Roku Dynamic Menu" (type=home)
# or "Native UI" (id=native-ui, type=appl, ui-location=home). The Backdrops
# screensaver (id=773622) is also an idle state, not somebody using the TV.
HOME_APP_IDS = ("562859", "native-ui", "773622")


def is_home_app(app):
    """True for the Roku home screen or a screensaver (i.e. not a real app)."""
    if not app:
        return True
    app_type = (app.get("type") or "").lower()
    app_id = str(app.get("id") or "")
    ui_location = (app.get("ui-location") or "").lower()
    name = (app.get("name") or "").lower()
    return (
        app_type == "home"
        or ui_location == "home"
        or app_id in HOME_APP_IDS
        or "screensaver" in app_type
        or "screensaver" in name
        or "backdrops" in name
    )


def log(msg):
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"{now} [dining-frame] {msg}", flush=True)


# --------------------------------------------------------------------------
# Config / state
# --------------------------------------------------------------------------

def _scalar(text):
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        return text[1:-1]
    low = text.lower()
    if low in ("true", "yes", "on"):
        return True
    if low in ("false", "no", "off"):
        return False
    if low in ("", "null", "~"):
        return None
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        pass
    return text


def _value(text):
    text = text.strip()
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        return [] if not inner else [_scalar(part) for part in inner.split(",")]
    return _scalar(text)


def _strip_comment(line):
    out = []
    quote = None
    for index, char in enumerate(line):
        if quote:
            if char == quote:
                quote = None
            out.append(char)
        elif char in "\"'":
            quote = char
            out.append(char)
        elif char == "#" and (index == 0 or line[index - 1].isspace()):
            break
        else:
            out.append(char)
    return "".join(out)


def load_yaml_simple(path):
    """Minimal fallback parser: flat keys, scalars, inline lists, comments."""
    data = {}
    with open(path) as handle:
        for raw in handle:
            line = _strip_comment(raw.rstrip("\n"))
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or line[0].isspace():
                continue
            if ":" not in line:
                continue
            key, val = line.split(":", 1)
            data[key.strip()] = _value(val)
    return data


def load_config(path):
    try:
        import yaml  # PyYAML is installed on the server
    except ImportError:
        return load_yaml_simple(path)
    with open(path) as handle:
        return yaml.safe_load(handle) or {}


def load_state():
    if not os.path.exists(STATE_PATH):
        return {}
    try:
        with open(STATE_PATH) as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return {}


def save_state(state):
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w") as handle:
        json.dump(state, handle, indent=2)
    os.replace(tmp, STATE_PATH)


# --------------------------------------------------------------------------
# Jellyfin
# --------------------------------------------------------------------------

def http_json(url, headers, timeout=20):
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def read_api_key(cfg):
    path = cfg.get("jellyfin_api_key_file") or "/home/fs/homeauto/.jellyfin_api_key"
    if not os.path.exists(path):
        log(f"missing Jellyfin API key file: {path}")
        return None
    with open(path) as handle:
        return handle.read().strip()


def _ext(item):
    return (item.get("Path") or "").lower().rsplit(".", 1)[-1]


def eligible_items(cfg, items):
    """Shared static filters for the player and read-only inventory."""
    exts = [str(x).lower().lstrip(".") for x in (cfg.get("include_extensions") or [])]
    if exts:
        items = [i for i in items if _ext(i) in exts]

    excludes = [
        str(x).lower()
        for x in (cfg.get("exclude_path_contains") or [])
        if str(x).strip()
    ]
    if excludes:
        items = [
            i
            for i in items
            if not any(x in (i.get("Path") or "").lower() for x in excludes)
        ]

    min_sec = float(cfg.get("min_duration_seconds") or 0)
    if min_sec > 0:
        min_ticks = int(min_sec * 10_000_000)
        items = [i for i in items if (i.get("RunTimeTicks") or 0) >= min_ticks]

    max_min = int(cfg.get("max_duration_minutes") or 0)
    if max_min > 0:
        max_ticks = max_min * 60 * 10_000_000
        items = [i for i in items if (i.get("RunTimeTicks") or 0) <= max_ticks]

    return items


def catalogue_items(cfg, items):
    with open(cfg["catalogue_file"]) as handle:
        catalogue = json.load(handle)
    if catalogue["schema"] != "dining-frame-catalogue/v1":
        raise ValueError("unsupported catalogue schema")
    entries = catalogue["entries"]
    root = Path(cfg.get("catalogue_media_root") or "/media/Media").resolve()
    matched = []
    for item in items:
        entry = entries.get(item["Id"])
        if (not entry or entry["path"] != item.get("Path")
                or entry["runtime_ticks"] != item.get("RunTimeTicks")):
            continue
        try:
            rel = Path(entry["path"]).relative_to("/media")
            path = (root / rel).resolve()
            if not path.is_relative_to(root) or not path.is_file():
                continue
            with path.open("rb") as source:
                stat = os.fstat(source.fileno())
                if (stat.st_size, stat.st_mtime_ns) != (entry["size"], entry["mtime_ns"]):
                    continue
                head = source.read(65536)
                source.seek(max(0, stat.st_size - 65536))
                digest = hashlib.sha256(head + source.read(65536)).hexdigest()
                if digest == entry["sample_sha256"]:
                    matched.append(item)
        except (OSError, ValueError):
            continue
    return matched


def pick_item(cfg, api_key, exclude_ids):
    """Pick one filtered random item and remember it in the state file."""
    base = str(cfg["jellyfin_url"]).rstrip("/")
    params = {
        "Recursive": "true",
        # Fetch the whole library and filter locally. A random 100-item sample
        # can contain zero eligible clips (only ~60 of 882 qualify), which made
        # runs fail intermittently with "no candidates".
        "Limit": "5000",
        "IncludeItemTypes": ",".join(
            str(x) for x in (cfg.get("include_item_types") or ["Video"])
        ),
        "Fields": "Path,RunTimeTicks,MediaType",
    }
    if cfg.get("parent_id"):
        params["ParentId"] = str(cfg["parent_id"])
    if cfg.get("jellyfin_user_id"):
        params["userId"] = str(cfg["jellyfin_user_id"])

    url = base + "/Items?" + urllib.parse.urlencode(params)
    try:
        items = (http_json(url, {"X-Emby-Token": api_key}) or {}).get("Items", [])
    except Exception as exc:  # network / auth / JSON
        log(f"Jellyfin query failed: {exc}")
        return None

    if not items:
        log("Jellyfin returned no items (check parent_id / user id / API key)")
        return None

    items = eligible_items(cfg, items)
    if cfg.get("catalogue_file"):
        try:
            items = catalogue_items(cfg, items)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            log("cannot read dining frame catalogue")
            return None
        if not items:
            log("catalogue has no current eligible entries")
            return None
    items = [i for i in items if i.get("Id") not in exclude_ids]

    if not items:
        log("no candidates after filters and session exclusions")
        return None

    state = load_state()
    recent = state.get("recent_ids", [])
    avoid = int(cfg.get("avoid_recent") or 0)
    fresh = [i for i in items if i.get("Id") not in recent[:avoid]]
    if fresh:
        items = fresh

    # Do not touch history here: a failed launch or a video that never starts
    # must not burn the pick. record_play() commits it once playback is real.
    return random.choice(items)


def record_play(item):
    """Commit a pick to history only after it actually started playing."""
    state = load_state()
    recent = state.get("recent_ids", [])
    item_id = item.get("Id")
    state["recent_ids"] = ([item_id] + [x for x in recent if x != item_id])[:50]
    state["last_played"] = {
        "id": item_id,
        "name": item.get("Name"),
        "path": item.get("Path"),
        "ts": datetime.datetime.now().isoformat(),
    }
    save_state(state)


# --------------------------------------------------------------------------
# Roku ECP
# --------------------------------------------------------------------------

def ecp_url(path):
    return f"http://{ROKU_IP}:{ECP_PORT}{path}"


def ecp_get(path, timeout=5):
    try:
        with urllib.request.urlopen(ecp_url(path), timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as exc:
        return exc.code, ""
    except Exception as exc:
        return None, str(exc)[:120]


def ecp_post(path, timeout=5):
    req = urllib.request.Request(ecp_url(path), data=b"", method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status
    except urllib.error.HTTPError as exc:
        return exc.code
    except Exception as exc:
        return None


def get_xml(path):
    status, body = ecp_get(path)
    if status is None or status >= 400 or not body.strip():
        return None
    try:
        return ET.fromstring(body)
    except ET.ParseError:
        return None


def _ms(text):
    if not text:
        return None
    match = re.search(r"(\d+)", text)
    return int(match.group(1)) if match else None


def power_mode():
    root = get_xml("/query/device-info")
    return (root.findtext("power-mode") if root is not None else None) or "unknown"


def active_app():
    root = get_xml("/query/active-app")
    if root is None:
        return None
    app = root.find("app")
    if app is None:
        return None
    info = dict(app.attrib)
    # Roku puts the display name in element text, not a "name" attribute:
    # <app id="773622" type="appl">Backdrops</app>. Keep both forms so the
    # in-use check and logs see the real app name.
    name = (app.text or "").strip()
    if name:
        info.setdefault("name", name)
    return info


def media_state():
    root = get_xml("/query/media-player")
    if root is None:
        return None
    return {
        "state": root.get("state") or "unknown",
        "error": root.get("error") or "false",
        "position_ms": _ms(root.findtext("position")),
        "duration_ms": _ms(root.findtext("duration")),
    }


def media_playing(st):
    """True only for active playback; a clip stuck at its end counts as idle.

    Roku keeps reporting state=play after a video finishes, with position >=
    duration. Treating that as "in use" made the whole run skip.
    """
    if not st or st.get("state") not in (PLAY, PAUSE, BUFFER):
        return False
    pos = st.get("position_ms") or 0
    dur = st.get("duration_ms") or 0
    if dur > 0 and (pos >= dur - 3000 or pos / dur >= 0.99):
        return False
    return True


def audio_state():
    root = get_xml("/query/audio-device")
    if root is None:
        return None
    global_node = root.find("global")
    if global_node is None:
        return None
    volume = global_node.findtext("volume")
    try:
        volume = int(volume) if volume is not None else None
    except ValueError:
        volume = None
    return {
        "muted": (global_node.findtext("muted") or "").lower() == "true",
        "volume": volume,
    }


def wait_for_on(timeout):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if power_mode() in ON_MODES:
            return True
        time.sleep(1)
    return False


def wait_for_off(timeout):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if power_mode() in OFF_MODES:
            return True
        time.sleep(1)
    return False


def wait_for_reachable(timeout):
    """Return the first known power mode (on or off) within timeout."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        mode = power_mode()
        if mode in ON_MODES or mode in OFF_MODES:
            return mode
        time.sleep(1)
    return "unknown"


def send_wol(mac):
    cleaned = re.sub(r"[^0-9a-fA-F]", "", mac or "")
    if len(cleaned) != 12:
        log(f"invalid MAC for WOL: {mac!r}")
        return False
    packet = b"\xff" * 6 + bytes.fromhex(cleaned) * 16
    prefix = ".".join(ROKU_IP.split(".")[:3])
    targets = ["255.255.255.255", f"{prefix}.255"]
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for target in targets:
            for port in (9, 7):
                sock.sendto(packet, (target, port))
        return True
    except OSError as exc:
        log(f"WOL send failed: {exc}")
        return False
    finally:
        sock.close()


def wake_tv(cfg):
    mode = power_mode()
    log(f"power-mode={mode}")
    if mode in ON_MODES:
        return True

    # Not reachable (deep standby): magic packet first. Fast TV Start normally
    # keeps it reachable as "Ready", so this path is the fallback.
    if mode not in OFF_MODES:
        log("TV unreachable; sending Wake-on-WLAN magic packet")
        send_wol(cfg.get("roku_mac"))
        mode = wait_for_reachable(40)
        log(f"after WOL: power-mode={mode}")
        if mode in ON_MODES:
            log("TV woke via WOL")
            return True
        if mode not in OFF_MODES:
            log("TV still unreachable after WOL")
            return False

    # Reachable but off. PowerOn is idempotent, so it can never turn a TV off.
    log("TV is off; sending ECP PowerOn")
    ecp_post("/keypress/PowerOn")
    if wait_for_on(30):
        log("TV is on")
        return True

    # A few models ignore PowerOn in standby; one toggle is the safe fallback
    # because we just confirmed it was off.
    if power_mode() in OFF_MODES:
        log("PowerOn did not take; sending one ECP Power toggle")
        ecp_post("/keypress/Power")
        if wait_for_on(25):
            log("TV is on")
            return True

    log("could not wake TV")
    return False


def ensure_muted(cfg):
    if not cfg.get("mute", True):
        return
    state = audio_state()
    if state is None:
        log("could not read audio state; leaving volume untouched")
        return
    if state["muted"] or state["volume"] == 0:
        log(f"already silent (muted={state['muted']}, volume={state['volume']})")
        return
    ecp_post("/keypress/VolumeMute")
    time.sleep(1)
    after = audio_state()
    if after and after["muted"]:
        log("muted TV")
    else:
        log("mute key sent but TV still reports unmuted")


def tv_in_use():
    if power_mode() in OFF_MODES:
        return False, "TV is off"
    st = media_state()
    if media_playing(st):
        return True, f"media {st['state']}"
    app = active_app()
    if app is None:
        return True, "active app unknown"
    if is_home_app(app):
        return False, "home screen / screensaver"
    if str(app.get("id")) == JELLYFIN_CHANNEL:
        return False, "Jellyfin open but idle"
    return True, f"{app.get('name')} ({app.get('type')})"


def launch_item(item):
    media_type = str(item.get("MediaType") or item.get("Type") or "Video").lower()
    if media_type not in ("video", "movie", "episode"):
        media_type = "video"
    query = urllib.parse.urlencode(
        {"contentId": item.get("Id"), "MediaType": media_type}
    )
    status = ecp_post(f"/launch/{JELLYFIN_CHANNEL}?{query}", timeout=10)
    log(
        f"launch status={status} channel={JELLYFIN_CHANNEL} "
        f"contentId={item.get('Id')} MediaType={media_type}"
    )
    return status


def wait_for_start(deadline, timeout=90):
    start = time.time()
    # deadline is a datetime (end_dt), not a POSIX timestamp.
    while datetime.datetime.now() < deadline and time.time() - start < timeout:
        st = media_state()
        if media_playing(st):
            return "playing", st
        # After the app has had time to open, a non-Jellyfin foreground app
        # means somebody else is using the TV.
        if time.time() - start > 15:
            app = active_app()
            if app and not is_home_app(app) and str(app.get("id")) != JELLYFIN_CHANNEL:
                return "taken_over", st
        time.sleep(2)
    if datetime.datetime.now() >= deadline:
        return "end_time", None
    return "timeout", media_state()


def monitor(deadline):
    """Watch one video until it ends. Returns (reason, state)."""
    saw_play = False
    last_pos = 0
    last_dur = 0
    paused_since = None
    buffering_since = None
    closed_polls = 0
    last_device_check = 0.0
    off_checks = 0
    away_checks = 0

    while True:
        # deadline is a datetime (end_dt), not a POSIX timestamp.
        if datetime.datetime.now() >= deadline:
            return "end_time", None
        now = time.time()

        if now - last_device_check >= 10:
            last_device_check = now
            # Require two consecutive reads so a network blip does not look
            # like the user turning the TV off or switching apps.
            if power_mode() in ON_MODES:
                off_checks = 0
            else:
                off_checks += 1
                if off_checks >= 2:
                    return "tv_off", None
            app = active_app()
            if app:
                away = (
                    not is_home_app(app)
                    and str(app.get("id")) != JELLYFIN_CHANNEL
                )
                if away:
                    away_checks += 1
                    if away_checks >= 2:
                        return "user_left", None
                else:
                    away_checks = 0

        st = media_state()
        if st is None:
            time.sleep(5)
            continue

        state = st["state"]
        pos = st.get("position_ms") or 0
        dur = st.get("duration_ms") or 0

        if state == PLAY:
            saw_play = True
            paused_since = None
            buffering_since = None
            closed_polls = 0
            if dur:
                # A different duration means the app auto-advanced to a new
                # item; start position tracking over for it.
                if last_dur and abs(dur - last_dur) > 10000:
                    last_pos = pos
                elif pos < last_pos - 10000:
                    # Replay / backward seek: drop the old high-water mark so
                    # the next poll does not falsely declare "finished".
                    last_pos = pos
                last_dur = dur
            else:
                last_dur = 0
            last_pos = max(last_pos, pos)
            if dur > 0 and pos >= dur - 3000:
                return "finished", st
        elif state == BUFFER:
            paused_since = None
            if buffering_since is None:
                buffering_since = now
            elif now - buffering_since >= 90:
                return "buffer_stall", st
        elif state == PAUSE:
            buffering_since = None
            if paused_since is None:
                paused_since = now
            elif now - paused_since >= 20:
                return "paused", st
        elif state in ("close", "none", "idle", "unknown"):
            buffering_since = None
            if saw_play:
                near_end = last_dur > 0 and (
                    last_pos >= last_dur - 20000
                    or last_pos / max(last_dur, 1) >= 0.9
                )
                return ("finished" if near_end else "user_stopped"), st
            closed_polls += 1
            if closed_polls >= 4:
                return "never_started", st
        elif state == "error" or str(st.get("error")).lower() == "true":
            return "error", st

        time.sleep(5)


def still_ours():
    if power_mode() in OFF_MODES:
        return True
    app = active_app()
    if app is None:
        return False
    if is_home_app(app):
        return True
    return str(app.get("id")) == JELLYFIN_CHANNEL


def power_off_tv():
    mode = power_mode()
    if mode in OFF_MODES:
        log("TV is already off")
        return True
    if mode not in ON_MODES:
        log(f"power-mode={mode}; refusing to send power commands")
        return False

    # Explicit PowerOff; unlike the Power toggle it cannot turn an off TV on.
    log("turning TV off (ECP PowerOff)")
    status = ecp_post("/keypress/PowerOff")
    log(f"PowerOff status={status}")
    if wait_for_off(25):
        log("TV is off")
        return True

    mode = power_mode()
    if mode in OFF_MODES:
        log("TV is off")
        return True
    if mode not in ON_MODES:
        log(f"TV unreachable after PowerOff (power-mode={mode}); assuming off")
        return True

    # Some models ignore PowerOff; fall back to one toggle.
    log("still on after PowerOff; sending one ECP Power toggle")
    ecp_post("/keypress/Power")
    if wait_for_off(20):
        log("TV is off")
        return True
    log("could not confirm TV power off")
    return False


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def parse_hhmm(value, default):
    if value is None:
        value = default
    if isinstance(value, int):
        hours, minutes = divmod(value, 60)
        return hours, minutes
    text = str(value).strip()
    if ":" in text:
        hours, minutes = text.split(":", 1)
        return int(hours), int(minutes)
    if text.isdigit() and len(text) == 4:
        return int(text[:2]), int(text[2:])
    raise ValueError(f"bad time {value!r} (use HH:MM)")


def today_at(hours, minutes):
    now = datetime.datetime.now()
    return now.replace(hour=hours, minute=minutes, second=0, microsecond=0)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="play one video (default)")
    parser.add_argument("--loop", action="store_true", help="play until end_time")
    parser.add_argument("--until", metavar="HH:MM", help="loop until this time")
    parser.add_argument("--dry-run", action="store_true", help="pick and log only")
    parser.add_argument("--force", action="store_true", help="ignore enabled/weekday/in-use guards")
    parser.add_argument("--no-off", action="store_true", help="do not power off at end_time")
    args = parser.parse_args(argv)

    if args.once and (args.loop or args.until):
        parser.error("--once cannot be combined with --loop/--until")
    loop = bool(args.loop or args.until)

    try:
        cfg = load_config(CFG_PATH)
    except Exception as exc:
        log(f"cannot read config {CFG_PATH}: {exc}")
        return 2

    global ROKU_IP, JELLYFIN_CHANNEL
    ROKU_IP = str(cfg.get("roku_ip") or ROKU_IP).strip()
    JELLYFIN_CHANNEL = str(cfg.get("roku_jellyfin_channel_id") or JELLYFIN_CHANNEL).strip()

    now = datetime.datetime.now()
    log(
        f"run start (mode={'loop' if loop else 'once'}"
        f"{', dry-run' if args.dry_run else ''}{', force' if args.force else ''})"
    )

    if not cfg.get("enabled", True) and not args.force:
        log("disabled in config; exiting")
        return 0
    if (
        not args.force
        and cfg.get("weekdays_only", True)
        and now.weekday() >= 5
    ):
        log("weekend; skipping (weekdays_only)")
        return 0

    end_dt = None
    if loop:
        hours, minutes = parse_hhmm(
            args.until or cfg.get("end_time"), "18:00"
        )
        end_dt = today_at(hours, minutes)
        if end_dt <= now:
            log(f"end time {end_dt:%H:%M} already passed; nothing to do")
            return 0

    api_key = read_api_key(cfg)
    if not api_key:
        return 2

    if args.dry_run:
        item = pick_item(cfg, api_key, set())
        if not item:
            return 1
        ticks = item.get("RunTimeTicks") or 0
        log(
            f"dry-run selected: {item.get('Name')} "
            f"({ticks / 600000000:.1f} min, id={item.get('Id')})"
        )
        log("dry-run; not waking or launching")
        return 0

    # Serialize runs (a loop can live for two hours).
    try:
        import fcntl

        lock = open(LOCK_PATH, "w")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock.close()
            log("another run is already active; exiting")
            return 0
    except ImportError:
        lock = None

    try:
        return run_session(cfg, args, api_key, loop, end_dt, now)
    finally:
        if lock is not None:
            lock.close()


def run_session(cfg, args, api_key, loop, end_dt, now):
    first = None
    if cfg.get("catalogue_file"):
        first = pick_item(cfg, api_key, set())
        if first is None:
            return 1
    if not wake_tv(cfg):
        return 1

    if not args.force and cfg.get("skip_if_in_use", True):
        in_use, why = tv_in_use()
        if in_use:
            log(f"TV already in use ({why}); skipping today")
            return 0
        log(f"TV idle ({why}); starting")

    ensure_muted(cfg)

    if end_dt is None:
        end_dt = now + datetime.timedelta(days=1)

    exclude = set()
    failures = 0
    end_reached = False
    backed_off = False

    while True:
        if loop and datetime.datetime.now() >= end_dt:
            end_reached = True
            break

        item = first or pick_item(cfg, api_key, exclude)
        first = None
        if not item:
            log("no playable candidates; giving up")
            return 1

        ticks = item.get("RunTimeTicks") or 0
        log(
            f"selected: {item.get('Name')} "
            f"({ticks / 600000000:.1f} min, id={item.get('Id')})"
        )

        status = launch_item(item)
        if status is None or not (200 <= status < 300):
            exclude.add(item.get("Id"))
            failures += 1
            log(f"launch failed (status={status}); failures={failures}")
            if failures >= 3:
                log("3 launch failures; giving up")
                return 1
            time.sleep(5)
            continue

        started, _ = wait_for_start(end_dt)
        if started == "end_time":
            end_reached = True
            break
        if started == "taken_over":
            backed_off = True
            log("someone took over the TV during launch; backing off")
            break
        if started != "playing":
            exclude.add(item.get("Id"))
            failures += 1
            log(f"video did not start ({started}); failures={failures}")
            if failures >= 3:
                log("3 playback failures; giving up")
                return 1
            time.sleep(5)
            continue

        log(f"Roku reported playback start for selected id={item.get('Id')}")
        record_play(item)
        reason, _ = monitor(end_dt)
        log(f"playback ended: {reason}")

        if reason == "finished":
            failures = 0
            if not loop:
                break
            time.sleep(3)
            continue
        if reason == "end_time":
            end_reached = True
            break
        if reason in ("tv_off", "user_left", "paused", "user_stopped"):
            backed_off = True
            log(f"backing off for today after Roku reported {reason}")
            break

        exclude.add(item.get("Id"))
        failures += 1
        log(f"playback problem ({reason}); failures={failures}")
        if failures >= 3:
            log("3 playback failures; giving up")
            return 1
        time.sleep(3)

    if end_reached and not backed_off and cfg.get("turn_off_at_end", True) and not args.no_off:
        if still_ours():
            if not power_off_tv():
                return 1
        else:
            log("someone else is using the TV; leaving it on")
    else:
        log("leaving TV on")

    log("run finished")
    return 0


if __name__ == "__main__":
    sys.exit(main())
