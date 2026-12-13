import json
import os
import re
import subprocess
import sys
from collections import defaultdict

ROOT = "/media/Media/Media"
CLIP_RE = re.compile(r"^Clip (\d+)-box (\d+)\.dv$", re.IGNORECASE)
REAL_RE = re.compile(r"^Clip .*\.dv$", re.IGNORECASE)


def probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json",
         "-show_format", "-show_streams", path],
        capture_output=True, text=True,
    )
    if out.returncode != 0:
        return None, out.stderr.strip()
    return json.loads(out.stdout), None


mode = sys.argv[1] if len(sys.argv) > 1 else "inventory"

if mode == "inventory":
    groups = defaultdict(list)
    other = defaultdict(int)
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for fn in filenames:
            if fn.startswith("._") or not fn.lower().endswith(".dv"):
                continue
            p = os.path.join(dirpath, fn)
            try:
                size = os.stat(p).st_size
            except OSError:
                continue
            if CLIP_RE.match(fn):
                groups[dirpath].append((fn, size))
            else:
                other[re.sub(r"\d+", "N", fn)] += 1
    total_files = sum(len(v) for v in groups.values())
    total_bytes = sum(s for v in groups.values() for _, s in v)
    print("Real Clip files: %d  total: %.2f GB  in %d folders" %
          (total_files, total_bytes / 1e9, len(groups)))
    print("\nNon-Clip .dv name patterns (renders/transitions, skipped):")
    for pat, n in sorted(other.items(), key=lambda x: -x[1]):
        print("  %5d  %s" % (n, pat))
    print("\n" + "=" * 78)
    for d in sorted(groups):
        rows = groups[d]
        gb = sum(s for _, s in rows) / 1e9
        boxes = sorted({int(CLIP_RE.match(f).group(2)) for f, _ in rows})
        print("%6.2f GB  %4d clips  boxes=%s  %s" % (gb, len(rows), boxes, d))
else:
    for directory in sys.argv[2:]:
        try:
            names = os.listdir(directory)
        except OSError as exc:
            print("!! cannot read", directory, exc)
            continue
        clips = []
        for name in names:
            m = CLIP_RE.match(name)
            if m:
                clips.append((int(m.group(2)), int(m.group(1)), name))
        clips.sort()
        print("\n=== %s  (%d clips) ===" % (directory, len(clips)))
        print("%-3s %-5s %-18s %8s %9s %-8s %10s %5s %-14s %s" % (
            "box", "#", "file", "dur(s)", "size(MB)", "codec", "res", "fps", "audio", "timecode"))
        for box, num, name in clips:
            path = os.path.join(directory, name)
            data, err = probe(path)
            if data is None:
                print("%-3d %-5d %-18s PROBE ERROR: %s" % (box, num, name, err[:70]))
                continue
            fmt = data.get("format", {})
            streams = data.get("streams", [])
            v = next((s for s in streams if s.get("codec_type") == "video"), {})
            a = next((s for s in streams if s.get("codec_type") == "audio"), {})
            tags = fmt.get("tags", {}) or {}
            vtags = v.get("tags", {}) or {}
            dur = float(fmt.get("duration") or 0)
            size = float(fmt.get("size") or 0) / 1e6
            tc = tags.get("timecode") or vtags.get("timecode") or vtags.get("TIMECODE") or "-"
            audio = "%s/%s/%sch" % (a.get("codec_name", "-"), a.get("sample_rate", "-"), a.get("channels", "-"))
            print("%-3d %-5d %-18s %8.2f %9.1f %-8s %5sx%-4s %5s %-14s %s" % (
                box, num, name, dur, size, v.get("codec_name", "-"),
                v.get("width", "?"), v.get("height", "?"),
                v.get("r_frame_rate", "?"), audio, tc))
