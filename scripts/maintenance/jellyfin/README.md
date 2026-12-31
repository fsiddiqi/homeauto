# Jellyfin video cleanup audit

Run manually after importing footage, restoring tapes or seeing repeated frame timeouts. The audit uses read-only Jellyfin requests and local file reads. It sends decoder output to a null sink. It never sends TV commands, starts a Jellyfin scan, converts files or applies the proposed actions.

## Before running

Use a checkout of the complete revision containing this directory on the Linux server. Run as the normal media owner from the repository root. The script shares the static filters from scripts/dining-frame-daily.py. Copying the audit alone into an older checkout will fail.

Use Python 3.11 or newer, PyYAML, FFmpeg and FFprobe. The default config is config/dining-frame.yaml in this checkout. It supplies the local Jellyfin URL, parent, user and key file. Keep the key on the host. Never put it on the command line. Check the host path mapped to Jellyfin's /media before scanning.

```sh
python3 --version
python3 -c 'import yaml'
command -v ffmpeg ffprobe
docker inspect --format '{{range .Mounts}}{{println .Source .Destination}}{{end}}' jellyfin
python3 scripts/maintenance/jellyfin/jellyfin_audit.py --help
```

## Quick inventory

```sh
python3 scripts/maintenance/jellyfin/jellyfin_audit.py --quick
```

Use this first. It checks pagination, candidate filters, file sizes, missing paths and available logs. Allow seconds to minutes. No hashing, probing or decoding occurs. A zero duplicate count in this mode means untested.

## Full audit

```sh
ionice -c 3 nice -n 15 python3 scripts/maintenance/jellyfin/jellyfin_audit.py
```

Run during a quiet period. Allow tens of minutes to hours depending on disk speed, resolution and duration. Two decoder workers can generate substantial load. Each file has a 30-minute limit. A timeout needs review and does not establish corruption. Progress prints as each clip finishes.

Full mode probes MOV, M4V and MP4 containers for external references. It decodes the first non-cover video stream and first audio stream when present for each eligible video and flagged external reference. It does not decode every archived DV. To add a specific video outside the rotation, append `--extra-id ID` using its private inventory ID. Repeat for additional IDs.

Full mode groups nonempty files by size and a SHA-256 sample of the first and last 64 KiB. Only matching groups receive full-file SHA-256 comparisons. Equal titles, durations, empty files and sample matches alone never qualify as duplicates. Different encodes of the same event require human review.

## Paths and recovery

| Option | Default |
|---|---|
| --media-root | /media/Media on the host, corresponding to /media in the container |
| --frame-log | ~/homeauto/dining-frame.log |
| --server-logs | ~/jellyfin/config/log |
| --config | config/dining-frame.yaml in this checkout |
| --output | A new UTC timestamped directory under ~/homeauto-reports |

Override paths if the server layout changes. Choose a new private output directory outside Git, the media mount and Jellyfin logs. Existing outputs are never reused. If interrupted, check run.json. Rerun into a new directory if complete is false or missing. Fix API access, changed sources or incorrect mounts before retrying. Keep the reports private because they identify family events and files.

## Read the evidence

Set REPORT to the path printed at startup.

```sh
REPORT="$HOME/homeauto-reports/REPLACE_WITH_RUN_DIRECTORY"
cat "$REPORT/run.json" "$REPORT/summary.json"
python3 - "$REPORT" <<'PY'
import json, pathlib, sys
root = pathlib.Path(sys.argv[1])
assert json.loads((root/'run.json').read_text())['complete']
rows = json.loads((root/'inventory.json').read_text())
actions = json.loads((root/'actions.json').read_text())
assert len(rows) == len(actions) == len({row['id'] for row in rows})
assert {r['id'] for r in rows} == {a['id'] for a in actions}
for r in rows:
    if r['eligible'] and (r['status'] != 'verified playable' or r['player'].get('timeout')):
        print(r['id'], r['path'], r['reason'], r['player'])
PY
```

- **run.json** records mode, time and completion. Completion means the audit finished, including any per-file errors.
- **summary.json** separates the whole library from the configured rotation. Compare like modes and the same library parent. The included log window can change between runs.
- **inventory.json** holds evidence per Jellyfin ID. A recorded finish comes from the frame script. A successful local decode plus a logged finish is the audit's playable threshold. Neither verifies a new Roku session. Transcode logs prove attempts only. Missing logs leave direct playback unknown.
- **actions.json** is a review queue. Keep all originals. Check zero-byte files against masters and backups, prefer self-contained exports over reference movies, and review duplicate sets before selecting a preferred copy. Never use this report as a deletion list.

Run offline regression tests with `python3 -m unittest discover -s tests -v`. See the [track](../../../conductor/tracks/jellyfin_library_20261231/spec.md) for the separate catalogue and live validation steps.
