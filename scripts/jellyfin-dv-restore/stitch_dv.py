#!/usr/bin/env python3
"""Reconstruct continuous DV tapes from iMovie split clips.

Each iMovie project folder holds raw DV captured from one tape/event,
split at scene breaks and named "Clip NN.dv" or "Clip NN-box MM.dv".
Clip numbers are assigned in capture order (verified against every
project's iMovie timeline, which is also in numeric order), so sorting
by (box, clip number) restores the original tape sequence.

The join is a lossless stream copy: DV is intra-frame, so the frames
concatenate byte-for-byte with no re-encoding.

Usage:
  stitch_dv.py --list
  stitch_dv.py --dry-run
  stitch_dv.py --only "DC Trip"
  stitch_dv.py            # all groups
"""
import argparse
import json
import os
import re
import subprocess
import sys

ROOT = "/media/Media/Media"
OUT_DIR = os.path.join(ROOT, "Movies", "Analog", "Restored", "DV")
CLIP_RE = re.compile(r"^Clip (\d+)(?:-box (\d+))?\.dv$", re.IGNORECASE)

# rel folder, friendly name, sort key, optional clip range (inclusive)
GROUPS = [
    ("Archive/2004/DC Trip .iMovieProject/Media", "2004-12 DC Trip", "2004-12-01", None),
    ("Archive/2004/Tampa04.iMovieProject/Media", "2004-12 Tampa (Tape 1)", "2004-12-02a", None),
    ("Archive/2004/Tampa04-2.iMovieProject/Media", "2004-12 Tampa (Tape 2)", "2004-12-02b", None),
    ("Archive/2004/Tampa04-3.iMovieProject/Media", "2004-12 Tampa (Tape 3)", "2004-12-02c", None),
    ("Archive/2004/Tampa04-4.iMovieProject/Media", "2004-12 Tampa (Tape 4)", "2004-12-02d", None),
    ("Movies/2005/ReunionColumbia", "2005 Reunion Columbia", "2005-01-01", None),
    ("Archive/Delhi 1998.iMovieProject/Media", "1998 Delhi", "1998-01-01", None),
    ("Archive/London.iMovieProject/Media", "London", "2002-01-01", None),
    ("Archive/Martindale 2000.iMovieProject/Media", "2000 Martindale", "2000-01-01", None),
    ("Archive/Summer 2001.iMovieProject/Media", "2001 Summer", "2001-01-01", None),
    ("Archive/December 2008.iMovieProject/Media", "2008-12 December", "2008-12-01", None),
    ("Movies/2008", "2008-12 December", "2008-12-01", None),
    ("Movies/2007/Arif Middle School.iMovieProject/Media", "2007 Arif Middle School", "2007-01-01", None),
    # Vancouver has two capture formats: clips 1-12 are 16-bit 48k, 13-28 are
    # 12-bit 32k (4 channels). Joining them raw would corrupt the audio, so
    # treat them as two separate tapes.
    ("Movies/2007/Vancouver07.iMovieProject/Media", "2007 Vancouver (Tape 1)", "2007-06-01a", (1, 12)),
    ("Movies/2007/Vancouver07.iMovieProject/Media", "2007 Vancouver (Tape 2)", "2007-06-02b", (13, 9999)),
]


def log(msg):
    print(msg, flush=True)


def probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json",
         "-show_format", "-show_streams", path],
        capture_output=True, text=True,
    )
    if out.returncode != 0:
        return None
    return json.loads(out.stdout)


def duration_of(path):
    data = probe(path)
    if not data:
        return None
    try:
        return float(data["format"]["duration"])
    except (KeyError, TypeError, ValueError):
        return None


def stream_duration(path):
    """Duration from the DV video stream; more precise than format duration."""
    data = probe(path)
    if not data:
        return None
    for s in data.get("streams", []):
        if s.get("codec_type") == "video":
            try:
                return float(s["duration"])
            except (KeyError, TypeError, ValueError):
                pass
    return duration_of(path)


