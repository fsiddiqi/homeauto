#!/usr/bin/env python3
"""Daily office Samsung TV wall-art YouTube player.

This is the DAILY 08:00 routine, not the birthday routine. It rotates through
config/office-tv-daily.yaml using a persistent played-history file and starts
the next random video when YouTube Lounge reports the current one has ended.

Requires: pyytlounge (pip3 install --user --break-system-packages pyytlounge)
"""
import asyncio
import json
import os
import random
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

import yaml
from pyytlounge import EventListener, YtLoungeApi

CONFIG = Path(os.environ.get(
    "OFFICE_TV_DAILY_CONFIG", "/home/fs/homeauto/config/office-tv-daily.yaml"))
STOP_FILE = Path(os.environ.get(
    "OFFICE_TV_DAILY_STOP", "/home/fs/.office_tv_daily.stop"))
PID_FILE = Path(os.environ.get(
    "OFFICE_TV_DAILY_PID", "/home/fs/.office_tv_daily.pid"))
DIAL_NS = "urn:dial-multiscreen-org:schemas:dial"


def log(msg):
    print(datetime.now().strftime("%Y-%m-%d %H:%M:%S") +
          " [office-tv-daily] " + str(msg), flush=True)


def parse_start(value):
    """Turn YouTube's t= value (22s / 116 / 1h2m3s / 00:01:30) into seconds."""
    if not value:
        return 0
    text = str(value).strip()
    if text.endswith("s"):
        text = text[:-1]
    try:
        return int(float(text))
    except ValueError:
        pass
    parts = text.split(":")
    try:
        total = 0
        for part in parts:
            total = total * 60 + int(part)
        return total
    except ValueError:
        return 0


def parse_video(entry):
    url = str((entry or {}).get("url", "")).strip()
    parsed = urllib.parse.urlparse(url)
    query = urllib.parse.parse_qs(parsed.query)
    video_id = (query.get("v") or [None])[0]
    if not video_id and parsed.netloc.endswith("youtu.be"):
        video_id = parsed.path.strip("/").split("/")[0]
    if not video_id:
        return None
    start = parse_start((query.get("t") or [None])[0] or entry.get("start_seconds"))
    return {"url": url, "id": video_id, "start": start}


def load_config():
    data = yaml.safe_load(CONFIG.read_text()) or {}
    if not data.get("enabled", False):
        log("config is disabled; exiting")
        return None
    return data


def load_history(path):
    try:
        data = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return []
    if isinstance(data, dict):
        return data.get("plays") or []
    return data if isinstance(data, list) else []


def choose_video(videos, cfg):
    rotation = cfg.get("rotation") or {}
    history_path = Path(rotation.get("history_file", "/home/fs/.office_tv_youtube_history.json"))
    recent_n = int(rotation.get("avoid_last_n", 3) or 0)
    history = load_history(history_path)
    recent = history[-recent_n:] if recent_n > 0 else []
    recent_urls = {str(h.get("url") or "") for h in recent}
    recent_ids = {str(h.get("id") or "") for h in recent}

    pool = [v for v in videos
            if v["url"] not in recent_urls and v["id"] not in recent_ids]
    if not pool:
        pool = [v for v in videos if v["url"] not in recent_urls]
    if not pool:
        pool = videos
    return random.choice(pool), history, history_path, int(rotation.get("keep_last", 200) or 200)


def record_play(choice, history, history_path, keep_last):
    history.append({
        "url": choice["url"],
        "id": choice["id"],
        "played_at": datetime.now().isoformat(timespec="seconds"),
    })
    history_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = history_path.with_suffix(history_path.suffix + ".tmp")
    tmp.write_text(json.dumps({"plays": history[-keep_last:]}, indent=2) + "\n")
    tmp.replace(history_path)


