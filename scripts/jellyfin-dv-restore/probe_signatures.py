import json
import os
import re
import subprocess
from collections import defaultdict

ROOT = "/media/Media/Media"
CLIP_RE = re.compile(r"^Clip (\d+)(?:-box (\d+))?\.dv$", re.IGNORECASE)
GROUPS = [
    "Archive/2004/DC Trip .iMovieProject/Media",
    "Archive/2004/Tampa04.iMovieProject/Media",
    "Archive/2004/Tampa04-2.iMovieProject/Media",
    "Archive/2004/Tampa04-3.iMovieProject/Media",
    "Archive/2004/Tampa04-4.iMovieProject/Media",
    "Movies/2005/ReunionColumbia",
    "Archive/Delhi 1998.iMovieProject/Media",
    "Archive/London.iMovieProject/Media",
    "Archive/Martindale 2000.iMovieProject/Media",
    "Archive/Summer 2001.iMovieProject/Media",
    "Movies/2008",
    "Movies/2007/Arif Middle School.iMovieProject/Media",
    "Movies/2007/Vancouver07.iMovieProject/Media",
]


def sig(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json",
         "-show_format", "-show_streams", path],
        capture_output=True, text=True)
    if out.returncode != 0:
        return None
    d = json.loads(out.stdout)
    v = next((s for s in d["streams"] if s["codec_type"] == "video"), {})
    auds = [s for s in d["streams"] if s["codec_type"] == "audio"]
    aud = tuple((s.get("sample_rate"), s.get("channels"), s.get("codec_name")) for s in auds)
    return {
        "w": v.get("width"), "h": v.get("height"),
        "fps": v.get("r_frame_rate"), "field": v.get("field_order"),
        "sar": v.get("sample_aspect_ratio"), "dar": v.get("display_aspect_ratio"),
        "vcodec": v.get("codec_name"), "audio": aud,
        "adur": [round(float(s.get("duration") or 0), 3) for s in auds],
        "vdur": round(float(v.get("duration") or 0), 3),
    }


totals = defaultdict(lambda: defaultdict(int))
for rel in GROUPS:
    directory = os.path.join(ROOT, rel)
    if not os.path.isdir(directory):
        print("MISSING", directory); continue
    clips = []
    for fn in os.listdir(directory):
        if fn.startswith("._"):
            continue
        m = CLIP_RE.match(fn)
        if m:
            clips.append((int(m.group(2) or 1), int(m.group(1)), fn))
    clips.sort()
    print("\n## %s (%d clips)" % (rel, len(clips)))
    seen = defaultdict(list)
    for box, num, fn in clips:
        s = sig(os.path.join(directory, fn))
        if s is None:
            print("  PROBE FAIL", fn); continue
        key = (s["w"], s["h"], s["fps"], s["field"], s["sar"], s["dar"], s["vcodec"], s["audio"])
        seen[key].append(num)
        if abs(s["vdur"] - (s["adur"][0] if s["adur"] else 0)) > 0.05:
            print("  !! A/V duration mismatch %s: v=%.3f a=%s" % (fn, s["vdur"], s["adur"]))
        totals[rel][key] += 1
    for key, nums in seen.items():
        print("  %dx  %s  clips=%s" % (len(nums), key, nums if len(nums) < 12 else
              "%d-%d" % (min(nums), max(nums))))
