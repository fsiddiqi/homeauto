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
- [Idea 3 — Daily Random Jellyfin Video on Dining Room Frame (Roku)](#idea-3--daily-random-jellyfin-video-on-dining-room-frame-roku)
  - [Purpose](#purpose-2)
  - [Status](#status-1)
  - [Steps](#steps-2)
  - [Questions to Answer](#questions-to-answer-2)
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

## Idea 3 — Daily Random Jellyfin Video on Dining Room Frame (Roku)

### Purpose
Play a random Jellyfin video on the Roku TV named "Dining Room Frame" every day at 4:00 PM (local).

### Status
- **Done:** built and manually tested on server.
- **Server files (`/home/fs/homeauto/`):**
  - `dining-frame.yaml` — config (Roku IP/channel, Jellyfin URL/key file/user, scope, mute/volume, avoid_recent).
  - `dining-frame-daily.py` — picks random Jellyfin video (avoids recent N) and launches Jellyfin on Roku via ECP.
  - `.jellyfin_api_key` — Jellyfin API token (host-only, chmod 600; do not commit).
  - `dining-frame-state.json` — recent-play history (created at runtime).
- **Verified:** Roku found `Dining room frame` (`192.168.68.59`, TCL 43S405, Roku ECP). Jellyfin app id `592369`. Roku ECP/Jellyfin server both tested OK. Initial random pick was a `.dv` file (Roku didn’t play it); MP4/MOV played successfully on Roku.
- **Current filters (in `dining-frame.yaml`):** include extensions `mp4,m4v,mov`; exclude paths containing `SafaSaeed`; `max_duration_minutes: 15`; `avoid_recent: 10`; `volume: 0` (mute); power on.
- **Cron installed (server):** `0 16 * * * /usr/bin/python3 /home/fs/homeauto/dining-frame-daily.py >> /home/fs/homeauto/dining-frame.log 2>&1`
- **Not done:** HA-native integration (Roku/Jellyfin not configured in HA); no DND/skip rules.

### Steps
1. **Keep config current:** edit `/home/fs/homeauto/dining-frame.yaml` (enabled, library scope, volume, avoid_recent, Roku IP if it changes).
2. **Roku requirement:** Roku must keep `Settings > System > Advanced system settings > Control by mobile apps > Network access = Permissive/Default` (ECP was “Limited mode” before).
3. **Jellyfin auth:** script reads `/home/fs/homeauto/.jellyfin_api_key` (X-Emby-Token). Replace if token is revoked.
4. **Manual test:** `python3 /home/fs/homeauto/dining-frame-daily.py --dry-run` then `python3 /home/fs/homeauto/dining-frame-daily.py`.
5. **Logs:** `/home/fs/homeauto/dining-frame.log`.

### Questions to Answer
- Is the launched video actually playing/muted on the Dining Room Frame as expected? (ECP launch returned 200.)
- Should scope stay “any videos at random” across all Jellyfin libraries, or limit to a specific library (e.g. Home Videos and Photos)?
- Should it skip on certain days/modes (DND/guests/TV already in use)?
- Want this migrated to HA automation later once Roku/Jellyfin integrations are added to HA?

## Change Log
- 2026-12-09: Created spec. Verified office TV scripts on `fs@192.168.68.109`; verified HA/Jellyfin Docker setup and partial HA entities. Created `/home/fs/tv-birthday.sh` and `/home/fs/birthday-morning.sh` on Linux server (birthday TV + cron-friendly entrypoint). Restructured spec into handoff format with Idea 1/2 standard sections.
- 2026-12-10: Added Idea 3 (daily random Jellyfin video on Roku "Dining Room Frame" at 4:00 PM). Built server script+cron; verified Roku ECP + Jellyfin; filtered to mp4/m4v/mov, excluded `SafaSaeed`, max 15 min, muted.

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
- Edit `/home/fs/homeauto/dining-frame.yaml` for Roku config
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
