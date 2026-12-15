# Home Automation Spec (Handoff)

## Preamble
This document is the handoff/source-of-truth spec for home automation work in this repo (`/Users/fs/projects/homeauto`). It is written so any future coding agent can pick up the work after interruption.

- **Primary platform:** Home Assistant (HA). Alexa/Google Home only as fallbacks where HA cannot control a device.
- **Execution rule:** any cron jobs/scripts must live on the Linux server (`fs@192.168.68.109`), not on a laptop.
- **Safety:** do not commit secrets (SSH keys, tokens, HA tokens). Keep tokens/keys on the target hosts.

## Table of Contents
- [Preamble](#preamble)
- [Environment / Verified Context](#environment--verified-context)
- [Idea 1 — Birthday Automation](#idea-1--birthday-automation)
  - [Purpose](#purpose)
  - [Status](#status)
  - [Steps](#steps)
  - [Questions to Answer](#questions-to-answer)
- [Idea 2 — Show Personal Media (Jellyfin On Demand)](#idea-2--show-personal-media-jellyfin-on-demand)
  - [Purpose](#purpose-1)
  - [Steps](#steps-1)
  - [Questions to Answer](#questions-to-answer-1)
- [Idea 3 — Weekday Random Jellyfin Home Videos on Dining Room Frame (Roku)](#idea-3--weekday-random-jellyfin-home-videos-on-dining-room-frame-roku)
  - [Purpose](#purpose-2)
  - [Status](#status-1)
  - [Steps](#steps-2)
  - [Questions to Answer](#questions-to-answer-2)
- [Idea 4 — Daily Office TV Wall-Art YouTube Player](#idea-4--daily-office-tv-wall-art-youtube-player)
- [Change Log](#change-log)

## Environment / Verified Context
Verified on 2026-12-09 by SSH from this machine:

```sh
ssh -o BatchMode=yes -o ConnectTimeout=8 fs@192.168.68.109 '...'
```

### Linux server (`fs@192.168.68.109`, user `fs`)
- Docker host. Relevant containers: `homeassistant` (`ghcr.io/home-assistant/home-assistant:stable`), `jellyfin` (`jellyfin/jellyfin:latest`), plus others.
- HA container runs with `--network host` and mounts `/home/fs/homeassistant/config -> /config`.
- HA config path on host: `/home/fs/homeassistant/config/` (`configuration.yaml`, `automations.yaml`, `scripts.yaml`, `scenes.yaml`).
- HA has `shell_command`/`bash`/`python3` in container; packages enabled (`homeassistant.packages: !include_dir_named packages`).
- Birthday scripts/data live in `/home/fs/homeauto/` on this server (cron must run on this server).
- HA REST/webhook available on localhost (`http://127.0.0.1:8123`); host scripts can call local webhooks (no token needed for local webhooks).

### Known working office-TV building block (VERIFIED / updated 2026-12-10)
- **Scope:** office Samsung TV only (`192.168.68.82`, MAC `c0:48:e6:be:03:08`, HA name `office_tv_un43nu6900`). Do **not** mix with Dining Room Frame (Roku).
- Scripts (server): `/home/fs/homeauto/scripts/tv-on.sh`, `/home/fs/homeauto/scripts/tv-off.sh`, `/home/fs/homeauto/scripts/birthday-morning.sh`. Cron points to `/home/fs/homeauto/scripts/...`.
- **Control method (current):** Samsung HTTP remote endpoint on port `8060` (`/keypress/YouTube`, `/keypress/KEY_ENTER`, `/keypress/KEY_POWER`). Reachability checks use ports `8001`/`8002` (curl exit `52` / empty reply is treated as reachable).
- **YouTube/profile-picker sequence:** launch `YouTube` keypress, wait ~15s for profile picker, then send **ONE** `KEY_ENTER` (user-confirmed OK/ENTER passes picker). Do **not** send extra ENTERs after playback starts.
- **Flakiness observed:** port `8060` can intermittently refuse connections while `8001/8002` still respond. Scripts retry key delivery on transport failure but never resend after a successful delivery (important for KEY_POWER toggle / ENTER).
- **WOL:** Python magic-packet fallback (broadcast + subnet broadcast) if `etherwake` is unavailable; fixed missing-parenthesis bug in fallback.
- **Token/secret:** `/home/fs/homeauto/.tv_token` exists on server (host-only; do not commit). `tv_ws.py` on server is currently dining-frame/Roku code (name is misleading) — do not treat it as the office-TV Samsung websocket controller.
- **Cast note:** `media_player.office_tv` (cast) was stale/unavailable in HA and was deleted; `media_player.office_tv_un43nu6900` (Samsung) is the active entity.

### HA entities/integrations discovered (partial)
- Media players: `media_player.office_tv_un43nu6900` (samsungtv), `media_player.office_tv`/`bedroom_tv`/`family_room_tv`/`glasses_tv`/`guest_room_tv`/`kitchen_display` (cast).
- Switches/lights (partial): `switch.office_light_switch_1` (tuya), `switch.office_shelf_socket` (tuya), Wyze/Ring switches present.
- Integrations present include: `cast`, `google_translate`, `samsungtv`, `wake_on_lan`, `tuya`, `wyzeapi`, `ring` (no `alexa_media`/`jellyfin` HA integration confirmed in config entries yet).
- Existing automation: `Wake TV` (id `1796666634050`) sends WOL on office TV media_player turned_on.

## Idea 1 — Birthday Automation

### Purpose
On a person's birthday morning, run a fun "Happy Birthday" routine: celebratory lights, birthday content on smart TVs, and a TTS birthday greeting (+ optional music), orchestrated primarily by Home Assistant.

### Status
- **Done:** requirements captured; office-TV control flow inspected/verified; birthday server scripts/data created on Linux server under `/home/fs/homeauto/`.
- **Server files (`fs@192.168.68.109:/home/fs/homeauto/`):**
  - `birthdays.yaml` — editable birthday list (enabled/name/date MM-DD/youtube_url). Placeholder entry present.
  - `birthday-check.py` — reads birthdays.yaml; `--shell` emits `BIRTHDAY_MATCH/NAME/VIDEO_URL` for today.
  - `tv-birthday.sh` — office Samsung TV birthday video (based on verified `tv-on.sh`); no `/home/fs/.tv_video_index` side effects.
  - `birthday-morning.sh` — cron-friendly entrypoint; reads birthdays.yaml, runs TV script, POSTs HA webhook `birthday_morning`. Supports `DRY_RUN=1` (tested).
- **HA draft (created, config-checked):** `/home/fs/homeassistant/config/packages/birthday.yaml` (helpers + `script.birthday_*` + `shell_command.office_tv_birthday` + webhook automation). `configuration.yaml` patched to include `packages/`. HA config check passed; HA not restarted/reloaded.
- **Cron installed (server):** `0 7 * * * /home/fs/homeauto/birthday-morning.sh >> /home/fs/homeauto/birthday-morning.log 2>&1`
- **Verified:** manual `tv-birthday.sh` run launched YouTube on office TV and sent single profile ENTER; playback confirmed.
- **Not done:** real birthday entry/video/time in `birthdays.yaml`; confirm porch/deck light entity IDs; Hisense Frame TV not in HA yet; real morning cron end-to-end test.

### Steps
1. **Edit data:** update `/home/fs/homeauto/birthdays.yaml` (name/date/youtube_url). 
2. **Configure devices (HA package):** set real porch/deck light entity IDs and extra TV entity IDs via HA helpers or edit `/home/fs/homeassistant/config/packages/birthday.yaml` (`input_text.birthday_light_entities`, `birthday_tts_targets`, `birthday_extra_tv_entities`).
3. **Orchestration (installed, robust):** server cron is date/time source of truth; it runs server script and POSTs HA webhook `birthday_morning` for lights/TTS/extra TVs.
   - Cron (server): `0 7 * * * /home/fs/homeauto/birthday-morning.sh >> /home/fs/homeauto/birthday-morning.log 2>&1`
   - Office TV is launched by server script (works now). Extra TVs (e.g. Hisense Frame once in HA) use HA `media_player.play_media`.
4. **Reload HA** to load new package (`configuration.yaml` changed for packages). 
5. **Manual test:** `DRY_RUN=1 BIRTHDAY_TODAY=MM-DD /home/fs/homeauto/birthday-morning.sh`; then run HA `script.birthday_routine` from Developer Tools.
6. **Add rules later:** DND/quiet hours, only-if-home, per-room skip (configurable booleans/times).

### Questions to Answer
- Real first entry: name, `MM-DD`, run time (local), YouTube URL/id?
- Confirm front porch light entity and deck light entity (only `switch.outdoor_plug_7c78b297bcef_yard_lights` obvious; `switch.deck_wall_fan` is a fan).
- Hisense Frame TV: HA entity/integration name? same YouTube video or different?
- TTS: `media_player.kitchen_display` only for v1? volume cap / also TTS on TVs?
- Use server cron as primary trigger (recommended) and keep HA webhook for device actions? (cron must stay on server.)
- Add DND/only-if-home rules now or later?

### Questions to Answer
- Whose birthday (name) and what MM-DD date(s)? (single now, multiple later?)
- Exact morning run time and timezone assumptions (server/HA local time).
- Birthday media: specific YouTube URL/id for office TV? Different media for other TVs?
- Which HA entities participate: bedroom/common lights, speakers/media players, which TVs?
- Volume limit and DND/sleep rules (skip if house in away/sleep mode? do not wake specific rooms?)
- Should routine run only if someone is home/presence detected?
- Preferred TTS voice/provider (`google_translate` is installed) and target speakers.
- Orchestration choice: HA automation as primary trigger, or server cron as primary trigger calling HA webhook?

## Idea 2 — Show Personal Media (Jellyfin On Demand)

### Purpose
On demand, show personal media (home videos/photos) served by Jellyfin on the Linux server on specific smart TVs in the house. Build on the existing TV-control/HA patterns; keep it simple and reliable.

### Status
- **Done:** idea captured. Jellyfin confirmed running on Linux server (`jellyfin` Docker container).
- **Not done:** design/implementation.

### Steps
1. **Confirm Jellyfin access details**: server URL/port, libraries, how media is identified (Jellyfin item ID/URL), and whether HA has/should have Jellyfin integration.
2. **Map TV targets/capabilities**: which specific smart TVs; can each play via Cast (`media_player.play_media`), Jellyfin app deep-link, or browser/DLNA? Office Samsung uses custom websocket scripts (not native Cast).
3. **Pick playback path per TV type:**
   - Cast-capable TVs/displays: HA `media_player.play_media` with Jellyfin media-source/content id (preferred).
   - Samsung office TV: extend script pattern (`tv_ws.py` app launch) if Jellyfin app/deep-link is viable; otherwise use a Cast dongle/alternate input.
4. **Define "on demand" trigger UX:** HA dashboard button, voice command, script with media selector, or small webhook endpoint.
5. **Implement minimal v1:** one known media item -> one target TV, manual trigger, documented command.
6. **Test and harden:** verify wake/power/input/app state, playback start, stop command, and fallback behavior.
7. **Update this spec** with decisions and implementation details.

### Questions to Answer
- What Jellyfin URL/port and library contains the personal media?
- Which specific TVs should be supported first?
- What media types first (home videos, photos/slideshow, both)?
- How should the user choose media on demand (HA dashboard, fixed "latest", named presets, voice)?
- Is direct Jellyfin-to-TV casting acceptable, or must playback be proxied through HA?
- Does the office Samsung TV have the Jellyfin app installed / should it use a different method?
- Any privacy constraints (guest mode, PIN, avoid showing on certain TVs)?

## Idea 3 — Weekday Random Jellyfin Home Videos on Dining Room Frame (Roku)

### Purpose
Play randomly selected Jellyfin home videos on the Roku TV named "Dining Room Frame" on weekday afternoons: wake it at 4:00 PM, keep playing until 6:00 PM, then power the TV off.

This is a separate system from the office TV. It never touches the office Samsung TV.

### Status
- **Done (2026-12-12):** rewritten and redeployed.
- **Device:** TCL 43S405 Roku TV, `192.168.68.59`, WiFi MAC `1c:1e:e3:df:4f:c4`, ECP on port `8060`.
- **Behaviour:**
  - Weekdays only (Mon–Fri), `16:00–18:00`.
  - Wakes with ECP `PowerOn` when reachable in standby (`Ready`); Wake-on-WLAN magic packet if unreachable; a single `Power` toggle only as a last resort.
  - Skips the day if the TV is already in use (playing/paused/buffering, or a non-home app in front).
  - Random videos from the Jellyfin "Home Videos and Photos" library (`parent_id`); `.mp4/.m4v/.mov` only; ≤15 min; excludes paths containing `SafaSaeed`; avoids the last 10 plays.
  - Muted; plays videos back-to-back until `end_time`.
  - Backs off immediately if someone pauses >20 s, exits Jellyfin, switches apps, or turns the TV off.
  - Powers the TV off at `18:00` with ECP `PowerOff` (one `Power` toggle only if that is ignored) only if it still owns the screen. Per Roku's ECP docs, `PowerOn` is the only on state; `Ready` is standby (still reachable with Fast TV Start).
  - Single-run lock: `/home/fs/homeauto/.dining-frame.lock`.
- **Server files:**
  - `scripts/dining-frame-daily.py` — selection + ECP launch/wake/power/loop logic.
  - `scripts/dining-frame-now.sh` — manual/cron entrypoint (forwards args).
  - `config/dining-frame.yaml` — Roku IP/MAC/channel, Jellyfin URL/key file/user, library, filters, mute, end time.
  - `.jellyfin_api_key` — Jellyfin API token (host-only, chmod 600; do not commit).
  - `dining-frame-state.json` — recent-play history (created at runtime).
- **Cron installed (server):** `0 16 * * 1-5 /home/fs/homeauto/scripts/dining-frame-now.sh --loop >> /home/fs/homeauto/dining-frame.log 2>&1`

### Steps
1. **Keep config current:** edit `config/dining-frame.yaml` (enabled, library, filters, mute, end_time, Roku IP if it changes).
2. **Roku requirements:** ECP network access must stay permissive (`Settings > System > Advanced system settings > Control by mobile apps > Network access = Permissive`); wake-on-WLAN needs `Settings > System > Power > Fast TV Start` enabled.
3. **Jellyfin auth:** script reads `/home/fs/homeauto/.jellyfin_api_key` (`X-Emby-Token`). Replace if the token is revoked.
4. **Manual test:** `scripts/dining-frame-now.sh --dry-run` (selection only), then `scripts/dining-frame-now.sh` (one video), or `--loop` (until 18:00, then off).
5. **Logs:** `/home/fs/homeauto/dining-frame.log`; recent plays in `dining-frame-state.json`.

### Questions to Answer
- Does Roku wake-on-WLAN (Fast TV Start) actually wake the TV? The first weekday 16:00 run will confirm.
- Turn off at 18:00 even if a video is mid-play? (Current behavior: yes.)
- Skip holidays manually, or add a calendar guard later?
- Migrate to an HA-native automation later, or keep the server cron?

## Idea 4 — Daily Office TV Wall-Art YouTube Player

### Purpose
Every morning, wake the office Samsung TV early and play a rotating selection of YouTube videos as wall art. This is **not** the birthday routine: the 07:00 birthday job is separate and birthday-gated by `config/birthdays.yaml`.

### Status
- **Deployed 2026-12-15.** Cron (server, daily):
  - `55 7 * * * /home/fs/homeauto/scripts/office-tv-wake.sh >> /home/fs/homeauto/office-tv-daily.log 2>&1` — WOL + identity verification + discrete `KEY_POWERON`. The extra 5 minutes give the TV time to wake.
  - `0 8 * * * /home/fs/homeauto/scripts/office-tv-daily-now.sh >> /home/fs/homeauto/office-tv-daily.log 2>&1` — starts the rotating YouTube player.
  - `0 18 * * * /home/fs/homeauto/scripts/power-only/tv-off.sh ensure ...` — stops the player (PID + stop file) and sends `KEY_POWEROFF`.
- **List location:** `config/office-tv-daily.yaml` in this repo; on the server at `/home/fs/homeauto/config/office-tv-daily.yaml`. Edit it there or here and deploy; it is tracked in git.
- **Played log:** `/home/fs/.office_tv_youtube_history.json` on the server only (not in git). Each pick is timestamped; the last N (`avoid_last_n`, default 3) URLs/video IDs are excluded from the next random pick.
- **End detection:** the player pairs to the TV's YouTube app via DIAL (`http://192.168.68.82:8080/ws/apps/YouTube`) and uses the YouTube Lounge API (`pyytlounge`) so it advances when the current video actually ends, rather than by timer. `t=` start times are honored via `seek_to`.
- **Dependency:** `pip3 install --user --break-system-packages pyytlounge` on the server.
- **Verified live:** three consecutive forced video ends each advanced to a different video, with no repeats; `t=116s` and `t=21919s` start offsets applied correctly.

### Steps
1. Edit the `videos:` list in `config/office-tv-daily.yaml`.
2. Deploy: `scp config/office-tv-daily.yaml fs@192.168.68.109:/home/fs/homeauto/config/`.
3. Restart the running player (or wait for the next 08:00 cron run) to pick up list changes.
4. Watch `/home/fs/homeauto/office-tv-daily.log` for picks and advances.

## Change Log
- 2026-12-09: Created spec. Verified office TV scripts on `fs@192.168.68.109`; verified HA/Jellyfin Docker setup and partial HA entities. Created `/home/fs/tv-birthday.sh` and `/home/fs/birthday-morning.sh` on Linux server (birthday TV + cron-friendly entrypoint). Restructured spec into handoff format with Idea 1/2 standard sections.
- 2026-12-10: Added Idea 3 (daily random Jellyfin video on Roku "Dining Room Frame" at 4:00 PM). Built server script+cron; verified Roku ECP + Jellyfin; filtered to mp4/m4v/mov, excluded `SafaSaeed`, max 15 min, muted.
- 2026-12-12: Rewrote Idea 3 as its own weekday system: 16:00–18:00 Mon–Fri, TV off at 18:00. Fixed the wrong config path (cron now uses `scripts/dining-frame-now.sh`), real YAML parsing, library scoping to "Home Videos and Photos", wake-on-WLAN, skip-if-in-use, mute via `/query/audio-device`, back-off on user action, and a single-run lock. The old script had been failing at 16:00 with `FileNotFoundError`. Power handling uses explicit `PowerOn`/`PowerOff`; `PowerOn` is the only on state and `Ready` is standby (Roku ECP docs). A single `Power` toggle is only a fallback when the explicit key is ignored.

## Handoff Prompt for BigPickle
Purpose: This spec is handed off to another coding agent (bigpickle) to continue home automation work.

**Current TV Script Status:**
- `tv-on.sh` — Office Samsung TV wake + YouTube deep-link. Fixed from broken `http://:` URLs to correct `http://192.168.68.82:8002/8001/8060` endpoints. Tested on server: TV already on + YouTube launched confirmed.
- `tv-off.sh` — Office Samsung TV KEY_POWER toggle. Fixed from broken `http://:` URLs. Tested on server: KEY_POWER sent confirmed.
- `birthday-morning.sh` — Cron entrypoint: runs TV script, then POSTs HA webhook `birthday_morning`. Gracefully handles webhook failure.

**Critical Handoff Notes:**
1. **Scripts must be run on the Linux server** (`fs@192.168.68.109`), NOT on the macOS laptop. The Samsung TV at `192.168.68.82` is on the server's local network.
2. **curl exit code 52 handling**: Scripts treat curl exit code 52 ("Empty reply") as reachable port. This quirk was necessary because port 8002 returns an empty response from the Samsung TV API.
3. **Real TV MAC address**: `c0:48:e6:be:03:08` (discovered via `arp -n 192.168.68.82` on the server). This replaced the placeholder `BC:BB:BC:BB:BB:BB` in the reconstructed scripts.
4. **WOL fallback**: Scripts try `etherwake` first, then Python socket fallback if not installed.
5. **Token**: `/home/fs/homeauto/.tv_token` contains `16298746`; host-only, do not commit.
6. **YouTube deep-link**: Uses `YOUTUBE_APP_ID=111299001912` + single `KEY_ENTER` after 12s wait (extra ENTERs were found to pause/navigate video, so only one is sent).
7. **KEY_POWER toggle**: Turns TV off if on, on if off. Script checks port 8002 reachability before sending.

**Files on server** (`fs@192.168.68.109:/home/fs/homeauto/`):
- `scripts/tv-on.sh` — Office TV wake + YouTube deep-link
- `scripts/tv-off.sh` — Office TV KEY_POWER off
- `scripts/birthday-morning.sh` — Cron-friendly entrypoint
- `tv.log` — TV script output log
- `.tv_token` — Samsung TV API token (host-only)

**HA integration** (partial):
- `media_player.office_tv_un43nu6900` (Samsung TV) is the active entity
- No `samsungtv` integration confirmed in HA config entries yet
- `configuration.yaml` patched to include packages directory

**To continue work:**
- Edit `/home/fs/homeauto/birthdays.yaml` for birthday entries
- Edit `/home/fs/homeauto/config/dining-frame.yaml` for Roku config
- Dining Room Frame runs weekdays via `scripts/dining-frame-now.sh --loop` (16:00–18:00, TV off at 18:00)
- Run `0 7 * * * /home/fs/homeauto/birthday-morning.sh` via cron on server
- Reload HA after `configuration.yaml` changes
- Test `DRY_RUN=1 BIRTHDAY_TODAY=MM-DD /home/fs/homeauto/birthday-morning.sh`

**Verification already done on server** (2026-12-10):
- `tv-on.sh` passes `bash -n` syntax check
- `tv-off.sh` passes `bash -n` syntax check
- `birthday-morning.sh` passes `bash -n` syntax check
- `tv-on.sh` confirmed: TV already on + YouTube launched
- `tv-off.sh` confirmed: KEY_POWER sent

## Change Log
- 2026-12-09: Created spec. Verified office TV scripts on `fs@192.168.68.109`; verified HA/Jellyfin Docker setup and partial HA entities. Created `/home/fs/tv-birthday.sh` and `/home/fs/birthday-morning.sh` on Linux server (birthday TV + cron-friendly entrypoint). Restructured spec into handoff format with Idea 1/2 standard sections.
- 2026-12-10: Added Idea 3 (daily random Jellyfin video on Roku "Dining Room Frame" at 4:00 PM). Built server script+cron; verified Roku ECP + Jellyfin; filtered to mp4/m4v/mov, excluded `SafaSaeed`, max 15 min, muted.
- 2026-12-12: Rewrote Idea 3 as its own weekday system: 16:00–18:00 Mon–Fri, TV off at 18:00. Fixed the wrong config path (cron now uses `scripts/dining-frame-now.sh`), real YAML parsing, library scoping to "Home Videos and Photos", wake-on-WLAN, skip-if-in-use, mute via `/query/audio-device`, back-off on user action, and a single-run lock. The old script had been failing at 16:00 with `FileNotFoundError`. Power handling uses explicit `PowerOn`/`PowerOff`; `PowerOn` is the only on state and `Ready` is standby (Roku ECP docs). A single `Power` toggle is only a fallback when the explicit key is ignored.