def verify_tv(ip, cfg):
    try:
        with urllib.request.urlopen("http://%s:8001/api/v2/" % ip, timeout=5) as response:
            device = (json.loads(response.read().decode()) or {}).get("device") or {}
    except Exception as exc:
        log("TV device-info unavailable at %s: %s" % (ip, exc))
        return False
    model = str(device.get("modelName") or "")
    mac = str(device.get("wifiMac") or "").lower()
    want_model = str(cfg.get("expected_model_contains") or "NU6900")
    want_mac = str(cfg.get("expected_mac") or "c0:48:e6:be:03:08").lower()
    if want_model not in model or (mac and mac != want_mac):
        log("device-info mismatch: model=%s mac=%s" % (model, mac))
        return False
    log("verified office TV at %s (model=%s, mac=%s)" % (ip, model, mac))
    return True


def dial_info(ip):
    try:
        with urllib.request.urlopen(
                "http://%s:8080/ws/apps/YouTube" % ip, timeout=5) as response:
            root = ET.fromstring(response.read())
    except Exception as exc:
        return None, None, str(exc)
    state = (root.findtext(".//{%s}state" % DIAL_NS) or "").strip()
    screen_id = (root.findtext(".//{%s}screenId" % DIAL_NS) or "").strip()
    return state or None, screen_id or None, None


def ensure_youtube(ip, timeout=30):
    """Make sure the TV's YouTube app is running and return its screenId."""
    state, screen_id, error = dial_info(ip)
    if state == "running" and screen_id:
        return screen_id
    log("YouTube DIAL state=%s screenId=%s (%s); launching app" %
        (state, bool(screen_id), error or "not running"))
    request = urllib.request.Request(
        "http://%s:8080/ws/apps/YouTube" % ip, data=b"", method="POST")
    try:
        urllib.request.urlopen(request, timeout=10)
    except Exception as exc:
        log("DIAL launch request error: %s" % exc)
    deadline = time.time() + timeout
    while time.time() < deadline:
        state, screen_id, _ = dial_info(ip)
        if state == "running" and screen_id:
            return screen_id
        time.sleep(2)
    return None


class EndMonitor(EventListener):
    """Turn YouTube Lounge playback events into an 'ended' signal."""

    def __init__(self, min_play, grace):
        super().__init__()
        self.min_play = min_play
        self.grace = grace
        self.ended = asyncio.Event()
        self.seen = asyncio.Event()
        self.current_id = None
        self.play_started = 0.0
        self.saw_playing = False
        self.stopped_since = None
        self.last_id = ""
        self.last_pos = 0.0
        self.last_duration = 0.0

    def set_current(self, video_id):
        self.current_id = video_id
        self.ended.clear()
        self.seen.clear()
        self.play_started = time.monotonic()
        self.saw_playing = False
        self.stopped_since = None

    @staticmethod
    def state_name(event):
        state = getattr(event, "state", None)
        return getattr(state, "name", str(state))

    async def now_playing_changed(self, event):
        video_id = str(getattr(event, "video_id", "") or "")
        state = self.state_name(event)
        pos = float(getattr(event, "current_time", 0) or 0)
        duration = float(getattr(event, "duration", 0) or 0)
        log("now_playing: state=%s id=%s pos=%.0f dur=%.0f" %
            (state, video_id, pos, duration))
        self.last_id = video_id
        self.last_pos = pos
        self.last_duration = duration
        if video_id == self.current_id:
            self.seen.set()
        self.update(video_id, state, pos, duration)

    async def playback_state_changed(self, event):
        state = self.state_name(event)
        log("playback_state: %s" % state)
        self.update(self.current_id, state, 0, 0)

    def update(self, video_id, state, pos, duration):
        now = time.monotonic()
        if video_id != self.current_id:
            # Autoplay moved to a different video: our video is over.
            if self.saw_playing and now - self.play_started >= self.min_play:
                self.ended.set()
            return
        if state in ("Playing", "Advertisement"):
            self.saw_playing = True
            self.stopped_since = None
            return
        if state == "Stopped" and self.saw_playing:
            if now - self.play_started < self.min_play:
                return
            if self.stopped_since is None:
                self.stopped_since = now
            if duration > 0 and pos >= duration - 5:
                self.ended.set()
            elif now - self.stopped_since >= self.grace:
                self.ended.set()


