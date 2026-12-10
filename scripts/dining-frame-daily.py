#!/usr/bin/env python3
import json, os, random, sys, time, urllib.request, urllib.parse, datetime

CFG = os.environ.get("DINING_FRAME_CONFIG", "/home/fs/homeauto/dining-frame.yaml")
STATE = os.environ.get("DINING_FRAME_STATE", "/home/fs/homeauto/dining-frame-state.json")

def log(msg):
    print(datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S") + " [dining-frame] " + msg, flush=True)

def load_yaml_simple(path):
    data = {}
    for raw in open(path):
        line = raw.rstrip("\n")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        import re
        m = re.match(r"^(\S+):\s*(.*)", line)
        if m:
            key, val = m.group(1), m.group(2).strip()
            if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
                val = val[1:-1]
            data[key] = val
        else:
            if line.lower() in ("true", "yes", "on"):
                data[key] = True
            elif line.lower() in ("false", "no", "off"):
                data[key] = False
            else:
                try:
                    data[key] = int(val)
                except:
                    try:
                        data[key] = float(val)
                    except:
                        data[key] = val
    return data

def http_post(url, headers=None):
    try:
        req = urllib.request.Request(url, data=b"", headers=headers or {})
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read().decode("utf-8","ignore")[:200]
    except Exception as e:
        return None, str(e)[:100]

def http_json(url, headers):
    status, body = http_post(url, headers)
    if status == 200:
        try:
            return json.loads(body)
        except:
            return {}
    return {}

def jellyfin_headers(api_key):
    return {"X-Emby-Token": api_key}

def pick_random_item(cfg, api_key):
    base = cfg["jellyfin_url"].rstrip("/")
    params = {
        "Recursive": "true",
        "SortBy": "Random",
        "Limit": 100,
        "IncludeItemTypes": ",".join(cfg.get("include_item_types") or ["Movie","Video","Episode"]),
        "Fields": "Path,RunTimeTicks",
    }
    if cfg.get("jellyfin_user_id"): params["userId"] = cfg["jellyfin_user_id"]
    if cfg.get("parent_id"): params["ParentId"] = cfg["parent_id"]
    url = base + "/Items?" + urllib.parse.urlencode(params)
    items = (http_json(url, jellyfin_headers(api_key)) or {}).get("Items", [])
    if not items:
        return None
    exts = [str(x).lower().lstrip(".") for x in (cfg.get("include_extensions") or [])]
    if exts:
        items = [i for i in items if (i.get("Path") or "").lower().rsplit(".", 1)[-1] in exts] or items
    excludes = [str(x).lower() for x in (cfg.get("exclude_path_contains") or []) if str(x).strip()]
    if excludes:
        items = [i for i in items if not any(ex in (i.get("Path") or "").lower() for ex in excludes)] or items
    max_min = int(cfg.get("max_duration_minutes") or 0)
    if max_min > 0:
        max_ticks = max_min * 60 * 10_000_000
        items = [i for i in items if not i.get("RunTimeTicks") or i["RunTimeTicks"] <= max_ticks] or items
    state = {}
    if os.path.exists(STATE):
        try: state = json.load(open(STATE))
        except: state = {}
    recent = state.get("recent_ids", [])
    avoid = int(cfg.get("avoid_recent") or 0)
    fresh = [i for i in items if i.get("Id") not in recent[:avoid]] or items
    item = random.choice(fresh)
    recent = ([item.get("Id")] + [x for x in recent if x != item.get("Id")])[:50]
    state["recent_ids"] = recent
    state["last_played"] = {"id": item.get("Id"), "name": item.get("Name"), "path": item.get("Path"), "ts": datetime.datetime.now().isoformat()}
    open(STATE,"w").write(json.dumps(state, indent=2))
    return item

def roku_player_state(roku_ip):
    try:
        with urllib.request.urlopen(f"http://{roku_ip}:8060/query/media-player", timeout=5) as r:
            xml = r.read().decode("utf-8","ignore")
        import re
        m = re.search(r"<player[^>]*state=\"([^\"]+)\"", xml)
        state = m.group(1) if m else "unknown"
        pos = re.search(r"<position>(\d+) ms</position>", xml)
        dur = re.search(r"<duration>(\d+) ms</duration>", xml)
        return {"state": state,
                "position_ms": int(pos.group(1)) if pos else None,
                "duration_ms": int(dur.group(1)) if dur else None}
    except Exception as e:
        return {"state": "error", "error": str(e)}

def roku_launch_jellyfin(cfg, item_id, media_type):
    roku = (cfg.get("roku_ip") or "").strip()
    channel_id = cfg.get("roku_jellyfin_channel_id") or "592369"
    qs = urllib.parse.urlencode({"contentId": item_id, "MediaType": media_type})
    url = f"http://{roku}:8060/launch/{channel_id}?{qs}"
    status, _ = http_post(url)
    log(f"roku launch status={status} channel={channel_id} contentId={item_id}")

def main():
    cfg = load_yaml_simple(CFG)
    if not cfg.get("enabled", True) and "--force" not in sys.argv:
        log("disabled; exit"); return
    key_path = cfg.get("jellyfin_api_key_file") or "/home/fs/homeauto/.jellyfin_api_key"
    if not os.path.exists(key_path):
        log("missing Jellyfin API key file: " + key_path); sys.exit(2)
    api_key = open(key_path).read().strip()
    loop = "--loop" in sys.argv
    dry = "--dry-run" in sys.argv
    max_items = int(os.environ.get("DINING_FRAME_MAX_ITEMS", "0") or 0)
    count = 0
    while True:
        item = pick_random_item(cfg, api_key)
        if not item:
            log("no items found (check filters)"); sys.exit(1)
        name = item.get("Name"); item_id = item.get("Id"); mtype = item.get("Type","Movie")
        log(f"selected: {name} ({mtype}, id={item_id})")
        if dry:
            log("dry-run; not launching"); return
        roku_launch_jellyfin(cfg, item_id, mtype)
        count += 1
        if not loop:
            log("done"); return
        if max_items and count >= max_items:
            log(f"done (max_items={max_items})"); return
        started = False
        for _ in range(30):
            time.sleep(2)
            st = roku_player_state((cfg.get("roku_ip") or "").strip())
            if st.get("state") in ("play","buffering","pause") and (st.get("duration_ms") or 0) > 0:
                started = True
                break
        if not started:
            log("playback did not start; waiting 30s then continuing")
            time.sleep(30)
            continue
        idle = 0
        while True:
            time.sleep(5)
            st = roku_player_state((cfg.get("roku_ip") or "").strip())
            state = st.get("state")
            pos = st.get("position_ms") or 0
            dur = st.get("duration_ms") or 0
            if state == "play":
                idle = 0
                if dur > 0 and pos >= dur - 2000:
                    log("clip reached end; launching next")
                    break
            elif state in ("close","none","idle","error","unknown"):
                idle += 1
                if idle >= 2:
                    log(f"player state={state}; launching next")
                    break
            else:
                idle = 0
        time.sleep(2)

if __name__ == "__main__":
    main()