def collect():
    groups = {}
    for rel, name, sort_key, rng in GROUPS:
        directory = os.path.join(ROOT, rel)
        if not os.path.isdir(directory):
            log("WARN missing folder: %s" % directory)
            continue
        clips = []
        for fn in os.listdir(directory):
            if fn.startswith("._"):
                continue
            m = CLIP_RE.match(fn)
            if not m:
                continue
            num = int(m.group(1))
            if rng and not (rng[0] <= num <= rng[1]):
                continue
            p = os.path.join(directory, fn)
            try:
                size = os.stat(p).st_size
            except OSError:
                continue
            clips.append({
                "file": fn, "path": p, "size": size,
                "num": num, "box": int(m.group(2) or 1),
            })
        clips.sort(key=lambda c: (c["box"], c["num"]))
        if not clips:
            continue
        nums = [c["num"] for c in clips]
        gap = [n for n in range(min(nums), max(nums) + 1) if n not in nums]
        groups[name] = {
            "name": name, "sort_key": sort_key, "dir": directory,
            "clips": clips, "gaps": gap,
            "bytes": sum(c["size"] for c in clips),
        }
    return groups


def write_manifest(group, out_path, result):
    lines = [
        "Source folder: %s" % group["dir"],
        "Output: %s" % out_path,
        "Clips: %d" % len(group["clips"]),
        "Order: %s" % " ".join(c["file"] for c in group["clips"]),
        "Numbering gaps: %s" % (group["gaps"] or "none"),
        "",
        result,
    ]
    with open(out_path + ".txt", "w") as fh:
        fh.write("\n".join(lines) + "\n")


def stitch(group, dry_run=False):
    name = group["name"]
    clips = group["clips"]
    out_path = os.path.join(OUT_DIR, "%s (full tape).dv" % name)
    expected = sum(c["size"] for c in clips) / 3.6e6
    log("\n=== %s ===" % name)
    log("  %d clips -> %s" % (len(clips), out_path))
    log("  expected duration ~%.2f s (%.2f min)" % (expected, expected / 60))
    if group["gaps"]:
        log("  !! numbering gaps: %s" % group["gaps"])
    if dry_run:
        for c in clips:
            log("    %-4d box %-2d %s" % (c["num"], c["box"], c["file"]))
        return True

    os.makedirs(OUT_DIR, exist_ok=True)

    # Raw DV has no container/index, so the files can be joined byte for byte.
    # This is a true lossless join: no demux, no remux, no re-encode.
    log("  byte-level concatenation (lossless) ...")
    try:
        with open(out_path, "wb") as out:
            for c in clips:
                with open(c["path"], "rb") as src:
                    while True:
                        chunk = src.read(8 * 1024 * 1024)
                        if not chunk:
                            break
                        out.write(chunk)
    except OSError as exc:
        log("  !! write failed: %s" % exc)
        return False

    expected_sum = 0.0
    for c in clips:
        d = stream_duration(c["path"])
        if d is None:
            log("  !! cannot probe %s" % c["file"])
            return False
        expected_sum += d

    got = stream_duration(out_path)
    size = os.path.getsize(out_path)
    ok = got is not None and abs(got - expected_sum) <= 0.1
    result = (
        "duration: %.3f s (sum of sources %.3f, delta %+.3f) %s\n"
        "bytes: %d (sum of sources %d) %s" % (
            got or -1, expected_sum, (got or 0) - expected_sum,
            "OK" if ok else "MISMATCH",
            size, sum(c["size"] for c in clips),
            "OK" if size == sum(c["size"] for c in clips) else "MISMATCH"))
    write_manifest(group, out_path, result)
    log("  " + result.replace("\n", "\n  "))
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only")
    args = ap.parse_args()

    groups = collect()
    ordered = sorted(groups.values(), key=lambda g: g["sort_key"])

    if args.list:
        for g in ordered:
            log("%-30s %3d clips  %6.1f min  gaps=%s  <- %s" % (
                g["name"], len(g["clips"]),
                sum(c["size"] for c in g["clips"]) / 3.6e6 / 60,
                g["gaps"] or "-", g["dir"]))
        return 0

    selected = ordered
    if args.only:
        selected = [g for g in ordered if args.only.lower() in g["name"].lower()]
        if not selected:
            log("no group matches %r" % args.only)
            return 2

    failures = []
    for g in selected:
        if not stitch(g, dry_run=args.dry_run):
            failures.append(g["name"])
    if failures:
        log("\nFAILED: %s" % ", ".join(failures))
        return 1
    log("\ndone" if not args.dry_run else "\ndry run ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
