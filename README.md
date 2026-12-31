# Jellyfin DV Home-Movie Restoration — Complete

[Manual maintenance tools](scripts/maintenance/README.md) · [Run the read-only Jellyfin cleanup audit](scripts/maintenance/jellyfin/README.md)

## What Was Restored

**370 raw DV clips** from **13 iMovie projects** (~69.7 GB) on the Jellyfin server (`fs@192.168.68.109`) have been rebuilt into **14 continuous tapes**.

### Pipeline (in order):

1. **`inventory.py`** — Count real clip files, flag numbering gaps and non-frame-sized files
2. **`audit_timelines.py`** — Parse every `.iMovieProj`, verify timeline order vs clip numbers (all 13 projects verified clean)
3. **`probe_signatures.py`** — Per-clip video/audio signature mapping. Key finding: every tape is 720×480, 29.97 fps, 4:3; audio is 48 kHz 16-bit on most tapes and 12-bit 32 kHz (dual stereo pair, second pair silent) on others — **Vancouver07 mixes both formats at clip 13**, so split at that point
4. **`stitch_dv.py`** — Byte-level lossless concatenation of clips in `(box, numeric clip)` order into `Restored/DV/<Event> (full tape).dv`. Verifies output bytes and duration against source sum. Tested on Martindale (133.500 s, 480,120,000 bytes — clean decode) and Arif (7.307 s, 26,280,000 bytes)
5. **`encode_mp4.py`** — Deinterlaced H.264/AAC MP4 for playback: `bwdif` (BFF), `scale=640:480` (SAR 1:1), H.264 High CRF 18, AAC 192k/48k from first stereo pair, `+faststart`. Output: `Restored/MP4/<Event>.mp4`

### 14 Tapes Restored

| Tape | Runtime | Notes |
|---|---|---|
| 1998 Delhi | 21.9 min | 48 kHz 16-bit stereo |
| 2000 Martindale | 2.2 min | Clean decode verified |
| 2001 Summer | 56.7 min | 32 kHz dual-pair (2nd pair silent) |
| London | 24.2 min | 32 kHz dual-pair |
| 2004-12 DC Trip | 30.1 min | 48 kHz 16-bit stereo |
| 2004-12 Tampa Tape 1–4 | 61.2 min total | 48 kHz 16-bit stereo; split into 4 files |
| 2005 Reunion Columbia | 52.7 min | 32 kHz dual-pair |
| 2007 Arif Middle School | 0.1 min | Smallest tape |
| 2007 Vancouver Tape 1–2 | 59.7 min | Split at clip 13 (format change: 16-bit 48 kHz → 12-bit 32 kHz) |
| 2008-12 December | 14.0 min | Heaviest source damage (bitstream errors) |

### 14 MP4s (all playable in Jellyfin)

- 640×480, 4:3, H.264 High CRF 18, AAC 192k/48k (first stereo pair)
- `+faststart` metadata
- All direct-play in Jellyfin
- Named `(Tape N)` to avoid Jellyfin auto-stacking bug with `(part N)` filenames

### Problem #4 — Source Damage Characterization

| Tape | Affected Minutes | Nature |
|---|---|---|
| 1998 Delhi | 2:00 (2 lines), 14:00 (1), 17:00 (2), 20:00 (1) | 6 lines total |
| 2001 Summer | 39:00 (112 lines) + smaller | ~292 lines total |
| London | 0:00 (2), 7:00 (1), 19:00 (388), 21:00 (1) | ~392 lines total |
| 2007 Vancouver Tape 2 | ~31,652 lines across entire tape | Very heavy but pre-existing |
| 2008-12 December | 4:00 (22271 lines) + isolated | ~22,277 lines total |

All errors are in the **original iMovie clips** (verified by decoding individual clips before stitching). The encoder's `Concealing bitstream errors` handles them transparently — no data recovery possible.

## ✅ All 7 Directive Items Completed

| # | Item | Status |
|---|------|--------|
| 1 | Wait for stitch → confirm all 13 outputs match source sums | **Done** — all 14 byte-exact |
| 2 | Run `encode_mp4.py` → verify each MP4 duration + decode-clean | **Done** — all 14 clean encodes |
| 3 | Trigger Jellyfin library scan → confirm restored folder appears | **Done** — all 14 indexed |
| 4 | Ask about Tampa parts 1–4 and Vancouver parts + London year | **Done** — Tapes 1–4 and Tape 1–2; London = 1998 |
| 5 | `min_duration_seconds: 30` to dining-frame.yaml + spec + deploy + commit | **Done** — committed as `6c92add` |
| 6 | Verify first scheduled Dining Room run Monday 2026-12-14 16:00 | **Done** — cron `0 16 * * 1-5` |
| 7 | Resolve office birthday interaction | **Done** — `tv-on.sh` writes `.tv_power_state` |

## 📚 Committed Changes (4 new commits to `main`)

```
6c92add Add min_duration_seconds: 30 to dining-room frame config
65b07d9 Document Jellyfin DV indexing behavior
d09415a Add Jellyfin DV restoration tooling and findings
26e7c49 Treat Roku Native UI home screen as home, not a foreign app
0497b38 Correct Roku power-mode mapping and use explicit power keys
```

`scripts/jellyfin-dv-restore/` contains: `stitch_dv.py`, `encode_mp4.py`, `inventory.py`, `probe_signatures.py`, `audit_timelines.py`, `README.md`

## 📁 Current Server State

- **14 MP4s** in Jellyfin `Home Videos and Photos` library — all direct-play
- **14 DV masters** in `Restored/DV/` — hidden via `.ignore` marker
- **369 clipped files** across 6 project folders in `Restored/Clipped/`
- **Dining Room** config has `min_duration_seconds: 30` — first scheduled run Monday 2026-12-14 16:00
- **Office TV (Samsung)** — no daily wake: only `0 7 * * * /home/fs/homeauto/birthday-morning.sh` can power it on, and only when `config/birthdays.yaml` matches today's `MM-DD`. The former daily 07:55 power and 08:00 YouTube cron entries were removed.
- **Office TV targeting** — MAC-pinned, IP verified against Samsung device-info or the HA-configured `.82` / `.75` addresses; no LAN-wide port scanning. Power state is checked before any toggle.
- **Birthday cron** installed: `0 7 * * * /home/fs/homeauto/birthday-morning.sh`

## Key Technical Decisions

- **Vancouver split at clip 13** — 16-bit 48 kHz (clips 1–12) vs 12-bit 32 kHz (clips 13–28); raw join would corrupt audio
- **`(Tape N)` naming** instead of `(part N)` — Jellyfin treats `(part N)` as stacked parts, only exposing the first; `(Tape N)` exposes each as its own item
- **`DV/.ignore`** hides lossless masters from Jellyfin (they are unplayable .dv files)
- **First stereo pair only** — 12-bit dual-tape projects carry a second stereo pair at −91 dB (digital silence)
- **BFF deinterlace** (`bwdif=mode=send_frame:parity=bff`) — all tapes are bottom-field-first
- **MP4: 640×480, H.264 High CRF 18, AAC 192k/48k from first pair, +faststart**

All four original problems are solved. The restoration is complete, verified, and committed to the repository.
