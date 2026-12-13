import os
import plistlib
import re
import sys
from collections import defaultdict

ROOT = "/media/Media/Media"
CLIP_RE = re.compile(r"^Clip (\d+)(?:-box (\d+))?\.dv$", re.IGNORECASE)
PROJ_RE = re.compile(r"^Clip (\d+)", re.IGNORECASE)

FRAME_BYTES = {120000: "NTSC", 144000: "PAL"}

projects = []
for dirpath, dirnames, filenames in os.walk(ROOT):
    dirnames[:] = [d for d in dirnames if not d.startswith(".")]
    for fn in filenames:
        if fn.startswith("._") or not fn.lower().endswith(".imovíeproj") and not fn.lower().endswith(".imovieproj"):
            continue
        if "~" in fn:
            continue
        projects.append((dirpath, fn))

print("Found %d iMovie project files\n" % len(projects))

for dirpath, fn in sorted(projects):
    media = os.path.join(dirpath, "Media")
    if not os.path.isdir(media):
        print("!! no Media dir:", dirpath)
        continue
    try:
        with open(os.path.join(dirpath, fn), "rb") as fh:
            data = plistlib.load(fh)
    except Exception as exc:
        print("!! cannot parse %s: %s" % (fn, exc))
        continue
    vids = data.get("videoClips") or []
    seq = []
    for c in vids:
        if not isinstance(c, dict):
            continue
        f = c.get("file") or ""
        m = PROJ_RE.match(f)
        if m:
            seq.append(int(m.group(1)))
    first = []
    seen = set()
    for n in seq:
        if n not in seen:
            seen.add(n)
            first.append(n)
    is_asc = first == sorted(first)
    # raw media clips
    clips = {}
    for mf in os.listdir(media):
        m = CLIP_RE.match(mf)
        if not m or mf.startswith("._"):
            continue
        p = os.path.join(media, mf)
        try:
            sz = os.stat(p).st_size
        except OSError:
            continue
        clips[int(m.group(1))] = (mf, sz)
    missing = sorted(set(first) - set(clips))
    unused = sorted(set(clips) - set(first))
    total_frames = sum(c.get("duration") or 0 for c in vids)
    bad_frames = {n: sz % 120000 for n, (mf, sz) in clips.items() if sz % 120000}
    print("## %s" % dirpath)
    print("   project      : %s (parsed %d timeline items, %d clip refs)" % (fn, len(vids), len(seq)))
    print("   timeline order asc by clip#: %s" % is_asc)
    if not is_asc:
        # show the first inversion
        for a, b in zip(first, first[1:]):
            if b < a:
                print("   !! inversion: %d -> %d" % (a, b))
                break
        print("   timeline seq: %s" % first[:40])
    print("   timeline dur : %.1f min" % (total_frames / 30000.0 / 60.0))
    print("   media clips  : %d ; referenced=%d ; missing=%s ; unused=%s" % (
        len(clips), len(first), missing or "none", unused or "none"))
    if bad_frames:
        print("   !! non-frame-multiple sizes: %s" % bad_frames)
    print()
