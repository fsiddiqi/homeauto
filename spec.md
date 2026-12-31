# Home automation implementation guide

[Conductor tracks](conductor/tracks.md) hold the requirements, implementation plans and evidence for each routine. A checked implementation step means its local tests passed. Close a track only after its device acceptance checks pass.

| Original idea | Current implementation and scope |
|---|---|
| 1. Birthdays | [Calendar and Home Assistant](conductor/tracks/birthday_20261231/spec.md) |
| 2. Personal media | [On-demand playback](conductor/tracks/personal_media_20261231/spec.md) |
| 3. Dining frame | [Roku session reliability](conductor/tracks/dining_frame_20261231/spec.md) and [Jellyfin catalogue](conductor/tracks/jellyfin_library_20261231/spec.md) |
| 4. Office wall art | [Samsung and YouTube](conductor/tracks/office_youtube_20261231/spec.md) |

## Operating contract

Run scheduled routines on the Linux server in /home/fs/homeauto using local time. Keep one scheduler per routine. Prefer Home Assistant for orchestration, using direct device clients where needed. Recheck installed cron entries and HA entities before rollout. Historical deployment notes described earlier scripts and cannot establish current device behavior.

HA runs in Docker with host networking. Host configuration under ~/homeassistant/config maps to /config. Validate packages before reloading. Jellyfin runs alongside HA. Keep pairing credentials and API keys in host-only files with mode 0600. Rotate the Samsung credential exposed in the old handoff. Keep personal calendars, logs and private inventories out of commits.

## Release checks

Run from the repository root with Python 3.12 and PyYAML. The server also needs websocket-client and pyytlounge for office playback.

```sh
python3 -m unittest discover -s tests -v
for file in scripts/*.sh; do bash -n "$file" || exit 1; done
```

Deploy wrappers, Python modules and matching configuration together. Preserve private server overrides. Record revision, local time, expected and observed behavior, and sanitized failure details against each track. On regression stop the affected schedule, restore the prior scripts and configuration together, check the dry run where supported and restore only the original schedule. Never exercise live hardware in automated tests.
