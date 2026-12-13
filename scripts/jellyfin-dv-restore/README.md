# Jellyfin DV home-movie restoration

Rebuilds the old iMovie/DV home movies on the Jellyfin server (`fs@192.168.68.109`)
into continuous, watchable files.

## What was there

`/media/Media/Media` (the Jellyfin **Home Videos and Photos** library root) held
iMovie 6 projects whose `Media/` folders contained **370 raw DV clips, ~70 GB,
about 5.4 hours**. iMovie had split each tape at scene changes:

- `Clip NN.dv` or `Clip NN-box MM.dv` — real footage (capture order)
- `Cross Dissolve NN.dv`, `Fade In/Out NN.dv`, `Centered Title NN.dv` — rendered
  editing elements, not tape footage
- `._*.dv` — AppleDouble sidecars (~4 KB), ignore

Clip numbers are assigned in capture order. Every project's `.iMovieProj` plist
was parsed and its timeline order compared to numeric order: **all 13 were
ascending**, which proves sorting by clip number restores the original tape
sequence.

## Pipeline

Run in this order on the server (Python 3.12, PyYAML not required):

1. `inventory.py` — count real clip files, per folder, flag numbering gaps and
   non-frame-sized files.
2. `audit_timelines.py` — parse every `.iMovieProj`, check timeline order vs clip
   numbers, list unused clips. (Currently clean for all 13 projects.)
3. `probe_signatures.py` — per-clip video/audio signature. Revealed:
   - every tape: 720x480, 29.97 fps, 4:3, `dvvideo`
   - DC Trip / Tampa / Reunion / Arif / Vancouver 1-12: 48 kHz 16-bit stereo
   - Delhi / London / Martindale / Summer / 2008 / Vancouver 13-28: 32 kHz
     12-bit, stored as **two stereo pairs**; the second pair is digital silence
   - **Vancouver07 mixes both formats at clip 13**, so it is split into two tapes
4. `stitch_dv.py` — byte-level concatenation of the clips in `(box, clip number)`
   order into `Restored/DV/<Event> (full tape).dv`. DV has no container/index,
   so `cat`-style concatenation is a **true lossless join** (no re-encode).
   The script verifies output bytes and duration against the source sum.
5. `encode_mp4.py` — deinterlaced H.264/AAC for playback:
   `bwdif` (all tapes are bottom-field-first), 640x480 square pixels (4:3),
   CRF 18 High, AAC 192k/48k from the first stereo pair, faststart.
   Output: `Restored/MP4/<Event>.mp4`.

Outputs live inside the Jellyfin library:

```
/media/Media/Media/Movies/Analog/Restored/
├── DV/    # 14 lossless masters (ignored by Jellyfin via DV/.ignore)
└── MP4/   # 14 playable files, indexed by Jellyfin
```

An empty `.ignore` file in `Restored/DV/` keeps Jellyfin from indexing the large
unplayable masters. Delete it if you want them visible.

## Results (2026-12)

| Title | Runtime |
|---|---|
| 1998 Delhi | 21.9 min |
| 2000 Martindale | 2.2 min |
| 2001 Summer | 56.7 min |
| London | 24.2 min |
| 2004-12 DC Trip | 30.1 min |
| 2004-12 Tampa (Tape 1-4) | 61.2 min |
| 2005 Reunion Columbia | 52.8 min |
| 2007 Arif Middle School | 0.1 min |
| 2007 Vancouver (Tape 1-2) | 59.7 min |
| 2008-12 December | 14.0 min |

All joins verified byte-exact and duration-exact. All MP4s decode clean and
direct-play in Jellyfin.

## Jellyfin indexing notes

- An empty `DV/.ignore` hides the masters from the library. Jellyfin otherwise
  indexes `.dv` files too, and they will not direct-play.
- **Avoid `(part N)` in filenames.** Jellyfin treats such files as multiple
  parts of one movie and only exposes the first part for playback. Use
  `(Tape N)` instead; each file then appears as its own item.
- After renaming files, Jellyfin keeps the old cached title. Fix it by POSTing
  the item back with `Name` and `ForcedSortName` set:
  `POST /Items/{id}` with the full item JSON (the Refresh endpoint does not
  reliably change the name). Removing the file and rescanning was not enough
  because the real-time monitor missed the move.

## Known issue: source tape damage

ffmpeg reports `Concealing bitstream errors` / `AC EOB marker is absent` while
decoding some masters (Delhi, London, Summer, Vancouver 2, December 2008). These
errors are already present in the **original iMovie clips** (e.g. December 2008:
24,233 lines in the joined master vs 24,118 across its three source clips), so
they are tape/dropout damage, not a stitching artifact. The encoder conceals
them; there is no clean source data to recover. If specific glitches matter,
they need frame-level repair of the original files.

## Notes

- iMovie's `Cache/Timeline Movie.mov` and `Shared Movies/...` renders are
  separate, already-edited exports; they are not part of the raw-tape stitch.
- `Movies/2000/Delhi Dec 2000.dv` and `Movies/2001/HomeMovies 001.dv` are
  complete rendered movies, not clip fragments.
- The scripts hard-code `/media/Media/Media`; adjust `ROOT`/`GROUPS` for another
  host.
