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

## Joint audit with the home movie pipeline

Run from the homeauto dev checkout and pass a trusted [hvid dev checkout](https://github.com/fsiddiqi/hvid-home-movie-pipeline/tree/dev). The second repository supplies file checks. This one supplies Jellyfin metadata, playback history and rotation policy. Both stay local. Use one of the following commands.

```sh
scripts/maintenance/jellyfin/run_with_hvid.sh "$HOME/hvid-dev" --inspect-only
ionice -c 3 nice -n 15 scripts/maintenance/jellyfin/run_with_hvid.sh "$HOME/hvid-dev"
```

The first command probes and hashes without decoding. The second also decodes using one worker. Each creates a new private ~/homeauto-reports/joined-UTC directory. The final inventory is in its joined subdirectory. Use the final run.json there to check completion. A completed request alone only proves export. Set MEDIA_ROOT to override the host path corresponding to /media. Use the individual commands below for custom configuration or log paths.

1. Export with `python3 scripts/maintenance/jellyfin/jellyfin_audit.py --request-only`. Note the printed path. Only relative paths, file sizes, modification times and decode flags enter request.json.
2. Follow the [hvid audit instructions](https://github.com/fsiddiqi/hvid-home-movie-pipeline/blob/dev/README.md) with source_dir set to the same host media root. Do not use a nested library folder.
3. Import with `python3 scripts/maintenance/jellyfin/jellyfin_audit.py --archive-report "$WORK/evidence.json"` after setting WORK to the directory containing the evidence. Use the same --config, --media-root and --extra-id values as export. Incomplete, stale or mismatched inputs abort the import. A changed path or source needs a new request. Samples are checked locally, so unchanged file metadata alone is insufficient.

Keep standalone mode available while comparing the two paths. Check counts, IDs, probe outcomes, duplicate groups and full decode decisions on the same snapshot before retiring it. No report is automatically used by the TV.

Run the optional cross-repository test with `HVID_REPO="$HOME/hvid-dev" python3 -m unittest discover -s tests -v`. It generates a synthetic two-minute clip and starts a temporary loopback HTTP server. It never reads the production token or uses the real media mount.

### Compare completed reports

```sh
python3 scripts/maintenance/jellyfin/compare_reports.py "$BASELINE" "$JOINED" --inspect-only
```

Set BASELINE to a completed standalone full report and JOINED to the imported report directory. Both must contain run.json, summary.json and inventory.json. Use the same log window and snapshot. Omit --inspect-only to require full mode and compare decode outcomes and dispositions too. Pass the same extra IDs to both runs. A clean comparison exits 0 and prints zero differences. Nonzero means differences or invalid inputs.

## Build and preview the dining frame catalogue

Use a completed full report. Set REPORT to its private directory.

```sh
python3 scripts/maintenance/jellyfin/build_catalogue.py "$REPORT" "$REPORT/catalogue"
```

The catalogue requires a decode pass and a logged finish. For byte-identical copies, it prefers a restored MP4, then the copy with more logged finishes. Equal titles never determine identity. If the output directory already exists, choose a new child directory.

Set catalogue_file in a private copy of dining-frame.yaml to the generated absolute catalogue.json path. Set catalogue_media_root if the host mount differs from /media/Media. Preview with DINING_FRAME_CONFIG pointing to that YAML and run `python3 scripts/dining-frame-daily.py --dry-run` from the same checkout. Catalogue mode checks current Jellyfin filters, item ID, path, runtime, size, modification time and sampled bytes. A missing catalogue or empty eligible set causes the routine to exit before wake. To return to phase 1 selection, remove catalogue_file from the private configuration and retain the iMovie path exclusion.