async def play_once(api, monitor, choice, cfg, history):
    playback = cfg.get("playback") or {}
    monitor.set_current(choice["id"])
    log("playing %s (start=%ss)" % (choice["url"], choice["start"]))
    if not await api.play_video(choice["id"]):
        log("play_video failed for %s" % choice["id"])
        return False
    try:
        await asyncio.wait_for(
            monitor.seen.wait(),
            timeout=float(playback.get("start_wait_seconds", 20) or 20))
        seek_ok = await api.seek_to(float(choice["start"]))
        log("seek to %ss: %s" % (choice["start"], seek_ok))
    except asyncio.TimeoutError:
        log("no now-playing event after play_video; continuing")
    # Some videos restore a previous watch position after the first seek.
    # Re-check once the player has settled and correct it if needed.
    await asyncio.sleep(6)
    if (monitor.last_id == choice["id"] and monitor.last_duration > 0 and
            abs(monitor.last_pos - choice["start"]) > 15):
        log("resume at %.0fs overridden; re-seeking to %ss" %
            (monitor.last_pos, choice["start"]))
        await api.seek_to(float(choice["start"]))
    # Start the end-detection clock only once the video is actually up.
    monitor.play_started = time.monotonic()
    monitor.stopped_since = None
    record_play(choice, history, cfg["_history_path"], cfg["_keep_last"])
    # Poll the stop file while waiting so a manual/18:00 stop takes effect
    # quickly instead of only between videos (which can be hours apart).
    deadline = time.monotonic() + float(playback.get("max_play_seconds", 43200) or 43200)
    ended = False
    while not STOP_FILE.exists() and time.monotonic() < deadline:
        try:
            await asyncio.wait_for(monitor.ended.wait(), timeout=5)
            ended = True
            break
        except asyncio.TimeoutError:
            continue
    if ended:
        log("video ended; choosing next")
    elif STOP_FILE.exists():
        log("stop requested; leaving current video")
    else:
        log("playback timeout reached; choosing next")
    monitor.ended.clear()
    return True


async def run(cfg, ip):
    videos = [parse_video(entry) for entry in (cfg.get("videos") or [])]
    videos = [video for video in videos if video]
    if not videos:
        log("no valid videos in config")
        return
    playback = cfg.get("playback") or {}
    monitor = EndMonitor(
        float(playback.get("min_play_seconds", 20) or 20),
        float(playback.get("stopped_grace_seconds", 10) or 10))

    while not STOP_FILE.exists():
        if not verify_tv(ip, cfg):
            await asyncio.sleep(10)
            continue
        screen_id = ensure_youtube(ip)
        if not screen_id:
            log("no YouTube screenId; retrying in 10s")
            await asyncio.sleep(10)
            continue
        choice, history, path, keep_last = choose_video(videos, cfg)
        cfg["_history_path"], cfg["_keep_last"] = path, keep_last
        async with YtLoungeApi("homeauto-wallart", monitor) as api:
            if not await api.pair_with_screen_id(screen_id):
                log("lounge pairing failed; retrying")
                await asyncio.sleep(10)
                continue
            if not await api.connect():
                log("lounge connect failed; retrying")
                await asyncio.sleep(10)
                continue
            subscription = asyncio.create_task(api.subscribe())
            try:
                while not STOP_FILE.exists():
                    if not await play_once(api, monitor, choice, cfg, history):
                        break
                    choice, history, path, keep_last = choose_video(videos, cfg)
                    cfg["_history_path"], cfg["_keep_last"] = path, keep_last
            finally:
                subscription.cancel()
                try:
                    await subscription
                except (asyncio.CancelledError, Exception):
                    pass
        if STOP_FILE.exists():
            break
        await asyncio.sleep(3)


def main():
    cfg = load_config()
    if cfg is None:
        return 0
    STOP_FILE.unlink(missing_ok=True)
    PID_FILE.write_text(str(os.getpid()) + "\n")
    ip = str(cfg.get("tv_ip") or "192.168.68.82")
    log("starting daily office TV player; pid=%s stop file=%s" %
        (os.getpid(), STOP_FILE))
    try:
        asyncio.run(run(cfg, ip))
    except KeyboardInterrupt:
        log("interrupted")
    finally:
        PID_FILE.unlink(missing_ok=True)
    log("stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
