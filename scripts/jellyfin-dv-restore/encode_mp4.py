#!/usr/bin/env python3
"""Encode the stitched DV masters to playable H.264/AAC MP4.

- deinterlaces the DV video (bwdif)
- keeps 4:3 by scaling to 640x480 square pixels
- uses the first stereo pair (the 12-bit DV tapes carry a silent second pair)
- CRF 18 H.264 High, AAC 192k/48k, faststart for streaming

Usage:
  encode_mp4.py --list
  encode_mp4.py --dry-run
  encode_mp4.py --only "Delhi"
  encode_mp4.py
"""
import argparse
import json
import os
import subprocess
import sys

ROOT = "/media/Media/Media"
DV_DIR = os.path.join(ROOT, "Movies", "Analog", "Restored", "DV")
MP4_DIR = os.path.join(ROOT, "Movies", "Analog", "Restored", "MP4")
SUFFIX = " (full tape).dv"


def log(msg):
    print(msg, flush=True)


def probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json",
         "-show_format", "-show_streams", path],
        capture_output=True, text=True)
    if out.returncode != 0:
        return None
    return json.loads(out.stdout)


def stream_duration(path):
    data = probe(path)
    if not data:
        return None
    for s in data.get("streams", []):
        if s.get("codec_type") == "video":
            try:
                return float(s["duration"])
            except (KeyError, TypeError, ValueError):
                pass
    try:
        return float(data["format"]["duration"])
    except (KeyError, TypeError, ValueError):
        return None


def masters():
    if not os.path.isdir(DV_DIR):
        return []
    out = []
    for fn in sorted(os.listdir(DV_DIR)):
        if fn.endswith(SUFFIX):
            out.append((fn, os.path.join(DV_DIR, fn)))
    return out


def encode(name, src, dry_run=False):
    title = name[:-len(SUFFIX)]
    dst = os.path.join(MP4_DIR, title + ".mp4")
    src_dur = stream_duration(src)
    log("\n=== %s ===" % title)
    log("  src: %s (%.1f min)" % (src, (src_dur or 0) / 60))
    log("  dst: %s" % dst)

    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "warning", "-stats",
        "-i", src,
        "-map", "0:v:0", "-map", "0:a:0", "-dn",
        "-vf", "bwdif=mode=send_frame:parity=bff:deint=all,"
               "scale=640:480:flags=lanczos,setsar=1",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18",
        "-profile:v", "high", "-level", "3.0", "-pix_fmt", "yuv420p",
        "-color_primaries", "smpte170m", "-color_trc", "smpte170m",
        "-colorspace", "smpte170m",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-metadata", "title=%s" % title,
        "-movflags", "+faststart", "-write_tmcd", "0",
        dst,
    ]
    if dry_run:
        log("  " + " ".join(cmd))
        return True

    os.makedirs(MP4_DIR, exist_ok=True)
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        log("  !! ffmpeg failed (%d)" % proc.returncode)
        log(proc.stderr[-3000:])
        return False
    if proc.stderr.strip():
        # keep the last lines (warnings/errors) but not the progress spam
        tail = [ln for ln in proc.stderr.splitlines() if not ln.startswith("frame=")]
        if tail:
            log("  notes:\n" + "\n".join(tail[-15:]))

    got = stream_duration(dst)
    ok = got is not None and src_dur is not None and abs(got - src_dur) <= 0.5
    log("  output duration: %s (source %.3f) %s" % (
        "%.3f" % got if got is not None else "?", src_dur or -1,
        "OK" if ok else "MISMATCH"))
    if not ok:
        return False
    # quick full decode check
    chk = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", dst, "-f", "null", "-"],
        capture_output=True, text=True)
    if chk.returncode != 0 or chk.stderr.strip():
        log("  !! decode check reported errors:\n%s" % chk.stderr[-1500:])
        return False
    log("  decode check: clean")
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only")
    args = ap.parse_args()

    items = masters()
    if not items:
        log("no DV masters found in %s" % DV_DIR)
        return 2
    if args.only:
        items = [(n, p) for n, p in items if args.only.lower() in n.lower()]
        if not items:
            log("no master matches %r" % args.only)
            return 2

    if args.list:
        for n, p in items:
            log("%-45s %8.2f GB" % (n, os.path.getsize(p) / 1e9))
        return 0

    failed = []
    for n, p in items:
        if not encode(n, p, dry_run=args.dry_run):
            failed.append(n)
    if failed:
        log("\nFAILED: %s" % ", ".join(failed))
        return 1
    log("\ndone")
    return 0


if __name__ == "__main__":
    sys.exit(main())
