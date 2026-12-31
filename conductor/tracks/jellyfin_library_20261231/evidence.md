# Jellyfin audit evidence · 2026-12-31

The two independent inspections agreed on all 892 Jellyfin IDs. [Machine-readable comparison](inspection-comparison.json) · [homeauto](https://github.com/fsiddiqi/homeauto/commit/fccf684) · [hvid](https://github.com/fsiddiqi/hvid-home-movie-pipeline/commit/d90dff4)

| Check | Result | Interpretation |
|---|---|---|
| Paginated inventory and action rows | 892 distinct IDs, 892 dispositions, 0 inaccessible | All records reconciled |
| Library safety | 1,317 paths before and after, identical size and nanosecond mtime snapshot | Source tree metadata unchanged |
| Zero-byte files | 312 DV files in five clip folders | None eligible. Investigate before inferring lost footage |
| Container probes | 89 MOV/MP4/M4V, 6 external references | All six reference movies failed local decoding. Three were in the old rotation |
| Duplicate candidates | 40 matching nonempty pairs by size and end samples | 39 pairs survived full SHA-256. A byte comparison independently rejected the false pair and confirmed the sole eligible MP4 pair |
| Frame rotation | 63 before, 60 after project exclusion | Historical timeouts on these IDs drop from 7 to 1 in replay. No production trial yet |
| Historical finishes | 57 of 60 IDs have a logged finish | A player log cannot prove the screen displayed the video |
| Viewing exports for the five folders with empty DV files | Three eligible exports and two longer exports decoded successfully | Valid exports do not establish recovery of every original frame |

## Decode checkpoint

**60 of 60 frame candidates passed local FFmpeg decoding.** Of these, 55 had a prior logged finish and no exact duplicate, two form one duplicate pair, and three lack a recorded finish. Both extra long viewing copies passed. All six reference MOVs failed. The other 824 library records were not decoded. The source sizes, modification times and Jellyfin ID, path, runtime and ETag comparison remained stable. [Final aggregate report](audit-summary.json)

This was a staged standalone run with two source-time-base retries. The independent hvid run covered inspection only. Full companion decode parity and seven live runs remain open.

## Reproduce on the server

Run from ~/homeauto-dev. The private reports stay outside Git. The first command checks snapshot paths, sizes and modification times. The second verifies per-ID differences. The third reads the completed run's progress file.

```sh
bash ~/hvid-dev/scripts/compare_snapshots.sh ~/homeauto-reports/hvid-comparison-v1/{before,after}.json
python3 scripts/maintenance/jellyfin/compare_reports.py ~/homeauto-reports/jellyfin-20261231-full ~/homeauto-reports/hvid-comparison-v1/imported --inspect-only
python3 -c 'import json,collections,pathlib; d=json.loads((pathlib.Path.home()/"homeauto-audit-20261231/validation.json").read_text()); print(len(d),"/ 60",dict(collections.Counter(d.values())))'
HVID_REPO=~/hvid-dev python3 -m unittest discover -s tests -v
(cd ~/hvid-dev && python3 -m unittest discover -s tests -v)
```

At this checkpoint 17 homeauto tests and 3 hvid tests passed. No deployment, TV commands, library refresh or source file edits were performed.

## Catalogue validation

The first catalogue admits 56 of the 60 decoded candidates. Three have no recorded finish. One of the two byte-identical candidates is superseded by its preferred copy. A fresh Jellyfin query and local fingerprint check matched all 56 entries. The normal Python entry point selected from the catalogue in dry-run mode. The 20-test suite exercised duplicate preference, distinct same-title events, missing and stale sources, and the empty catalogue wake guard. Live Roku acceptance remains open.

## Weekday rollout

On December 31 the weekday 16:00 cron entry was switched to the dev checkout with a private catalogue configuration. The verified dry run used the same configuration. The original cron entry was saved privately alongside the replacement. The office and birthday schedules were unchanged.

At 11:28 Eastern a one-video smoke test on the idle Roku used a previously completed 42-second clip. The Roku reported playback starting 10 seconds after selection and finishing 40 seconds later. The process exited 0. The TV had already been on. This validates the launch path for one live clip. Seven weekday runs are still required for operational acceptance.

Scheduled output is in ~/homeauto-reports/dining-frame-rollout/scheduled.log. Original and deployed cron entries are in cron.before and cron.after. For rollback, replace only the dining frame entry with the saved original entry if the crontab has since changed. To retain the rollout script and phase 1 exclusions while disabling catalogue selection, remove catalogue_file from the private config.yaml.
