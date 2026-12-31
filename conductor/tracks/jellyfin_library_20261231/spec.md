# Jellyfin library and dining frame eligibility

The frame should select self-contained viewing copies while preserving the entire family archive. This track covers recommendations A, B and C from the December 31 reassessment.

## Baseline

The configured Jellyfin parent returned 892 videos, including 62 inside iMovie projects. Of 63 eligible items, three project MOVs accounted for six of seven logged start timeouts from December 22–30. FFmpeg skipped external tracks and produced zero frames for the GarageBand export. The restored MP4 finished three times. The remaining timeout and early session endings are unresolved. Counts describe a snapshot and may change.

## A. Exclude project artifacts immediately

In config/dining-frame.yaml append `.iMovieProject/` to exclude_path_contains. Preserve existing exclusions, duration limits and format rules. Apply case-insensitive matching against Jellyfin paths. Keep standalone MOVs and short clips eligible under the existing rules.

## B. Separate preservation and viewing

Use a logical catalogue keyed by Jellyfin item ID with a source fingerprint, preferred viewing copy, eligibility decision and reason. Keep the archive intact. Distinguish archival originals, editing artifacts, viewing copies and the frame subset. Group related exports for review. Prefer a validated restored copy when it covers the same material. Similar names alone cannot establish duplication. Keep viewing copies longer than the frame limit available for ordinary viewing.

## C. Audit the complete library

Enumerate all pages of the configured parent recursively before applying frame filters. Record ID, path, size, runtime, container, codecs, resolution, frame rate, external dependencies, decode results, duplicate evidence, available playback history and direct play or transcode evidence. Record unknowns explicitly. Distinguish metadata inspection, actual decode and confirmed device playback.

Produce a private machine-readable inventory, proposed actions manifest and aggregate report. Classify each item as verified playable, transcode required, conversion needed, broken or dependent, duplicate or superseded, or pending review. Leave uncertain items out of the verified subset. Store private reports outside Git and never log credentials.

## Boundaries

No deletion, relocation, conversion, library rebuild or metadata edits. No office TV changes or Roku session recovery work. Keep the existing selector available for rollback. See [plan](plan.md) and [acceptance criteria](acceptance.md).

## Repository boundary

The [home movie pipeline](https://github.com/fsiddiqi/hvid-home-movie-pipeline/tree/dev) owns archive probes, duplicate checks, decoding and opt-in staging. This repository owns Jellyfin access, player evidence and selection. The [manual runbook](../../../scripts/maintenance/jellyfin/README.md) covers the private media-request/v1 and media-evidence/v1 exchange. Compare evidence on identical inputs before retiring the standalone audit. The frame never automatically consumes an audit report.

[Measured results and reproduction commands](evidence.md)
